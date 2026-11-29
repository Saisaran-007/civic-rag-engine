"""
rag_engine.py – Grounded RAG eligibility & letter generation engine.

Uses a 2-step pipeline with the official google-genai SDK (v3.6.1):
  Step 1: Grounded retrieval via File Search Store (no JSON schema) -> extracts
          grounded facts + real PDF grounding_chunks citations.
  Step 2: Strict JSON structuring via EligibilityAssessment.model_json_schema()
          (no File Search tool) -> produces clean bilingual output & letters.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Literal

from dotenv import load_dotenv
from google import genai
from google.genai import _interactions_errors
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

try:
    import httpx
except ImportError:
    httpx = None  # type: ignore[assignment]

try:
    import httpx2
except ImportError:
    httpx2 = None  # type: ignore[assignment]

# ── Paths & Constants ────────────────────────────────────────────────────────

PROJECT_DIR = Path(__file__).resolve().parent
ENV_PATH = PROJECT_DIR / ".env"
STORE_CONFIG_PATH = PROJECT_DIR / "store_config.json"

FALLBACK_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
]
THINKING_LEVELS: dict[str, str] = {
    "gemini-3.1-flash-lite": "minimal",
    "gemini-3.5-flash-lite": "minimal",
    "gemini-3.6-flash": "minimal",
    "gemini-3.8-flash": "low",
}
HTTP_TIMEOUT_MS = 45_000
NETWORK_MAX_RETRIES = 2
NETWORK_RETRY_DELAY = 2.0  # seconds

_NETWORK_DROP_EXCEPTIONS: tuple[type[BaseException], ...] = (
    ConnectionError,
    OSError,
    *tuple(
        cls
        for mod in (httpx, httpx2)
        if mod is not None
        for cls in (
            getattr(mod, "RemoteProtocolError", None),
            getattr(mod, "ConnectError", None),
            getattr(mod, "ReadTimeout", None),
        )
        if cls is not None
    ),
)

RETRIEVAL_SYSTEM_INSTRUCTION = """You are an ultra-terse civic scheme retrieval analyst.

CRITICAL GROUNDING RULES:
1. Search the indexed PDFs via the File Search tool and rely ONLY on retrieved PDF passages.
2. NEVER use outside knowledge, prior training memory, or guesswork.
3. Return ONLY short, terse bullet points covering:
   - Scheme: exact matched scheme name (or write ONLY `NOT_IN_DOCUMENT` if absent from the PDFs).
   - Eligibility Facts & Disqualifiers: short bullets of relevant rules, thresholds, disqualifiers (e.g., non-DCR panels, one-member-per-family limit, govt service spouse, age/income caps) with PASS/FAIL/NEEDS_VERIFICATION vs. the profile.
   - Required Docs: short bulleted list of exact documents named in the PDF.
   - Authority: exact implementing authority named in the PDF.
4. NEVER write full paragraphs, narrative prose, or draft letters.
5. If the queried scheme, benefit amount, or rule is NOT in the retrieved PDF passages, output `NOT_IN_DOCUMENT` and `"This document does not state that rule."`."""

STRUCTURING_SYSTEM_INSTRUCTION = """You are a strict civic scheme eligibility and citizen documentation formatter.

CRITICAL RULES:
1. Base every field ONLY on the provided Grounded Retrieval Findings, Retrieved PDF Snippets, and any VERIFIED CITIZEN PROOF EVIDENCE (when provided). NEVER add outside knowledge.
2. If the findings indicate `NOT_IN_DOCUMENT` or no matching scheme/rule was found in the PDFs:
   - Set verdict to "NOT_IN_DOCUMENT".
   - Set matched_scheme to "None / Out of Scope".
   - Set required_documents to [].
   - Set document_type to "NONE".
   - Set letter_subject_en, letter_body_en, letter_subject_ta, and letter_body_ta to "".
   - Set abstention_note to: "This document does not state that rule. / இந்த ஆவணத்தில் அந்த விதி குறிப்பிடப்படவில்லை."
3. Whenever a scheme IS matched (including when verdict is "INELIGIBLE" or "NEEDS_VERIFICATION"):
   - Populate required_documents with the exact documents mentioned in the guideline PDF (never leave empty if documents are stated in the findings).
   - Set abstention_note to "".
   - Set document_type to "APPLICATION_LETTER" if ELIGIBLE or NEEDS_VERIFICATION, or "GRIEVANCE_OR_CLARIFICATION" if INELIGIBLE.
   - Draft concise, formal, ready-to-file letters (3-4 formal sentences each) in BOTH English and natural formal Tamil addressed to the exact implementing authority named in the findings, incorporating the citizen's profile details and any verified supporting proof evidence.
4. In rule_checks, list each rule verified against the citizen profile/query (and any verified citizen proof evidence) ending with [PASS], [FAIL], or [NEEDS_VERIFICATION].
5. Verdict Calibration:
   - Return verdict="ELIGIBLE" whenever the citizen meets all stated core eligibility rules in the retrieved documents (age, income, sector/trade, loan cap, residency, technical requirements like DCR) and has NO disqualifier.
   - When VERIFIED CITIZEN PROOF EVIDENCE is provided, re-evaluate pending [NEEDS_VERIFICATION] criteria against the extracted proof facts: flip confirmed rules to [PASS], flip contradicting rules (e.g., Commercial tariff EB bill for a residential scheme) to [FAIL], and update the overall verdict (`ELIGIBLE` / `INELIGIBLE` / `NEEDS_VERIFICATION`) accordingly.
   - Routine administrative/bank-level confirmations not explicitly mentioned by the citizen (such as non-defaulter status, no prior subsidy availed, BIS/IEC certificates, or physical document inspection) should be listed in required_documents or noted as [NEEDS_VERIFICATION] items inside rule_checks—do NOT downgrade the overall verdict from ELIGIBLE to NEEDS_VERIFICATION because of routine post-application checks.
   - Reserve verdict="NEEDS_VERIFICATION" ONLY when a core quantitative or mandatory eligibility requirement (like age, family income, project cost, or trade) is missing or contradictory in the user's input and cannot be evaluated.
6. Write `summary_ta`, `letter_subject_ta`, and `letter_body_ta` strictly in pure Tamil script (தமிழ்) and standard English/numerals with standard ASCII punctuation only — NEVER output Bengali, Hindi, Devanagari characters (e.g., always write 'கர்' instead of 'ঘর'), or CJK punctuation like '，'. Ensure accurate Tamil spelling for proper nouns and Tamil Nadu district names (e.g., கோயம்புத்தூர், மதுரை, ஈரோடு, சேலம், சென்னை).
7. Always output complete, valid JSON matching the exact schema."""


# ── Pydantic Schema ──────────────────────────────────────────────────────────


class EligibilityAssessment(BaseModel):
    verdict: Literal["ELIGIBLE", "INELIGIBLE", "NEEDS_VERIFICATION", "NOT_IN_DOCUMENT"]
    matched_scheme: str = Field(
        description='Exact scheme name from the PDF, or "None / Out of Scope".'
    )
    summary_en: str = Field(
        description="2-3 clear sentences explaining the decision in English."
    )
    summary_ta: str = Field(
        description="The same clear explanation in natural Tamil."
    )
    rule_checks: list[str] = Field(
        description='Each key rule checked against the user profile, e.g., "Age 26 >= 18 minimum [PASS]".'
    )
    required_documents: list[str] = Field(
        description="Exact documents mentioned in the guideline PDF, or empty list if out of scope."
    )
    document_type: Literal["APPLICATION_LETTER", "GRIEVANCE_OR_CLARIFICATION", "NONE"]
    letter_subject_en: str
    letter_body_en: str = Field(
        description="Formal ready-to-file letter addressed to the exact implementing authority named in the PDF; empty string if NOT_IN_DOCUMENT."
    )
    letter_subject_ta: str
    letter_body_ta: str = Field(
        description="Natural formal Tamil version of the same letter; empty string if NOT_IN_DOCUMENT."
    )
    abstention_note: str = Field(
        description='If verdict == "NOT_IN_DOCUMENT", explicitly state "This document does not state that rule." in English and Tamil; otherwise empty string.'
    )


class ExtractedCitizenProfile(BaseModel):
    transcript: str = Field(
        description="Verbatim transcript of the audio in the spoken language, or cleaned input text if text-only."
    )
    full_name: str = Field(
        default="",
        description='Citizen full name if mentioned, otherwise empty string "".',
    )
    age: int | None = Field(
        default=None,
        description="Citizen age in years as an integer if mentioned, otherwise null.",
    )
    district: str = Field(
        default="",
        description='Standardized as "<District>, Tamil Nadu" if a TN city/district is mentioned (e.g., "Coimbatore, Tamil Nadu", "Erode, Tamil Nadu"), otherwise "".',
    )
    occupation: str = Field(
        default="",
        description='Short English or bilingual trade/occupation (e.g., "Carpenter (தச்சர்)", "Student", "Homemaker"), otherwise "".',
    )
    annual_income: int | None = Field(
        default=None,
        description="Exact annual income in integer rupees (INR). Convert monthly amounts (x12) and lakhs/thousands into exact integers; null if not mentioned.",
    )
    citizen_query: str = Field(
        description="Clean, self-contained question in the user's original language (Tamil or English), preserving all mentioned eligibility details."
    )


class DocumentFinding(BaseModel):
    filename: str = Field(description="Original filename of the uploaded proof file.")
    document_type: str = Field(
        description='Detected document type, e.g., "TANGEDCO Electricity Bill", "Property Tax Receipt", "Income Certificate", or "Unreadable / Unrelated Document".'
    )
    verified_facts: list[str] = Field(
        description="Concrete eligibility-relevant facts extracted from the document (with all sensitive government ID numbers omitted/redacted)."
    )
    rule_impact: str = Field(
        description="Concise summary of which pending eligibility criteria this document confirms or contradicts."
    )
    confidence: Literal["high", "medium", "low"] = Field(
        description="Confidence in reading and interpreting the uploaded document."
    )


class DocumentAnalysisResult(BaseModel):
    findings: list[DocumentFinding] = Field(
        description="One finding entry per uploaded file in the same order."
    )


# ── Helpers ──────────────────────────────────────────────────────────────────


def load_store_name() -> str:
    """Load the persisted Gemini File Search Store name from store_config.json."""
    if not STORE_CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"store_config.json not found at '{STORE_CONFIG_PATH}'. Run ingest.py first."
        )
    data = json.loads(STORE_CONFIG_PATH.read_text(encoding="utf-8"))
    store_name = data.get("file_search_store_name")
    if not store_name:
        raise ValueError("file_search_store_name missing in store_config.json")
    return store_name


def get_client() -> genai.Client:
    """Initialise a google-genai Client using GEMINI_API_KEY from .env."""
    load_dotenv(ENV_PATH)
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(f"GEMINI_API_KEY not found in '{ENV_PATH}'.")
    # 45s hard timeout; keep SDK auto-retries at 1 so 429/503 fail over immediately.
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=HTTP_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _get_thinking_config(model_name: str) -> types.ThinkingConfig:
    """Return low-latency ThinkingConfig tuned per model."""
    level = THINKING_LEVELS.get(model_name, "minimal")
    return types.ThinkingConfig(thinking_level=level)


def _notify(status_callback: Callable[[str], None] | None, message: str) -> None:
    """Invoke status_callback safely when provided."""
    if status_callback is not None:
        try:
            status_callback(message)
        except Exception:
            pass


def _is_failover_error(exc: Exception) -> bool:
    """Return True if exc is a 429 quota/rate-limit or 503 unavailable error for fast model failover."""
    if isinstance(
        exc,
        (
            _interactions_errors.RateLimitError,
            _interactions_errors.InternalServerError,
            genai_errors.ServerError,
        ),
    ):
        return True
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status in {429, 503}:
        return True
    msg = str(exc).lower()
    return any(
        marker in msg
        for marker in (
            "429",
            "503",
            "rate limit",
            "too_many_requests",
            "resource_exhausted",
            "quota",
            "per day",
            "unavailable",
            "high demand",
            "service_unavailable",
        )
    )


def _is_transient_network_error(exc: Exception) -> bool:
    """Return True if exc is a transient socket/connection/timeout drop worth retrying."""
    if _is_failover_error(exc):
        return False
    if isinstance(
        exc,
        (
            genai_errors.ClientError,
            _interactions_errors.BadRequestError,
            _interactions_errors.UnprocessableEntityError,
        ),
    ):
        return False
    if isinstance(
        exc,
        (
            *_NETWORK_DROP_EXCEPTIONS,
            _interactions_errors.APIConnectionError,
            _interactions_errors.APITimeoutError,
        ),
    ):
        return True
    cause = getattr(exc, "__cause__", None) or getattr(exc, "__context__", None)
    if cause is not None and isinstance(cause, _NETWORK_DROP_EXCEPTIONS):
        return True

    msg = str(exc).lower()
    transient_markers = (
        "getaddrinfo",
        "10053",
        "10054",
        "connection",
        "timeout",
        "timed out",
        "temporarily unavailable",
        "reset by peer",
        "eof",
        "network",
        "dns",
        "remoteprotocolerror",
    )
    return any(marker in msg for marker in transient_markers)


def _call_with_network_retry(
    fn: Callable[..., Any],
    *args: Any,
    status_callback: Callable[[str], None] | None = None,
    **kwargs: Any,
) -> Any:
    """Retry transient socket/connection drops up to NETWORK_MAX_RETRIES times with 2s sleep."""
    for attempt in range(NETWORK_MAX_RETRIES + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if not _is_transient_network_error(exc):
                raise
            if attempt >= NETWORK_MAX_RETRIES:
                raise RuntimeError(
                    "Network connection dropped while contacting Gemini API. "
                    "Check your internet connection and click Analyze again."
                ) from exc
            _notify(
                status_callback,
                f"Network connection interrupted ({type(exc).__name__}); "
                f"retrying ({attempt + 1}/{NETWORK_MAX_RETRIES})...",
            )
            time.sleep(NETWORK_RETRY_DELAY)


_SCRIPT_LEAK_RE = re.compile(r"[\u0900-\u097F\u0980-\u09FF]+")
_MULTI_SPACE_RE = re.compile(r" {2,}")


def _sanitize_tamil_text(text: str) -> str:
    """Replace Devanagari dandas with '.' and strip stray Devanagari/Bengali script leaks."""
    if not text:
        return text
    cleaned = text.replace("॥", ".").replace("।", ".")
    cleaned = _SCRIPT_LEAK_RE.sub("", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    return cleaned.strip()


def _trim_snippet(text: str | None, max_len: int = 180) -> str:
    """Trim retrieved snippet text to ~max_len chars for clean display."""
    if not text:
        return ""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _dedupe_citations(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate citation dicts while preserving order."""
    seen: set[tuple[Any, Any, Any]] = set()
    unique: list[dict[str, Any]] = []
    for c in citations:
        key = (c.get("file_name"), c.get("page_number"), c.get("snippet"))
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique


def _extract_grounding_citations(response: Any) -> list[dict[str, Any]]:
    """Extract deduplicated PDF citations from generate_content grounding_metadata."""
    citations: list[dict[str, Any]] = []
    candidates = getattr(response, "candidates", None) or []
    grounding = getattr(candidates[0], "grounding_metadata", None) if candidates else None
    chunks = getattr(grounding, "grounding_chunks", None) or []

    for chunk in chunks:
        ctx = getattr(chunk, "retrieved_context", None)
        if not ctx:
            continue
        file_name = (
            getattr(ctx, "title", None)
            or getattr(ctx, "document_name", None)
            or getattr(ctx, "uri", None)
        )
        page_number = getattr(ctx, "page_number", None)
        if page_number is None:
            rag_chunk = getattr(ctx, "rag_chunk", None)
            page_span = getattr(rag_chunk, "page_span", None) if rag_chunk else None
            if page_span is not None:
                page_number = getattr(page_span, "first_page", None)
        snippet = _trim_snippet(getattr(ctx, "text", None))
        citations.append(
            {
                "file_name": file_name,
                "page_number": page_number,
                "snippet": snippet,
            }
        )

    return _dedupe_citations(citations)


def _build_retrieval_prompt(profile: dict, user_query: str) -> str:
    """Build Step 1 prompt for ultra-terse grounded retrieval."""
    profile_json = json.dumps(profile, ensure_ascii=False, indent=2)
    return (
        "Search the indexed scheme PDFs in the File Search Store for this citizen profile and query. "
        "Return ONLY ultra-terse short bullet points: matched scheme name, key eligibility facts, "
        "thresholds/disqualifiers (with PASS/FAIL/NEEDS_VERIFICATION), exact required documents, "
        "and implementing authority. NEVER write full paragraphs or draft letters. "
        "If absent from the PDFs, output ONLY `NOT_IN_DOCUMENT`.\n\n"
        f"Citizen Profile:\n{profile_json}\n\n"
        f"Citizen Query:\n{user_query}\n"
    )


def _build_structuring_prompt(
    profile: dict,
    user_query: str,
    grounded_text: str,
    citations: list[dict[str, Any]],
    verified_documents: list[dict] | None = None,
) -> str:
    """Build Step 2 prompt for strict JSON structuring."""
    profile_json = json.dumps(profile, ensure_ascii=False, indent=2)
    snippets_text = "\n".join(
        f"- [{c.get('file_name')}, page={c.get('page_number')}]: {c.get('snippet')}"
        for c in citations
    ) or "(No PDF chunks retrieved)"

    proof_block = ""
    if verified_documents:
        proof_json = json.dumps(verified_documents, ensure_ascii=False, indent=2)
        proof_block = (
            "\nVERIFIED CITIZEN PROOF EVIDENCE (in-memory analysis of uploaded citizen documents):\n"
            f"{proof_json}\n\n"
            "PROOF RE-EVALUATION INSTRUCTIONS:\n"
            "- Re-evaluate every pending [NEEDS_VERIFICATION] / [CHECK] rule against the VERIFIED CITIZEN PROOF EVIDENCE above.\n"
            "- Flip rules directly confirmed by the proof evidence to [PASS] (mentioning the confirmed fact, never sensitive ID numbers).\n"
            "- Flip rules directly contradicted by the proof evidence (e.g., Commercial EB bill for a residential-only scheme, income above cap) to [FAIL].\n"
            "- Update the overall verdict (`ELIGIBLE` / `INELIGIBLE` / `NEEDS_VERIFICATION`) accordingly.\n"
            "- Reflect the verified supporting document evidence in both the English and Tamil explanations and drafted letters.\n"
        )

    return (
        "Convert the following Grounded Retrieval Findings into the exact EligibilityAssessment JSON. "
        "Keep both English and Tamil letters concise (3-4 formal sentences each) while preserving "
        "pure Tamil script hygiene and exact abstention rules.\n\n"
        f"Citizen Profile:\n{profile_json}\n\n"
        f"Citizen Query:\n{user_query}\n\n"
        f"Grounded Retrieval Findings:\n{grounded_text}\n\n"
        f"Retrieved PDF Snippets:\n{snippets_text}\n"
        f"{proof_block}"
    )


_AADHAAR_DIGITS_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")

_DOC_ANALYSIS_SYSTEM_INSTRUCTION = """You are a strict civic document verification analyst.

CRITICAL PRIVACY & GROUNDING GUARDRAILS:
1. Inspect each uploaded proof document purely for scheme eligibility verification.
2. NEVER output, echo, or transcribe sensitive government ID numbers (such as Aadhaar 12-digit numbers, PAN numbers, Voter ID, passport numbers, or bank account numbers). Redact/omit any ID numbers if visible on a scan.
3. Extract ONLY eligibility-relevant attributes: applicant/consumer name, address/district, tariff/connection category (e.g., Domestic LT-IA vs Commercial), stated income amount, trade/occupation, property/tax status, and certificate validity/issue date.
4. For unreadable, blank, or unrelated documents, set document_type to "Unreadable / Unrelated Document", confidence to "low", and explain clearly in rule_impact.
5. Return strictly one finding per uploaded file in the exact order provided, preserving the exact original filename."""


def _redact_sensitive_ids(text: str) -> str:
    """Strip any accidentally echoed 12-digit Aadhaar or PAN patterns."""
    if not text:
        return text
    cleaned = _AADHAAR_DIGITS_RE.sub("[REDACTED_ID]", text)
    cleaned = _PAN_RE.sub("[REDACTED_ID]", cleaned)
    return cleaned


def analyze_citizen_documents(
    files: list[tuple[str, bytes, str]],
    scheme_name: str,
    pending_rules: list[str],
    status_callback: Callable[[str], None] | None = None,
) -> list[dict]:
    """Analyze citizen proof files strictly in memory using Gemini multimodal Parts.

    Args:
        files: List of ``(filename, file_bytes, mime_type)`` tuples.
        scheme_name: Matched scheme name being verified.
        pending_rules: List of pending rule strings requiring proof verification.
        status_callback: Optional callable invoked with progress status strings.

    Returns:
        List of finding dicts (one per file) with ``filename``, ``document_type``,
        ``verified_facts``, ``rule_impact``, and ``confidence``.
    """
    if not files:
        return []

    rules_block = "\n".join(f"- {r}" for r in pending_rules) if pending_rules else "- General eligibility proof verification"
    contents: list[Any] = [
        (
            f"Matched Scheme: {scheme_name or 'Government Scheme'}\n\n"
            f"Pending Rules to Verify:\n{rules_block}\n\n"
            f"Analyze the {len(files)} attached citizen proof file(s) below and return one JSON finding per file."
        )
    ]
    for idx, (filename, file_bytes, mime_type) in enumerate(files, start=1):
        contents.append(f"File {idx} filename: {filename} (mime_type: {mime_type})")
        contents.append(types.Part.from_bytes(data=file_bytes, mime_type=mime_type))

    client = get_client()
    schema = DocumentAnalysisResult.model_json_schema()
    raw_json = ""
    last_failover_exc: Exception | None = None

    for model_name in FALLBACK_MODELS:
        try:
            _notify(
                status_callback,
                f"Analyzing {len(files)} supporting proof document(s) ({model_name})...",
            )
            doc_config = types.GenerateContentConfig(
                system_instruction=_DOC_ANALYSIS_SYSTEM_INSTRUCTION,
                max_output_tokens=1400,
                temperature=0.0,
                thinking_config=_get_thinking_config(model_name),
                response_mime_type="application/json",
                response_json_schema=schema,
            )
            resp = _call_with_network_retry(
                client.models.generate_content,
                model=model_name,
                contents=contents,
                config=doc_config,
                status_callback=status_callback,
            )
            raw_json = getattr(resp, "text", None) or ""
            if not raw_json.strip():
                raise RuntimeError(f"Document analysis returned empty JSON on {model_name}.")
            break
        except Exception as exc:
            if _is_failover_error(exc):
                last_failover_exc = exc
                _notify(
                    status_callback,
                    f"Model {model_name} rate-limited/unavailable; failing over to next model...",
                )
                print(
                    f"[rag_engine] Rate/availability error on '{model_name}', failing over to next model...",
                    flush=True,
                )
                continue
            raise
    else:
        raise RuntimeError(
            f"All fallback models failed due to 429/503: {FALLBACK_MODELS}"
        ) from last_failover_exc

    parsed = DocumentAnalysisResult.model_validate_json(raw_json)
    findings: list[dict] = []
    for idx, item in enumerate(parsed.findings):
        orig_name = files[idx][0] if idx < len(files) else item.filename
        findings.append(
            {
                "filename": orig_name or item.filename,
                "document_type": _redact_sensitive_ids(item.document_type),
                "verified_facts": [_redact_sensitive_ids(f) for f in item.verified_facts],
                "rule_impact": _redact_sensitive_ids(item.rule_impact),
                "confidence": item.confidence,
            }
        )

    # Ensure strictly one dict per input file even if model returned fewer items
    while len(findings) < len(files):
        missing_name = files[len(findings)][0]
        findings.append(
            {
                "filename": missing_name,
                "document_type": "Unreadable / Unrelated Document",
                "verified_facts": [],
                "rule_impact": "No eligibility-relevant facts could be extracted from this file.",
                "confidence": "low",
            }
        )

    return findings[: len(files)]


# ── Main Evaluation Entrypoint ───────────────────────────────────────────────


def evaluate_citizen(
    profile: dict,
    user_query: str,
    status_callback: Callable[[str], None] | None = None,
    verified_documents: list[dict] | None = None,
    on_stage_update: Callable[[str], None] | None = None,
) -> dict:
    """Evaluate citizen eligibility via a 2-step grounded retrieval + JSON structuring pipeline.

    Args:
        profile: Citizen profile dictionary.
        user_query: Citizen eligibility question in English or Tamil.
        status_callback: Optional callable invoked with progress status strings.
        verified_documents: Optional list of verified proof dicts from ``analyze_citizen_documents()``.
        on_stage_update: Optional callable invoked before Stage 1 and Stage 2.

    Returns:
        {
            "assessment": <EligibilityAssessment dict>,
            "citations": <list of citation dicts>,
            "model_used": <model name string>,
            "stage1_seconds": <float>,
            "stage2_seconds": <float>,
        }
    """
    store_name = load_store_name()
    client = get_client()
    schema = EligibilityAssessment.model_json_schema()

    raw_json = ""
    citations: list[dict[str, Any]] = []
    model_used = ""
    stage1_seconds = 0.0
    stage2_seconds = 0.0
    last_failover_exc: Exception | None = None

    for model_name in FALLBACK_MODELS:
        try:
            thinking_config = _get_thinking_config(model_name)

            # Step 1: Grounded Retrieval (File Search tool ONLY, no JSON schema)
            _notify(on_stage_update, "Searching official scheme PDFs...")
            _notify(
                status_callback,
                f"Stage 1: Searching scheme PDFs ({model_name})...",
            )
            s1_start = time.perf_counter()
            retrieval_config = types.GenerateContentConfig(
                system_instruction=RETRIEVAL_SYSTEM_INSTRUCTION,
                max_output_tokens=600,
                thinking_config=thinking_config,
                tools=[
                    types.Tool(
                        file_search=types.FileSearch(
                            file_search_store_names=[store_name]
                        )
                    )
                ],
            )
            retrieval_resp = _call_with_network_retry(
                client.models.generate_content,
                model=model_name,
                contents=_build_retrieval_prompt(profile, user_query),
                config=retrieval_config,
                status_callback=status_callback,
            )
            stage1_seconds = round(time.perf_counter() - s1_start, 2)
            grounded_text = getattr(retrieval_resp, "text", None) or ""
            if not grounded_text.strip():
                raise RuntimeError(f"Step 1 retrieval returned empty text on {model_name}.")

            citations = _extract_grounding_citations(retrieval_resp)

            # Step 2: Strict JSON Structuring (JSON schema ONLY, no File Search tool)
            _notify(
                on_stage_update,
                "Verifying eligibility rules & drafting bilingual letters...",
            )
            _notify(
                status_callback,
                f"Stage 2: Auditing rules & drafting bilingual letters ({model_name})...",
            )
            s2_start = time.perf_counter()
            structuring_config = types.GenerateContentConfig(
                system_instruction=STRUCTURING_SYSTEM_INSTRUCTION,
                max_output_tokens=1600,
                thinking_config=thinking_config,
                response_mime_type="application/json",
                response_json_schema=schema,
            )
            structuring_resp = _call_with_network_retry(
                client.models.generate_content,
                model=model_name,
                contents=_build_structuring_prompt(
                    profile,
                    user_query,
                    grounded_text,
                    citations,
                    verified_documents=verified_documents,
                ),
                config=structuring_config,
                status_callback=status_callback,
            )
            stage2_seconds = round(time.perf_counter() - s2_start, 2)
            raw_json = getattr(structuring_resp, "text", None) or ""
            if not raw_json.strip():
                raise RuntimeError(f"Step 2 structuring returned empty JSON on {model_name}.")

            model_used = model_name
            break
        except Exception as exc:
            if _is_failover_error(exc):
                last_failover_exc = exc
                _notify(
                    status_callback,
                    f"Model {model_name} rate-limited/unavailable; failing over to next model...",
                )
                print(
                    f"[rag_engine] Rate/availability error on '{model_name}', failing over to next model...",
                    flush=True,
                )
                continue
            raise
    else:
        raise RuntimeError(
            f"All fallback models failed due to 429/503: {FALLBACK_MODELS}"
        ) from last_failover_exc

    parsed_model = EligibilityAssessment.model_validate_json(raw_json)
    parsed_model = parsed_model.model_copy(
        update={
            "summary_ta": _sanitize_tamil_text(parsed_model.summary_ta),
            "letter_subject_ta": _sanitize_tamil_text(parsed_model.letter_subject_ta),
            "letter_body_ta": _sanitize_tamil_text(parsed_model.letter_body_ta),
        }
    )

    # Enforce clean abstention fields & clear irrelevant citations if NOT_IN_DOCUMENT
    if parsed_model.verdict == "NOT_IN_DOCUMENT":
        citations = []
        updates: dict[str, Any] = {
            "document_type": "NONE",
            "letter_subject_en": "",
            "letter_body_en": "",
            "letter_subject_ta": "",
            "letter_body_ta": "",
            "required_documents": [],
        }
        if "This document does not state that rule." not in parsed_model.abstention_note:
            updates["abstention_note"] = (
                "This document does not state that rule. / "
                "இந்த ஆவணத்தில் அந்த விதி குறிப்பிடப்படவில்லை."
            )
        parsed_model = parsed_model.model_copy(update=updates)

    return {
        "assessment": parsed_model.model_dump(),
        "citations": citations,
        "model_used": model_used,
        "stage1_seconds": stage1_seconds,
        "stage2_seconds": stage2_seconds,
    }


# ── Multimodal Citizen Intake ────────────────────────────────────────────────

_INTAKE_EXTRACTION_PROMPT = """Extract a structured citizen intake profile from the provided audio and/or text.

RULES:
1. `transcript`: Verbatim transcript of the spoken audio in the original spoken language (Tamil, English, or mixed), or the cleaned input text if text-only. Use pure Tamil script (தமிழ்) for Tamil words—never output Devanagari or Bengali characters.
2. `full_name`: Extract the citizen's full name if stated, else "".
3. `age`: Integer age if stated, else null.
4. `district`: Standardize any mentioned Tamil Nadu city, town, or district to "<District>, Tamil Nadu" (e.g., "Kovai" or "கோவை" -> "Coimbatore, Tamil Nadu", "ஈரோடு" -> "Erode, Tamil Nadu", "Trichy"/"திருச்சி" -> "Tiruchirappalli, Tamil Nadu"). If no district/city is mentioned, return "".
5. `occupation`: Short English or bilingual trade/occupation (e.g., "Carpenter (தச்சர்)", "Student", "Homemaker"), else "".
6. `annual_income`: Exact integer annual income in INR. Convert monthly income to annual automatically by multiplying by 12, and convert lakhs/thousands (e.g., "1.2 lakh" -> 120000, "ரூ. 10,000 மாதம்" -> 120000) into exact integer rupees. Return null if not mentioned.
7. `citizen_query`: Write a clean, self-contained eligibility question in the user's original language (Tamil or English), preserving ALL eligibility details mentioned (e.g., loan amount, family member already taking a loan, imported solar panels, government-employed spouse, trade details, etc.)."""


def extract_citizen_profile(
    audio_bytes: bytes | None = None,
    audio_mime: str = "audio/wav",
    raw_text: str | None = None,
    status_callback: Callable[[str], None] | None = None,
) -> dict:
    """Extract a structured ExtractedCitizenProfile from citizen audio and/or raw text.

    Args:
        audio_bytes: Raw audio bytes (e.g., WAV/MP3/OGG) from citizen voice input.
        audio_mime: MIME type for ``audio_bytes`` (defaults to ``"audio/wav"``).
        raw_text: Optional raw text input in Tamil or English.
        status_callback: Optional callable invoked with progress status strings.

    Returns:
        {
            "profile": <ExtractedCitizenProfile instance>,
            "model_used": <model name string>,
        }
    """
    has_audio = bool(audio_bytes)
    cleaned_text = raw_text.strip() if raw_text else ""
    if not has_audio and not cleaned_text:
        raise ValueError("Either audio_bytes or raw_text must be provided.")

    if has_audio:
        contents: Any = [
            _INTAKE_EXTRACTION_PROMPT,
            types.Part.from_bytes(data=audio_bytes, mime_type=audio_mime),
        ]
        if cleaned_text:
            contents.append(f"Additional Citizen Text:\n{cleaned_text}")
    else:
        contents = f"{_INTAKE_EXTRACTION_PROMPT}\n\nCitizen Input Text:\n{cleaned_text}"

    client = get_client()
    parsed_model: ExtractedCitizenProfile | None = None
    model_used = ""
    last_failover_exc: Exception | None = None

    for model_name in FALLBACK_MODELS:
        try:
            _notify(
                status_callback,
                f"Extracting citizen profile ({model_name})...",
            )
            intake_config = types.GenerateContentConfig(
                max_output_tokens=600,
                temperature=0.0,
                thinking_config=_get_thinking_config(model_name),
                response_mime_type="application/json",
                response_schema=ExtractedCitizenProfile,
            )
            resp = _call_with_network_retry(
                client.models.generate_content,
                model=model_name,
                contents=contents,
                config=intake_config,
                status_callback=status_callback,
            )
            raw_json = getattr(resp, "text", None) or ""
            if raw_json.strip():
                parsed_model = ExtractedCitizenProfile.model_validate_json(raw_json)
            else:
                parsed_attr = getattr(resp, "parsed", None)
                if isinstance(parsed_attr, ExtractedCitizenProfile):
                    parsed_model = parsed_attr
                elif isinstance(parsed_attr, dict):
                    parsed_model = ExtractedCitizenProfile.model_validate(parsed_attr)
                else:
                    raise RuntimeError(
                        f"Citizen profile extraction returned empty response on {model_name}."
                    )

            model_used = model_name
            break
        except Exception as exc:
            if _is_failover_error(exc):
                last_failover_exc = exc
                _notify(
                    status_callback,
                    f"Model {model_name} rate-limited/unavailable; failing over to next model...",
                )
                print(
                    f"[rag_engine] Rate/availability error on '{model_name}', failing over to next model...",
                    flush=True,
                )
                continue
            raise
    else:
        raise RuntimeError(
            f"All fallback models failed due to 429/503: {FALLBACK_MODELS}"
        ) from last_failover_exc

    parsed_model = parsed_model.model_copy(
        update={
            "transcript": _sanitize_tamil_text(parsed_model.transcript),
            "citizen_query": _sanitize_tamil_text(parsed_model.citizen_query),
        }
    )

    return {
        "profile": parsed_model,
        "model_used": model_used,
    }

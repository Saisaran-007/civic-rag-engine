"""
app.py – CivicRAG Bilingual Scheme & Document Engine (Streamlit 1.67 UI).

Single-screen civic workflow:
  - Sidebar: Indexed PDFs from store_config.json, File Search Store ID,
    model fallback chain badge, live PDF upload & indexing, and 4 demo presets.
  - Main Left: Citizen Intake Form.
  - Main Right: Grounded Decision, bilingual explanations, rule-by-rule checks,
    interactive document checklist, verified citations, letter previews, and
    in-memory .docx downloads (English, Tamil, Bilingual).
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

import streamlit as st

from doc_generator import build_letter_docx
from ingest import PDF_DIR, load_existing_config, poll_until_done, save_config
from rag_engine import FALLBACK_MODELS, evaluate_citizen, get_client

st.set_page_config(
    page_title="CivicRAG — Bilingual Scheme & Document Engine",
    layout="wide",
)

# ── Demo Presets ─────────────────────────────────────────────────────────────

DEMO_PRESETS: list[dict[str, Any]] = [
    {
        "label": "1. Eligible Case (TN UYEGP 2010 — EN)",
        "name": "Priya Dharshini",
        "age": 24,
        "district": "Coimbatore, Tamil Nadu",
        "occupation": "Unemployed B.E. Graduate",
        "income": 120000,
        "query": (
            "I am a 24-year-old unemployed B.E. graduate in Coimbatore with an annual "
            "family income of Rs. 1,20,000. I want a Rs. 2,50,000 service-sector loan "
            "to start a computer repair center under TN UYEGP. Am I eligible?"
        ),
    },
    {
        "label": "2. Disqualifier Case (PM Surya Ghar — EN)",
        "name": "Karthik Subramanian",
        "age": 38,
        "district": "Coimbatore, Tamil Nadu",
        "occupation": "Residential Homeowner",
        "income": 600000,
        "query": (
            "I am a 38-year-old homeowner in Coimbatore and want to install a 3 kW "
            "rooftop solar plant using imported Chinese solar panels. Am I eligible "
            "for the PM Surya Ghar subsidy?"
        ),
    },
    {
        "label": "3. Tamil Edge Case (PM Vishwakarma — தமிழ்)",
        "name": "Arun Kumar",
        "age": 26,
        "district": "Erode, Tamil Nadu",
        "occupation": "Carpenter (தச்சர்)",
        "income": 180000,
        "query": (
            "என் வயது 26, நான் தச்சர் (carpenter) வேலை செய்கிறேன், "
            "என் அப்பா ஏற்கனவே PM Vishwakarma கடன் வாங்கிவிட்டார். எனக்கும் கடன் கிடைக்குமா?"
        ),
    },
    {
        "label": "4. Abstention Trick Test (Out-of-Scope)",
        "name": "Meenakshi Sundaram",
        "age": 42,
        "district": "Madurai, Tamil Nadu",
        "occupation": "Homemaker",
        "income": 90000,
        "query": (
            "What is the exact monthly pension amount under Kalaignar Magalir Urimai Thogai?"
        ),
    },
]

VERDICT_STYLES: dict[str, tuple[str, str, str]] = {
    "ELIGIBLE": ("#ECFDF5", "#047857", "#A7F3D0"),
    "INELIGIBLE": ("#FEF2F2", "#B91C1C", "#FECACA"),
    "NEEDS_VERIFICATION": ("#FFFBEB", "#B45309", "#FDE68A"),
    "NOT_IN_DOCUMENT": ("#F3F4F6", "#374151", "#D1D5DB"),
}


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "citizen_name": "Priya Dharshini",
        "citizen_age": 24,
        "citizen_district": "Coimbatore, Tamil Nadu",
        "citizen_occupation": "Unemployed B.E. Graduate",
        "citizen_income": 120000,
        "citizen_query": "",
        "rag_result": None,
        "rag_profile": None,
        "rag_error": None,
        "eval_counter": 0,
        "eval_cache": {},
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _clear_previous_result() -> None:
    """Immediately clear stale result and error so the right panel resets."""
    st.session_state["rag_result"] = None
    st.session_state["rag_error"] = None


def _apply_preset(preset: dict[str, Any]) -> None:
    _clear_previous_result()
    st.session_state["citizen_name"] = preset["name"]
    st.session_state["citizen_age"] = preset["age"]
    st.session_state["citizen_district"] = preset["district"]
    st.session_state["citizen_occupation"] = preset["occupation"]
    st.session_state["citizen_income"] = preset["income"]
    st.session_state["citizen_query"] = preset["query"]


def _make_cache_key(profile: dict[str, Any], user_query: str) -> str:
    """Build a stable, normalized cache key from (profile, query)."""
    normalized = json.dumps(
        {"profile": profile, "query": user_query},
        sort_keys=True,
        ensure_ascii=False,
    )
    return normalized


def _render_verdict_banner(verdict: str, matched_scheme: str, model_used: str) -> None:
    bg, fg, border = VERDICT_STYLES.get(verdict, VERDICT_STYLES["NOT_IN_DOCUMENT"])
    safe_verdict = html.escape(verdict)
    safe_scheme = html.escape(matched_scheme)
    safe_model = html.escape(model_used or "unknown")
    st.markdown(
        f"""
        <div style="
            background-color: {bg};
            border: 1px solid {border};
            border-left: 6px solid {fg};
            border-radius: 8px;
            padding: 14px 18px;
            margin-bottom: 12px;
        ">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <span style="font-size:1.15rem; font-weight:700; color:{fg};">
                    Verdict: {safe_verdict}
                </span>
                <span style="
                    background-color:#FFFFFF;
                    color:{fg};
                    border:1px solid {border};
                    border-radius:999px;
                    padding:2px 10px;
                    font-size:0.8rem;
                    font-weight:600;
                ">
                    Model: {safe_model}
                </span>
            </div>
            <div style="margin-top:6px; font-size:0.95rem; color:#1F2937;">
                <strong>Matched Scheme:</strong> {safe_scheme}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_sidebar() -> None:
    with st.sidebar:
        st.header("Knowledge Base & Live Ingestion")

        config = load_existing_config() or {}
        store_name = config.get("file_search_store_name", "")
        uploaded_files: list[str] = config.get("uploaded_files", [])

        st.caption("File Search Store ID")
        st.code(store_name or "Not configured (run ingest.py)", language=None)

        st.caption("Automatic Gemini Fallback Chain")
        st.info(" -> ".join(FALLBACK_MODELS))

        st.subheader(f"Indexed Scheme PDFs ({len(uploaded_files)})")
        if uploaded_files:
            for fname in uploaded_files:
                st.markdown(f"- `{fname}`")
        else:
            st.warning("No indexed PDFs found in `store_config.json`.")

        st.divider()
        st.subheader("Upload New Scheme PDF")
        uploaded_pdf = st.file_uploader(
            "Select a scheme guideline PDF",
            type=["pdf"],
            key="sidebar_pdf_uploader",
        )
        if st.button("Index into Store", width="stretch", disabled=uploaded_pdf is None):
            if not store_name:
                st.error("Missing `file_search_store_name` in `store_config.json`. Run `ingest.py` first.")
            elif uploaded_pdf is not None:
                filename = Path(uploaded_pdf.name).name
                PDF_DIR.mkdir(parents=True, exist_ok=True)
                dest_path = PDF_DIR / filename
                dest_path.write_bytes(uploaded_pdf.getvalue())

                with st.spinner(f"Uploading and indexing '{filename}' into File Search Store..."):
                    try:
                        client = get_client()
                        operation = client.file_search_stores.upload_to_file_search_store(
                            file=str(dest_path),
                            file_search_store_name=store_name,
                            config={"display_name": filename},
                        )
                        poll_until_done(client, operation, filename)
                        updated_files = list(uploaded_files)
                        if filename not in updated_files:
                            updated_files.append(filename)
                        save_config(store_name, updated_files)
                        st.success(f"Indexed '{filename}' successfully.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Failed to index '{filename}': {exc}")

        st.divider()
        st.subheader("One-Click Demo Presets")
        for idx, preset in enumerate(DEMO_PRESETS):
            st.button(
                preset["label"],
                key=f"preset_btn_{idx}",
                width="stretch",
                on_click=_apply_preset,
                args=(preset,),
            )


def main() -> None:
    _init_session_state()

    st.title("CivicRAG — Bilingual Scheme & Document Engine")
    st.caption(
        "Grounded eligibility verification, Tamil/English explanations, "
        "policy citations, and print-ready .docx civic submissions."
    )

    _render_sidebar()

    col_left, col_right = st.columns([1, 1.35], gap="large")

    # ── Left Column: Citizen Intake Form ─────────────────────────────────────
    with col_left:
        st.subheader("Citizen Intake Form")
        st.text_input("Full Name", key="citizen_name")
        st.number_input("Age", min_value=1, max_value=120, step=1, key="citizen_age")
        st.text_input("District", key="citizen_district")
        st.text_input("Occupation / Trade", key="citizen_occupation")
        st.number_input(
            "Annual Family Income (₹)",
            min_value=0,
            step=10000,
            key="citizen_income",
        )
        st.text_area(
            "Citizen Query (English or தமிழ்)",
            key="citizen_query",
            height=150,
            placeholder="Describe the scheme, loan, or subsidy question in English or Tamil...",
        )

        force_fresh = st.checkbox("Force Fresh API Call", value=False)

        if st.button(
            "Analyze Eligibility & Draft Documents",
            type="primary",
            width="stretch",
        ):
            # Fix #1: Clear stale result/error immediately on click
            _clear_previous_result()

            query_text = st.session_state["citizen_query"].strip()
            if not query_text:
                st.warning("Please enter a citizen query (or select a Demo Preset in the sidebar).")
            else:
                profile = {
                    "name": st.session_state["citizen_name"].strip() or "Applicant",
                    "age": int(st.session_state["citizen_age"]),
                    "district": st.session_state["citizen_district"].strip(),
                    "occupation": st.session_state["citizen_occupation"].strip(),
                    "annual_family_income": int(st.session_state["citizen_income"]),
                }

                # Fix #3: Check session cache first
                cache_key = _make_cache_key(profile, query_text)
                cache: dict[str, Any] = st.session_state["eval_cache"]

                if not force_fresh and cache_key in cache:
                    # Serve from cache
                    st.session_state["rag_result"] = cache[cache_key]
                    st.session_state["rag_profile"] = profile
                    st.session_state["rag_error"] = None
                    st.session_state["eval_counter"] += 1
                    st.session_state["_cache_hit"] = True
                else:
                    # Fix #2: Live Agent Status Tracker with st.status
                    with st.status("Running CivicRAG 2-Stage Pipeline...", expanded=True) as status:
                        try:
                            def _status_callback(msg: str) -> None:
                                st.write(msg)

                            result = evaluate_citizen(
                                profile,
                                query_text,
                                status_callback=_status_callback,
                            )
                            st.session_state["rag_result"] = result
                            st.session_state["rag_profile"] = profile
                            st.session_state["rag_error"] = None
                            st.session_state["eval_counter"] += 1
                            st.session_state["_cache_hit"] = False

                            # Update cache with fresh result
                            cache[cache_key] = result

                            status.update(
                                label="Analysis complete",
                                state="complete",
                                expanded=False,
                            )
                        except Exception as exc:
                            st.session_state["rag_result"] = None
                            st.session_state["rag_error"] = str(exc)
                            status.update(
                                label="Analysis failed",
                                state="error",
                                expanded=True,
                            )

    # ── Right Column: Grounded Decision & Automated Workflow ─────────────────
    with col_right:
        st.subheader("Grounded Decision & Automated Workflow")

        # Show stored error cleanly (no raw traceback)
        stored_error = st.session_state.get("rag_error")
        if stored_error:
            st.error(f"⚠️ Evaluation failed: {stored_error}")
            return

        result = st.session_state.get("rag_result")
        saved_profile = st.session_state.get("rag_profile") or {}

        if not result:
            st.info(
                "Fill out the Citizen Intake Form (or click a Demo Preset in the sidebar) "
                "and press **Analyze Eligibility & Draft Documents**."
            )
            return

        # Show cache-hit badge if applicable
        if st.session_state.get("_cache_hit"):
            st.markdown(
                '<span style="'
                "background-color:#E0E7FF;"
                "color:#3730A3;"
                "border-radius:999px;"
                "padding:3px 12px;"
                "font-size:0.78rem;"
                "font-weight:600;"
                '">'
                "✓ Cached run — 0 API calls"
                "</span>",
                unsafe_allow_html=True,
            )

        assessment = result["assessment"]
        citations = result.get("citations") or []
        model_used = result.get("model_used", "")
        verdict = assessment.get("verdict", "NOT_IN_DOCUMENT")

        _render_verdict_banner(
            verdict=verdict,
            matched_scheme=assessment.get("matched_scheme", "None / Out of Scope"),
            model_used=model_used,
        )

        abstention_note = (assessment.get("abstention_note") or "").strip()
        if abstention_note:
            st.warning(abstention_note)

        # Bilingual Explanations
        tab_en, tab_ta = st.tabs(["English Explanation", "தமிழ் விளக்கம் (Tamil)"])
        with tab_en:
            st.write(assessment.get("summary_en", ""))
        with tab_ta:
            st.write(assessment.get("summary_ta", ""))

        # Rule-by-Rule Verification
        rule_checks = assessment.get("rule_checks") or []
        if rule_checks:
            st.markdown("#### Rule-by-Rule Verification")
            for rc in rule_checks:
                if "[PASS]" in rc:
                    st.markdown(f"- :green[**[PASS]**] {rc.replace('[PASS]', '').strip()}")
                elif "[FAIL]" in rc:
                    st.markdown(f"- :red[**[FAIL]**] {rc.replace('[FAIL]', '').strip()}")
                else:
                    st.markdown(f"- :orange[**[CHECK]**] {rc}")

        # Interactive Required Documents Checklist
        req_docs = assessment.get("required_documents") or []
        if req_docs:
            st.markdown("#### Required Documents Checklist")
            eval_id = st.session_state.get("eval_counter", 0)
            for idx, doc_name in enumerate(req_docs):
                st.checkbox(doc_name, key=f"doc_check_{eval_id}_{idx}")

        # Verified Policy Citations
        with st.expander(f"Verified Policy Citations ({len(citations)})", expanded=bool(citations)):
            if citations:
                for idx, c in enumerate(citations, start=1):
                    fname = c.get("file_name") or "Unknown PDF"
                    page = c.get("page_number")
                    page_str = f"Page {page}" if page is not None else "Page N/A"
                    snippet = c.get("snippet") or ""
                    st.markdown(f"**[{idx}] {fname}** — `{page_str}`")
                    if snippet:
                        st.caption(f"> {snippet}")
            else:
                st.caption("No grounded PDF citations available for this response.")

        # Letter Previews & .docx Downloads
        letter_en = (assessment.get("letter_body_en") or "").strip()
        letter_ta = (assessment.get("letter_body_ta") or "").strip()

        if verdict != "NOT_IN_DOCUMENT" and (letter_en or letter_ta):
            st.markdown("#### Drafted Civic Submission Letters")
            prev_en, prev_ta = st.tabs(["English Letter Preview", "தமிழ் கடிதம் (Tamil Preview)"])
            with prev_en:
                if assessment.get("letter_subject_en"):
                    st.markdown(f"**Subject:** {assessment['letter_subject_en']}")
                st.text(letter_en)
            with prev_ta:
                if assessment.get("letter_subject_ta"):
                    st.markdown(f"**பொருள்:** {assessment['letter_subject_ta']}")
                st.text(letter_ta)

            docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            en_bytes = build_letter_docx(saved_profile, assessment, citations, "en")
            ta_bytes = build_letter_docx(saved_profile, assessment, citations, "ta")
            bi_bytes = build_letter_docx(saved_profile, assessment, citations, "bilingual")

            dl_col1, dl_col2, dl_col3 = st.columns(3)
            with dl_col1:
                st.download_button(
                    "Download English (.docx)",
                    data=en_bytes,
                    file_name="civic_submission_en.docx",
                    mime=docx_mime,
                    on_click="ignore",
                    width="stretch",
                )
            with dl_col2:
                st.download_button(
                    "Download Tamil (.docx)",
                    data=ta_bytes,
                    file_name="civic_submission_ta.docx",
                    mime=docx_mime,
                    on_click="ignore",
                    width="stretch",
                )
            with dl_col3:
                st.download_button(
                    "Download Bilingual Packet (.docx)",
                    data=bi_bytes,
                    file_name="civic_submission_bilingual.docx",
                    mime=docx_mime,
                    on_click="ignore",
                    width="stretch",
                )


if __name__ == "__main__":
    main()

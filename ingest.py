"""
ingest.py – Upload PDFs to a Gemini File Search Store.

Reads every .pdf in the local pdfs/ folder, creates (or reuses) a File Search
Store backed by gemini-embedding-2, uploads each PDF, waits for processing,
and writes store_config.json so the backend can reference the same store later.

Resumable: if store_config.json already exists, reuses the existing store and
skips files that were already uploaded.
"""

import datetime
import json
import os
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

# ── Configuration ────────────────────────────────────────────────────────────

PROJECT_DIR = Path(__file__).resolve().parent
PDF_DIR = PROJECT_DIR / "pdfs"
CONFIG_PATH = PROJECT_DIR / "store_config.json"
STORE_DISPLAY_NAME = "civic-schemes-store"
EMBEDDING_MODEL = "models/gemini-embedding-2"
METADATA_MODEL = "gemini-3.1-flash-lite"
POLL_INTERVAL = 5   # seconds between status checks
MAX_POLL_RETRIES = 5  # retries on transient network errors during polling


def poll_until_done(client, operation, filename: str) -> None:
    """Poll an operation until done, with retry on transient network errors."""
    retries = 0
    while not operation.done:
        print(f"  ⏳ Processing '{filename}' … (waiting {POLL_INTERVAL}s)")
        time.sleep(POLL_INTERVAL)
        try:
            operation = client.operations.get(operation)
            retries = 0  # reset on success
        except Exception as e:
            retries += 1
            if retries > MAX_POLL_RETRIES:
                raise
            print(f"  ⚠ Network error (attempt {retries}/{MAX_POLL_RETRIES}): {e}")
            time.sleep(POLL_INTERVAL * retries)  # back off


def load_existing_config() -> dict | None:
    """Load store_config.json if it exists, for resume support."""
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
    return None


def extract_scheme_metadata(pdf_path: str, client=None) -> dict[str, Any]:
    """Extract bilingual title, department, validity date, and status from a PDF.

    Uses ``gemini-3.1-flash-lite`` with JSON output and never raises so PDF
    ingestion always succeeds (falling back to status ``"indexed"``).
    """
    path_obj = Path(pdf_path)
    clean_stem = path_obj.stem.replace("_", " ").replace("-", " ").strip() or path_obj.name
    fallback: dict[str, Any] = {
        "title_en": clean_stem,
        "title_ta": clean_stem,
        "department_en": "Indexed Policy · Custom PDF",
        "department_ta": "பதிவான கொள்கை · புதிய PDF",
        "valid_until": None,
        "status": "indexed",
    }

    try:
        if client is None:
            load_dotenv(PROJECT_DIR / ".env")
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                return fallback
            client = genai.Client(api_key=api_key)

        pdf_bytes = path_obj.read_bytes()
        today_str = datetime.date.today().isoformat()
        prompt = (
            "Analyze this government scheme or policy PDF and extract metadata as a JSON object "
            "with exact keys: title_en, title_ta, department_en, department_ta, valid_until, status.\n"
            f"Today's date is {today_str}.\n"
            "Rules:\n"
            "- title_en: Concise official scheme title in English.\n"
            "- title_ta: Concise natural translation of the scheme title in Tamil.\n"
            "- department_en: Issuing government level & department in English (e.g. 'Central · Energy' or 'Tamil Nadu · Entrepreneurship').\n"
            "- department_ta: Issuing government level & department in Tamil.\n"
            "- valid_until: Closing/expiry/last application date as 'YYYY-MM-DD' if explicitly stated, "
            "'Ongoing' if explicitly ongoing/permanent/valid with no expiry, or null if no validity period is stated.\n"
            "- status: 'closed' if expired or valid_until is before today, 'active' if Ongoing or valid_until is today or in the future, "
            "or 'indexed' if undated/unclear."
        )

        response = client.models.generate_content(
            model=METADATA_MODEL,
            contents=[
                types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
                prompt,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            return fallback

        parsed = json.loads(raw_text)
        if isinstance(parsed, list) and parsed:
            parsed = parsed[0]
        if not isinstance(parsed, dict):
            return fallback

        title_en = str(parsed.get("title_en") or "").strip() or clean_stem
        title_ta = str(parsed.get("title_ta") or "").strip() or title_en
        dept_en = str(parsed.get("department_en") or "").strip() or fallback["department_en"]
        dept_ta = str(parsed.get("department_ta") or "").strip() or fallback["department_ta"]

        raw_valid = parsed.get("valid_until")
        valid_until: str | None = None
        status = "indexed"

        if isinstance(raw_valid, str):
            val_clean = raw_valid.strip()
            if val_clean.lower() in ("", "null", "none", "n/a", "unspecified"):
                valid_until = None
            elif val_clean.lower() == "ongoing":
                valid_until = "Ongoing"
                status = "active"
            else:
                try:
                    parsed_date = datetime.date.fromisoformat(val_clean[:10])
                    valid_until = parsed_date.isoformat()
                    status = "closed" if parsed_date < datetime.date.today() else "active"
                except ValueError:
                    valid_until = None

        if valid_until is None:
            raw_status = str(parsed.get("status") or "").strip().lower()
            if raw_status == "closed":
                status = "closed"
            elif raw_status == "active":
                status = "active"
            else:
                status = "indexed"

        return {
            "title_en": title_en,
            "title_ta": title_ta,
            "department_en": dept_en,
            "department_ta": dept_ta,
            "valid_until": valid_until,
            "status": status,
        }
    except Exception:
        return fallback


def save_config(
    store_name: str,
    uploaded_files: list[str],
    scheme_metadata: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Write store_config.json."""
    if scheme_metadata is None:
        existing = load_existing_config() or {}
        scheme_metadata = existing.get("scheme_metadata") or {}

    config: dict[str, Any] = {
        "file_search_store_name": store_name,
        "display_name": STORE_DISPLAY_NAME,
        "embedding_model": EMBEDDING_MODEL,
        "uploaded_files": uploaded_files,
    }
    if scheme_metadata:
        config["scheme_metadata"] = scheme_metadata

    CONFIG_PATH.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    # 1. Load API key and initialise client
    load_dotenv(PROJECT_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("ERROR: GEMINI_API_KEY not found in .env")

    client = genai.Client(api_key=api_key)
    print("✓ Gemini client initialised.\n")

    # 2. Collect PDF files
    if not PDF_DIR.exists():
        raise SystemExit(f"ERROR: '{PDF_DIR}' directory not found. Create it and add your PDFs.")

    pdf_files = sorted(PDF_DIR.glob("*.pdf"))
    if not pdf_files:
        raise SystemExit(f"ERROR: No .pdf files found in '{PDF_DIR}/'.")

    print(f"Found {len(pdf_files)} PDF(s) in '{PDF_DIR}/':")
    for f in pdf_files:
        print(f"  • {f.name}")
    print()

    # 3. Create or reuse a File Search Store
    existing = load_existing_config()
    already_uploaded: list[str] = []
    scheme_metadata: dict[str, dict[str, Any]] = {}

    if existing and existing.get("file_search_store_name"):
        store_name = existing["file_search_store_name"]
        already_uploaded = existing.get("uploaded_files", [])
        scheme_metadata = dict(existing.get("scheme_metadata") or {})
        print(f"Resuming with existing store: {store_name}")
        print(f"  Already uploaded: {len(already_uploaded)} file(s)\n")
    else:
        print(f"Creating File Search Store '{STORE_DISPLAY_NAME}' …")
        file_search_store = client.file_search_stores.create(
            config={
                "display_name": STORE_DISPLAY_NAME,
                "embedding_model": EMBEDDING_MODEL,
            }
        )
        store_name = file_search_store.name
        print(f"✓ Store created: {store_name}\n")

    # 4. Upload each PDF and wait for processing
    uploaded_files = list(already_uploaded)
    pending = [p for p in pdf_files if p.name not in already_uploaded]

    if not pending:
        print("All files already uploaded. Checking metadata...")
    else:
        print(f"{len(pending)} file(s) to upload:\n")

    for i, pdf_path in enumerate(pending, start=1):
        filename = pdf_path.name
        print(f"[{i}/{len(pending)}] Uploading '{filename}' …")

        operation = client.file_search_stores.upload_to_file_search_store(
            file=str(pdf_path),
            file_search_store_name=store_name,
            config={"display_name": filename},
        )

        # Poll until done (with retry on transient errors)
        poll_until_done(client, operation, filename)

        print(f"  ✓ '{filename}' uploaded and indexed.")
        uploaded_files.append(filename)

        # Extract scheme metadata (fault-tolerant)
        meta = extract_scheme_metadata(str(pdf_path), client=client)
        scheme_metadata[filename] = meta
        print(f"  ✓ Metadata extracted: status={meta.get('status')}, valid_until={meta.get('valid_until')}")

        # Save after each file so progress is never lost
        save_config(store_name, uploaded_files, scheme_metadata)

    # Backfill metadata for any previously uploaded files missing from scheme_metadata
    for pdf_path in pdf_files:
        if pdf_path.name in uploaded_files and pdf_path.name not in scheme_metadata:
            print(f"Extracting metadata for existing PDF '{pdf_path.name}' …")
            scheme_metadata[pdf_path.name] = extract_scheme_metadata(str(pdf_path), client=client)

    print(f"\nAll {len(uploaded_files)} file(s) uploaded successfully.\n")

    # 5. Final save
    save_config(store_name, uploaded_files, scheme_metadata)
    print(f"✓ Store config saved to '{CONFIG_PATH}'.")
    print(f"  Store name: {store_name}")
    print("  Done! Your backend can now use this store for RAG queries.")


if __name__ == "__main__":
    main()

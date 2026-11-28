"""
ingest.py – Upload PDFs to a Gemini File Search Store.

Reads every .pdf in the local pdfs/ folder, creates (or reuses) a File Search
Store backed by gemini-embedding-2, uploads each PDF, waits for processing,
and writes store_config.json so the backend can reference the same store later.

Resumable: if store_config.json already exists, reuses the existing store and
skips files that were already uploaded.
"""

import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai

# ── Configuration ────────────────────────────────────────────────────────────

PROJECT_DIR = Path(__file__).resolve().parent
PDF_DIR = PROJECT_DIR / "pdfs"
CONFIG_PATH = PROJECT_DIR / "store_config.json"
STORE_DISPLAY_NAME = "civic-schemes-store"
EMBEDDING_MODEL = "models/gemini-embedding-2"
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


def save_config(store_name: str, uploaded_files: list[str]) -> None:
    """Write store_config.json."""
    config = {
        "file_search_store_name": store_name,
        "display_name": STORE_DISPLAY_NAME,
        "embedding_model": EMBEDDING_MODEL,
        "uploaded_files": uploaded_files,
    }
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")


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

    if existing and existing.get("file_search_store_name"):
        store_name = existing["file_search_store_name"]
        already_uploaded = existing.get("uploaded_files", [])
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
        print("All files already uploaded. Nothing to do.")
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

        # Save after each file so progress is never lost
        save_config(store_name, uploaded_files)

    print(f"\nAll {len(uploaded_files)} file(s) uploaded successfully.\n")

    # 5. Final save
    save_config(store_name, uploaded_files)
    print(f"✓ Store config saved to '{CONFIG_PATH}'.")
    print(f"  Store name: {store_name}")
    print("  Done! Your backend can now use this store for RAG queries.")


if __name__ == "__main__":
    main()

"""
app.py – CivicRAG Bilingual Scheme & Document Engine (Streamlit 1.67 UI).

Two-state frontier-AI civic workspace:
  - Sidebar: Indexed PDFs from store_config.json, File Search Store ID,
    model fallback chain badge, live PDF upload & indexing, and 4 demo presets.
  - Home State (when no active verdict exists):
      1. Top header (CivicRAG + subtitle + English | தமிழ் switcher).
      2. Unified single-bar st.chat_input (Text + Voice + PDF Upload) inside a
         bordered Civic Teal container.
      3. Compact "Try asking" row of 4 clickable starter query chips.
      4. "Active Schemes" directory card dynamically reflecting all indexed PDFs.
  - Results State (when an active verdict or error exists):
      - Left column: Compact follow-up st.chat_input, "New Check" reset button,
        "Understood Details" summary strip, and collapsible "Review / Edit Citizen
        Details" drawer (38 TN districts, monthly/yearly income helper, Re-check).
      - Right column: Grounded Verdict banner, Tamil-first bilingual explanation
        tabs, on-demand cached gTTS playback, rule-by-rule badges, interactive
        document checklist, verified policy citations, letter previews, and
        in-memory .docx downloads (English, Tamil, Bilingual).
"""

from __future__ import annotations

import datetime
import hashlib
import html
import io
import json
import re
import textwrap
import time
from pathlib import Path
from typing import Any

from gtts import gTTS
import streamlit as st

from doc_generator import build_letter_docx
from ingest import (
    PDF_DIR,
    extract_scheme_metadata,
    load_existing_config,
    poll_until_done,
    save_config,
)
from rag_engine import (
    FALLBACK_MODELS,
    analyze_citizen_documents,
    evaluate_citizen,
    extract_citizen_profile,
    get_client,
)

st.set_page_config(
    page_title="CivicRAG — Bilingual Scheme & Document Engine",
    page_icon=":material/account_balance:",
    layout="wide",
)

# ── Bilingual UI Dictionary ──────────────────────────────────────────────────

UI_TEXT: dict[str, dict[str, str]] = {
    "en": {
        # Page chrome
        "page_title": "CivicRAG — Bilingual Scheme & Document Engine",
        "page_subtitle": (
            "Grounded eligibility verification, Tamil/English explanations, "
            "policy citations, and print-ready .docx civic submissions."
        ),
        # Sidebar
        "sidebar_kb_heading": "Knowledge Base & Live Ingestion",
        "sidebar_store_id": "File Search Store ID",
        "sidebar_store_missing": "Not configured (run ingest.py)",
        "sidebar_fallback_chain": "Automatic Gemini Fallback Chain",
        "sidebar_indexed_pdfs": "Indexed Scheme PDFs",
        "sidebar_no_pdfs": "No indexed PDFs found in `store_config.json`.",
        "sidebar_upload_heading": "Upload New Scheme PDF",
        "sidebar_upload_label": "Select a scheme guideline PDF",
        "sidebar_index_btn": "Index into Store",
        "sidebar_index_missing": "Missing `file_search_store_name` in `store_config.json`. Run `ingest.py` first.",
        "sidebar_indexing": "Uploading and indexing '{filename}' into File Search Store...",
        "sidebar_indexed_ok": "Indexed '{filename}' successfully.",
        "sidebar_index_fail": "Failed to index '{filename}': {error}",
        "sidebar_presets_heading": "One-Click Demo Cases",
        "system_info_expander": "System & Model Info",
        # Unified input bar & Home state
        "unified_input_heading": "Ask, Speak, or Upload a Scheme PDF",
        "unified_input_subheading": (
            "Type your question in English or Tamil, record your voice, "
            "or attach a scheme PDF in one bar."
        ),
        "unified_input_placeholder": (
            "Ask about a scheme, record voice, or attach a PDF "
            "(e.g. I am Arun from Erode, age 26, carpenter...)"
        ),
        "followup_input_placeholder": "Ask a follow-up, speak, or attach a scheme PDF...",
        "try_asking_heading": "Try asking",
        "active_schemes_heading": "Active Schemes",
        "active_schemes_subheading": "Verified policy guidelines currently indexed in the knowledge base",
        "scheme_status_active": "Active",
        "scheme_status_indexed": "Indexed",
        "scheme_status_closed": "Closed",
        "closed_schemes_heading": "Closed / Archived Schemes",
        "closed_schemes_subheading": "Expired or past-deadline policy documents kept for reference",
        "scheme_ask_btn": "Ask",
        "no_schemes_home": (
            "No scheme PDFs indexed yet. Attach a PDF in the bar above "
            "or upload one from the sidebar."
        ),
        "btn_new_check": "New Check",
        "pdf_ingest_success": "Indexed '{filename}' into Knowledge Base.",
        # Top-bar Profile & Dialogs
        "profile_btn_empty": "My Profile",
        "profile_modal_title": "Citizen Profile",
        "profile_modal_subtitle": "Save your details once to reuse across any scheme check.",
        "btn_save_profile": "Save Profile",
        "btn_save_recheck": "Save & Re-check",
        "btn_clear_profile": "Clear Profile",
        "profile_saved_toast": "Citizen profile saved.",
        "profile_cleared_toast": "Citizen profile cleared.",
        "scheme_modal_title": "Check Eligibility — {scheme_title}",
        "scheme_modal_hint": "Enter your details below so CivicRAG can verify eligibility rules accurately.",
        "btn_check_eligibility": "Check Eligibility",
        "age_help_text": "0 = not specified",
        "district_other_placeholder": "e.g. Puducherry",
        # Understood Details strip
        "understood_heading": "Understood Details",
        "understood_transcript": "Heard",
        "understood_name": "Name",
        "understood_age": "Age",
        "understood_district": "District",
        "understood_occupation": "Occupation",
        "understood_income": "Annual Income",
        "understood_unspecified": "Not mentioned",
        # Collapsible details drawer
        "details_expander": "Review / Edit Citizen Details",
        # Citizen Intake Form (inside drawer)
        "form_heading": "Citizen Intake Form",
        "label_name": "Full Name",
        "label_age": "Age",
        "label_district": "District",
        "label_district_other": "Specify District / State",
        "label_occupation": "Occupation / Trade",
        "label_income": "Annual Family Income (₹)",
        "label_query": "Citizen Query (English or தமிழ்)",
        "placeholder_query": "Describe the scheme, loan, or subsidy question in English or Tamil...",
        "btn_analyze": "Re-check with Edited Details",
        "chk_force_fresh": "Force Fresh API Call",
        "warn_empty_query": "Please enter a citizen query (or select a Demo Case in the sidebar).",
        # Income toggle
        "income_toggle_monthly": "Monthly (₹/mo)",
        "income_toggle_yearly": "Yearly (₹/yr)",
        "income_annual_display": "= ₹{amount:,} / year",
        # Right panel
        "right_heading": "Grounded Decision & Automated Workflow",
        "eval_fail": "Evaluation failed: {error}",
        "cache_badge": "Cached run — 0 API calls",
        "verdict_label": "Verdict",
        "matched_scheme_label": "Matched Scheme",
        "model_label": "Model",
        "tab_en_explanation": "English Explanation",
        "tab_ta_explanation": "தமிழ் விளக்கம் (Tamil)",
        "rule_check_heading": "Rule-by-Rule Verification",
        "req_docs_heading": "Required Documents Checklist",
        "citations_heading": "Verified Policy Citations",
        "citations_none": "No grounded PDF citations available for this response.",
        "letters_heading": "Drafted Civic Submission Letters",
        "tab_en_letter": "English Letter Preview",
        "tab_ta_letter": "தமிழ் கடிதம் (Tamil Preview)",
        "subject_label": "Subject",
        "subject_label_ta": "பொருள்",
        # Download buttons – short labels to avoid clipping
        "dl_en": "English (.docx)",
        "dl_ta": "Tamil (.docx)",
        "dl_bi": "Bilingual (.docx)",
        # Status tracker
        "status_running": "Running CivicRAG 2-Stage Pipeline...",
        "status_extracting": "Extracting citizen profile from your input...",
        "status_verifying": "Verifying scheme rules & policy letters...",
        "status_complete": "Analysis complete",
        "status_failed": "Analysis failed",
        "toast_analyzing": "Analyzing your request...",
        "stage_searching_pdfs": "1/2 Searching indexed scheme PDFs...",
        "stage_verifying_rules": "2/2 Verifying rules & drafting letters...",
        "stage_analyzing_proofs": "Analyzing uploaded proof documents...",
        # Supporting proof verification
        "proof_uploader_heading": "Upload Supporting Proof Documents",
        "proof_uploader_expander": "Attach Supporting Proof Documents (Optional)",
        "proof_privacy_caption": (
            "Files are analyzed strictly in memory for this session only and are never stored. "
            "Please mask or avoid uploading sensitive ID numbers like Aadhaar."
        ),
        "proof_uploader_label": "Select proof files (PDF, PNG, JPG, JPEG, WEBP — max 10 MB each)",
        "btn_verify_docs": "Verify Uploaded Documents",
        "proof_findings_heading": "Verified Document Findings",
        "btn_clear_proofs": "Clear Proofs",
        "proof_confidence_label": "Confidence",
        "proof_impact_label": "Eligibility Impact",
        "proof_no_files_warn": "Please upload at least one supporting document first.",
        "proof_verified_toast": "Supporting documents verified and eligibility updated.",
        "proof_cleared_toast": "Uploaded proof findings cleared.",
        # Voice-out (TTS)
        "btn_listen_ta": "தமிழில் ஒலிவடிவில் கேளுங்கள்",
        "btn_listen_en": "Listen in English",
        "tts_warning": (
            "Voice playback is temporarily unavailable (rate-limited or offline). / "
            "குரல் இயக்கம் தற்காலிகமாக கிடைக்கவில்லை."
        ),
        "tts_audio_alt_ta": "Tamil voice summary of the eligibility verdict",
        "tts_audio_alt_en": "English voice summary of the eligibility verdict",
    },
    "ta": {
        # Page chrome
        "page_title": "CivicRAG — இருமொழி திட்ட & ஆவண மையம்",
        "page_subtitle": (
            "ஆதாரப்பூர்வ தகுதி சரிபார்ப்பு, தமிழ்/ஆங்கில விளக்கங்கள், "
            "கொள்கை மேற்கோள்கள், மற்றும் அச்சிடக்கூடிய .docx விண்ணப்பங்கள்."
        ),
        # Sidebar
        "sidebar_kb_heading": "அறிவுத் தளம் & நேரடி ஏற்றம்",
        "sidebar_store_id": "File Search Store ID",
        "sidebar_store_missing": "அமைக்கப்படவில்லை (ingest.py இயக்கவும்)",
        "sidebar_fallback_chain": "Gemini மாற்று மாடல் வரிசை",
        "sidebar_indexed_pdfs": "பதிவான திட்ட PDFகள்",
        "sidebar_no_pdfs": "`store_config.json`-ல் PDFகள் எதுவும் பதிவாகவில்லை.",
        "sidebar_upload_heading": "புதிய திட்ட PDF பதிவேற்றம்",
        "sidebar_upload_label": "திட்ட வழிகாட்டி PDF ஐ தேர்ந்தெடுக்கவும்",
        "sidebar_index_btn": "Store-ல் பதிவு செய்",
        "sidebar_index_missing": "`store_config.json`-ல் `file_search_store_name` இல்லை. முதலில் `ingest.py` இயக்கவும்.",
        "sidebar_indexing": "'{filename}' ஐ File Search Store-ல் பதிவேற்றுகிறது...",
        "sidebar_indexed_ok": "'{filename}' வெற்றிகரமாக பதிவு செய்யப்பட்டது.",
        "sidebar_index_fail": "'{filename}' பதிவு தோல்வி: {error}",
        "sidebar_presets_heading": "ஒரே கிளிக் டெமோ மாதிரிகள்",
        "system_info_expander": "கணினி & மாடல் விவரங்கள்",
        # Unified input bar & Home state
        "unified_input_heading": "பேசுங்கள் அல்லது உங்கள் கேள்வியைக் கேளுங்கள்",
        "unified_input_subheading": (
            "தமிழ் அல்லது ஆங்கிலத்தில் தட்டச்சு செய்யுங்கள், குரலில் பேசுங்கள், "
            "அல்லது திட்ட PDF-ஐ இணைத்து ஒரே இடத்தில் தகுதி அறியுங்கள்."
        ),
        "unified_input_placeholder": (
            "உங்கள் கேள்வியைக் கேளுங்கள், குரல் பதிவு செய்யுங்கள், "
            "அல்லது திட்ட PDF இணைக்கவும்..."
        ),
        "followup_input_placeholder": (
            "அடுத்த கேள்வியைக் கேளுங்கள், பேசுங்கள், அல்லது PDF இணைக்கவும்..."
        ),
        "try_asking_heading": "இதைக் கேட்டுப் பாருங்கள்",
        "active_schemes_heading": "செயலில் உள்ள திட்டங்கள்",
        "active_schemes_subheading": "அறிவுத் தளத்தில் தற்போது பதிவாகியுள்ள அதிகாரப்பூர்வ திட்ட வழிகாட்டிகள்",
        "scheme_status_active": "செயலில்",
        "scheme_status_indexed": "பதிவானது",
        "scheme_status_closed": "முடிவடைந்தது",
        "closed_schemes_heading": "முடிவடைந்த / காப்பகத் திட்டங்கள்",
        "closed_schemes_subheading": "காலாவதியான அல்லது காலக்கெடு முடிந்த திட்ட ஆவணங்கள் (குறிப்புக்காக)",
        "scheme_ask_btn": "கேள்வி கேளுங்கள்",
        "no_schemes_home": (
            "திட்ட PDFகள் இன்னும் பதிவாகவில்லை. மேலே உள்ள உள்ளீட்டில் PDF இணைக்கவும் "
            "அல்லது பக்கப்பட்டியில் பதிவேற்றவும்."
        ),
        "btn_new_check": "புதிய சரிபார்ப்பு",
        "pdf_ingest_success": "'{filename}' அறிவுத் தளத்தில் பதிவு செய்யப்பட்டது.",
        # Top-bar Profile & Dialogs
        "profile_btn_empty": "என் விவரம்",
        "profile_modal_title": "குடிமகன் விவரம்",
        "profile_modal_subtitle": "எந்த திட்ட சரிபார்ப்பிலும் பயன்படுத்த உங்கள் விவரங்களை ஒருமுறை சேமிக்கவும்.",
        "btn_save_profile": "விவரங்களைச் சேமி",
        "btn_save_recheck": "சேமித்து மீண்டும் சரிபார்",
        "btn_clear_profile": "விவரங்களை அழி",
        "profile_saved_toast": "குடிமகன் விவரம் சேமிக்கப்பட்டது.",
        "profile_cleared_toast": "குடிமகன் விவரம் அழிக்கப்பட்டது.",
        "scheme_modal_title": "தகுதி சரிபார்ப்பு — {scheme_title}",
        "scheme_modal_hint": "CivicRAG தகுதி விதிகளைத் துல்லியமாகச் சரிபார்க்க உங்கள் விவரங்களைக் கீழே உள்ளிடவும்.",
        "btn_check_eligibility": "தகுதியை சரிபார்க்கவும்",
        "age_help_text": "0 = குறிப்பிடப்படவில்லை",
        "district_other_placeholder": "எ.கா. புதுச்சேரி",
        # Understood Details strip
        "understood_heading": "புரிந்த விவரங்கள்",
        "understood_transcript": "கேட்டது",
        "understood_name": "பெயர்",
        "understood_age": "வயது",
        "understood_district": "மாவட்டம்",
        "understood_occupation": "தொழில்",
        "understood_income": "ஆண்டு வருமானம்",
        "understood_unspecified": "குறிப்பிடவில்லை",
        # Collapsible details drawer
        "details_expander": "விவரங்களை சரிபார்க்கவும் / திருத்தவும்",
        # Citizen Intake Form (inside drawer)
        "form_heading": "குடிமகன் விண்ணப்ப படிவம்",
        "label_name": "முழுப் பெயர்",
        "label_age": "வயது",
        "label_district": "மாவட்டம்",
        "label_district_other": "மாவட்டம் / மாநிலம் குறிப்பிடவும்",
        "label_occupation": "தொழில்",
        "label_income": "ஆண்டு குடும்ப வருமானம் (₹)",
        "label_query": "உங்கள் கேள்வி (தமிழ் அல்லது English)",
        "placeholder_query": "திட்டம், கடன் அல்லது மானியம் பற்றிய கேள்வியை தமிழிலோ ஆங்கிலத்திலோ எழுதுங்கள்...",
        "btn_analyze": "திருத்திய விவரங்களுடன் மீண்டும் சரிபார்க்கவும்",
        "chk_force_fresh": "புதிய AI சரிபார்ப்பு",
        "warn_empty_query": "கேள்வியை உள்ளிடவும் (அல்லது பக்கப்பட்டியில் உள்ள டெமோ மாதிரியை தேர்ந்தெடுக்கவும்).",
        # Income toggle
        "income_toggle_monthly": "மாத வருமானம்",
        "income_toggle_yearly": "ஆண்டு வருமானம்",
        "income_annual_display": "= ₹{amount:,} / ஆண்டு",
        # Right panel
        "right_heading": "ஆதாரப்பூர்வ முடிவு & தானியங்கி செயல்முறை",
        "eval_fail": "சரிபார்ப்பு தோல்வி: {error}",
        "cache_badge": "நினைவகத்திலிருந்து — 0 API அழைப்புகள்",
        "verdict_label": "முடிவு",
        "matched_scheme_label": "பொருத்தமான திட்டம்",
        "model_label": "மாடல்",
        "tab_en_explanation": "English Explanation",
        "tab_ta_explanation": "தமிழ் விளக்கம்",
        "rule_check_heading": "விதி-வாரியான சரிபார்ப்பு",
        "req_docs_heading": "தேவையான ஆவணங்கள் சரிபட்டியல்",
        "citations_heading": "சரிபார்க்கப்பட்ட கொள்கை மேற்கோள்கள்",
        "citations_none": "இந்த பதிலுக்கான PDF மேற்கோள்கள் எதுவும் கிடைக்கவில்லை.",
        "letters_heading": "உருவாக்கப்பட்ட விண்ணப்பக் கடிதங்கள்",
        "tab_en_letter": "English Letter Preview",
        "tab_ta_letter": "தமிழ் கடிதம்",
        "subject_label": "Subject",
        "subject_label_ta": "பொருள்",
        # Download buttons – short labels to avoid clipping
        "dl_en": "ஆங்கிலம் (.docx)",
        "dl_ta": "தமிழ் (.docx)",
        "dl_bi": "இருமொழி (.docx)",
        # Status tracker
        "status_running": "CivicRAG 2-நிலை செயல்முறை இயங்குகிறது...",
        "status_extracting": "உங்கள் உள்ளீட்டிலிருந்து குடிமகன் சுயவிவரம் பிரித்தெடுக்கிறது...",
        "status_verifying": "திட்ட விதிகள் & விண்ணப்பக் கடிதங்கள் சரிபார்க்கிறது...",
        "status_complete": "பகுப்பாய்வு முடிந்தது",
        "status_failed": "பகுப்பாய்வு தோல்வி",
        "toast_analyzing": "உங்கள் கோரிக்கையைப் பகுப்பாய்வு செய்கிறது...",
        "stage_searching_pdfs": "1/2 பதிவான திட்ட PDF-களில் தேடுகிறது...",
        "stage_verifying_rules": "2/2 விதிகள் & கடிதங்களைச் சரிபார்க்கிறது...",
        "stage_analyzing_proofs": "பதிவேற்றிய ஆதார ஆவணங்களைப் பகுப்பாய்வு செய்கிறது...",
        # Supporting proof verification
        "proof_uploader_heading": "ஆதார ஆவணங்களைப் பதிவேற்றவும்",
        "proof_uploader_expander": "ஆதார ஆவணங்களை இணைக்கவும் (விருப்பம்)",
        "proof_privacy_caption": (
            "கோப்புகள் இந்த அமர்வில் நினைவகத்தில் மட்டுமே பகுப்பாய்வு செய்யப்படும்; எங்கும் சேமிக்கப்படாது. "
            "ஆதார் போன்ற முக்கிய அடையாள எண்களை மறைத்து பதிவேற்றவும்."
        ),
        "proof_uploader_label": "ஆதாரக் கோப்புகளைத் தேர்ந்தெடுக்கவும் (PDF, PNG, JPG, JPEG, WEBP — அதிகபட்சம் 10 MB)",
        "btn_verify_docs": "பதிவேற்றிய ஆவணங்களைச் சரிபார்",
        "proof_findings_heading": "சரிபார்க்கப்பட்ட ஆவண விவரங்கள்",
        "btn_clear_proofs": "ஆவணங்களை அழி",
        "proof_confidence_label": "நம்பகத்தன்மை",
        "proof_impact_label": "தகுதி தாக்கம்",
        "proof_no_files_warn": "முதலில் குறைந்தபட்சம் ஒரு ஆதார ஆவணத்தையாவது பதிவேற்றவும்.",
        "proof_verified_toast": "ஆதார ஆவணங்கள் சரிபார்க்கப்பட்டு தகுதி புதுப்பிக்கப்பட்டது.",
        "proof_cleared_toast": "சரிபார்க்கப்பட்ட ஆவண விவரங்கள் அழிக்கப்பட்டன.",
        # Voice-out (TTS) — explicitly unambiguous from asking
        "btn_listen_ta": "தமிழில் ஒலிவடிவில் கேளுங்கள்",
        "btn_listen_en": "Listen in English",
        "tts_warning": (
            "குரல் இயக்கம் தற்காலிகமாக கிடைக்கவில்லை (இணைய இணைப்பு அல்லது வரம்பு). / "
            "Voice playback is temporarily unavailable."
        ),
        "tts_audio_alt_ta": "தகுதி முடிவின் தமிழ் குரல் விளக்கம்",
        "tts_audio_alt_en": "தகுதி முடிவின் ஆங்கில குரல் விளக்கம்",
    },
}


def _t(key: str) -> str:
    """Shorthand: get UI string for the active language."""
    lang = st.session_state.get("ui_lang", "en")
    return UI_TEXT[lang][key]


# ── 38 Official Tamil Nadu Districts ────────────────────────────────────────

TN_DISTRICTS: list[str] = [
    "Ariyalur, Tamil Nadu",
    "Chengalpattu, Tamil Nadu",
    "Chennai, Tamil Nadu",
    "Coimbatore, Tamil Nadu",
    "Cuddalore, Tamil Nadu",
    "Dharmapuri, Tamil Nadu",
    "Dindigul, Tamil Nadu",
    "Erode, Tamil Nadu",
    "Kallakurichi, Tamil Nadu",
    "Kancheepuram, Tamil Nadu",
    "Kanyakumari, Tamil Nadu",
    "Karur, Tamil Nadu",
    "Krishnagiri, Tamil Nadu",
    "Madurai, Tamil Nadu",
    "Mayiladuthurai, Tamil Nadu",
    "Nagapattinam, Tamil Nadu",
    "Namakkal, Tamil Nadu",
    "Nilgiris, Tamil Nadu",
    "Perambalur, Tamil Nadu",
    "Pudukkottai, Tamil Nadu",
    "Ramanathapuram, Tamil Nadu",
    "Ranipet, Tamil Nadu",
    "Salem, Tamil Nadu",
    "Sivaganga, Tamil Nadu",
    "Tenkasi, Tamil Nadu",
    "Thanjavur, Tamil Nadu",
    "Theni, Tamil Nadu",
    "Thoothukudi, Tamil Nadu",
    "Tiruchirappalli, Tamil Nadu",
    "Tirunelveli, Tamil Nadu",
    "Tirupathur, Tamil Nadu",
    "Tiruppur, Tamil Nadu",
    "Tiruvallur, Tamil Nadu",
    "Tiruvannamalai, Tamil Nadu",
    "Tiruvarur, Tamil Nadu",
    "Vellore, Tamil Nadu",
    "Viluppuram, Tamil Nadu",
    "Virudhunagar, Tamil Nadu",
]

# Selectbox options: "Not Specified" first, then 38 districts, then "Other"
_DISTRICT_OPTIONS: list[str] = ["Not Specified"] + TN_DISTRICTS + ["Other"]


def _district_selectbox_index(district_str: str) -> int:
    """Return the index in _DISTRICT_OPTIONS for the given district string.

    Falls back to 0 ("Not Specified") for empty/unrecognised values, and to
    the last index ("Other") when the string is non-empty but not in the 38
    official districts.
    """
    if not district_str or district_str.strip() in ("", "Not Specified"):
        return 0
    if district_str in _DISTRICT_OPTIONS:
        return _DISTRICT_OPTIONS.index(district_str)
    # Non-empty but not in canonical list → "Other"
    return len(_DISTRICT_OPTIONS) - 1


# ── Active Schemes Catalog & Starter Chips ──────────────────────────────────

SCHEME_METADATA_MAP: dict[str, dict[str, str]] = {
    "PM Surya Ghar Muft Bijli Yojana Scheme Guideline.pdf": {
        "title_en": "PM Surya Ghar: Muft Bijli Yojana",
        "title_ta": "PM சூர்யா கர்: இலவச மின்சாரத் திட்டம்",
        "dept_en": "Central · Energy",
        "dept_ta": "மத்திய அரசு · எரிசக்தி",
        "icon": ":material/solar_power:",
        "ask_en": "What are the eligibility rules, domestic module requirements, and subsidy limits under PM Surya Ghar Muft Bijli Yojana?",
        "ask_ta": "PM சூர்யா கர் இலவச மின்சாரத் திட்டத்தின் தகுதி விதிகள், உள்நாட்டு பேனல் நிபந்தனைகள் மற்றும் மானிய வரம்புகள் என்ன?",
    },
    "PM Vishwakarma Yojana Scheme Guidelines.pdf": {
        "title_en": "PM Vishwakarma Artisan Scheme",
        "title_ta": "PM விஸ்வகர்மா கைவினைஞர் திட்டம்",
        "dept_en": "Central · Artisans",
        "dept_ta": "மத்திய அரசு · கைவினைஞர்கள்",
        "icon": ":material/handyman:",
        "ask_en": "Who is eligible for PM Vishwakarma loans, what is the one-per-family rule, and what documents are required?",
        "ask_ta": "PM விஸ்வகர்மா கடன் பெற யார் தகுதியுடையவர், குடும்பத்திற்கு ஒருவர் விதி மற்றும் தேவையான ஆவணங்கள் என்ன?",
    },
    "TN_Minorities_Welfare_Policy_Note_2026_27.pdf": {
        "title_en": "TN Minorities Welfare & Scholarships",
        "title_ta": "தமிழ்நாடு சிறுபான்மையினர் நலன் & உதவித்தொகை",
        "dept_en": "Tamil Nadu · Minorities Welfare",
        "dept_ta": "தமிழ்நாடு · சிறுபான்மையினர் நலன்",
        "icon": ":material/school:",
        "ask_en": "What scholarships and welfare support are available under the Tamil Nadu Minorities Welfare Policy Note 2026-27?",
        "ask_ta": "தமிழ்நாடு சிறுபான்மையினர் நலக் கொள்கை 2026-27-ன் கீழ் கிடைக்கும் கல்வி உதவித்தொகைகள் மற்றும் நலத்திட்டங்கள் என்ன?",
    },
    "TN_UYEGP_GO_Ms_No_80_2010.pdf": {
        "title_en": "TN UYEGP Entrepreneurship Loan (GO 80)",
        "title_ta": "தமிழ்நாடு UYEGP இளைஞர் தொழில் முனைவோர் கடன்",
        "dept_en": "Tamil Nadu · Entrepreneurship",
        "dept_ta": "தமிழ்நாடு · தொழில் முனைவு",
        "icon": ":material/storefront:",
        "ask_en": "What are the age, income, education, and project cost rules for the Tamil Nadu UYEGP loan scheme?",
        "ask_ta": "தமிழ்நாடு UYEGP தொழில் கடன் திட்டத்திற்கான வயது, வருமானம், கல்வித் தகுதி மற்றும் திட்ட மதிப்பீட்டு விதிகள் என்ன?",
    },
}


def _resolve_scheme_status(valid_until: Any, raw_status: str | None, default_status: str) -> str:
    """Resolve effective status ('active', 'closed', or 'indexed') from metadata & date."""
    if isinstance(valid_until, str):
        val = valid_until.strip()
        if val.lower() == "ongoing":
            return "active"
        if val:
            try:
                parsed_date = datetime.date.fromisoformat(val[:10])
                return "closed" if parsed_date < datetime.date.today() else "active"
            except ValueError:
                pass
    norm_status = (raw_status or "").strip().lower()
    if norm_status in ("active", "closed", "indexed"):
        return norm_status
    return default_status


def _get_scheme_display_info(
    filename: str,
    stored_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge curated SCHEME_METADATA_MAP with store_config.json scheme_metadata."""
    stored_entry = (stored_metadata or {}).get(filename) or {}
    clean_stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip() or filename

    if filename in SCHEME_METADATA_MAP:
        base = dict(SCHEME_METADATA_MAP[filename])
        status = _resolve_scheme_status(
            stored_entry.get("valid_until"),
            stored_entry.get("status"),
            default_status="active",
        )
        base["status"] = status
        base["valid_until"] = stored_entry.get("valid_until")
        return base

    if stored_entry:
        title_en = str(stored_entry.get("title_en") or "").strip() or clean_stem
        title_ta = str(stored_entry.get("title_ta") or "").strip() or title_en
        dept_en = str(
            stored_entry.get("department_en") or stored_entry.get("dept_en") or ""
        ).strip() or "Indexed Policy · Custom PDF"
        dept_ta = str(
            stored_entry.get("department_ta") or stored_entry.get("dept_ta") or ""
        ).strip() or "பதிவான கொள்கை · புதிய PDF"
        valid_until = stored_entry.get("valid_until")
        status = _resolve_scheme_status(
            valid_until,
            stored_entry.get("status"),
            default_status="indexed",
        )
        return {
            "title_en": title_en,
            "title_ta": title_ta,
            "dept_en": dept_en,
            "dept_ta": dept_ta,
            "icon": ":material/description:",
            "ask_en": f"Summarize the eligibility criteria and required documents in {title_en}.",
            "ask_ta": f"{title_ta} திட்டத்தின் தகுதி விதிகள் மற்றும் தேவையான ஆவணங்களை விளக்கவும்.",
            "status": status,
            "valid_until": valid_until,
        }

    return {
        "title_en": clean_stem,
        "title_ta": clean_stem,
        "dept_en": "Indexed Policy · Custom PDF",
        "dept_ta": "பதிவான கொள்கை · புதிய PDF",
        "icon": ":material/description:",
        "ask_en": f"Summarize the eligibility criteria and required documents in {clean_stem}.",
        "ask_ta": f"{clean_stem} திட்டத்தின் தகுதி விதிகள் மற்றும் தேவையான ஆவணங்களை விளக்கவும்.",
        "status": "indexed",
        "valid_until": None,
    }


STARTER_CHIPS: list[dict[str, str]] = [
    {
        "label_en": "TN UYEGP Business Loan",
        "label_ta": "TN UYEGP தொழில் கடன்",
        "icon": ":material/storefront:",
        "query_en": (
            "I am 24, unemployed B.E. graduate in Coimbatore, annual family income ₹1,20,000. "
            "Can I get a ₹2,50,000 service-sector loan for a computer repair center under TN UYEGP?"
        ),
        "query_ta": (
            "நான் கோயம்புத்தூரைச் சேர்ந்த 24 வயது B.E. பட்டதாரி, குடும்ப ஆண்டு வருமானம் ₹1,20,000. "
            "கணினி பழுதுபார்க்கும் மையம் தொடங்க TN UYEGP திட்டத்தில் ₹2,50,000 கடன் கிடைக்குமா?"
        ),
    },
    {
        "label_en": "PM Surya Ghar Imported Panels",
        "label_ta": "PM சூர்யா கர் இறக்குமதி பேனல்",
        "icon": ":material/solar_power:",
        "query_en": (
            "I am a 38-year-old homeowner in Coimbatore and want to install a 3 kW rooftop "
            "solar plant using imported Chinese panels. Can I get PM Surya Ghar subsidy?"
        ),
        "query_ta": (
            "நான் கோயம்புத்தூரில் வீட்டு உரிமையாளர். இறக்குமதி செய்யப்பட்ட சீன சோலார் பேனல்கள் மூலம் "
            "3 kW கூரை சூரிய சக்தி அமைப்பு நிறுவ PM Surya Ghar மானியம் கிடைக்குமா?"
        ),
    },
    {
        "label_en": "PM Vishwakarma Artisan (Tamil)",
        "label_ta": "PM விஸ்வகர்மா கைவினைஞர் கடன்",
        "icon": ":material/handyman:",
        "query_en": (
            "என் வயது 26, ஈரோட்டில் தச்சர் (carpenter) வேலை செய்கிறேன், மாதம் ₹10,000 வருமானம். "
            "என் அப்பா ஏற்கனவே PM Vishwakarma கடன் வாங்கிவிட்டார். எனக்கும் கடன் கிடைக்குமா?"
        ),
        "query_ta": (
            "என் வயது 26, ஈரோட்டில் தச்சர் (carpenter) வேலை செய்கிறேன், மாதம் ₹10,000 வருமானம். "
            "என் அப்பா ஏற்கனவே PM Vishwakarma கடன் வாங்கிவிட்டார். எனக்கும் கடன் கிடைக்குமா?"
        ),
    },
    {
        "label_en": "Minority Scholarship",
        "label_ta": "சிறுபான்மையினர் கல்வி உதவித்தொகை",
        "icon": ":material/school:",
        "query_en": (
            "I am a Class 11 minority community student in Madurai with annual family income ₹1,50,000 "
            "and 68% marks. Am I eligible for the Tamil Nadu Minority Scholarship?"
        ),
        "query_ta": (
            "நான் மதுரையில் 11-ஆம் வகுப்பு படிக்கும் சிறுபான்மையின மாணவர், குடும்ப ஆண்டு வருமானம் ₹1,50,000, "
            "மதிப்பெண் 68%. தமிழ்நாடு சிறுபான்மையினர் கல்வி உதவித்தொகைக்கு விண்ணப்பிக்க தகுதியா?"
        ),
    },
]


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

VERDICT_METADATA: dict[str, dict[str, str]] = {
    "ELIGIBLE": {
        "accent": "#15803D",
        "text_color": "light-dark(#15803D, #4ADE80)",
        "en": "Eligible",
        "ta": "தகுதியுடையவர்",
    },
    "NEEDS_VERIFICATION": {
        "accent": "#B45309",
        "text_color": "light-dark(#B45309, #FBBF24)",
        "en": "Needs Verification",
        "ta": "சரிபார்ப்பு தேவை",
    },
    "INELIGIBLE": {
        "accent": "#B91C1C",
        "text_color": "light-dark(#B91C1C, #F87171)",
        "en": "Not Eligible",
        "ta": "தகுதியில்லை",
    },
    "NOT_ELIGIBLE": {
        "accent": "#B91C1C",
        "text_color": "light-dark(#B91C1C, #F87171)",
        "en": "Not Eligible",
        "ta": "தகுதியில்லை",
    },
    "NOT_IN_DOCUMENT": {
        "accent": "#64748B",
        "text_color": "light-dark(#475569, #94A3B8)",
        "en": "Not Found in Indexed Schemes",
        "ta": "பதிவான திட்டங்களில் இல்லை",
    },
}

_RULE_STATUS_RE = re.compile(
    r"\s*\[(PASS|FAIL|NEEDS_VERIFICATION|CHECK|VERIFY|INELIGIBLE|NOT_ELIGIBLE)\]\s*",
    re.IGNORECASE,
)


def _inject_civic_styles() -> None:
    """Apply Noto Sans Tamil fallback stack and theme-adaptive Civic Teal CSS variables."""
    st.html(
        """
        <style>
            .stApp {
                --secondary-background-color: light-dark(#F1F5F4, #182026);
                --text-color: light-dark(#1A1D1F, #EDF2F7);
                --civic-teal: light-dark(#0F766E, #5EEAD4);
                --civic-border: color-mix(in srgb, var(--text-color, currentColor) 14%, transparent);
                --civic-muted: color-mix(in srgb, var(--text-color, currentColor) 68%, transparent);
                --civic-font-stack: 'Plus Jakarta Sans', 'Noto Sans Tamil', sans-serif;
            }
            html, body, .stApp,
            .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6,
            .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea, .stApp select,
            .stApp button, .stApp [data-testid="stMarkdownContainer"],
            .stApp [data-testid="stText"],
            .civic-card {
                font-family: 'Plus Jakarta Sans', 'Noto Sans Tamil', sans-serif;
            }
            .civic-intake-header {
                border-left: 4px solid #0F766E;
                padding-left: 12px;
                margin-bottom: 14px;
            }
            .civic-intake-title {
                font-size: 1.08rem;
                font-weight: 700;
                color: light-dark(#0F766E, #5EEAD4);
                margin-bottom: 2px;
            }
            .civic-intake-sub {
                font-size: 0.87rem;
                color: color-mix(in srgb, var(--text-color, currentColor) 70%, transparent);
                line-height: 1.45;
                margin-bottom: 14px;
            }
            .civic-active-pill {
                display: inline-flex;
                align-items: center;
                gap: 5px;
                background: light-dark(#DCFCE7, rgba(34, 197, 94, 0.16));
                color: light-dark(#15803D, #4ADE80);
                border: 1px solid light-dark(#BBF7D0, rgba(74, 222, 128, 0.28));
                border-radius: 999px;
                padding: 2px 10px;
                font-size: 0.74rem;
                font-weight: 600;
                white-space: nowrap;
            }
            .civic-indexed-pill {
                display: inline-flex;
                align-items: center;
                gap: 5px;
                background: light-dark(#F1F5F9, rgba(148, 163, 184, 0.14));
                color: light-dark(#475569, #CBD5E1);
                border: 1px solid light-dark(#CBD5E1, rgba(148, 163, 184, 0.28));
                border-radius: 999px;
                padding: 2px 10px;
                font-size: 0.74rem;
                font-weight: 600;
                white-space: nowrap;
            }
            .civic-closed-pill {
                display: inline-flex;
                align-items: center;
                gap: 5px;
                background: light-dark(#F3F4F6, rgba(107, 114, 128, 0.16));
                color: light-dark(#6B7280, #9CA3AF);
                border: 1px solid light-dark(#D1D5DB, rgba(156, 163, 175, 0.25));
                border-radius: 999px;
                padding: 2px 10px;
                font-size: 0.74rem;
                font-weight: 600;
                white-space: nowrap;
            }
            .civic-scheme-dept {
                font-size: 0.78rem;
                color: color-mix(in srgb, var(--text-color, currentColor) 66%, transparent);
                font-weight: 500;
            }
            .civic-scheme-title {
                font-size: 0.94rem;
                font-weight: 600;
                color: var(--text-color, inherit);
                line-height: 1.35;
            }
            [data-testid="stChatInput"] {
                border-color: light-dark(rgba(15, 118, 110, 0.35), rgba(94, 234, 212, 0.28)) !important;
                box-shadow: none !important;
            }
            [data-testid="stChatInput"]:has(textarea:focus) {
                border-color: light-dark(#0F766E, #5EEAD4) !important;
                box-shadow: 0 0 0 1px light-dark(#0F766E, #5EEAD4) !important;
            }
            [data-testid="stChatInput"] [data-testid="stChatInputFileUploadButton"] button,
            [data-testid="stChatInput"] button[aria-label*="file" i],
            [data-testid="stChatInput"] button[aria-label*="upload" i],
            [data-testid="stChatInput"] button[aria-label*="attach" i],
            [data-testid="stChatInput"] button {
                width: 32px !important;
                height: 32px !important;
                min-width: 32px !important;
                min-height: 32px !important;
                padding: 0 !important;
                border-radius: 50% !important;
                display: inline-flex !important;
                align-items: center !important;
                justify-content: center !important;
            }
            [data-testid="stChatInput"] [data-testid="stChatInputFileUploadButton"] button:focus,
            [data-testid="stChatInput"] [data-testid="stChatInputFileUploadButton"] button:focus-visible,
            [data-testid="stChatInput"] [data-testid="stChatInputFileUploadButton"] button:active,
            [data-testid="stChatInput"] button:focus,
            [data-testid="stChatInput"] button:focus-visible,
            [data-testid="stChatInput"] button:active {
                outline: none !important;
                border-radius: 50% !important;
                box-shadow: 0 0 0 2px light-dark(#0F766E, #5EEAD4) !important;
                background-color: light-dark(rgba(15, 118, 110, 0.08), rgba(94, 234, 212, 0.12)) !important;
            }
        </style>
        """
    )


def _inject_tamil_font_link() -> None:
    """Load Noto Sans Tamil weights 400-700 via Google Fonts link tag."""
    st.markdown(
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+Tamil:wght@400;500;600;700&display=swap">',
        unsafe_allow_html=True,
    )


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        # Core citizen profile fields
        "citizen_name": "",
        "citizen_age": 0,
        "citizen_district": "Not Specified",
        "citizen_occupation": "",
        "citizen_income": 0,
        "citizen_query": "",
        # Canonical profile aliases kept in sync across modals & drawer
        "full_name": "",
        "age": 0,
        "district": "Not Specified",
        "district_other": "",
        "occupation": "",
        "income_value": 0,
        # RAG results
        "rag_result": None,
        "rag_profile": None,
        "rag_error": None,
        "eval_counter": 0,
        "eval_cache": {},
        "tts_cache": {},
        "_tts_active_lang": None,
        # UI state
        "ui_lang": "en",
        "_prev_ui_lang": "en",
        # Intake extraction state
        "_last_intake_hash": "",
        "_understood_profile": None,
        "_pending_preset_run": False,
        "_pending_profile_recheck": False,
        "_pending_scheme_ask_query": None,
        "_pending_toast": None,
        "_dialog_opened_this_run": False,
        # Details drawer state
        "expand_details": False,
        # Income mode: "yearly" or "monthly"
        "income_mode": "yearly",
        "citizen_income_monthly": 0,
        # District "Other" custom text
        "district_other_text": "",
        # Cache-hit flag
        "_cache_hit": False,
        # Supporting proof verification state
        "verified_documents": [],
        "proof_widget_version": 0,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _seed_prefix_from_canonical(key_prefix: str) -> None:
    """Seed widget keys for `key_prefix` from canonical session_state fields."""
    st.session_state[f"{key_prefix}full_name"] = st.session_state.get("citizen_name", "")
    raw_age = int(st.session_state.get("citizen_age", 0) or 0)
    st.session_state[f"{key_prefix}age"] = max(0, min(120, raw_age))

    cur_district = st.session_state.get("citizen_district", "Not Specified")
    district_idx = _district_selectbox_index(cur_district)
    st.session_state[f"{key_prefix}district"] = _DISTRICT_OPTIONS[district_idx]
    st.session_state[f"{key_prefix}district_other"] = st.session_state.get("district_other_text", "")
    st.session_state[f"{key_prefix}occupation"] = st.session_state.get("citizen_occupation", "")

    mode = st.session_state.get("income_mode", "yearly")
    st.session_state[f"{key_prefix}_income_mode_val"] = mode
    income_opts = [_t("income_toggle_monthly"), _t("income_toggle_yearly")]
    st.session_state[f"{key_prefix}_income_toggle"] = (
        income_opts[0] if mode == "monthly" else income_opts[1]
    )

    annual_val = int(st.session_state.get("citizen_income", 0) or 0)
    monthly_val = int(st.session_state.get("citizen_income_monthly", 0) or 0)
    if mode == "monthly" and monthly_val == 0 and annual_val > 0:
        monthly_val = annual_val // 12
    st.session_state[f"{key_prefix}income_monthly"] = monthly_val
    st.session_state[f"{key_prefix}income_yearly"] = annual_val


def _save_profile_dict(profile_vals: dict[str, Any]) -> None:
    """Persist profile form values to canonical session_state and sync the drawer."""
    full_name = str(profile_vals.get("full_name") or "")
    age = max(0, min(120, int(profile_vals.get("age") or 0)))
    district = str(profile_vals.get("district") or "Not Specified")
    district_other = str(profile_vals.get("district_other") or "")
    occupation = str(profile_vals.get("occupation") or "")
    income_mode = "monthly" if profile_vals.get("income_mode") == "monthly" else "yearly"
    income_value = max(0, int(profile_vals.get("income_value") or 0))
    annual_income = income_value * 12 if income_mode == "monthly" else income_value
    monthly_income = income_value if income_mode == "monthly" else 0

    st.session_state["citizen_name"] = full_name
    st.session_state["citizen_age"] = age
    st.session_state["citizen_district"] = district
    st.session_state["district_other_text"] = district_other
    st.session_state["citizen_occupation"] = occupation
    st.session_state["income_mode"] = income_mode
    st.session_state["citizen_income"] = annual_income
    st.session_state["citizen_income_monthly"] = monthly_income

    # Canonical aliases
    st.session_state["full_name"] = full_name
    st.session_state["age"] = age
    st.session_state["district"] = district
    st.session_state["district_other"] = district_other
    st.session_state["occupation"] = occupation
    st.session_state["income_value"] = income_value

    _seed_prefix_from_canonical("drawer_")


def _clear_profile_fields() -> None:
    """Reset saved citizen profile fields across canonical state, drawer, and modals."""
    _save_profile_dict(
        {
            "full_name": "",
            "age": 0,
            "district": "Not Specified",
            "district_other": "",
            "occupation": "",
            "income_mode": "yearly",
            "income_value": 0,
        }
    )
    _seed_prefix_from_canonical("profile_modal_")
    _seed_prefix_from_canonical("scheme_modal_")


def _has_citizen_profile() -> bool:
    """Return True when occupation is non-empty OR age > 0 OR income_value > 0."""
    occupation = (st.session_state.get("citizen_occupation") or "").strip()
    age = int(st.session_state.get("citizen_age") or 0)
    income_value = _resolve_annual_income()
    return bool(occupation or age > 0 or income_value > 0)


def _build_profile_payload() -> dict[str, Any]:
    """Build the normalized citizen profile dictionary for evaluate_citizen()."""
    annual_income = _resolve_annual_income()
    district = _resolve_district()
    return {
        "name": st.session_state.get("citizen_name", "").strip() or "Not specified",
        "age": int(st.session_state.get("citizen_age") or 0) or "Not specified",
        "district": district or "Not specified",
        "occupation": st.session_state.get("citizen_occupation", "").strip() or "Not specified",
        "annual_family_income": annual_income if annual_income else "Not specified",
    }


def _format_profile_chip() -> tuple[str, str]:
    """Return (label, icon) for the Top-Bar Citizen Profile pill button."""
    name = (st.session_state.get("citizen_name") or "").strip()
    age = int(st.session_state.get("citizen_age") or 0)
    district = _resolve_district()
    occupation = (st.session_state.get("citizen_occupation") or "").strip()
    annual_income = _resolve_annual_income()

    is_populated = bool(name or age > 0 or district != "Not Specified" or occupation or annual_income > 0)
    if not is_populated:
        return _t("profile_btn_empty"), ":material/person:"

    parts: list[str] = []
    if name:
        first_token = name.split()[0]
        parts.append(first_token[:12] + ("…" if len(first_token) > 12 else ""))
    elif occupation:
        parts.append(occupation[:12] + ("…" if len(occupation) > 12 else ""))
    elif age > 0:
        parts.append(f"{age}y")

    if district and district != "Not Specified":
        short_dist = district.split(",")[0].strip()
        parts.append(short_dist[:12] + ("…" if len(short_dist) > 12 else ""))

    if annual_income > 0:
        if annual_income >= 100000:
            lakhs = annual_income / 100000
            lakh_str = f"{int(lakhs)}" if lakhs.is_integer() else f"{lakhs:.1f}"
            parts.append(f"₹{lakh_str}L")
        elif annual_income >= 1000:
            parts.append(f"₹{annual_income // 1000}K")
        else:
            parts.append(f"₹{annual_income}")

    summary = " · ".join(parts)
    if len(summary) > 28:
        summary = summary[:27] + "…"
    return summary or _t("profile_btn_empty"), ":material/person_check:"


def _clear_previous_result() -> None:
    """Immediately clear stale result and error."""
    st.session_state["rag_result"] = None
    st.session_state["rag_error"] = None
    st.session_state["_cache_hit"] = False
    st.session_state["_tts_active_lang"] = None


def _clear_verified_documents() -> None:
    """Wipe verified citizen proof findings and rotate the uploader widget key."""
    st.session_state["verified_documents"] = []
    st.session_state["proof_widget_version"] = (
        int(st.session_state.get("proof_widget_version", 0)) + 1
    )


def _reset_citizen() -> None:
    """Full reset back to Home State: wipe form, verdict, proofs, and understood strip."""
    _clear_previous_result()
    _clear_verified_documents()
    _clear_profile_fields()
    st.session_state["citizen_query"] = ""
    st.session_state["expand_details"] = False
    st.session_state["_understood_profile"] = None
    st.session_state["_last_intake_hash"] = ""
    st.session_state["_pending_preset_run"] = False
    st.session_state["_pending_profile_recheck"] = False
    st.session_state["_pending_scheme_ask_query"] = None


def _apply_preset(preset: dict[str, Any]) -> None:
    """Populate profile fields from a sidebar demo preset and queue evaluation."""
    _clear_previous_result()
    _clear_verified_documents()
    preset_district = preset["district"]
    if preset_district in _DISTRICT_OPTIONS:
        sel_district = preset_district
        other_text = ""
    else:
        sel_district = "Other"
        other_text = preset_district

    _save_profile_dict(
        {
            "full_name": preset["name"],
            "age": preset["age"],
            "district": sel_district,
            "district_other": other_text,
            "occupation": preset["occupation"],
            "income_mode": "yearly",
            "income_value": preset["income"],
        }
    )
    st.session_state["citizen_query"] = preset["query"]
    st.session_state["expand_details"] = True
    st.session_state["_understood_profile"] = None
    st.session_state["_last_intake_hash"] = ""
    st.session_state["_pending_preset_run"] = True


def _make_cache_key(
    profile: dict[str, Any],
    user_query: str,
    verified_documents: list[dict] | None = None,
) -> str:
    """Build a stable, normalized cache key from (profile, query, verified_documents)."""
    return json.dumps(
        {
            "profile": profile,
            "query": user_query,
            "verified_documents": verified_documents or [],
        },
        sort_keys=True,
        ensure_ascii=False,
    )


def _make_intake_hash(audio_bytes: bytes | None, text: str) -> str:
    """MD5 hash of the audio bytes (if any) or text, used to gate extraction."""
    h = hashlib.md5()
    if audio_bytes:
        h.update(audio_bytes)
    else:
        h.update(text.encode("utf-8", errors="replace"))
    return h.hexdigest()


def _build_verdict_speech_text(assessment: dict[str, Any], lang_code: str) -> str:
    """Compose spoken verdict + explanation text for the requested language."""
    verdict = str(assessment.get("verdict") or "NOT_IN_DOCUMENT").strip().upper()
    meta = VERDICT_METADATA.get(verdict, VERDICT_METADATA["NOT_IN_DOCUMENT"])
    spoken_verdict = meta["ta"] if lang_code == "ta" else meta["en"]
    if lang_code == "ta":
        explanation = (assessment.get("summary_ta") or "").strip()
        prefix = f"முடிவு: {spoken_verdict}."
    else:
        explanation = (assessment.get("summary_en") or "").strip()
        prefix = f"Verdict: {spoken_verdict}."
    if not explanation:
        explanation = (assessment.get("abstention_note") or "").strip()
    return f"{prefix} {explanation}".strip()


def _generate_verdict_audio(text: str, lang_code: str) -> bytes | None:
    """Generate and cache MP3 speech bytes via gTTS on demand."""
    clean_text = (
        text.replace("**", "")
        .replace("*", "")
        .replace("#", "")
        .replace("`", "")
        .strip()
    )
    if not clean_text:
        return None

    cache: dict[str, bytes] = st.session_state.setdefault("tts_cache", {})
    cache_key = hashlib.md5(f"{lang_code}:{text}".encode("utf-8")).hexdigest()
    if cache_key in cache:
        return cache[cache_key]

    try:
        buf = io.BytesIO()
        tts = gTTS(text=clean_text, lang=lang_code)
        tts.write_to_fp(buf)
        audio_bytes = buf.getvalue()
        if not audio_bytes:
            return None
        cache[cache_key] = audio_bytes
        return audio_bytes
    except Exception:
        return None


def _render_verdict_banner(verdict: str, matched_scheme: str, model_used: str) -> None:
    norm_verdict = (verdict or "NOT_IN_DOCUMENT").strip().upper()
    meta = VERDICT_METADATA.get(norm_verdict, VERDICT_METADATA["NOT_IN_DOCUMENT"])
    accent = meta["accent"]
    text_color = meta["text_color"]
    lang = st.session_state.get("ui_lang", "en")
    verdict_display = meta["ta"] if lang == "ta" else meta["en"]
    safe_verdict = html.escape(verdict_display)
    safe_scheme = html.escape(matched_scheme)
    safe_model = html.escape(model_used or "unknown")

    banner_html = textwrap.dedent(
        f"""
        <div class="civic-card" style="
            background: var(--secondary-background-color, light-dark(#F1F5F4, #182026));
            border: 1px solid color-mix(in srgb, var(--text-color, currentColor) 14%, transparent);
            border-left: 4px solid {accent};
            border-radius: 0.625rem;
            padding: 14px 18px;
            margin-bottom: 12px;
            color: var(--text-color, inherit);
        ">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div style="display:flex; align-items:baseline; flex-wrap:wrap; gap:6px;">
                    <span style="font-size:0.85rem; font-weight:600; color:color-mix(in srgb, var(--text-color, currentColor) 68%, transparent);">
                        {html.escape(_t("verdict_label"))}:
                    </span>
                    <span style="font-size:1.15rem; font-weight:700; color:{accent}; color:{text_color};">
                        {safe_verdict}
                    </span>
                </div>
                <span style="
                    background: color-mix(in srgb, var(--text-color, currentColor) 7%, transparent);
                    color: var(--text-color, inherit);
                    border: 1px solid color-mix(in srgb, var(--text-color, currentColor) 14%, transparent);
                    border-radius: 999px;
                    padding: 2px 10px;
                    font-size: 0.78rem;
                    font-weight: 600;
                ">
                    {html.escape(_t("model_label"))}: {safe_model}
                </span>
            </div>
            <div style="
                margin-top: 8px;
                padding-top: 8px;
                border-top: 1px solid color-mix(in srgb, var(--text-color, currentColor) 14%, transparent);
                font-size: 0.92rem;
                color: var(--text-color, inherit);
            ">
                <span style="font-weight:600; color:color-mix(in srgb, var(--text-color, currentColor) 68%, transparent);">
                    {html.escape(_t("matched_scheme_label"))}:
                </span>
                <span style="font-weight:600;">{safe_scheme}</span>
            </div>
        </div>
        """
    ).strip()
    st.markdown(banner_html, unsafe_allow_html=True)


def _render_understood_strip(extracted: Any) -> None:
    """Render the compact 'Understood Details' summary after voice/text extraction."""
    unspecified = _t("understood_unspecified")

    name_val = extracted.full_name or unspecified
    age_val = str(extracted.age) if extracted.age is not None else unspecified
    district_val = extracted.district or unspecified
    occupation_val = extracted.occupation or unspecified
    income_val = f"₹{extracted.annual_income:,}" if extracted.annual_income is not None else unspecified
    transcript_val = (extracted.transcript or "").strip()
    transcript_preview = (
        f"{transcript_val[:200]}{'…' if len(transcript_val) > 200 else ''}"
        if transcript_val
        else unspecified
    )

    fields = [
        (_t("understood_name"), name_val),
        (_t("understood_age"), age_val),
        (_t("understood_district"), district_val),
        (_t("understood_occupation"), occupation_val),
        (_t("understood_income"), income_val),
    ]
    fields_html = "".join(
        f'<div style="min-width:110px; flex:1 1 125px;">'
        f'<div style="font-size:0.74rem; font-weight:600; color:color-mix(in srgb, var(--text-color, currentColor) 68%, transparent); margin-bottom:2px;">'
        f'{html.escape(label)}</div>'
        f'<div style="font-size:0.86rem; font-weight:600; color:var(--text-color, inherit);">'
        f'{html.escape(value)}</div></div>'
        for label, value in fields
    )

    strip_html = textwrap.dedent(
        f"""
        <div class="civic-card" style="
            background: var(--secondary-background-color, light-dark(#F1F5F4, #182026));
            border: 1px solid color-mix(in srgb, var(--text-color, currentColor) 14%, transparent);
            border-left: 4px solid #0F766E;
            border-radius: 0.625rem;
            padding: 14px 18px;
            margin: 10px 0 14px 0;
            color: var(--text-color, inherit);
        ">
            <div style="font-weight:700; font-size:0.95rem; color:#0F766E; color:light-dark(#0F766E, #5EEAD4); margin-bottom:8px;">
                {html.escape(_t("understood_heading"))}
            </div>
            <div style="font-size:0.84rem; line-height:1.5; margin-bottom:10px;">
                <span style="font-weight:600; color:color-mix(in srgb, var(--text-color, currentColor) 68%, transparent);">
                    {html.escape(_t("understood_transcript"))}:
                </span>
                <span style="color:var(--text-color, inherit); font-style:italic;">
                    {html.escape(transcript_preview)}
                </span>
            </div>
            <div style="
                display: flex;
                flex-wrap: wrap;
                gap: 10px 18px;
                padding-top: 8px;
                border-top: 1px solid color-mix(in srgb, var(--text-color, currentColor) 14%, transparent);
            ">
                {fields_html}
            </div>
        </div>
        """
    ).strip()
    st.markdown(strip_html, unsafe_allow_html=True)


def _render_rule_checks(rule_checks: list[str]) -> None:
    """Render rule-by-rule verification items with subtle inline status badges."""
    lines: list[str] = []
    for rc in rule_checks:
        match = _RULE_STATUS_RE.search(rc)
        tag = match.group(1).upper() if match else "CHECK"
        clean_text = _RULE_STATUS_RE.sub(" ", rc).strip()
        safe_text = clean_text.replace("[", "\\[").replace("]", "\\]")

        if tag == "PASS":
            badge = ":green-badge[Pass]"
        elif tag in ("FAIL", "INELIGIBLE", "NOT_ELIGIBLE"):
            badge = ":red-badge[Fail]"
        else:
            badge = ":orange-badge[Check]"

        lines.append(f"- {badge} {safe_text}")

    if lines:
        st.markdown("\n".join(lines))


def _resolve_annual_income() -> int:
    """Return the final annual income integer, converting monthly if needed."""
    if st.session_state.get("income_mode") == "monthly":
        return int(st.session_state.get("citizen_income_monthly", 0)) * 12
    return int(st.session_state.get("citizen_income", 0))


def _resolve_district() -> str:
    """Return the final district string from selectbox + optional Other text."""
    sel = st.session_state.get("citizen_district", "Not Specified")
    if sel == "Other":
        other = st.session_state.get("district_other_text", "").strip()
        return other if other else "Not Specified"
    return sel if sel and sel != "Not Specified" else "Not Specified"


def _ingest_pdf_files(pdf_files: list[Any], *, show_inline_success: bool = False) -> list[str]:
    """Upload and index one or more PDF files into the configured File Search Store."""
    config = load_existing_config() or {}
    store_name = config.get("file_search_store_name", "")
    uploaded_files: list[str] = list(config.get("uploaded_files", []))
    scheme_metadata: dict[str, dict[str, Any]] = dict(config.get("scheme_metadata") or {})

    if not store_name:
        st.error(_t("sidebar_index_missing"), icon=":material/error:")
        return []

    ingested: list[str] = []
    client = get_client()

    for pdf_file in pdf_files:
        filename = Path(pdf_file.name).name
        PDF_DIR.mkdir(parents=True, exist_ok=True)
        dest_path = PDF_DIR / filename
        dest_path.write_bytes(pdf_file.getvalue())

        with st.spinner(_t("sidebar_indexing").format(filename=filename)):
            try:
                operation = client.file_search_stores.upload_to_file_search_store(
                    file=str(dest_path),
                    file_search_store_name=store_name,
                    config={"display_name": filename},
                )
                poll_until_done(client, operation, filename)
                if filename not in uploaded_files:
                    uploaded_files.append(filename)
                scheme_metadata[filename] = extract_scheme_metadata(str(dest_path), client=client)
                save_config(store_name, uploaded_files, scheme_metadata)
                ingested.append(filename)
                if show_inline_success:
                    st.success(
                        _t("sidebar_indexed_ok").format(filename=filename),
                        icon=":material/check_circle:",
                    )
            except Exception as exc:
                st.error(
                    _t("sidebar_index_fail").format(filename=filename, error=exc),
                    icon=":material/error:",
                )

    return ingested


_EXT_MIME_MAP: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _resolve_proof_mime(uploaded_file: Any) -> str:
    """Resolve a clean MIME type for an uploaded proof file."""
    raw_type = (getattr(uploaded_file, "type", None) or "").strip().lower()
    if raw_type in _EXT_MIME_MAP.values():
        return raw_type
    ext = Path(getattr(uploaded_file, "name", "") or "").suffix.lower()
    return _EXT_MIME_MAP.get(ext, "application/octet-stream")


def _prepare_live_status_surface(body_slot: Any, status_slot: Any) -> Any:
    """Clear stale body placeholder, fire analyzing toast, and return top status container."""
    if body_slot is not None:
        body_slot.empty()
    st.toast(_t("toast_analyzing"), icon=":material/search:")
    if status_slot is not None:
        return status_slot.container()
    return st.container()


def _make_stage_updater(status_box: Any):
    """Return an on_stage_update callback that updates the live st.status header and log."""
    def _on_stage(stage_msg: str) -> None:
        low = stage_msg.lower()
        if "searching" in low or "stage 1" in low:
            label = _t("stage_searching_pdfs")
        elif "verifying" in low or "drafting" in low or "stage 2" in low:
            label = _t("stage_verifying_rules")
        else:
            label = stage_msg
        status_box.update(label=label, state="running", expanded=True)
        status_box.write(label)

    return _on_stage


def _run_evaluation(
    profile: dict[str, Any],
    query_text: str,
    force_fresh: bool,
    *,
    verified_documents: list[dict] | None = None,
    body_slot: Any = None,
    status_slot: Any = None,
) -> bool:
    """Check cache, then call evaluate_citizen inside a single top-of-page st.status."""
    cache_key = _make_cache_key(profile, query_text, verified_documents)
    cache: dict[str, Any] = st.session_state["eval_cache"]

    if not force_fresh and cache_key in cache:
        if body_slot is not None:
            body_slot.empty()
        st.session_state["rag_result"] = cache[cache_key]
        st.session_state["rag_profile"] = profile
        st.session_state["rag_error"] = None
        st.session_state["eval_counter"] += 1
        st.session_state["_cache_hit"] = True
        return True

    surface = _prepare_live_status_surface(body_slot, status_slot)
    with surface:
        with st.status(_t("status_running"), expanded=True) as status:
            try:
                pipeline_start = time.perf_counter()

                def _status_callback(msg: str) -> None:
                    if not msg.startswith("Stage "):
                        st.caption(msg)

                result = evaluate_citizen(
                    profile,
                    query_text,
                    status_callback=_status_callback,
                    verified_documents=verified_documents,
                    on_stage_update=_make_stage_updater(status),
                )
                pipeline_elapsed = time.perf_counter() - pipeline_start

                st.session_state["rag_result"] = result
                st.session_state["rag_profile"] = profile
                st.session_state["rag_error"] = None
                st.session_state["eval_counter"] += 1
                st.session_state["_cache_hit"] = False
                cache[cache_key] = result

                status.update(
                    label=f"{_t('status_complete')} ({pipeline_elapsed:.1f}s total)",
                    state="complete",
                    expanded=False,
                )
                return True
            except Exception as exc:
                st.session_state["rag_result"] = None
                st.session_state["rag_error"] = str(exc)
                status.update(
                    label=_t("status_failed"),
                    state="error",
                    expanded=True,
                )
                return False


def _run_proof_verification(
    proof_files: list[Any],
    assessment: dict[str, Any],
    *,
    body_slot: Any = None,
    status_slot: Any = None,
) -> bool:
    """Analyze uploaded citizen proof files in memory and re-run evaluation."""
    file_tuples = [
        (Path(f.name).name, f.getvalue(), _resolve_proof_mime(f))
        for f in proof_files
    ]
    rule_checks = list(assessment.get("rule_checks") or [])
    pending_rules = [
        rc
        for rc in rule_checks
        if any(tag in rc.upper() for tag in ("[NEEDS_VERIFICATION]", "[CHECK]", "[VERIFY]"))
    ] or rule_checks
    scheme_name = str(assessment.get("matched_scheme") or "Government Scheme")
    query_text = st.session_state.get("citizen_query", "").strip()
    profile = _build_profile_payload()

    surface = _prepare_live_status_surface(body_slot, status_slot)
    with surface:
        with st.status(_t("stage_analyzing_proofs"), expanded=True) as status:
            pipeline_start = time.perf_counter()
            try:
                status.write(_t("stage_analyzing_proofs"))

                def _detail_cb(msg: str) -> None:
                    if not msg.startswith("Stage "):
                        st.caption(msg)

                findings = analyze_citizen_documents(
                    file_tuples,
                    scheme_name=scheme_name,
                    pending_rules=pending_rules,
                    status_callback=_detail_cb,
                )
                st.session_state["verified_documents"] = findings
                st.session_state["proof_widget_version"] = (
                    int(st.session_state.get("proof_widget_version", 0)) + 1
                )

                result = evaluate_citizen(
                    profile,
                    query_text,
                    status_callback=_detail_cb,
                    verified_documents=findings,
                    on_stage_update=_make_stage_updater(status),
                )
                pipeline_elapsed = time.perf_counter() - pipeline_start

                cache_key = _make_cache_key(profile, query_text, findings)
                st.session_state["eval_cache"][cache_key] = result
                st.session_state["rag_result"] = result
                st.session_state["rag_profile"] = profile
                st.session_state["rag_error"] = None
                st.session_state["eval_counter"] += 1
                st.session_state["_cache_hit"] = False
                st.session_state["_pending_toast"] = _t("proof_verified_toast")

                status.update(
                    label=f"{_t('status_complete')} ({pipeline_elapsed:.1f}s total)",
                    state="complete",
                    expanded=False,
                )
                return True
            except Exception as exc:
                st.session_state["rag_result"] = None
                st.session_state["rag_error"] = str(exc)
                status.update(
                    label=_t("status_failed"),
                    state="error",
                    expanded=True,
                )
                return False


def _run_intake_pipeline(
    *,
    audio_bytes: bytes | None,
    raw_text: str,
    audio_mime: str = "audio/wav",
    force_fresh: bool = False,
    body_slot: Any = None,
    status_slot: Any = None,
) -> bool:
    """Run unified 2-stage extraction + RAG evaluation inside a single top-level st.status."""
    _clear_previous_result()
    _clear_verified_documents()

    new_hash = _make_intake_hash(audio_bytes, raw_text)
    last_hash = st.session_state.get("_last_intake_hash", "")

    surface = _prepare_live_status_surface(body_slot, status_slot)
    with surface:
        with st.status(_t("status_running"), expanded=True) as pipeline_status:
            pipeline_start = time.perf_counter()

            if new_hash != last_hash:
                stage1_start = time.perf_counter()
                pipeline_status.update(label=_t("status_extracting"), state="running", expanded=True)
                pipeline_status.write(_t("status_extracting"))
                try:
                    def _ext_cb(msg: str) -> None:
                        pipeline_status.write(msg)

                    extraction_result = extract_citizen_profile(
                        audio_bytes=audio_bytes if audio_bytes else None,
                        audio_mime=audio_mime,
                        raw_text=raw_text if raw_text else None,
                        status_callback=_ext_cb,
                    )
                    extracted = extraction_result["profile"]
                    st.session_state["_understood_profile"] = extracted
                    st.session_state["_last_intake_hash"] = new_hash

                    stage1_elapsed = time.perf_counter() - stage1_start
                    size_info = ""
                    if audio_bytes:
                        size_kb = len(audio_bytes) / 1024
                        size_info = f" (Audio: {size_kb:.0f} KB)"
                    pipeline_status.write(
                        f":material/check: Profile extracted in {stage1_elapsed:.1f}s{size_info}"
                    )
                except Exception as exc:
                    st.session_state["rag_error"] = str(exc)
                    pipeline_status.update(
                        label=_t("status_failed"),
                        state="error",
                        expanded=True,
                    )
                    return False
            else:
                extracted = st.session_state.get("_understood_profile")

            if extracted is None:
                pipeline_status.update(
                    label=_t("status_failed"),
                    state="error",
                    expanded=True,
                )
                return False

            # Populate canonical & drawer fields from extracted profile cleanly
            extracted_district = extracted.district or ""
            if extracted_district in _DISTRICT_OPTIONS and extracted_district != "Not Specified":
                sel_district = extracted_district
                other_text = ""
            elif extracted_district:
                sel_district = "Other"
                other_text = extracted_district
            else:
                sel_district = "Not Specified"
                other_text = ""

            annual_income = extracted.annual_income if extracted.annual_income is not None else 0
            _save_profile_dict(
                {
                    "full_name": extracted.full_name or "",
                    "age": extracted.age if extracted.age is not None else 0,
                    "district": sel_district,
                    "district_other": other_text,
                    "occupation": extracted.occupation or "",
                    "income_mode": "yearly",
                    "income_value": annual_income,
                }
            )

            query_from_extraction = (extracted.citizen_query or "").strip()
            query_text = query_from_extraction or raw_text
            st.session_state["citizen_query"] = query_text

            profile = {
                "name": extracted.full_name or "Not specified",
                "age": extracted.age if extracted.age is not None else "Not specified",
                "district": _resolve_district() or "Not specified",
                "occupation": extracted.occupation or "Not specified",
                "annual_family_income": annual_income if annual_income else "Not specified",
            }

            # Stage 2: RAG evaluation
            stage2_start = time.perf_counter()
            cache_key = _make_cache_key(profile, query_text)
            eval_cache: dict[str, Any] = st.session_state["eval_cache"]

            if not force_fresh and cache_key in eval_cache:
                st.session_state["rag_result"] = eval_cache[cache_key]
                st.session_state["rag_profile"] = profile
                st.session_state["rag_error"] = None
                st.session_state["eval_counter"] += 1
                st.session_state["_cache_hit"] = True
                stage2_elapsed = time.perf_counter() - stage2_start
                pipeline_status.write(
                    f":material/check: Scheme rules & letters verified in {stage2_elapsed:.1f}s (cached)"
                )
            else:
                try:
                    def _eval_cb(msg: str) -> None:
                        if not msg.startswith("Stage "):
                            pipeline_status.caption(msg)

                    result = evaluate_citizen(
                        profile,
                        query_text,
                        status_callback=_eval_cb,
                        on_stage_update=_make_stage_updater(pipeline_status),
                    )
                    stage2_elapsed = time.perf_counter() - stage2_start
                    pipeline_status.write(
                        f":material/check: Scheme rules & letters verified in {stage2_elapsed:.1f}s"
                    )

                    st.session_state["rag_result"] = result
                    st.session_state["rag_profile"] = profile
                    st.session_state["rag_error"] = None
                    st.session_state["eval_counter"] += 1
                    st.session_state["_cache_hit"] = False
                    eval_cache[cache_key] = result
                except Exception as exc:
                    st.session_state["rag_result"] = None
                    st.session_state["rag_error"] = str(exc)
                    pipeline_status.update(
                        label=_t("status_failed"),
                        state="error",
                        expanded=True,
                    )
                    return False

            total_elapsed = time.perf_counter() - pipeline_start
            pipeline_status.update(
                label=f"{_t('status_complete')} ({total_elapsed:.1f}s total)",
                state="complete",
                expanded=False,
            )
            return True


def _handle_chat_submission(
    submission: Any,
    *,
    force_fresh: bool = False,
    rerun_on_success: bool = False,
    body_slot: Any = None,
    status_slot: Any = None,
) -> None:
    """Process any combination of PDFs, audio, and text from st.chat_input."""
    files = list(getattr(submission, "files", None) or [])
    audio_obj = getattr(submission, "audio", None)
    audio_bytes: bytes | None = audio_obj.getvalue() if audio_obj is not None else None
    audio_mime: str = getattr(audio_obj, "type", None) or "audio/wav"
    raw_text: str = (getattr(submission, "text", None) or "").strip()

    ingested_names: list[str] = []
    if files:
        ingested_names = _ingest_pdf_files(files, show_inline_success=False)
        if ingested_names:
            st.session_state["_pending_toast"] = " · ".join(
                _t("pdf_ingest_success").format(filename=fn) for fn in ingested_names
            )

    if audio_bytes or raw_text:
        ok = _run_intake_pipeline(
            audio_bytes=audio_bytes,
            raw_text=raw_text,
            audio_mime=audio_mime,
            force_fresh=force_fresh,
            body_slot=body_slot,
            status_slot=status_slot,
        )
        if ok or body_slot is not None or rerun_on_success or ingested_names:
            st.rerun()
    elif files:
        # Only PDF(s) were attached — ingest cleanly without a missing-question warning
        st.rerun()


# ── Sidebar & Header ─────────────────────────────────────────────────────────

def _render_sidebar() -> None:
    with st.sidebar:
        st.header(_t("sidebar_kb_heading"), icon=":material/library_books:")

        config = load_existing_config() or {}
        store_name = config.get("file_search_store_name", "")
        uploaded_files: list[str] = config.get("uploaded_files", [])

        st.subheader(
            f"{_t('sidebar_indexed_pdfs')} ({len(uploaded_files)})",
            icon=":material/description:",
        )
        if uploaded_files:
            for fname in uploaded_files:
                st.markdown(f"- `{fname}`")
        else:
            st.warning(_t("sidebar_no_pdfs"), icon=":material/warning:")

        st.subheader(_t("sidebar_presets_heading"), icon=":material/play_circle:")
        for idx, preset in enumerate(DEMO_PRESETS):
            st.button(
                preset["label"],
                key=f"preset_btn_{idx}",
                width="stretch",
                on_click=_apply_preset,
                args=(preset,),
            )

        st.subheader(_t("sidebar_upload_heading"), icon=":material/upload_file:")
        uploaded_pdf = st.file_uploader(
            _t("sidebar_upload_label"),
            type=["pdf"],
            key="sidebar_pdf_uploader",
        )
        if st.button(
            _t("sidebar_index_btn"),
            icon=":material/upload:",
            width="stretch",
            disabled=uploaded_pdf is None,
        ):
            if uploaded_pdf is not None:
                ingested = _ingest_pdf_files([uploaded_pdf], show_inline_success=True)
                if ingested:
                    st.session_state["_pending_toast"] = _t("pdf_ingest_success").format(
                        filename=ingested[0]
                    )
                    st.rerun()

        with st.expander(_t("system_info_expander"), expanded=False, icon=":material/settings:"):
            st.caption(_t("sidebar_store_id"))
            st.code(store_name or _t("sidebar_store_missing"), language=None)

            st.caption(_t("sidebar_fallback_chain"))
            st.info(" -> ".join(FALLBACK_MODELS))


def _render_citizen_profile_fields(key_prefix: str) -> dict[str, Any]:
    """Render the shared 5-field citizen profile form and return current values."""
    if f"{key_prefix}full_name" not in st.session_state:
        _seed_prefix_from_canonical(key_prefix)

    full_name = st.text_input(_t("label_name"), key=f"{key_prefix}full_name")

    raw_age = int(st.session_state.get(f"{key_prefix}age", 0) or 0)
    clamped_age = max(0, min(120, raw_age))
    if raw_age != clamped_age:
        st.session_state[f"{key_prefix}age"] = clamped_age
    age = int(
        st.number_input(
            _t("label_age"),
            min_value=0,
            max_value=120,
            step=1,
            key=f"{key_prefix}age",
            help=_t("age_help_text"),
        )
    )

    if st.session_state.get(f"{key_prefix}district") not in _DISTRICT_OPTIONS:
        st.session_state[f"{key_prefix}district"] = "Not Specified"
    district = st.selectbox(
        _t("label_district"),
        options=_DISTRICT_OPTIONS,
        key=f"{key_prefix}district",
    )
    district_other = ""
    if district == "Other":
        district_other = st.text_input(
            _t("label_district_other"),
            key=f"{key_prefix}district_other",
            placeholder=_t("district_other_placeholder"),
        )

    occupation = st.text_input(_t("label_occupation"), key=f"{key_prefix}occupation")

    income_opts = [_t("income_toggle_monthly"), _t("income_toggle_yearly")]
    prev_mode = st.session_state.get(f"{key_prefix}_income_mode_val", "yearly")
    toggle_key = f"{key_prefix}_income_toggle"
    if st.session_state.get(toggle_key) not in income_opts:
        st.session_state[toggle_key] = (
            income_opts[0] if prev_mode == "monthly" else income_opts[1]
        )

    selected_mode = st.segmented_control(
        _t("label_income"),
        options=income_opts,
        selection_mode="single",
        key=toggle_key,
        label_visibility="collapsed",
    )
    if selected_mode is None:
        selected_mode = income_opts[0] if prev_mode == "monthly" else income_opts[1]

    income_mode = "monthly" if selected_mode == income_opts[0] else "yearly"
    if income_mode != prev_mode:
        if income_mode == "monthly":
            yr_val = int(st.session_state.get(f"{key_prefix}income_yearly", 0) or 0)
            if yr_val > 0 and int(st.session_state.get(f"{key_prefix}income_monthly", 0) or 0) == 0:
                st.session_state[f"{key_prefix}income_monthly"] = yr_val // 12
        else:
            mo_val = int(st.session_state.get(f"{key_prefix}income_monthly", 0) or 0)
            if mo_val > 0:
                st.session_state[f"{key_prefix}income_yearly"] = mo_val * 12
        st.session_state[f"{key_prefix}_income_mode_val"] = income_mode

    if income_mode == "monthly":
        income_value = int(
            st.number_input(
                _t("income_toggle_monthly"),
                min_value=0,
                step=1000,
                key=f"{key_prefix}income_monthly",
            )
        )
        annual_computed = income_value * 12
        st.caption(_t("income_annual_display").format(amount=annual_computed))
    else:
        income_value = int(
            st.number_input(
                _t("label_income"),
                min_value=0,
                step=10000,
                key=f"{key_prefix}income_yearly",
            )
        )

    return {
        "full_name": full_name,
        "age": age,
        "district": district,
        "district_other": district_other,
        "occupation": occupation,
        "income_mode": income_mode,
        "income_value": income_value,
    }


def _open_profile_dialog() -> None:
    """Open the Top-Bar Citizen Profile modal editor."""
    @st.dialog(_t("profile_modal_title"))
    def _profile_dialog() -> None:
        st.caption(_t("profile_modal_subtitle"))
        profile_vals = _render_citizen_profile_fields(key_prefix="profile_modal_")

        has_active_verdict = (
            st.session_state.get("rag_result") is not None
            or st.session_state.get("rag_error") is not None
        )

        if has_active_verdict:
            c1, c2 = st.columns(2, gap="small")
            with c1:
                if st.button(
                    _t("btn_save_recheck"),
                    type="primary",
                    icon=":material/refresh:",
                    width="stretch",
                    key="profile_modal_save_recheck",
                ):
                    _save_profile_dict(profile_vals)
                    st.session_state["_pending_profile_recheck"] = True
                    st.session_state["_pending_toast"] = _t("profile_saved_toast")
                    st.rerun()
            with c2:
                if st.button(
                    _t("btn_save_profile"),
                    type="secondary",
                    icon=":material/save:",
                    width="stretch",
                    key="profile_modal_save",
                ):
                    _save_profile_dict(profile_vals)
                    st.session_state["_pending_toast"] = _t("profile_saved_toast")
                    st.rerun()
        else:
            if st.button(
                _t("btn_save_profile"),
                type="primary",
                icon=":material/save:",
                width="stretch",
                key="profile_modal_save",
            ):
                _save_profile_dict(profile_vals)
                st.session_state["_pending_toast"] = _t("profile_saved_toast")
                st.rerun()

        if st.button(
            _t("btn_clear_profile"),
            type="secondary",
            icon=":material/delete_outline:",
            width="stretch",
            key="profile_modal_clear",
        ):
            _clear_profile_fields()
            st.session_state["_pending_toast"] = _t("profile_cleared_toast")
            st.rerun()

    _profile_dialog()


def _open_scheme_ask_dialog(scheme_info: dict[str, Any]) -> None:
    """Prompt for citizen details before evaluating a clicked scheme."""
    lang = st.session_state.get("ui_lang", "en")
    scheme_title = scheme_info["title_ta"] if lang == "ta" else scheme_info["title_en"]
    ask_query = scheme_info["ask_ta"] if lang == "ta" else scheme_info["ask_en"]
    dialog_title = _t("scheme_modal_title").format(scheme_title=scheme_title)

    @st.dialog(dialog_title)
    def _scheme_dialog() -> None:
        st.caption(_t("scheme_modal_hint"))
        profile_vals = _render_citizen_profile_fields(key_prefix="scheme_modal_")

        if st.button(
            _t("btn_check_eligibility"),
            type="primary",
            icon=":material/verified_user:",
            width="stretch",
            key="scheme_modal_submit",
        ):
            _save_profile_dict(profile_vals)
            st.session_state["citizen_query"] = ask_query
            st.session_state["_pending_scheme_ask_query"] = ask_query
            st.rerun()

    _scheme_dialog()


def _render_header_with_lang() -> None:
    """Render title, Citizen Profile pill, and English | தமிழ் switcher at the page top."""
    title_col, profile_col, lang_col = st.columns([3.4, 1.35, 1.05], vertical_alignment="center")
    with title_col:
        st.title(_t("page_title"), icon=":material/account_balance:")
        st.caption(_t("page_subtitle"))
    with profile_col:
        chip_label, chip_icon = _format_profile_chip()
        if st.button(
            chip_label,
            icon=chip_icon,
            key="btn_top_profile",
            type="secondary",
            width="stretch",
        ):
            if not st.session_state.get("_dialog_opened_this_run"):
                st.session_state["_dialog_opened_this_run"] = True
                _seed_prefix_from_canonical("profile_modal_")
                _open_profile_dialog()
    with lang_col:
        lang_options = ["English", "தமிழ்"]
        lang_map = {"English": "en", "தமிழ்": "ta"}
        reverse_map = {"en": "English", "ta": "தமிழ்"}

        current_code = st.session_state.get("ui_lang", "en")
        current_display = reverse_map.get(current_code, "English")

        selected = st.segmented_control(
            "Language",
            options=lang_options,
            default=current_display,
            selection_mode="single",
            key="_lang_switcher_seg",
            label_visibility="collapsed",
        )

        if selected is None:
            selected = current_display

        new_code = lang_map[selected]

        if new_code != current_code:
            st.session_state["_prev_ui_lang"] = current_code
            st.session_state["ui_lang"] = new_code
            st.rerun()


# ── Home State ───────────────────────────────────────────────────────────────

def _render_scheme_directory_row(
    fname: str,
    info: dict[str, Any],
    *,
    key_prefix: str,
    idx: int,
    lang: str,
    body_slot: Any = None,
    status_slot: Any = None,
) -> None:
    """Render a single Active, Indexed, or Closed scheme row with profile-aware Ask."""
    title = info["title_ta"] if lang == "ta" else info["title_en"]
    dept = info["dept_ta"] if lang == "ta" else info["dept_en"]
    ask_query = info["ask_ta"] if lang == "ta" else info["ask_en"]
    status = info.get("status", "indexed")

    if status == "closed":
        pill_class = "civic-closed-pill"
        pill_label = html.escape(_t("scheme_status_closed"))
        dot_html = '<span style="width:6px;height:6px;border-radius:50%;background:currentColor;opacity:0.75;"></span>'
    elif status == "active":
        pill_class = "civic-active-pill"
        pill_label = html.escape(_t("scheme_status_active"))
        dot_html = '<span style="width:6px;height:6px;border-radius:50%;background:currentColor;"></span>'
    else:
        pill_class = "civic-indexed-pill"
        pill_label = html.escape(_t("scheme_status_indexed"))
        dot_html = '<span style="width:6px;height:6px;border-radius:50%;background:currentColor;opacity:0.8;"></span>'

    row_icon, row_info, row_status, row_action = st.columns(
        [0.45, 5.2, 1.15, 1.3],
        vertical_alignment="center",
    )
    with row_icon:
        st.markdown(info["icon"])
    with row_info:
        st.markdown(
            f'<div class="civic-scheme-title">{html.escape(title)}</div>'
            f'<div class="civic-scheme-dept">{html.escape(dept)} · '
            f'<code>{html.escape(fname)}</code></div>',
            unsafe_allow_html=True,
        )
    with row_status:
        st.markdown(
            f'<span class="{pill_class}">{dot_html}{pill_label}</span>',
            unsafe_allow_html=True,
        )
    with row_action:
        if st.button(
            _t("scheme_ask_btn"),
            key=f"scheme_ask_{key_prefix}_{idx}",
            type="secondary",
            icon=":material/arrow_forward:",
            width="stretch",
        ):
            if _has_citizen_profile():
                _clear_previous_result()
                _clear_verified_documents()
                st.session_state["_understood_profile"] = None
                st.session_state["citizen_query"] = ask_query
                _run_evaluation(
                    _build_profile_payload(),
                    ask_query,
                    force_fresh=False,
                    body_slot=body_slot,
                    status_slot=status_slot,
                )
                st.rerun()
            elif not st.session_state.get("_dialog_opened_this_run"):
                st.session_state["_dialog_opened_this_run"] = True
                _seed_prefix_from_canonical("scheme_modal_")
                _open_scheme_ask_dialog(info)


def _render_active_schemes_card(*, body_slot: Any = None, status_slot: Any = None) -> None:
    """Render Active Schemes directory card and optional Closed / Archived section."""
    config = load_existing_config() or {}
    uploaded_files: list[str] = config.get("uploaded_files", [])
    stored_metadata: dict[str, Any] = config.get("scheme_metadata") or {}
    lang = st.session_state.get("ui_lang", "en")

    active_items: list[tuple[str, dict[str, Any]]] = []
    closed_items: list[tuple[str, dict[str, Any]]] = []
    for fname in uploaded_files:
        info = _get_scheme_display_info(fname, stored_metadata)
        if info.get("status") == "closed":
            closed_items.append((fname, info))
        else:
            active_items.append((fname, info))

    with st.container(border=True):
        st.markdown(
            f"#### :material/policy: {_t('active_schemes_heading')} ({len(active_items)})"
        )
        st.caption(_t("active_schemes_subheading"))

        if not uploaded_files:
            st.info(_t("no_schemes_home"), icon=":material/info:")
            return

        for idx, (fname, info) in enumerate(active_items):
            _render_scheme_directory_row(
                fname,
                info,
                key_prefix="active",
                idx=idx,
                lang=lang,
                body_slot=body_slot,
                status_slot=status_slot,
            )
            if idx < len(active_items) - 1:
                st.divider()

    if closed_items:
        st.write("")
        with st.container(border=True):
            st.markdown(
                f"#### :material/inventory_2: {_t('closed_schemes_heading')} ({len(closed_items)})"
            )
            st.caption(_t("closed_schemes_subheading"))
            for idx, (fname, info) in enumerate(closed_items):
                _render_scheme_directory_row(
                    fname,
                    info,
                    key_prefix="closed",
                    idx=idx,
                    lang=lang,
                    body_slot=body_slot,
                    status_slot=status_slot,
                )
                if idx < len(closed_items) - 1:
                    st.divider()


def _render_home_state(*, body_slot: Any = None, status_slot: Any = None) -> None:
    """Render clean single-column frontier-AI Home State."""
    lang = st.session_state.get("ui_lang", "en")

    # 1. Unified single input bar inside a crisp bordered Civic Teal container
    with st.container(border=True):
        st.markdown(
            textwrap.dedent(
                f"""
                <div class="civic-intake-header">
                    <div class="civic-intake-title">{html.escape(_t("unified_input_heading"))}</div>
                    <div class="civic-intake-sub">{html.escape(_t("unified_input_subheading"))}</div>
                </div>
                """
            ).strip(),
            unsafe_allow_html=True,
        )
        submission = st.chat_input(
            placeholder=_t("unified_input_placeholder"),
            accept_audio=True,
            accept_file=True,
            file_type=["pdf"],
            key="civic_unified_input",
        )

    if submission:
        _handle_chat_submission(
            submission,
            force_fresh=False,
            rerun_on_success=True,
            body_slot=body_slot,
            status_slot=status_slot,
        )

    # 2. Compact "Try asking" row of 4 clickable starter query chips
    st.caption(f":material/tips_and_updates: **{_t('try_asking_heading')}**")
    chip_cols = st.columns(4, gap="small")
    for idx, chip in enumerate(STARTER_CHIPS):
        label = chip["label_ta"] if lang == "ta" else chip["label_en"]
        query_text = chip["query_ta"] if lang == "ta" else chip["query_en"]
        with chip_cols[idx]:
            if st.button(
                label,
                key=f"starter_chip_{idx}",
                type="secondary",
                icon=chip["icon"],
                width="stretch",
            ):
                _run_intake_pipeline(
                    audio_bytes=None,
                    raw_text=query_text,
                    body_slot=body_slot,
                    status_slot=status_slot,
                )
                st.rerun()

    st.write("")

    # 3. Active Schemes directory card
    _render_active_schemes_card(body_slot=body_slot, status_slot=status_slot)


# ── Results State Components ─────────────────────────────────────────────────

def _render_details_drawer(*, body_slot: Any = None, status_slot: Any = None) -> None:
    """Render the collapsible 'Review / Edit Citizen Details' drawer."""
    expanded = st.session_state.get("expand_details", False)

    with st.expander(_t("details_expander"), expanded=expanded, icon=":material/edit:"):
        st.caption(_t("form_heading"))

        drawer_vals = _render_citizen_profile_fields(key_prefix="drawer_")

        st.text_area(
            _t("label_query"),
            key="citizen_query",
            height=120,
            placeholder=_t("placeholder_query"),
        )

        force_fresh_inside = st.checkbox(
            _t("chk_force_fresh"),
            value=False,
            key="_force_fresh_drawer",
        )

        if st.button(
            _t("btn_analyze"),
            type="secondary",
            icon=":material/refresh:",
            width="stretch",
            key="btn_recheck",
        ):
            _save_profile_dict(drawer_vals)
            _clear_previous_result()
            query_text = st.session_state.get("citizen_query", "").strip()
            if not query_text:
                st.warning(_t("warn_empty_query"), icon=":material/warning:")
            else:
                active_docs = st.session_state.get("verified_documents") or None
                _run_evaluation(
                    _build_profile_payload(),
                    query_text,
                    force_fresh_inside,
                    verified_documents=active_docs,
                    body_slot=body_slot,
                    status_slot=status_slot,
                )
                st.rerun()


def _render_supporting_proof_uploader(
    verdict: str,
    assessment: dict[str, Any],
    *,
    body_slot: Any = None,
    status_slot: Any = None,
) -> None:
    """Render in-memory citizen proof uploader & verified findings summary below checklist."""
    norm_verdict = (verdict or "NOT_IN_DOCUMENT").strip().upper()

    def _render_uploader_controls() -> None:
        st.caption(f":material/security: {_t('proof_privacy_caption')}")
        proof_files = st.file_uploader(
            _t("proof_uploader_label"),
            type=["pdf", "png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            max_upload_size=10,
            on_change="ignore",
            key=f"proof_uploader_{st.session_state.get('proof_widget_version', 0)}",
        )
        if st.button(
            _t("btn_verify_docs"),
            type="primary",
            icon=":material/verified:",
            key="btn_verify_docs",
        ):
            if not proof_files:
                st.warning(_t("proof_no_files_warn"), icon=":material/warning:")
            else:
                _run_proof_verification(
                    list(proof_files),
                    assessment,
                    body_slot=body_slot,
                    status_slot=status_slot,
                )
                st.rerun()

    if norm_verdict == "NEEDS_VERIFICATION":
        with st.container(border=True):
            st.markdown(f"#### :material/fact_check: {_t('proof_uploader_heading')}")
            _render_uploader_controls()
    elif norm_verdict != "NOT_IN_DOCUMENT":
        with st.expander(
            _t("proof_uploader_expander"),
            expanded=False,
            icon=":material/upload_file:",
        ):
            _render_uploader_controls()

    verified_docs: list[dict[str, Any]] = st.session_state.get("verified_documents") or []
    if verified_docs:
        with st.container(border=True):
            hdr_col, btn_col = st.columns([3, 1], vertical_alignment="center")
            with hdr_col:
                st.markdown(f"#### :material/verified: {_t('proof_findings_heading')}")
            with btn_col:
                if st.button(
                    _t("btn_clear_proofs"),
                    type="secondary",
                    icon=":material/delete_sweep:",
                    width="stretch",
                    key="btn_clear_proofs",
                ):
                    _clear_verified_documents()
                    query_text = st.session_state.get("citizen_query", "").strip()
                    if query_text:
                        _run_evaluation(
                            _build_profile_payload(),
                            query_text,
                            force_fresh=False,
                            verified_documents=None,
                            body_slot=body_slot,
                            status_slot=status_slot,
                        )
                    st.session_state["_pending_toast"] = _t("proof_cleared_toast")
                    st.rerun()

            for idx, item in enumerate(verified_docs):
                fname = str(item.get("filename") or f"Document {idx + 1}")
                doc_type = str(item.get("document_type") or "Document")
                conf = str(item.get("confidence") or "medium").lower()
                if conf == "high":
                    conf_badge = ":green-badge[High]"
                elif conf == "low":
                    conf_badge = ":red-badge[Low]"
                else:
                    conf_badge = ":orange-badge[Medium]"

                st.markdown(f"**{fname}** — {doc_type} {conf_badge}")
                facts = item.get("verified_facts") or []
                if facts:
                    st.markdown("\n".join(f"- {fact}" for fact in facts))
                impact = (item.get("rule_impact") or "").strip()
                if impact:
                    st.caption(f"**{_t('proof_impact_label')}:** {impact}")
                if idx < len(verified_docs) - 1:
                    st.divider()


def _render_results_state(*, body_slot: Any = None, status_slot: Any = None) -> None:
    """Render the 2-column Results Dashboard when an active verdict or error exists."""
    left_col, right_col = st.columns([1, 1.45], gap="large")

    # ── Left Column: Follow-up Bar, Reset, Understood Details, Editable Drawer
    with left_col:
        with st.container(border=True):
            submission = st.chat_input(
                placeholder=_t("followup_input_placeholder"),
                accept_audio=True,
                accept_file=True,
                file_type=["pdf"],
                key="civic_unified_input",
            )

        if submission:
            _handle_chat_submission(
                submission,
                force_fresh=False,
                rerun_on_success=True,
                body_slot=body_slot,
                status_slot=status_slot,
            )

        if st.button(
            _t("btn_new_check"),
            type="secondary",
            icon=":material/refresh:",
            width="stretch",
            key="btn_new_check",
        ):
            _reset_citizen()
            st.rerun()

        understood = st.session_state.get("_understood_profile")
        if understood is not None:
            _render_understood_strip(understood)

        _render_details_drawer(body_slot=body_slot, status_slot=status_slot)

    # ── Right Column: Grounded Decision & Automated Workflow ──────────────────
    with right_col:
        st.subheader(_t("right_heading"), icon=":material/verified_user:")

        stored_error = st.session_state.get("rag_error")
        if stored_error:
            st.error(_t("eval_fail").format(error=stored_error), icon=":material/error:")
            return

        result = st.session_state.get("rag_result")
        saved_profile = st.session_state.get("rag_profile") or {}
        if not result:
            return

        if st.session_state.get("_cache_hit"):
            st.badge(_t("cache_badge"), icon=":material/bolt:", color="primary")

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
            st.warning(abstention_note, icon=":material/warning:")

        # Bilingual Explanations — Tamil-first when ui_lang == "ta"
        lang = st.session_state.get("ui_lang", "en")
        if lang == "ta":
            exp_tabs = [
                (_t("tab_ta_explanation"), assessment.get("summary_ta", "")),
                (_t("tab_en_explanation"), assessment.get("summary_en", "")),
            ]
        else:
            exp_tabs = [
                (_t("tab_en_explanation"), assessment.get("summary_en", "")),
                (_t("tab_ta_explanation"), assessment.get("summary_ta", "")),
            ]
        tab_first, tab_second = st.tabs([exp_tabs[0][0], exp_tabs[1][0]])
        with tab_first:
            st.write(exp_tabs[0][1])
        with tab_second:
            st.write(exp_tabs[1][1])

        # On-Demand Voice-Out ("தமிழில் ஒலிவடிவில் கேளுங்கள்" / "Listen in English")
        tts_just_clicked = False
        with st.container(horizontal=True):
            if st.button(_t("btn_listen_ta"), icon=":material/volume_up:", key="btn_listen_ta"):
                st.session_state["_tts_active_lang"] = "ta"
                tts_just_clicked = True
            if st.button(_t("btn_listen_en"), icon=":material/volume_up:", key="btn_listen_en"):
                st.session_state["_tts_active_lang"] = "en"
                tts_just_clicked = True

        active_tts_lang = st.session_state.get("_tts_active_lang")
        if active_tts_lang in ("ta", "en"):
            speech_text = _build_verdict_speech_text(assessment, active_tts_lang)
            audio_bytes = _generate_verdict_audio(speech_text, active_tts_lang)
            if audio_bytes:
                alt_key = "tts_audio_alt_ta" if active_tts_lang == "ta" else "tts_audio_alt_en"
                st.audio(
                    audio_bytes,
                    format="audio/mpeg",
                    autoplay=tts_just_clicked,
                    alt=_t(alt_key),
                )
            else:
                st.session_state["_tts_active_lang"] = None
                st.warning(_t("tts_warning"), icon=":material/warning:")

        # Rule-by-Rule Verification
        rule_checks = assessment.get("rule_checks") or []
        if rule_checks:
            st.markdown(f"#### :material/rule: {_t('rule_check_heading')}")
            _render_rule_checks(rule_checks)

        # Interactive Required Documents Checklist
        req_docs = assessment.get("required_documents") or []
        if req_docs:
            st.markdown(f"#### :material/checklist: {_t('req_docs_heading')}")
            eval_id = st.session_state.get("eval_counter", 0)
            for idx, doc_name in enumerate(req_docs):
                st.checkbox(doc_name, key=f"doc_check_{eval_id}_{idx}")

        # Supporting Proof Uploader & Verified Findings Summary
        _render_supporting_proof_uploader(
            verdict=verdict,
            assessment=assessment,
            body_slot=body_slot,
            status_slot=status_slot,
        )

        # Verified Policy Citations
        with st.expander(
            f"{_t('citations_heading')} ({len(citations)})",
            expanded=bool(citations),
            icon=":material/menu_book:",
        ):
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
                st.caption(_t("citations_none"))

        # Letter Previews & .docx Downloads
        letter_en = (assessment.get("letter_body_en") or "").strip()
        letter_ta = (assessment.get("letter_body_ta") or "").strip()

        if verdict != "NOT_IN_DOCUMENT" and (letter_en or letter_ta):
            st.markdown(f"#### :material/description: {_t('letters_heading')}")

            if lang == "ta":
                letter_tabs = [
                    (_t("tab_ta_letter"), _t("subject_label_ta"), assessment.get("letter_subject_ta"), letter_ta),
                    (_t("tab_en_letter"), _t("subject_label"), assessment.get("letter_subject_en"), letter_en),
                ]
            else:
                letter_tabs = [
                    (_t("tab_en_letter"), _t("subject_label"), assessment.get("letter_subject_en"), letter_en),
                    (_t("tab_ta_letter"), _t("subject_label_ta"), assessment.get("letter_subject_ta"), letter_ta),
                ]
            prev_first, prev_second = st.tabs([letter_tabs[0][0], letter_tabs[1][0]])
            with prev_first:
                if letter_tabs[0][2]:
                    st.markdown(f"**{letter_tabs[0][1]}:** {letter_tabs[0][2]}")
                st.text(letter_tabs[0][3])
            with prev_second:
                if letter_tabs[1][2]:
                    st.markdown(f"**{letter_tabs[1][1]}:** {letter_tabs[1][2]}")
                st.text(letter_tabs[1][3])

            docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            en_bytes = build_letter_docx(saved_profile, assessment, citations, "en")
            ta_bytes = build_letter_docx(saved_profile, assessment, citations, "ta")
            bi_bytes = build_letter_docx(saved_profile, assessment, citations, "bilingual")

            dl_col1, dl_col2, dl_col3 = st.columns(3)
            with dl_col1:
                st.download_button(
                    _t("dl_en"),
                    data=en_bytes,
                    file_name="civic_submission_en.docx",
                    mime=docx_mime,
                    type="secondary",
                    icon=":material/download:",
                    on_click="ignore",
                    width="stretch",
                )
            with dl_col2:
                st.download_button(
                    _t("dl_ta"),
                    data=ta_bytes,
                    file_name="civic_submission_ta.docx",
                    mime=docx_mime,
                    type="secondary",
                    icon=":material/download:",
                    on_click="ignore",
                    width="stretch",
                )
            with dl_col3:
                st.download_button(
                    _t("dl_bi"),
                    data=bi_bytes,
                    file_name="civic_submission_bilingual.docx",
                    mime=docx_mime,
                    type="primary",
                    icon=":material/download:",
                    on_click="ignore",
                    width="stretch",
                )


def main() -> None:
    _init_session_state()
    st.session_state["_dialog_opened_this_run"] = False
    _inject_civic_styles()

    pending_toast = st.session_state.pop("_pending_toast", None)
    if pending_toast:
        st.toast(pending_toast, icon=":material/check_circle:")

    _render_header_with_lang()
    _render_sidebar()

    status_slot = st.empty()
    body_slot = st.empty()

    # Execute queued runs (sidebar preset, profile modal re-check, or scheme modal ask)
    if st.session_state.pop("_pending_preset_run", False):
        query_text = st.session_state.get("citizen_query", "").strip()
        if query_text:
            _run_evaluation(
                _build_profile_payload(),
                query_text,
                force_fresh=False,
                body_slot=body_slot,
                status_slot=status_slot,
            )

    if st.session_state.pop("_pending_profile_recheck", False):
        query_text = st.session_state.get("citizen_query", "").strip()
        if query_text:
            _clear_previous_result()
            active_docs = st.session_state.get("verified_documents") or None
            _run_evaluation(
                _build_profile_payload(),
                query_text,
                force_fresh=False,
                verified_documents=active_docs,
                body_slot=body_slot,
                status_slot=status_slot,
            )

    pending_scheme_query = st.session_state.pop("_pending_scheme_ask_query", None)
    if pending_scheme_query:
        _clear_previous_result()
        _clear_verified_documents()
        st.session_state["_understood_profile"] = None
        _run_evaluation(
            _build_profile_payload(),
            pending_scheme_query,
            force_fresh=False,
            body_slot=body_slot,
            status_slot=status_slot,
        )

    has_active_verdict = (
        st.session_state.get("rag_result") is not None
        or st.session_state.get("rag_error") is not None
    )

    with body_slot.container():
        if has_active_verdict:
            _render_results_state(body_slot=body_slot, status_slot=status_slot)
        else:
            _render_home_state(body_slot=body_slot, status_slot=status_slot)

    _inject_tamil_font_link()


if __name__ == "__main__":
    main()

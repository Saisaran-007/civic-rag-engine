"""
app.py – CivicRAG Bilingual Scheme & Document Engine (Streamlit 1.67 UI).

Single-screen civic workflow:
  - Sidebar: Indexed PDFs from store_config.json, File Search Store ID,
    model fallback chain badge, live PDF upload & indexing, and 4 demo presets.
  - Main Left Top: "Speak or Ask First" card — voice recorder + single-line
    quick-ask box — with one-click eligibility check & AI profile extraction.
  - Main Left Mid: Collapsible "Review / Edit Citizen Details" drawer with
    38-district dropdown, monthly/yearly income helper, force-fresh checkbox,
    and secondary Re-check button.
  - Main Right: Grounded Decision, bilingual explanations, rule-by-rule checks,
    interactive document checklist, verified citations, letter previews, and
    in-memory .docx downloads (English, Tamil, Bilingual).
"""

from __future__ import annotations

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
from ingest import PDF_DIR, load_existing_config, poll_until_done, save_config
from rag_engine import FALLBACK_MODELS, evaluate_citizen, extract_citizen_profile, get_client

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
        # Speak or Ask First card
        "voice_card_heading": "Speak or Ask First",
        "voice_card_subheading": "Record your question or type it — get your eligibility answer in one click.",
        "voice_label": ":material/mic: Record your question (Tamil, Tanglish, or English)",
        "quick_ask_label": "Or type your question here",
        "quick_ask_placeholder": (
            "e.g. I am Arun from Erode, age 26, carpenter, monthly income ₹10,000. "
            "Can I get a Vishwakarma loan?"
        ),
        "btn_check_eligibility": "Check Eligibility from Voice / Message",
        "btn_clear": "Clear",
        "warn_no_input": "Please record your voice or type a question first.",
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
        "btn_analyze_primary": "Analyze Eligibility & Draft Documents",
        "chk_force_fresh": "Force Fresh API Call",
        "warn_empty_query": "Please enter a citizen query (or select a Demo Case in the sidebar).",
        # Income toggle
        "income_toggle_monthly": "Monthly (₹/mo)",
        "income_toggle_yearly": "Yearly (₹/yr)",
        "income_annual_display": "= ₹{amount:,} / year",
        # Right panel
        "right_heading": "Grounded Decision & Automated Workflow",
        "idle_banner": (
            "Record your voice or type your question above and press **Check Eligibility** — "
            "or click a Demo Case in the sidebar."
        ),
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
        "status_complete": "Analysis complete",
        "status_failed": "Analysis failed",
        # Voice-out (TTS)
        "btn_listen_ta": "தமிழில் கேளுங்கள்",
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
        # Speak or Ask First card
        "voice_card_heading": "முதலில் பேசுங்கள் அல்லது கேளுங்கள்",
        "voice_card_subheading": "உங்கள் கேள்வியை பதிவு செய்யுங்கள் அல்லது தட்டச்சு செய்யுங்கள் — ஒரே கிளிக்கில் தகுதி பதில் பெறுங்கள்.",
        "voice_label": ":material/mic: உங்கள் கேள்வியை பதிவு செய்யுங்கள் (தமிழ், Tanglish, அல்லது English)",
        "quick_ask_label": "அல்லது உங்கள் கேள்வியை இங்கே தட்டச்சு செய்யுங்கள்",
        "quick_ask_placeholder": (
            "எ.கா. நான் ஈரோடு அருண், வயது 26, தச்சர், மாதம் ₹10,000 வருமானம். "
            "விஸ்வகர்மா கடன் கிடைக்குமா?"
        ),
        "btn_check_eligibility": "குரல் / கேள்வி மூலம் தகுதி சரிபார்க்கவும்",
        "btn_clear": "அழி",
        "warn_no_input": "முதலில் உங்கள் குரலை பதிவு செய்யுங்கள் அல்லது கேள்வி தட்டச்சு செய்யுங்கள்.",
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
        "btn_analyze_primary": "தகுதியை சரிபார்த்து ஆவணம் உருவாக்கவும்",
        "chk_force_fresh": "புதிய AI சரிபார்ப்பு",
        "warn_empty_query": "கேள்வியை உள்ளிடவும் (அல்லது பக்கப்பட்டியில் உள்ள டெமோ மாதிரியை தேர்ந்தெடுக்கவும்).",
        # Income toggle
        "income_toggle_monthly": "மாத வருமானம்",
        "income_toggle_yearly": "ஆண்டு வருமானம்",
        "income_annual_display": "= ₹{amount:,} / ஆண்டு",
        # Right panel
        "right_heading": "ஆதாரப்பூர்வ முடிவு & தானியங்கி செயல்முறை",
        "idle_banner": (
            "மேலே உங்கள் குரலை பதிவு செய்யுங்கள் அல்லது கேள்வியை தட்டச்சு செய்யுங்கள், "
            "பிறகு **தகுதி சரிபார்க்கவும்** பொத்தானை அழுத்தவும் — "
            "அல்லது பக்கப்பட்டியில் டெமோ மாதிரியை தேர்ந்தெடுக்கவும்."
        ),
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
        "status_complete": "பகுப்பாய்வு முடிந்தது",
        "status_failed": "பகுப்பாய்வு தோல்வி",
        # Voice-out (TTS)
        "btn_listen_ta": "தமிழில் கேளுங்கள்",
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
    """Apply Noto Sans Tamil fallback stack and theme-adaptive card CSS variables."""
    st.html(
        """
        <style>
            .stApp {
                --secondary-background-color: light-dark(#F1F5F4, #182026);
                --text-color: light-dark(#1A1D1F, #EDF2F7);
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
        "citizen_name": "Priya Dharshini",
        "citizen_age": 24,
        "citizen_district": "Coimbatore, Tamil Nadu",
        "citizen_occupation": "Unemployed B.E. Graduate",
        "citizen_income": 120000,
        "citizen_query": "",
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
        # Voice / quick-ask card state
        "quick_ask_text": "",
        "_last_intake_hash": "",
        "_understood_profile": None,
        # Audio widget version counter (increment to clear recorded waveform)
        "audio_widget_version": 0,
        # Details drawer state
        "expand_details": False,
        # Income mode: "yearly" or "monthly"
        "income_mode": "yearly",
        "citizen_income_monthly": 0,
        # District "Other" custom text
        "district_other_text": "",
        # Cache-hit flag
        "_cache_hit": False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _clear_previous_result() -> None:
    """Immediately clear stale result and error so the right panel resets."""
    st.session_state["rag_result"] = None
    st.session_state["rag_error"] = None
    st.session_state["_cache_hit"] = False
    st.session_state["_tts_active_lang"] = None


def _reset_citizen() -> None:
    """Full clear: wipe voice waveform, text, form, verdict, and understood strip."""
    _clear_previous_result()
    st.session_state["audio_widget_version"] = st.session_state.get("audio_widget_version", 0) + 1
    st.session_state["quick_ask_text"] = ""
    st.session_state["citizen_name"] = ""
    st.session_state["citizen_age"] = 0
    st.session_state["citizen_district"] = "Not Specified"
    st.session_state["district_other_text"] = ""
    st.session_state["citizen_occupation"] = ""
    st.session_state["citizen_income"] = 0
    st.session_state["citizen_income_monthly"] = 0
    st.session_state["income_mode"] = "yearly"
    st.session_state["_understood_profile"] = None
    st.session_state["_last_intake_hash"] = ""


def _apply_preset(preset: dict[str, Any]) -> None:
    _clear_previous_result()
    st.session_state["citizen_name"] = preset["name"]
    st.session_state["citizen_age"] = preset["age"]
    st.session_state["citizen_district"] = preset["district"]
    st.session_state["citizen_occupation"] = preset["occupation"]
    st.session_state["citizen_income"] = preset["income"]
    st.session_state["citizen_query"] = preset["query"]
    # Populate quick_ask_text with the preset query so the voice card shows it
    st.session_state["quick_ask_text"] = preset["query"]
    # Set income mode to yearly (all presets use annual figures)
    st.session_state["income_mode"] = "yearly"
    # Clear "Other" district text if preset district is in the official list
    if preset["district"] in _DISTRICT_OPTIONS:
        st.session_state["district_other_text"] = ""
    else:
        st.session_state["district_other_text"] = preset["district"]
    # Auto-expand the details drawer so judges can inspect preset inputs
    st.session_state["expand_details"] = True
    # Clear the understood-profile strip (it was from a previous voice/text run)
    st.session_state["_understood_profile"] = None
    st.session_state["_last_intake_hash"] = ""


def _make_cache_key(profile: dict[str, Any], user_query: str) -> str:
    """Build a stable, normalized cache key from (profile, query)."""
    normalized = json.dumps(
        {"profile": profile, "query": user_query},
        sort_keys=True,
        ensure_ascii=False,
    )
    return normalized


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
        f'<div style="min-width:120px; flex:1 1 135px;">'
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


def _run_evaluation(profile: dict[str, Any], query_text: str, force_fresh: bool) -> None:
    """Check cache, then call evaluate_citizen and store results in session state."""
    cache_key = _make_cache_key(profile, query_text)
    cache: dict[str, Any] = st.session_state["eval_cache"]

    if not force_fresh and cache_key in cache:
        st.session_state["rag_result"] = cache[cache_key]
        st.session_state["rag_profile"] = profile
        st.session_state["rag_error"] = None
        st.session_state["eval_counter"] += 1
        st.session_state["_cache_hit"] = True
    else:
        with st.status(_t("status_running"), expanded=True) as status:
            try:
                pipeline_start = time.perf_counter()

                def _status_callback(msg: str) -> None:
                    st.write(msg)

                result = evaluate_citizen(
                    profile,
                    query_text,
                    status_callback=_status_callback,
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
            except Exception as exc:
                st.session_state["rag_result"] = None
                st.session_state["rag_error"] = str(exc)
                status.update(
                    label=_t("status_failed"),
                    state="error",
                    expanded=True,
                )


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
            if not store_name:
                st.error(_t("sidebar_index_missing"), icon=":material/error:")
            elif uploaded_pdf is not None:
                filename = Path(uploaded_pdf.name).name
                PDF_DIR.mkdir(parents=True, exist_ok=True)
                dest_path = PDF_DIR / filename
                dest_path.write_bytes(uploaded_pdf.getvalue())

                with st.spinner(_t("sidebar_indexing").format(filename=filename)):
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
                        st.success(
                            _t("sidebar_indexed_ok").format(filename=filename),
                            icon=":material/check_circle:",
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(
                            _t("sidebar_index_fail").format(filename=filename, error=exc),
                            icon=":material/error:",
                        )

        with st.expander(_t("system_info_expander"), expanded=False, icon=":material/settings:"):
            st.caption(_t("sidebar_store_id"))
            st.code(store_name or _t("sidebar_store_missing"), language=None)

            st.caption(_t("sidebar_fallback_chain"))
            st.info(" -> ".join(FALLBACK_MODELS))


# ── Language Switcher ────────────────────────────────────────────────────────

def _render_lang_switcher() -> None:
    """Top-right English / தமிழ் toggle that preserves form state."""
    _spacer, _lang_col = st.columns([4, 1])
    with _lang_col:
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


def _render_header_with_lang() -> None:
    """Render title and English|தமிழ் switcher side-by-side at the page top."""
    title_col, lang_col = st.columns([4.2, 1], vertical_alignment="center")
    with title_col:
        st.title(_t("page_title"), icon=":material/account_balance:")
        st.caption(_t("page_subtitle"))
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


# ── Left Column UI helpers ───────────────────────────────────────────────────

def _render_voice_card(force_fresh: bool) -> None:
    """Render the primary 'Speak or Ask First' card and handle its CTA button."""
    card_html = textwrap.dedent(
        f"""
        <div class="civic-card" style="
            background: var(--secondary-background-color, light-dark(#F1F5F4, #182026));
            border: 1px solid color-mix(in srgb, var(--text-color, currentColor) 14%, transparent);
            border-left: 4px solid #0F766E;
            border-radius: 0.625rem;
            padding: 14px 18px;
            margin-bottom: 14px;
            color: var(--text-color, inherit);
        ">
            <div style="font-size:1.05rem; font-weight:700; color:#0F766E; color:light-dark(#0F766E, #5EEAD4); margin-bottom:4px;">
                {html.escape(_t("voice_card_heading"))}
            </div>
            <div style="font-size:0.86rem; color:color-mix(in srgb, var(--text-color, currentColor) 68%, transparent); line-height:1.45;">
                {html.escape(_t("voice_card_subheading"))}
            </div>
        </div>
        """
    ).strip()
    st.markdown(card_html, unsafe_allow_html=True)

    # Voice recorder — on_change="ignore" so finishing a recording does NOT
    # trigger a rerun before the citizen clicks the CTA button.
    audio_val = st.audio_input(
        _t("voice_label"),
        sample_rate=16000,
        key=f"citizen_audio_{st.session_state['audio_widget_version']}",
        on_change="ignore",
    )

    # Single plain-language question box
    st.text_area(
        _t("quick_ask_label"),
        key="quick_ask_text",
        height=100,
        placeholder=_t("quick_ask_placeholder"),
    )

    # Primary CTA + Clear button side-by-side
    cta_col, clear_col = st.columns([3.2, 1])
    with cta_col:
        check_clicked = st.button(
            _t("btn_check_eligibility"),
            type="primary",
            icon=":material/fact_check:",
            width="stretch",
            key="btn_check_eligibility",
        )
    with clear_col:
        if st.button(
            _t("btn_clear"),
            type="secondary",
            icon=":material/refresh:",
            width="stretch",
            key="btn_clear_citizen",
        ):
            _reset_citizen()
            st.rerun()

    if check_clicked:
        _clear_previous_result()

        # Determine input source: prefer audio, fall back to text
        audio_bytes: bytes | None = None
        if audio_val is not None:
            # Use .getvalue() so the buffer never drains on subsequent reruns
            audio_bytes = audio_val.getvalue()

        raw_text: str = st.session_state.get("quick_ask_text", "").strip()

        if not audio_bytes and not raw_text:
            st.warning(_t("warn_no_input"), icon=":material/warning:")
            return

        # Hash-gate extraction so language switches / download clicks never re-trigger it
        new_hash = _make_intake_hash(audio_bytes, raw_text)
        last_hash = st.session_state.get("_last_intake_hash", "")

        # ── Single unified st.status for the entire 2-stage pipeline ──────────
        with st.status(_t("status_running"), expanded=True) as pipeline_status:
            pipeline_start = time.perf_counter()

            if new_hash != last_hash:
                # Stage 1: Extract citizen profile
                stage1_start = time.perf_counter()
                pipeline_status.write(_t("status_extracting"))
                try:
                    def _ext_cb(msg: str) -> None:
                        pipeline_status.write(msg)

                    extraction_result = extract_citizen_profile(
                        audio_bytes=audio_bytes if audio_bytes else None,
                        audio_mime="audio/wav",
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
                        size_info = f" (WAV: {size_kb:.0f} KB)"
                    pipeline_status.write(f":material/check: Profile extracted in {stage1_elapsed:.1f}s{size_info}")

                except Exception as exc:
                    st.session_state["rag_error"] = str(exc)
                    pipeline_status.update(
                        label=_t("status_failed"),
                        state="error",
                        expanded=True,
                    )
                    return
            else:
                extracted = st.session_state.get("_understood_profile")

            if extracted is None:
                pipeline_status.update(
                    label=_t("status_failed"),
                    state="error",
                    expanded=True,
                )
                return

            # Populate the detailed form from extracted profile — reset unspecified fields
            # so Priya Dharshini's defaults NEVER bleed into another citizen's evaluation.
            st.session_state["citizen_name"] = extracted.full_name or ""
            st.session_state["citizen_age"] = extracted.age if extracted.age is not None else 0
            # Map extracted district into the dropdown
            extracted_district = extracted.district or ""
            if extracted_district in _DISTRICT_OPTIONS and extracted_district != "Not Specified":
                st.session_state["citizen_district"] = extracted_district
                st.session_state["district_other_text"] = ""
            elif extracted_district:
                # Non-empty but not in canonical list → park in Other text
                st.session_state["citizen_district"] = "Other"
                st.session_state["district_other_text"] = extracted_district
            else:
                st.session_state["citizen_district"] = "Not Specified"
                st.session_state["district_other_text"] = ""

            st.session_state["citizen_occupation"] = extracted.occupation or ""
            # Always use yearly income from extraction (already annualised by the model)
            annual_income = extracted.annual_income if extracted.annual_income is not None else 0
            st.session_state["citizen_income"] = annual_income
            st.session_state["citizen_income_monthly"] = 0
            st.session_state["income_mode"] = "yearly"

            # Use citizen_query from extraction; fall back to the typed text
            query_from_extraction = (extracted.citizen_query or "").strip()
            query_text = query_from_extraction or raw_text

            # Build the profile dict — use "Not specified" strings for unspecified fields
            profile = {
                "name": extracted.full_name or "Not specified",
                "age": extracted.age if extracted.age is not None else "Not specified",
                "district": _resolve_district() or "Not specified",
                "occupation": extracted.occupation or "Not specified",
                "annual_family_income": annual_income if annual_income else "Not specified",
            }

            # Stage 2: RAG evaluation
            stage2_start = time.perf_counter()
            pipeline_status.write("Verifying scheme rules & policy letters...")
            cache_key = _make_cache_key(profile, query_text)
            eval_cache: dict[str, Any] = st.session_state["eval_cache"]

            if not force_fresh and cache_key in eval_cache:
                st.session_state["rag_result"] = eval_cache[cache_key]
                st.session_state["rag_profile"] = profile
                st.session_state["rag_error"] = None
                st.session_state["eval_counter"] += 1
                st.session_state["_cache_hit"] = True
                stage2_elapsed = time.perf_counter() - stage2_start
                pipeline_status.write(f":material/check: Scheme rules & letters verified in {stage2_elapsed:.1f}s (cached)")
            else:
                try:
                    def _eval_cb(msg: str) -> None:
                        pipeline_status.write(msg)

                    result = evaluate_citizen(
                        profile,
                        query_text,
                        status_callback=_eval_cb,
                    )
                    stage2_elapsed = time.perf_counter() - stage2_start
                    pipeline_status.write(f":material/check: Scheme rules & letters verified in {stage2_elapsed:.1f}s")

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
                    return

            total_elapsed = time.perf_counter() - pipeline_start
            pipeline_status.update(
                label=f"{_t('status_complete')} ({total_elapsed:.1f}s total)",
                state="complete",
                expanded=False,
            )

    # Show the Understood Details strip if extraction has run
    understood = st.session_state.get("_understood_profile")
    if understood is not None:
        _render_understood_strip(understood)


def _render_details_drawer(force_fresh_ref: list[bool]) -> None:
    """Render the collapsible 'Review / Edit Citizen Details' drawer."""
    expanded = st.session_state.get("expand_details", False)

    with st.expander(_t("details_expander"), expanded=expanded, icon=":material/edit:"):
        st.caption(_t("form_heading"))

        # Full Name
        st.text_input(_t("label_name"), key="citizen_name")

        # Age
        raw_age = st.session_state.get("citizen_age", 0)
        age_val = int(raw_age) if raw_age else 0
        # Clamp to valid range for the widget; 0 means unspecified
        age_display = max(0, min(120, age_val))
        if raw_age != age_display:
            st.session_state["citizen_age"] = age_display
        st.number_input(
            _t("label_age"),
            min_value=0,
            max_value=120,
            step=1,
            key="citizen_age",
            help="0 = not specified",
        )

        # 38-district dropdown
        current_district = st.session_state.get("citizen_district", "Not Specified")
        district_idx = _district_selectbox_index(current_district)
        st.selectbox(
            _t("label_district"),
            options=_DISTRICT_OPTIONS,
            index=district_idx,
            key="citizen_district",
        )
        if st.session_state.get("citizen_district") == "Other":
            st.text_input(
                _t("label_district_other"),
                key="district_other_text",
                placeholder="e.g. Puducherry",
            )

        # Occupation
        st.text_input(_t("label_occupation"), key="citizen_occupation")

        # Monthly / Yearly income toggle
        income_opts = [_t("income_toggle_monthly"), _t("income_toggle_yearly")]
        current_mode = st.session_state.get("income_mode", "yearly")
        default_toggle = income_opts[0] if current_mode == "monthly" else income_opts[1]

        selected_mode = st.segmented_control(
            _t("label_income"),
            options=income_opts,
            default=default_toggle,
            selection_mode="single",
            key="_income_toggle",
            label_visibility="collapsed",
        )
        if selected_mode is None:
            selected_mode = default_toggle
        st.session_state["income_mode"] = "monthly" if selected_mode == income_opts[0] else "yearly"

        if st.session_state["income_mode"] == "monthly":
            st.number_input(
                _t("income_toggle_monthly"),
                min_value=0,
                step=1000,
                key="citizen_income_monthly",
            )
            annual_computed = int(st.session_state.get("citizen_income_monthly", 0)) * 12
            st.caption(_t("income_annual_display").format(amount=annual_computed))
            # Sync annual field
            st.session_state["citizen_income"] = annual_computed
        else:
            st.number_input(
                _t("label_income"),
                min_value=0,
                step=10000,
                key="citizen_income",
            )

        # Citizen Query
        st.text_area(
            _t("label_query"),
            key="citizen_query",
            height=120,
            placeholder=_t("placeholder_query"),
        )

        # Force Fresh checkbox
        force_fresh_inside = st.checkbox(_t("chk_force_fresh"), value=False, key="_force_fresh_drawer")
        force_fresh_ref[0] = force_fresh_ref[0] or force_fresh_inside

        # Secondary Re-check button
        if st.button(
            _t("btn_analyze"),
            type="secondary",
            icon=":material/refresh:",
            width="stretch",
            key="btn_recheck",
        ):
            _clear_previous_result()
            query_text = st.session_state.get("citizen_query", "").strip()
            if not query_text:
                st.warning(_t("warn_empty_query"), icon=":material/warning:")
            else:
                annual_income = _resolve_annual_income()
                district = _resolve_district()
                profile = {
                    "name": st.session_state["citizen_name"].strip() or "Not specified",
                    "age": int(st.session_state["citizen_age"]) or "Not specified",
                    "district": district or "Not specified",
                    "occupation": st.session_state["citizen_occupation"].strip() or "Not specified",
                    "annual_family_income": annual_income if annual_income else "Not specified",
                }
                _run_evaluation(profile, query_text, force_fresh_inside)


def main() -> None:
    _init_session_state()
    _inject_civic_styles()

    _render_header_with_lang()

    _render_sidebar()

    col_left, col_right = st.columns([1, 1.35], gap="large")

    # ── Left Column ───────────────────────────────────────────────────────────
    with col_left:
        # Mutable container so the drawer button can share the force-fresh flag
        force_fresh_ref: list[bool] = [False]

        # 1. Primary "Speak or Ask First" card
        _render_voice_card(force_fresh=False)

        # 2. Collapsible "Review / Edit Citizen Details" drawer
        _render_details_drawer(force_fresh_ref)

        # Inject Google Fonts Noto Sans Tamil link without adding top layout spacing
        _inject_tamil_font_link()

    # ── Right Column: Grounded Decision & Automated Workflow ──────────────────
    with col_right:
        st.subheader(_t("right_heading"), icon=":material/verified_user:")

        stored_error = st.session_state.get("rag_error")
        if stored_error:
            st.error(_t("eval_fail").format(error=stored_error), icon=":material/error:")
            return

        result = st.session_state.get("rag_result")
        saved_profile = st.session_state.get("rag_profile") or {}

        if not result:
            st.info(_t("idle_banner"), icon=":material/info:")
            return

        # Cache-hit badge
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

        # On-Demand Voice-Out ("Listen in English / தமிழில் கேளுங்கள்")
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

            # Tamil-first tab ordering when ui_lang == "ta"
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


if __name__ == "__main__":
    main()

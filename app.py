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
        "sidebar_presets_heading": "One-Click Demo Presets",
        # Citizen Intake Form
        "form_heading": "Citizen Intake Form",
        "label_name": "Full Name",
        "label_age": "Age",
        "label_district": "District",
        "label_occupation": "Occupation / Trade",
        "label_income": "Annual Family Income (₹)",
        "label_query": "Citizen Query (English or தமிழ்)",
        "placeholder_query": "Describe the scheme, loan, or subsidy question in English or Tamil...",
        "btn_analyze": "Analyze Eligibility & Draft Documents",
        "chk_force_fresh": "Force Fresh API Call",
        "warn_empty_query": "Please enter a citizen query (or select a Demo Preset in the sidebar).",
        # Right panel
        "right_heading": "Grounded Decision & Automated Workflow",
        "idle_banner": (
            "Fill out the Citizen Intake Form (or click a Demo Preset in the sidebar) "
            "and press **Analyze Eligibility & Draft Documents**."
        ),
        "eval_fail": "⚠️ Evaluation failed: {error}",
        "cache_badge": "✓ Cached run — 0 API calls",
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
        "status_complete": "Analysis complete",
        "status_failed": "Analysis failed",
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
        # Citizen Intake Form
        "form_heading": "குடிமகன் விண்ணப்ப படிவம்",
        "label_name": "முழுப் பெயர்",
        "label_age": "வயது",
        "label_district": "மாவட்டம்",
        "label_occupation": "தொழில்",
        "label_income": "ஆண்டு குடும்ப வருமானம் (₹)",
        "label_query": "உங்கள் கேள்வி (தமிழ் அல்லது English)",
        "placeholder_query": "திட்டம், கடன் அல்லது மானியம் பற்றிய கேள்வியை தமிழிலோ ஆங்கிலத்திலோ எழுதுங்கள்...",
        "btn_analyze": "தகுதியை சரிபார்த்து ஆவணம் உருவாக்கவும்",
        "chk_force_fresh": "புதிய AI சரிபார்ப்பு",
        "warn_empty_query": "கேள்வியை உள்ளிடவும் (அல்லது பக்கப்பட்டியில் உள்ள டெமோ மாதிரியை தேர்ந்தெடுக்கவும்).",
        # Right panel
        "right_heading": "ஆதாரப்பூர்வ முடிவு & தானியங்கி செயல்முறை",
        "idle_banner": (
            "குடிமகன் படிவத்தை நிரப்பவும் (அல்லது பக்கப்பட்டியில் டெமோ மாதிரியை தேர்ந்தெடுக்கவும்) "
            "பிறகு **தகுதியை சரிபார்த்து ஆவணம் உருவாக்கவும்** பொத்தானை அழுத்தவும்."
        ),
        "eval_fail": "⚠️ சரிபார்ப்பு தோல்வி: {error}",
        "cache_badge": "✓ நினைவகத்திலிருந்து — 0 API அழைப்புகள்",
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
        "status_complete": "பகுப்பாய்வு முடிந்தது",
        "status_failed": "பகுப்பாய்வு தோல்வி",
    },
}


def _t(key: str) -> str:
    """Shorthand: get UI string for the active language."""
    lang = st.session_state.get("ui_lang", "en")
    return UI_TEXT[lang][key]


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
        "ui_lang": "en",
        "_prev_ui_lang": "en",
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
                    {_t("verdict_label")}: {safe_verdict}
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
                    {_t("model_label")}: {safe_model}
                </span>
            </div>
            <div style="margin-top:6px; font-size:0.95rem; color:#1F2937;">
                <strong>{_t("matched_scheme_label")}:</strong> {safe_scheme}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_sidebar() -> None:
    with st.sidebar:
        st.header(_t("sidebar_kb_heading"))

        config = load_existing_config() or {}
        store_name = config.get("file_search_store_name", "")
        uploaded_files: list[str] = config.get("uploaded_files", [])

        st.caption(_t("sidebar_store_id"))
        st.code(store_name or _t("sidebar_store_missing"), language=None)

        st.caption(_t("sidebar_fallback_chain"))
        st.info(" -> ".join(FALLBACK_MODELS))

        st.subheader(f"{_t('sidebar_indexed_pdfs')} ({len(uploaded_files)})")
        if uploaded_files:
            for fname in uploaded_files:
                st.markdown(f"- `{fname}`")
        else:
            st.warning(_t("sidebar_no_pdfs"))

        st.divider()
        st.subheader(_t("sidebar_upload_heading"))
        uploaded_pdf = st.file_uploader(
            _t("sidebar_upload_label"),
            type=["pdf"],
            key="sidebar_pdf_uploader",
        )
        if st.button(_t("sidebar_index_btn"), width="stretch", disabled=uploaded_pdf is None):
            if not store_name:
                st.error(_t("sidebar_index_missing"))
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
                        st.success(_t("sidebar_indexed_ok").format(filename=filename))
                        st.rerun()
                    except Exception as exc:
                        st.error(_t("sidebar_index_fail").format(filename=filename, error=exc))

        st.divider()
        st.subheader(_t("sidebar_presets_heading"))
        for idx, preset in enumerate(DEMO_PRESETS):
            st.button(
                preset["label"],
                key=f"preset_btn_{idx}",
                width="stretch",
                on_click=_apply_preset,
                args=(preset,),
            )


# ── Language Switcher ────────────────────────────────────────────────────────

def _render_lang_switcher() -> None:
    """Top-right English / தமிழ் toggle that preserves form state."""
    # Place the switcher in a right-aligned narrow column
    _spacer, _lang_col = st.columns([4, 1])
    with _lang_col:
        lang_options = ["English", "தமிழ்"]
        lang_map = {"English": "en", "தமிழ்": "ta"}
        reverse_map = {"en": "English", "ta": "தமிழ்"}

        current_code = st.session_state.get("ui_lang", "en")
        current_display = reverse_map.get(current_code, "English")

        selected = st.segmented_control(
            "🌐",
            options=lang_options,
            default=current_display,
            selection_mode="single",
            key="_lang_switcher_seg",
            label_visibility="collapsed",
        )

        # If user deselects (clicks current choice again → None), fall back
        # to the previous language so the UI never goes blank.
        if selected is None:
            selected = current_display

        new_code = lang_map[selected]

        # Only update if changed — avoids unnecessary reruns
        if new_code != current_code:
            st.session_state["_prev_ui_lang"] = current_code
            st.session_state["ui_lang"] = new_code
            st.rerun()


def main() -> None:
    _init_session_state()

    # Language switcher at the very top
    _render_lang_switcher()

    st.title(_t("page_title"))
    st.caption(_t("page_subtitle"))

    _render_sidebar()

    col_left, col_right = st.columns([1, 1.35], gap="large")

    # ── Left Column: Citizen Intake Form ─────────────────────────────────────
    with col_left:
        st.subheader(_t("form_heading"))
        st.text_input(_t("label_name"), key="citizen_name")
        st.number_input(_t("label_age"), min_value=1, max_value=120, step=1, key="citizen_age")
        st.text_input(_t("label_district"), key="citizen_district")
        st.text_input(_t("label_occupation"), key="citizen_occupation")
        st.number_input(
            _t("label_income"),
            min_value=0,
            step=10000,
            key="citizen_income",
        )
        st.text_area(
            _t("label_query"),
            key="citizen_query",
            height=150,
            placeholder=_t("placeholder_query"),
        )

        force_fresh = st.checkbox(_t("chk_force_fresh"), value=False)

        if st.button(
            _t("btn_analyze"),
            type="primary",
            width="stretch",
        ):
            # Fix #1: Clear stale result/error immediately on click
            _clear_previous_result()

            query_text = st.session_state["citizen_query"].strip()
            if not query_text:
                st.warning(_t("warn_empty_query"))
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
                    with st.status(_t("status_running"), expanded=True) as status:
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
                                label=_t("status_complete"),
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

    # ── Right Column: Grounded Decision & Automated Workflow ─────────────────
    with col_right:
        st.subheader(_t("right_heading"))

        # Show stored error cleanly (no raw traceback)
        stored_error = st.session_state.get("rag_error")
        if stored_error:
            st.error(_t("eval_fail").format(error=stored_error))
            return

        result = st.session_state.get("rag_result")
        saved_profile = st.session_state.get("rag_profile") or {}

        if not result:
            st.info(_t("idle_banner"))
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
                + _t("cache_badge")
                + "</span>",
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

        # Bilingual Explanations — Tamil-first when ui_lang == "ta"
        lang = st.session_state.get("ui_lang", "en")
        if lang == "ta":
            tab_first, tab_second = st.tabs(
                [_t("tab_ta_explanation"), _t("tab_en_explanation")]
            )
            with tab_first:
                st.write(assessment.get("summary_ta", ""))
            with tab_second:
                st.write(assessment.get("summary_en", ""))
        else:
            tab_first, tab_second = st.tabs(
                [_t("tab_en_explanation"), _t("tab_ta_explanation")]
            )
            with tab_first:
                st.write(assessment.get("summary_en", ""))
            with tab_second:
                st.write(assessment.get("summary_ta", ""))

        # Rule-by-Rule Verification
        rule_checks = assessment.get("rule_checks") or []
        if rule_checks:
            st.markdown(f"#### {_t('rule_check_heading')}")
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
            st.markdown(f"#### {_t('req_docs_heading')}")
            eval_id = st.session_state.get("eval_counter", 0)
            for idx, doc_name in enumerate(req_docs):
                st.checkbox(doc_name, key=f"doc_check_{eval_id}_{idx}")

        # Verified Policy Citations
        with st.expander(f"{_t('citations_heading')} ({len(citations)})", expanded=bool(citations)):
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
            st.markdown(f"#### {_t('letters_heading')}")

            # Tamil-first tab ordering when ui_lang == "ta"
            if lang == "ta":
                prev_first, prev_second = st.tabs(
                    [_t("tab_ta_letter"), _t("tab_en_letter")]
                )
                with prev_first:
                    if assessment.get("letter_subject_ta"):
                        st.markdown(f"**{_t('subject_label_ta')}:** {assessment['letter_subject_ta']}")
                    st.text(letter_ta)
                with prev_second:
                    if assessment.get("letter_subject_en"):
                        st.markdown(f"**{_t('subject_label')}:** {assessment['letter_subject_en']}")
                    st.text(letter_en)
            else:
                prev_first, prev_second = st.tabs(
                    [_t("tab_en_letter"), _t("tab_ta_letter")]
                )
                with prev_first:
                    if assessment.get("letter_subject_en"):
                        st.markdown(f"**{_t('subject_label')}:** {assessment['letter_subject_en']}")
                    st.text(letter_en)
                with prev_second:
                    if assessment.get("letter_subject_ta"):
                        st.markdown(f"**{_t('subject_label_ta')}:** {assessment['letter_subject_ta']}")
                    st.text(letter_ta)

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
                    on_click="ignore",
                    width="stretch",
                )
            with dl_col2:
                st.download_button(
                    _t("dl_ta"),
                    data=ta_bytes,
                    file_name="civic_submission_ta.docx",
                    mime=docx_mime,
                    on_click="ignore",
                    width="stretch",
                )
            with dl_col3:
                st.download_button(
                    _t("dl_bi"),
                    data=bi_bytes,
                    file_name="civic_submission_bilingual.docx",
                    mime=docx_mime,
                    on_click="ignore",
                    width="stretch",
                )


if __name__ == "__main__":
    main()

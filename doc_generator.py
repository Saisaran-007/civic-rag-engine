"""
doc_generator.py – Print-ready bilingual (.docx) civic letter & packet builder.

Generates in-memory .docx bytes via io.BytesIO (never writes temp files to disk)
with explicit Windows 11 OOXML Complex Script font configuration (Nirmala UI)
so Tamil Unicode renders crisply in Microsoft Word.
"""

from __future__ import annotations

import io
from datetime import date
from typing import Any, Literal

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

TAMIL_FONT_NAME = "Nirmala UI"

COLOR_PRIMARY = RGBColor(0x1B, 0x36, 0x5D)
COLOR_MUTED = RGBColor(0x4A, 0x55, 0x68)
COLOR_TEXT = RGBColor(0x1A, 0x20, 0x2C)


def _style_run(
    run,
    font_name: str = TAMIL_FONT_NAME,
    size_pt: int = 11,
    bold: bool = False,
    color: RGBColor | None = None,
):
    """Apply font family, size, bold, and OOXML w:cs/w:ascii/w:hAnsi rFonts for Tamil."""
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color

    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:cs"), font_name)
    return run


def _add_styled_paragraph(
    doc: Document,
    text: str = "",
    size_pt: int = 11,
    bold: bool = False,
    space_before: int = 0,
    space_after: int = 6,
    align: WD_ALIGN_PARAGRAPH | None = None,
    color: RGBColor | None = COLOR_TEXT,
):
    """Create a paragraph and insert all text via add_run() with _style_run()."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    if align is not None:
        p.alignment = align
    if text:
        run = p.add_run(text)
        _style_run(run, font_name=TAMIL_FONT_NAME, size_pt=size_pt, bold=bold, color=color)
    return p


def _add_label_value_line(doc: Document, label: str, value: str, size_pt: int = 10) -> None:
    """Add a compact 'Label: Value' line with bold label."""
    p = _add_styled_paragraph(doc, space_before=0, space_after=2)
    r_label = p.add_run(f"{label}: ")
    _style_run(r_label, font_name=TAMIL_FONT_NAME, size_pt=size_pt, bold=True, color=COLOR_PRIMARY)
    r_val = p.add_run(value)
    _style_run(r_val, font_name=TAMIL_FONT_NAME, size_pt=size_pt, bold=False, color=COLOR_TEXT)


def _format_income(profile: dict[str, Any]) -> str:
    """Format annual family income cleanly from profile dict."""
    raw = (
        profile.get("annual_family_income")
        or profile.get("annual_income")
        or profile.get("income")
    )
    if raw is None or raw == "":
        return "Not specified"
    if isinstance(raw, (int, float)):
        return f"Rs. {int(raw):,}"
    return str(raw)


def _dedupe_citation_refs(citations: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    """Return ordered unique (file_name, page_number) pairs from citations."""
    seen: set[tuple[str, Any]] = set()
    refs: list[tuple[str, Any]] = []
    for c in citations or []:
        fname = str(c.get("file_name") or "Unknown Document")
        page = c.get("page_number")
        key = (fname, page)
        if key not in seen:
            seen.add(key)
            refs.append(key)
    return refs


def _add_section(
    doc: Document,
    profile: dict[str, Any],
    assessment: dict[str, Any],
    citations: list[dict[str, Any]],
    lang: Literal["en", "ta"],
) -> None:
    """Render one complete civic submission section in English or Tamil."""
    is_ta = lang == "ta"
    today_str = date.today().strftime("%d %B %Y")

    name = str(profile.get("name") or "Applicant")
    age = str(profile.get("age") or "N/A")
    district = str(
        profile.get("district")
        or profile.get("city")
        or profile.get("state")
        or "Tamil Nadu"
    )
    occupation = str(
        profile.get("occupation")
        or profile.get("applicant_type")
        or "Not specified"
    )
    income_str = _format_income(profile)
    matched_scheme = str(assessment.get("matched_scheme") or "Government Welfare Scheme")
    verdict = str(assessment.get("verdict") or "")

    # ── Header Block ─────────────────────────────────────────────────────────
    banner_title = (
        "அரசு திட்ட விண்ணப்பம் & தகுதி ஆவணம்"
        if is_ta
        else "CIVIC SCHEME SUBMISSION & ELIGIBILITY PACKET"
    )
    _add_styled_paragraph(
        doc,
        banner_title,
        size_pt=14,
        bold=True,
        space_before=0,
        space_after=4,
        color=COLOR_PRIMARY,
    )
    _add_label_value_line(doc, "தேதி / Date" if is_ta else "Date", today_str)
    _add_label_value_line(doc, "விண்ணப்பதாரர் பெயர்" if is_ta else "Applicant Name", name)
    _add_label_value_line(doc, "வயது" if is_ta else "Age", age)
    _add_label_value_line(doc, "மாவட்டம்" if is_ta else "District", district)
    _add_label_value_line(doc, "தொழில்" if is_ta else "Occupation", occupation)
    _add_label_value_line(
        doc,
        "குடும்ப ஆண்டு வருமானம்" if is_ta else "Annual Family Income",
        income_str,
    )
    _add_label_value_line(
        doc,
        "பொருந்தும் திட்டம்" if is_ta else "Matched Scheme",
        f"{matched_scheme} ({verdict})" if verdict else matched_scheme,
    )

    _add_styled_paragraph(
        doc,
        "_" * 72,
        size_pt=9,
        space_before=2,
        space_after=8,
        color=COLOR_MUTED,
    )

    # ── Subject Line (Bold) ──────────────────────────────────────────────────
    subject = str(
        (assessment.get("letter_subject_ta") if is_ta else assessment.get("letter_subject_en"))
        or ""
    ).strip()
    if not subject:
        subject = (
            f"பொருள்: {matched_scheme} திட்டத்தின் கீழ் விண்ணப்பம் / விளக்கம்"
            if is_ta
            else f"Subject: Application / Clarification under {matched_scheme}"
        )

    _add_styled_paragraph(
        doc,
        subject,
        size_pt=11,
        bold=True,
        space_before=2,
        space_after=8,
        color=COLOR_TEXT,
    )

    # ── Formal Letter Body ───────────────────────────────────────────────────
    body = str(
        (assessment.get("letter_body_ta") if is_ta else assessment.get("letter_body_en"))
        or ""
    ).strip()
    if body:
        for para_text in body.splitlines():
            stripped = para_text.strip()
            if not stripped:
                _add_styled_paragraph(doc, "", size_pt=11, space_before=0, space_after=4)
            else:
                _add_styled_paragraph(
                    doc,
                    stripped,
                    size_pt=11,
                    bold=False,
                    space_before=0,
                    space_after=6,
                    color=COLOR_TEXT,
                )

    # ── Required Documents Checklist ─────────────────────────────────────────
    docs_heading = (
        "தேவையான ஆவணங்களின் பட்டியல் (Required Documents Checklist)"
        if is_ta
        else "Required Documents Checklist"
    )
    _add_styled_paragraph(
        doc,
        docs_heading,
        size_pt=12,
        bold=True,
        space_before=10,
        space_after=4,
        color=COLOR_PRIMARY,
    )
    req_docs = assessment.get("required_documents") or []
    if req_docs:
        for item in req_docs:
            _add_styled_paragraph(
                doc,
                f"☐  {item}",
                size_pt=10,
                bold=False,
                space_before=0,
                space_after=3,
                color=COLOR_TEXT,
            )
    else:
        _add_styled_paragraph(
            doc,
            "ஆவணங்கள் எதுவும் குறிப்பிடப்படவில்லை." if is_ta else "No required documents listed.",
            size_pt=10,
            space_before=0,
            space_after=4,
            color=COLOR_MUTED,
        )

    # ── Grounded Policy References Footer ────────────────────────────────────
    refs_heading = (
        "ஆதாரக் கொள்கை குறிப்புகள் (Grounded Policy References)"
        if is_ta
        else "Grounded Policy References"
    )
    _add_styled_paragraph(
        doc,
        refs_heading,
        size_pt=11,
        bold=True,
        space_before=10,
        space_after=4,
        color=COLOR_PRIMARY,
    )
    refs = _dedupe_citation_refs(citations)
    if refs:
        for fname, page in refs:
            page_label = f"Page {page}" if page is not None else "Page N/A"
            _add_styled_paragraph(
                doc,
                f"• {fname} ({page_label})",
                size_pt=9,
                bold=False,
                space_before=0,
                space_after=2,
                color=COLOR_MUTED,
            )
    else:
        _add_styled_paragraph(
            doc,
            "• No grounded PDF citations recorded.",
            size_pt=9,
            space_before=0,
            space_after=2,
            color=COLOR_MUTED,
        )


def build_letter_docx(
    profile: dict,
    assessment: dict,
    citations: list,
    language: Literal["en", "ta", "bilingual"],
) -> bytes:
    """Build a print-ready .docx civic submission packet in memory and return raw bytes."""
    if language not in ("en", "ta", "bilingual"):
        raise ValueError(f"Unsupported language '{language}'. Expected 'en', 'ta', or 'bilingual'.")

    doc = Document()

    # Configure clean page margins
    for section in doc.sections:
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        section.left_margin = Inches(0.85)
        section.right_margin = Inches(0.85)

    # Set base Normal style font to Nirmala UI as well
    normal_style = doc.styles["Normal"]
    normal_style.font.name = TAMIL_FONT_NAME
    normal_style.font.size = Pt(11)

    if language == "en":
        _add_section(doc, profile, assessment, citations, lang="en")
    elif language == "ta":
        _add_section(doc, profile, assessment, citations, lang="ta")
    else:
        _add_section(doc, profile, assessment, citations, lang="en")
        doc.add_page_break()
        _add_section(doc, profile, assessment, citations, lang="ta")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()

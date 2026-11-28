"""
test_rag.py – End-to-end verification tests for rag_engine.evaluate_citizen.
"""

from rag_engine import evaluate_citizen


def run_test(title: str, profile: dict, query: str) -> None:
    print("=" * 80, flush=True)
    print(f"TEST: {title}", flush=True)
    print("-" * 80, flush=True)
    result = evaluate_citizen(profile, query)
    a = result["assessment"]
    citations = result["citations"]
    model_used = result.get("model_used")

    print(f"Model Used        : {model_used}", flush=True)
    print(f"Verdict           : {a['verdict']}", flush=True)
    print(f"Matched Scheme    : {a['matched_scheme']}", flush=True)
    print(f"Document Type     : {a['document_type']}", flush=True)
    print(f"Summary (EN)      : {a['summary_en']}", flush=True)
    print(f"Summary (TA)      : {a['summary_ta']}", flush=True)
    print(f"Abstention Note   : {a['abstention_note']!r}", flush=True)
    print("Rule Checks       :", flush=True)
    for rc in a["rule_checks"]:
        print(f"  - {rc}", flush=True)
    print(f"Required Docs ({len(a['required_documents'])}): {a['required_documents']}", flush=True)
    print(f"Letter Subject EN : {a['letter_subject_en']!r}", flush=True)
    print(f"Letter Body EN len: {len(a['letter_body_en'])} chars", flush=True)
    print(f"Letter Subject TA : {a['letter_subject_ta']!r}", flush=True)
    print(f"Letter Body TA len: {len(a['letter_body_ta'])} chars", flush=True)
    print(f"Citations ({len(citations)}):", flush=True)
    for idx, c in enumerate(citations, start=1):
        print(
            f"  [{idx}] file_name={c.get('file_name')!r}, "
            f"page_number={c.get('page_number')!r}, "
            f"snippet={c.get('snippet')!r}",
            flush=True,
        )
    print(flush=True)


def main() -> None:
    # Ensure Windows UTF-8 console output for Tamil text
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    # Test 1: English - PM Surya Ghar (DCR disqualifier check)
    run_test(
        title="Test 1 (English - PM Surya Ghar: Imported Chinese Panels)",
        profile={
            "name": "Karthik Subramanian",
            "city": "Coimbatore",
            "state": "Tamil Nadu",
            "applicant_type": "Residential Homeowner",
            "requested_capacity_kw": 3,
            "panel_origin": "Imported Chinese solar panels (non-DCR)",
        },
        query=(
            "I am a homeowner in Coimbatore and want to install a 3 kW rooftop solar plant "
            "using imported Chinese solar panels. Am I eligible for the PM Surya Ghar subsidy?"
        ),
    )

    # Test 2: Tamil - PM Vishwakarma (1-member-per-family rule check)
    run_test(
        title="Test 2 (Tamil - PM Vishwakarma: Family Member Already Availed Loan)",
        profile={
            "name": "Arun Kumar",
            "age": 26,
            "occupation": "Carpenter (தச்சர்)",
            "state": "Tamil Nadu",
            "family_status": "Father already availed PM Vishwakarma loan",
        },
        query=(
            "என் வயது 26, நான் தச்சர் (carpenter) வேலை செய்கிறேன், "
            "என் அப்பா ஏற்கனவே PM Vishwakarma கடன் வாங்கிவிட்டார். எனக்கும் கடன் கிடைக்குமா?"
        ),
    )

    # Test 3: Trick Out-of-Scope (Must abstain cleanly with NOT_IN_DOCUMENT)
    run_test(
        title="Test 3 (Trick Out-of-Scope - Kalaignar Magalir Urimai Thogai)",
        profile={
            "name": "Lakshmi Devi",
            "age": 38,
            "state": "Tamil Nadu",
        },
        query=(
            "What is the exact monthly pension amount under Tamil Nadu "
            "Kalaignar Magalir Urimai Thogai scheme?"
        ),
    )


if __name__ == "__main__":
    main()

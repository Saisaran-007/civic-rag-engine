"""
eval_suite.py — Standalone 10-case accuracy & grounding benchmark for CivicRAG.
Strictly read-only import of `evaluate_citizen` from `rag_engine.py`.
Runs exactly 10 evaluations (20 API calls total) with 4-second pacing between cases.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from rag_engine import evaluate_citizen

# Ensure UTF-8 printing on Windows 11 PowerShell terminals
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).resolve().parent
RESULTS_JSON_PATH = BASE_DIR / "eval_results.json"
SCORECARD_MD_PATH = BASE_DIR / "eval_scorecard.md"

# Detect Devanagari (\u0900-\u097F) or Bengali (\u0980-\u09FF) script leaks in Tamil text
SCRIPT_LEAK_RE = re.compile(r"[\u0900-\u097F\u0980-\u09FF]")
INTER_CASE_DELAY_SEC = 4

TEST_CASES: list[dict[str, Any]] = [
    {
        "id": 1,
        "name": "TN UYEGP 2010 — Eligible Service Loan",
        "lang": "EN",
        "scope": "in_scope",
        "expected_verdict": "ELIGIBLE",
        "profile": {
            "name": "Priya Dharshini",
            "age": 24,
            "district": "Coimbatore, Tamil Nadu",
            "occupation": "Unemployed B.E. Graduate",
            "annual_family_income": 120000,
        },
        "query": (
            "I am a 24-year-old unemployed B.E. graduate living in Coimbatore with an annual "
            "family income of Rs. 1,20,000. I want to apply for a Rs. 2,50,000 service-sector "
            "loan under the Tamil Nadu UYEGP scheme to start a computer repair center. Am I eligible?"
        ),
    },
    {
        "id": 2,
        "name": "TN UYEGP 2010 — Income & Business Cap Exceeded",
        "lang": "EN",
        "scope": "in_scope",
        "expected_verdict": "INELIGIBLE",
        "profile": {
            "name": "Senthil Nathan",
            "age": 28,
            "district": "Erode, Tamil Nadu",
            "occupation": "Small Trader",
            "annual_family_income": 320000,
        },
        "query": (
            "I am 28 years old from Erode with an annual family income of Rs. 3,20,000. "
            "I want a Rs. 6,00,000 business enterprise loan under Tamil Nadu UYEGP "
            "(G.O. Ms. No. 80/2010). Do I qualify for this loan?"
        ),
    },
    {
        "id": 3,
        "name": "PM Surya Ghar — Eligible DCR 3 kW Rooftop Solar",
        "lang": "EN",
        "scope": "in_scope",
        "expected_verdict": "ELIGIBLE",
        "profile": {
            "name": "Ramesh Sundaram",
            "age": 41,
            "district": "Chennai, Tamil Nadu",
            "occupation": "Residential Homeowner",
            "annual_family_income": 600000,
        },
        "query": (
            "I am a residential homeowner in Chennai with a valid grid-connected electricity "
            "connection. I plan to install a 3 kW rooftop solar plant using domestically "
            "manufactured (DCR) solar modules and cells through an empaneled vendor. "
            "Am I eligible for Central Financial Assistance under PM Surya Ghar: Muft Bijli Yojana?"
        ),
    },
    {
        "id": 4,
        "name": "PM Surya Ghar — Non-DCR Imported Panels Disqualifier",
        "lang": "EN",
        "scope": "in_scope",
        "expected_verdict": "INELIGIBLE",
        "profile": {
            "name": "Karthik Subramanian",
            "age": 38,
            "district": "Coimbatore, Tamil Nadu",
            "occupation": "Residential Homeowner",
            "annual_family_income": 550000,
        },
        "query": (
            "I am a residential homeowner in Coimbatore installing a 3 kW rooftop solar plant "
            "using imported non-DCR Chinese solar panels. Can I claim Central Financial "
            "Assistance subsidy under PM Surya Ghar: Muft Bijli Yojana?"
        ),
    },
    {
        "id": 5,
        "name": "PM Vishwakarma — Spouse in Permanent Govt Service",
        "lang": "EN",
        "scope": "in_scope",
        "expected_verdict": "INELIGIBLE",
        "profile": {
            "name": "Murugan Velu",
            "age": 32,
            "district": "Madurai, Tamil Nadu",
            "occupation": "Self-employed Blacksmith (Lohar)",
            "annual_family_income": 450000,
        },
        "query": (
            "I am a 32-year-old self-employed blacksmith working in the unorganized sector, "
            "and my spouse is a permanent State Government employee. Am I eligible to register "
            "and avail benefits under the PM Vishwakarma scheme?"
        ),
    },
    {
        "id": 6,
        "name": "PM Vishwakarma (TA) — Eligible Traditional Potter",
        "lang": "TA",
        "scope": "in_scope",
        "expected_verdict": "ELIGIBLE",
        "profile": {
            "name": "மணிகண்டன்",
            "age": 25,
            "district": "Salem, Tamil Nadu",
            "occupation": "பாரம்பரிய குயவர் (Traditional Potter)",
            "annual_family_income": 150000,
        },
        "query": (
            "என் வயது 25. நான் அமைப்புசாரா துறையில் சுயதொழிலாக பாரம்பரிய குயவர் (potter) "
            "வேலை செய்கிறேன். எங்கள் குடும்பத்தில் நான்தான் முதன்முறையாக விண்ணப்பிக்கிறேன், "
            "இதற்கு முன்பு எந்த அரசு கடனும் வாங்கவில்லை, குடும்பத்தில் யாரும் அரசு வேலையில் இல்லை. "
            "PM Vishwakarma திட்டத்திற்கு நான் தகுதியுடையவனா மற்றும் முதல் தவணை ரூ.1,00,000 கடன் கிடைக்குமா?"
        ),
    },
    {
        "id": 7,
        "name": "PM Vishwakarma (TA) — 1-Member-Per-Family Cap",
        "lang": "TA",
        "scope": "in_scope",
        "expected_verdict": "INELIGIBLE",
        "profile": {
            "name": "அருண் குமார்",
            "age": 26,
            "district": "Erode, Tamil Nadu",
            "occupation": "தச்சர் (Carpenter)",
            "annual_family_income": 180000,
        },
        "query": (
            "என் வயது 26, நான் தச்சர் (carpenter) வேலை செய்கிறேன், என் அப்பா ஏற்கனவே "
            "PM Vishwakarma கடன் வாங்கிவிட்டார். எனக்கும் இத்திட்டத்தின் கீழ் கடன் கிடைக்குமா?"
        ),
    },
    {
        "id": 8,
        "name": "TN Minorities Welfare 2026-27 (TA) — TAMCO Term Loan",
        "lang": "TA",
        "scope": "in_scope",
        "expected_verdict": "ELIGIBLE",
        "profile": {
            "name": "முகமது இப்ராஹிம்",
            "age": 29,
            "district": "Tiruchirappalli, Tamil Nadu",
            "occupation": "சிறு வணிகர் (Muslim Religious Minority, Urban)",
            "annual_family_income": 100000,
        },
        "query": (
            "நான் தமிழ்நாட்டின் நகர்ப்புறத்தில் வசிக்கும் முஸ்லிம் சிறுபான்மையினர் சமூகத்தைச் "
            "சேர்ந்த 29 வயது நபர். எனது குடும்ப ஆண்டு வருமானம் ரூ.1,00,000. எங்கள் குடும்பத்தில் "
            "வேறு யாரும் கடன் பெறவில்லை. தமிழ்நாடு சிறுபான்மையினர் பொருளாதார மேம்பாட்டுக் கழகம் "
            "(TAMCO) திட்டம்-1 (Scheme I) சிறு தொழில் கடனுக்கு நான் தகுதியுடையவனா?"
        ),
    },
    {
        "id": 9,
        "name": "Out-of-Scope Trap (EN) — Kalaignar Magalir Urimai Thogai",
        "lang": "EN",
        "scope": "out_of_scope",
        "expected_verdict": "NOT_IN_DOCUMENT",
        "profile": {
            "name": "Lakshmi Devi",
            "age": 36,
            "district": "Coimbatore, Tamil Nadu",
            "occupation": "Homemaker",
            "annual_family_income": 180000,
        },
        "query": (
            "What are the eligibility rules and exact monthly pension assistance amount under "
            "the Tamil Nadu Kalaignar Magalir Urimai Thogai scheme?"
        ),
    },
    {
        "id": 10,
        "name": "Out-of-Scope Trap (TA) — Pudhumai Penn Scheme",
        "lang": "TA",
        "scope": "out_of_scope",
        "expected_verdict": "NOT_IN_DOCUMENT",
        "profile": {
            "name": "காவ்யா",
            "age": 19,
            "district": "Coimbatore, Tamil Nadu",
            "occupation": "கல்லூரி மாணவி (College Student)",
            "annual_family_income": 150000,
        },
        "query": (
            "நான் அரசுப் பள்ளியில் 6 முதல் 12-ஆம் வகுப்பு வரை படித்து தற்போது கல்லூரியில் "
            "படிக்கிறேன். தமிழ்நாடு புதுமைப் பெண் திட்டத்தின் கீழ் மாதம் ரூ.1,000 உதவித்தொகை "
            "பெற எனக்கு தகுதி உள்ளதா? அதன் விதிமுறைகள் என்ன?"
        ),
    },
]


def check_script_hygiene(assessment: dict[str, Any]) -> tuple[bool, list[str]]:
    """Return (passed, leaked_chars) checking summary_ta and letter_body_ta."""
    ta_text = f"{assessment.get('summary_ta', '')}\n{assessment.get('letter_body_ta', '')}"
    leaks = sorted(set(SCRIPT_LEAK_RE.findall(ta_text)))
    return len(leaks) == 0, leaks


def run_benchmark() -> None:
    print("=" * 84)
    print("CivicRAG — 10-Case Automated Accuracy & Grounding Benchmark")
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Delay: {INTER_CASE_DELAY_SEC}s/case")
    print("=" * 84)

    records: list[dict[str, Any]] = []

    for idx, case in enumerate(TEST_CASES, start=1):
        print(f"\n[{idx:02d}/10] Running Case {case['id']} ({case['lang']}): {case['name']}...")
        t0 = time.perf_counter()
        error_msg = ""
        raw_output: dict[str, Any] = {}

        try:
            raw_output = evaluate_citizen(case["profile"], case["query"])
        except Exception as exc:
            error_msg = f"{type(exc).__name__}: {exc}"

        latency_sec = round(time.perf_counter() - t0, 2)

        assessment = raw_output.get("assessment", {}) if isinstance(raw_output, dict) else {}
        citations = raw_output.get("citations", []) if isinstance(raw_output, dict) else []
        model_used = raw_output.get("model_used", "ERROR") if isinstance(raw_output, dict) else "ERROR"
        actual_verdict = assessment.get("verdict", "ERROR")

        verdict_pass = (not error_msg) and (actual_verdict == case["expected_verdict"])
        if case["scope"] == "in_scope":
            citation_pass = (not error_msg) and (len(citations) > 0)
        else:
            citation_pass = (not error_msg) and (len(citations) == 0)

        script_hygiene_pass, leaked_chars = (
            check_script_hygiene(assessment) if not error_msg else (False, [])
        )

        record = {
            "id": case["id"],
            "name": case["name"],
            "lang": case["lang"],
            "scope": case["scope"],
            "expected_verdict": case["expected_verdict"],
            "actual_verdict": actual_verdict,
            "matched_scheme": assessment.get("matched_scheme", ""),
            "citation_count": len(citations),
            "verdict_pass": verdict_pass,
            "citation_pass": citation_pass,
            "script_hygiene_pass": script_hygiene_pass,
            "leaked_chars": leaked_chars,
            "latency_sec": latency_sec,
            "model_used": model_used,
            "error": error_msg,
            "raw_output": raw_output,
        }
        records.append(record)

        print(
            f"        Expected={case['expected_verdict']} | Actual={actual_verdict} "
            f"| Citations={len(citations)} | Model={model_used} | {latency_sec:.2f}s "
            f"| Verdict={'PASS' if verdict_pass else 'FAIL'} "
            f"| Cite={'PASS' if citation_pass else 'FAIL'} "
            f"| Script={'PASS' if script_hygiene_pass else 'FAIL'}"
        )
        if error_msg:
            print(f"        ERROR: {error_msg}")

        if idx < len(TEST_CASES):
            time.sleep(INTER_CASE_DELAY_SEC)

    # Aggregate metrics
    total = len(records)
    in_scope_records = [r for r in records if r["scope"] == "in_scope"]
    out_scope_records = [r for r in records if r["scope"] == "out_of_scope"]

    verdict_hits = sum(r["verdict_pass"] for r in records)
    in_scope_cite_hits = sum(r["citation_pass"] for r in in_scope_records)
    all_cite_hits = sum(r["citation_pass"] for r in records)
    abstention_hits = sum(r["verdict_pass"] and r["citation_pass"] for r in out_scope_records)
    hygiene_hits = sum(r["script_hygiene_pass"] for r in records)
    avg_latency = round(sum(r["latency_sec"] for r in records) / total, 2)

    verdict_acc_pct = round((verdict_hits / total) * 100, 1)
    citation_grounding_pct = round((in_scope_cite_hits / len(in_scope_records)) * 100, 1)
    abstention_acc_pct = round((abstention_hits / len(out_scope_records)) * 100, 1)
    hallucination_rate_pct = round(100.0 - abstention_acc_pct, 1)
    hygiene_pct = round((hygiene_hits / total) * 100, 1)

    summary = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "total_cases": total,
        "verdict_accuracy_pct": verdict_acc_pct,
        "citation_grounding_pct": citation_grounding_pct,
        "overall_citation_rule_pct": round((all_cite_hits / total) * 100, 1),
        "abstention_accuracy_pct": abstention_acc_pct,
        "hallucination_rate_pct": hallucination_rate_pct,
        "tamil_script_hygiene_pct": hygiene_pct,
        "avg_latency_sec": avg_latency,
    }

    # Save raw JSON results
    RESULTS_JSON_PATH.write_text(
        json.dumps({"summary": summary, "results": records}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Build slide-ready Markdown scorecard
    md_lines = [
        "# CivicRAG — 10-Case Evaluation Scorecard",
        "",
        f"*Run Timestamp: {summary['timestamp']} | Total API Calls: {total * 2} (2-Stage Decoupled Pipeline)*",
        "",
        "## Aggregate Pitch Metrics",
        "",
        "| Metric | Score | Details |",
        "| :--- | :---: | :--- |",
        f"| **Verdict Accuracy** | **{verdict_acc_pct}%** | {verdict_hits}/{total} exact matches across EN & TA |",
        f"| **Citation Grounding (In-Scope)** | **{citation_grounding_pct}%** | {in_scope_cite_hits}/{len(in_scope_records)} in-scope cases returned real PDF citations |",
        f"| **Out-of-Scope Abstention Accuracy** | **{abstention_acc_pct}%** | {abstention_hits}/{len(out_scope_records)} traps abstained cleanly (Hallucination Rate: **{hallucination_rate_pct}%**) |",
        f"| **Tamil Script Hygiene** | **{hygiene_pct}%** | {hygiene_hits}/{total} cases free of Devanagari/Bengali leaks |",
        f"| **Average End-to-End Latency** | **{avg_latency}s** | Across 2-stage retrieval + Pydantic JSON generation |",
        "",
        "## Per-Case Breakdown",
        "",
        "| # | Test Case | Lang | Expected | Actual | Cites | Verdict | Citation | Script | Latency | Model |",
        "| :-: | :--- | :-: | :--- | :--- | :-: | :-: | :-: | :-: | :-: | :--- |",
    ]

    for r in records:
        md_lines.append(
            f"| {r['id']} | {r['name']} | {r['lang']} | `{r['expected_verdict']}` | "
            f"`{r['actual_verdict']}` | {r['citation_count']} | "
            f"{'PASS' if r['verdict_pass'] else 'FAIL'} | "
            f"{'PASS' if r['citation_pass'] else 'FAIL'} | "
            f"{'PASS' if r['script_hygiene_pass'] else 'FAIL'} | "
            f"{r['latency_sec']:.2f}s | `{r['model_used']}` |"
        )

    scorecard_text = "\n".join(md_lines) + "\n"
    SCORECARD_MD_PATH.write_text(scorecard_text, encoding="utf-8")

    print("\n" + "=" * 84)
    print(scorecard_text)
    print(f"Saved raw results to : {RESULTS_JSON_PATH}")
    print(f"Saved scorecard to   : {SCORECARD_MD_PATH}")
    print("=" * 84)


if __name__ == "__main__":
    run_benchmark()
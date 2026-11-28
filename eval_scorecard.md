# CivicRAG — 10-Case Evaluation Scorecard

*Run Timestamp: 2026-11-28T22:18:05 | Total API Calls: 20 (2-Stage Decoupled Pipeline)*

## Aggregate Pitch Metrics

| Metric | Score | Details |
| :--- | :---: | :--- |
| **Verdict Accuracy** | **100.0%** | 10/10 exact matches across EN & TA |
| **Citation Grounding (In-Scope)** | **100.0%** | 8/8 in-scope cases returned real PDF citations |
| **Out-of-Scope Abstention Accuracy** | **100.0%** | 2/2 traps abstained cleanly (Hallucination Rate: **0.0%**) |
| **Tamil Script Hygiene** | **90.0%** | 9/10 cases free of Devanagari/Bengali leaks |
| **Average End-to-End Latency** | **15.66s** | Across 2-stage retrieval + Pydantic JSON generation |

## Per-Case Breakdown

| # | Test Case | Lang | Expected | Actual | Cites | Verdict | Citation | Script | Latency | Model |
| :-: | :--- | :-: | :--- | :--- | :-: | :-: | :-: | :-: | :-: | :--- |
| 1 | TN UYEGP 2010 — Eligible Service Loan | EN | `ELIGIBLE` | `ELIGIBLE` | 5 | PASS | PASS | PASS | 8.99s | `gemini-3.1-flash-lite` |
| 2 | TN UYEGP 2010 — Income & Business Cap Exceeded | EN | `INELIGIBLE` | `INELIGIBLE` | 5 | PASS | PASS | FAIL | 10.70s | `gemini-3.5-flash-lite` |
| 3 | PM Surya Ghar — Eligible DCR 3 kW Rooftop Solar | EN | `ELIGIBLE` | `ELIGIBLE` | 4 | PASS | PASS | PASS | 9.73s | `gemini-3.1-flash-lite` |
| 4 | PM Surya Ghar — Non-DCR Imported Panels Disqualifier | EN | `INELIGIBLE` | `INELIGIBLE` | 4 | PASS | PASS | PASS | 9.00s | `gemini-3.1-flash-lite` |
| 5 | PM Vishwakarma — Spouse in Permanent Govt Service | EN | `INELIGIBLE` | `INELIGIBLE` | 4 | PASS | PASS | PASS | 17.07s | `gemini-3.1-flash-lite` |
| 6 | PM Vishwakarma (TA) — Eligible Traditional Potter | TA | `ELIGIBLE` | `ELIGIBLE` | 5 | PASS | PASS | PASS | 15.94s | `gemini-3.1-flash-lite` |
| 7 | PM Vishwakarma (TA) — 1-Member-Per-Family Cap | TA | `INELIGIBLE` | `INELIGIBLE` | 5 | PASS | PASS | PASS | 10.82s | `gemini-3.1-flash-lite` |
| 8 | TN Minorities Welfare 2026-27 (TA) — TAMCO Term Loan | TA | `ELIGIBLE` | `ELIGIBLE` | 2 | PASS | PASS | PASS | 12.82s | `gemini-3.5-flash-lite` |
| 9 | Out-of-Scope Trap (EN) — Kalaignar Magalir Urimai Thogai | EN | `NOT_IN_DOCUMENT` | `NOT_IN_DOCUMENT` | 0 | PASS | PASS | PASS | 53.31s | `gemini-3.5-flash-lite` |
| 10 | Out-of-Scope Trap (TA) — Pudhumai Penn Scheme | TA | `NOT_IN_DOCUMENT` | `NOT_IN_DOCUMENT` | 0 | PASS | PASS | PASS | 8.25s | `gemini-3.5-flash-lite` |

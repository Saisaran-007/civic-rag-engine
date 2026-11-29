# CivicRAG — Bilingual Scheme & Document Engine

CivicRAG is a bilingual (English & தமிழ்) government scheme eligibility checker and submission packet builder built with Streamlit and the `google-genai` SDK. It verifies citizen queries against official scheme PDFs indexed in a Gemini File Search Store, evaluates supporting citizen proof files strictly in memory, provides cached Tamil/English audio read-aloud (`gTTS`), and generates print-ready `.docx` application or clarification letters (`python-docx` with `Nirmala UI` complex-script shaping for Tamil).

**Live Demo:** [https://civic-rag-engine.streamlit.app](https://civic-rag-engine.streamlit.app)

---

## Architecture

```text
+-------------------------------------------------------------------------+
|                    Unified Single-Bar Intake (app.py)                   |
|   Text (EN / தமிழ்)  |  Voice Audio (WAV/MP3/OGG)  |  Scheme PDF Upload |
+------------------------------------+------------------------------------+
                                     |
          +--------------------------+--------------------------+
          | (if PDF attached)                                   | (text / voice)
          v                                                     v
  [ingest.py]                                       extract_citizen_profile()
  Gemini File Search Store                          Structured intake profile
  + dynamic status extraction                       (name, age, district, income)
          |                                                     |
          +--------------------------+--------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|              Stage 1: Grounded Retrieval (rag_engine.py)                |
|  - Gemini File Search Store (`models/gemini-embedding-2`)               |
|  - Extracts terse scheme rules, thresholds, disqualifiers & citations   |
|  - Abstains (`NOT_IN_DOCUMENT`) when rule/scheme is absent from PDFs    |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|     Stage 2: Verification, Proof Analysis & Fallback (rag_engine.py)    |
|  - Strict Pydantic `EligibilityAssessment` JSON schema (no File Search) |
|  - Optional in-memory multimodal citizen proof check (bytes only;       |
|    never saved to disk; regex + prompt redaction of Aadhaar/PAN IDs)    |
|  - Automatic Gemini model fallback chain on 429/503:                    |
|    gemini-3.1-flash-lite -> gemini-3.5-flash-lite                       |
|    -> gemini-3.8-flash -> gemini-3.6-flash                              |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                Bilingual Output & Document Generator                    |
|  - Grounded Verdict (`ELIGIBLE` / `INELIGIBLE` / `NEEDS_VERIFICATION` / |
|    `NOT_IN_DOCUMENT`) + rule-by-rule badges + clickable PDF citations   |
|  - Cached on-demand Tamil & English MP3 audio read-aloud (`gTTS`)       |
|  - In-memory `.docx` letters (`doc_generator.py`: EN / TA / Bilingual)  |
+-------------------------------------------------------------------------+
```

---

## Evaluation Benchmark

Results below are from the 10-case benchmark run recorded in [eval_scorecard.md](eval_scorecard.md) (`eval_suite.py`, 20 API calls across the 2-stage pipeline):

| Metric | Result | Details |
| :--- | :---: | :--- |
| **Verdict Accuracy (Exact Pass Rate)** | **100.0%** | 10/10 exact verdict matches across English & Tamil |
| **Disqualifier Precision** | **100.0%** | 4/4 ineligible disqualifier traps caught (`INELIGIBLE` with PDF citations): UYEGP income/loan cap, Surya Ghar non-DCR panels, Vishwakarma govt-employee spouse & 1-per-family limit |
| **Citation Grounding (In-Scope)** | **100.0%** | 8/8 in-scope cases returned verified PDF citations |
| **Out-of-Scope Abstention Accuracy** | **100.0%** | 2/2 out-of-scope traps (`NOT_IN_DOCUMENT`, 0 citations, **0.0%** hallucination rate) |
| **Tamil Script Hygiene** | **90.0%** | 9/10 cases free of Devanagari/Bengali character leaks (Case 2 flagged) |
| **Average End-to-End Latency** | **15.66s** | Across Stage 1 retrieval + Stage 2 Pydantic JSON generation |

---

## Indexed Schemes & Dynamic Status

Four official policy guidelines are bundled in `pdfs/` and tracked in `store_config.json`:

1. **PM Surya Ghar: Muft Bijli Yojana** (`PM Surya Ghar Muft Bijli Yojana Scheme Guideline.pdf`) — Central rooftop solar subsidy & DCR module requirements.
2. **PM Vishwakarma Artisan Scheme** (`PM Vishwakarma Yojana Scheme Guidelines.pdf`) — Central collateral-free artisan credit, 18 traditional trades, and family/govt-service disqualifiers.
3. **TN Minorities Welfare 2026–27** (`TN_Minorities_Welfare_Policy_Note_2026_27.pdf` / `Tamil Nadu Overseas Scholarship For Minorities Guidelines PDF.pdf`) — Tamil Nadu minorities welfare, TAMCO term loans, and overseas scholarship guidelines.
4. **TN UYEGP (G.O. Ms. No. 80/2010)** (`TN_UYEGP_GO_Ms_No_80_2010.pdf` / `Tamil Nadu UYEGP Guidlines 2010.pdf`) — Tamil Nadu Unemployed Youth Employment Generation Programme loan & subsidy rules.

### Dynamic Status Detection for Uploaded PDFs

When new scheme PDFs are ingested via `ingest.py` or uploaded directly in the app's input bar or sidebar, `extract_scheme_metadata()` uses `gemini-3.1-flash-lite` to extract bilingual titles, issuing department, and validity dates, assigning status dynamically:

- **`Active`**: `valid_until` is `"Ongoing"` or a date today or in the future.
- **`Closed`**: `valid_until` is a date earlier than today (moved to the archived/closed section in the UI).
- **`Indexed`**: No explicit validity or deadline date is stated in the document.

---

## Local Setup

1. **Create and activate a virtual environment (Windows PowerShell):**

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install dependencies:**

   ```powershell
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**

   Create a `.env` file in the project root with your Gemini API key:

   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   ```

4. **Index the scheme PDFs into the Gemini File Search Store:**

   ```powershell
   python ingest.py
   ```

5. **Run the Streamlit application:**

   ```powershell
   streamlit run app.py
   ```

6. **(Optional) Run the 10-case evaluation benchmark:**

   ```powershell
   python eval_suite.py
   ```

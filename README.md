# Autonomous Web Research Agent with Evidence Verification

An AI-powered autonomous web research agent built with Python, Groq API, LangGraph, Playwright, BeautifulSoup, DuckDuckGo Search, Pydantic, Pandas, Streamlit, and Pytest.

Unlike a basic chatbot, this system breaks a research question into subtopics and search queries, fetches and cleans real webpages, extracts atomic factual claims, retrieves independent corroborating or contradicting evidence, verifies each claim's actual meaning, evaluates source transparency (0–100), and produces a traceable Markdown report with clickable citations.

---

## Workflow Pipeline

```text
USER QUESTION
     |
     v
QUESTION ANALYSIS      (agent/nodes.py -> analyze_question_node)
     |
     v
QUERY GENERATION       (agent/nodes.py -> generate_queries_node)
     |
     v
WEB SEARCH             (research/search.py)
     |
     v
WEBSITE EXTRACTION     (research/browser.py + research/extractor.py)
     |
     v
CONTENT CLEANING       (research/cleaner.py)
     |
     v
CLAIM EXTRACTION       (verification/claims.py)
     |
     v
EVIDENCE RETRIEVAL     (verification/evidence.py)  <--+
     |                                                | bounded retry loop
     v                                                | if insufficient evidence
CLAIM VERIFICATION     (verification/verifier.py)  ---+
     |
     v
SOURCE RELIABILITY     (verification/reliability.py)
     |
     v
REPORT GENERATION      (reporting/generator.py)
     |
     v
FINAL RESEARCH REPORT  (Markdown + JSON saved in data/research_history/)
```

---

## Project Structure & How Files Communicate

| Path | Responsibility | Why this technology? |
| :--- | :--- | :--- |
| `app.py` | Streamlit web UI: input form, live progress display, filterable claims, reliability chart, history loader, and report downloads | Streamlit lets Python developers build clean interactive apps quickly |
| `main.py` | Command-line runner saving `.md` and `.json` outputs | Useful for quick terminal runs and scripting |
| `agent/llm.py` | Single reusable Groq API client with retries, timeouts, and Pydantic JSON validation | Centralizes secret loading and error handling (no duplicated API code) |
| `agent/state.py` | Shared `ResearchState` TypedDict passed between workflow steps | Keeps all stage outputs JSON-serializable for history and UI |
| `agent/nodes.py` | Individual stage functions called by LangGraph | Modular functions are easy to read, test, and debug |
| `agent/graph.py` | Compiles the LangGraph `StateGraph` with the bounded evidence retry loop | LangGraph models stateful pipelines and conditional loops cleanly |
| `research/search.py` | DuckDuckGo search (`ddgs`), URL normalization, deduplication, and safe-scheme filtering | Fast, keyless search discovery (snippets are never used as evidence) |
| `research/browser.py` | Safe Playwright Chromium fetcher with SSRF/private-IP blocking, `robots.txt`, and timeouts | Renders JavaScript-heavy pages that plain HTTP misses |
| `research/extractor.py` | BeautifulSoup HTML parser removing nav/scripts/ads/footers while keeping headings & metadata | Extracts readable text plus author, publisher, date, citations, and editorial cues |
| `research/cleaner.py` | Normalizes whitespace, removes duplicate paragraphs and boilerplate, flags empty pages | Ensures clean LLM inputs while preserving original URLs |
| `verification/claims.py` | Extracts standalone factual claims, filters opinions/predictions, verifies excerpt grounding | Separates verifiable facts from hype or ungrounded statements |
| `verification/evidence.py` | Searches & fetches independent sources, extracts matching passages, checks shared references/reprints | Different domains are not assumed independent automatically |
| `verification/verifier.py` | Compares claim meaning vs evidence (`SUPPORTED`, `CONTRADICTED`, `PARTIALLY_SUPPORTED`, `INSUFFICIENT_EVIDENCE`) | Guardrails drop hallucinated IDs and avoid accepting unverified claims |
| `verification/reliability.py` | Configurable 0–100 transparency scoring with per-criterion explanations | Avoids domain-extension bias; separates transparency from claim truth |
| `reporting/generator.py` | Builds the 12-section cited Markdown report and persists run history | Every citation links only to a real retrieved URL |
| `evaluation/metrics.py` | Implements Claim Precision, Citation Correctness, Source Coverage, and Task Completion Rate | Measures quality against human-reviewed ground truth |
| `evaluation/test_cases.py` | 25 manually curated benchmark cases across 25 domains | Provides reproducible baseline evaluation cases |
| `tests/` | Automated Pytest unit and mocked end-to-end integration tests | Verifies logic without requiring paid API calls |

---

## Setup Instructions

### 1. Create and activate a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install Python dependencies and Playwright Chromium

```powershell
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure environment variables

Copy `.env.example` to `.env` and add your Groq API key:

```powershell
Copy-Item .env.example .env
```

```env
GROQ_API_KEY=your_real_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
```

> Never commit `.env` to Git. It is already listed in `.gitignore`.

---

## Running the Application

### Streamlit Web Interface

```powershell
streamlit run app.py
```

### Command Line Interface

```powershell
python main.py "What are the applications and limitations of artificial intelligence in healthcare?"
```

Completed runs are automatically saved as both `.md` and `.json` files in `data/research_history/`.

---

## Running Tests & Evaluation Benchmark

Run the full automated test suite (no paid API calls required):

```powershell
pytest -v
```

View the 25-case benchmark summary:

```powershell
python -m evaluation.test_cases
```

---

## Security & Integrity Safeguards

- **No hardcoded secrets:** API keys are read strictly from environment variables / `.env` and are never shown in the UI or logs.
- **SSRF & unsafe URL protection:** Only `http`/`https` schemes are allowed; DNS resolution blocks localhost, loopback, private, link-local, multicast, and reserved IP addresses in both initial fetches and redirects.
- **Polite crawling:** Checks `robots.txt`, applies per-domain delays and page timeouts, enforces a max HTML size, and skips 401/403/429 or paywalled pages rather than bypassing access controls.
- **Honest verification:** Search snippets are never treated as evidence. Confidence scores are explicitly labeled as uncalibrated LLM estimates, and source reliability scores measure observable transparency signals rather than claiming infallibility.
- **Current Groq model note:** During live testing, `llama-3.3-70b-versatile` returned HTTP 404 on Groq, so the default model is set to `openai/gpt-oss-120b` (configurable via `GROQ_MODEL`; `openai/gpt-oss-20b` and `qwen/qwen3.8-27b` were also verified).

---

## Limitations

- DuckDuckGo search availability and ranking can vary by query and network conditions.
- Some high-quality academic or news sources sit behind paywalls or bot protections and are skipped politely.
- Independence detection uses heuristic text-overlap and shared-reference checks; subtle secondary reporting can still share an unlinked upstream source.
- Source reliability scoring evaluates on-page metadata and observable cues, so pages that publish editorial standards on a separate site page may receive lower on-page transparency scores.

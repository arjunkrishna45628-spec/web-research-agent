# Autonomous Web Research Agent with Evidence Verification — Project Specification

## Purpose

An AI-powered research system that takes a user's research question, searches the web across multiple sources, fetches and cleans full webpage content, extracts individual factual claims, retrieves independent corroborating or contradicting evidence, verifies each claim, evaluates source reliability transparently, and produces a cited Markdown research report.

## Workflow Pipeline

```text
USER QUESTION
     |
     v
QUESTION ANALYSIS
     |
     v
QUERY GENERATION
     |
     v
WEB SEARCH
     |
     v
WEBSITE EXTRACTION (Playwright + BeautifulSoup)
     |
     v
CONTENT CLEANING
     |
     v
CLAIM EXTRACTION
     |
     v
EVIDENCE RETRIEVAL (with bounded retry loop)
     |
     v
CLAIM VERIFICATION
     |
     v
SOURCE RELIABILITY SCORING
     |
     v
REPORT GENERATION
     |
     v
FINAL RESEARCH REPORT
```

## Directory Layout

- `app.py` — Streamlit web frontend.
- `main.py` — Command-line entry point and reusable runner.
- `agent/` — Reusable Groq LLM client (`llm.py`), LangGraph state (`state.py`), step nodes (`nodes.py`), and workflow graph (`graph.py`).
- `research/` — DuckDuckGo search (`search.py`), safe Playwright fetcher (`browser.py`), HTML parser (`extractor.py`), and text cleaner (`cleaner.py`).
- `verification/` — Claim extraction (`claims.py`), evidence retrieval (`evidence.py`), claim verification (`verifier.py`), and transparent reliability scoring (`reliability.py`).
- `reporting/` — Cited Markdown report generator (`generator.py`).
- `evaluation/` — Evaluation metrics (`metrics.py`) and manually reviewed benchmark cases (`test_cases.py`).
- `data/research_history/` — Saved JSON/Markdown outputs from past research runs.
- `tests/` — Automated pytest unit and integration tests.

## Core Integrity Rules

1. Search snippets are used for discovery, never as final verified evidence.
2. Extracted text always retains its original source URL and page title.
3. Claims are separated from opinions/predictions and verified against actual passage meaning.
4. Verification statuses are strictly: `SUPPORTED`, `CONTRADICTED`, `PARTIALLY_SUPPORTED`, `INSUFFICIENT_EVIDENCE`.
5. LLM confidence is labeled as an uncalibrated estimate, not a statistical probability.
6. Source reliability (0–100, configurable weights) is separate from whether a single claim is true.
7. Browser fetching enforces URL validation, blocks localhost/private IPs, respects robots.txt and timeouts, and never bypasses paywalls or logins.
8. API keys are loaded strictly from environment variables and never exposed in logs or UI.

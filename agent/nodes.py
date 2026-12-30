"""LangGraph node functions for the autonomous research pipeline.

Each function represents ONE stage of the workflow:
1. analyze_question_node
2. generate_queries_node
3. web_search_node
4. extract_content_node
5. extract_claims_node
6. retrieve_evidence_node (supports conditional retry rounds)
7. verify_claims_node
8. score_sources_node
9. generate_report_node

Keeping nodes as small, focused functions makes them easy to read, test, and
debug individually.
"""

import logging
import time
from typing import Any

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from agent.llm import LLMError, QuotaExhaustedError, generate_structured, get_fast_model
from agent.state import ResearchState
from reporting.generator import generate_markdown_report
from research.browser import fetch_pages
from research.cleaner import CleanedDocument, clean_document
from research.extractor import extract_from_fetched_page
from research.search import normalize_url, search_multiple_queries
from verification.claims import Claim, extract_claims_from_documents
from verification.evidence import EvidenceRecord, retrieve_evidence_for_claims
from verification.reliability import score_all_sources
from verification.verifier import VerificationResult, verify_all_claims

logger = logging.getLogger(__name__)


class _QuestionAnalysis(BaseModel):
    objective: str = Field(description="Clear one-sentence research objective.")
    subtopics: list[str] = Field(
        default_factory=list,
        description="3 to 6 distinct subtopics needed to answer the question thoroughly.",
    )


class _GeneratedQueries(BaseModel):
    queries: list[str] = Field(
        default_factory=list,
        description="4 to 6 diverse, non-repetitive web search queries.",
    )


def _report_progress(config: RunnableConfig | None, stage: str, detail: str = "") -> None:
    """Emit optional UI/CLI progress callback stored in LangGraph RunnableConfig."""
    if not config:
        return
    configurable = config.get("configurable") or {}
    callback = configurable.get("progress_callback")
    if callable(callback):
        try:
            callback(stage, detail)
        except Exception:
            pass


def _append_stage(state: ResearchState, name: str) -> list[str]:
    history = list(state.get("stage_history", []))
    history.append(name)
    return history


def _append_timing(state: ResearchState, stage: str, started_at: float) -> list[dict[str, Any]]:
    timings = list(state.get("stage_timings", []))
    timings.append({"stage": stage, "seconds": round(time.monotonic() - started_at, 2)})
    return timings


def analyze_question_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 1: Understand the research question, objective, and key subtopics."""
    t0 = time.monotonic()
    question = state.get("research_question", "").strip()
    _report_progress(config, "Question Analysis", "Identifying research objective and subtopics...")

    if not question:
        return {
            "errors": [*state.get("errors", []), "Research question cannot be empty."],
            "current_stage": "Question Analysis",
            "stage_history": _append_stage(state, "Question Analysis"),
            "status": "failed",
        }

    quota_exhausted = bool(state.get("quota_exhausted"))
    try:
        analysis = generate_structured(
            (
                "You are a research planner. Break the user's question into one clear "
                "research objective and 3 to 6 distinct, important subtopics (including "
                "limitations, risks, or counter-perspectives where relevant)."
            ),
            f"Research question: {question}",
            _QuestionAnalysis,
            temperature=0.2,
            max_tokens=600,
            model=get_fast_model(),
        )
        objective = analysis.objective.strip()
        subtopics = [s.strip() for s in analysis.subtopics if s.strip()][:6]
        errors = list(state.get("errors", []))
    except QuotaExhaustedError as exc:
        logger.warning("Question analysis hit quota limit: %s", exc)
        objective = f"Investigate and verify key facts regarding: {question}"
        subtopics = [question]
        errors = [*state.get("errors", []), f"Question analysis fallback used: {exc}"]
        quota_exhausted = True
    except LLMError as exc:
        logger.warning("Question analysis failed: %s", exc)
        objective = f"Investigate and verify key facts regarding: {question}"
        subtopics = [question]
        errors = [*state.get("errors", []), f"Question analysis fallback used: {exc}"]

    return {
        "research_objective": objective,
        "subtopics": subtopics,
        "errors": errors,
        "quota_exhausted": quota_exhausted,
        "current_stage": "Question Analysis",
        "stage_history": _append_stage(state, "Question Analysis"),
        "stage_timings": _append_timing(state, "Question Analysis", t0),
    }


def generate_queries_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 2: Generate 4–6 diverse, non-repetitive search queries."""
    t0 = time.monotonic()
    question = state.get("research_question", "")
    objective = state.get("research_objective", "")
    subtopics = state.get("subtopics", [])
    limit = int(state.get("max_search_queries", 5))
    quota_exhausted = bool(state.get("quota_exhausted"))
    _report_progress(config, "Query Generation", f"Generating up to {limit} diverse search queries...")

    if quota_exhausted:
        raw_queries = [question, *[f"{question} {st}" for st in subtopics[: max(0, limit - 1)]]]
        errors = [
            *state.get("errors", []),
            "Query generation skipped LLM call because daily Groq quota was exhausted; using basic fallback queries.",
        ]
    else:
        try:
            payload = generate_structured(
                (
                    "You generate diverse, concrete web search queries for factual research. "
                    "Cover different subtopics and include balanced/critical perspectives when helpful. "
                    "Avoid repeating the same phrasing."
                ),
                (
                    f"Question: {question}\n"
                    f"Objective: {objective}\n"
                    f"Subtopics: {', '.join(subtopics)}\n"
                    f"Generate {limit} distinct search queries (each 4-9 words)."
                ),
                _GeneratedQueries,
                temperature=0.3,
                max_tokens=500,
                model=get_fast_model(),
            )
            raw_queries = payload.queries
            errors = list(state.get("errors", []))
        except QuotaExhaustedError as exc:
            logger.warning("Query generation hit quota limit: %s", exc)
            raw_queries = [question, *[f"{question} {st}" for st in subtopics[: max(0, limit - 1)]]]
            errors = [*state.get("errors", []), f"Query generation fallback used: {exc}"]
            quota_exhausted = True
        except LLMError as exc:
            logger.warning("Query generation failed: %s", exc)
            raw_queries = [question, *[f"{question} {st}" for st in subtopics[: max(0, limit - 1)]]]
            errors = [*state.get("errors", []), f"Query generation fallback used: {exc}"]

    # Deduplicate queries case-insensitively.
    queries: list[str] = []
    seen: set[str] = set()
    for q in raw_queries:
        cleaned = " ".join(q.strip().split())
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            queries.append(cleaned)
        if len(queries) >= limit:
            break

    if not queries and question:
        queries = [question]

    return {
        "search_queries": queries,
        "errors": errors,
        "quota_exhausted": quota_exhausted,
        "current_stage": "Query Generation",
        "stage_history": _append_stage(state, "Query Generation"),
        "stage_timings": _append_timing(state, "Query Generation", t0),
    }


def web_search_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 3: Search DuckDuckGo across generated queries and deduplicate URLs."""
    t0 = time.monotonic()
    queries = state.get("search_queries", [])
    total_limit = int(state.get("max_search_results", 8))
    _report_progress(config, "Web Search", f"Searching DuckDuckGo with {len(queries)} queries...")

    per_query = max(2, (total_limit // max(1, len(queries))) + 2)
    results = search_multiple_queries(
        queries,
        max_results_per_query=per_query,
        total_limit=total_limit,
    )

    errors = list(state.get("errors", []))
    if not results:
        errors.append("Web search returned no usable public URLs.")

    return {
        "search_results": [r.model_dump() for r in results],
        "errors": errors,
        "current_stage": "Web Search",
        "stage_history": _append_stage(state, "Web Search"),
        "stage_timings": _append_timing(state, "Web Search", t0),
    }


def extract_content_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 4 & 5: Fetch rendered pages via Playwright, extract HTML, and clean text."""
    t0 = time.monotonic()
    search_results = state.get("search_results", [])
    max_pages = int(state.get("max_pages_to_fetch", 5))
    urls = [r.get("url", "") for r in search_results if r.get("url")]

    _report_progress(
        config,
        "Website Extraction & Cleaning",
        f"Opening up to {min(len(urls), max_pages)} pages with Playwright...",
    )

    fetched_pages = fetch_pages(urls, max_pages=max_pages)
    cleaned_docs: list[dict[str, Any]] = []
    failed_urls = list(state.get("failed_urls", []))

    for page in fetched_pages:
        if not page.success or (not page.html and not page.pdf_text):
            failed_urls.append({"url": page.url, "error": page.error or "No content returned."})
            continue
        extracted = extract_from_fetched_page(page)
        cleaned = clean_document(extracted)
        if cleaned.is_empty:
            failed_urls.append(
                {
                    "url": cleaned.url,
                    "error": "Page contained insufficient readable text after cleaning.",
                }
            )
            continue
        cleaned_docs.append(cleaned.model_dump())

    errors = list(state.get("errors", []))
    if not cleaned_docs:
        errors.append("Could not extract substantive text from any search result page.")

    return {
        "extracted_documents": cleaned_docs,
        "failed_urls": failed_urls,
        "errors": errors,
        "current_stage": "Content Cleaning",
        "stage_history": _append_stage(state, "Website Extraction & Cleaning"),
        "stage_timings": _append_timing(state, "Website Extraction & Cleaning", t0),
    }


def extract_claims_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 6: Extract atomic, source-grounded factual claims from cleaned documents."""
    t0 = time.monotonic()
    question = state.get("research_question", "")
    docs = [CleanedDocument.model_validate(d) for d in state.get("extracted_documents", [])]
    per_doc = int(state.get("max_claims_per_doc", 3))
    max_total = int(state.get("max_total_claims", 8))

    _report_progress(
        config,
        "Claim Extraction",
        f"Extracting factual claims from {len(docs)} cleaned page(s)...",
    )

    errors = list(state.get("errors", []))
    extraction_errors: list[str] = []
    quota_exhausted = bool(state.get("quota_exhausted"))

    if quota_exhausted:
        claims = []
        errors.append(
            "Claim extraction skipped because the Groq daily quota was already exhausted earlier in this run."
        )
    else:
        claims = extract_claims_from_documents(
            docs,
            question,
            max_claims_per_doc=per_doc,
            max_total_claims=max_total,
            errors_out=extraction_errors,
        )
        if extraction_errors:
            errors.extend(extraction_errors)
            if any("RPD" in msg or "daily request limit" in msg or "Retrying immediately was skipped" in msg for msg in extraction_errors):
                quota_exhausted = True
        elif docs and not claims:
            errors.append("No verifiable factual claims could be extracted from the fetched pages.")

    return {
        "claims": [c.model_dump() for c in claims],
        "errors": errors,
        "quota_exhausted": quota_exhausted,
        "current_stage": "Claim Extraction",
        "stage_history": _append_stage(state, "Claim Extraction"),
        "stage_timings": _append_timing(state, "Claim Extraction", t0),
    }


def retrieve_evidence_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 7: Retrieve independent corroborating or contradicting evidence for claims.

    On retry rounds (triggered conditionally when claims remain INSUFFICIENT_EVIDENCE),
    only those unresolved claims are searched again with broader queries.
    """
    t0 = time.monotonic()
    all_claims = [Claim.model_validate(c) for c in state.get("claims", [])]
    existing_docs = [CleanedDocument.model_validate(d) for d in state.get("extracted_documents", [])]
    existing_evidence = [EvidenceRecord.model_validate(e) for e in state.get("evidence", [])]
    prev_verifications = [
        VerificationResult.model_validate(v) for v in state.get("verification_results", [])
    ]
    retry_count = int(state.get("retry_count", 0))
    is_retry = bool(prev_verifications)

    if is_retry:
        unresolved_ids = {
            v.claim_id for v in prev_verifications if v.status == "INSUFFICIENT_EVIDENCE"
        }
        target_claims = [c for c in all_claims if c.claim_id in unresolved_ids]
        retry_count += 1
        label = f"Evidence Retrieval (Retry {retry_count})"
        _report_progress(
            config,
            label,
            f"Searching additional independent sources for {len(target_claims)} unresolved claim(s)...",
        )
    else:
        target_claims = all_claims
        label = "Evidence Retrieval"
        _report_progress(
            config,
            label,
            f"Searching independent evidence for {len(target_claims)} claim(s)...",
        )

    if not target_claims:
        return {
            "retry_count": retry_count,
            "current_stage": label,
            "stage_history": _append_stage(state, label),
        }

    failed_urls = list(state.get("failed_urls", []))
    evidence_failed: list[dict[str, str]] = []
    new_evidence, new_docs, used_queries = retrieve_evidence_for_claims(
        target_claims,
        existing_documents=existing_docs,
        existing_evidence=existing_evidence,
        retry_round=retry_count,
        max_sources_per_claim=2,
        max_new_pages_total=4 if is_retry else 6,
        failed_urls_out=evidence_failed,
    )
    if evidence_failed:
        failed_urls.extend(evidence_failed)

    # Merge newly fetched unique documents into shared state.
    seen_doc_urls = {normalize_url(d.url) for d in existing_docs}
    merged_docs = [d.model_dump() for d in existing_docs]
    for doc in new_docs:
        norm = normalize_url(doc.url)
        if norm not in seen_doc_urls:
            seen_doc_urls.add(norm)
            merged_docs.append(doc.model_dump())

    merged_evidence = [e.model_dump() for e in existing_evidence] + [
        e.model_dump() for e in new_evidence
    ]
    merged_queries = list(state.get("evidence_queries", [])) + used_queries

    return {
        "extracted_documents": merged_docs,
        "evidence": merged_evidence,
        "evidence_queries": merged_queries,
        "failed_urls": failed_urls,
        "retry_count": retry_count,
        "current_stage": label,
        "stage_history": _append_stage(state, label),
        "stage_timings": _append_timing(state, label, t0),
    }


def verify_claims_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 8: Compare each claim's meaning against all retrieved evidence.

    On retry rounds, already-settled claims (SUPPORTED, CONTRADICTED,
    PARTIALLY_SUPPORTED) are preserved without spending redundant LLM calls.
    """
    t0 = time.monotonic()
    claims = [Claim.model_validate(c) for c in state.get("claims", [])]
    evidence = [EvidenceRecord.model_validate(e) for e in state.get("evidence", [])]
    previous = {
        v.get("claim_id"): v
        for v in state.get("verification_results", [])
        if v.get("claim_id")
    }
    errors = list(state.get("errors", []))
    quota_exhausted = bool(state.get("quota_exhausted"))

    claims_to_verify: list[Claim] = []
    preserved_results: dict[str, dict[str, Any]] = {}
    for claim in claims:
        prev = previous.get(claim.claim_id)
        if prev and prev.get("status") != "INSUFFICIENT_EVIDENCE":
            preserved_results[claim.claim_id] = prev
        else:
            claims_to_verify.append(claim)

    _report_progress(
        config,
        "Claim Verification",
        f"Verifying {len(claims_to_verify)} claim(s) against {len(evidence)} evidence passage(s)...",
    )

    new_results: dict[str, dict[str, Any]] = {}
    if claims_to_verify:
        if quota_exhausted:
            errors.append(
                "Claim verification skipped LLM calls because Groq daily quota was exhausted."
            )
            for claim in claims_to_verify:
                new_results[claim.claim_id] = VerificationResult(
                    claim_id=claim.claim_id,
                    claim_text=claim.claim_text,
                    status="INSUFFICIENT_EVIDENCE",
                    explanation="Skipped verification because Groq daily quota was exhausted. No judgment was fabricated.",
                    supporting_evidence_ids=[],
                    contradicting_evidence_ids=[],
                    confidence_estimate=0.0,
                ).model_dump()
        else:
            try:
                verified_batch = verify_all_claims(claims_to_verify, evidence)
                for res in verified_batch:
                    new_results[res.claim_id] = res.model_dump()
            except QuotaExhaustedError as exc:
                quota_exhausted = True
                errors.append(f"Claim verification stopped: {exc}")
                for claim in claims_to_verify:
                    if claim.claim_id not in new_results:
                        new_results[claim.claim_id] = VerificationResult(
                            claim_id=claim.claim_id,
                            claim_text=claim.claim_text,
                            status="INSUFFICIENT_EVIDENCE",
                            explanation=f"Verification stopped: {exc}",
                            supporting_evidence_ids=[],
                            contradicting_evidence_ids=[],
                            confidence_estimate=0.0,
                        ).model_dump()

    ordered_results = [
        preserved_results.get(c.claim_id) or new_results[c.claim_id]
        for c in claims
        if c.claim_id in preserved_results or c.claim_id in new_results
    ]
    return {
        "verification_results": ordered_results,
        "errors": errors,
        "quota_exhausted": quota_exhausted,
        "current_stage": "Claim Verification",
        "stage_history": _append_stage(state, "Claim Verification"),
        "stage_timings": _append_timing(state, "Claim Verification", t0),
    }


def score_sources_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 9: Compute transparent 0–100 reliability scores for all retrieved sources."""
    t0 = time.monotonic()
    docs = [CleanedDocument.model_validate(d) for d in state.get("extracted_documents", [])]
    _report_progress(
        config,
        "Source Reliability Scoring",
        f"Scoring transparency signals for {len(docs)} source(s)...",
    )

    scores = score_all_sources(docs)
    return {
        "reliability_scores": [s.model_dump() for s in scores],
        "current_stage": "Source Reliability Scoring",
        "stage_history": _append_stage(state, "Source Reliability Scoring"),
        "stage_timings": _append_timing(state, "Source Reliability Scoring", t0),
    }


def generate_report_node(state: ResearchState, config: RunnableConfig | None = None) -> dict[str, Any]:
    """Stage 10: Generate the final structured Markdown research report with citations."""
    t0 = time.monotonic()
    _report_progress(config, "Report Generation", "Assembling final cited Markdown report...")
    try:
        report_md = generate_markdown_report(dict(state))
        status = "completed"
        errors = list(state.get("errors", []))
    except Exception as exc:
        logger.exception("Report generation failed: %s", type(exc).__name__)
        report_md = (
            f"# Research Report\n\n> {state.get('research_question', '')}\n\n"
            "Report generation encountered an unexpected error. "
            "Raw claims and sources remain available in the session state."
        )
        status = "failed"
        errors = [*state.get("errors", []), f"Report generation failed: {type(exc).__name__}"]

    return {
        "final_report": report_md,
        "status": status,
        "errors": errors,
        "current_stage": "Completed" if status == "completed" else "Failed",
        "stage_history": _append_stage(state, "Report Generation"),
        "stage_timings": _append_timing(state, "Report Generation", t0),
    }

"""Shared LangGraph research state definition.

Why this file exists:
LangGraph nodes communicate by reading and returning updates to a single shared
state dictionary. Storing JSON-serializable dicts (validated by Pydantic inside
each module) makes state easy to inspect, test, display in Streamlit, and save
to data/research_history/.
"""

from __future__ import annotations

from typing import Any, TypedDict


class ResearchState(TypedDict, total=False):
    """State carried across every stage of the autonomous research workflow."""

    # Input & limits
    research_question: str
    max_search_queries: int
    max_search_results: int
    max_pages_to_fetch: int
    max_claims_per_doc: int
    max_total_claims: int
    max_retries: int
    retry_count: int

    # Question analysis & search
    research_objective: str
    subtopics: list[str]
    search_queries: list[str]
    evidence_queries: list[str]
    search_results: list[dict[str, Any]]

    # Extracted & cleaned documents
    extracted_documents: list[dict[str, Any]]
    failed_urls: list[dict[str, str]]

    # Claims, evidence, verification, reliability
    claims: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    verification_results: list[dict[str, Any]]
    reliability_scores: list[dict[str, Any]]

    # Output & observability
    final_report: str
    stage_history: list[str]
    stage_timings: list[dict[str, Any]]
    current_stage: str
    errors: list[str]
    quota_exhausted: bool
    status: str


def build_initial_state(
    research_question: str,
    *,
    max_search_queries: int = 5,
    max_search_results: int = 8,
    max_pages_to_fetch: int = 5,
    max_claims_per_doc: int = 3,
    max_total_claims: int = 8,
    max_retries: int = 1,
) -> ResearchState:
    """Create a clean starting state for a new research run."""
    return ResearchState(
        research_question=research_question.strip(),
        max_search_queries=max(1, max_search_queries),
        max_search_results=max(1, max_search_results),
        max_pages_to_fetch=max(1, max_pages_to_fetch),
        max_claims_per_doc=max(1, max_claims_per_doc),
        max_total_claims=max(1, max_total_claims),
        max_retries=max(0, max_retries),
        retry_count=0,
        research_objective="",
        subtopics=[],
        search_queries=[],
        evidence_queries=[],
        search_results=[],
        extracted_documents=[],
        failed_urls=[],
        claims=[],
        evidence=[],
        verification_results=[],
        reliability_scores=[],
        final_report="",
        stage_history=[],
        stage_timings=[],
        current_stage="Initialized",
        errors=[],
        quota_exhausted=False,
        status="running",
    )

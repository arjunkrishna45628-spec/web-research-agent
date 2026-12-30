"""LangGraph workflow assembly for the Autonomous Web Research Agent.

Why LangGraph is used:
Research is not a single prompt — it is a stateful multi-step pipeline with a
feedback loop. LangGraph lets us wire each step cleanly and add a bounded
conditional retry when claims still lack sufficient evidence.
"""

from __future__ import annotations

from typing import Callable, Literal

from langgraph.graph import END, START, StateGraph

from agent.nodes import (
    analyze_question_node,
    extract_claims_node,
    extract_content_node,
    generate_queries_node,
    generate_report_node,
    retrieve_evidence_node,
    score_sources_node,
    verify_claims_node,
    web_search_node,
)
from agent.state import ResearchState, build_initial_state


def should_retry_evidence(state: ResearchState) -> Literal["retry_evidence", "score_sources"]:
    """Route back for another evidence search if claims remain unresolved.

    Always bounded by max_retries to guarantee termination.
    """
    retry_count = int(state.get("retry_count", 0))
    max_retries = int(state.get("max_retries", 1))
    verifications = state.get("verification_results", [])
    if state.get("quota_exhausted") or not verifications or retry_count >= max_retries:
        return "score_sources"

    has_unresolved = any(
        v.get("status") == "INSUFFICIENT_EVIDENCE" for v in verifications
    )
    if has_unresolved:
        return "retry_evidence"
    return "score_sources"


def build_research_graph():
    """Compile and return the LangGraph StateGraph for autonomous research."""
    workflow = StateGraph(ResearchState)

    workflow.add_node("analyze_question", analyze_question_node)
    workflow.add_node("generate_queries", generate_queries_node)
    workflow.add_node("web_search", web_search_node)
    workflow.add_node("extract_content", extract_content_node)
    workflow.add_node("extract_claims", extract_claims_node)
    workflow.add_node("retrieve_evidence", retrieve_evidence_node)
    workflow.add_node("verify_claims", verify_claims_node)
    workflow.add_node("score_sources", score_sources_node)
    workflow.add_node("generate_report", generate_report_node)

    workflow.add_edge(START, "analyze_question")
    workflow.add_edge("analyze_question", "generate_queries")
    workflow.add_edge("generate_queries", "web_search")
    workflow.add_edge("web_search", "extract_content")
    workflow.add_edge("extract_content", "extract_claims")
    workflow.add_edge("extract_claims", "retrieve_evidence")
    workflow.add_edge("retrieve_evidence", "verify_claims")

    # Bounded conditional retry loop for claims lacking sufficient evidence.
    workflow.add_conditional_edges(
        "verify_claims",
        should_retry_evidence,
        {
            "retry_evidence": "retrieve_evidence",
            "score_sources": "score_sources",
        },
    )

    workflow.add_edge("score_sources", "generate_report")
    workflow.add_edge("generate_report", END)

    return workflow.compile()


def run_research(
    research_question: str,
    *,
    max_search_queries: int = 5,
    max_search_results: int = 8,
    max_pages_to_fetch: int = 5,
    max_claims_per_doc: int = 3,
    max_total_claims: int = 8,
    max_retries: int = 1,
    progress_callback: Callable[[str, str], None] | None = None,
) -> ResearchState:
    """Execute the full research workflow for one user question."""
    graph = build_research_graph()
    initial_state = build_initial_state(
        research_question,
        max_search_queries=max_search_queries,
        max_search_results=max_search_results,
        max_pages_to_fetch=max_pages_to_fetch,
        max_claims_per_doc=max_claims_per_doc,
        max_total_claims=max_total_claims,
        max_retries=max_retries,
    )
    config = {"configurable": {"progress_callback": progress_callback}} if progress_callback else None
    return graph.invoke(initial_state, config=config)

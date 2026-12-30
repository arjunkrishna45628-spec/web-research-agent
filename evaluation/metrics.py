"""Evaluation metrics for measuring Autonomous Research Agent quality.

Why this module exists:
We should measure research quality objectively rather than trusting the LLM's
own opinion of its output. All four metrics compare system outputs against
manually reviewed ground-truth labels:

- Claim Precision: valid extracted claims / total evaluated extracted claims
- Citation Correctness: genuinely supporting citations / total evaluated citations
- Source Coverage: relevant reference sources retrieved / total reference sources
- Task Completion Rate: completed research runs / total attempted runs
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from research.search import extract_domain


class ClaimLabel(BaseModel):
    """Human-reviewed validity label for one extracted claim."""

    claim_id: str
    is_valid_factual_claim: bool
    notes: str = ""


class CitationLabel(BaseModel):
    """Human-reviewed label indicating whether a cited passage supports its claim."""

    claim_id: str
    evidence_id: str
    genuinely_supports: bool
    notes: str = ""


class EvaluationSummary(BaseModel):
    """Aggregated benchmark metrics (0.0 to 1.0)."""

    claim_precision: float = Field(ge=0.0, le=1.0)
    citation_correctness: float = Field(ge=0.0, le=1.0)
    source_coverage: float = Field(ge=0.0, le=1.0)
    task_completion_rate: float = Field(ge=0.0, le=1.0)
    evaluated_claims: int
    evaluated_citations: int
    reference_sources: int
    attempted_tasks: int


def compute_claim_precision(labels: list[ClaimLabel]) -> float:
    """Valid extracted factual claims divided by total evaluated claims."""
    if not labels:
        return 0.0
    valid = sum(1 for item in labels if item.is_valid_factual_claim)
    return round(valid / len(labels), 4)


def compute_citation_correctness(labels: list[CitationLabel]) -> float:
    """Citations that genuinely support their claim divided by total evaluated."""
    if not labels:
        return 0.0
    correct = sum(1 for item in labels if item.genuinely_supports)
    return round(correct / len(labels), 4)


def compute_source_coverage(
    retrieved_urls: list[str],
    reference_domains_or_urls: list[str],
) -> float:
    """Fraction of manually selected reference sources retrieved by the agent.

    Matches either exact normalized domain suffix (e.g. 'who.int') or substring URL match.
    """
    if not reference_domains_or_urls:
        return 0.0

    retrieved_domains = {extract_domain(u) for u in retrieved_urls if u}
    retrieved_lower = {u.lower() for u in retrieved_urls if u}

    matched = 0
    for ref in reference_domains_or_urls:
        ref_clean = ref.strip().lower()
        if not ref_clean:
            continue
        if ref_clean in retrieved_lower:
            matched += 1
            continue
        # Match exact domain or subdomain (e.g., iris.who.int matches who.int).
        if any(
            dom == ref_clean or dom.endswith(f".{ref_clean}")
            for dom in retrieved_domains
            if dom
        ):
            matched += 1

    return round(matched / len(reference_domains_or_urls), 4)


def compute_task_completion_rate(task_statuses: list[str]) -> float:
    """Completed research tasks divided by total attempted research tasks."""
    if not task_statuses:
        return 0.0
    completed = sum(1 for status in task_statuses if status == "completed")
    return round(completed / len(task_statuses), 4)


def summarize_evaluation(
    claim_labels: list[ClaimLabel],
    citation_labels: list[CitationLabel],
    retrieved_urls: list[str],
    reference_sources: list[str],
    task_statuses: list[str],
) -> EvaluationSummary:
    """Compute all four research quality metrics into a single report object."""
    return EvaluationSummary(
        claim_precision=compute_claim_precision(claim_labels),
        citation_correctness=compute_citation_correctness(citation_labels),
        source_coverage=compute_source_coverage(retrieved_urls, reference_sources),
        task_completion_rate=compute_task_completion_rate(task_statuses),
        evaluated_claims=len(claim_labels),
        evaluated_citations=len(citation_labels),
        reference_sources=len(reference_sources),
        attempted_tasks=len(task_statuses),
    )

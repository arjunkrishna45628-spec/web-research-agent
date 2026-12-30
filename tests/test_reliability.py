"""Unit tests for verification/reliability.py and evaluation/ metrics & benchmark."""

from __future__ import annotations

from datetime import datetime, timezone

from evaluation.metrics import (
    CitationLabel,
    ClaimLabel,
    compute_citation_correctness,
    compute_claim_precision,
    compute_source_coverage,
    compute_task_completion_rate,
    summarize_evaluation,
)
from evaluation.test_cases import BENCHMARK_CASES
from research.cleaner import CleanedDocument
from verification.reliability import ReliabilityWeights, score_source_reliability


def test_reliability_does_not_reward_edu_domain_without_transparency():
    ref_time = datetime(2026, 12, 30, tzinfo=timezone.utc)
    bare_edu = CleanedDocument(
        url="https://example.edu/note",
        title="Bare EDU",
        source_domain="example.edu",
        cleaned_text="Short text without details.",
        word_count=4,
        is_empty=True,
        publisher="example.edu",
    )
    transparent_com = CleanedDocument(
        url="https://journal.example.com/study",
        title="Transparent Study",
        source_domain="journal.example.com",
        cleaned_text=(
            "A peer-reviewed 2026 clinical trial study evaluated 450 patients and reported "
            "a 12% accuracy improvement across datasets. " * 20
        ),
        word_count=340,
        author="Dr. Elena Gomez",
        publisher="Example Medical Press",
        published_date="2026-06-10",
        citation_count=12,
        has_editorial_signals=True,
        editorial_notes=["Mentions 'peer-reviewed'", "Mentions 'editorial policy'"],
    )

    s_edu = score_source_reliability(bare_edu, reference_time=ref_time)
    s_com = score_source_reliability(transparent_com, reference_time=ref_time)
    assert s_com.total_score > s_edu.total_score + 50
    assert s_edu.total_score < 40
    assert s_com.total_score >= 80
    assert "does not guarantee" in s_com.disclaimer.lower()


def test_reliability_custom_weights_normalize_to_100():
    doc = CleanedDocument(
        url="https://site.org/report",
        title="Report",
        source_domain="site.org",
        cleaned_text="Substantial study data with citations from 2026. " * 30,
        word_count=210,
        author="Alex Rivera",
        publisher="Site Org Publishing",
        published_date="2026-10-01",
        citation_count=15,
        has_editorial_signals=True,
        editorial_notes=["Mentions 'fact-check'", "Mentions 'corrections policy'"],
    )
    weights = ReliabilityWeights(
        author_transparency=50,
        publisher_transparency=25,
        references_and_citations=25,
        evidence_quality=0,
        freshness=0,
        editorial_transparency=0,
    )
    score = score_source_reliability(doc, weights=weights, reference_time=datetime(2026, 12, 30, tzinfo=timezone.utc))
    assert 0.0 <= score.total_score <= 100.0
    assert score.total_score >= 90.0


def test_evaluation_metrics_calculations():
    claim_labels = [
        ClaimLabel(claim_id="CLM-001", is_valid_factual_claim=True),
        ClaimLabel(claim_id="CLM-002", is_valid_factual_claim=True),
        ClaimLabel(claim_id="CLM-003", is_valid_factual_claim=False),
        ClaimLabel(claim_id="CLM-004", is_valid_factual_claim=True),
    ]
    citation_labels = [
        CitationLabel(claim_id="CLM-001", evidence_id="EVD-001", genuinely_supports=True),
        CitationLabel(claim_id="CLM-002", evidence_id="EVD-002", genuinely_supports=False),
    ]
    assert compute_claim_precision(claim_labels) == 0.75
    assert compute_citation_correctness(citation_labels) == 0.5
    assert compute_source_coverage(["https://iris.who.int/abc", "https://example.org/x"], ["who.int", "nih.gov"]) == 0.5
    assert compute_task_completion_rate(["completed", "completed", "failed", "completed"]) == 0.75

    summary = summarize_evaluation(
        claim_labels,
        citation_labels,
        ["https://who.int/page"],
        ["who.int", "nih.gov"],
        ["completed", "failed"],
    )
    assert summary.evaluated_claims == 4
    assert summary.source_coverage == 0.5
    assert summary.task_completion_rate == 0.5


def test_benchmark_has_25_valid_cases():
    assert 20 <= len(BENCHMARK_CASES) <= 30
    ids = {c.case_id for c in BENCHMARK_CASES}
    assert len(ids) == len(BENCHMARK_CASES)
    for case in BENCHMARK_CASES:
        assert case.question.strip()
        assert case.reference_sources
        assert case.reference_claims

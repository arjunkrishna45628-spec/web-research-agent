"""Transparent, configurable source reliability scoring module.

Why this module exists:
Research reports should explain *how transparent* each source is without
relying on lazy rules like "all .org or .edu sites are trustworthy."

Critical distinction:
A high reliability score means the source shows strong transparency signals
(identifiable author, publisher, citations, freshness, editorial context).
It does NOT guarantee that an individual claim inside that page is true —
even reputable publications can publish mistakes.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from pydantic import BaseModel, Field

from research.cleaner import CleanedDocument


class ReliabilityWeights(BaseModel):
    """Configurable maximum points for each transparency criterion."""

    author_transparency: float = Field(default=20.0, ge=0.0)
    publisher_transparency: float = Field(default=20.0, ge=0.0)
    references_and_citations: float = Field(default=20.0, ge=0.0)
    evidence_quality: float = Field(default=20.0, ge=0.0)
    freshness: float = Field(default=10.0, ge=0.0)
    editorial_transparency: float = Field(default=10.0, ge=0.0)

    def total_weight(self) -> float:
        return (
            self.author_transparency
            + self.publisher_transparency
            + self.references_and_citations
            + self.evidence_quality
            + self.freshness
            + self.editorial_transparency
        )


class CriterionScore(BaseModel):
    """Score and human-readable explanation for one reliability criterion."""

    criterion: str
    score: float
    max_score: float
    explanation: str


class SourceReliabilityScore(BaseModel):
    """Transparent 0–100 reliability assessment for one retrieved webpage."""

    url: str
    title: str
    source_domain: str
    total_score: float = Field(ge=0.0, le=100.0)
    rating_band: str
    criteria: list[CriterionScore]
    disclaimer: str = (
        "Source reliability measures transparency signals only; "
        "it does not guarantee that an individual claim is true."
    )


GENERIC_AUTHOR_TERMS = {
    "admin",
    "administrator",
    "editor",
    "staff",
    "unknown",
    "author",
    "editorial",
    "newsroom",
    "team",
}

STUDY_SIGNAL_PATTERN = re.compile(
    r"\b(study|studies|journal|peer[- ]reviewed|clinical trial|dataset|survey|"
    r"meta[- ]analysis|report|statistics|percent|%|\d{4})\b",
    re.IGNORECASE,
)


def _parse_publication_year(date_text: str) -> tuple[datetime | None, str]:
    """Best-effort parse of a publication date string without inventing dates."""
    if not date_text or not date_text.strip():
        return None, ""
    raw = date_text.strip()

    # Try ISO format first (e.g. 2026-05-14T10:20:00Z).
    iso_candidate = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt, dt.strftime("%Y-%m-%d")
    except ValueError:
        pass

    # Fallback: extract a 4-digit year between 1990 and 2035.
    match = re.search(r"\b(199\d|20[0-2]\d|203[0-5])\b", raw)
    if match:
        year = int(match.group(1))
        return datetime(year, 7, 1, tzinfo=timezone.utc), str(year)

    return None, ""


def _score_author(doc: CleanedDocument, max_pts: float) -> CriterionScore:
    author = doc.author.strip()
    if not author:
        return CriterionScore(
            criterion="Author transparency",
            score=0.0,
            max_score=max_pts,
            explanation="No named author or contributor metadata found.",
        )

    lowered = author.lower()
    if lowered in GENERIC_AUTHOR_TERMS or lowered == doc.source_domain:
        pts = round(max_pts * 0.4, 1)
        return CriterionScore(
            criterion="Author transparency",
            score=pts,
            max_score=max_pts,
            explanation=f"Generic attribution ('{author}') rather than an identifiable individual.",
        )

    if "contributor" in lowered or "editorial" in lowered or "staff" in lowered:
        pts = round(max_pts * 0.65, 1)
        return CriterionScore(
            criterion="Author transparency",
            score=pts,
            max_score=max_pts,
            explanation=f"Collective attribution present ('{author}').",
        )

    return CriterionScore(
        criterion="Author transparency",
        score=round(max_pts, 1),
        max_score=max_pts,
        explanation=f"Named author identified: '{author}'.",
    )


def _score_publisher(doc: CleanedDocument, max_pts: float) -> CriterionScore:
    publisher = doc.publisher.strip()
    if not publisher:
        return CriterionScore(
            criterion="Publisher transparency",
            score=round(max_pts * 0.2, 1),
            max_score=max_pts,
            explanation="No explicit publisher name detected beyond the URL.",
        )

    if publisher.lower() == doc.source_domain.lower():
        pts = round(max_pts * 0.55, 1)
        return CriterionScore(
            criterion="Publisher transparency",
            score=pts,
            max_score=max_pts,
            explanation=(
                f"Publisher fell back to domain name ('{doc.source_domain}') "
                "with no separate structured publisher metadata."
            ),
        )

    return CriterionScore(
        criterion="Publisher transparency",
        score=round(max_pts * 0.9, 1),
        max_score=max_pts,
        explanation=f"Explicit publisher metadata found: '{publisher}' ({doc.source_domain}).",
    )


def _score_references(doc: CleanedDocument, max_pts: float) -> CriterionScore:
    count = doc.citation_count
    if count == 0:
        return CriterionScore(
            criterion="References and citations",
            score=0.0,
            max_score=max_pts,
            explanation="No external reference links detected in the main article body.",
        )
    if count <= 2:
        pts = round(max_pts * 0.4, 1)
        note = f"{count} external reference link(s) found inside the article."
    elif count <= 5:
        pts = round(max_pts * 0.65, 1)
        note = f"{count} external reference links found inside the article."
    elif count <= 10:
        pts = round(max_pts * 0.85, 1)
        note = f"{count} external reference links found, supporting traceability."
    else:
        pts = round(max_pts, 1)
        note = f"{count} external reference links detected in the article body."

    return CriterionScore(
        criterion="References and citations",
        score=pts,
        max_score=max_pts,
        explanation=note,
    )


def _score_evidence_quality(doc: CleanedDocument, max_pts: float) -> CriterionScore:
    if doc.is_empty or doc.word_count == 0:
        return CriterionScore(
            criterion="Evidence quality",
            score=0.0,
            max_score=max_pts,
            explanation="Page contained little or no extractable substantive text.",
        )

    ratio = 0.0
    notes: list[str] = []

    if doc.word_count >= 700:
        ratio += 0.45
        notes.append(f"substantial length ({doc.word_count} words)")
    elif doc.word_count >= 300:
        ratio += 0.30
        notes.append(f"moderate length ({doc.word_count} words)")
    else:
        ratio += 0.15
        notes.append(f"brief content ({doc.word_count} words)")

    signal_matches = len(STUDY_SIGNAL_PATTERN.findall(doc.cleaned_text[:8000]))
    if signal_matches >= 8:
        ratio += 0.35
        notes.append("frequent data/study references")
    elif signal_matches >= 3:
        ratio += 0.22
        notes.append("some data/date references")
    else:
        notes.append("few explicit data or study cues")

    if doc.citation_count >= 3:
        ratio += 0.20
    elif doc.citation_count >= 1:
        ratio += 0.10

    if doc.has_paywall_hint:
        ratio = max(0.0, ratio - 0.25)
        notes.append("possible paywall truncation detected")

    ratio = min(1.0, ratio)
    return CriterionScore(
        criterion="Evidence quality",
        score=round(max_pts * ratio, 1),
        max_score=max_pts,
        explanation="Based on " + ", ".join(notes) + ".",
    )


def _score_freshness(
    doc: CleanedDocument,
    max_pts: float,
    now: datetime,
) -> CriterionScore:
    parsed_dt, label = _parse_publication_year(doc.published_date)
    if parsed_dt is None:
        return CriterionScore(
            criterion="Publication date and freshness",
            score=round(max_pts * 0.2, 1),
            max_score=max_pts,
            explanation="No publication or update date found in page metadata.",
        )

    age_years = max(0.0, (now - parsed_dt).days / 365.25)
    if age_years <= 1.0:
        ratio = 1.0
        desc = f"Published/updated recently ({label}, ~{age_years:.1f} years ago)."
    elif age_years <= 2.5:
        ratio = 0.8
        desc = f"Published/updated fairly recently ({label}, ~{age_years:.1f} years ago)."
    elif age_years <= 5.0:
        ratio = 0.55
        desc = f"Moderately dated ({label}, ~{age_years:.1f} years ago)."
    else:
        ratio = 0.3
        desc = f"Older publication ({label}, ~{age_years:.1f} years ago); check for newer updates."

    return CriterionScore(
        criterion="Publication date and freshness",
        score=round(max_pts * ratio, 1),
        max_score=max_pts,
        explanation=desc,
    )


def _score_editorial(doc: CleanedDocument, max_pts: float) -> CriterionScore:
    if doc.has_editorial_signals and doc.editorial_notes:
        count = len(doc.editorial_notes)
        ratio = 0.9 if count >= 2 else 0.7
        summary = "; ".join(doc.editorial_notes[:3])
        return CriterionScore(
            criterion="Editorial transparency",
            score=round(max_pts * ratio, 1),
            max_score=max_pts,
            explanation=f"Observable review/editorial signals: {summary}.",
        )

    return CriterionScore(
        criterion="Editorial transparency",
        score=round(max_pts * 0.2, 1),
        max_score=max_pts,
        explanation=(
            "No explicit peer-review, fact-check, or editorial policy cues "
            "detected on the page (does not rule them out site-wide)."
        ),
    )


def _rating_band(score: float) -> str:
    if score >= 80:
        return "High Transparency"
    if score >= 60:
        return "Moderate Transparency"
    if score >= 40:
        return "Limited Transparency"
    return "Low Transparency"


def score_source_reliability(
    document: CleanedDocument,
    *,
    weights: ReliabilityWeights | None = None,
    reference_time: datetime | None = None,
) -> SourceReliabilityScore:
    """Compute a transparent 0–100 reliability score for one cleaned source."""
    w = weights or ReliabilityWeights()
    now = reference_time or datetime.now(timezone.utc)

    criteria = [
        _score_author(document, w.author_transparency),
        _score_publisher(document, w.publisher_transparency),
        _score_references(document, w.references_and_citations),
        _score_evidence_quality(document, w.evidence_quality),
        _score_freshness(document, w.freshness, now),
        _score_editorial(document, w.editorial_transparency),
    ]

    total_weight = w.total_weight()
    raw_sum = sum(c.score for c in criteria)
    normalized_score = (raw_sum / total_weight) * 100.0 if total_weight > 0 else 0.0
    total = round(max(0.0, min(100.0, normalized_score)), 1)

    return SourceReliabilityScore(
        url=document.url,
        title=document.title,
        source_domain=document.source_domain,
        total_score=total,
        rating_band=_rating_band(total),
        criteria=criteria,
    )


def score_all_sources(
    documents: list[CleanedDocument],
    *,
    weights: ReliabilityWeights | None = None,
) -> list[SourceReliabilityScore]:
    """Score every unique cleaned source and sort from highest to lowest score."""
    seen_urls: set[str] = set()
    scores: list[SourceReliabilityScore] = []
    for doc in documents:
        if doc.url in seen_urls:
            continue
        seen_urls.add(doc.url)
        scores.append(score_source_reliability(doc, weights=weights))
    scores.sort(key=lambda s: s.total_score, reverse=True)
    return scores

"""Markdown research report generator with traceable citations.

Why this module exists:
All extracted claims, evidence passages, verification verdicts, and reliability
scores are combined here into a structured, human-readable Markdown report.
Every citation links ONLY to a real retrieved URL, and verified claims are
always separated clearly from partially supported, contradicted, or unresolved
claims.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from agent.llm import LLMError, generate_structured, get_fast_model
from research.search import normalize_url
from verification.claims import Claim
from verification.evidence import EvidenceRecord
from verification.reliability import SourceReliabilityScore
from verification.verifier import CONFIDENCE_DISCLAIMER, VerificationResult

logger = logging.getLogger(__name__)


class _NarrativeSummary(BaseModel):
    executive_summary: str = Field(
        description="Concise 1-2 paragraph overview grounded ONLY in verified results."
    )
    key_findings: list[str] = Field(
        default_factory=list,
        description="3-6 concise bullet findings referencing [claim IDs] or [ref numbers].",
    )
    conclusion: str = Field(
        description="Balanced conclusion acknowledging both verified findings and remaining uncertainty."
    )


REPORT_SYSTEM_PROMPT = """You are writing the executive summary, key findings, and conclusion of an evidence-based research report.

Strict rules:
1. Rely ONLY on the verified claims, verification statuses, and evidence summaries provided.
2. NEVER invent facts, citations, author names, dates, or URLs.
3. Explicitly distinguish SUPPORTED findings from PARTIALLY_SUPPORTED, CONTRADICTED, and INSUFFICIENT_EVIDENCE claims.
4. Do NOT state contradicted or unverified claims as established facts.
5. Reference claim IDs (e.g., CLM-001) and source citation numbers (e.g., [1]) accurately when provided.
6. Write clearly and objectively for a general reader.
"""


def _build_reference_index(
    documents: list[dict[str, Any]],
    claims: list[Claim],
    evidence: list[EvidenceRecord],
    reliability_scores: list[SourceReliabilityScore],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Create a numbered reference list from REAL retrieved sources only."""
    meta_by_norm: dict[str, dict[str, Any]] = {}
    score_by_norm: dict[str, float] = {
        normalize_url(s.url): s.total_score for s in reliability_scores
    }

    for doc in documents:
        norm = normalize_url(doc.get("url", ""))
        if not norm:
            continue
        meta_by_norm[norm] = {
            "url": doc.get("url", ""),
            "title": doc.get("title") or doc.get("source_domain") or doc.get("url", ""),
            "domain": doc.get("source_domain", ""),
            "author": doc.get("author", ""),
            "publisher": doc.get("publisher", ""),
            "published_date": doc.get("published_date", ""),
            "fetched_at": doc.get("fetched_at", ""),
            "reliability_score": score_by_norm.get(norm),
        }

    # Ensure URLs referenced by claims/evidence appear even if filtered earlier.
    for url, title in [(c.source_url, c.source_title) for c in claims] + [
        (e.source_url, e.source_title) for e in evidence
    ]:
        norm = normalize_url(url)
        if norm and norm not in meta_by_norm:
            meta_by_norm[norm] = {
                "url": url,
                "title": title or url,
                "domain": "",
                "author": "",
                "publisher": "",
                "published_date": "",
                "fetched_at": "",
                "reliability_score": score_by_norm.get(norm),
            }

    refs: list[dict[str, Any]] = []
    url_to_num: dict[str, int] = {}
    for idx, (norm, info) in enumerate(meta_by_norm.items(), start=1):
        entry = {"number": idx, **info}
        refs.append(entry)
        url_to_num[norm] = idx

    return refs, url_to_num


def _fallback_narrative(
    question: str,
    verifications: list[VerificationResult],
) -> _NarrativeSummary:
    """Deterministic non-fabricated summary when LLM synthesis is unavailable."""
    counts: dict[str, int] = {
        "SUPPORTED": 0,
        "CONTRADICTED": 0,
        "PARTIALLY_SUPPORTED": 0,
        "INSUFFICIENT_EVIDENCE": 0,
    }
    for vr in verifications:
        counts[vr.status] = counts.get(vr.status, 0) + 1

    total = len(verifications)
    summary = (
        f"Automated research for '{question}' evaluated {total} extracted factual claim(s): "
        f"{counts['SUPPORTED']} supported, {counts['PARTIALLY_SUPPORTED']} partially supported, "
        f"{counts['CONTRADICTED']} contradicted, and {counts['INSUFFICIENT_EVIDENCE']} "
        "with insufficient evidence."
    )
    findings = [
        f"[{vr.claim_id}] ({vr.status}) {vr.claim_text}"
        for vr in verifications[:6]
    ]
    if not findings:
        findings = ["No verifiable factual claims were extracted from the retrieved pages."]
    conclusion = (
        "Findings above reflect only retrieved and inspected webpages. "
        "Claims marked INSUFFICIENT_EVIDENCE or PARTIALLY_SUPPORTED require additional "
        "primary-source investigation before being relied upon."
    )
    return _NarrativeSummary(
        executive_summary=summary,
        key_findings=findings,
        conclusion=conclusion,
    )


def _generate_narrative(
    question: str,
    objective: str,
    verifications: list[VerificationResult],
    claims_by_id: dict[str, Claim],
    url_to_num: dict[str, int],
    *,
    llm_callable: Callable[..., _NarrativeSummary] | None = None,
    skip_llm: bool = False,
) -> _NarrativeSummary:
    if not verifications or skip_llm:
        return _fallback_narrative(question, verifications)

    digest_lines = []
    for vr in verifications:
        claim = claims_by_id.get(vr.claim_id)
        ref_num = url_to_num.get(normalize_url(claim.source_url), 0) if claim else 0
        ref_label = f"[{ref_num}]" if ref_num else ""
        digest_lines.append(
            f"- {vr.claim_id} {ref_label} | {vr.status} | "
            f"{vr.claim_text} | {vr.explanation[:220]}"
        )

    user_prompt = (
        f"Research question: {question}\n"
        f"Objective: {objective or question}\n\n"
        "Verified claims summary:\n"
        + "\n".join(digest_lines)
    )
    try:
        if llm_callable is not None:
            return llm_callable(REPORT_SYSTEM_PROMPT, user_prompt, _NarrativeSummary)
        return generate_structured(
            REPORT_SYSTEM_PROMPT,
            user_prompt,
            _NarrativeSummary,
            temperature=0.2,
            max_tokens=900,
            model=get_fast_model(),
        )
    except LLMError as exc:
        logger.warning("Report narrative LLM call failed; using factual fallback: %s", exc)
        return _fallback_narrative(question, verifications)


def _status_badge(status: str) -> str:
    badges = {
        "SUPPORTED": "SUPPORTED",
        "PARTIALLY_SUPPORTED": "PARTIALLY_SUPPORTED",
        "CONTRADICTED": "CONTRADICTED",
        "INSUFFICIENT_EVIDENCE": "INSUFFICIENT_EVIDENCE",
    }
    return badges.get(status, status)


def generate_markdown_report(
    state: dict[str, Any],
    *,
    llm_callable: Callable[..., _NarrativeSummary] | None = None,
) -> str:
    """Build the complete 12-section Markdown research report from workflow state."""
    question = state.get("research_question", "").strip()
    objective = state.get("research_objective", "").strip()
    subtopics = state.get("subtopics", [])
    search_queries = state.get("search_queries", [])
    evidence_queries = state.get("evidence_queries", [])
    documents = state.get("extracted_documents", [])
    failed_urls = state.get("failed_urls", [])
    errors = state.get("errors", [])
    retry_count = int(state.get("retry_count", 0))

    claims = [Claim.model_validate(c) for c in state.get("claims", [])]
    evidence = [EvidenceRecord.model_validate(e) for e in state.get("evidence", [])]
    verifications = [
        VerificationResult.model_validate(v) for v in state.get("verification_results", [])
    ]
    reliability_scores = [
        SourceReliabilityScore.model_validate(r) for r in state.get("reliability_scores", [])
    ]

    claims_by_id = {c.claim_id: c for c in claims}
    evidence_by_id = {e.evidence_id: e for e in evidence}
    verify_by_claim = {v.claim_id: v for v in verifications}

    refs, url_to_num = _build_reference_index(documents, claims, evidence, reliability_scores)
    narrative = _generate_narrative(
        question,
        objective,
        verifications,
        claims_by_id,
        url_to_num,
        llm_callable=llm_callable,
        skip_llm=bool(state.get("quota_exhausted")),
    )

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    status_counts = {
        "SUPPORTED": sum(1 for v in verifications if v.status == "SUPPORTED"),
        "PARTIALLY_SUPPORTED": sum(1 for v in verifications if v.status == "PARTIALLY_SUPPORTED"),
        "CONTRADICTED": sum(1 for v in verifications if v.status == "CONTRADICTED"),
        "INSUFFICIENT_EVIDENCE": sum(1 for v in verifications if v.status == "INSUFFICIENT_EVIDENCE"),
    }

    lines: list[str] = []
    lines.append("# Autonomous Web Research Report")
    lines.append("")
    lines.append(f"*Generated: {generated_at}*")
    lines.append("")

    # 1. Research Question
    lines.append("## 1. Research Question")
    lines.append("")
    lines.append(f"> {question}")
    lines.append("")
    if objective:
        lines.append(f"**Objective:** {objective}")
        lines.append("")
    if subtopics:
        lines.append("**Subtopics investigated:** " + ", ".join(subtopics))
        lines.append("")

    # 2. Executive Summary
    lines.append("## 2. Executive Summary")
    lines.append("")
    lines.append(narrative.executive_summary.strip())
    lines.append("")
    lines.append(
        f"**Verification Snapshot:** "
        f"`SUPPORTED`: {status_counts['SUPPORTED']} | "
        f"`PARTIALLY_SUPPORTED`: {status_counts['PARTIALLY_SUPPORTED']} | "
        f"`CONTRADICTED`: {status_counts['CONTRADICTED']} | "
        f"`INSUFFICIENT_EVIDENCE`: {status_counts['INSUFFICIENT_EVIDENCE']}"
    )
    lines.append("")

    # 3. Research Methodology
    lines.append("## 3. Research Methodology")
    lines.append("")
    lines.append(
        "This report was produced using a modular LangGraph pipeline: question analysis, "
        "diverse query generation, DuckDuckGo web search, headless Chromium page fetching "
        "(Playwright with URL/SSRF safety guards and `robots.txt` checks), BeautifulSoup HTML "
        "extraction, content cleaning, atomic factual claim extraction, independent evidence "
        f"retrieval ({retry_count} retry round(s)), meaning-based claim verification, and "
        "transparent source reliability scoring."
    )
    lines.append("")
    if search_queries:
        lines.append("**Initial search queries:**")
        for q in search_queries:
            lines.append(f"- {q}")
        lines.append("")
    if evidence_queries:
        lines.append("**Claim-level evidence queries:**")
        for q in evidence_queries:
            lines.append(f"- {q}")
        lines.append("")

    # 4. Main Findings
    lines.append("## 4. Main Findings")
    lines.append("")
    for item in narrative.key_findings:
        lines.append(f"- {item.strip()}")
    lines.append("")

    # 5. Individual Factual Claims & 6. Verification Status Table
    lines.append("## 5. Individual Factual Claims")
    lines.append("")
    if not claims:
        lines.append("No factual claims were extracted from the retrieved sources.")
        lines.append("")
    else:
        for claim in claims:
            ref_num = url_to_num.get(normalize_url(claim.source_url))
            ref_tag = f"[[{ref_num}]]({claim.source_url})" if ref_num else claim.source_url
            lines.append(f"- **{claim.claim_id}:** {claim.claim_text} {ref_tag}")
            lines.append(f"  - *Source excerpt:* \"{claim.supporting_text[:300]}\"")
        lines.append("")

    lines.append("## 6. Claim Verification Status")
    lines.append("")
    if not verifications:
        lines.append("No claims were verified.")
        lines.append("")
    else:
        lines.append("| Claim ID | Status | Est. Confidence* | Explanation |")
        lines.append("| :--- | :--- | :---: | :--- |")
        for vr in verifications:
            safe_exp = vr.explanation.replace("|", "\\|").replace("\n", " ")
            lines.append(
                f"| **{vr.claim_id}** | `{_status_badge(vr.status)}` | "
                f"{vr.confidence_estimate:.2f} | {safe_exp} |"
            )
        lines.append("")
        lines.append(f"*\\*{CONFIDENCE_DISCLAIMER}*")
        lines.append("")

    # 7. Supporting Evidence
    lines.append("## 7. Supporting Evidence")
    lines.append("")
    supporting_any = False
    for vr in verifications:
        for eid in vr.supporting_evidence_ids:
            ev = evidence_by_id.get(eid)
            if not ev:
                continue
            supporting_any = True
            ref_num = url_to_num.get(normalize_url(ev.source_url))
            ref_label = f"[{ref_num}]" if ref_num else ev.source_domain
            lines.append(
                f"- **{vr.claim_id} ← {ev.evidence_id}** ({ref_label} [{ev.source_title}]({ev.source_url}), "
                f"retrieved {ev.retrieved_at[:10]}, independence: `{ev.independence_status}`)"
            )
            lines.append(f"  - > {ev.passage[:450]}")
            if ev.independence_note:
                lines.append(f"  - *Independence note:* {ev.independence_note}")
    if not supporting_any:
        lines.append("No supporting external evidence passages were linked.")
    lines.append("")

    # 8. Contradicting Evidence
    lines.append("## 8. Contradicting Evidence")
    lines.append("")
    contra_any = False
    for vr in verifications:
        for eid in vr.contradicting_evidence_ids:
            ev = evidence_by_id.get(eid)
            if not ev:
                continue
            contra_any = True
            ref_num = url_to_num.get(normalize_url(ev.source_url))
            ref_label = f"[{ref_num}]" if ref_num else ev.source_domain
            lines.append(
                f"- **{vr.claim_id} ← {ev.evidence_id}** ({ref_label} [{ev.source_title}]({ev.source_url}), "
                f"retrieved {ev.retrieved_at[:10]}, independence: `{ev.independence_status}`)"
            )
            lines.append(f"  - > {ev.passage[:450]}")
    if not contra_any:
        lines.append("No contradicting evidence passages were identified in retrieved sources.")
    lines.append("")

    # 9. Source Reliability Scores
    lines.append("## 9. Source Reliability Scores")
    lines.append("")
    if not reliability_scores:
        lines.append("No retrieved sources were scored.")
        lines.append("")
    else:
        lines.append("| Ref | Source | Domain | Score (0–100) | Transparency Band |")
        lines.append("| :---: | :--- | :--- | :---: | :--- |")
        for rs in reliability_scores:
            ref_num = url_to_num.get(normalize_url(rs.url), "-")
            safe_title = rs.title.replace("|", "\\|")
            lines.append(
                f"| [{ref_num}] | [{safe_title}]({rs.url}) | {rs.source_domain} | "
                f"**{rs.total_score:.1f}/100** | {rs.rating_band} |"
            )
        lines.append("")
        lines.append(
            "*Note: Source reliability reflects observable transparency signals "
            "(author, publisher, citations, evidence quality, freshness, editorial cues) "
            "and does NOT guarantee that an individual claim on that page is true.*"
        )
        lines.append("")
        lines.append("### Criterion Breakdown")
        lines.append("")
        for rs in reliability_scores:
            lines.append(f"**{rs.title}** (`{rs.total_score:.1f}/100`)")
            for crit in rs.criteria:
                lines.append(
                    f"- {crit.criterion}: {crit.score:.1f}/{crit.max_score:.1f} — {crit.explanation}"
                )
            lines.append("")

    # 10. Final Conclusion
    lines.append("## 10. Final Conclusion")
    lines.append("")
    lines.append(narrative.conclusion.strip())
    lines.append("")

    # 11. Limitations
    lines.append("## 11. Limitations")
    lines.append("")
    lines.append(
        "- Search snippets are never used as evidence; only accessible, non-paywalled "
        "public webpages were inspected."
    )
    lines.append(f"- {CONFIDENCE_DISCLAIMER}")
    unresolved = [
        vr.claim_id
        for vr in verifications
        if vr.status in {"INSUFFICIENT_EVIDENCE", "PARTIALLY_SUPPORTED"}
    ]
    if unresolved:
        lines.append(
            f"- Unresolved or partially verified claims requiring follow-up: {', '.join(unresolved)}."
        )
    flagged_claims = [
        f"{vr.claim_id} ({vr.independence_warning})"
        for vr in verifications
        if vr.independence_warning and vr.status != "INSUFFICIENT_EVIDENCE"
    ]
    if flagged_claims:
        lines.append("- Independence caveats: " + "; ".join(flagged_claims))
    if failed_urls:
        lines.append(f"- {len(failed_urls)} candidate page(s) could not be fetched or were skipped:")
        for item in failed_urls[:8]:
            lines.append(f"  - `{item.get('url', '')}` — {item.get('error', 'Unavailable')}")
    if errors:
        lines.append("- Workflow notices:")
        for err in errors[:8]:
            lines.append(f"  - {err}")
    lines.append("")

    # 12. References
    lines.append("## 12. References")
    lines.append("")
    if not refs:
        lines.append("No sources were retrieved.")
    else:
        for ref in refs:
            details = []
            if ref.get("author"):
                details.append(f"Author: {ref['author']}")
            if ref.get("publisher"):
                details.append(f"Publisher: {ref['publisher']}")
            if ref.get("published_date"):
                details.append(f"Date: {ref['published_date'][:10]}")
            if ref.get("fetched_at"):
                details.append(f"Retrieved: {ref['fetched_at'][:10]}")
            suffix = f" ({'; '.join(details)})" if details else ""
            lines.append(f"{ref['number']}. [{ref['title']}]({ref['url']}){suffix}")
    lines.append("")

    return "\n".join(lines)


def save_research_run(
    state: dict[str, Any],
    output_dir: str | Path = "data/research_history",
) -> tuple[Path, Path]:
    """Persist the Markdown report and JSON run record into research_history."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    slug = re.sub(r"[^a-z0-9]+", "_", state.get("research_question", "research").lower()).strip("_")
    slug = (slug[:40] or "research").strip("_")
    base_name = f"{timestamp}_{slug}"

    md_path = out_path / f"{base_name}.md"
    json_path = out_path / f"{base_name}.json"

    report_md = state.get("final_report", "")
    md_path.write_text(report_md, encoding="utf-8")

    # Strip full cleaned_text bodies only? Keep compact summary or full state so history reloads cleanly.
    json_path.write_text(json.dumps(dict(state), indent=2, ensure_ascii=False), encoding="utf-8")
    return md_path, json_path

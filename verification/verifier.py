"""Claim verification module.

Why this module exists:
Keyword overlap is NOT proof. This module compares the actual meaning of each
extracted factual claim against its retrieved evidence passages using strict,
evidence-grounded classification rules.

Strict verification labels:
- SUPPORTED: Independent evidence clearly confirms the claim's meaning.
- CONTRADICTED: Evidence conflicts with or refutes the claim.
- PARTIALLY_SUPPORTED: Some parts are supported, while other parts are unverified or overstated.
- INSUFFICIENT_EVIDENCE: Too little reliable, independent evidence to decide.

Important integrity rules:
- If no evidence was retrieved, return INSUFFICIENT_EVIDENCE directly.
- Never allow the LLM to invent evidence IDs that were not provided.
- Label confidence explicitly as an uncalibrated LLM estimate (NOT a probability).
"""

from __future__ import annotations

import logging
from typing import Callable, Literal

from pydantic import BaseModel, Field

from agent.llm import LLMError, QuotaExhaustedError, generate_structured
from verification.claims import Claim
from verification.evidence import EvidenceRecord

logger = logging.getLogger(__name__)

VerificationStatus = Literal[
    "SUPPORTED",
    "CONTRADICTED",
    "PARTIALLY_SUPPORTED",
    "INSUFFICIENT_EVIDENCE",
]

CONFIDENCE_DISCLAIMER = (
    "Uncalibrated LLM estimate reflecting evidence alignment, not a statistical probability."
)


class VerificationResult(BaseModel):
    """Verification outcome for a single extracted claim."""

    claim_id: str
    claim_text: str
    status: VerificationStatus
    explanation: str
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    confidence_estimate: float = Field(ge=0.0, le=1.0)
    confidence_note: str = CONFIDENCE_DISCLAIMER
    independence_warning: str = ""


class _LLMVerificationPayload(BaseModel):
    status: VerificationStatus
    explanation: str = Field(
        description="Clear reasoning grounded strictly in the provided evidence passages."
    )
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    confidence_estimate: float = Field(
        ge=0.0,
        le=1.0,
        description="Rough uncalibrated estimate between 0.0 and 1.0.",
    )


VERIFICATION_SYSTEM_PROMPT = """You are a rigorous, skeptical fact-checker verifying one factual claim against retrieved evidence passages.

Rules:
1. Judge strictly by the ACTUAL MEANING of the provided evidence passages — never by keyword overlap alone.
2. Distinguish correlation from causation. If a claim asserts causation while evidence only reports association, mark it PARTIALLY_SUPPORTED or INSUFFICIENT_EVIDENCE.
3. Pay attention to scope, numbers, dates, qualifiers, and populations. Overstated generalizations are PARTIALLY_SUPPORTED at best.
4. Use ONLY the exact status labels:
   - SUPPORTED: evidence clearly supports all key elements of the claim.
   - CONTRADICTED: evidence directly conflicts with the claim.
   - PARTIALLY_SUPPORTED: evidence supports part of the claim, leaves part unverified, or adds significant caveats.
   - INSUFFICIENT_EVIDENCE: evidence is too weak, indirect, tangential, or ambiguous to verify or refute.
5. Cite ONLY evidence_id values present in the provided EVIDENCE list. Never invent IDs or outside facts.
6. If evidence is flagged as possible_reprint, shared_reference, or same_domain, note that limitation explicitly in your explanation and avoid high confidence.
7. Be conservative: prefer INSUFFICIENT_EVIDENCE over guessing.
"""


def _build_independence_warning(evidence_list: list[EvidenceRecord]) -> str:
    """Summarize independence caveats for a claim's evidence set."""
    if not evidence_list:
        return "No external evidence retrieved."

    statuses = {ev.independence_status for ev in evidence_list}
    if statuses == {"independent"}:
        return ""

    independent_count = sum(1 for ev in evidence_list if ev.independence_status == "independent")
    if independent_count == 0:
        return (
            "No fully independent source confirmed: evidence shares domain, "
            "wording, or outbound references with the original source."
        )
    flagged = [ev.evidence_id for ev in evidence_list if ev.independence_status != "independent"]
    return f"Some evidence has independence caveats ({', '.join(flagged)})."


def verify_claim(
    claim: Claim,
    evidence_list: list[EvidenceRecord],
    *,
    llm_callable: Callable[..., _LLMVerificationPayload] | None = None,
) -> VerificationResult:
    """Compare one claim against its retrieved evidence records."""
    relevant_evidence = [ev for ev in evidence_list if ev.claim_id == claim.claim_id]

    # Never accept a claim automatically when there is no evidence.
    if not relevant_evidence:
        return VerificationResult(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            status="INSUFFICIENT_EVIDENCE",
            explanation=(
                "No independent evidence passages were retrieved for this claim, "
                "so it cannot be verified from available sources."
            ),
            supporting_evidence_ids=[],
            contradicting_evidence_ids=[],
            confidence_estimate=0.0,
            independence_warning="No external evidence retrieved.",
        )

    evidence_blocks = []
    valid_ids = set()
    for ev in relevant_evidence:
        valid_ids.add(ev.evidence_id)
        evidence_blocks.append(
            f"[{ev.evidence_id}] {ev.source_domain} | {ev.independence_status}\n"
            f"Passage: {ev.passage[:550]}"
        )

    user_prompt = (
        f"CLAIM ({claim.claim_id}): {claim.claim_text}\n"
        f"Original source: {claim.source_title} ({claim.source_url})\n\n"
        f"EVIDENCE PASSAGES:\n" + "\n\n".join(evidence_blocks)
    )

    try:
        if llm_callable is not None:
            payload = llm_callable(
                VERIFICATION_SYSTEM_PROMPT,
                user_prompt,
                _LLMVerificationPayload,
            )
        else:
            payload = generate_structured(
                VERIFICATION_SYSTEM_PROMPT,
                user_prompt,
                _LLMVerificationPayload,
                temperature=0.0,
                max_tokens=900,
            )
    except QuotaExhaustedError as exc:
        logger.warning("Verification stopped for %s due to quota exhaustion: %s", claim.claim_id, exc)
        raise
    except LLMError as exc:
        logger.warning("Verification failed for %s: %s", claim.claim_id, exc)
        return VerificationResult(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            status="INSUFFICIENT_EVIDENCE",
            explanation=(
                f"Claim verification could not be completed due to an LLM error ({exc}). "
                "No judgment was fabricated."
            ),
            supporting_evidence_ids=[],
            contradicting_evidence_ids=[],
            confidence_estimate=0.0,
            independence_warning=_build_independence_warning(relevant_evidence),
        )

    # Filter out any hallucinated evidence IDs and preserve order.
    supporting_ids = [eid for eid in dict.fromkeys(payload.supporting_evidence_ids) if eid in valid_ids]
    contradicting_ids = [
        eid
        for eid in dict.fromkeys(payload.contradicting_evidence_ids)
        if eid in valid_ids and eid not in supporting_ids
    ]

    status = payload.status
    confidence = round(max(0.0, min(1.0, float(payload.confidence_estimate))), 2)

    # Guardrail: do not claim SUPPORTED or CONTRADICTED with zero linked evidence IDs.
    if status == "SUPPORTED" and not supporting_ids:
        status = "INSUFFICIENT_EVIDENCE"
        confidence = min(confidence, 0.3)
    elif status == "CONTRADICTED" and not contradicting_ids:
        status = "INSUFFICIENT_EVIDENCE"
        confidence = min(confidence, 0.3)

    warning = _build_independence_warning(relevant_evidence)
    return VerificationResult(
        claim_id=claim.claim_id,
        claim_text=claim.claim_text,
        status=status,
        explanation=payload.explanation.strip(),
        supporting_evidence_ids=supporting_ids,
        contradicting_evidence_ids=contradicting_ids,
        confidence_estimate=confidence,
        independence_warning=warning,
    )


class _BatchClaimVerificationItem(BaseModel):
    claim_id: str
    status: VerificationStatus
    explanation: str
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    confidence_estimate: float = Field(ge=0.0, le=1.0)


class _BatchVerificationPayload(BaseModel):
    results: list[_BatchClaimVerificationItem] = Field(default_factory=list)


def _finalize_verification(
    claim: Claim,
    relevant_evidence: list[EvidenceRecord],
    status: VerificationStatus,
    explanation: str,
    raw_supporting_ids: list[str],
    raw_contradicting_ids: list[str],
    raw_confidence: float,
) -> VerificationResult:
    """Apply strict ID-grounding and minimum-evidence guardrails to one verdict."""
    valid_ids = {ev.evidence_id for ev in relevant_evidence}
    supporting_ids = [eid for eid in dict.fromkeys(raw_supporting_ids) if eid in valid_ids]
    contradicting_ids = [
        eid
        for eid in dict.fromkeys(raw_contradicting_ids)
        if eid in valid_ids and eid not in supporting_ids
    ]
    confidence = round(max(0.0, min(1.0, float(raw_confidence))), 2)
    final_status = status
    if final_status == "SUPPORTED" and not supporting_ids:
        final_status = "INSUFFICIENT_EVIDENCE"
        confidence = min(confidence, 0.3)
    elif final_status == "CONTRADICTED" and not contradicting_ids:
        final_status = "INSUFFICIENT_EVIDENCE"
        confidence = min(confidence, 0.3)
    return VerificationResult(
        claim_id=claim.claim_id,
        claim_text=claim.claim_text,
        status=final_status,
        explanation=explanation.strip(),
        supporting_evidence_ids=supporting_ids,
        contradicting_evidence_ids=contradicting_ids,
        confidence_estimate=confidence,
        independence_warning=_build_independence_warning(relevant_evidence),
    )


def verify_all_claims(
    claims: list[Claim],
    evidence_records: list[EvidenceRecord],
    *,
    llm_callable: Callable[..., _LLMVerificationPayload] | None = None,
    batch_size: int = 4,
) -> list[VerificationResult]:
    """Verify every extracted claim against all retrieved evidence.

    Uses small batches (up to 4 claims per call) when running against Groq to
    cut repeated schema/prompt tokens and latency, while enforcing the exact
    same per-claim evidence ID grounding guardrails and falling back cleanly to
    individual `verify_claim()` calls if a batch fails validation.
    """
    results_by_id: dict[str, VerificationResult] = {}
    claims_with_evidence: list[tuple[Claim, list[EvidenceRecord]]] = []

    for claim in claims:
        relevant = [ev for ev in evidence_records if ev.claim_id == claim.claim_id]
        if not relevant:
            results_by_id[claim.claim_id] = verify_claim(claim, evidence_records)
        else:
            claims_with_evidence.append((claim, relevant))

    if llm_callable is not None or len(claims_with_evidence) <= 1:
        for claim, _relevant in claims_with_evidence:
            results_by_id[claim.claim_id] = verify_claim(
                claim, evidence_records, llm_callable=llm_callable
            )
        return [results_by_id[c.claim_id] for c in claims]

    for start in range(0, len(claims_with_evidence), max(1, batch_size)):
        chunk = claims_with_evidence[start : start + max(1, batch_size)]
        if len(chunk) == 1:
            claim, _rel = chunk[0]
            results_by_id[claim.claim_id] = verify_claim(claim, evidence_records)
            continue

        blocks: list[str] = []
        chunk_map: dict[str, tuple[Claim, list[EvidenceRecord]]] = {}
        for claim, rel in chunk:
            chunk_map[claim.claim_id] = (claim, rel)
            ev_lines = [
                f"  [{ev.evidence_id}] {ev.source_domain} | {ev.independence_status}: {ev.passage[:480]}"
                for ev in rel
            ]
            blocks.append(f"CLAIM {claim.claim_id}: {claim.claim_text}\n" + "\n".join(ev_lines))

        user_prompt = (
            "Verify EACH claim strictly against its own listed evidence passages. "
            "Return one entry in `results` per claim_id.\n\n"
            + "\n\n".join(blocks)
        )
        try:
            payload = generate_structured(
                VERIFICATION_SYSTEM_PROMPT,
                user_prompt,
                _BatchVerificationPayload,
                temperature=0.0,
                max_tokens=1500,
            )
            for item in payload.results:
                entry = chunk_map.get(item.claim_id.strip())
                if not entry:
                    continue
                claim, rel = entry
                results_by_id[claim.claim_id] = _finalize_verification(
                    claim,
                    rel,
                    item.status,
                    item.explanation,
                    item.supporting_evidence_ids,
                    item.contradicting_evidence_ids,
                    item.confidence_estimate,
                )
        except QuotaExhaustedError:
            raise
        except LLMError as exc:
            logger.warning("Batched verification failed; falling back per claim: %s", exc)

        # Fill any missing claims individually so nothing is ever skipped or fabricated.
        for claim, _rel in chunk:
            if claim.claim_id not in results_by_id:
                results_by_id[claim.claim_id] = verify_claim(claim, evidence_records)

    return [results_by_id[c.claim_id] for c in claims]

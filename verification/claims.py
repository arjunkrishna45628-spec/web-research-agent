"""Factual claim extraction module.

Why this module exists:
A long webpage mixes facts, opinions, predictions, and background prose.
Before verifying anything, we break cleaned webpage text into small, specific,
testable factual claims. Every claim stays permanently tied to its original
source URL, page title, and a verbatim excerpt from that page.
"""

from __future__ import annotations

import logging
import re
from typing import Callable, Literal

from pydantic import BaseModel, Field

from agent.llm import LLMError, QuotaExhaustedError, generate_structured
from research.cleaner import CleanedDocument

logger = logging.getLogger(__name__)


class Claim(BaseModel):
    """A single atomic factual claim linked to its original source."""

    claim_id: str
    claim_text: str
    source_url: str
    source_title: str
    supporting_text: str
    claim_type: Literal["factual"] = "factual"


class _RawClaim(BaseModel):
    claim_text: str = Field(
        description="One concise, standalone, verifiable factual statement."
    )
    supporting_text: str = Field(
        description="Short exact excerpt copied directly from the provided source text."
    )
    statement_category: Literal["factual", "opinion", "prediction"] = Field(
        description="Only 'factual' statements should be kept for verification."
    )


class _ClaimExtractionPayload(BaseModel):
    claims: list[_RawClaim] = Field(default_factory=list)


EXTRACTION_SYSTEM_PROMPT = """You are a precise research analyst extracting verifiable factual claims.

Rules:
1. Extract ONLY concrete, standalone factual statements explicitly stated in the provided text.
2. NEVER invent facts, extrapolate, or combine unrelated sentences into unsupported claims.
3. Classify opinions, value judgments, marketing hype, and future predictions as 'opinion' or 'prediction' — do NOT label them 'factual'.
4. Each claim must be understandable on its own (resolve pronouns like "it" or "they" using context from the text).
5. Copy 'supporting_text' verbatim from the provided source text.
6. Prefer specific, important claims relevant to the user's research question.
7. Extract at most the requested maximum number of claims.
"""


def _normalize_for_match(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _excerpt_grounded_in_source(excerpt: str, source_text: str) -> bool:
    """Confirm the model's supporting_text actually came from the source page.

    Allows minor whitespace/punctuation differences while rejecting fabricated
    quotes.
    """
    norm_excerpt = _normalize_for_match(excerpt)
    norm_source = _normalize_for_match(source_text)
    if not norm_excerpt or len(norm_excerpt) < 12:
        return False
    if norm_excerpt in norm_source:
        return True

    # Fallback token overlap for ellipses or minor formatting shifts.
    excerpt_tokens = set(norm_excerpt.split())
    source_tokens = set(norm_source.split())
    if not excerpt_tokens:
        return False
    overlap = len(excerpt_tokens & source_tokens) / len(excerpt_tokens)
    return overlap >= 0.80


def _deduplicate_claims(claims: list[Claim]) -> list[Claim]:
    """Remove duplicate or near-identical claims using token Jaccard similarity."""
    unique: list[Claim] = []
    seen_sets: list[set[str]] = []
    for claim in claims:
        tokens = set(_normalize_for_match(claim.claim_text).split())
        if len(tokens) < 3:
            continue
        is_duplicate = False
        for existing in seen_sets:
            union = tokens | existing
            if union and (len(tokens & existing) / len(union)) >= 0.82:
                is_duplicate = True
                break
        if not is_duplicate:
            seen_sets.append(tokens)
            unique.append(claim)
    return unique


def extract_claims_from_document(
    document: CleanedDocument,
    research_question: str,
    *,
    max_claims: int = 4,
    start_index: int = 1,
    llm_callable: Callable[..., _ClaimExtractionPayload] | None = None,
    errors_out: list[str] | None = None,
) -> list[Claim]:
    """Extract verifiable factual claims from one cleaned webpage."""
    if document.is_empty or not document.cleaned_text.strip():
        return []

    # Cap input length so requests stay safely under Groq's 8,000 TPM limit.
    snippet_text = document.cleaned_text[:3600]
    user_prompt = (
        f"Research question: {research_question}\n"
        f"Source title: {document.title}\n"
        f"Source URL: {document.url}\n"
        f"Extract up to {max_claims} distinct, verifiable factual claims relevant to the research question.\n\n"
        f"SOURCE TEXT:\n{snippet_text}"
    )

    try:
        if llm_callable is not None:
            payload = llm_callable(EXTRACTION_SYSTEM_PROMPT, user_prompt, _ClaimExtractionPayload)
        else:
            payload = generate_structured(
                EXTRACTION_SYSTEM_PROMPT,
                user_prompt,
                _ClaimExtractionPayload,
                temperature=0.0,
                max_tokens=1200,
            )
    except QuotaExhaustedError as exc:
        logger.warning("Claim extraction stopped due to quota exhaustion: %s", exc)
        if errors_out is not None:
            errors_out.append(f"Claim extraction stopped: {exc}")
        raise
    except LLMError as exc:
        logger.warning("Claim extraction failed for %s: %s", document.url, exc)
        if errors_out is not None:
            errors_out.append(f"Claim extraction failed for {document.source_domain}: {exc}")
        return []

    extracted: list[Claim] = []
    counter = start_index
    for raw in payload.claims:
        if raw.statement_category != "factual":
            continue
        claim_text = raw.claim_text.strip()
        supporting = raw.supporting_text.strip()
        if not claim_text or len(claim_text) < 12:
            continue
        if not _excerpt_grounded_in_source(supporting, snippet_text):
            logger.info("Skipping claim with ungrounded excerpt from %s", document.url)
            continue

        extracted.append(
            Claim(
                claim_id=f"CLM-{counter:03d}",
                claim_text=claim_text,
                source_url=document.url,
                source_title=document.title,
                supporting_text=supporting,
            )
        )
        counter += 1
        if len(extracted) >= max_claims:
            break

    return extracted


class _BatchRawClaim(BaseModel):
    doc_id: str = Field(description="Exact document ID from the prompt, e.g. DOC_1.")
    claim_text: str = Field(description="One concise, standalone factual statement.")
    supporting_text: str = Field(description="Short verbatim excerpt copied from that document.")
    statement_category: Literal["factual", "opinion", "prediction"]


class _BatchClaimExtractionPayload(BaseModel):
    claims: list[_BatchRawClaim] = Field(default_factory=list)


def extract_claims_from_documents(
    documents: list[CleanedDocument],
    research_question: str,
    *,
    max_claims_per_doc: int = 3,
    max_total_claims: int = 12,
    max_docs_to_analyze: int = 3,
    llm_callable: Callable[..., _ClaimExtractionPayload] | None = None,
    errors_out: list[str] | None = None,
) -> list[Claim]:
    """Extract and deduplicate factual claims across cleaned webpages.

    When using the live LLM, batches up to `max_docs_to_analyze` documents into
    ONE primary-model request to avoid repeating system prompt/schema overhead
    and reduce Groq TPM usage, while still grounding every claim's excerpt
    verbatim against its exact source document.
    """
    substantive = [d for d in documents if not d.is_empty and d.cleaned_text.strip()]
    # Prefer distinct domains first.
    selected: list[CleanedDocument] = []
    seen_domains: set[str] = set()
    for doc in substantive:
        if doc.source_domain not in seen_domains:
            selected.append(doc)
            seen_domains.add(doc.source_domain)
        if len(selected) >= max_docs_to_analyze:
            break
    if len(selected) < max_docs_to_analyze:
        selected_urls = {d.url for d in selected}
        for doc in substantive:
            if doc.url not in selected_urls:
                selected.append(doc)
            if len(selected) >= max_docs_to_analyze:
                break

    if not selected:
        return []

    # Fast single-request batch extraction when no custom per-doc test callable is injected.
    if llm_callable is None and len(selected) >= 2:
        per_doc_chars = max(1400, min(2600, 6200 // len(selected)))
        doc_map: dict[str, tuple[CleanedDocument, str]] = {}
        sections: list[str] = []
        for idx, doc in enumerate(selected, start=1):
            doc_id = f"DOC_{idx}"
            excerpt = doc.cleaned_text[:per_doc_chars]
            doc_map[doc_id] = (doc, excerpt)
            sections.append(
                f"=== {doc_id} | {doc.title} | {doc.url} ===\n{excerpt}"
            )

        user_prompt = (
            f"Research question: {research_question}\n"
            f"Extract up to {max_total_claims} distinct, verifiable factual claims total "
            f"(at most {max_claims_per_doc} per document). Tag each with its exact doc_id.\n\n"
            + "\n\n".join(sections)
        )
        try:
            payload = generate_structured(
                EXTRACTION_SYSTEM_PROMPT,
                user_prompt,
                _BatchClaimExtractionPayload,
                temperature=0.0,
                max_tokens=1400,
            )
            batched_claims: list[Claim] = []
            for raw in payload.claims:
                if raw.statement_category != "factual":
                    continue
                target = doc_map.get(raw.doc_id.strip())
                if not target:
                    continue
                doc, snippet_text = target
                claim_text = raw.claim_text.strip()
                supporting = raw.supporting_text.strip()
                if not claim_text or len(claim_text) < 12:
                    continue
                if not _excerpt_grounded_in_source(supporting, snippet_text):
                    logger.info("Skipping ungrounded batched claim from %s", doc.url)
                    continue
                batched_claims.append(
                    Claim(
                        claim_id=f"CLM-{len(batched_claims) + 1:03d}",
                        claim_text=claim_text,
                        source_url=doc.url,
                        source_title=doc.title,
                        supporting_text=supporting,
                    )
                )
            deduped = _deduplicate_claims(batched_claims)[:max_total_claims]
            if deduped or not payload.claims:
                return [
                    c.model_copy(update={"claim_id": f"CLM-{idx:03d}"})
                    for idx, c in enumerate(deduped, start=1)
                ]
        except QuotaExhaustedError as exc:
            if errors_out is not None:
                errors_out.append(f"Claim extraction stopped: {exc}")
            return []
        except LLMError as exc:
            logger.warning("Batched claim extraction failed; falling back per document: %s", exc)

    all_claims: list[Claim] = []
    for doc in selected:
        if len(all_claims) >= max_total_claims:
            break
        remaining = max_total_claims - len(all_claims)
        try:
            batch = extract_claims_from_document(
                doc,
                research_question,
                max_claims=min(max_claims_per_doc, remaining),
                start_index=len(all_claims) + 1,
                llm_callable=llm_callable,
                errors_out=errors_out,
            )
        except QuotaExhaustedError:
            # Stop immediately instead of firing doomed requests for remaining docs.
            break
        all_claims.extend(batch)

    deduped = _deduplicate_claims(all_claims)[:max_total_claims]
    # Reassign clean sequential IDs after deduplication.
    return [
        claim.model_copy(update={"claim_id": f"CLM-{idx:03d}"})
        for idx, claim in enumerate(deduped, start=1)
    ]

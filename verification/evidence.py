"""Independent evidence retrieval module.

Why this module exists:
A claim is NOT verified just because one website says it. For every extracted
claim, this module searches for additional sources, fetches the REAL webpages
(never relying on search snippets as evidence), extracts the most relevant
passages, and checks whether sources appear genuinely independent or might be
copying the same text or citing the exact same original reference.
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable, Literal

from pydantic import BaseModel, Field

from agent.llm import LLMError, QuotaExhaustedError, generate_structured, get_fast_model
from research.browser import fetch_pages
from research.cleaner import CleanedDocument, clean_document
from research.extractor import extract_from_fetched_page
from research.search import extract_domain, normalize_url, search_web
from verification.claims import Claim

logger = logging.getLogger(__name__)

STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "have", "has", "had", "been", "being", "their", "there", "they", "them",
    "also", "into", "such", "than", "then", "when", "where", "which", "while",
    "about", "after", "before", "between", "through", "during", "using", "used",
    "more", "most", "some", "many", "very", "over", "under", "only", "other",
}


class EvidenceRecord(BaseModel):
    """A passage from a fetched webpage linked to one extracted claim."""

    evidence_id: str
    claim_id: str
    source_url: str
    source_title: str
    source_domain: str
    passage: str
    retrieved_at: str
    independence_status: Literal[
        "independent",
        "shared_reference",
        "possible_reprint",
        "same_domain",
    ] = "independent"
    independence_note: str = ""
    shared_references: list[str] = Field(default_factory=list)


class _SearchQueryPayload(BaseModel):
    query: str = Field(
        description="A concise, neutral web search query to check the claim (no leading bias)."
    )


class _BatchClaimQueryItem(BaseModel):
    claim_id: str
    query: str = Field(
        description="A concise, neutral web search query (4-9 words) to check this claim."
    )


class _BatchSearchQueriesPayload(BaseModel):
    queries: list[_BatchClaimQueryItem] = Field(default_factory=list)


def _content_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{3,}", text.lower())
    return {w for w in words if w not in STOP_WORDS}


def _shingles(text: str, k: int = 5) -> set[tuple[str, ...]]:
    """Build k-word shingles to detect copied or syndicated passages."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < k:
        return set()
    return {tuple(words[i : i + k]) for i in range(len(words) - k + 1)}


def assess_source_independence(
    claim_source_url: str,
    claim_text_or_excerpt: str,
    evidence_url: str,
    evidence_passage: str,
    claim_outbound_links: list[str] | None = None,
    evidence_outbound_links: list[str] | None = None,
) -> tuple[
    Literal["independent", "shared_reference", "possible_reprint", "same_domain"],
    str,
    list[str],
]:
    """Heuristic check for whether two pages may NOT be genuinely independent.

    Two different domains are NOT guaranteed to be independent: one may copy
    a wire-service article or cite the exact same single press release.
    """
    claim_domain = extract_domain(claim_source_url)
    evidence_domain = extract_domain(evidence_url)

    if claim_domain and evidence_domain and claim_domain == evidence_domain:
        return (
            "same_domain",
            f"Evidence comes from the same domain ({evidence_domain}) as the original claim.",
            [],
        )

    # Check for copied / syndicated wording via 5-word shingle overlap.
    s1 = _shingles(claim_text_or_excerpt, k=5)
    s2 = _shingles(evidence_passage, k=5)
    if s1 and s2:
        smaller = min(len(s1), len(s2))
        overlap_ratio = len(s1 & s2) / smaller if smaller else 0.0
        if overlap_ratio >= 0.45:
            return (
                "possible_reprint",
                f"High wording overlap ({overlap_ratio:.0%}) suggests copied or syndicated reporting.",
                [],
            )

    # Check for shared outbound primary references (ignoring generic homepages).
    claim_refs = {normalize_url(u) for u in (claim_outbound_links or []) if u}
    evid_refs = {normalize_url(u) for u in (evidence_outbound_links or []) if u}
    shared = sorted(r for r in (claim_refs & evid_refs) if len(r) > 22)
    if shared:
        return (
            "shared_reference",
            f"Both pages link to {len(shared)} shared external reference(s); verify original source.",
            shared[:5],
        )

    return (
        "independent",
        "Different domain with no detected copied text or shared outbound links.",
        [],
    )


def _deterministic_claim_query(claim: Claim, retry_round: int = 0) -> str:
    """Fallback keyword query when LLM query generation is skipped or fails."""
    words = [w for w in re.findall(r"[A-Za-z0-9-]+", claim.claim_text) if w.lower() not in STOP_WORDS]
    suffix = " evidence study" if retry_round > 0 else ""
    return " ".join(words[:8]) + suffix


def generate_claim_query(
    claim: Claim,
    *,
    retry_round: int = 0,
    llm_callable: Callable[..., _SearchQueryPayload] | None = None,
) -> str:
    """Create a neutral search query designed to confirm OR refute a claim."""
    if retry_round == 0:
        prompt = (
            f"Claim to fact-check: {claim.claim_text}\n"
            "Write ONE concise, neutral web search query (4-10 words) to find "
            "independent evidence supporting or refuting this claim."
        )
    else:
        prompt = (
            f"Claim to fact-check: {claim.claim_text}\n"
            f"Previous search did not find enough evidence (retry round {retry_round}).\n"
            "Write a broader or differently phrased neutral search query (4-10 words) "
            "to locate authoritative studies, official statistics, or criticism."
        )

    try:
        if llm_callable is not None:
            res = llm_callable(
                "Return a neutral search query without quotation spam.",
                prompt,
                _SearchQueryPayload,
            )
            if res.query.strip():
                return res.query.strip()
        else:
            res = generate_structured(
                "Return a neutral search query without quotation spam.",
                prompt,
                _SearchQueryPayload,
                temperature=0.2 if retry_round > 0 else 0.0,
                max_tokens=300,
                max_retries=1,
                model=get_fast_model(),
            )
            if res.query.strip():
                return res.query.strip()
    except LLMError:
        pass

    return _deterministic_claim_query(claim, retry_round=retry_round)


def generate_claim_queries_batch(
    claims: list[Claim],
    *,
    retry_round: int = 0,
    llm_callable: Callable[..., _BatchSearchQueriesPayload] | None = None,
) -> dict[str, str]:
    """Generate neutral search queries for all target claims in ONE LLM call."""
    if not claims:
        return {}

    fallback = {c.claim_id: _deterministic_claim_query(c, retry_round=retry_round) for c in claims}
    claim_lines = "\n".join(f"- {c.claim_id}: {c.claim_text}" for c in claims)
    round_hint = (
        f"This is retry round {retry_round}; broaden phrasing to find authoritative studies or official sources."
        if retry_round > 0
        else "Keep queries neutral so they can surface supporting OR contradicting sources."
    )
    prompt = (
        f"{round_hint}\n"
        "Write ONE concise neutral search query (4-9 words) for each claim below:\n"
        f"{claim_lines}"
    )

    try:
        if llm_callable is not None:
            payload = llm_callable(
                "Return one neutral search query per claim_id.",
                prompt,
                _BatchSearchQueriesPayload,
            )
        else:
            payload = generate_structured(
                "Return one neutral search query per claim_id.",
                prompt,
                _BatchSearchQueriesPayload,
                temperature=0.2 if retry_round > 0 else 0.0,
                max_tokens=600,
                max_retries=1,
                model=get_fast_model(),
            )
    except LLMError as exc:
        logger.warning("Batch claim query generation failed; using keyword fallback: %s", exc)
        return fallback

    result = dict(fallback)
    for item in payload.queries:
        if item.claim_id in result and item.query.strip():
            result[item.claim_id] = item.query.strip()
    return result


def extract_relevant_passages(
    document: CleanedDocument,
    claim_text: str,
    *,
    max_passages: int = 2,
    min_overlap: float = 0.22,
) -> list[str]:
    """Select the paragraphs from a cleaned page most relevant to a claim.

    We rank paragraphs by content-word overlap plus key number/year matches,
    and keep complete paragraphs (no fabricated text).
    """
    claim_tokens = _content_tokens(claim_text)
    if not claim_tokens or document.is_empty:
        return []

    claim_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", claim_text))
    scored: list[tuple[float, str]] = []

    for para in document.paragraphs:
        if para.startswith("#") or len(para) < 40:
            continue
        para_tokens = _content_tokens(para)
        if not para_tokens:
            continue
        overlap_count = len(claim_tokens & para_tokens)
        overlap_ratio = overlap_count / len(claim_tokens)
        if overlap_ratio < min_overlap or overlap_count < 2:
            continue

        # Small boost when specific numbers/years mentioned in the claim appear too.
        para_numbers = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", para))
        num_bonus = 0.15 if (claim_numbers and (claim_numbers & para_numbers)) else 0.0
        scored.append((overlap_ratio + num_bonus, para[:600]))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [p for _, p in scored[:max_passages]]


def retrieve_evidence_for_claims(
    claims: list[Claim],
    existing_documents: list[CleanedDocument] | None = None,
    *,
    existing_evidence: list[EvidenceRecord] | None = None,
    retry_round: int = 0,
    max_sources_per_claim: int = 2,
    max_new_pages_total: int = 6,
    search_fn=search_web,
    fetch_fn=fetch_pages,
    llm_query_callable: Callable[..., _SearchQueryPayload] | None = None,
    failed_urls_out: list[dict[str, str]] | None = None,
) -> tuple[list[EvidenceRecord], list[CleanedDocument], list[str]]:
    """Retrieve independent evidence records for a list of claims.

    Returns:
        (new_evidence_records, newly_fetched_cleaned_documents, queries_used)
    """
    docs_by_url: dict[str, CleanedDocument] = {}
    for doc in (existing_documents or []):
        docs_by_url[normalize_url(doc.url)] = doc

    seen_evidence_keys: set[tuple[str, str]] = {
        (ev.claim_id, normalize_url(ev.source_url))
        for ev in (existing_evidence or [])
    }

    new_evidence: list[EvidenceRecord] = []
    new_documents: list[CleanedDocument] = []
    queries_used: list[str] = []
    pages_fetched_count = 0
    next_id = len(existing_evidence or []) + 1

    # Step 1: First inspect already-fetched documents from OTHER domains (fast & free).
    for claim in claims:
        claim_norm = normalize_url(claim.source_url)
        claim_doc = docs_by_url.get(claim_norm)
        claim_domain = extract_domain(claim.source_url)

        for norm_url, doc in list(docs_by_url.items()):
            if norm_url == claim_norm or doc.is_empty:
                continue
            if (claim.claim_id, norm_url) in seen_evidence_keys:
                continue
            # Prefer other domains first; same-domain secondary pages can be skipped here.
            if extract_domain(doc.url) == claim_domain:
                continue

            passages = extract_relevant_passages(doc, claim.claim_text, max_passages=1)
            if not passages:
                continue

            status, note, shared = assess_source_independence(
                claim.source_url,
                claim.supporting_text,
                doc.url,
                passages[0],
                claim_doc.outbound_links if claim_doc else [],
                doc.outbound_links,
            )
            new_evidence.append(
                EvidenceRecord(
                    evidence_id=f"EVD-{next_id:03d}",
                    claim_id=claim.claim_id,
                    source_url=doc.url,
                    source_title=doc.title,
                    source_domain=doc.source_domain,
                    passage=passages[0],
                    retrieved_at=doc.fetched_at or datetime.now(timezone.utc).isoformat(),
                    independence_status=status,
                    independence_note=note,
                    shared_references=shared,
                )
            )
            seen_evidence_keys.add((claim.claim_id, norm_url))
            next_id += 1

    # Step 2: Run search queries concurrently, then fetch ALL new candidate URLs
    # in ONE single Playwright browser session instead of launching Chromium per claim.
    claims_needing_search: list[Claim] = []
    for claim in claims:
        existing_for_claim = [
            ev
            for ev in list(existing_evidence or []) + new_evidence
            if ev.claim_id == claim.claim_id
        ]
        if len(existing_for_claim) < max_sources_per_claim:
            claims_needing_search.append(claim)

    batched_queries: dict[str, str] = {}
    if claims_needing_search and max_new_pages_total > 0:
        if llm_query_callable is not None:
            for c in claims_needing_search:
                batched_queries[c.claim_id] = generate_claim_query(
                    c,
                    retry_round=retry_round,
                    llm_callable=llm_query_callable,
                )
        else:
            batched_queries = generate_claim_queries_batch(
                claims_needing_search,
                retry_round=retry_round,
            )

    # Search for candidate URLs across all target claims concurrently.
    hits_by_claim: dict[str, list] = {}
    for claim in claims_needing_search:
        query = batched_queries.get(claim.claim_id) or _deterministic_claim_query(
            claim, retry_round=retry_round
        )
        queries_used.append(query)

    if claims_needing_search and max_new_pages_total > 0:
        if len(claims_needing_search) == 1:
            only_claim = claims_needing_search[0]
            q = batched_queries.get(only_claim.claim_id) or _deterministic_claim_query(
                only_claim, retry_round=retry_round
            )
            hits_by_claim[only_claim.claim_id] = search_fn(q, max_results=5)
        else:
            workers = min(3, len(claims_needing_search))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_map = {
                    executor.submit(
                        search_fn,
                        batched_queries.get(c.claim_id)
                        or _deterministic_claim_query(c, retry_round=retry_round),
                        5,
                    ): c.claim_id
                    for c in claims_needing_search
                }
                for future in as_completed(future_map):
                    cid = future_map[future]
                    try:
                        hits_by_claim[cid] = list(future.result() or [])
                    except Exception as exc:
                        logger.warning("Evidence search failed for %s: %s", cid, type(exc).__name__)
                        hits_by_claim[cid] = []

    # Round-robin pick independent URLs across claims so every claim gets fair coverage.
    candidate_urls: list[str] = []
    seen_candidates: set[str] = set(docs_by_url.keys())
    per_claim_lists: list[list[str]] = []
    for claim in claims_needing_search:
        claim_norm = normalize_url(claim.source_url)
        claim_domain = extract_domain(claim.source_url)
        urls_for_claim: list[str] = []
        for hit in hits_by_claim.get(claim.claim_id, []):
            norm = normalize_url(hit.url)
            if norm == claim_norm or norm in seen_candidates:
                continue
            if extract_domain(hit.url) == claim_domain:
                continue
            urls_for_claim.append(hit.url)
            if len(urls_for_claim) >= 2:
                break
        per_claim_lists.append(urls_for_claim)

    for rank in range(2):
        for urls_for_claim in per_claim_lists:
            if len(candidate_urls) >= max_new_pages_total:
                break
            if rank < len(urls_for_claim):
                url = urls_for_claim[rank]
                norm = normalize_url(url)
                if norm not in seen_candidates:
                    seen_candidates.add(norm)
                    candidate_urls.append(url)

    # Fetch ALL candidate pages in ONE Playwright browser session.
    if candidate_urls and max_new_pages_total > 0:
        fetched = fetch_fn(
            candidate_urls[:max_new_pages_total],
            max_pages=max_new_pages_total,
            already_visited=set(docs_by_url.keys()),
        )
        pages_fetched_count += len(fetched)

        fetched_cleaned: list[CleanedDocument] = []
        for page in fetched:
            if not page.success or (not page.html and not page.pdf_text):
                if failed_urls_out is not None:
                    failed_urls_out.append(
                        {"url": page.url, "error": page.error or "No content returned."}
                    )
                continue
            extracted = extract_from_fetched_page(page)
            cleaned = clean_document(extracted)
            norm = normalize_url(cleaned.url)
            docs_by_url[norm] = cleaned
            if cleaned.is_empty:
                if failed_urls_out is not None:
                    failed_urls_out.append(
                        {
                            "url": cleaned.url,
                            "error": "Page or PDF contained insufficient readable text after cleaning.",
                        }
                    )
                continue
            new_documents.append(cleaned)
            fetched_cleaned.append(cleaned)

        # Match every newly fetched page against ALL claims needing evidence.
        for claim in claims_needing_search:
            claim_norm = normalize_url(claim.source_url)
            claim_domain = extract_domain(claim.source_url)
            claim_doc = docs_by_url.get(claim_norm)
            for cleaned in fetched_cleaned:
                existing_for_claim = [
                    ev
                    for ev in list(existing_evidence or []) + new_evidence
                    if ev.claim_id == claim.claim_id
                ]
                if len(existing_for_claim) >= max_sources_per_claim:
                    break
                norm = normalize_url(cleaned.url)
                if norm == claim_norm or extract_domain(cleaned.url) == claim_domain:
                    continue
                if (claim.claim_id, norm) in seen_evidence_keys:
                    continue

                passages = extract_relevant_passages(cleaned, claim.claim_text, max_passages=1)
                if not passages:
                    continue

                status, note, shared = assess_source_independence(
                    claim.source_url,
                    claim.supporting_text,
                    cleaned.url,
                    passages[0],
                    claim_doc.outbound_links if claim_doc else [],
                    cleaned.outbound_links,
                )
                new_evidence.append(
                    EvidenceRecord(
                        evidence_id=f"EVD-{next_id:03d}",
                        claim_id=claim.claim_id,
                        source_url=cleaned.url,
                        source_title=cleaned.title,
                        source_domain=cleaned.source_domain,
                        passage=passages[0],
                        retrieved_at=cleaned.fetched_at or datetime.now(timezone.utc).isoformat(),
                        independence_status=status,
                        independence_note=note,
                        shared_references=shared,
                    )
                )
                seen_evidence_keys.add((claim.claim_id, norm))
                next_id += 1

    return new_evidence, new_documents, queries_used

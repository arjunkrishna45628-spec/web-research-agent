"""Web search module using DuckDuckGo Search (ddgs).

Why this module exists:
Before reading webpages, the agent needs candidate URLs to investigate.
This module queries DuckDuckGo, normalizes and deduplicates URLs, filters out
unsafe URL schemes/addresses, and returns structured SearchResult records.

Important rule: Search snippets are used ONLY to decide which pages to visit.
They are NOT treated as verified evidence.
"""

from __future__ import annotations

import ipaddress
import logging
import re
from typing import Iterable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ddgs import DDGS
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "ref",
}


class SearchResult(BaseModel):
    """A single web search result used for source discovery."""

    title: str
    url: str
    snippet: str = ""
    source: str = ""
    query: str = ""
    normalized_url: str = Field(default="")


def extract_domain(url: str) -> str:
    """Return a clean lowercase hostname without a leading 'www.'."""
    try:
        host = (urlparse(url).hostname or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        return host
    except ValueError:
        return ""


def is_safe_http_url(url: str) -> bool:
    """Check that a URL uses http/https and is not obviously local or private.

    Note: browser.py also resolves DNS and validates every resolved IP address
    before opening a page. This check prevents obvious bad URLs earlier.
    """
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False

    if parsed.scheme not in {"http", "https"}:
        return False

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False

    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
        return False

    # Reject literal IP addresses that are loopback, private, link-local, etc.
    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        return True

    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def normalize_url(url: str) -> str:
    """Normalize a URL so near-duplicate links collapse to the same key."""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return url.strip().lower()

    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    # Remove default ports.
    if scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]

    path = re.sub(r"/+", "/", parsed.path or "/")
    if path != "/" and path.endswith("/"):
        path = path[:-1]

    # Drop common tracking parameters while keeping meaningful query strings.
    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    filtered_params.sort()
    query = urlencode(filtered_params)

    # Drop fragments (#section) so anchors to the same page deduplicate.
    return urlunparse((scheme, netloc, path, "", query, ""))


def deduplicate_results(results: Iterable[SearchResult]) -> list[SearchResult]:
    """Keep only the first occurrence of each normalized URL."""
    seen: set[str] = set()
    unique: list[SearchResult] = []
    for item in results:
        norm = item.normalized_url or normalize_url(item.url)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        unique.append(item.model_copy(update={"normalized_url": norm}))
    return unique


def search_web(
    query: str,
    max_results: int = 8,
    *,
    timeout: int = 15,
    ddgs_client: DDGS | None = None,
) -> list[SearchResult]:
    """Search DuckDuckGo for a single query and return deduplicated safe results."""
    clean_query = (query or "").strip()
    if not clean_query or max_results <= 0:
        return []

    raw_items: list[dict] = []
    try:
        client = ddgs_client if ddgs_client is not None else DDGS(timeout=timeout)
        results = client.text(clean_query, max_results=max_results)
        raw_items = list(results or [])
    except Exception as exc:
        logger.warning("Web search failed for query %r: %s", clean_query, type(exc).__name__)
        return []

    parsed_results: list[SearchResult] = []
    for item in raw_items:
        url = (item.get("href") or item.get("url") or "").strip()
        if not is_safe_http_url(url):
            continue
        title = (item.get("title") or "").strip() or extract_domain(url) or url
        snippet = (item.get("body") or item.get("snippet") or "").strip()
        source = extract_domain(url)
        norm = normalize_url(url)
        parsed_results.append(
            SearchResult(
                title=title,
                url=url,
                snippet=snippet,
                source=source,
                query=clean_query,
                normalized_url=norm,
            )
        )

    return deduplicate_results(parsed_results)


def search_multiple_queries(
    queries: list[str],
    max_results_per_query: int = 4,
    total_limit: int = 10,
    *,
    exclude_urls: set[str] | None = None,
    ddgs_client: DDGS | None = None,
) -> list[SearchResult]:
    """Run several search queries and merge results without duplicate URLs."""
    seen: set[str] = {normalize_url(u) for u in (exclude_urls or set()) if u}
    merged: list[SearchResult] = []

    for query in queries:
        if len(merged) >= total_limit:
            break
        batch = search_web(
            query,
            max_results=max_results_per_query,
            ddgs_client=ddgs_client,
        )
        for result in batch:
            norm = result.normalized_url or normalize_url(result.url)
            if norm in seen:
                continue
            seen.add(norm)
            merged.append(result)
            if len(merged) >= total_limit:
                break

    return merged

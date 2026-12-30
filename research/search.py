"""Web search module with multi-backend fallback, circuit breaker, and concurrency.

Why this module exists:
Before reading webpages, the agent needs candidate URLs to investigate.
DuckDuckGo's direct HTML endpoint frequently returns empty results or HTTP 202
challenges (`DDGSException`), so this module uses `ddgs` with a prioritized
multi-backend fallback chain (yahoo -> brave -> mojeek -> bing -> auto),
per-backend cooldowns (circuit breaker), short timeouts, and bounded parallel
execution across independent queries.

Important rule: Search snippets are used ONLY to decide which pages to visit.
They are NOT treated as verified evidence.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ddgs import DDGS
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Ordered by observed speed and reliability in live checks.
DEFAULT_SEARCH_BACKENDS: tuple[str, ...] = ("yahoo", "brave", "bing", "mojeek", "auto")
BACKEND_FAILURE_THRESHOLD = 2
BACKEND_COOLDOWN_SECONDS = 120.0
DEFAULT_SEARCH_TIMEOUT_SECONDS = 8
CACHE_TTL_SECONDS = 180.0

_SIMPLIFY_STOP_WORDS = {
    "the", "and", "for", "with", "from", "versus", "vs", "about", "what", "which",
    "how", "does", "are", "into", "over", "under", "between", "that", "this",
}

_STATE_LOCK = threading.Lock()
_BACKEND_FAILURES: dict[str, int] = {}
_BACKEND_OPEN_UNTIL: dict[str, float] = {}
_QUERY_CACHE: dict[tuple[str, int], tuple[float, list["SearchResult"]]] = {}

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


def reset_search_runtime_state() -> None:
    """Clear circuit-breaker counters and short-lived cache (handy for tests)."""
    with _STATE_LOCK:
        _BACKEND_FAILURES.clear()
        _BACKEND_OPEN_UNTIL.clear()
        _QUERY_CACHE.clear()


def _is_backend_available(backend: str) -> bool:
    now = time.monotonic()
    with _STATE_LOCK:
        open_until = _BACKEND_OPEN_UNTIL.get(backend, 0.0)
        if open_until > now:
            return False
        if open_until and open_until <= now:
            _BACKEND_OPEN_UNTIL.pop(backend, None)
            _BACKEND_FAILURES[backend] = 0
        return True


def _record_backend_success(backend: str) -> None:
    with _STATE_LOCK:
        _BACKEND_FAILURES[backend] = 0
        _BACKEND_OPEN_UNTIL.pop(backend, None)


def _record_backend_failure(backend: str, exc: Exception) -> None:
    with _STATE_LOCK:
        count = _BACKEND_FAILURES.get(backend, 0) + 1
        _BACKEND_FAILURES[backend] = count
        if count >= BACKEND_FAILURE_THRESHOLD:
            _BACKEND_OPEN_UNTIL[backend] = time.monotonic() + BACKEND_COOLDOWN_SECONDS
            logger.warning(
                "Search backend '%s' paused for %.0fs after %d consecutive failures (%s).",
                backend,
                BACKEND_COOLDOWN_SECONDS,
                count,
                type(exc).__name__,
            )


def _get_cached_results(key: tuple[str, int]) -> list[SearchResult] | None:
    now = time.monotonic()
    with _STATE_LOCK:
        entry = _QUERY_CACHE.get(key)
        if not entry:
            return None
        expires_at, data = entry
        if expires_at <= now:
            _QUERY_CACHE.pop(key, None)
            return None
        return [item.model_copy() for item in data]


def _set_cached_results(key: tuple[str, int], results: list[SearchResult]) -> None:
    with _STATE_LOCK:
        _QUERY_CACHE[key] = (
            time.monotonic() + CACHE_TTL_SECONDS,
            [item.model_copy() for item in results],
        )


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


def _parse_raw_items(raw_items: list[dict], clean_query: str) -> list[SearchResult]:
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


def _is_no_results_error(exc: Exception) -> bool:
    """Return True when ddgs raised DDGSException simply because zero hits matched."""
    return "no results" in str(exc).lower()


def _simplify_query(query: str) -> str | None:
    """Return a shorter 4-word keyword query when an overly specific query gets 0 hits."""
    words = [
        w
        for w in re.findall(r"[A-Za-z0-9-]+", query)
        if w.lower() not in _SIMPLIFY_STOP_WORDS and len(w) > 2
    ]
    if len(words) < 5:
        return None
    simplified = " ".join(words[:4])
    if simplified.lower() == query.strip().lower():
        return None
    return simplified


def _run_backend_chain(
    query: str,
    max_results: int,
    timeout: int,
    backends: tuple[str, ...],
) -> list[dict]:
    """Try healthy backends in order; never trip the breaker on empty result sets."""
    available_backends = [b for b in backends if _is_backend_available(b)]
    if not available_backends:
        # Avoid getting completely stuck if every backend hit cooldown simultaneously.
        available_backends = ["auto"]

    for backend in available_backends:
        try:
            client = DDGS(timeout=timeout)
            raw_items = list(client.text(query, max_results=max_results, backend=backend) or [])
            if raw_items:
                _record_backend_success(backend)
                return raw_items
            logger.debug("Search backend '%s' returned 0 results for %r.", backend, query)
        except Exception as exc:
            if _is_no_results_error(exc):
                # Normal empty-result miss — do NOT pause a healthy backend or sleep.
                logger.debug("Search backend '%s' had no results for %r.", backend, query)
                continue
            _record_backend_failure(backend, exc)
            logger.warning(
                "Search backend '%s' failed for query %r: %s",
                backend,
                query,
                type(exc).__name__,
            )
            time.sleep(0.25)

    return []


def search_web(
    query: str,
    max_results: int = 8,
    *,
    timeout: int = DEFAULT_SEARCH_TIMEOUT_SECONDS,
    backends: tuple[str, ...] = DEFAULT_SEARCH_BACKENDS,
    use_cache: bool = True,
    allow_query_simplify: bool = True,
    ddgs_client: DDGS | None = None,
) -> list[SearchResult]:
    """Search the web with backend fallback, circuit breaker, and caching."""
    clean_query = (query or "").strip()
    if not clean_query or max_results <= 0:
        return []

    cache_key = (clean_query.lower(), max_results)
    if use_cache and ddgs_client is None:
        cached = _get_cached_results(cache_key)
        if cached is not None:
            return cached

    # Injected mock/custom client path (used by unit tests).
    if ddgs_client is not None:
        try:
            raw_items = list(ddgs_client.text(clean_query, max_results=max_results) or [])
            return _parse_raw_items(raw_items, clean_query)
        except Exception as exc:
            logger.warning("Web search failed for query %r: %s", clean_query, type(exc).__name__)
            return []

    raw_items = _run_backend_chain(clean_query, max_results, timeout, backends)
    if not raw_items and allow_query_simplify:
        broader = _simplify_query(clean_query)
        if broader:
            logger.info("No hits for %r; retrying simplified query %r.", clean_query, broader)
            raw_items = _run_backend_chain(broader, max_results, timeout, backends)

    parsed = _parse_raw_items(raw_items, clean_query)
    if use_cache and parsed:
        _set_cached_results(cache_key, parsed)
    return parsed


def search_multiple_queries(
    queries: list[str],
    max_results_per_query: int = 4,
    total_limit: int = 10,
    *,
    exclude_urls: set[str] | None = None,
    max_workers: int = 3,
    ddgs_client: DDGS | None = None,
) -> list[SearchResult]:
    """Run deduplicated independent search queries concurrently and merge unique URLs."""
    clean_queries: list[str] = []
    seen_queries: set[str] = set()
    for q in queries:
        trimmed = (q or "").strip()
        key = trimmed.lower()
        if trimmed and key not in seen_queries:
            seen_queries.add(key)
            clean_queries.append(trimmed)
    if not clean_queries or total_limit <= 0:
        return []

    batches_by_index: dict[int, list[SearchResult]] = {}

    if ddgs_client is not None or len(clean_queries) == 1 or max_workers <= 1:
        for idx, query in enumerate(clean_queries):
            batches_by_index[idx] = search_web(
                query,
                max_results=max_results_per_query,
                ddgs_client=ddgs_client,
            )
    else:
        workers = min(max_workers, len(clean_queries))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {
                executor.submit(search_web, query, max_results_per_query): idx
                for idx, query in enumerate(clean_queries)
            }
            for future in as_completed(future_map):
                idx = future_map[future]
                try:
                    batches_by_index[idx] = future.result()
                except Exception as exc:
                    logger.warning("Parallel search task failed: %s", type(exc).__name__)
                    batches_by_index[idx] = []

    seen: set[str] = {normalize_url(u) for u in (exclude_urls or set()) if u}
    merged: list[SearchResult] = []
    # Merge in original query order for deterministic results.
    for idx in range(len(clean_queries)):
        for result in batches_by_index.get(idx, []):
            norm = result.normalized_url or normalize_url(result.url)
            if norm in seen:
                continue
            seen.add(norm)
            merged.append(result)
            if len(merged) >= total_limit:
                return merged

    return merged

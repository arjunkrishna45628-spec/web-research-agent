"""Unit tests for research/search.py."""

from __future__ import annotations

from research.search import (
    SearchResult,
    deduplicate_results,
    extract_domain,
    is_safe_http_url,
    normalize_url,
    search_multiple_queries,
    search_web,
)


class _FakeDDGS:
    def __init__(self, responses: dict[str, list[dict]]):
        self._responses = responses

    def text(self, query: str, max_results: int = 8):
        if query == "FAIL_QUERY":
            raise RuntimeError("Simulated search failure")
        return self._responses.get(query, [])[:max_results]


def test_normalize_url_strips_www_fragment_and_tracking():
    raw = "https://www.Example.org/article/ai/?utm_source=news&id=42&fbclid=abc#section-2"
    assert normalize_url(raw) == "https://example.org/article/ai?id=42"


def test_extract_domain():
    assert extract_domain("https://www.who.int/news/item") == "who.int"
    assert extract_domain("not-a-url") == ""


def test_is_safe_http_url_blocks_private_and_unsafe_schemes():
    assert is_safe_http_url("https://example.org/report")
    assert is_safe_http_url("http://who.int/data")
    assert not is_safe_http_url("file:///etc/passwd")
    assert not is_safe_http_url("javascript:alert(1)")
    assert not is_safe_http_url("http://localhost:8000")
    assert not is_safe_http_url("http://127.0.0.1/admin")
    assert not is_safe_http_url("http://192.168.1.5/router")
    assert not is_safe_http_url("http://10.0.0.1/internal")
    assert not is_safe_http_url("http://169.254.169.254/latest/meta-data/")


def test_deduplicate_results_removes_normalized_duplicates():
    items = [
        SearchResult(title="A", url="https://www.example.com/page/"),
        SearchResult(title="B", url="https://example.com/page?utm_campaign=x#top"),
        SearchResult(title="C", url="https://other.org/page"),
    ]
    unique = deduplicate_results(items)
    assert len(unique) == 2
    assert [u.title for u in unique] == ["A", "C"]


def test_search_web_handles_failure_and_filters_unsafe_urls():
    fake = _FakeDDGS(
        {
            "ai health": [
                {"title": "Local", "href": "http://127.0.0.1/secret", "body": "bad"},
                {"title": "Good", "href": "https://nih.gov/ai", "body": "snippet"},
                {"title": "Dup", "href": "https://www.nih.gov/ai/#top", "body": "dup"},
            ]
        }
    )
    results = search_web("ai health", max_results=5, ddgs_client=fake)
    assert len(results) == 1
    assert results[0].url == "https://nih.gov/ai"
    assert results[0].source == "nih.gov"

    failed = search_web("FAIL_QUERY", max_results=5, ddgs_client=fake)
    assert failed == []


def test_search_multiple_queries_respects_limit_and_dedupes():
    fake = _FakeDDGS(
        {
            "q1": [
                {"title": "One", "href": "https://one.org/a", "body": "s1"},
                {"title": "Two", "href": "https://two.org/b", "body": "s2"},
            ],
            "q2": [
                {"title": "Two dup", "href": "https://www.two.org/b/", "body": "dup"},
                {"title": "Three", "href": "https://three.org/c", "body": "s3"},
            ],
        }
    )
    merged = search_multiple_queries(["q1", "q2"], max_results_per_query=2, total_limit=3, ddgs_client=fake)
    assert [m.source for m in merged] == ["one.org", "two.org", "three.org"]


def test_search_backend_fallback_and_circuit_breaker(monkeypatch):
    from research import search as search_module

    search_module.reset_search_runtime_state()
    calls: list[str] = []

    class FakeDDGS:
        def __init__(self, timeout=8):
            self.timeout = timeout

        def text(self, query, max_results=8, backend="auto"):
            calls.append(backend)
            if backend == "yahoo":
                raise RuntimeError("TimeoutError: backend unavailable")
            if backend == "brave":
                return [{"title": "Hit", "href": "https://nih.gov/result", "body": "ok"}]
            return []

    monkeypatch.setattr(search_module, "DDGS", FakeDDGS)

    r1 = search_web("query one", max_results=3, use_cache=False)
    r2 = search_web("query two", max_results=3, use_cache=False)
    r3 = search_web("query three", max_results=3, use_cache=False)

    assert len(r1) == len(r2) == len(r3) == 1
    # First 2 queries try yahoo (fails -> opens breaker), 3rd skips yahoo straight to brave!
    assert calls == ["yahoo", "brave", "yahoo", "brave", "brave"]
    search_module.reset_search_runtime_state()


def test_no_results_does_not_trip_breaker_and_triggers_simplified_fallback(monkeypatch):
    from research import search as search_module

    search_module.reset_search_runtime_state()
    seen_queries: list[tuple[str, str]] = []

    class FakeDDGS:
        def __init__(self, timeout=8):
            self.timeout = timeout

        def text(self, query, max_results=8, backend="auto"):
            seen_queries.append((backend, query))
            # Original long query returns DDGSException: No results found on all backends.
            if "efficacy" in query:
                raise RuntimeError("DDGSException: No results found.")
            if backend == "yahoo":
                return [{"title": "Found", "href": "https://pubmed.ncbi.nlm.nih.gov/123", "body": "ok"}]
            return []

    monkeypatch.setattr(search_module, "DDGS", FakeDDGS)

    results = search_web(
        "topical retinoids versus oral isotretinoin efficacy",
        max_results=3,
        use_cache=False,
    )
    assert len(results) == 1
    assert results[0].source == "pubmed.ncbi.nlm.nih.gov"
    # Yahoo was NOT paused by "No results found." and answered the simplified query first!
    assert seen_queries[-1][0] == "yahoo"
    assert "efficacy" not in seen_queries[-1][1]
    search_module.reset_search_runtime_state()

"""Safe webpage and PDF fetching using HTTPX-first, pypdf, and Playwright fallback.

Why this hybrid strategy is used:
- Most articles, documentation, and government/medical pages are server-rendered
  HTML that httpx fetches concurrently in a fraction of a second.
- PDFs are downloaded directly via httpx and extracted with pypdf.
- Playwright Chromium is used ONLY when a page returns a thin JavaScript shell
  that needs real browser rendering. This cuts typical fetch time dramatically
  while preserving full JS-rendering support, SSRF safety, and robots.txt rules.

Security & ethics guarantees:
- Allows only http/https URLs.
- Resolves DNS and blocks localhost, private, link-local, multicast, and
  reserved IP addresses on both initial requests and every redirect.
- Checks robots.txt before visiting when reachable.
- Uses strict timeouts, size caps, and skips duplicate URLs.
- Never attempts to bypass logins, paywalls, CAPTCHAs, or encrypted PDFs.
"""

from __future__ import annotations

import io
import ipaddress
import logging
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import parse_qs, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from pydantic import BaseModel, Field

from research.search import extract_domain, is_safe_http_url, normalize_url

logger = logging.getLogger(__name__)

USER_AGENT = "AutonomousResearchAgent/1.0 (+https://github.com/; educational-research-bot)"
DEFAULT_TIMEOUT_MS = 15000
DEFAULT_HTTP_TIMEOUT_SECONDS = 8.0
DEFAULT_DOMAIN_DELAY_SECONDS = 0.35
MAX_HTML_BYTES = 2_000_000  # 2 MB HTML limit.
MAX_PDF_BYTES = 10_000_000  # 10 MB PDF download limit.
MAX_PDF_PAGES = 30
MAX_REDIRECTS = 5
PAGE_CACHE_TTL_SECONDS = 600.0
MIN_FAST_HTML_TEXT_CHARS = 350

_CACHE_LOCK = threading.Lock()
_PAGE_CACHE: dict[str, tuple[float, "FetchedPage"]] = {}

_TAG_STRIP_RE = re.compile(
    r"<(?:script|style|noscript|svg)[^>]*>.*?</(?:script|style|noscript|svg)>|<[^>]+>",
    re.IGNORECASE | re.DOTALL,
)
_JS_SHELL_RE = re.compile(
    r"(enable javascript|you need to enable javascript|id=[\"'](?:root|__next|app)[\"'])",
    re.IGNORECASE,
)


class FetchedPage(BaseModel):
    """Result of attempting to load a single webpage or PDF document."""

    url: str
    normalized_url: str
    final_url: str = ""
    title: str = ""
    html: str = ""
    is_pdf: bool = False
    pdf_text: str = ""
    pdf_metadata: dict[str, str] = Field(default_factory=dict)
    status_code: int | None = None
    success: bool = False
    error: str = ""
    fetched_at: str = ""
    fetch_method: str = ""


def reset_page_cache() -> None:
    """Clear the in-memory page cache (handy for unit tests)."""
    with _CACHE_LOCK:
        _PAGE_CACHE.clear()


def _get_cached_page(norm_url: str) -> FetchedPage | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _PAGE_CACHE.get(norm_url)
        if not entry:
            return None
        expires_at, page = entry
        if expires_at <= now:
            _PAGE_CACHE.pop(norm_url, None)
            return None
        return page.model_copy(deep=True)


def _store_cached_page(page: FetchedPage) -> None:
    if not page.success:
        return
    with _CACHE_LOCK:
        _PAGE_CACHE[page.normalized_url] = (
            time.monotonic() + PAGE_CACHE_TTL_SECONDS,
            page.model_copy(deep=True),
        )


def _is_ip_blocked(ip_text: str) -> bool:
    """Return True if an IP string points to a private, local, or reserved range."""
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str) -> tuple[bool, str]:
    """Validate URL scheme, hostname, and resolved DNS IP addresses."""
    if not is_safe_http_url(url):
        return False, "Blocked unsafe or non-public URL scheme/host."

    parsed = urlparse(url)
    hostname = (parsed.hostname or "").strip()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False, f"Could not resolve hostname: {hostname}"

    if not addr_info:
        return False, f"No network address found for hostname: {hostname}"

    for entry in addr_info:
        ip_text = entry[4][0]
        if _is_ip_blocked(ip_text):
            return False, f"Blocked private or internal IP address for host: {hostname}"

    return True, ""


def is_pdf_url(url: str) -> bool:
    """Detect likely PDF URLs from the path extension or query parameters."""
    if not url:
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False

    if (parsed.path or "").lower().endswith(".pdf"):
        return True

    params = parse_qs(parsed.query)
    for key in ("format", "type", "output", "ext"):
        if any(v.lower() == "pdf" for v in params.get(key, [])):
            return True
    return False


def _needs_browser_rendering(html: str) -> bool:
    """Heuristically decide whether HTTP-fetched HTML needs Playwright JS rendering."""
    if not html or len(html) < 200:
        return True
    visible = re.sub(r"\s+", " ", _TAG_STRIP_RE.sub(" ", html)).strip()
    if len(visible) < MIN_FAST_HTML_TEXT_CHARS:
        return True
    if _JS_SHELL_RE.search(html[:4000]) and len(visible) < 900:
        return True
    return False


def is_allowed_by_robots(
    url: str,
    cache: dict[str, RobotFileParser | None],
    *,
    timeout: float = 3.0,
) -> bool:
    """Check robots.txt politely for the target URL's origin."""
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    if origin not in cache:
        robots_url = f"{origin}/robots.txt"
        safe, _ = validate_public_url(robots_url)
        if not safe:
            cache[origin] = None
            return False

        parser = RobotFileParser()
        try:
            req = urllib.request.Request(
                robots_url,
                headers={"User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read(200_000).decode("utf-8", errors="ignore")
                parser.parse(body.splitlines())
                cache[origin] = parser
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                cache[origin] = None
                return False
            cache[origin] = None
            return True
        except Exception:
            cache[origin] = None
            return True

    parser = cache[origin]
    if parser is None:
        return True
    try:
        return parser.can_fetch(USER_AGENT, url)
    except Exception:
        return True


def _extract_pdf_bytes(pdf_bytes: bytes, url: str) -> tuple[str, dict[str, str], str]:
    """Extract text and safe metadata from raw PDF bytes using pypdf."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if not pdf_bytes:
        return "", {}, "Downloaded PDF file was empty."
    if not pdf_bytes.lstrip().startswith(b"%PDF-"):
        return "", {}, "Response did not contain a valid PDF header."

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except PdfReadError:
        return "", {}, "PDF file appears corrupted or unreadable."
    except Exception as exc:
        logger.warning("Unexpected PDF parse failure for %s: %s", url, type(exc).__name__)
        return "", {}, "Failed to parse PDF document."

    if reader.is_encrypted:
        return "", {}, "PDF is encrypted or password-protected (access not bypassed)."

    meta: dict[str, str] = {}
    doc_info = reader.metadata
    if doc_info:
        if getattr(doc_info, "title", None):
            meta["title"] = str(doc_info.title).strip()
        if getattr(doc_info, "author", None):
            meta["author"] = str(doc_info.author).strip()
        created = getattr(doc_info, "modification_date", None) or getattr(
            doc_info, "creation_date", None
        )
        if created:
            meta["published_date"] = str(created)[:10]

    page_texts: list[str] = []
    for page in reader.pages[:MAX_PDF_PAGES]:
        try:
            text = (page.extract_text() or "").strip()
            if text:
                page_texts.append(text)
        except Exception:
            continue

    combined = "\n\n".join(page_texts).strip()
    if not combined:
        return "", meta, "PDF contained no extractable text (it may be scanned images)."
    return combined, meta, ""


def _safe_http_stream_get(
    url: str,
    *,
    timeout_seconds: float,
    respect_robots: bool,
    robots_cache: dict[str, RobotFileParser | None],
    max_bytes: int,
    accept_header: str,
    http_client: httpx.Client | None = None,
) -> tuple[str, int | None, str, bytes, str]:
    """Perform a safe SSRF-checked streaming GET following up to MAX_REDIRECTS.

    Returns:
        (final_url, status_code, content_type, body_bytes, error_message)
    """
    current_url = url
    status_code: int | None = None
    owns_client = http_client is None
    client = http_client or httpx.Client(
        timeout=httpx.Timeout(timeout_seconds),
        headers={"User-Agent": USER_AGENT, "Accept": accept_header},
        follow_redirects=False,
    )

    try:
        for _ in range(MAX_REDIRECTS + 1):
            is_safe, reason = validate_public_url(current_url)
            if not is_safe:
                return current_url, status_code, "", b"", reason

            if respect_robots and not is_allowed_by_robots(current_url, robots_cache):
                return (
                    current_url,
                    status_code,
                    "",
                    b"",
                    "Skipped because robots.txt disallows automated access.",
                )

            with client.stream("GET", current_url) as response:
                status_code = response.status_code
                content_type = (response.headers.get("content-type", "") or "").lower()

                if status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location", "").strip()
                    if not location:
                        return (
                            current_url,
                            status_code,
                            content_type,
                            b"",
                            "Redirect response had no Location header.",
                        )
                    current_url = urljoin(current_url, location)
                    continue

                if status_code in {401, 403, 407, 429}:
                    return (
                        current_url,
                        status_code,
                        content_type,
                        b"",
                        f"Access restricted or rate-limited (HTTP {status_code}).",
                    )
                if status_code >= 400:
                    return (
                        current_url,
                        status_code,
                        content_type,
                        b"",
                        f"Server returned HTTP {status_code}.",
                    )

                content_length = response.headers.get("content-length", "").strip()
                if content_length.isdigit() and int(content_length) > max_bytes:
                    return (
                        current_url,
                        status_code,
                        content_type,
                        b"",
                        f"Document exceeded maximum download limit ({max_bytes // 1_000_000} MB).",
                    )

                chunks: list[bytes] = []
                total_bytes = 0
                for chunk in response.iter_bytes():
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        return (
                            current_url,
                            status_code,
                            content_type,
                            b"",
                            f"Document exceeded maximum download limit ({max_bytes // 1_000_000} MB).",
                        )
                    chunks.append(chunk)
                return current_url, status_code, content_type, b"".join(chunks), ""

        return current_url, status_code, "", b"", "Too many redirects."
    except httpx.TimeoutException:
        return current_url, status_code, "", b"", f"Request timed out after {timeout_seconds:.0f}s."
    except httpx.HTTPError as exc:
        logger.warning("HTTP fetch error for %s: %s", url, type(exc).__name__)
        return current_url, status_code, "", b"", f"Failed to fetch URL ({type(exc).__name__})."
    finally:
        if owns_client:
            client.close()


def fetch_pdf_page(
    url: str,
    *,
    timeout_seconds: float = 15.0,
    respect_robots: bool = True,
    robots_cache: dict[str, RobotFileParser | None] | None = None,
    max_bytes: int = MAX_PDF_BYTES,
    http_client: httpx.Client | None = None,
) -> FetchedPage:
    """Safely download a PDF via httpx and extract text using pypdf."""
    norm = normalize_url(url)
    fetched_at = datetime.now(timezone.utc).isoformat()
    cache = robots_cache if robots_cache is not None else {}

    final_url, status_code, _ctype, pdf_bytes, err = _safe_http_stream_get(
        url,
        timeout_seconds=timeout_seconds,
        respect_robots=respect_robots,
        robots_cache=cache,
        max_bytes=max_bytes,
        accept_header="application/pdf,*/*;q=0.5",
        http_client=http_client,
    )
    if err:
        return FetchedPage(
            url=url,
            normalized_url=norm,
            final_url=final_url,
            is_pdf=True,
            status_code=status_code,
            success=False,
            error=err if err.startswith(("PDF", "Skipped", "Blocked", "Access", "Server", "Document", "Too many", "Redirect", "Request", "Failed")) else f"PDF error: {err}",
            fetched_at=fetched_at,
            fetch_method="httpx_pdf",
        )

    text, meta, parse_error = _extract_pdf_bytes(pdf_bytes, final_url)
    if parse_error:
        return FetchedPage(
            url=url,
            normalized_url=norm,
            final_url=final_url,
            title=meta.get("title", ""),
            is_pdf=True,
            pdf_metadata=meta,
            status_code=status_code,
            success=False,
            error=parse_error,
            fetched_at=fetched_at,
            fetch_method="httpx_pdf",
        )

    fallback_title = meta.get("title") or urlparse(final_url).path.rsplit("/", 1)[-1] or extract_domain(url)
    result = FetchedPage(
        url=url,
        normalized_url=norm,
        final_url=final_url,
        title=fallback_title,
        is_pdf=True,
        pdf_text=text,
        pdf_metadata=meta,
        status_code=status_code,
        success=True,
        fetched_at=fetched_at,
        fetch_method="httpx_pdf",
    )
    _store_cached_page(result)
    return result


def fetch_html_fast(
    url: str,
    *,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    respect_robots: bool = True,
    robots_cache: dict[str, RobotFileParser | None] | None = None,
    http_client: httpx.Client | None = None,
) -> tuple[FetchedPage, bool]:
    """Fast HTTPX fetch for HTML (automatically handles PDF responses too).

    Returns:
        (fetched_page, needs_playwright_fallback)
    """
    norm = normalize_url(url)
    fetched_at = datetime.now(timezone.utc).isoformat()
    cache = robots_cache if robots_cache is not None else {}

    final_url, status_code, ctype, raw_bytes, err = _safe_http_stream_get(
        url,
        timeout_seconds=timeout_seconds,
        respect_robots=respect_robots,
        robots_cache=cache,
        max_bytes=MAX_PDF_BYTES,
        accept_header="text/html,application/xhtml+xml,application/pdf;q=0.8,*/*;q=0.5",
        http_client=http_client,
    )
    if err:
        return (
            FetchedPage(
                url=url,
                normalized_url=norm,
                final_url=final_url,
                status_code=status_code,
                success=False,
                error=err,
                fetched_at=fetched_at,
                fetch_method="httpx_html",
            ),
            False,
        )

    # Server returned a PDF without ".pdf" in the URL.
    if "application/pdf" in ctype or raw_bytes.lstrip().startswith(b"%PDF-"):
        text, meta, parse_error = _extract_pdf_bytes(raw_bytes, final_url)
        if parse_error:
            return (
                FetchedPage(
                    url=url,
                    normalized_url=norm,
                    final_url=final_url,
                    title=meta.get("title", ""),
                    is_pdf=True,
                    pdf_metadata=meta,
                    status_code=status_code,
                    success=False,
                    error=parse_error,
                    fetched_at=fetched_at,
                    fetch_method="httpx_pdf",
                ),
                False,
            )
        title = meta.get("title") or urlparse(final_url).path.rsplit("/", 1)[-1] or extract_domain(url)
        page = FetchedPage(
            url=url,
            normalized_url=norm,
            final_url=final_url,
            title=title,
            is_pdf=True,
            pdf_text=text,
            pdf_metadata=meta,
            status_code=status_code,
            success=True,
            fetched_at=fetched_at,
            fetch_method="httpx_pdf",
        )
        _store_cached_page(page)
        return page, False

    html = raw_bytes[:MAX_HTML_BYTES].decode("utf-8", errors="ignore")
    if _needs_browser_rendering(html):
        # Signal caller to render with Playwright Chromium.
        return (
            FetchedPage(
                url=url,
                normalized_url=norm,
                final_url=final_url,
                html=html,
                status_code=status_code,
                success=False,
                error="Page appears to require JavaScript rendering.",
                fetched_at=fetched_at,
                fetch_method="httpx_html",
            ),
            True,
        )

    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else ""
    page = FetchedPage(
        url=url,
        normalized_url=norm,
        final_url=final_url,
        title=title,
        html=html,
        status_code=status_code,
        success=True,
        fetched_at=fetched_at,
        fetch_method="httpx_html",
    )
    _store_cached_page(page)
    return page, False


def _fetch_with_playwright(
    urls: list[str],
    *,
    timeout_ms: int,
    respect_robots: bool,
    robots_cache: dict[str, RobotFileParser | None],
    domain_delay_seconds: float,
) -> list[FetchedPage]:
    """Fallback browser renderer invoked ONLY for JS-heavy HTML pages."""
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright

    output: list[FetchedPage] = []
    last_domain_visit: dict[str, float] = {}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=USER_AGENT,
            ignore_https_errors=False,
            java_script_enabled=True,
        )

        def _route_handler(route) -> None:
            request = route.request
            if request.resource_type in {"image", "media", "font"}:
                route.abort()
                return
            if not is_safe_http_url(request.url):
                route.abort()
                return
            route.continue_()

        context.route("**/*", _route_handler)

        try:
            for url in urls:
                norm = normalize_url(url)
                fetched_at = datetime.now(timezone.utc).isoformat()

                is_safe, reason = validate_public_url(url)
                if not is_safe:
                    output.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error=reason,
                            fetched_at=fetched_at,
                            fetch_method="playwright",
                        )
                    )
                    continue

                if respect_robots and not is_allowed_by_robots(url, robots_cache):
                    output.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error="Skipped because robots.txt disallows automated access.",
                            fetched_at=fetched_at,
                            fetch_method="playwright",
                        )
                    )
                    continue

                domain = extract_domain(url)
                prev_time = last_domain_visit.get(domain)
                if prev_time is not None:
                    elapsed = time.monotonic() - prev_time
                    if elapsed < domain_delay_seconds:
                        time.sleep(domain_delay_seconds - elapsed)
                last_domain_visit[domain] = time.monotonic()

                page = context.new_page()
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                    status_code = response.status if response else None
                    content_type = (response.headers.get("content-type", "") if response else "").lower()

                    if "application/pdf" in content_type or is_pdf_url(page.url):
                        pdf_page = fetch_pdf_page(
                            page.url or url,
                            timeout_seconds=max(5.0, timeout_ms / 1000.0),
                            respect_robots=respect_robots,
                            robots_cache=robots_cache,
                        ).model_copy(update={"url": url, "normalized_url": norm})
                        output.append(pdf_page)
                        continue

                    if status_code is not None and status_code in {401, 403, 407, 429}:
                        output.append(
                            FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Access restricted or rate-limited (HTTP {status_code}).",
                                fetched_at=fetched_at,
                                fetch_method="playwright",
                            )
                        )
                        continue
                    if status_code is not None and status_code >= 400:
                        output.append(
                            FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Website returned HTTP {status_code}.",
                                fetched_at=fetched_at,
                                fetch_method="playwright",
                            )
                        )
                        continue

                    final_safe, final_reason = validate_public_url(page.url)
                    if not final_safe:
                        output.append(
                            FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Redirect blocked: {final_reason}",
                                fetched_at=fetched_at,
                                fetch_method="playwright",
                            )
                        )
                        continue

                    try:
                        page.wait_for_load_state("networkidle", timeout=2000)
                    except PlaywrightTimeoutError:
                        pass

                    html = page.content()
                    if len(html.encode("utf-8", errors="ignore")) > MAX_HTML_BYTES:
                        html = html[:MAX_HTML_BYTES]
                    rendered = FetchedPage(
                        url=url,
                        normalized_url=norm,
                        final_url=page.url,
                        title=(page.title() or "").strip(),
                        html=html,
                        status_code=status_code,
                        success=True,
                        fetched_at=fetched_at,
                        fetch_method="playwright",
                    )
                    _store_cached_page(rendered)
                    output.append(rendered)
                except PlaywrightTimeoutError:
                    output.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error=f"Page load timed out after {timeout_ms} ms.",
                            fetched_at=fetched_at,
                            fetch_method="playwright",
                        )
                    )
                except PlaywrightError as exc:
                    if "download is starting" in str(exc).lower():
                        output.append(
                            fetch_pdf_page(
                                url,
                                timeout_seconds=max(5.0, timeout_ms / 1000.0),
                                respect_robots=respect_robots,
                                robots_cache=robots_cache,
                            )
                        )
                    else:
                        logger.warning("Playwright error for %s: %s", url, type(exc).__name__)
                        output.append(
                            FetchedPage(
                                url=url,
                                normalized_url=norm,
                                success=False,
                                error="Failed to load webpage in browser.",
                                fetched_at=fetched_at,
                                fetch_method="playwright",
                            )
                        )
                finally:
                    page.close()
        finally:
            context.close()
            browser.close()

    return output


def fetch_pages(
    urls: list[str],
    *,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    max_pages: int = 6,
    respect_robots: bool = True,
    domain_delay_seconds: float = DEFAULT_DOMAIN_DELAY_SECONDS,
    already_visited: set[str] | None = None,
    use_cache: bool = True,
    max_workers: int = 4,
) -> list[FetchedPage]:
    """Fetch documents using Cache -> HTTPX (PDF/HTML concurrent) -> Playwright fallback.

    Individual failures are preserved with `success=False` and an explanatory
    `error` so they appear in `failed_urls` and are never silently dropped.
    """
    visited: set[str] = {normalize_url(u) for u in (already_visited or set()) if u}
    robots_cache: dict[str, RobotFileParser | None] = {}

    candidates: list[str] = []
    for raw_url in urls:
        clean_url = (raw_url or "").strip()
        if not clean_url:
            continue
        norm = normalize_url(clean_url)
        if norm in visited:
            continue
        visited.add(norm)
        candidates.append(clean_url)
        if len(candidates) >= max_pages:
            break

    if not candidates:
        return []

    results_by_norm: dict[str, FetchedPage] = {}
    to_fetch: list[str] = []

    for url in candidates:
        norm = normalize_url(url)
        if use_cache:
            cached = _get_cached_page(norm)
            if cached is not None:
                results_by_norm[norm] = cached.model_copy(update={"url": url, "fetch_method": "cache"})
                continue
        to_fetch.append(url)

    js_fallback_urls: list[str] = []

    if to_fetch:
        fast_timeout = min(max(4.0, timeout_ms / 1000.0), DEFAULT_HTTP_TIMEOUT_SECONDS + 2.0)

        def _fetch_one(target_url: str) -> tuple[str, FetchedPage, bool]:
            if is_pdf_url(target_url):
                return (
                    target_url,
                    fetch_pdf_page(
                        target_url,
                        timeout_seconds=max(10.0, timeout_ms / 1000.0),
                        respect_robots=respect_robots,
                        robots_cache=robots_cache,
                    ),
                    False,
                )
            page_obj, needs_pw = fetch_html_fast(
                target_url,
                timeout_seconds=fast_timeout,
                respect_robots=respect_robots,
                robots_cache=robots_cache,
            )
            return target_url, page_obj, needs_pw

        workers = min(max_workers, len(to_fetch))
        if workers <= 1:
            for target_url in to_fetch:
                u, page_obj, needs_pw = _fetch_one(target_url)
                results_by_norm[normalize_url(u)] = page_obj
                if needs_pw:
                    js_fallback_urls.append(u)
        else:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = [executor.submit(_fetch_one, u) for u in to_fetch]
                for future in as_completed(futures):
                    u, page_obj, needs_pw = future.result()
                    results_by_norm[normalize_url(u)] = page_obj
                    if needs_pw:
                        js_fallback_urls.append(u)

    # Launch Playwright ONLY if at least one page returned a JS shell.
    if js_fallback_urls:
        rendered_pages = _fetch_with_playwright(
            js_fallback_urls,
            timeout_ms=timeout_ms,
            respect_robots=respect_robots,
            robots_cache=robots_cache,
            domain_delay_seconds=domain_delay_seconds,
        )
        for rp in rendered_pages:
            results_by_norm[rp.normalized_url] = rp

    return [
        results_by_norm[normalize_url(u)]
        for u in candidates
        if normalize_url(u) in results_by_norm
    ]


def fetch_page(url: str, *, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> FetchedPage:
    """Convenience wrapper to fetch a single webpage or PDF safely."""
    pages = fetch_pages([url], timeout_ms=timeout_ms, max_pages=1)
    if pages:
        return pages[0]
    return FetchedPage(
        url=url,
        normalized_url=normalize_url(url),
        success=False,
        error="No valid URL provided.",
        fetched_at=datetime.now(timezone.utc).isoformat(),
    )

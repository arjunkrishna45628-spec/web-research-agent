"""Safe webpage and PDF fetching using Playwright and httpx + pypdf.

Why both Playwright and httpx/pypdf are used:
- Modern HTML pages often render content via JavaScript, which Playwright
  Chromium handles reliably.
- PDF documents cannot be rendered as normal DOM HTML by Playwright, so PDF
  URLs are detected up front, downloaded safely via httpx (with full redirect
  SSRF validation and size limits), and parsed into text with pypdf.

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
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import parse_qs, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from pydantic import BaseModel, Field

from research.search import extract_domain, is_safe_http_url, normalize_url

logger = logging.getLogger(__name__)

USER_AGENT = "AutonomousResearchAgent/1.0 (+https://github.com/; educational-research-bot)"
DEFAULT_TIMEOUT_MS = 15000
DEFAULT_DOMAIN_DELAY_SECONDS = 0.4
MAX_HTML_BYTES = 2_000_000  # 2 MB HTML limit.
MAX_PDF_BYTES = 10_000_000  # 10 MB PDF download limit.
MAX_PDF_PAGES = 30
MAX_PDF_REDIRECTS = 5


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

    path_lower = (parsed.path or "").lower()
    if path_lower.endswith(".pdf"):
        return True

    params = parse_qs(parsed.query)
    for key in ("format", "type", "output", "ext"):
        values = [v.lower() for v in params.get(key, [])]
        if "pdf" in values:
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
    """Extract text and safe metadata from raw PDF bytes using pypdf.

    Returns:
        (text, metadata_dict, error_message)
    """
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

    current_url = url
    status_code: int | None = None
    owns_client = http_client is None
    client = http_client or httpx.Client(
        timeout=httpx.Timeout(timeout_seconds),
        headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*;q=0.5"},
        follow_redirects=False,
    )

    try:
        for _redirect_step in range(MAX_PDF_REDIRECTS + 1):
            is_safe, reason = validate_public_url(current_url)
            if not is_safe:
                return FetchedPage(
                    url=url,
                    normalized_url=norm,
                    final_url=current_url,
                    is_pdf=True,
                    success=False,
                    error=reason,
                    fetched_at=fetched_at,
                )

            if respect_robots and not is_allowed_by_robots(current_url, cache):
                return FetchedPage(
                    url=url,
                    normalized_url=norm,
                    final_url=current_url,
                    is_pdf=True,
                    success=False,
                    error="Skipped because robots.txt disallows automated access.",
                    fetched_at=fetched_at,
                )

            with client.stream("GET", current_url) as response:
                status_code = response.status_code
                if status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location", "").strip()
                    if not location:
                        return FetchedPage(
                            url=url,
                            normalized_url=norm,
                            final_url=current_url,
                            is_pdf=True,
                            status_code=status_code,
                            success=False,
                            error="PDF redirect response had no Location header.",
                            fetched_at=fetched_at,
                        )
                    current_url = urljoin(current_url, location)
                    continue

                if status_code in {401, 403, 407, 429}:
                    return FetchedPage(
                        url=url,
                        normalized_url=norm,
                        final_url=current_url,
                        is_pdf=True,
                        status_code=status_code,
                        success=False,
                        error=f"PDF access restricted or rate-limited (HTTP {status_code}).",
                        fetched_at=fetched_at,
                    )
                if status_code >= 400:
                    return FetchedPage(
                        url=url,
                        normalized_url=norm,
                        final_url=current_url,
                        is_pdf=True,
                        status_code=status_code,
                        success=False,
                        error=f"PDF server returned HTTP {status_code}.",
                        fetched_at=fetched_at,
                    )

                content_length = response.headers.get("content-length", "").strip()
                if content_length.isdigit() and int(content_length) > max_bytes:
                    return FetchedPage(
                        url=url,
                        normalized_url=norm,
                        final_url=current_url,
                        is_pdf=True,
                        status_code=status_code,
                        success=False,
                        error=f"PDF exceeded maximum download limit ({max_bytes // 1_000_000} MB).",
                        fetched_at=fetched_at,
                    )

                chunks: list[bytes] = []
                total_bytes = 0
                for chunk in response.iter_bytes():
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        return FetchedPage(
                            url=url,
                            normalized_url=norm,
                            final_url=current_url,
                            is_pdf=True,
                            status_code=status_code,
                            success=False,
                            error=f"PDF exceeded maximum download limit ({max_bytes // 1_000_000} MB).",
                            fetched_at=fetched_at,
                        )
                    chunks.append(chunk)
                pdf_bytes = b"".join(chunks)
                break
        else:
            return FetchedPage(
                url=url,
                normalized_url=norm,
                final_url=current_url,
                is_pdf=True,
                status_code=status_code,
                success=False,
                error="Too many redirects while downloading PDF.",
                fetched_at=fetched_at,
            )
    except httpx.TimeoutException:
        return FetchedPage(
            url=url,
            normalized_url=norm,
            is_pdf=True,
            success=False,
            error=f"PDF download timed out after {timeout_seconds:.0f}s.",
            fetched_at=fetched_at,
        )
    except httpx.HTTPError as exc:
        logger.warning("PDF download error for %s: %s", url, type(exc).__name__)
        return FetchedPage(
            url=url,
            normalized_url=norm,
            is_pdf=True,
            success=False,
            error=f"Failed to download PDF ({type(exc).__name__}).",
            fetched_at=fetched_at,
        )
    finally:
        if owns_client:
            client.close()

    text, meta, parse_error = _extract_pdf_bytes(pdf_bytes, current_url)
    if parse_error:
        return FetchedPage(
            url=url,
            normalized_url=norm,
            final_url=current_url,
            title=meta.get("title", ""),
            is_pdf=True,
            pdf_metadata=meta,
            status_code=status_code,
            success=False,
            error=parse_error,
            fetched_at=fetched_at,
        )

    fallback_title = meta.get("title") or urlparse(current_url).path.rsplit("/", 1)[-1] or extract_domain(url)
    return FetchedPage(
        url=url,
        normalized_url=norm,
        final_url=current_url,
        title=fallback_title,
        is_pdf=True,
        pdf_text=text,
        pdf_metadata=meta,
        status_code=status_code,
        success=True,
        fetched_at=fetched_at,
    )


def fetch_pages(
    urls: list[str],
    *,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    max_pages: int = 6,
    respect_robots: bool = True,
    domain_delay_seconds: float = DEFAULT_DOMAIN_DELAY_SECONDS,
    already_visited: set[str] | None = None,
) -> list[FetchedPage]:
    """Fetch HTML webpages (Playwright) and PDF documents (httpx + pypdf).

    PDF URLs are detected up front before Playwright runs. Individual failures
    are returned with `success=False` and an explanatory `error` so they are
    preserved in `failed_urls` and never silently dropped.
    """
    visited: set[str] = {normalize_url(u) for u in (already_visited or set()) if u}
    robots_cache: dict[str, RobotFileParser | None] = {}
    last_domain_visit: dict[str, float] = {}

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
    html_candidates: list[str] = []

    # Step 1: Route obvious PDF URLs straight to httpx + pypdf (skip Playwright).
    for url in candidates:
        if is_pdf_url(url):
            page_result = fetch_pdf_page(
                url,
                timeout_seconds=max(5.0, timeout_ms / 1000.0),
                respect_robots=respect_robots,
                robots_cache=robots_cache,
            )
            results_by_norm[normalize_url(url)] = page_result
        else:
            html_candidates.append(url)

    # Step 2: Fetch remaining URLs with a single Playwright Chromium session.
    if html_candidates:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=USER_AGENT,
                ignore_https_errors=False,
                java_script_enabled=True,
            )

            def _route_handler(route) -> None:
                request = route.request
                req_url = request.url
                if request.resource_type in {"image", "media", "font"}:
                    route.abort()
                    return
                if not is_safe_http_url(req_url):
                    route.abort()
                    return
                route.continue_()

            context.route("**/*", _route_handler)

            try:
                for url in html_candidates:
                    norm = normalize_url(url)
                    fetched_at = datetime.now(timezone.utc).isoformat()

                    is_safe, reason = validate_public_url(url)
                    if not is_safe:
                        results_by_norm[norm] = FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error=reason,
                            fetched_at=fetched_at,
                        )
                        continue

                    if respect_robots and not is_allowed_by_robots(url, robots_cache):
                        results_by_norm[norm] = FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error="Skipped because robots.txt disallows automated access.",
                            fetched_at=fetched_at,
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
                        content_type = (
                            (response.headers.get("content-type", "") if response else "")
                            .lower()
                        )

                        # Handle URLs without ".pdf" that still return application/pdf.
                        if "application/pdf" in content_type or is_pdf_url(page.url):
                            target = page.url or url
                            results_by_norm[norm] = fetch_pdf_page(
                                target,
                                timeout_seconds=max(5.0, timeout_ms / 1000.0),
                                respect_robots=respect_robots,
                                robots_cache=robots_cache,
                            ).model_copy(update={"url": url, "normalized_url": norm})
                            continue

                        if status_code is not None and status_code in {401, 403, 407, 429}:
                            results_by_norm[norm] = FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Access restricted or rate-limited (HTTP {status_code}).",
                                fetched_at=fetched_at,
                            )
                            continue
                        if status_code is not None and status_code >= 400:
                            results_by_norm[norm] = FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Website returned HTTP {status_code}.",
                                fetched_at=fetched_at,
                            )
                            continue

                        final_safe, final_reason = validate_public_url(page.url)
                        if not final_safe:
                            results_by_norm[norm] = FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Redirect blocked: {final_reason}",
                                fetched_at=fetched_at,
                            )
                            continue

                        try:
                            page.wait_for_load_state("networkidle", timeout=2000)
                        except PlaywrightTimeoutError:
                            pass

                        html = page.content()
                        if len(html.encode("utf-8", errors="ignore")) > MAX_HTML_BYTES:
                            html = html[:MAX_HTML_BYTES]
                        title = (page.title() or "").strip()

                        results_by_norm[norm] = FetchedPage(
                            url=url,
                            normalized_url=norm,
                            final_url=page.url,
                            title=title,
                            html=html,
                            status_code=status_code,
                            success=True,
                            fetched_at=fetched_at,
                        )
                    except PlaywrightTimeoutError:
                        results_by_norm[norm] = FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error=f"Page load timed out after {timeout_ms} ms.",
                            fetched_at=fetched_at,
                        )
                    except PlaywrightError as exc:
                        # Playwright raises "Download is starting" when navigating directly to PDFs.
                        if "download is starting" in str(exc).lower():
                            results_by_norm[norm] = fetch_pdf_page(
                                url,
                                timeout_seconds=max(5.0, timeout_ms / 1000.0),
                                respect_robots=respect_robots,
                                robots_cache=robots_cache,
                            )
                        else:
                            logger.warning("Playwright error for %s: %s", url, type(exc).__name__)
                            results_by_norm[norm] = FetchedPage(
                                url=url,
                                normalized_url=norm,
                                success=False,
                                error="Failed to load webpage in browser.",
                                fetched_at=fetched_at,
                            )
                    finally:
                        page.close()
            finally:
                context.close()
                browser.close()

    return [results_by_norm[normalize_url(u)] for u in candidates if normalize_url(u) in results_by_norm]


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

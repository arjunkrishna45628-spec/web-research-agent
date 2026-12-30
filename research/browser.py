"""Safe webpage fetching using Playwright.

Why Playwright is used:
Many modern websites render their main text with JavaScript after loading.
A plain HTTP request misses that text, whereas a headless Chromium browser
renders the page properly so BeautifulSoup can extract the real article.

Security & ethics guarantees:
- Allows only http/https URLs.
- Resolves DNS and blocks localhost, private, link-local, multicast, and
  reserved IP addresses (protecting against SSRF attacks).
- Also validates every redirect/sub-request made inside the browser page.
- Checks robots.txt before visiting when reachable.
- Uses strict timeouts and skips duplicate URLs.
- Never attempts to bypass logins, paywalls, CAPTCHAs, or access controls.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from pydantic import BaseModel

from research.search import extract_domain, is_safe_http_url, normalize_url

logger = logging.getLogger(__name__)

USER_AGENT = "AutonomousResearchAgent/1.0 (+https://github.com/; educational-research-bot)"
DEFAULT_TIMEOUT_MS = 20000
DEFAULT_DOMAIN_DELAY_SECONDS = 0.75
MAX_HTML_BYTES = 2_500_000  # 2.5 MB limit to avoid runaway memory usage.


class FetchedPage(BaseModel):
    """Result of attempting to load a single webpage."""

    url: str
    normalized_url: str
    final_url: str = ""
    title: str = ""
    html: str = ""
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


def is_allowed_by_robots(
    url: str,
    cache: dict[str, RobotFileParser | None],
    *,
    timeout: float = 5.0,
) -> bool:
    """Check robots.txt politely for the target URL's origin.

    If robots.txt cannot be reached or returns 404, crawling is generally allowed.
    If robots.txt explicitly disallows our user-agent, we respect it and skip.
    """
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
                # Only honor standard robots text responses under 200 KB.
                body = resp.read(200_000).decode("utf-8", errors="ignore")
                parser.parse(body.splitlines())
                cache[origin] = parser
        except urllib.error.HTTPError as exc:
            # 404 means no robots.txt restrictions published.
            if exc.code in {401, 403}:
                cache[origin] = None
                return False
            cache[origin] = None
            return True
        except Exception:
            # Do not block on transient robots.txt errors, just cache None.
            cache[origin] = None
            return True

    parser = cache[origin]
    if parser is None:
        return True
    try:
        return parser.can_fetch(USER_AGENT, url)
    except Exception:
        return True


def fetch_pages(
    urls: list[str],
    *,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    max_pages: int = 6,
    respect_robots: bool = True,
    domain_delay_seconds: float = DEFAULT_DOMAIN_DELAY_SECONDS,
    already_visited: set[str] | None = None,
) -> list[FetchedPage]:
    """Open multiple URLs with Playwright Chromium and return rendered HTML.

    Failures on individual pages are captured in FetchedPage.error so the rest
    of the research pipeline keeps running smoothly.
    """
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright

    visited: set[str] = {normalize_url(u) for u in (already_visited or set()) if u}
    robots_cache: dict[str, RobotFileParser | None] = {}
    last_domain_visit: dict[str, float] = {}
    results: list[FetchedPage] = []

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

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=USER_AGENT,
            ignore_https_errors=False,
            java_script_enabled=True,
        )

        # Block requests to private/internal networks and heavy binary assets.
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
            for url in candidates:
                norm = normalize_url(url)
                fetched_at = datetime.now(timezone.utc).isoformat()

                is_safe, reason = validate_public_url(url)
                if not is_safe:
                    results.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error=reason,
                            fetched_at=fetched_at,
                        )
                    )
                    continue

                if respect_robots and not is_allowed_by_robots(url, robots_cache):
                    results.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error="Skipped because robots.txt disallows automated access.",
                            fetched_at=fetched_at,
                        )
                    )
                    continue

                # Gentle per-domain delay to respect site rate limits.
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

                    # Do not try to bypass auth walls, forbidden responses, or rate limits.
                    if status_code is not None and status_code in {401, 403, 407, 429}:
                        results.append(
                            FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Access restricted or rate-limited (HTTP {status_code}).",
                                fetched_at=fetched_at,
                            )
                        )
                        continue
                    if status_code is not None and status_code >= 400:
                        results.append(
                            FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Website returned HTTP {status_code}.",
                                fetched_at=fetched_at,
                            )
                        )
                        continue

                    # Re-check final URL after any HTTP redirect.
                    final_safe, final_reason = validate_public_url(page.url)
                    if not final_safe:
                        results.append(
                            FetchedPage(
                                url=url,
                                normalized_url=norm,
                                final_url=page.url,
                                status_code=status_code,
                                success=False,
                                error=f"Redirect blocked: {final_reason}",
                                fetched_at=fetched_at,
                            )
                        )
                        continue

                    # Give client-side JS a brief window to finish rendering article text.
                    try:
                        page.wait_for_load_state("networkidle", timeout=4000)
                    except PlaywrightTimeoutError:
                        pass

                    html = page.content()
                    if len(html.encode("utf-8", errors="ignore")) > MAX_HTML_BYTES:
                        html = html[:MAX_HTML_BYTES]
                    title = (page.title() or "").strip()

                    results.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            final_url=page.url,
                            title=title,
                            html=html,
                            status_code=status_code,
                            success=True,
                            fetched_at=fetched_at,
                        )
                    )
                except PlaywrightTimeoutError:
                    results.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error=f"Page load timed out after {timeout_ms} ms.",
                            fetched_at=fetched_at,
                        )
                    )
                except PlaywrightError as exc:
                    logger.warning("Playwright error for %s: %s", url, type(exc).__name__)
                    results.append(
                        FetchedPage(
                            url=url,
                            normalized_url=norm,
                            success=False,
                            error="Failed to load webpage in browser.",
                            fetched_at=fetched_at,
                        )
                    )
                finally:
                    page.close()
        finally:
            context.close()
            browser.close()

    return results


def fetch_page(url: str, *, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> FetchedPage:
    """Convenience wrapper to fetch a single webpage safely."""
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

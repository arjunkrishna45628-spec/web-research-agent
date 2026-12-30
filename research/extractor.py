"""HTML extraction module using BeautifulSoup.

Why BeautifulSoup is used:
Rendered HTML contains navigation menus, scripts, styles, ads, footers, and
cookie banners alongside the actual article. BeautifulSoup lets us parse the
DOM cleanly, remove noise, preserve meaningful headings, and extract source
metadata (author, publisher, publication date, outbound citations, editorial
signals) used later for transparent source reliability scoring.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel, Field

from research.search import extract_domain, is_safe_http_url

NOISE_TAGS = {
    "script",
    "style",
    "noscript",
    "svg",
    "canvas",
    "iframe",
    "object",
    "embed",
    "nav",
    "footer",
    "aside",
    "form",
    "button",
    "input",
    "select",
    "textarea",
    "dialog",
}

NOISE_ATTR_PATTERN = re.compile(
    r"(^|[\s_-])("
    r"cookie|consent|gdpr|banner|popup|modal|newsletter|subscribe|promo|advert|adsense|"
    r"ad-slot|ad-box|sidebar|breadcrumb|share-buttons|social-share|related-posts|comments|"
    r"navbar|masthead|site-header|site-footer|skip-link"
    r")([\s_-]|$)",
    re.IGNORECASE,
)

EDITORIAL_HINT_PATTERN = re.compile(
    r"\b(editorial policy|editorial guidelines|peer[- ]reviewed|fact[- ]check|"
    r"corrections policy|review process|our methodology|how we report|ethics policy|"
    r"editor[- ]in[- ]chief|reviewed by|medically reviewed|fact[- ]checked by)\b",
    re.IGNORECASE,
)


class ExtractedDocument(BaseModel):
    """Structured content and metadata extracted from one webpage."""

    url: str
    title: str
    raw_text: str
    source_domain: str
    author: str = ""
    publisher: str = ""
    published_date: str = ""
    fetched_at: str = ""
    outbound_links: list[str] = Field(default_factory=list)
    citation_count: int = 0
    has_editorial_signals: bool = False
    editorial_notes: list[str] = Field(default_factory=list)
    has_paywall_hint: bool = False


def _extract_json_ld(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """Extract JSON-LD structured metadata blocks when present."""
    items: list[dict[str, Any]] = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = tag.string or tag.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        if isinstance(data, dict):
            items.append(data)
            graph = data.get("@graph")
            if isinstance(graph, list):
                items.extend(x for x in graph if isinstance(x, dict))
        elif isinstance(data, list):
            items.extend(x for x in data if isinstance(x, dict))
    return items


def _meta_content(soup: BeautifulSoup, *names: str) -> str:
    """Return the first non-empty content value matching any meta name/property."""
    lowered = {n.lower() for n in names}
    for meta in soup.find_all("meta"):
        key = (meta.get("name") or meta.get("property") or "").strip().lower()
        if key in lowered:
            content = (meta.get("content") or "").strip()
            if content:
                return content
    return ""


def _parse_author_from_ld(ld_items: list[dict[str, Any]]) -> str:
    for item in ld_items:
        author = item.get("author")
        if isinstance(author, str) and author.strip():
            return author.strip()
        if isinstance(author, dict):
            name = str(author.get("name") or "").strip()
            if name:
                return name
        if isinstance(author, list):
            names = []
            for entry in author:
                if isinstance(entry, dict) and entry.get("name"):
                    names.append(str(entry["name"]).strip())
                elif isinstance(entry, str) and entry.strip():
                    names.append(entry.strip())
            if names:
                return ", ".join(names[:3])
    return ""


def _parse_publisher_from_ld(ld_items: list[dict[str, Any]]) -> str:
    for item in ld_items:
        pub = item.get("publisher")
        if isinstance(pub, str) and pub.strip():
            return pub.strip()
        if isinstance(pub, dict) and pub.get("name"):
            return str(pub["name"]).strip()
    return ""


def _parse_date_from_ld(ld_items: list[dict[str, Any]]) -> str:
    for item in ld_items:
        for key in ("dateModified", "datePublished", "dateCreated"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def _extract_metadata(
    soup: BeautifulSoup,
    url: str,
    fallback_title: str,
) -> dict[str, Any]:
    """Gather title, author, publisher, date, and editorial hints before stripping DOM."""
    ld_items = _extract_json_ld(soup)
    domain = extract_domain(url)

    title = (
        _meta_content(soup, "og:title", "twitter:title")
        or (soup.title.get_text(strip=True) if soup.title else "")
        or fallback_title
        or domain
    )
    if not title:
        h1 = soup.find("h1")
        title = h1.get_text(" ", strip=True) if h1 else domain

    author = (
        _meta_content(soup, "author", "article:author", "parsely-author", "dc.creator")
        or _parse_author_from_ld(ld_items)
    )
    if not author:
        byline = soup.find(attrs={"rel": "author"}) or soup.find(
            class_=re.compile(r"\b(author|byline)\b", re.IGNORECASE)
        )
        if byline:
            text = byline.get_text(" ", strip=True)
            if 2 <= len(text) <= 100:
                author = re.sub(r"^by\s+", "", text, flags=re.IGNORECASE).strip()

    publisher = (
        _meta_content(soup, "og:site_name", "publisher", "application-name")
        or _parse_publisher_from_ld(ld_items)
        or domain
    )

    published_date = (
        _meta_content(
            soup,
            "article:published_time",
            "article:modified_time",
            "publishdate",
            "pubdate",
            "date",
            "dc.date",
            "dc.date.issued",
        )
        or _parse_date_from_ld(ld_items)
    )
    if not published_date:
        time_tag = soup.find("time")
        if time_tag:
            published_date = (
                time_tag.get("datetime") or time_tag.get_text(" ", strip=True) or ""
            ).strip()

    # Check whole page text/links lightly for editorial or peer-review signals.
    full_page_text = soup.get_text(" ", strip=True)
    editorial_notes: list[str] = []
    matches = {m.group(0).lower() for m in EDITORIAL_HINT_PATTERN.finditer(full_page_text)}
    for m in sorted(matches):
        editorial_notes.append(f"Mentions '{m}'")

    lowered_text = full_page_text[:4000].lower()
    has_paywall_hint = any(
        phrase in lowered_text
        for phrase in (
            "subscribe to continue reading",
            "sign in to continue reading",
            "create a free account to read",
            "already a subscriber? sign in",
        )
    )

    return {
        "title": title.strip(),
        "author": author.strip(),
        "publisher": publisher.strip(),
        "published_date": published_date.strip(),
        "editorial_notes": editorial_notes,
        "has_editorial_signals": bool(editorial_notes),
        "has_paywall_hint": has_paywall_hint,
        "domain": domain,
    }


def _remove_noise_elements(container: Tag) -> None:
    """Delete navigation, script, ad, and boilerplate elements in-place."""
    for tag in list(container.find_all(NOISE_TAGS)):
        tag.decompose()

    # Remove hidden elements or containers matching obvious ad/cookie/nav classes.
    for tag in list(container.find_all(True)):
        if tag.attrs is None or tag.name in {"html", "body", "main", "article"}:
            continue
        if tag.get("aria-hidden") == "true":
            tag.decompose()
            continue
        style = (tag.get("style") or "").lower().replace(" ", "")
        if "display:none" in style or "visibility:hidden" in style:
            tag.decompose()
            continue
        classes = " ".join(tag.get("class") or [])
        element_id = tag.get("id") or ""
        combined = f"{classes} {element_id}".strip()
        if combined and NOISE_ATTR_PATTERN.search(combined):
            # Guard against removing huge primary content wrappers.
            text_len = len(tag.get_text(" ", strip=True))
            if text_len < 1500:
                tag.decompose()


def _select_main_container(soup: BeautifulSoup) -> Tag:
    """Choose <article> or <main> when it holds substantial content; else <body>."""
    for selector in ("article", "main", "[role='main']"):
        candidates = soup.select(selector)
        best: Tag | None = None
        best_len = 0
        for cand in candidates:
            length = len(cand.get_text(" ", strip=True))
            if length > best_len:
                best = cand
                best_len = length
        if best is not None and best_len >= 250:
            return best
    return soup.body or soup


def _extract_outbound_links(container: Tag, page_url: str, domain: str) -> list[str]:
    """Collect unique external reference links inside the main article body."""
    links: list[str] = []
    seen: set[str] = set()
    for a_tag in container.find_all("a", href=True):
        href = (a_tag.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        absolute = urljoin(page_url, href)
        if not is_safe_http_url(absolute):
            continue
        link_domain = extract_domain(absolute)
        if not link_domain or link_domain == domain:
            continue
        if absolute not in seen:
            seen.add(absolute)
            links.append(absolute)
    return links[:50]


def _extract_structured_blocks(container: Tag) -> str:
    """Extract headings, paragraphs, and list items in reading order."""
    lines: list[str] = []
    block_tags = {"h1", "h2", "h3", "h4", "p", "li", "blockquote"}

    for element in container.find_all(block_tags):
        # Skip nested <p> inside <blockquote> or <li> already represented once if needed.
        if element.name == "p" and element.find_parent("blockquote"):
            continue
        text = element.get_text(" ", strip=True)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue

        if element.name in {"h1", "h2", "h3", "h4"}:
            level = int(element.name[1])
            lines.append(f"{'#' * level} {text}")
        elif element.name == "li":
            lines.append(f"- {text}")
        elif element.name == "blockquote":
            lines.append(f"> {text}")
        else:
            lines.append(text)

    if not lines:
        return container.get_text("\n", strip=True)
    return "\n\n".join(lines)


def extract_content(
    html: str,
    url: str,
    *,
    fallback_title: str = "",
    fetched_at: str = "",
) -> ExtractedDocument:
    """Parse HTML and return structured text plus source metadata."""
    domain = extract_domain(url)
    if not html or not html.strip():
        return ExtractedDocument(
            url=url,
            title=fallback_title or domain or url,
            raw_text="",
            source_domain=domain,
            publisher=domain,
            fetched_at=fetched_at,
        )

    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")

    meta = _extract_metadata(soup, url, fallback_title)
    container = _select_main_container(soup)
    _remove_noise_elements(container)

    # Also remove any stray <header> inside article unless it carries an <h1>.
    for header in list(container.find_all("header")):
        if not header.find("h1"):
            header.decompose()

    outbound_links = _extract_outbound_links(container, url, meta["domain"])
    raw_text = _extract_structured_blocks(container)

    return ExtractedDocument(
        url=url,
        title=meta["title"],
        raw_text=raw_text,
        source_domain=meta["domain"],
        author=meta["author"],
        publisher=meta["publisher"],
        published_date=meta["published_date"],
        fetched_at=fetched_at,
        outbound_links=outbound_links,
        citation_count=len(outbound_links),
        has_editorial_signals=meta["has_editorial_signals"],
        editorial_notes=meta["editorial_notes"],
        has_paywall_hint=meta["has_paywall_hint"],
    )


def extract_from_fetched_page(page) -> ExtractedDocument:
    """Build an ExtractedDocument from either an HTML page or a parsed PDF page.

    Preserves the exact original source URL for traceability and citations.
    """
    source_url = page.final_url or page.url
    domain = extract_domain(source_url)

    if getattr(page, "is_pdf", False):
        raw_text = (page.pdf_text or "").strip()
        meta = page.pdf_metadata or {}
        # Collect unique external URLs cited inside the PDF text if present.
        found_urls = re.findall(r"https?://[^\s<>\"')\]]+", raw_text)
        outbound: list[str] = []
        seen: set[str] = set()
        for link in found_urls:
            cleaned_link = link.rstrip(".,;:")
            if not is_safe_http_url(cleaned_link):
                continue
            link_domain = extract_domain(cleaned_link)
            if not link_domain or link_domain == domain:
                continue
            if cleaned_link not in seen:
                seen.add(cleaned_link)
                outbound.append(cleaned_link)
            if len(outbound) >= 50:
                break

        editorial_notes = sorted(
            {f"Mentions '{m.group(0).lower()}'" for m in EDITORIAL_HINT_PATTERN.finditer(raw_text)}
        )
        return ExtractedDocument(
            url=source_url,
            title=meta.get("title") or page.title or domain or source_url,
            raw_text=raw_text,
            source_domain=domain,
            author=meta.get("author", ""),
            publisher=domain,
            published_date=meta.get("published_date", ""),
            fetched_at=page.fetched_at,
            outbound_links=outbound,
            citation_count=len(outbound),
            has_editorial_signals=bool(editorial_notes),
            editorial_notes=editorial_notes,
            has_paywall_hint=False,
        )

    return extract_content(
        page.html,
        source_url,
        fallback_title=page.title,
        fetched_at=page.fetched_at,
    )

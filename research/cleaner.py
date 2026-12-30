"""Content cleaning and normalization module.

Why this module exists:
Even after BeautifulSoup removes HTML tags, webpages still contain duplicate
paragraphs, stray cookie notices, extra whitespace, and very short UI labels.
This module produces clean, readable text while ALWAYS preserving the original
source URL, title, headings, and metadata.
"""

from __future__ import annotations

import re
import unicodedata

from pydantic import BaseModel, Field

from research.extractor import ExtractedDocument

MIN_SUBSTANTIVE_CHARS = 120

BOILERPLATE_LINE_PATTERNS = [
    re.compile(r"^(share|tweet|pin|email|print)\s*(this|article|page)?$", re.IGNORECASE),
    re.compile(r"^(subscribe|sign up|log in|sign in|register)(\s+now|\s+for free)?$", re.IGNORECASE),
    re.compile(r"^(read more|learn more|click here|continue reading|advertisement)$", re.IGNORECASE),
    re.compile(r"^(privacy policy|terms of service|terms of use|cookie policy)$", re.IGNORECASE),
    re.compile(r"^(all rights reserved\.?|©\s*\d{4}.*)$", re.IGNORECASE),
    re.compile(r"^we use cookies\b", re.IGNORECASE),
    re.compile(r"^accept all cookies\b", re.IGNORECASE),
]


class CleanedDocument(BaseModel):
    """Cleaned webpage content guaranteed to preserve source attribution."""

    url: str
    title: str
    source_domain: str
    cleaned_text: str
    paragraphs: list[str] = Field(default_factory=list)
    word_count: int = 0
    is_empty: bool = False
    author: str = ""
    publisher: str = ""
    published_date: str = ""
    fetched_at: str = ""
    outbound_links: list[str] = Field(default_factory=list)
    citation_count: int = 0
    has_editorial_signals: bool = False
    editorial_notes: list[str] = Field(default_factory=list)
    has_paywall_hint: bool = False


def normalize_text(text: str) -> str:
    """Normalize unicode characters, dashes, quotes, and excessive whitespace."""
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    # Remove invisible zero-width characters.
    normalized = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", normalized)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace("\u00a0", " ")
    # Collapse spaces/tabs within lines while preserving paragraph newlines.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in normalized.split("\n")]
    return "\n".join(lines).strip()


def _is_boilerplate_line(line: str) -> bool:
    """Return True if a short line looks like leftover navigation/UI boilerplate."""
    stripped = line.strip()
    if not stripped:
        return True
    # Preserve markdown headings unless they are completely empty.
    if stripped.startswith("#"):
        heading_body = stripped.lstrip("#").strip()
        return len(heading_body) < 2
    if len(stripped) <= 3 and not any(ch.isalnum() for ch in stripped):
        return True
    for pattern in BOILERPLATE_LINE_PATTERNS:
        if pattern.match(stripped):
            return True
    return False


def _dedupe_key(block: str) -> str:
    """Build a lowercase alphanumeric comparison key for duplicate detection."""
    return re.sub(r"[^a-z0-9]+", " ", block.lower()).strip()


def clean_text(raw_text: str, *, max_chars: int = 18_000) -> tuple[str, list[str]]:
    """Clean extracted text, preserve headings, and drop duplicate paragraphs."""
    normalized = normalize_text(raw_text)
    if not normalized:
        return "", []

    raw_blocks = re.split(r"\n\s*\n", normalized)
    seen_blocks: set[str] = set()
    kept_blocks: list[str] = []

    for block in raw_blocks:
        # Handle single-newline segments safely if a container had few blank lines.
        sub_lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not sub_lines:
            continue

        cleaned_line = " ".join(sub_lines)
        # Keep heading markers cleanly on their own block.
        if sub_lines[0].startswith("#") and len(sub_lines) == 1:
            cleaned_line = sub_lines[0]

        if _is_boilerplate_line(cleaned_line):
            continue

        # Very short non-heading fragments are usually stray buttons or captions.
        if not cleaned_line.startswith("#") and len(cleaned_line) < 25:
            continue

        key = _dedupe_key(cleaned_line)
        if not key or key in seen_blocks:
            continue
        seen_blocks.add(key)
        kept_blocks.append(cleaned_line)

    joined = "\n\n".join(kept_blocks)
    if len(joined) > max_chars:
        # Truncate cleanly on a paragraph boundary when possible.
        truncated_blocks: list[str] = []
        total = 0
        for block in kept_blocks:
            addition = len(block) + (2 if truncated_blocks else 0)
            if total + addition > max_chars:
                break
            truncated_blocks.append(block)
            total += addition
        kept_blocks = truncated_blocks
        joined = "\n\n".join(kept_blocks)

    return joined, kept_blocks


def clean_document(
    document: ExtractedDocument,
    *,
    min_chars: int = MIN_SUBSTANTIVE_CHARS,
    max_chars: int = 18_000,
) -> CleanedDocument:
    """Clean an ExtractedDocument while retaining its exact URL and metadata."""
    cleaned, paragraphs = clean_text(document.raw_text, max_chars=max_chars)
    words = len(cleaned.split()) if cleaned else 0
    is_empty = len(cleaned) < min_chars

    return CleanedDocument(
        url=document.url,
        title=document.title,
        source_domain=document.source_domain,
        cleaned_text=cleaned,
        paragraphs=paragraphs,
        word_count=words,
        is_empty=is_empty,
        author=document.author,
        publisher=document.publisher,
        published_date=document.published_date,
        fetched_at=document.fetched_at,
        outbound_links=document.outbound_links,
        citation_count=document.citation_count,
        has_editorial_signals=document.has_editorial_signals,
        editorial_notes=document.editorial_notes,
        has_paywall_hint=document.has_paywall_hint,
    )

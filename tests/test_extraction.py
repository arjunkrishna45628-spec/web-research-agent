"""Unit tests for research/extractor.py, research/cleaner.py, and URL validation."""

from __future__ import annotations

from research.browser import validate_public_url
from research.cleaner import clean_document, clean_text
from research.extractor import extract_content


def test_extract_content_removes_noise_and_preserves_metadata():
    html = """
    <html>
      <head>
        <title>Clinical AI Evaluation</title>
        <meta name="author" content="Dr. Maya Patel">
        <meta property="og:site_name" content="Health Research Weekly">
        <meta property="article:published_time" content="2026-04-12T08:00:00Z">
        <style>.hidden { display: none; }</style>
        <script>console.log('tracking');</script>
      </head>
      <body>
        <nav>Home | About | Contact</nav>
        <article>
          <h1>Clinical AI Evaluation</h1>
          <p>This peer-reviewed report follows our editorial policy and examines radiology screening workflows in regional hospitals.</p>
          <p>Independent validation results are linked at <a href="https://nih.gov/study/123">NIH Study</a>.</p>
          <div class="cookie-banner">Accept all cookies</div>
          <p>Internal link <a href="/about">About us</a> should not count as external citation.</p>
        </article>
        <footer>All rights reserved 2026</footer>
      </body>
    </html>
    """
    doc = extract_content(html, "https://health-weekly.org/ai-eval", fetched_at="2026-12-30T05:00:00Z")
    assert doc.url == "https://health-weekly.org/ai-eval"
    assert doc.title == "Clinical AI Evaluation"
    assert doc.author == "Dr. Maya Patel"
    assert doc.publisher == "Health Research Weekly"
    assert doc.published_date.startswith("2026-04-12")
    assert doc.citation_count == 1
    assert doc.outbound_links == ["https://nih.gov/study/123"]
    assert doc.has_editorial_signals is True
    assert "console.log" not in doc.raw_text
    assert "Accept all cookies" not in doc.raw_text
    assert "Home | About" not in doc.raw_text
    assert "# Clinical AI Evaluation" in doc.raw_text


def test_clean_text_deduplicates_paragraphs_and_keeps_headings():
    raw = """
    # Overview

    Machine learning systems can assist medical specialists during diagnostic screening workflows.

    Machine learning systems can assist medical specialists during diagnostic screening workflows.

    Share this article

    Cookie Policy

    Further clinical trials remain important to verify generalization across patient demographics.
    """
    cleaned, paragraphs = clean_text(raw)
    assert "# Overview" in cleaned
    assert cleaned.count("diagnostic screening workflows") == 1
    assert "Share this article" not in cleaned
    assert "Cookie Policy" not in cleaned
    assert len(paragraphs) == 3


def test_clean_document_detects_empty_page_and_preserves_url():
    doc = extract_content("<html><body><nav>Menu</nav></body></html>", "https://empty.example.org/page")
    cleaned = clean_document(doc)
    assert cleaned.url == "https://empty.example.org/page"
    assert cleaned.is_empty is True
    assert cleaned.word_count == 0


def test_validate_public_url_rejects_local_addresses():
    ok, reason = validate_public_url("http://127.0.0.1:8501")
    assert ok is False
    assert "unsafe" in reason.lower() or "private" in reason.lower()

    ok_file, _ = validate_public_url("file:///C:/Windows/win.ini")
    assert ok_file is False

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


def test_is_pdf_url_detection():
    from research.browser import is_pdf_url

    assert is_pdf_url("https://example.org/reports/annual-2026.pdf")
    assert is_pdf_url("https://example.org/paper.PDF#page=3")
    assert is_pdf_url("https://example.org/download?id=42&format=pdf")
    assert not is_pdf_url("https://example.org/article/pdf-overview")
    assert not is_pdf_url("https://example.org/index.html")


def test_pdf_extraction_handles_corrupted_empty_and_non_pdf_gracefully():
    from research.browser import _extract_pdf_bytes

    _, _, err_empty = _extract_pdf_bytes(b"", "https://example.org/a.pdf")
    assert "empty" in err_empty.lower()

    _, _, err_html = _extract_pdf_bytes(b"<html><body>Not a PDF</body></html>", "https://example.org/b.pdf")
    assert "valid pdf header" in err_html.lower()

    _, _, err_corrupt = _extract_pdf_bytes(b"%PDF-1.4\ncorrupted-garbage", "https://example.org/c.pdf")
    assert "corrupted" in err_corrupt.lower() or "failed" in err_corrupt.lower()


def test_fetch_pdf_page_and_extract_preserves_source_url(monkeypatch):
    import io

    import httpx
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    from research import browser as browser_module
    from research.browser import fetch_pdf_page
    from research.extractor import extract_from_fetched_page

    # Build a standards-compliant PDF in memory with PdfWriter (no external files).
    writer = PdfWriter()
    page_obj = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page_obj[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 12 Tf 72 720 Td "
        b"(Plastics are made from polymers derived from petrochemicals. See https://oecd.org/plastics) Tj ET"
    )
    page_obj[NameObject("/Contents")] = writer._add_object(stream)
    writer.add_metadata({"/Title": "Plastics Guide", "/Author": "Jane Researcher"})
    buf = io.BytesIO()
    writer.write(buf)
    pdf_bytes = buf.getvalue()

    monkeypatch.setattr(browser_module, "validate_public_url", lambda _url: (True, ""))
    monkeypatch.setattr(browser_module, "is_allowed_by_robots", lambda _url, _cache: True)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/pdf"},
            content=pdf_bytes,
            request=request,
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as mock_client:
        page = fetch_pdf_page(
            "https://example.org/docs/plastics.pdf",
            http_client=mock_client,
        )

    assert page.success is True
    assert page.is_pdf is True
    assert page.url == "https://example.org/docs/plastics.pdf"
    assert "polymers derived from petrochemicals" in page.pdf_text
    assert page.pdf_metadata.get("author") == "Jane Researcher"

    doc = extract_from_fetched_page(page)
    assert doc.url == "https://example.org/docs/plastics.pdf"
    assert doc.title == "Plastics Guide"
    assert doc.author == "Jane Researcher"
    assert "https://oecd.org/plastics" in doc.outbound_links

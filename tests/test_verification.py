"""Unit and mocked integration tests for claims, evidence, verification, reporting, and LangGraph."""

from __future__ import annotations

from agent import graph as graph_module
from agent import nodes as nodes_module
from agent.graph import build_research_graph, should_retry_evidence
from reporting.generator import _NarrativeSummary, generate_markdown_report
from research.browser import FetchedPage
from research.cleaner import clean_document
from research.extractor import extract_content
from research.search import SearchResult
from verification.claims import Claim, _ClaimExtractionPayload, _RawClaim, extract_claims_from_document
from verification.evidence import assess_source_independence, extract_relevant_passages, retrieve_evidence_for_claims
from verification.verifier import _LLMVerificationPayload, verify_claim


def test_claim_extraction_filters_opinions_and_ungrounded_excerpts():
    html = (
        "<html><head><title>Solar Costs</title></head><body><article>"
        "<h1>Solar Energy</h1>"
        "<p>Utility-scale solar photovoltaic electricity costs fell sharply between 2010 and 2023 across global markets.</p>"
        "<p>Solar power is clearly the most wonderful invention ever made.</p>"
        "</article></body></html>"
    )
    doc = clean_document(extract_content(html, "https://energy-a.org/solar"))

    def fake_llm(_sys, _usr, _model):
        return _ClaimExtractionPayload(
            claims=[
                _RawClaim(
                    claim_text="Utility-scale solar PV electricity costs fell sharply from 2010 to 2023.",
                    supporting_text="Utility-scale solar photovoltaic electricity costs fell sharply between 2010 and 2023",
                    statement_category="factual",
                ),
                _RawClaim(
                    claim_text="Solar power is the most wonderful invention ever made.",
                    supporting_text="Solar power is clearly the most wonderful invention ever made.",
                    statement_category="opinion",
                ),
                _RawClaim(
                    claim_text="Solar panels produce 999% efficiency.",
                    supporting_text="Fabricated sentence that never appeared anywhere in the article text.",
                    statement_category="factual",
                ),
            ]
        )

    claims = extract_claims_from_document(doc, "How have solar costs changed?", llm_callable=fake_llm)
    assert len(claims) == 1
    assert claims[0].claim_id == "CLM-001"
    assert claims[0].source_url == "https://energy-a.org/solar"


def test_evidence_independence_checks():
    same_dom, _, _ = assess_source_independence(
        "https://news.example.com/a", "text", "https://www.news.example.com/b", "different text"
    )
    assert same_dom == "same_domain"

    passage = "Global solar photovoltaic module costs dropped significantly over the last decade according to market data."
    reprint, _, _ = assess_source_independence(
        "https://site-a.org/post", passage, "https://site-b.org/copy", passage
    )
    assert reprint == "possible_reprint"

    shared, _, refs = assess_source_independence(
        "https://site-a.org/post",
        "Report summarizes grid pricing changes.",
        "https://site-b.org/post",
        "Analysis highlights renewable capacity additions.",
        ["https://irena.org/reports/cost-2024"],
        ["https://irena.org/reports/cost-2024"],
    )
    assert shared == "shared_reference"
    assert "https://irena.org/reports/cost-2024" in refs

    indep, _, _ = assess_source_independence(
        "https://site-a.org/post",
        "Initial article discussing rooftop panels.",
        "https://site-b.org/post",
        "Independent utility survey documents falling wholesale prices.",
        ["https://ref-one.org/report"],
        ["https://ref-two.org/dataset"],
    )
    assert indep == "independent"


def test_verifier_guardrails_no_evidence_and_no_hallucinated_ids():
    claim = Claim(
        claim_id="CLM-001",
        claim_text="Antibiotics cure viral colds.",
        source_url="https://blog.example.com/cold",
        source_title="Cold Blog",
        supporting_text="Antibiotics cure viral colds.",
    )
    no_ev = verify_claim(claim, [])
    assert no_ev.status == "INSUFFICIENT_EVIDENCE"
    assert no_ev.confidence_estimate == 0.0

    # Hallucinated evidence ID must be stripped, downgrading SUPPORTED -> INSUFFICIENT_EVIDENCE.
    from verification.evidence import EvidenceRecord

    ev = EvidenceRecord(
        evidence_id="EVD-001",
        claim_id="CLM-001",
        source_url="https://cdc.example.gov/cold",
        source_title="Viral Infections",
        source_domain="cdc.example.gov",
        passage="Antibiotics target bacteria and do not treat viral infections like the common cold.",
        retrieved_at="2026-12-30T05:00:00Z",
    )

    def hallucinating_llm(_sys, _usr, _model):
        return _LLMVerificationPayload(
            status="SUPPORTED",
            explanation="Pretends fake ID supports it.",
            supporting_evidence_ids=["EVD-999"],
            contradicting_evidence_ids=[],
            confidence_estimate=0.95,
        )

    res = verify_claim(claim, [ev], llm_callable=hallucinating_llm)
    assert res.supporting_evidence_ids == []
    assert res.status == "INSUFFICIENT_EVIDENCE"
    assert res.confidence_estimate <= 0.3


def test_report_generation_contains_all_twelve_sections():
    state = {
        "research_question": "Does solar power cost less than before?",
        "research_objective": "Verify solar cost trends.",
        "subtopics": ["Utility solar"],
        "search_queries": ["solar PV cost trend"],
        "evidence_queries": ["IRENA solar cost"],
        "extracted_documents": [
            {
                "url": "https://site-a.org/solar",
                "title": "Solar Trends",
                "source_domain": "site-a.org",
                "author": "A. Writer",
                "publisher": "Energy Org",
                "published_date": "2026-01-15",
                "fetched_at": "2026-12-30T05:00:00Z",
            }
        ],
        "claims": [
            {
                "claim_id": "CLM-001",
                "claim_text": "Solar costs declined sharply from 2010 to 2023.",
                "source_url": "https://site-a.org/solar",
                "source_title": "Solar Trends",
                "supporting_text": "Solar costs declined sharply from 2010 to 2023.",
            }
        ],
        "evidence": [
            {
                "evidence_id": "EVD-001",
                "claim_id": "CLM-001",
                "source_url": "https://site-b.org/report",
                "source_title": "Global Cost Report",
                "source_domain": "site-b.org",
                "passage": "Global utility-scale solar electricity prices dropped substantially between 2010 and 2023.",
                "retrieved_at": "2026-12-30T05:00:00Z",
                "independence_status": "independent",
                "independence_note": "Different domain.",
            }
        ],
        "verification_results": [
            {
                "claim_id": "CLM-001",
                "claim_text": "Solar costs declined sharply from 2010 to 2023.",
                "status": "SUPPORTED",
                "explanation": "Corroborated by independent cost report.",
                "supporting_evidence_ids": ["EVD-001"],
                "contradicting_evidence_ids": [],
                "confidence_estimate": 0.9,
            }
        ],
        "reliability_scores": [
            {
                "url": "https://site-a.org/solar",
                "title": "Solar Trends",
                "source_domain": "site-a.org",
                "total_score": 84.0,
                "rating_band": "High Transparency",
                "criteria": [
                    {
                        "criterion": "Author transparency",
                        "score": 20.0,
                        "max_score": 20.0,
                        "explanation": "Named author.",
                    }
                ],
            }
        ],
        "retry_count": 0,
        "failed_urls": [],
        "errors": [],
    }

    report = generate_markdown_report(
        state,
        llm_callable=lambda _s, _u, _m: _NarrativeSummary(
            executive_summary="Solar prices declined sharply according to two retrieved sources [1].",
            key_findings=["[CLM-001] (SUPPORTED) Solar costs declined sharply from 2010 to 2023 [1]."],
            conclusion="Available evidence supports falling solar costs over the cited period.",
        ),
    )
    for num in range(1, 13):
        assert f"## {num}." in report
    assert "https://site-a.org/solar" in report
    assert "https://site-b.org/report" in report


def test_should_retry_evidence_bounds():
    assert should_retry_evidence({"retry_count": 0, "max_retries": 1, "verification_results": [{"status": "INSUFFICIENT_EVIDENCE"}]}) == "retry_evidence"
    assert should_retry_evidence({"retry_count": 1, "max_retries": 1, "verification_results": [{"status": "INSUFFICIENT_EVIDENCE"}]}) == "score_sources"
    assert should_retry_evidence({"retry_count": 0, "max_retries": 2, "verification_results": [{"status": "SUPPORTED"}]}) == "score_sources"


def test_full_langgraph_workflow_mocked(monkeypatch):
    """End-to-end integration test of the entire LangGraph pipeline without paid APIs."""
    # Mock question analysis & query generation LLM calls
    def fake_structured(system_prompt, user_prompt, response_model, **_kwargs):
        name = response_model.__name__
        if name == "_QuestionAnalysis":
            return response_model(objective="Test objective", subtopics=["Medical imaging"])
        if name == "_GeneratedQueries":
            return response_model(queries=["AI medical imaging study"])
        raise AssertionError(f"Unexpected structured model: {name}")

    monkeypatch.setattr(nodes_module, "generate_structured", fake_structured)
    monkeypatch.setattr(
        nodes_module,
        "search_multiple_queries",
        lambda *_args, **_kwargs: [
            SearchResult(title="Page A", url="https://source-a.org/ai", snippet="s", source="source-a.org"),
            SearchResult(title="Page B", url="https://source-b.org/review", snippet="s", source="source-b.org"),
        ],
    )
    monkeypatch.setattr(
        nodes_module,
        "fetch_pages",
        lambda urls, **_kwargs: [
            FetchedPage(
                url="https://source-a.org/ai",
                normalized_url="https://source-a.org/ai",
                final_url="https://source-a.org/ai",
                title="Page A",
                html="<html><head><meta name='author' content='Dr. Lee'><meta property='og:site_name' content='Med Press'></head><body><article><h1>AI Imaging</h1><p>Machine learning tools assist radiologists in detecting diabetic retinopathy during clinical screening workflows in hospitals.</p><p>Validation studies continue to evaluate model performance across diverse hospital settings and equipment types.</p></article></body></html>",
                success=True,
                fetched_at="2026-12-30T05:00:00Z",
            ),
            FetchedPage(
                url="https://source-b.org/review",
                normalized_url="https://source-b.org/review",
                final_url="https://source-b.org/review",
                title="Page B",
                html="<html><head><meta name='author' content='Dr. Kim'></head><body><article><h1>Clinical Review</h1><p>Independent hospital trials found machine learning tools help radiologists detect diabetic retinopathy accurately during routine screening workflows.</p><p>Additional clinical monitoring remains necessary to manage false positives and edge cases in practice.</p></article></body></html>",
                success=True,
                fetched_at="2026-12-30T05:00:00Z",
            ),
        ],
    )
    monkeypatch.setattr(
        nodes_module,
        "extract_claims_from_documents",
        lambda docs, *_args, **_kwargs: [
            Claim(
                claim_id="CLM-001",
                claim_text="Machine learning tools assist radiologists in detecting diabetic retinopathy during screening.",
                source_url=docs[0].url,
                source_title=docs[0].title,
                supporting_text="Machine learning tools assist radiologists in detecting diabetic retinopathy during clinical screening workflows in hospitals.",
            )
        ],
    )
    monkeypatch.setattr(
        nodes_module,
        "retrieve_evidence_for_claims",
        lambda claims, existing_documents=None, **kwargs: retrieve_evidence_for_claims(
            claims,
            existing_documents=existing_documents,
            existing_evidence=kwargs.get("existing_evidence"),
            retry_round=kwargs.get("retry_round", 0),
            max_sources_per_claim=2,
            max_new_pages_total=2,
            search_fn=lambda *_a, **_k: [],
            fetch_fn=lambda *_a, **_k: [],
            llm_query_callable=lambda _s, _u, m: m(query="AI diabetic retinopathy screening"),
        ),
    )
    monkeypatch.setattr(
        nodes_module,
        "verify_all_claims",
        lambda claims, evidence: [
            verify_claim(
                c,
                evidence,
                llm_callable=lambda _s, _u, _m: _LLMVerificationPayload(
                    status="SUPPORTED",
                    explanation="Corroborated by independent review.",
                    supporting_evidence_ids=[ev.evidence_id for ev in evidence if ev.claim_id == c.claim_id],
                    contradicting_evidence_ids=[],
                    confidence_estimate=0.88,
                ),
            )
            for c in claims
        ],
    )
    monkeypatch.setattr(
        nodes_module,
        "generate_markdown_report",
        lambda st: generate_markdown_report(
            st,
            llm_callable=lambda _s, _u, _m: _NarrativeSummary(
                executive_summary="Evidence supports AI assistance in diabetic retinopathy screening.",
                key_findings=["CLM-001 is supported by Page B."],
                conclusion="Promising clinical assistance tool requiring ongoing validation.",
            ),
        ),
    )

    progress_events: list[str] = []
    final_state = graph_module.run_research(
        "How is AI used in medical imaging?",
        max_retries=1,
        progress_callback=lambda stage, _detail: progress_events.append(stage),
    )
    assert final_state["status"] == "completed"
    assert len(final_state["extracted_documents"]) == 2
    assert len(final_state["claims"]) == 1
    assert len(final_state["evidence"]) >= 1
    assert final_state["verification_results"][0]["status"] == "SUPPORTED"
    assert len(final_state["reliability_scores"]) == 2
    assert "## 12. References" in final_state["final_report"]
    assert "Report Generation" in progress_events
    assert final_state["retry_count"] == 0


def test_quota_exhausted_rate_limit_skips_retries_and_sleep(monkeypatch):
    import httpx
    from groq import RateLimitError
    from pydantic import BaseModel

    from agent import llm as llm_module

    class Dummy(BaseModel):
        ok: bool

    calls = {"count": 0}
    sleeps: list[float] = []

    class FakeCompletions:
        def create(self, **_kwargs):
            calls["count"] += 1
            request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            response = httpx.Response(
                429,
                headers={"x-should-retry": "false", "retry-after": "864"},
                json={
                    "error": {
                        "message": "Rate limit reached for model `openai/gpt-oss-120b` on requests per day (RPD): Limit 100, Used 100, Requested 1."
                    }
                },
                request=request,
            )
            raise RateLimitError(
                message="Rate limit reached on requests per day (RPD)",
                response=response,
                body=response.json(),
            )

    class FakeClient:
        chat = type("Chat", (), {"completions": FakeCompletions()})()

    monkeypatch.setattr(llm_module.time, "sleep", lambda secs: sleeps.append(secs))

    try:
        llm_module.generate_structured(
            "sys",
            "usr",
            Dummy,
            max_retries=2,
            client=FakeClient(),
            model="openai/gpt-oss-120b",
        )
        raise AssertionError("Expected QuotaExhaustedError")
    except llm_module.QuotaExhaustedError as exc:
        msg = str(exc)
        assert "HTTP 429" in msg
        assert "RPD" in msg
        assert "openai/gpt-oss-120b" in msg
        assert "14m 24s" in msg

    assert calls["count"] == 1
    assert sleeps == []


def test_claim_extraction_records_quota_error_and_stops_early():
    from agent.llm import QuotaExhaustedError
    from verification.claims import extract_claims_from_documents

    html = "<html><body><article><h1>Apples</h1><p>" + ("Apples contain dietary fiber and vitamin C in nutritional analyses. " * 6) + "</p></article></body></html>"
    doc1 = clean_document(extract_content(html, "https://site-a.org/apples"))
    doc2 = clean_document(extract_content(html, "https://site-b.org/apples"))

    calls = {"count": 0}
    errors: list[str] = []

    def failing_llm(_sys, _usr, _model):
        calls["count"] += 1
        raise QuotaExhaustedError("Groq HTTP 429 on 'openai/gpt-oss-120b' (daily request limit (RPD)).")

    claims = extract_claims_from_documents(
        [doc1, doc2],
        "Uses of apples",
        llm_callable=failing_llm,
        errors_out=errors,
    )
    assert claims == []
    assert calls["count"] == 1
    assert len(errors) == 1
    assert "HTTP 429" in errors[0]


def test_batch_claim_query_generation_uses_single_llm_call():
    from verification.evidence import _BatchClaimQueryItem, _BatchSearchQueriesPayload, generate_claim_queries_batch

    claims = [
        Claim(claim_id="CLM-001", claim_text="Apples contain soluble fiber.", source_url="https://a.org", source_title="A", supporting_text="Apples contain soluble fiber."),
        Claim(claim_id="CLM-002", claim_text="Apples are used in baking pies.", source_url="https://a.org", source_title="A", supporting_text="Apples are used in baking pies."),
    ]
    calls = {"count": 0}

    def fake_batch_llm(_sys, _usr, _model):
        calls["count"] += 1
        return _BatchSearchQueriesPayload(
            queries=[
                _BatchClaimQueryItem(claim_id="CLM-001", query="apple soluble fiber nutrition"),
                _BatchClaimQueryItem(claim_id="CLM-002", query="culinary uses apples baking"),
            ]
        )

    queries = generate_claim_queries_batch(claims, llm_callable=fake_batch_llm)
    assert calls["count"] == 1
    assert queries["CLM-001"] == "apple soluble fiber nutrition"
    assert queries["CLM-002"] == "culinary uses apples baking"


def test_verify_claims_node_skips_already_settled_claims_on_retry(monkeypatch):
    called_ids: list[str] = []

    def fake_verify_all(claims, _evidence):
        called_ids.extend(c.claim_id for c in claims)
        return [
            verify_claim(
                c,
                [],
            )
            for c in claims
        ]

    monkeypatch.setattr(nodes_module, "verify_all_claims", fake_verify_all)

    state = {
        "claims": [
            {"claim_id": "CLM-001", "claim_text": "Claim one.", "source_url": "https://a.org", "source_title": "A", "supporting_text": "Claim one."},
            {"claim_id": "CLM-002", "claim_text": "Claim two.", "source_url": "https://a.org", "source_title": "A", "supporting_text": "Claim two."},
        ],
        "evidence": [],
        "verification_results": [
            {"claim_id": "CLM-001", "claim_text": "Claim one.", "status": "SUPPORTED", "explanation": "Already verified.", "supporting_evidence_ids": ["EVD-001"], "contradicting_evidence_ids": [], "confidence_estimate": 0.9},
            {"claim_id": "CLM-002", "claim_text": "Claim two.", "status": "INSUFFICIENT_EVIDENCE", "explanation": "Needs more evidence.", "supporting_evidence_ids": [], "contradicting_evidence_ids": [], "confidence_estimate": 0.0},
        ],
        "errors": [],
        "stage_history": [],
        "quota_exhausted": False,
    }
    out = nodes_module.verify_claims_node(state)
    assert called_ids == ["CLM-002"]
    by_id = {v["claim_id"]: v for v in out["verification_results"]}
    assert by_id["CLM-001"]["status"] == "SUPPORTED"
    assert by_id["CLM-002"]["status"] == "INSUFFICIENT_EVIDENCE"


def test_retrieve_evidence_fetches_all_claims_in_single_browser_session():
    claims = [
        Claim(claim_id="CLM-001", claim_text="Topical tretinoin is used for acne.", source_url="https://origin.org/a", source_title="Origin", supporting_text="Topical tretinoin is used for acne."),
        Claim(claim_id="CLM-002", claim_text="Oral isotretinoin treats severe nodular acne.", source_url="https://origin.org/a", source_title="Origin", supporting_text="Oral isotretinoin treats severe nodular acne."),
    ]
    fetch_calls = {"count": 0}

    def fake_search(query, max_results=5):
        if "tretinoin" in query:
            return [SearchResult(title="T", url="https://indep-a.org/t", snippet="s", source="indep-a.org")]
        return [SearchResult(title="I", url="https://indep-b.org/i", snippet="s", source="indep-b.org")]

    def fake_fetch(urls, max_pages=4, already_visited=None):
        fetch_calls["count"] += 1
        return [
            FetchedPage(
                url="https://indep-a.org/t",
                normalized_url="https://indep-a.org/t",
                final_url="https://indep-a.org/t",
                title="Indep A",
                html="<html><body><article><p>Topical tretinoin is a widely prescribed retinoid used for acne treatment in dermatology clinics worldwide, with multiple randomized clinical trials supporting its effectiveness for mild to moderate acne lesions.</p></article></body></html>",
                success=True,
                fetched_at="2026-12-30T06:00:00Z",
            ),
            FetchedPage(
                url="https://indep-b.org/i",
                normalized_url="https://indep-b.org/i",
                final_url="https://indep-b.org/i",
                title="Indep B",
                html="<html><body><article><p>Oral isotretinoin is approved and widely used to treat severe nodular acne that resists standard therapies, showing high remission rates in peer-reviewed dermatology studies.</p></article></body></html>",
                success=True,
                fetched_at="2026-12-30T06:00:00Z",
            ),
        ]

    ev, docs, _qs = retrieve_evidence_for_claims(
        claims,
        max_new_pages_total=4,
        search_fn=fake_search,
        fetch_fn=fake_fetch,
        llm_query_callable=lambda _s, usr, m: m(query="tretinoin acne" if "tretinoin" in usr.lower() else "isotretinoin severe nodular acne"),
    )
    assert fetch_calls["count"] == 1
    assert len(docs) == 2
    assert {e.claim_id for e in ev} == {"CLM-001", "CLM-002"}


def test_structured_prompt_uses_compact_json_schema():
    from pydantic import BaseModel

    from agent import llm as llm_module

    class CompactModel(BaseModel):
        status: str
        items: list[str]

    captured = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured["system"] = kwargs["messages"][0]["content"]
            return type(
                "Resp",
                (),
                {
                    "choices": [type("C", (), {"message": type("M", (), {"content": '{"status":"ok","items":["a"]}'})()})()],
                    "usage": type("U", (), {"total_tokens": 50})(),
                },
            )()

    class FakeClient:
        chat = type("Chat", (), {"completions": FakeCompletions()})()

    res = llm_module.generate_structured("Sys", "Usr", CompactModel, client=FakeClient(), model="test-model")
    assert res.status == "ok"
    assert "\n  " not in captured["system"]



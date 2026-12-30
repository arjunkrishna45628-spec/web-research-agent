"""Streamlit frontend for the Autonomous Web Research Agent.

Run locally with:
    streamlit run app.py

This interface never prints, logs, or exposes API keys. All research execution
runs through the LangGraph workflow in agent/graph.py.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from agent.graph import run_research
from agent.llm import get_fast_model, get_groq_model, has_groq_api_key
from reporting.generator import save_research_run
from verification.verifier import CONFIDENCE_DISCLAIMER

HISTORY_DIR = Path("data/research_history")

STATUS_META: dict[str, tuple[str, str]] = {
    "SUPPORTED": (":material/check_circle:", "Supported"),
    "PARTIALLY_SUPPORTED": (":material/rule:", "Partially supported"),
    "CONTRADICTED": (":material/cancel:", "Contradicted"),
    "INSUFFICIENT_EVIDENCE": (":material/help:", "Insufficient evidence"),
}


def _init_session_state() -> None:
    if "research_result" not in st.session_state:
        st.session_state.research_result = None
    if "saved_report_path" not in st.session_state:
        st.session_state.saved_report_path = ""
    if "active_view" not in st.session_state:
        st.session_state.active_view = "Overview"
    if "last_error" not in st.session_state:
        st.session_state.last_error = ""


def _list_saved_runs() -> list[Path]:
    if not HISTORY_DIR.exists():
        return []
    files = sorted(HISTORY_DIR.glob("*.json"), reverse=True)
    return files[:20]


def _slug_filename(question: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (question or "research").lower()).strip("_")
    return f"{(slug[:45] or 'research')}_report.md"


def _render_overview(result: dict[str, Any]) -> None:
    verifications = result.get("verification_results", [])
    docs = result.get("extracted_documents", [])
    evidence = result.get("evidence", [])
    counts = {k: sum(1 for v in verifications if v.get("status") == k) for k in STATUS_META}

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Sources analyzed", len(docs))
    c2.metric("Supported claims", counts["SUPPORTED"])
    c3.metric("Partially supported", counts["PARTIALLY_SUPPORTED"])
    c4.metric("Contradicted", counts["CONTRADICTED"])
    c5.metric("Insufficient evidence", counts["INSUFFICIENT_EVIDENCE"])

    with st.container(border=True):
        st.subheader("Research scope", anchor=False)
        st.markdown(f"**Question:** {result.get('research_question', '')}")
        if result.get("research_objective"):
            st.markdown(f"**Objective:** {result['research_objective']}")
        subtopics = result.get("subtopics", [])
        if subtopics:
            st.markdown("**Subtopics:** " + ", ".join(subtopics))

    col_left, col_right = st.columns(2)
    with col_left:
        with st.container(border=True):
            st.subheader("Queries executed", anchor=False)
            for q in result.get("search_queries", []):
                st.markdown(f"- {q}")
            ev_queries = result.get("evidence_queries", [])
            if ev_queries:
                st.caption(f"Additional claim-level queries: {len(ev_queries)}")
    with col_right:
        with st.container(border=True):
            st.subheader("Run summary", anchor=False)
            st.markdown(f"- Claims extracted: **{len(result.get('claims', []))}**")
            st.markdown(f"- Evidence passages linked: **{len(evidence)}**")
            st.markdown(f"- Evidence retry rounds: **{result.get('retry_count', 0)}**")
            st.markdown(f"- Unavailable/skipped pages: **{len(result.get('failed_urls', []))}**")
            timings = result.get("stage_timings", [])
            if timings:
                total_sec = sum(float(t.get("seconds", 0.0)) for t in timings)
                st.markdown(f"- Total runtime: **{total_sec:.1f}s**")

    timings = result.get("stage_timings", [])
    if timings:
        with st.expander("Stage execution times", expanded=False):
            timing_df = pd.DataFrame(timings)
            st.dataframe(
                timing_df,
                width="stretch",
                hide_index=True,
                alt="Execution duration in seconds for each research pipeline stage",
                column_config={
                    "stage": "Pipeline stage",
                    "seconds": st.column_config.NumberColumn("Time (s)", format="%.2f"),
                },
            )

    errors = result.get("errors", [])
    if errors:
        st.warning(
            "\n".join(f"- {err}" for err in errors),
            title="Workflow notices",
            icon=":material/warning:",
        )

    # Preview Executive Summary extracted directly from the generated Markdown report.
    report_md = result.get("final_report", "")
    match = re.search(
        r"## 2\. Executive Summary\s+(.*?)(?=\n## 3\.)",
        report_md,
        re.DOTALL,
    )
    if match:
        with st.container(border=True):
            st.subheader("Executive summary", anchor=False)
            st.markdown(match.group(1).strip())


def _render_claims_view(result: dict[str, Any]) -> None:
    claims = result.get("claims", [])
    verifications = result.get("verification_results", [])
    evidence = result.get("evidence", [])
    claims_by_id = {c["claim_id"]: c for c in claims if "claim_id" in c}
    evidence_by_id = {e["evidence_id"]: e for e in evidence if "evidence_id" in e}

    if not verifications:
        st.info("No verifiable factual claims were extracted in this run.", icon=":material/info:")
        return

    st.caption(CONFIDENCE_DISCLAIMER)
    selected_statuses = st.pills(
        "Filter claims by verification status",
        options=list(STATUS_META.keys()),
        format_func=lambda code: STATUS_META[code][1],
        selection_mode="multi",
        default=list(STATUS_META.keys()),
        key="claim_status_filter",
    )
    active_filter = set(selected_statuses) if selected_statuses else set()

    shown = 0
    for vr in verifications:
        status = vr.get("status", "INSUFFICIENT_EVIDENCE")
        if status not in active_filter:
            continue
        shown += 1
        icon, label = STATUS_META.get(status, (":material/help:", status))
        claim = claims_by_id.get(vr.get("claim_id", ""), {})

        with st.container(border=True):
            header_cols = st.columns([4, 1.4, 1])
            header_cols[0].markdown(f"**{vr.get('claim_id', '')}: {vr.get('claim_text', '')}**")
            header_cols[1].markdown(f"{icon} **{label}**")
            header_cols[2].markdown(f"Est. `{float(vr.get('confidence_estimate', 0.0)):.2f}`")

            st.markdown(vr.get("explanation", ""))

            if claim.get("source_url"):
                st.markdown(
                    f"Original source: [{claim.get('source_title') or claim['source_url']}]"
                    f"({claim['source_url']})"
                )

            if vr.get("independence_warning"):
                st.caption(f"Independence note: {vr['independence_warning']}")

            sup_ids = vr.get("supporting_evidence_ids", [])
            con_ids = vr.get("contradicting_evidence_ids", [])

            if sup_ids:
                with st.expander(f"Supporting evidence ({len(sup_ids)})"):
                    for eid in sup_ids:
                        ev = evidence_by_id.get(eid)
                        if not ev:
                            continue
                        st.markdown(
                            f"**{eid}** — [{ev.get('source_title') or ev.get('source_domain')}]"
                            f"({ev.get('source_url', '')}) "
                            f"(`{ev.get('independence_status', 'unknown')}`)"
                        )
                        st.markdown(f"> {ev.get('passage', '')}")

            if con_ids:
                with st.expander(f"Contradicting evidence ({len(con_ids)})"):
                    for eid in con_ids:
                        ev = evidence_by_id.get(eid)
                        if not ev:
                            continue
                        st.markdown(
                            f"**{eid}** — [{ev.get('source_title') or ev.get('source_domain')}]"
                            f"({ev.get('source_url', '')}) "
                            f"(`{ev.get('independence_status', 'unknown')}`)"
                        )
                        st.markdown(f"> {ev.get('passage', '')}")

    if shown == 0:
        st.info("No claims match the selected status filter.", icon=":material/filter_list_off:")


def _render_reliability_view(result: dict[str, Any]) -> None:
    scores = result.get("reliability_scores", [])
    if not scores:
        st.info("No source reliability scores are available for this run.", icon=":material/info:")
        return

    st.info(
        "Source reliability measures observable transparency signals (author, publisher, "
        "citations, evidence quality, freshness, editorial cues). It does not guarantee "
        "that an individual claim published on a page is true.",
        title="How to interpret reliability scores",
        icon=":material/info:",
    )

    df = pd.DataFrame(
        [
            {
                "Source": s.get("title", ""),
                "Domain": s.get("source_domain", ""),
                "Score": float(s.get("total_score", 0.0)),
                "Transparency band": s.get("rating_band", ""),
                "URL": s.get("url", ""),
            }
            for s in scores
        ]
    )

    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        alt="Table of retrieved sources ranked by transparency-based reliability score out of 100",
        column_config={
            "URL": st.column_config.LinkColumn("Source link", display_text="Open"),
            "Score": st.column_config.ProgressColumn(
                "Score (0–100)",
                min_value=0,
                max_value=100,
                format="%.1f",
            ),
        },
    )

    chart_df = df[["Domain", "Score"]].groupby("Domain", as_index=True)["Score"].mean()
    st.bar_chart(
        chart_df,
        width="stretch",
        alt="Average source transparency reliability score by website domain",
    )

    st.subheader("Per-criterion breakdown", anchor=False)
    for s in scores:
        with st.expander(f"{s.get('title', s.get('source_domain', 'Source'))} — {float(s.get('total_score', 0)):.1f}/100"):
            st.markdown(f"URL: [{s.get('url', '')}]({s.get('url', '')})")
            for crit in s.get("criteria", []):
                st.markdown(
                    f"- **{crit.get('criterion', '')}:** "
                    f"{float(crit.get('score', 0)):.1f}/{float(crit.get('max_score', 0)):.1f} — "
                    f"{crit.get('explanation', '')}"
                )


def _render_report_view(result: dict[str, Any]) -> None:
    report_md = result.get("final_report", "")
    if not report_md:
        st.info("No report content was generated for this run.", icon=":material/info:")
        return

    dl_cols = st.container(horizontal=True)
    dl_cols.download_button(
        label="Download Markdown report",
        data=report_md,
        file_name=_slug_filename(result.get("research_question", "")),
        mime="text/markdown",
        icon=":material/download:",
        width="content",
        key="download_md_report",
    )
    dl_cols.download_button(
        label="Download JSON data",
        data=json.dumps(result, indent=2, ensure_ascii=False),
        file_name=_slug_filename(result.get("research_question", "")).replace(".md", ".json"),
        mime="application/json",
        icon=":material/data_object:",
        width="content",
        key="download_json_report",
    )

    with st.container(border=True):
        st.markdown(report_md)


# --- Main page script ---

st.set_page_config(
    page_title="Autonomous Web Research Agent",
    page_icon=":material/fact_check:",
    layout="wide",
)

_init_session_state()

st.title("Autonomous web research agent", anchor=False)
st.caption(
    "Evidence-based multi-source research with claim extraction, independent verification, "
    "source transparency scoring, and traceable citations."
)

api_ready = has_groq_api_key()
if not api_ready:
    st.error(
        "No Groq API key was found in your environment. Add GROQ_API_KEY to your .env file "
        "and restart the app. Keys are never displayed here.",
        title="API configuration required",
        icon=":material/key_off:",
    )

with st.sidebar:
    st.header("Research settings", anchor=False)
    if api_ready:
        st.success(
            f"Groq API configured\n\nPrimary: `{get_groq_model()}`\n\nFast: `{get_fast_model()}`",
            icon=":material/verified:",
        )
    else:
        st.warning("Groq API key missing", icon=":material/warning:")

    max_queries = st.slider(
        "Initial search queries",
        min_value=2,
        max_value=6,
        value=4,
        key="cfg_max_queries",
    )
    max_pages = st.slider(
        "Initial pages to fetch",
        min_value=2,
        max_value=8,
        value=4,
        key="cfg_max_pages",
    )
    max_claims = st.slider(
        "Maximum factual claims",
        min_value=3,
        max_value=12,
        value=6,
        key="cfg_max_claims",
    )
    max_retries = st.slider(
        "Evidence retry rounds",
        min_value=0,
        max_value=2,
        value=1,
        key="cfg_max_retries",
    )

    st.divider()
    st.subheader("Research history", anchor=False)
    saved_files = _list_saved_runs()
    if not saved_files:
        st.caption("Completed runs are saved here automatically.")
    else:
        selected_file = st.selectbox(
            "Load a previous run",
            options=saved_files,
            format_func=lambda p: p.stem,
            index=None,
            placeholder="Select saved report...",
            key="history_select",
        )
        if selected_file and st.button("Load selected run", icon=":material/history:", width="stretch"):
            try:
                loaded = json.loads(selected_file.read_text(encoding="utf-8"))
                st.session_state.research_result = loaded
                st.session_state.saved_report_path = str(selected_file.with_suffix(".md"))
                st.session_state.last_error = ""
                st.rerun()
            except Exception as exc:
                st.error(f"Could not load saved run: {type(exc).__name__}")

with st.form("research_form", border=True):
    question = st.text_area(
        "Research question",
        placeholder="Example: What are the evidence-backed applications and limitations of artificial intelligence in healthcare?",
        height=95,
        key="research_question_input",
    )
    submitted = st.form_submit_button(
        "Start research",
        icon=":material/search:",
        type="primary",
        width="content",
        disabled=not api_ready,
    )

if submitted:
    clean_question = question.strip()
    if not clean_question:
        st.warning("Please enter a research question before starting.", icon=":material/edit:")
    else:
        st.session_state.last_error = ""
        with st.status("Running autonomous research workflow...", expanded=True) as status_box:
            stage_log = st.empty()
            seen_stages: list[str] = []

            def on_progress(stage: str, detail: str) -> None:
                entry = f"**{stage}** — {detail}" if detail else f"**{stage}**"
                seen_stages.append(entry)
                status_box.update(label=f"Stage: {stage}")
                stage_log.markdown("\n\n".join(seen_stages))

            try:
                result = run_research(
                    clean_question,
                    max_search_queries=max_queries,
                    max_search_results=max(6, max_pages + 2),
                    max_pages_to_fetch=max_pages,
                    max_total_claims=max_claims,
                    max_retries=max_retries,
                    progress_callback=on_progress,
                )
                md_path, _ = save_research_run(dict(result), output_dir=HISTORY_DIR)
                st.session_state.research_result = dict(result)
                st.session_state.saved_report_path = str(md_path)
                status_box.update(
                    label="Research completed successfully",
                    state="complete",
                    expanded=False,
                )
            except Exception as exc:
                st.session_state.last_error = (
                    f"Research workflow stopped unexpectedly ({type(exc).__name__}). "
                    "Check your connection and API key configuration, then retry."
                )
                status_box.update(label="Research failed", state="error", expanded=True)

if st.session_state.last_error:
    st.error(st.session_state.last_error, title="Research error", icon=":material/error:")

current_result = st.session_state.research_result
if current_result:
    if st.session_state.saved_report_path:
        st.caption(f"Saved report: `{st.session_state.saved_report_path}`")

    view = st.segmented_control(
        "Result view",
        options=["Overview", "Claims & verification", "Source reliability", "Full report"],
        default=st.session_state.active_view,
        key="result_view_selector",
    )
    active_view = view or "Overview"
    st.session_state.active_view = active_view

    if active_view == "Overview":
        _render_overview(current_result)
    elif active_view == "Claims & verification":
        _render_claims_view(current_result)
    elif active_view == "Source reliability":
        _render_reliability_view(current_result)
    elif active_view == "Full report":
        _render_report_view(current_result)
else:
    st.info(
        "Enter a research question above and click Start research. The agent will search "
        "multiple websites, fetch and clean full pages, extract factual claims, retrieve "
        "independent evidence, verify each claim, score source transparency, and build a cited report.",
        icon=":material/explore:",
    )

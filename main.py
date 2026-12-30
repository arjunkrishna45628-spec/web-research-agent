"""Command-line entry point for the Autonomous Web Research Agent.

Usage:
    python main.py "What are the applications of artificial intelligence?"
    python main.py   # prompts interactively
"""

from __future__ import annotations

import argparse
import logging
import sys

from agent.graph import run_research
from agent.llm import has_groq_api_key
from reporting.generator import save_research_run


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run autonomous web research with claim verification and citations."
    )
    parser.add_argument(
        "question",
        nargs="?",
        help="Research question to investigate.",
    )
    parser.add_argument("--max-queries", type=int, default=5, help="Initial search queries (default: 5).")
    parser.add_argument("--max-results", type=int, default=8, help="Max search URLs to collect (default: 8).")
    parser.add_argument("--max-pages", type=int, default=5, help="Max webpages to fetch initially (default: 5).")
    parser.add_argument("--max-claims", type=int, default=8, help="Max factual claims to extract (default: 8).")
    parser.add_argument("--max-retries", type=int, default=1, help="Evidence retry rounds (default: 1).")
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s | %(name)s | %(message)s",
    )
    args = parse_args()

    if not has_groq_api_key():
        print(
            "Error: GROQ_API_KEY is not configured. Copy .env.example to .env and add your key.",
            file=sys.stderr,
        )
        return 1

    question = (args.question or "").strip()
    if not question:
        try:
            question = input("Enter your research question: ").strip()
        except EOFError:
            question = ""

    if not question:
        print("Error: Research question cannot be empty.", file=sys.stderr)
        return 1

    def show_progress(stage: str, detail: str) -> None:
        print(f"[{stage}] {detail}" if detail else f"[{stage}]")

    print(f"\nStarting research for: {question}\n")
    result = run_research(
        question,
        max_search_queries=args.max_queries,
        max_search_results=args.max_results,
        max_pages_to_fetch=args.max_pages,
        max_total_claims=args.max_claims,
        max_retries=args.max_retries,
        progress_callback=show_progress,
    )

    md_path, json_path = save_research_run(dict(result))
    print("\n" + "=" * 60)
    print(f"Status: {result.get('status', 'unknown')}")
    print(f"Claims extracted: {len(result.get('claims', []))}")
    print(f"Evidence records: {len(result.get('evidence', []))}")
    print(f"Sources scored: {len(result.get('reliability_scores', []))}")
    print(f"Report saved to: {md_path}")
    print(f"Run data saved to: {json_path}")
    timings = result.get("stage_timings", [])
    if timings:
        total_sec = sum(float(t.get("seconds", 0.0)) for t in timings)
        print(f"\nStage execution times (total: {total_sec:.2f}s):")
        for item in timings:
            print(f"  - {item['stage']}: {float(item['seconds']):.2f}s")
    print("=" * 60 + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

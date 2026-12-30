"""Reusable Groq API client with structured Pydantic validation.

Why this module exists:
Every stage that needs the LLM (question analysis, query generation, claim
extraction, evidence comparison, claim verification, and report writing) calls
this single module instead of creating separate Groq clients. That keeps API key
handling, timeouts, rate-limit handling, model routing, and JSON validation in
one safe place.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import deque
from typing import Any, TypeVar

from dotenv import load_dotenv
from groq import APIConnectionError, APIError, APITimeoutError, Groq, RateLimitError
from pydantic import BaseModel, ValidationError

# Load variables from ".env" if present (never overrides already-set env vars).
load_dotenv()

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

DEFAULT_MODEL = "openai/gpt-oss-120b"
FAST_MODEL = "qwen/qwen3.8-27b"
DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_TPM_LIMIT = 6500  # Safe buffer under Groq free-tier 8,000 TPM cap.
MAX_TRANSIENT_RETRY_SLEEP = 25.0


class _TokenBudgetPacer:
    """Rolling 60-second client-side TPM pacer to prevent bursting into HTTP 429s."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[tuple[float, int]]] = {}

    def estimate_tokens(self, text: str, max_tokens: int) -> int:
        # Rough ~4 chars/token estimate plus a modest completion allowance.
        prompt_est = max(1, len(text) // 4)
        completion_est = min(max_tokens, 600)
        return prompt_est + completion_est

    def wait_if_needed(self, model: str, estimated_tokens: int) -> None:
        limit = get_env_int("GROQ_TPM_LIMIT", DEFAULT_TPM_LIMIT, minimum=1000)
        if estimated_tokens >= limit:
            return
        while True:
            with self._lock:
                now = time.monotonic()
                window = self._events.setdefault(model, deque())
                while window and (now - window[0][0]) >= 60.0:
                    window.popleft()
                used = sum(toks for _, toks in window)
                if used + estimated_tokens <= limit or not window:
                    window.append((now, estimated_tokens))
                    return
                oldest_ts = window[0][0]
                sleep_for = max(0.5, min(60.0 - (now - oldest_ts) + 0.25, 15.0))
            logger.info(
                "Pacing Groq call on '%s' for %.1fs to stay under %d TPM (%d/%d used).",
                model,
                sleep_for,
                limit,
                used,
                limit,
            )
            time.sleep(sleep_for)

    def record_actual(self, model: str, total_tokens: int) -> None:
        if total_tokens <= 0:
            return
        with self._lock:
            window = self._events.get(model)
            if window:
                ts, _ = window.pop()
                window.append((ts, total_tokens))


_TPM_PACER = _TokenBudgetPacer()


class LLMError(RuntimeError):
    """Raised when a Groq request fails or returns unusable output."""


class QuotaExhaustedError(LLMError):
    """Raised when Groq rejects a request with a non-retryable quota/RPD limit.

    Callers should stop issuing further LLM requests to that model rather than
    wasting time on doomed retries.
    """


def get_env_int(name: str, default: int, minimum: int = 1) -> int:
    """Read a positive integer setting from the environment safely."""
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        logger.warning("Invalid integer for %s; falling back to %s", name, default)
        return default
    return max(minimum, value)


def get_groq_model() -> str:
    """Return the primary configured Groq model (used for extraction & verification)."""
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL).strip()
    return model or DEFAULT_MODEL


def get_fast_model() -> str:
    """Return the lightweight Groq model used for planning, queries, and summaries.

    Using a separate lightweight model avoids draining the primary reasoning
    model's daily request quota (RPD) and reduces token usage (TPM).
    """
    model = os.getenv("GROQ_FAST_MODEL", FAST_MODEL).strip()
    return model or FAST_MODEL


def has_groq_api_key() -> bool:
    """Return True if a non-empty GROQ_API_KEY is configured (without exposing it)."""
    key = os.getenv("GROQ_API_KEY", "").strip()
    return bool(key) and key != "your_groq_api_key_here"


def get_groq_client() -> Groq:
    """Create a Groq client using the GROQ_API_KEY environment variable."""
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        raise LLMError(
            "GROQ_API_KEY is missing. Add your Groq API key to the .env file "
            "or your environment variables before running research."
        )
    timeout = float(get_env_int("LLM_TIMEOUT_SECONDS", int(DEFAULT_TIMEOUT_SECONDS)))
    return Groq(api_key=api_key, timeout=timeout, max_retries=0)


def _extract_error_detail(exc: APIError) -> str:
    """Extract Groq's safe error message without exposing headers or keys."""
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
    text = str(exc).strip()
    return text[:350] if text else type(exc).__name__


def classify_rate_limit_error(
    exc: RateLimitError,
    model: str,
) -> tuple[str, bool, float | None]:
    """Inspect a Groq HTTP 429 error and decide whether retrying makes sense.

    Returns:
        (human_readable_message, is_retryable, retry_after_seconds)
    """
    detail = _extract_error_detail(exc)
    lowered = detail.lower()
    resp = getattr(exc, "response", None)
    headers = resp.headers if resp is not None and getattr(resp, "headers", None) is not None else {}

    should_retry_header = str(headers.get("x-should-retry", "")).strip().lower()
    raw_retry_after = headers.get("retry-after")
    retry_after: float | None = None
    if raw_retry_after is not None:
        try:
            retry_after = float(str(raw_retry_after).strip())
        except ValueError:
            retry_after = None

    if "per day" in lowered or "(rpd)" in lowered:
        limit_kind = "daily request limit (RPD)"
    elif "per minute" in lowered and "token" in lowered or "(tpm)" in lowered:
        limit_kind = "tokens-per-minute limit (TPM)"
    elif "per minute" in lowered or "(rpm)" in lowered:
        limit_kind = "requests-per-minute limit (RPM)"
    else:
        limit_kind = "rate limit"

    wait_hint = ""
    if retry_after is not None:
        if retry_after >= 60:
            mins = int(retry_after // 60)
            secs = int(retry_after % 60)
            wait_hint = f" Retry after ~{mins}m {secs}s."
        else:
            wait_hint = f" Retry after ~{retry_after:.0f}s."

    is_non_retryable = (
        should_retry_header == "false"
        or "per day" in lowered
        or "(rpd)" in lowered
        or (retry_after is not None and retry_after > 60)
    )

    msg = f"Groq HTTP 429 on '{model}' ({limit_kind}).{wait_hint}"
    if is_non_retryable:
        return msg + " Retrying immediately was skipped.", False, retry_after
    return msg, True, retry_after


def extract_json_object(text: str) -> Any:
    """Extract JSON from a model response, tolerating optional markdown code fences."""
    cleaned = text.strip()
    if not cleaned:
        raise LLMError("LLM returned an empty response.")

    # Remove ```json ... ``` wrappers if the model added them.
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Fallback: locate the outermost JSON object or array in the text.
        for open_char, close_char in (("{", "}"), ("[", "]")):
            start = cleaned.find(open_char)
            end = cleaned.rfind(close_char)
            if start != -1 and end > start:
                try:
                    return json.loads(cleaned[start : end + 1])
                except json.JSONDecodeError:
                    continue
        raise LLMError("LLM response did not contain valid JSON.")


def generate_text(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.2,
    max_tokens: int = 4096,
    max_retries: int = 2,
    client: Groq | None = None,
    model: str | None = None,
) -> str:
    """Send a chat completion request to Groq with safe error handling and backoff."""
    groq_client = client or get_groq_client()
    chosen_model = model or get_groq_model()

    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            est_tokens = _TPM_PACER.estimate_tokens(system_prompt + user_prompt, max_tokens)
            _TPM_PACER.wait_if_needed(chosen_model, est_tokens)
            response = groq_client.chat.completions.create(
                model=chosen_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            usage = getattr(response, "usage", None)
            if usage and getattr(usage, "total_tokens", None):
                _TPM_PACER.record_actual(chosen_model, int(usage.total_tokens))
            content = response.choices[0].message.content if response.choices else ""
            if not content or not content.strip():
                raise LLMError("Groq returned an empty message body.")
            return content.strip()
        except RateLimitError as exc:
            msg, retryable, retry_after = classify_rate_limit_error(exc, chosen_model)
            if not retryable:
                raise QuotaExhaustedError(msg) from None
            if attempt < max_retries:
                wait_seconds = min(
                    (retry_after + 0.5) if retry_after is not None else float(2 ** (attempt + 1)),
                    MAX_TRANSIENT_RETRY_SLEEP,
                )
                logger.warning(
                    "%s (attempt %d/%d); waiting %.1fs.",
                    msg,
                    attempt + 1,
                    max_retries + 1,
                    wait_seconds,
                )
                time.sleep(wait_seconds)
                continue
            raise LLMError(msg) from None
        except APITimeoutError as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(1.5)
                continue
            raise LLMError(f"Groq API request timed out on '{chosen_model}'.") from None
        except APIConnectionError as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(1.5)
                continue
            raise LLMError("Could not connect to the Groq API.") from None
        except APIError as exc:
            status = getattr(exc, "status_code", None)
            if status == 401:
                raise LLMError(
                    "Groq API authentication failed (HTTP 401). Check that GROQ_API_KEY is valid."
                ) from None
            raise LLMError(
                f"Groq API returned HTTP {status} on '{chosen_model}': {_extract_error_detail(exc)}"
            ) from None

    raise LLMError(f"Groq API request failed: {type(last_error).__name__}")


def generate_structured(
    system_prompt: str,
    user_prompt: str,
    response_model: type[ModelT],
    *,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    max_retries: int = 2,
    client: Groq | None = None,
    model: str | None = None,
) -> ModelT:
    """Request JSON output from Groq and validate it against a Pydantic model.

    If parsing or Pydantic validation fails, retries with a short format reminder.
    Non-retryable rate limits (such as daily RPD quotas) fail immediately via
    QuotaExhaustedError with zero wasted sleep.
    """
    groq_client = client or get_groq_client()
    chosen_model = model or get_groq_model()
    # Compact JSON schema removes whitespace overhead (~35-45% fewer prompt tokens).
    schema_hint = json.dumps(response_model.model_json_schema(), separators=(",", ":"))
    full_system_prompt = (
        f"{system_prompt}\n\n"
        "Respond with ONLY valid JSON matching this schema:\n"
        f"{schema_hint}"
    )

    last_problem = ""
    for attempt in range(max_retries + 1):
        prompt = user_prompt
        if last_problem:
            prompt = (
                f"{user_prompt}\n\n"
                f"IMPORTANT: Previous JSON failed validation ({last_problem}). "
                "Return ONLY valid JSON matching the schema."
            )

        try:
            est_tokens = _TPM_PACER.estimate_tokens(full_system_prompt + prompt, max_tokens)
            _TPM_PACER.wait_if_needed(chosen_model, est_tokens)
            response = groq_client.chat.completions.create(
                model=chosen_model,
                messages=[
                    {"role": "system", "content": full_system_prompt},
                    {"role": "user", "content": prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
            )
            usage = getattr(response, "usage", None)
            if usage and getattr(usage, "total_tokens", None):
                _TPM_PACER.record_actual(chosen_model, int(usage.total_tokens))
            content = response.choices[0].message.content if response.choices else ""
            raw_data = extract_json_object(content or "")
            return response_model.model_validate(raw_data)
        except RateLimitError as exc:
            msg, retryable, retry_after = classify_rate_limit_error(exc, chosen_model)
            if not retryable:
                raise QuotaExhaustedError(msg) from None
            if attempt < max_retries:
                wait_seconds = min(
                    (retry_after + 0.5) if retry_after is not None else float(2 ** (attempt + 1)),
                    MAX_TRANSIENT_RETRY_SLEEP,
                )
                logger.warning(
                    "%s (attempt %d/%d); waiting %.1fs.",
                    msg,
                    attempt + 1,
                    max_retries + 1,
                    wait_seconds,
                )
                time.sleep(wait_seconds)
                continue
            raise LLMError(msg) from None
        except APITimeoutError:
            if attempt < max_retries:
                time.sleep(1.5)
                continue
            raise LLMError(f"Groq API request timed out on '{chosen_model}'.") from None
        except APIConnectionError:
            if attempt < max_retries:
                time.sleep(1.5)
                continue
            raise LLMError("Could not connect to the Groq API.") from None
        except APIError as exc:
            status = getattr(exc, "status_code", None)
            if status == 401:
                raise LLMError(
                    "Groq API authentication failed (HTTP 401). Check that GROQ_API_KEY is valid."
                ) from None
            raise LLMError(
                f"Groq API returned HTTP {status} on '{chosen_model}': {_extract_error_detail(exc)}"
            ) from None
        except (LLMError, ValidationError) as exc:
            last_problem = str(exc)[:300]
            logger.warning(
                "Structured output validation failed (attempt %d/%d): %s",
                attempt + 1,
                max_retries + 1,
                last_problem,
            )
            if attempt >= max_retries:
                raise LLMError(
                    f"LLM failed to produce valid structured output for {response_model.__name__}."
                ) from None

    raise LLMError(
        f"LLM failed to produce valid structured output for {response_model.__name__}."
    )

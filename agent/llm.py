"""Reusable Groq API client with structured Pydantic validation.

Why this module exists:
Every stage that needs the LLM (question analysis, query generation, claim
extraction, evidence comparison, claim verification, and report writing) calls
this single module instead of creating separate Groq clients. That keeps API key
handling, timeouts, rate-limit retries, and JSON validation in one safe place.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, TypeVar

from dotenv import load_dotenv
from groq import APIConnectionError, APIError, APITimeoutError, Groq, RateLimitError
from pydantic import BaseModel, ValidationError

# Load variables from ".env" if present (never overrides already-set env vars).
load_dotenv()

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_TIMEOUT_SECONDS = 60.0


class LLMError(RuntimeError):
    """Raised when a Groq request fails or returns unusable output."""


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
    """Return the configured Groq model name."""
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL).strip()
    return model or DEFAULT_MODEL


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
            response = groq_client.chat.completions.create(
                model=chosen_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content if response.choices else ""
            if not content or not content.strip():
                raise LLMError("Groq returned an empty message body.")
            return content.strip()
        except RateLimitError as exc:
            last_error = exc
            if attempt < max_retries:
                wait_seconds = 2 ** (attempt + 1)
                logger.warning(
                    "Groq rate limit hit (attempt %d/%d); waiting %ds.",
                    attempt + 1,
                    max_retries + 1,
                    wait_seconds,
                )
                time.sleep(wait_seconds)
                continue
            raise LLMError(
                "Groq API rate limit exceeded. Please wait briefly and try again."
            ) from None
        except APITimeoutError as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(1.5)
                continue
            raise LLMError("Groq API request timed out.") from None
        except APIConnectionError as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(1.5)
                continue
            raise LLMError("Could not connect to the Groq API.") from None
        except APIError as exc:
            # Never print raw headers or API keys; report only safe status details.
            status = getattr(exc, "status_code", None)
            if status == 401:
                raise LLMError(
                    "Groq API authentication failed. Check that GROQ_API_KEY is valid."
                ) from None
            raise LLMError(
                f"Groq API returned an error (status={status})."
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

    If parsing or Pydantic validation fails, we retry once with a short format
    reminder. If it still fails, we raise LLMError instead of fabricating data.
    """
    groq_client = client or get_groq_client()
    chosen_model = model or get_groq_model()
    schema_hint = json.dumps(response_model.model_json_schema(), indent=2)
    full_system_prompt = (
        f"{system_prompt}\n\n"
        "Respond with ONLY a valid JSON object matching this JSON Schema. "
        "Do not include markdown commentary outside the JSON.\n"
        f"{schema_hint}"
    )

    last_problem = ""
    for attempt in range(max_retries + 1):
        prompt = user_prompt
        if last_problem:
            prompt = (
                f"{user_prompt}\n\n"
                f"IMPORTANT: Your previous response failed validation ({last_problem}). "
                "Return ONLY valid JSON matching the exact schema."
            )

        try:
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
            content = response.choices[0].message.content if response.choices else ""
            raw_data = extract_json_object(content or "")
            return response_model.model_validate(raw_data)
        except (RateLimitError, APITimeoutError, APIConnectionError):
            if attempt < max_retries:
                time.sleep(2 ** (attempt + 1))
                continue
            raise LLMError(
                "Groq API was temporarily unavailable or rate-limited."
            ) from None
        except APIError as exc:
            status = getattr(exc, "status_code", None)
            if status == 401:
                raise LLMError(
                    "Groq API authentication failed. Check that GROQ_API_KEY is valid."
                ) from None
            # Some models reject json_object mode for complex schemas; raise clearly.
            raise LLMError(
                f"Groq API returned an error during structured generation (status={status})."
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

"""Groq client — vendored copy of the Discovery Engine's phase0 client.

Behaviourally identical to the original; the ONLY difference is where the
key comes from. The parent version reads `phase0/.env` relative to itself,
which does not exist in a deployment, so this reads the process environment
first and falls back to that same .env when it is present.

Keep in sync with `Discovery Engine/phase0/llm/groq_client.py`. When both
trees are on disk the parent copy is imported instead of this one (see
`build/config.py:add_parent_to_path()`), so drift here is invisible locally
and only shows up deployed — which is the dangerous direction. If you change
the parent, change this.

- Model: llama-3.1-8b-instant (highest free TPD: 500K).
- On HTTP 429: respects Retry-After with exponential backoff, never busy-loops.
- One API key, one account (compliance rule).
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
from dotenv import dotenv_values

# Deployment has no .env; local dev has the parent project's. Environment
# always wins so a deployed secret can never be shadowed by a stale file.
_ENV_FILE = Path(os.environ.get(
    "MVP_ENV_FILE",
    Path(__file__).resolve().parents[3].parent
    / "Discovery Engine" / "phase0" / ".env"))
ENV = {**(dotenv_values(_ENV_FILE) if _ENV_FILE.exists() else {}), **os.environ}

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "llama-3.1-8b-instant"
MAX_RETRIES = 3


class QuotaExhausted(RuntimeError):
    """Raised when Groq is still rate-limited after all retries — the quota
    (per-minute or daily) is genuinely exhausted, not a transient blip.

    Callers MUST catch this type specifically and stop, never fall back: in
    the parent project a generic `except Exception` treated quota exhaustion
    as "use the fallback label and keep going", which silently mislabelled
    real data before it was caught.
    """


@dataclass
class RateLimitState:
    """Parsed from Groq response headers — never estimated locally."""

    limit_requests: int | None = None
    remaining_requests: int | None = None
    reset_requests: str | None = None
    limit_tokens: int | None = None
    remaining_tokens: int | None = None
    reset_tokens: str | None = None

    @classmethod
    def from_headers(cls, headers: httpx.Headers) -> "RateLimitState":
        def _int(name: str) -> int | None:
            val = headers.get(name)
            return int(val) if val and val.isdigit() else None

        return cls(
            limit_requests=_int("x-ratelimit-limit-requests"),
            remaining_requests=_int("x-ratelimit-remaining-requests"),
            reset_requests=headers.get("x-ratelimit-reset-requests"),
            limit_tokens=_int("x-ratelimit-limit-tokens"),
            remaining_tokens=_int("x-ratelimit-remaining-tokens"),
            reset_tokens=headers.get("x-ratelimit-reset-tokens"),
        )


class GroqClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or ENV.get("GROQ_API_KEY") or ""
        if not self.api_key:
            # Deliberately an exception, not SystemExit: deployed, this runs
            # inside a request handler, and killing the worker over a missing
            # optional key would take the whole app down. Every caller in
            # this codebase already falls back to the deterministic path when
            # the client cannot be constructed (D10).
            raise RuntimeError(
                "[groq] GROQ_API_KEY is not set. Create a free key at "
                "https://console.groq.com/keys and set it in the environment."
            )
        self.rate_limits = RateLimitState()

    def chat(self, messages: list[dict], max_tokens: int = 256,
             temperature: float | None = None) -> tuple[str, dict]:
        """Single chat completion. Returns (content, usage).

        Classification/labeling callers must pass an explicit low temperature
        — the parent project measured the SAME batch flipping labels between
        identical back-to-back calls under Groq's default, which silently
        inflated its apparent error rate for weeks.
        """
        payload = {"model": MODEL, "messages": messages, "max_tokens": max_tokens}
        if temperature is not None:
            payload["temperature"] = temperature
        headers = {"Authorization": f"Bearer {self.api_key}"}

        backoff = 2.0
        for attempt in range(1, MAX_RETRIES + 1):
            resp = httpx.post(GROQ_URL, json=payload, headers=headers, timeout=60)
            self.rate_limits = RateLimitState.from_headers(resp.headers)

            if resp.status_code == 429:
                retry_after = float(resp.headers.get("retry-after", backoff))
                wait = max(retry_after, backoff)
                print(f"[groq] 429 rate-limited, waiting {wait:.1f}s "
                      f"(attempt {attempt}/{MAX_RETRIES})")
                time.sleep(wait)
                backoff *= 2
                continue

            resp.raise_for_status()
            body = resp.json()
            return body["choices"][0]["message"]["content"], body.get("usage", {})

        raise QuotaExhausted(f"[groq] still rate-limited after {MAX_RETRIES} attempts")

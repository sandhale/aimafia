"""Optional LLM client (any OpenAI-compatible chat-completions endpoint).

The game works fully without it: AI agents fall back to rule-driven phrase generation. When
configured, the LLM only *words* the chat message - decisions (votes, kills, protections,
investigations) stay rule-based so agents remain legal and can never act on information they
shouldn't have.

Configuration (environment or ``backend/.env``):

* ``LLM_API_KEY``   required to enable (for local servers like Ollama any non-empty value works)
* ``LLM_BASE_URL``  default ``https://api.openai.com/v1``
* ``LLM_MODEL``     default ``gpt-4o-mini``
* ``LLM_TIMEOUT``   seconds per request, default 8
* ``LLM_MAX_TOKENS`` completion budget, default 400 (reasoning models such as gpt-oss spend tokens thinking
  before they answer, so a tiny budget leaves them with no answer)
* ``LLM_REASONING_EFFORT`` optional ``low``/``medium``/``high``; sent only when set (gpt-oss on Bedrock)

Robustness: requests are limited to a few at a time, and after repeated failures the client backs
off for a minute and the agents use their templates, so a slow or broken API never stalls a game.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Optional

import httpx

log = logging.getLogger("mafia.llm")

_REASONING_BLOCK = re.compile(r"<(reasoning|think|thinking)>.*?</\1>", re.DOTALL | re.IGNORECASE)
_REASONING_OPEN = re.compile(r"<(reasoning|think|thinking)>", re.IGNORECASE)

MAX_CONCURRENCY = 4
FAILURES_BEFORE_BACKOFF = 3
BACKOFF_SECONDS = 60.0


class LLMClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 8.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        max_tokens: int = 400,
        reasoning_effort: Optional[str] = None,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)
        self._sem: Optional[asyncio.Semaphore] = None  # created lazily inside the running loop
        self._failures = 0
        self._blocked_until = 0.0
        self.calls = 0
        self.fallbacks = 0

    @classmethod
    def from_env(cls) -> Optional["LLMClient"]:
        key = (os.getenv("LLM_API_KEY") or "").strip()
        if not key:
            return None
        try:
            timeout = float(os.getenv("LLM_TIMEOUT", "8"))
        except ValueError:
            timeout = 8.0
        try:
            max_tokens = int(os.getenv("LLM_MAX_TOKENS", "400"))
        except ValueError:
            max_tokens = 400
        return cls(
            api_key=key,
            base_url=(os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1").strip(),
            model=(os.getenv("LLM_MODEL") or "gpt-4o-mini").strip(),
            timeout=timeout,
            max_tokens=max_tokens,
            reasoning_effort=(os.getenv("LLM_REASONING_EFFORT") or "").strip() or None,
        )

    @property
    def available(self) -> bool:
        return time.monotonic() >= self._blocked_until

    def _record(self, ok: bool, why: str = "") -> None:
        if ok:
            self._failures = 0
            return
        self.fallbacks += 1
        self._failures += 1
        log.warning("LLM call failed, using template fallback: %s", why)
        if self._failures >= FAILURES_BEFORE_BACKOFF:
            self._blocked_until = time.monotonic() + BACKOFF_SECONDS
            self._failures = 0
            log.error("LLM failed %d times in a row - using templates for %ds", FAILURES_BEFORE_BACKOFF, BACKOFF_SECONDS)

    async def complete(self, system: str, user: str) -> Optional[str]:
        """Return the model's reply, or None (caller falls back to its template text)."""
        if not self.available:
            return None
        if self._sem is None:
            self._sem = asyncio.Semaphore(MAX_CONCURRENCY)
        self.calls += 1
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": self.max_tokens,
            "temperature": 0.9,
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        try:
            async with self._sem:
                r = await self._client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=body,
                )
            r.raise_for_status()
            text = (r.json()["choices"][0]["message"]["content"] or "").strip()
        except Exception as exc:  # network / HTTP / format errors -> template fallback
            self._record(False, f"{type(exc).__name__}: {exc}")
            return None
        # Reasoning models may inline their thinking; never let it reach the chat.
        text = _REASONING_BLOCK.sub("", text).strip()
        if _REASONING_OPEN.search(text):  # thinking was cut off before an answer appeared
            self._record(False, "reply was only unfinished reasoning (raise LLM_MAX_TOKENS)")
            return None
        if not text:
            self._record(False, "empty reply")
            return None
        self._record(True)
        return text

    async def aclose(self) -> None:
        await self._client.aclose()

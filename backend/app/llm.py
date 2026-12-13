"""Optional LLM client (any OpenAI-compatible chat-completions endpoint).

The game works fully without it: AI agents fall back to rule-driven phrase
generation. When configured, the LLM only *words* the chat message - decisions
(votes, kills, protections, investigations) stay rule-based so agents remain
legal and can never act on information they shouldn't have.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

import httpx

log = logging.getLogger("mafia.llm")


class LLMClient:
    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 8.0):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._client = httpx.AsyncClient(timeout=timeout)

    @classmethod
    def from_env(cls) -> Optional["LLMClient"]:
        key = os.getenv("LLM_API_KEY")
        if not key:
            return None
        return cls(
            api_key=key,
            base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        )

    async def complete(self, system: str, user: str) -> Optional[str]:
        try:
            r = await self._client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "max_tokens": 80,
                    "temperature": 0.9,
                },
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as exc:  # network/format errors -> template fallback
            log.warning("LLM call failed, using template fallback: %s", exc)
            return None

    async def aclose(self) -> None:
        await self._client.aclose()

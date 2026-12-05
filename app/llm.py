"""Thin LLM layer: a Protocol (so tests can inject fakes) and a Gemini JSON implementation."""
from __future__ import annotations

import json
import os
import re
from typing import Protocol

from dotenv import load_dotenv


class LLMClient(Protocol):
    name: str

    def generate_json(self, prompt: str) -> dict: ...  # raises on failure


class GeminiClient:
    def __init__(self, api_key: str, model: str, timeout_s: int = 60):
        from google import genai
        from google.genai import types
        self.name = model
        self._types = types
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_s * 1000))

    def generate_json(self, prompt: str) -> dict:
        cfg = self._types.GenerateContentConfig(
            temperature=0, response_mime_type="application/json",
            thinking_config=self._types.ThinkingConfig(thinking_level="LOW"))  # default thinking is very slow
        last: Exception | None = None
        for _ in range(2):  # one retry
            try:
                text = self._client.models.generate_content(model=self.name, contents=prompt, config=cfg).text or ""
                text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
                return json.loads(text)
            except Exception as e:
                last = e
        raise RuntimeError(f"Gemini call failed: {type(last).__name__}") from last


def default_clients() -> tuple[LLMClient, LLMClient] | None:
    """(summary, verifier), or None if no API key / model is configured."""
    load_dotenv()
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    chat = os.getenv("GEMINI_CHAT_MODEL")
    if not key or not chat:
        return None
    return GeminiClient(key, chat), GeminiClient(key, os.getenv("GEMINI_VERIFIER_MODEL") or chat)


def unwrap(resp, key: str) -> list[dict]:
    """Models sometimes return a bare list instead of {key: [...]}. Accept both; drop non-dict items."""
    items = resp.get(key, []) if isinstance(resp, dict) else resp
    if not isinstance(items, list):
        raise ValueError(f"expected a list under {key!r}")
    return [i for i in items if isinstance(i, dict)]

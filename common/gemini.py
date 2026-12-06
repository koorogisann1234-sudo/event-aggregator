"""Gemini API (Google AI Studio key in .env as GEMINI_API_KEY), called over plain HTTPS with httpx.

Used for the cheap, high-volume work (finding popular events with Google Search grounding) so Claude's tokens are
kept for the parts that need judgement. The key is read from the environment only; it is never written anywhere.
"""
from __future__ import annotations

import json
import os
import re

import httpx

import common.config  # noqa: F401  (loads .env)

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiError(RuntimeError):
    pass


def _key() -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise GeminiError("GEMINI_API_KEY が .env にありません（Google AI Studio の「API キー」でコピーして貼る）")
    return key


def generate(prompt: str, model: str, *, search: bool = False, timeout: float = 120) -> dict:
    """One call. Returns {"text": str, "sources": [{"title", "uri"}], "queries": [str]}.

    search=True lets Gemini run Google searches; the pages its answer is based on come back as `sources`.
    """
    body: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                  "generationConfig": {"temperature": 0.2}}
    if search:
        body["tools"] = [{"google_search": {}}]
    resp = httpx.post(API.format(model=model), json=body, timeout=timeout,
                      headers={"x-goog-api-key": _key(), "Content-Type": "application/json"})
    if resp.status_code != 200:
        # the error body says which model names exist / which limit was hit; it never contains the key
        raise GeminiError(f"HTTP {resp.status_code}: {resp.text[:400]}")
    data = resp.json()
    cand = (data.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []))
    meta = cand.get("groundingMetadata") or {}
    sources = [{"title": (c.get("web") or {}).get("title", ""), "uri": (c.get("web") or {}).get("uri", "")}
               for c in meta.get("groundingChunks", [])]
    return {"text": text, "sources": sources, "queries": meta.get("webSearchQueries", []),
            "supports": meta.get("groundingSupports", [])}


def parse_json(text: str):
    """The answer as JSON, also when wrapped in ```json fences (grounded answers cannot force a JSON MIME type)."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    raw = m[1] if m else text
    start = min([i for i in (raw.find("["), raw.find("{")) if i >= 0], default=-1)
    if start < 0:
        raise GeminiError(f"JSON が見つかりません: {text[:200]}")
    return json.loads(raw[start:raw.rfind("]" if raw[start] == "[" else "}") + 1])

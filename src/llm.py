"""Provider-agnostic LLM layer.

The agent only depends on the `LLM` protocol: complete(system, messages) -> Completion.
GeminiLLM implements it for the Google Gemini API free tier, with:
- exponential backoff with jitter on 429 / 5xx,
- fallback to a second model when the first is overloaded,
- an on-disk cache keyed by (model, system, messages) so eval re-runs cost no quota.
FakeLLM replays scripted replies for tests and CI without a key.
"""
from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import dataclass
from typing import Protocol

from src.config import CACHE_DIR, GEMINI_API_KEY, GEMINI_FALLBACK_MODELS, GEMINI_MODEL


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    cached: bool = False


class LLM(Protocol):
    name: str

    def complete(self, system: str, messages: list[dict], json_mode: bool = True) -> Completion: ...


class FakeLLM:
    """Returns scripted replies in order (or a function of the last user message)."""

    name = "fake"

    def __init__(self, replies):
        self.replies = list(replies) if not callable(replies) else replies
        self.calls: list[list[dict]] = []

    def complete(self, system, messages, json_mode=True):
        self.calls.append(messages)
        if callable(self.replies):
            text = self.replies(messages)
        else:
            text = self.replies.pop(0)
        text = text if isinstance(text, str) else json.dumps(text)
        return Completion(text=text, input_tokens=len(system + str(messages)) // 4, output_tokens=len(text) // 4)


class GeminiLLM:
    def __init__(self, model: str = GEMINI_MODEL, fallbacks: list[str] | None = None, api_key: str = GEMINI_API_KEY,
                 temperature: float = 0.0, use_cache: bool = True, max_retries: int = 6, namespace: str = ""):
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set (put it in .env)")
        from google import genai  # imported lazily so tests run without the SDK configured

        self._genai = genai
        from google.genai import types

        # without a timeout a dropped connection can hang the process forever (seen during the eval)
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=60_000))
        self.models = [model, *(fallbacks if fallbacks is not None else GEMINI_FALLBACK_MODELS)]
        self.name = model
        self.temperature = temperature
        self.use_cache = use_cache
        self.max_retries = max_retries
        self.namespace = namespace  # separate cache per repeated eval run
        CACHE_DIR.mkdir(exist_ok=True)

    def _key(self, model, system, messages, json_mode):
        raw = json.dumps([model, system, messages, json_mode, self.temperature] + ([self.namespace] if self.namespace else []),
                         sort_keys=True)
        return CACHE_DIR / f"{hashlib.sha256(raw.encode()).hexdigest()[:32]}.json"

    def complete(self, system, messages, json_mode=True):
        from google.genai import types

        contents = [types.Content(role="user" if m["role"] == "user" else "model",
                                  parts=[types.Part(text=m["content"])]) for m in messages]
        cfg = types.GenerateContentConfig(
            system_instruction=system, temperature=self.temperature,
            response_mime_type="application/json" if json_mode else "text/plain",
        )
        last_err = None
        for model in self.models:
            path = self._key(model, system, messages, json_mode)
            if self.use_cache and path.exists():
                d = json.loads(path.read_text(encoding="utf-8"))
                return Completion(**{**d, "cached": True})
            for attempt in range(self.max_retries):
                try:
                    r = self.client.models.generate_content(model=model, contents=contents, config=cfg)
                    u = r.usage_metadata
                    c = Completion(text=r.text or "", input_tokens=u.prompt_token_count or 0,
                                   output_tokens=(u.candidates_token_count or 0) + (getattr(u, "thoughts_token_count", 0) or 0),
                                   model=model)
                    if self.use_cache:
                        path.write_text(json.dumps(c.__dict__), encoding="utf-8")
                    return c
                except Exception as e:  # google.genai.errors.APIError and network errors
                    code = getattr(e, "code", None)
                    last_err = e
                    if code in (429, 500, 502, 503, 504) or code is None:
                        if code == 503 and attempt >= 1:
                            break  # overloaded: try the fallback model
                        delay = min(60, 2 ** attempt * (5 if code == 429 else 1)) + random.random()
                        time.sleep(delay)
                        continue
                    raise
        raise RuntimeError(f"LLM call failed after retries: {str(last_err)[:300]}")


def default_llm(namespace: str = "") -> LLM:
    return GeminiLLM(namespace=namespace)

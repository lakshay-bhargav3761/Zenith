"""LLM provider abstraction. API-based generation only: no model here is fine-tuned or trained by Zenith."""
from __future__ import annotations

import json
import logging
from typing import Protocol

from app.core.config import settings

log = logging.getLogger("zenith.llm")


class LLMUnavailable(RuntimeError):
    pass


class LLMProvider(Protocol):
    name: str

    def generate_json(self, system: str, prompt: str, schema: dict, max_tokens: int = 16000) -> dict: ...


class AnthropicProvider:
    def __init__(self):
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key or None, max_retries=2, timeout=600)
        self.model = settings.llm_model
        self.name = f"llm:{self.model}"

    def generate_json(self, system: str, prompt: str, schema: dict, max_tokens: int = 16000) -> dict:
        a = self._anthropic
        try:
            # Server-side refusal fallback is enabled so a classifier false positive on a
            # harmless study question is retried on a fallback model instead of failing.
            with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": settings.llm_effort, "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                msg = stream.get_final_message()
        except a.AuthenticationError as e:
            raise LLMUnavailable("The LLM provider rejected the API key.") from e
        except a.RateLimitError as e:
            raise LLMUnavailable("The LLM provider is rate-limiting requests. Try again shortly.") from e
        except a.APIStatusError as e:
            raise LLMUnavailable(f"LLM provider error ({e.status_code}).") from e
        except a.APIConnectionError as e:
            raise LLMUnavailable("Could not reach the LLM provider.") from e
        if msg.stop_reason == "refusal":
            raise LLMUnavailable("The model declined this request.")
        if msg.stop_reason == "max_tokens":
            raise LLMUnavailable("The generation was cut off; try fewer questions.")
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMUnavailable("The model returned malformed output.") from e

    def transcribe_image(self, b64: str, media_type: str) -> dict:
        """Transcribe a photographed or scanned page (handwriting, print, maths) into lines with confidence."""
        a = self._anthropic
        system = ("You transcribe study notes from images exactly as written. Do not correct, complete, summarise or add anything. "
                  "Keep the original line order. Write mathematics in LaTeX between $ signs. Write tables as markdown rows. "
                  "Mark each line's confidence: high, medium or low (low = you are guessing). Use [illegible] for unreadable words.")
        try:
            with self.client.beta.messages.stream(
                model=self.model, max_tokens=16000, system=system,
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": b64}},
                    {"type": "text", "text": "Transcribe this page."}]}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": TRANSCRIPTION_SCHEMA}},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            ) as stream:
                msg = stream.get_final_message()
        except a.APIError as e:
            raise LLMUnavailable(f"AI transcription failed ({type(e).__name__}).") from e
        if msg.stop_reason in {"refusal", "max_tokens"}:
            raise LLMUnavailable(f"AI transcription stopped ({msg.stop_reason}).")
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMUnavailable("The transcription was malformed.") from e


def _parse(text: str) -> dict:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError) as e:
        raise LLMUnavailable("The model returned malformed output.") from e
    if not isinstance(data, dict):
        raise LLMUnavailable("The model returned malformed output.")
    return data


class _HttpProvider:
    """Shared by the providers that are called over plain HTTPS. The key is sent in a header and never logged."""

    label = ""

    def __init__(self, base_url: str, transport=None):
        import httpx

        self._httpx = httpx
        self.client = httpx.Client(base_url=base_url.rstrip("/") + "/", timeout=300, transport=transport)

    def _post(self, path: str, body: dict, headers: dict) -> dict:
        import time

        for attempt in range(3):
            try:
                r = self.client.post(path, json=body, headers=headers)
            except self._httpx.TransportError as e:
                if attempt == 2:
                    raise LLMUnavailable("Could not reach the LLM provider.") from e
            else:
                if r.status_code in (401, 403):
                    raise LLMUnavailable("The LLM provider rejected the API key.")
                if r.status_code < 400:
                    try:
                        return r.json()
                    except ValueError as e:
                        raise LLMUnavailable("The LLM provider sent an unreadable reply.") from e
                if r.status_code != 429 and r.status_code < 500:
                    raise LLMUnavailable(f"LLM provider error ({r.status_code}).")
                if attempt == 2:
                    raise LLMUnavailable("The LLM provider is rate-limiting requests. Try again shortly." if r.status_code == 429
                                         else f"LLM provider error ({r.status_code}).")
            time.sleep(attempt + 1)
        raise LLMUnavailable("Could not reach the LLM provider.")  # pragma: no cover


class OpenAIProvider(_HttpProvider):
    """OpenAI chat completions with a strict JSON schema."""

    def __init__(self, api_key: str, model: str, base_url: str, transport=None):
        super().__init__(base_url, transport)
        self._key, self.model, self.name = api_key, model, f"llm:{model}"

    def generate_json(self, system: str, prompt: str, schema: dict, max_tokens: int = 16000) -> dict:
        d = self._post("chat/completions", {
            "model": self.model, "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "result", "strict": True, "schema": schema}},
        }, {"Authorization": f"Bearer {self._key}"})
        choice = (d.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        if msg.get("refusal") or choice.get("finish_reason") == "content_filter":
            raise LLMUnavailable("The model declined this request.")
        if choice.get("finish_reason") == "length":
            raise LLMUnavailable("The generation was cut off; try fewer questions.")
        return _parse(msg.get("content"))


def _gemini_schema(node):
    """Gemini's response schema has no additionalProperties."""
    if isinstance(node, dict):
        return {k: _gemini_schema(v) for k, v in node.items() if k != "additionalProperties"}
    return [_gemini_schema(v) for v in node] if isinstance(node, list) else node


class GeminiProvider(_HttpProvider):
    """Google Gemini generateContent with a response schema."""

    def __init__(self, api_key: str, model: str, base_url: str, transport=None):
        super().__init__(base_url, transport)
        self._key, self.model, self.name = api_key, model, f"llm:{model}"

    def generate_json(self, system: str, prompt: str, schema: dict, max_tokens: int = 16000) -> dict:
        d = self._post(f"models/{self.model}:generateContent", {
            "systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": _gemini_schema(schema), "maxOutputTokens": max_tokens},
        }, {"x-goog-api-key": self._key})
        if (d.get("promptFeedback") or {}).get("blockReason"):
            raise LLMUnavailable("The model declined this request.")
        c = (d.get("candidates") or [{}])[0]
        reason = c.get("finishReason")
        if reason == "MAX_TOKENS":
            raise LLMUnavailable("The generation was cut off; try fewer questions.")
        if reason not in (None, "STOP"):
            raise LLMUnavailable("The model declined this request.")
        return _parse("".join(p.get("text", "") for p in (c.get("content") or {}).get("parts") or [] if not p.get("thought")))


TRANSCRIPTION_SCHEMA = {
    "type": "object",
    "properties": {
        "content_type": {"type": "string", "enum": ["printed", "handwriting", "math", "table", "mixed", "empty"]},
        "lines": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"}, "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "kind": {"type": "string", "enum": ["text", "math", "table"]}},
            "required": ["text", "confidence", "kind"], "additionalProperties": False}},
        "notes": {"type": "string"},
    },
    "required": ["content_type", "lines", "notes"],
    "additionalProperties": False,
}


_provider: LLMProvider | None = None
_checked = False


def _configured() -> LLMProvider | None:
    want = settings.llm_provider.strip().lower()
    if want in ("auto", "anthropic") and (settings.anthropic_api_key or settings.llm_use_cli_profile):
        return AnthropicProvider()
    for name, key, model, base, cls in (("openai", settings.openai_api_key, settings.openai_model, settings.openai_base_url, OpenAIProvider),
                                        ("gemini", settings.gemini_api_key, settings.gemini_model, settings.gemini_base_url, GeminiProvider)):
        if want in ("auto", name) and key:
            if model:
                return cls(key, model, base)
            log.warning("%s_API_KEY is set but %s_MODEL is not, so this provider is not used", name.upper(), name.upper())
    return None


def get_provider() -> LLMProvider | None:
    """Return the configured provider, or None when no LLM is configured (templates and the VARC library only)."""
    global _provider, _checked
    if _checked:
        return _provider
    _checked = True
    try:
        _provider = _configured()
    except Exception as e:  # pragma: no cover
        log.warning("LLM provider unavailable: %s", type(e).__name__)
    return _provider


def set_provider(p: LLMProvider | None) -> None:
    """Testing hook."""
    global _provider, _checked
    _provider, _checked = p, True


QUESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "context": {"type": "string"},
                    "questions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "topic_code": {"type": "string"},
                                "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
                                "qtype": {"type": "string", "enum": ["mcq", "tita"]},
                                "stem": {"type": "string"},
                                "options": {"type": "array", "items": {"type": "string"}},
                                "correct_answer": {"type": "string"},
                                "explanation": {"type": "string"},
                                "formulas": {"type": "array", "items": {"type": "string"}},
                                "answer_expression": {"type": "string"},
                                "source_chunk_ids": {"type": "array", "items": {"type": "string"}},
                                "concept_id": {"type": "string"},
                                "tested_skill": {"type": "string"},
                            },
                            "required": ["topic_code", "difficulty", "qtype", "stem", "options", "correct_answer",
                                         "explanation", "formulas", "answer_expression", "source_chunk_ids", "concept_id", "tested_skill"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["title", "context", "questions"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["groups"],
    "additionalProperties": False,
}

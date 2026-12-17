"""LLM provider adapters for NVIDIA (OpenAI-compatible), Gemini, and an optional local server.

Each provider turns a list of chat messages into one HTTP request and parses the reply.
Any failure is raised as ProviderError with a `kind` so the client can decide how long
to rest that provider before using it again.

Uses only the Python standard library, so it runs on a fresh Raspberry Pi OS install.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

# kinds of failure
RATE_LIMIT = "rate_limit"      # HTTP 429 or quota exhausted: the "overused key" case
AUTH = "auth"                  # HTTP 401/403: wrong or revoked key
SERVER = "server"              # HTTP 5xx
NETWORK = "network"            # no internet, DNS failure, timeout
BAD_REQUEST = "bad_request"    # HTTP 400/404/422: usually a wrong model name or bad input
BAD_RESPONSE = "bad_response"  # 200 but no usable text (e.g. safety block, empty reply)


class ProviderError(Exception):
    def __init__(self, kind: str, message: str, status: Optional[int] = None,
                 retry_after: Optional[float] = None):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retry_after = retry_after


@dataclass
class HttpResponse:
    status: int
    headers: dict
    body: dict


# A transport takes (url, headers, json_body, timeout_s) and returns HttpResponse.
# It is swappable so tests can run without the network.
Transport = Callable[[str, dict, dict, float], HttpResponse]


def urllib_transport(url: str, headers: dict, body: dict, timeout: float) -> HttpResponse:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return HttpResponse(resp.status, dict(resp.headers), _parse_json(resp.read()))
    except urllib.error.HTTPError as e:
        return HttpResponse(e.code, dict(e.headers or {}), _parse_json(e.read()))
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise ProviderError(NETWORK, f"network error: {e}") from e


def _parse_json(raw: bytes) -> dict:
    try:
        parsed = json.loads(raw.decode("utf-8") or "{}")
        return parsed if isinstance(parsed, dict) else {"_raw": parsed}
    except (ValueError, UnicodeDecodeError):
        return {"_raw": raw[:500].decode("utf-8", "replace")}


def _retry_after(headers: dict) -> Optional[float]:
    for k, v in headers.items():
        if k.lower() == "retry-after":
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
    return None


def detail_full(resp: HttpResponse) -> str:
    return json.dumps(resp.body)


def _raise_for_status(name: str, resp: HttpResponse) -> None:
    s = resp.status
    if 200 <= s < 300:
        return
    detail = json.dumps(resp.body)[:300]
    if s == 429:
        raise ProviderError(RATE_LIMIT, f"{name}: rate limited ({detail})", s, _retry_after(resp.headers))
    # Gemini reports a bad key as 400 INVALID_ARGUMENT with reason API_KEY_INVALID
    # (verified against the live API), so treat that as an auth failure too.
    if s in (401, 403) or (s == 400 and "API_KEY_INVALID" in detail_full(resp)):
        raise ProviderError(AUTH, f"{name}: key rejected ({s})", s)
    if s >= 500:
        raise ProviderError(SERVER, f"{name}: server error {s} ({detail})", s, _retry_after(resp.headers))
    raise ProviderError(BAD_REQUEST, f"{name}: request rejected {s} ({detail})", s)


class Provider:
    name = "base"
    model = ""
    supports_vision = False

    def complete(self, messages: list, max_tokens: int, temperature: float,
                 timeout: float, transport: Transport) -> str:
        raise NotImplementedError


class OpenAICompatibleProvider(Provider):
    """NVIDIA's API (integrate.api.nvidia.com) and Ollama/llama.cpp servers speak this format."""

    def __init__(self, name: str, base_url: str, model: str, api_key: Optional[str] = None):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key

    def complete(self, messages, max_tokens, temperature, timeout, transport):
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        body = {"model": self.model, "messages": messages,
                "max_tokens": max_tokens, "temperature": temperature}
        resp = transport(f"{self.base_url}/chat/completions", headers, body, timeout)
        _raise_for_status(self.name, resp)
        try:
            text = resp.body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(BAD_RESPONSE, f"{self.name}: unexpected reply shape")
        if not text or not text.strip():
            raise ProviderError(BAD_RESPONSE, f"{self.name}: empty reply")
        return text.strip()


def nvidia_provider(api_key: str, model: str) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider("nvidia", "https://integrate.api.nvidia.com/v1", model, api_key)


class GeminiProvider(Provider):
    """Google Gemini REST API (generativelanguage.googleapis.com, v1beta generateContent)."""

    BASE = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, model: str, thinking_budget: Optional[int] = None,
                 thinking_level: Optional[str] = None):
        self.name = "gemini"
        self.model = model
        self._api_key = api_key
        # Gemini 2.5 "thinking" tokens count against maxOutputTokens, so short robot replies
        # can come back empty. thinking_budget=0 turns thinking off on gemini-2.5-flash.
        self.thinking_budget = thinking_budget
        # Gemini 3.x uses thinkingLevel instead ("low" is much faster than the default).
        self.thinking_level = thinking_level

    def complete(self, messages, max_tokens, temperature, timeout, transport):
        system_parts = [{"text": m["content"]} for m in messages if m["role"] == "system"]
        contents = [
            {"role": "model" if m["role"] == "assistant" else "user",
             "parts": [{"text": m["content"]}]}
            for m in messages if m["role"] != "system"
        ]
        body = {"contents": contents,
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature}}
        if self.thinking_level:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        elif self.thinking_budget is not None:
            body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": self.thinking_budget}
        if system_parts:
            body["systemInstruction"] = {"parts": system_parts}
        return self._generate(body, timeout, transport)

    supports_vision = True

    def see(self, prompt, jpegs, max_tokens, timeout, transport):
        """Describe photos: prompt + JPEG bytes (Gemini models accept images inline)."""
        import base64
        parts = [{"text": prompt}] + [
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(j).decode("ascii")}}
            for j in jpegs]
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2}}
        if self.thinking_level:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        elif self.thinking_budget is not None:
            body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": self.thinking_budget}
        return self._generate(body, timeout, transport)

    supports_hearing = True

    def hear(self, prompt, wav, timeout, transport):
        """Write down what is said in a WAV clip (Gemini models accept audio inline)."""
        import base64
        parts = [{"text": prompt},
                 {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(wav).decode("ascii")}}]
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"maxOutputTokens": 300, "temperature": 0.0}}
        if self.thinking_level:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
        elif self.thinking_budget is not None:
            body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": self.thinking_budget}
        return self._generate(body, timeout, transport)

    def _generate(self, body, timeout, transport):
        # Key goes in a header, not the URL, so it never shows up in logs of URLs.
        headers = {"x-goog-api-key": self._api_key}
        resp = transport(f"{self.BASE}/{self.model}:generateContent", headers, body, timeout)
        _raise_for_status(self.name, resp)
        candidates = resp.body.get("candidates") or []
        if not candidates:
            reason = (resp.body.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise ProviderError(BAD_RESPONSE, f"gemini: no answer ({reason})")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise ProviderError(BAD_RESPONSE,
                                f"gemini: empty reply ({candidates[0].get('finishReason')})")
        return text

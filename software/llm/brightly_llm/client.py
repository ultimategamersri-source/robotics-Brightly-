"""Failover LLM client: tries providers in order and swaps away from an overused key.

How the swap works:
  * Providers are tried in preference order (LLM_PROVIDER_ORDER, default gemini,nvidia).
  * When a provider fails it is "rested" for a while depending on why it failed:
      - rate limited (HTTP 429)  -> Retry-After seconds if given, else 60 s
      - key rejected (401/403)   -> 1 hour (fix the key; no point hammering)
      - server error / no net    -> 15 s
      - empty or blocked reply   -> no rest, just try the next one for this call
      - bad request (400/404)    -> no rest, try the next one (often a wrong model name)
  * A self-imposed daily cap per provider (e.g. GEMINI_DAILY_LIMIT=1400) makes the client
    swap *before* a free tier is exhausted. Counts reset at local midnight.
  * While a provider rests, calls go to the next one. When the rest is over it is
    preferred again.
  * If every provider is resting, the client still makes one attempt on each (soonest
    available first, skipping rejected keys) instead of failing outright, because a
    rescue robot should keep trying. If all of those fail, AllProvidersFailed is raised
    so the caller can fall back to scripted offline speech.

Keys only come from environment variables. They are never logged.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import providers as P

log = logging.getLogger("brightly_llm")

REST_SECONDS = {
    P.RATE_LIMIT: 60.0,
    P.AUTH: 3600.0,
    P.SERVER: 15.0,
    P.NETWORK: 15.0,
    P.BAD_RESPONSE: 0.0,
    P.BAD_REQUEST: 0.0,
}


class AllProvidersFailed(Exception):
    def __init__(self, errors: list):
        self.errors = errors  # list of (provider_name, ProviderError)
        summary = "; ".join(f"{n}: {e.kind}" for n, e in errors) or "no providers configured"
        super().__init__(f"all LLM providers failed ({summary})")


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    latency_s: float
    failed_over_from: list = field(default_factory=list)


@dataclass
class _Slot:
    provider: P.Provider
    daily_limit: int = 0
    rest_until: float = 0.0
    last_error: Optional[str] = None
    used_today: int = 0


class FailoverLLM:
    def __init__(self, providers: list, daily_limits: Optional[dict] = None,
                 timeout_s: float = 20.0, transport: P.Transport = P.urllib_transport,
                 state_path: Optional[str] = None,
                 clock: Callable[[], float] = time.monotonic,
                 today: Callable[[], str] = lambda: _dt.date.today().isoformat()):
        daily_limits = daily_limits or {}
        self._slots = [_Slot(p, int(daily_limits.get(p.name, 0) or 0)) for p in providers]
        self._timeout = timeout_s
        self._transport = transport
        self._state_path = state_path
        self._clock = clock
        self._today = today
        self._day = today()
        self._lock = threading.Lock()
        self._load_state()

    # ---- public -------------------------------------------------------------------

    def chat(self, messages: list, max_tokens: int = 400, temperature: float = 0.6) -> LLMResult:
        """messages: [{"role": "system"|"user"|"assistant", "content": "..."}]"""
        errors = []
        for slot in self._attempt_order():
            start = time.monotonic()
            try:
                text = slot.provider.complete(messages, max_tokens, temperature,
                                              self._timeout, self._transport)
            except P.ProviderError as e:
                self._record_failure(slot, e)
                errors.append((slot.provider.name, e))
                continue
            self._record_success(slot)
            return LLMResult(text, slot.provider.name, slot.provider.model,
                             time.monotonic() - start, [n for n, _ in errors])
        raise AllProvidersFailed(errors)

    def vision(self, prompt: str, jpegs: list, max_tokens: int = 400) -> LLMResult:
        """Describe photos (JPEG bytes) with the first provider that can see (Gemini).
        Same resting/failover rules as chat(); providers without vision are skipped."""
        errors = []
        slots = [s for s in self._attempt_order() if getattr(s.provider, "supports_vision", False)]
        for slot in slots:
            start = time.monotonic()
            try:
                text = slot.provider.see(prompt, jpegs, max_tokens, max(self._timeout, 30.0), self._transport)
            except P.ProviderError as e:
                self._record_failure(slot, e)
                errors.append((slot.provider.name, e))
                continue
            self._record_success(slot)
            return LLMResult(text, slot.provider.name, slot.provider.model,
                             time.monotonic() - start, [n for n, _ in errors])
        if not slots:
            errors.append(("none", P.ProviderError(P.BAD_REQUEST, "no provider that can see photos (needs a Gemini key)")))
        raise AllProvidersFailed(errors)

    def ask(self, prompt: str, system: Optional[str] = None, **kw) -> LLMResult:
        msgs = ([{"role": "system", "content": system}] if system else [])
        msgs.append({"role": "user", "content": prompt})
        return self.chat(msgs, **kw)

    def status(self) -> list:
        """Per-provider health, safe to show on the support portal (no keys)."""
        now = self._clock()
        with self._lock:
            self._roll_day()
            return [{
                "provider": s.provider.name,
                "model": s.provider.model,
                "available": self._usable(s, now),
                "resting_for_s": max(0.0, round(s.rest_until - now, 1)),
                "used_today": s.used_today,
                "daily_limit": s.daily_limit or None,
                "last_error": s.last_error,
            } for s in self._slots]

    # ---- internals ----------------------------------------------------------------

    def _usable(self, s: _Slot, now: float) -> bool:
        over_cap = s.daily_limit and s.used_today >= s.daily_limit
        return now >= s.rest_until and not over_cap

    def _attempt_order(self) -> list:
        now = self._clock()
        with self._lock:
            self._roll_day()
            ready = [s for s in self._slots if self._usable(s, now)]
            if ready:
                return ready
            # Everyone is resting or capped: last-ditch, soonest-available first,
            # but never retry a key that was rejected.
            fallback = [s for s in self._slots if s.last_error != P.AUTH or now >= s.rest_until]
            if fallback:
                log.warning("all LLM providers resting; trying anyway")
            return sorted(fallback, key=lambda s: s.rest_until)

    def _record_failure(self, s: _Slot, e: P.ProviderError) -> None:
        rest = REST_SECONDS.get(e.kind, 15.0)
        if e.kind in (P.RATE_LIMIT, P.SERVER) and e.retry_after:
            rest = min(max(e.retry_after, 1.0), 3600.0)
        with self._lock:
            s.last_error = e.kind
            if rest:
                s.rest_until = self._clock() + rest
        log.warning("LLM %s failed (%s); resting %.0fs; detail: %s",
                    s.provider.name, e.kind, rest, e)

    def _record_success(self, s: _Slot) -> None:
        with self._lock:
            self._roll_day()
            s.used_today += 1
            s.last_error = None
            s.rest_until = 0.0
            if s.daily_limit and s.used_today >= s.daily_limit:
                log.warning("LLM %s reached its daily cap (%d); swapping",
                            s.provider.name, s.daily_limit)
            self._save_state()

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day = today
            for s in self._slots:
                s.used_today = 0

    def _load_state(self) -> None:
        if not self._state_path or not os.path.exists(self._state_path):
            return
        try:
            with open(self._state_path) as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if data.get("day") != self._day:
            return
        for s in self._slots:
            s.used_today = int(data.get("used", {}).get(s.provider.name, 0))

    def _save_state(self) -> None:
        if not self._state_path:
            return
        data = {"day": self._day, "used": {s.provider.name: s.used_today for s in self._slots}}
        tmp = self._state_path + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self._state_path)
        except OSError as e:
            log.warning("could not save LLM usage state: %s", e)


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env reader so no extra package is needed. Existing env vars win."""
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def from_env(env: Optional[dict] = None, **kw) -> FailoverLLM:
    """Build the client from environment variables (see .env.example)."""
    env = os.environ if env is None else env
    built = {}
    if env.get("NVIDIA_API_KEY"):
        built["nvidia"] = P.nvidia_provider(
            env["NVIDIA_API_KEY"], env.get("NVIDIA_MODEL", "minimaxai/minimax-m3.1-flash"))
    if env.get("GEMINI_API_KEY"):
        budget = env.get("GEMINI_THINKING_BUDGET", "").strip()
        built["gemini"] = P.GeminiProvider(
            env["GEMINI_API_KEY"], env.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            int(budget) if budget else None,
            env.get("GEMINI_THINKING_LEVEL", "").strip() or None)
    if env.get("LOCAL_LLM_BASE_URL"):
        built["local"] = P.OpenAICompatibleProvider(
            "local", env["LOCAL_LLM_BASE_URL"], env.get("LOCAL_LLM_MODEL", "local"))

    order = [n.strip() for n in env.get("LLM_PROVIDER_ORDER", "gemini,nvidia,local").split(",")]
    order += [n for n in built if n not in order]  # anything configured but not listed goes last
    chosen = [built[n] for n in order if n in built]
    if not chosen:
        raise RuntimeError("No LLM configured: set NVIDIA_API_KEY and/or GEMINI_API_KEY")

    limits = {n: int(env.get(f"{n.upper()}_DAILY_LIMIT", "0") or 0) for n in built}
    kw.setdefault("timeout_s", float(env.get("LLM_TIMEOUT_S", "20")))
    kw.setdefault("state_path", env.get("BRIGHTLY_LLM_STATE") or None)
    return FailoverLLM(chosen, daily_limits=limits, **kw)

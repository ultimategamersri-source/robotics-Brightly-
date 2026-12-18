"""Failover LLM client: tries providers in order and swaps away from an overused key.

How the swap works:
  * Providers are tried in preference order (LLM_PROVIDER_ORDER, default gemini,nvidia).
  * When a provider fails it is "rested" for a while depending on why it failed:
      - rate limited (HTTP 429)  -> Retry-After seconds if given, else 60 s
      - key rejected (401/403)   -> 1 hour (fix the key; no point hammering)
      - server error / no net    -> 15 s, then 30, 60, 120, 240, 300 s while it keeps failing
      - empty or blocked reply   -> no rest, just try the next one for this call
      - bad request (400)        -> no rest, try the next one
      - model not found (404)    -> 10 minutes (a wrong or retired model name won't come back)
  * start_watch(): while a provider is failing, questions skip it and a background thread asks it a tiny
    question when its rest is over; it is used again as soon as it answers (no customer waits for it).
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
    fails_in_row: int = 0              # failures since the last answer (0 = working)
    last_ok_t: Optional[float] = None  # wall-clock times, for the console
    last_fail_t: Optional[float] = None
    down_since_t: Optional[float] = None
    detail: Optional[str] = None       # the last problem in plain words
    latency_s: Optional[float] = None  # how long the last answer took
    hear_rest_until: float = 0.0       # hearing (speech -> text) rests on its own, apart from chat
    hear_fails: int = 0
    hear_ok_t: Optional[float] = None
    hear_fail_t: Optional[float] = None
    hear_detail: Optional[str] = None
    hear_latency_s: Optional[float] = None


def plain_reason(e: "P.ProviderError") -> str:
    """A failure in a few plain words for the console (never contains a key)."""
    msg = str(e).lower()
    if e.kind == P.RATE_LIMIT:
        return "too many requests (429)" + (f", wait {int(e.retry_after)} s" if e.retry_after else "")
    if e.kind == P.AUTH:
        return "key rejected: check the API key"
    if e.kind == P.SERVER:
        busy = any(w in msg for w in ("high demand", "overloaded", "unavailable", "try again later"))
        return f"server error {e.status or ''}".strip() + (" (busy: high demand)" if busy else "")
    if e.kind == P.NETWORK:
        return "no answer in time (timed out)" if "timed out" in msg or "timeout" in msg else "no connection to the AI"
    if e.kind == P.BAD_REQUEST:
        if e.status == 404 or "not found" in msg:
            return "model not found (404): check the model name"
        return f"request rejected ({e.status or '?'})"
    return "empty or blocked answer"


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
        self._probing = False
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
            self._record_success(slot, time.monotonic() - start)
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
            self._record_success(slot, time.monotonic() - start)
            return LLMResult(text, slot.provider.name, slot.provider.model,
                             time.monotonic() - start, [n for n, _ in errors])
        if not slots:
            errors.append(("none", P.ProviderError(P.BAD_REQUEST, "no provider that can see photos (needs a Gemini key)")))
        raise AllProvidersFailed(errors)

    def can_hear(self) -> bool:
        return any(getattr(s.provider, "supports_hearing", False) for s in self._slots)

    def hear(self, prompt: str, wav: bytes, timeout: float = 8.0) -> LLMResult:
        """Write down speech (WAV bytes) with the first provider that can hear (Gemini).

        Hearing has its OWN rest, separate from chat: when Gemini failed a chat question (busy, 429) and chat
        moved to NVIDIA, hearing still asks Gemini (before session 14 it then silently used the Pi's English-only
        whisper, which is why the robot "did not understand" while online). Only a rejected key, or hearing's own
        recent failures, skip it. A failure here does not count against the provider for chat."""
        errors = []
        now = self._clock()
        with self._lock:
            slots = [s for s in self._slots if getattr(s.provider, "supports_hearing", False)
                     and not (s.last_error == P.AUTH and now < s.rest_until)]
            ready = [s for s in slots if now >= s.hear_rest_until]
        if slots and not ready:                    # resting after failures: whisper at once, no waiting
            soon = min(s.hear_rest_until for s in slots) - now
            raise AllProvidersFailed([(slots[0].provider.name, P.ProviderError(
                P.NETWORK, f"online hearing rests {soon:.0f} s more after: {slots[0].hear_detail or 'a failure'}"))])
        for slot in ready:
            start = time.monotonic()
            try:
                text = slot.provider.hear(prompt, wav, timeout, self._transport)
            except P.ProviderError as e:
                errors.append((slot.provider.name, e))
                self._hear_failed(slot, e)
                continue
            latency = time.monotonic() - start
            with self._lock:
                slot.hear_fails = 0
                slot.hear_rest_until = 0.0
                slot.hear_detail = None
                slot.hear_ok_t = time.time()
                slot.hear_latency_s = latency
            return LLMResult(text, slot.provider.name, getattr(slot.provider, "hear_model", None) or slot.provider.model,
                             latency, [n for n, _ in errors])
        if not errors:
            why = "the Gemini key was rejected" if slots else "no provider that can hear (needs a Gemini key)"
            errors.append(("none", P.ProviderError(P.AUTH if slots else P.BAD_REQUEST, why)))
        raise AllProvidersFailed(errors)

    def hear_status(self) -> Optional[dict]:
        """Online hearing's health for the console (no keys)."""
        now = self._clock()
        with self._lock:
            for s in self._slots:
                if getattr(s.provider, "supports_hearing", False):
                    return {"provider": s.provider.name,
                            "model": getattr(s.provider, "hear_model", None) or s.provider.model,
                            "ok_t": s.hear_ok_t, "fail_t": s.hear_fail_t, "fails": s.hear_fails,
                            "detail": s.hear_detail, "resting_for_s": max(0.0, round(s.hear_rest_until - now, 1)),
                            "latency_s": None if s.hear_latency_s is None else round(s.hear_latency_s, 2)}
        return None

    def _hear_failed(self, s: "_Slot", e: "P.ProviderError") -> None:
        """Hearing failed: rest hearing a little (a dead network should not cost every sentence a long wait)."""
        if e.kind == P.RATE_LIMIT:
            rest = min(max(e.retry_after or 20.0, 5.0), 120.0)
        elif e.kind in (P.NETWORK, P.SERVER):
            rest = min(10.0 * 2 ** min(s.hear_fails, 3), 60.0)        # 10, 20, 40, 60 s
        elif e.kind == P.AUTH:
            rest = 3600.0
        else:
            rest = 0.0                                                 # empty / odd answer: next sentence tries again
        with self._lock:
            s.hear_fails += 1
            s.hear_fail_t = time.time()
            s.hear_detail = plain_reason(e)
            s.hear_rest_until = self._clock() + rest
        log.warning("LLM %s hearing failed (%s); hearing rests %.0fs", s.provider.name, e.kind, rest)

    def ask(self, prompt: str, system: Optional[str] = None, **kw) -> LLMResult:
        msgs = ([{"role": "system", "content": system}] if system else [])
        msgs.append({"role": "user", "content": prompt})
        return self.chat(msgs, **kw)

    def status(self) -> list:
        """Per-provider health, safe to show on the support portal (no keys).
        state: 'ok' (answered last time), 'down' (failed 2+ times in a row, or a key/model problem),
        'trouble' (failed once), 'unused' (not asked yet today), 'resting' (only the daily cap)."""
        now = self._clock()
        with self._lock:
            self._roll_day()
            out = []
            for s in self._slots:
                if s.fails_in_row >= 2 or s.last_error in (P.AUTH,) or (s.detail or '').startswith('model not found'):
                    state = 'down' if s.fails_in_row else 'ok'
                elif s.fails_in_row == 1:
                    state = 'trouble'
                elif s.daily_limit and s.used_today >= s.daily_limit:
                    state = 'resting'
                elif s.last_ok_t is None:
                    state = 'unused'
                else:
                    state = 'ok'
                out.append({
                    "provider": s.provider.name,
                    "model": s.provider.model,
                    "available": self._usable(s, now),
                    "state": state,
                    "resting_for_s": max(0.0, round(s.rest_until - now, 1)),
                    "used_today": s.used_today,
                    "daily_limit": s.daily_limit or None,
                    "last_error": s.last_error,
                    "detail": s.detail,
                    "fails_in_row": s.fails_in_row,
                    "last_ok_t": s.last_ok_t,
                    "last_fail_t": s.last_fail_t,
                    "down_since_t": s.down_since_t,
                    "latency_s": None if s.latency_s is None else round(s.latency_s, 1),
                })
            return out

    def probe(self, name: Optional[str] = None, force: bool = False) -> list:
        """Ask each provider (or one) a tiny question, now, without failing over: for the console's
        "Test the AI" and for the background check. A provider that is resting is only asked when its rest
        is over (or force=True). Returns [{provider, ok, latency_s, detail}]."""
        results = []
        msgs = [{"role": "user", "content": "Reply with the single word OK."}]
        now = self._clock()
        for s in list(self._slots):
            if name and s.provider.name != name:
                continue
            if not force and now < s.rest_until:
                continue
            start = time.monotonic()
            try:
                s.provider.complete(msgs, 64, 0.0, self._timeout, self._transport)
            except P.ProviderError as e:
                if e.kind == P.BAD_RESPONSE:          # it answered (empty / thinking used the tokens): it is up
                    self._record_success(s, time.monotonic() - start, count=False)
                    results.append({"provider": s.provider.name, "ok": True,
                                    "latency_s": round(time.monotonic() - start, 1), "detail": None})
                    continue
                self._record_failure(s, e)
                results.append({"provider": s.provider.name, "ok": False,
                                "latency_s": round(time.monotonic() - start, 1), "detail": plain_reason(e)})
                continue
            self._record_success(s, time.monotonic() - start, count=False)
            results.append({"provider": s.provider.name, "ok": True,
                            "latency_s": round(time.monotonic() - start, 1), "detail": None})
        return results

    def start_watch(self, every_s: float = 10.0) -> None:
        """Background check: while a provider is failing, customers' questions skip it (no waiting for a
        dead server), and this thread asks it a tiny question whenever its rest is over. When it answers,
        it is used again. Healthy providers are never probed (no extra cost)."""
        if self._probing:
            return
        self._probing = True

        def loop():
            while self._probing:
                time.sleep(every_s)
                now = self._clock()
                for s in list(self._slots):
                    if s.fails_in_row and now >= s.rest_until and s.last_error != P.AUTH:
                        try:
                            self.probe(s.provider.name)
                        except Exception as e:      # never let the watcher die
                            log.warning("LLM watch: %s", e)
        threading.Thread(target=loop, daemon=True, name="llm-watch").start()

    # ---- internals ----------------------------------------------------------------

    def _usable(self, s: _Slot, now: float) -> bool:
        over_cap = s.daily_limit and s.used_today >= s.daily_limit
        if self._probing and s.fails_in_row:     # the watcher checks it first: nobody waits for a dead server
            return False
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
        elif e.kind in (P.SERVER, P.NETWORK) and s.fails_in_row:
            rest = min(rest * 2 ** min(s.fails_in_row, 5), 300.0)    # still failing: 30, 60, 120, 240, 300 s
        elif e.kind == P.BAD_REQUEST and (e.status == 404 or "not found" in str(e).lower()):
            rest = 600.0                                               # a wrong / retired model won't come back
        with self._lock:
            s.last_error = e.kind
            s.detail = plain_reason(e)
            if rest:
                s.rest_until = self._clock() + rest
            if e.kind == P.BAD_RESPONSE:          # it answered (blocked / empty): the server itself works
                return
            s.fails_in_row += 1
            s.last_fail_t = time.time()
            if s.down_since_t is None:
                s.down_since_t = s.last_fail_t
        log.warning("LLM %s failed (%s); resting %.0fs; detail: %s",
                    s.provider.name, e.kind, rest, e)

    def _record_success(self, s: _Slot, latency: Optional[float] = None, count: bool = True) -> None:
        with self._lock:
            self._roll_day()
            if count:
                s.used_today += 1
            s.last_error = None
            s.rest_until = 0.0
            s.fails_in_row = 0
            s.down_since_t = None
            s.detail = None
            s.last_ok_t = time.time()
            if latency is not None:
                s.latency_s = latency
            if count and s.daily_limit and s.used_today >= s.daily_limit:
                log.warning("LLM %s reached its daily cap (%d); swapping",
                            s.provider.name, s.daily_limit)
            if count:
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
            env.get("GEMINI_THINKING_LEVEL", "").strip() or None,
            hear_model=env.get("GEMINI_HEAR_MODEL", "").strip() or None,
            hear_thinking=env.get("GEMINI_HEAR_THINKING", "").strip() or None)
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

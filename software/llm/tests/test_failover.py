"""Offline tests: a fake transport stands in for the internet, so no keys are needed.
Run from software/llm:   python -m unittest -v
"""
import os
import tempfile
import unittest

from brightly_llm import AllProvidersFailed, FailoverLLM, from_env
from brightly_llm import providers as P


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def gemini_ok(text="hi from gemini"):
    return P.HttpResponse(200, {}, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


def nvidia_ok(text="hi from nvidia"):
    return P.HttpResponse(200, {}, {"choices": [{"message": {"content": text}}]})


class FakeTransport:
    """Replies by host. Each host has a queue of responses; the last one repeats."""

    def __init__(self, gemini, nvidia):
        self.script = {"googleapis": list(gemini), "nvidia": list(nvidia)}
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        host = "googleapis" if "googleapis" in url else "nvidia"
        self.calls.append((host, url, headers, body))
        q = self.script[host]
        item = q.pop(0) if len(q) > 1 else q[0]
        if isinstance(item, Exception):
            raise item
        return item


def make(transport, clock=None, **kw):
    providers = [P.GeminiProvider("G-KEY", "gemini-test"),
                 P.nvidia_provider("N-KEY", "nvidia-test")]
    return FailoverLLM(providers, transport=transport, clock=clock or FakeClock(), **kw)


class FailoverTests(unittest.TestCase):
    def test_hear_sends_audio_to_gemini_and_does_not_rest_chat(self):
        t = FakeTransport([P.HttpResponse(500, {}, {}), gemini_ok("principal office enga")], [nvidia_ok()])
        llm = make(t)
        self.assertTrue(llm.can_hear())
        with self.assertRaises(AllProvidersFailed):            # nvidia can't hear: no fallback to it
            llm.hear("write it down", b"RIFF....WAVE")
        self.assertEqual(llm.hear("write it down", b"RIFF....WAVE").text, "principal office enga")
        part = t.calls[-1][3]["contents"][0]["parts"][1]["inline_data"]
        self.assertEqual(part["mime_type"], "audio/wav")
        self.assertEqual(llm.ask("hello").provider, "gemini")   # a hearing failure didn't rest gemini for chat

    def test_uses_first_provider_when_healthy(self):
        t = FakeTransport([gemini_ok()], [nvidia_ok()])
        r = make(t).ask("hello")
        self.assertEqual((r.provider, r.text), ("gemini", "hi from gemini"))
        self.assertEqual([c[0] for c in t.calls], ["googleapis"])

    def test_rate_limit_swaps_and_sticks_until_rest_ends(self):
        clock = FakeClock()
        t = FakeTransport([P.HttpResponse(429, {"Retry-After": "30"}, {}), gemini_ok()],
                          [nvidia_ok()])
        llm = make(t, clock)
        r1 = llm.ask("a")
        self.assertEqual(r1.provider, "nvidia")
        self.assertEqual(r1.failed_over_from, ["gemini"])
        clock.t += 10
        self.assertEqual(llm.ask("b").provider, "nvidia")   # gemini still resting
        clock.t += 25
        self.assertEqual(llm.ask("c").provider, "gemini")   # rest over, preferred again

    def test_daily_cap_swaps_before_quota_runs_out(self):
        today = ["2026-11-28"]
        t = FakeTransport([gemini_ok()], [nvidia_ok()])
        llm = make(t, daily_limits={"gemini": 2}, today=lambda: today[0])
        got = [llm.ask(str(i)).provider for i in range(4)]
        self.assertEqual(got, ["gemini", "gemini", "nvidia", "nvidia"])
        today[0] = "2026-11-29"
        self.assertEqual(llm.ask("new day").provider, "gemini")

    def test_bad_key_rests_for_an_hour(self):
        clock = FakeClock()
        t = FakeTransport([P.HttpResponse(403, {}, {}), gemini_ok()], [nvidia_ok()])
        llm = make(t, clock)
        self.assertEqual(llm.ask("a").provider, "nvidia")
        clock.t += 600
        self.assertEqual(llm.ask("b").provider, "nvidia")
        status = {s["provider"]: s for s in llm.status()}
        self.assertFalse(status["gemini"]["available"])
        self.assertEqual(status["gemini"]["last_error"], "auth")

    def test_gemini_invalid_key_400_counts_as_auth(self):
        bad = P.HttpResponse(400, {}, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                                 "details": [{"reason": "API_KEY_INVALID"}]}})
        t = FakeTransport([bad], [nvidia_ok()])
        llm = make(t)
        self.assertEqual(llm.ask("a").provider, "nvidia")
        self.assertEqual(llm.status()[0]["last_error"], "auth")

    def test_network_down_raises_all_failed(self):
        down = P.ProviderError(P.NETWORK, "no internet")
        t = FakeTransport([down], [down])
        with self.assertRaises(AllProvidersFailed) as ctx:
            make(t).ask("help")
        self.assertEqual([k for _, k in [(n, e.kind) for n, e in ctx.exception.errors]],
                         ["network", "network"])

    def test_all_resting_still_tries_once(self):
        clock = FakeClock()
        t = FakeTransport([P.HttpResponse(429, {}, {}), gemini_ok()],
                          [P.HttpResponse(503, {}, {}), nvidia_ok()])
        llm = make(t, clock)
        with self.assertRaises(AllProvidersFailed):
            llm.ask("a")
        clock.t += 5  # both still resting
        r = llm.ask("b")
        self.assertIn(r.provider, ("gemini", "nvidia"))

    def test_gemini_safety_block_fails_over_without_rest(self):
        clock = FakeClock()
        blocked = P.HttpResponse(200, {}, {"promptFeedback": {"blockReason": "SAFETY"}})
        t = FakeTransport([blocked, gemini_ok()], [nvidia_ok()])
        llm = make(t, clock)
        self.assertEqual(llm.ask("a").provider, "nvidia")
        self.assertEqual(llm.ask("b").provider, "gemini")

    def test_request_formats_and_keys_in_headers(self):
        t = FakeTransport([P.HttpResponse(500, {}, {})], [nvidia_ok()])
        make(t).ask("where is room 4?", system="Be brief.")
        (_, g_url, g_headers, g_body), (_, n_url, n_headers, n_body) = t.calls
        self.assertTrue(g_url.endswith("/models/gemini-test:generateContent"))
        self.assertNotIn("G-KEY", g_url)
        self.assertEqual(g_headers["x-goog-api-key"], "G-KEY")
        self.assertEqual(g_body["systemInstruction"], {"parts": [{"text": "Be brief."}]})
        self.assertEqual(g_body["contents"][0]["role"], "user")
        self.assertEqual(n_url, "https://integrate.api.nvidia.com/v1/chat/completions")
        self.assertEqual(n_headers["Authorization"], "Bearer N-KEY")
        self.assertEqual(n_body["messages"][0], {"role": "system", "content": "Be brief."})

    def test_usage_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "usage.json")
            t = FakeTransport([gemini_ok()], [nvidia_ok()])
            kw = dict(daily_limits={"gemini": 1}, state_path=path, today=lambda: "2026-11-28")
            make(t, **kw).ask("a")
            self.assertEqual(make(t, **kw).ask("b").provider, "nvidia")


class FromEnvTests(unittest.TestCase):
    def test_order_and_limits(self):
        llm = from_env({"NVIDIA_API_KEY": "n", "GEMINI_API_KEY": "g",
                        "LLM_PROVIDER_ORDER": "nvidia,gemini", "GEMINI_DAILY_LIMIT": "5"})
        s = llm.status()
        self.assertEqual([x["provider"] for x in s], ["nvidia", "gemini"])
        self.assertEqual(s[1]["daily_limit"], 5)

    def test_one_key_is_enough(self):
        self.assertEqual([x["provider"] for x in from_env({"GEMINI_API_KEY": "g"}).status()],
                         ["gemini"])

    def test_no_keys_is_a_clear_error(self):
        with self.assertRaises(RuntimeError):
            from_env({})

    def test_status_never_contains_keys(self):
        llm = from_env({"NVIDIA_API_KEY": "SECRET-N", "GEMINI_API_KEY": "SECRET-G"})
        self.assertNotIn("SECRET", repr(llm.status()))



class HealthTests(unittest.TestCase):
    """Session 10: the console must show a provider that is down, and nobody should wait for it."""

    def test_gemini_503_again_and_again_shows_down_with_reason_and_rests_longer(self):
        clock = FakeClock()
        busy = P.HttpResponse(503, {}, {"error": {"message": "The model is overloaded. high demand", "status": "UNAVAILABLE"}})
        t = FakeTransport([busy], [nvidia_ok()])
        llm = make(t, clock)
        self.assertEqual(llm.ask("a").provider, "nvidia")
        g = llm.status()[0]
        self.assertEqual((g["state"], g["fails_in_row"]), ("trouble", 1))
        self.assertIn("high demand", g["detail"])
        self.assertEqual(g["resting_for_s"], 15.0)
        clock.t += 16
        self.assertEqual(llm.ask("b").provider, "nvidia")      # tried gemini again, failed again
        g = llm.status()[0]
        self.assertEqual((g["state"], g["fails_in_row"]), ("down", 2))
        self.assertEqual(g["resting_for_s"], 30.0)             # rests longer while it keeps failing
        self.assertIsNotNone(g["down_since_t"])
        self.assertEqual(llm.status()[1]["state"], "ok")

    def test_model_not_found_rests_ten_minutes(self):
        clock = FakeClock()
        t = FakeTransport([P.HttpResponse(404, {}, {"error": {"message": "models/x is not found"}})], [nvidia_ok()])
        llm = make(t, clock)
        self.assertEqual(llm.ask("a").provider, "nvidia")
        g = llm.status()[0]
        self.assertIn("model not found", g["detail"])
        self.assertEqual(g["resting_for_s"], 600.0)

    def test_watch_mode_skips_a_failing_provider_until_a_probe_answers(self):
        clock = FakeClock()
        busy = P.HttpResponse(503, {}, {})
        t = FakeTransport([busy, busy, gemini_ok()], [nvidia_ok()])
        llm = make(t, clock)
        llm._probing = True                                    # as start_watch() does, without the thread
        self.assertEqual(llm.ask("a").provider, "nvidia")
        clock.t += 100                                         # rest over, but not checked yet
        n = len(t.calls)
        self.assertEqual(llm.ask("b").provider, "nvidia")
        self.assertEqual([c[0] for c in t.calls[n:]], ["nvidia"])   # gemini was skipped: no waiting
        self.assertFalse(llm.probe("gemini")[0]["ok"])          # still busy
        clock.t += 100
        self.assertTrue(llm.probe("gemini")[0]["ok"])           # it answers again
        self.assertEqual(llm.ask("c").provider, "gemini")      # and is preferred again
        self.assertEqual(llm.status()[0]["state"], "ok")

    def test_probe_does_not_count_against_the_daily_use(self):
        t = FakeTransport([gemini_ok()], [nvidia_ok()])
        llm = make(t)
        r = llm.probe()
        self.assertEqual([x["ok"] for x in r], [True, True])
        self.assertEqual([x["used_today"] for x in llm.status()], [0, 0])
        self.assertEqual([x["state"] for x in llm.status()], ["ok", "ok"])

    def test_safety_block_does_not_mark_the_provider_down(self):
        blocked = P.HttpResponse(200, {}, {"promptFeedback": {"blockReason": "SAFETY"}})
        t = FakeTransport([blocked], [nvidia_ok()])
        llm = make(t)
        llm.ask("a")
        self.assertEqual(llm.status()[0]["fails_in_row"], 0)

    def test_timeout_says_so_in_plain_words(self):
        t = FakeTransport([P.ProviderError(P.NETWORK, "network error: timed out")], [nvidia_ok()])
        llm = make(t)
        llm.ask("a")
        self.assertIn("timed out", llm.status()[0]["detail"])

if __name__ == "__main__":
    unittest.main()


class VisionTests(unittest.TestCase):
    def test_vision_uses_gemini_with_inline_jpegs_and_skips_text_only(self):
        sent = []

        def transport(url, headers, body, timeout):
            sent.append((url, body, timeout))
            return P.HttpResponse(200, {}, {"candidates": [{"content": {"parts": [{"text": "A corridor, a chair on the left."}]}}]})
        nvidia = P.nvidia_provider("k1", "some/model")
        gemini = P.GeminiProvider("k2", "gemini-x")
        llm = FailoverLLM([nvidia, gemini], transport=transport, timeout_s=8)
        r = llm.vision("Describe these", [b"\xff\xd8jpeg1", b"\xff\xd8jpeg2"])
        self.assertEqual(r.provider, "gemini")
        self.assertEqual(r.text, "A corridor, a chair on the left.")
        url, body, timeout = sent[0]
        self.assertIn("gemini-x:generateContent", url)
        parts = body["contents"][0]["parts"]
        self.assertEqual(parts[0]["text"], "Describe these")
        self.assertEqual(len(parts), 3)
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/jpeg")
        self.assertGreaterEqual(timeout, 30)

    def test_vision_without_a_seeing_provider_fails_clearly(self):
        llm = FailoverLLM([P.nvidia_provider("k1", "m")], transport=lambda *a: None)
        with self.assertRaises(AllProvidersFailed):
            llm.vision("x", [b"j"])

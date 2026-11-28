#!/usr/bin/env python3
"""Why is Gemini slow inside the rover brain?  Usage: python3 gemini_diag.py [path/to/rover_brain.py]
Sends the SAME request the brain sends (its system prompt + "forward") several ways and prints
how long each took and how many 'thinking' tokens Gemini spent. Uses GEMINI_API_KEY / GEMINI_MODEL."""
import json, os, re, socket, sys, time, urllib.request, urllib.error

key = os.environ.get("GEMINI_API_KEY") or sys.exit("GEMINI_API_KEY is not set in this shell")
model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
brain = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/rover_brain.py")
m = re.search(r'SYSTEM_PROMPT\s*=\s*"""(.*?)"""', open(brain).read(), re.S)
system = m.group(1) if m else "You are ROVER-1, a friendly robot."
print(f"model={model}  system prompt={len(system)} chars  GEMINI_THINKING_LEVEL={os.environ.get('GEMINI_THINKING_LEVEL')!r}")

host = "generativelanguage.googleapis.com"
t = time.time()
try:
    addrs = {a[4][0] for a in socket.getaddrinfo(host, 443)}
    print(f"DNS {time.time()-t:.2f}s -> {', '.join(sorted(addrs))}")
except Exception as e:
    print("DNS failed:", e)

def call(label, gen_extra, use_system=True, prompt="forward"):
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 300, "temperature": 0.3, **gen_extra}}
    if use_system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    req = urllib.request.Request(f"https://{host}/v1beta/models/{model}:generateContent",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        u = d.get("usageMetadata", {})
        c = (d.get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []))
        print(f"[{label}] {time.time()-t:5.1f}s  thinking_tokens={u.get('thoughtsTokenCount', 0)} "
              f"out={u.get('candidatesTokenCount')} finish={c.get('finishReason')}  reply={text.strip()[:70]!r}")
    except urllib.error.HTTPError as e:
        print(f"[{label}] {time.time()-t:5.1f}s  HTTP {e.code}: {e.read()[:200]!r}")
    except Exception as e:
        print(f"[{label}] {time.time()-t:5.1f}s  FAILED {type(e).__name__}: {e}")

call("short, no system  ", {}, use_system=False, prompt="hi")
call("brain request     ", {})
call("brain + think low ", {"thinkingConfig": {"thinkingLevel": "low"}})
call("brain + think min ", {"thinkingConfig": {"thinkingLevel": "minimal"}})
call("brain + budget 0  ", {"thinkingConfig": {"thinkingBudget": 0}})

#!/usr/bin/env python3
"""Session 14 checks on the fake robot (KK: "it doesn't understand voice clearly even online ... I may talk in
German, it should detect it first"). The tablet's microphone path, with the fake online AI:

  * German heard by the online AI -> the AI is told to answer in German (language from the voice itself)
  * Hindi is answered (it was dropped as "noise" before)
  * Gemini busy for chat (503) -> hearing still uses it (before: silently the Pi's English-only whisper)
  * Gemini down -> whisper takes over in ~2 s; the next sentence goes to whisper at once (hearing rests)
  * a lone "Rover" (wake-word mode) -> the next sentence is answered without the name
  * the tablet and the robot mic hearing the same sentence -> answered once
  * the console's Speech-to-text facts (engine, language)

    FAKE_CLOUD=1 VENV=/tmp/cvenv MODELS=/tmp/models tools/dev/run_fake_robot.sh
    python3 tools/dev/session14.py
Prints "FAILED: none" when every check passed.
"""
import array
import base64
import io
import json
import math
import os
import sys
import time
import urllib.request
import wave

W = os.environ.get('W', '/tmp/brightly_fake')
URL = 'http://localhost:8830'
AUTH = 'Basic ' + base64.b64encode(b'a:pw').decode()
fails = []


def api(path, body=None, data=None):
    req = urllib.request.Request(URL + '/api/' + path,
                                 data=data if data is not None else (None if body is None else json.dumps(body).encode()),
                                 headers={'Authorization': AUTH, 'X-Brightly': '1',
                                          'Content-Type': 'audio/wav' if data is not None else 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b'{}')


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f' | {extra}' if extra else ''), flush=True)
    if not ok:
        fails.append(name)


def wav_bytes(seconds=1.2):
    n = int(seconds * 16000)
    pcm = array.array('h', [int(6000 * math.sin(2 * math.pi * 220 * i / 16000)) for i in range(n)]).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    return buf.getvalue()


def put(name, text):
    with open(os.path.join(W, name), 'w') as f:
        f.write(text)


def cloud_log():
    try:
        return open(os.path.join(W, 'cloud_calls.txt')).read()
    except OSError:
        return ''


def wait_idle(timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        b = api('busy?ears=1&state=listening')
        if not b.get('busy') and not b.get('answering') and not b.get('thinking'):
            return True
        time.sleep(0.3)
    return False


def hear(text, lang='en'):
    """The tablet "hears" text (in lang) and the answer is waited for. Returns (hear result, cloud log added)."""
    wait_idle()
    time.sleep(1.0)                                    # past the 0.7 s echo guard after the last answer
    put('say.txt', text)
    put('say_lang.txt', lang)
    n0 = len(cloud_log())
    r = api('hear', data=wav_bytes())
    end = time.time() + 30
    while time.time() < end and r.get('answering'):
        b = api('busy?ears=1&state=listening')
        rep = b.get('reply') or {}
        if rep.get('for_t') == r.get('for_t') and not b.get('answering'):
            break
        time.sleep(0.3)
    wait_idle()
    return r, cloud_log()[n0:]


def stt():
    return (api('status').get('ears') or {}).get('last_stt') or {}


api('state', {'power': True, 'mode': 'standby', 'tablet_listen': True, 'tablet_answer_all': True,
              'language': {'hear': 'auto', 'reply': 'same', 'online_hear': True}})
put('cloud.txt', 'gemini=ok nvidia=ok')
time.sleep(1)

# 1 German, heard by the online AI
r, log = hear('Kannst du mir einen Witz erzählen?', 'de')
s = stt()
check('German: the online AI wrote it down', s.get('engine') == 'online' and s.get('text') == 'Kannst du mir einen Witz erzählen?',
      f"{r} {s}")
check('German: language heard from the voice', s.get('lang') == 'de' and s.get('lang_sure') is True, f"{s}")
prompt = open(os.path.join(W, 'cloud_prompt.txt')).read() if os.path.exists(os.path.join(W, 'cloud_prompt.txt')) else ''
check('German: the AI is told to answer in German', 'the latest message is in German' in prompt, prompt[-300:])
check('German: the AI is told the words may be misheard (spoken message)', 'speech recognition' in prompt)

# 2 Hindi (dropped as noise before session 14)
r, log = hear('लाइब्रेरी कहाँ है', 'hi')
check('Hindi: answered, not dropped as noise', r.get('command') == 'लाइब्रेरी कहाँ है' and r.get('answering'), f"{r}")
check('Hindi: language hi', stt().get('lang') == 'hi', f"{stt()}")

# 3 Gemini busy for chat: hearing still online
put('cloud.txt', 'gemini=chatbusy nvidia=ok')
r, log = hear('tell me a joke', 'en')
check('chat busy: the first answer falls over to NVIDIA', 'nvidia ok' in log, log[-300:])
r, log = hear('tell me another joke', 'en')
s = stt()
check('chat busy: hearing still uses the online AI', s.get('engine') == 'online', f"{s}")
check('chat busy: the answer comes from NVIDIA', 'nvidia ok' in log and 'heard:' in log, log[-300:])

# 4 Gemini down: whisper
put('cloud.txt', 'gemini=down nvidia=ok')
t0 = time.time()
r, log = hear('what is your name', 'en')
s = stt()
check('online down: whisper wrote it', s.get('engine') == 'whisper' and 'what is your name' in (s.get('text') or ''),
      f"{s}")
check('online down: words came in under 3.5 s', (r.get('stt_s') or 99) < 3.5, f"stt {r.get('stt_s')} s")
check('online down: the console sees why', bool(s.get('backup')), f"{s.get('backup')}")
r, log = hear('what is your name', 'en')
check('online down, next sentence: whisper at once (hearing rests, no 2 s wait)', (r.get('stt_s') or 99) < 1.5,
      f"stt {r.get('stt_s')} s")
put('cloud.txt', 'gemini=ok nvidia=ok')

# 5 a lone "Rover" in wake-word mode
api('state', {'tablet_answer_all': False})
time.sleep(0.5)
r1, _ = hear('Rover.', 'en')
check('lone name: not answered, waits for the question', r1.get('ignored', '').startswith('only the name'), f"{r1}")
r2, _ = hear('wo ist die Bibliothek', 'de')
check('lone name: the next sentence is answered without the name', r2.get('command') == 'wo ist die Bibliothek',
      f"{r2}")
r3, _ = hear('nice weather today', 'en')
check('lone name: only one sentence (the one after) gets in free', r3.get('command') is None, f"{r3}")
api('state', {'tablet_answer_all': True})

# 6 the same sentence from two microphones
wait_idle()
a = api('instruct', {'text': 'what time does the library open', 'source': 'tablet'})
b = api('instruct', {'text': 'Rover, what time does the library open?', 'source': 'robot mic'})
e = api('instruct', {'text': 'what time does the library open', 'source': 'console'})
check('two mics heard one sentence: answered once', bool(a.get('reply')) and not b.get('reply'), f"{a} | {b}")
check('typed in the console: always answered', bool(e.get('reply')), f"{e}")
prompt = open(os.path.join(W, 'cloud_prompt.txt')).read() if os.path.exists(os.path.join(W, 'cloud_prompt.txt')) else ''
time.sleep(6.5)
c = api('instruct', {'text': 'what time does the library open', 'source': 'robot mic'})
check('asked again later: answered', bool(c.get('reply')), f"{c}")

# 7 the console
on = (api('status').get('ears') or {}).get('online') or {}
check('console: online hearing health is shown', bool(on.get('ok_t')) and on.get('provider') == 'gemini', f"{on}")

print('\nFAILED: ' + (', '.join(fails) if fails else 'none'))
sys.exit(1 if fails else 0)

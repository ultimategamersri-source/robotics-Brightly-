#!/usr/bin/env python3
"""Session 14: hearing tests without a robot (no mic, no internet, no whisper needed).

  python3 tools/dev/hearing.py

Checks: the online AI's answer (language + words) is read right; wake word / lone "Rover" / noise filter
(also Hindi and Tamil); sentences are cut by sound time (sound that waited in a buffer is cut the same way);
sound recorded while the robot talked is dropped; overload (clipping) is found and the mic's volume goes down
(fake amixer); online hearing and whisper race (fake whisper program); the robot-mic listener end to end
(lone "Rover" -> "Yes?" -> the German question is answered); language detection; the voice check (session 16:
keyboard taps, clicks and hiss are not speech; made-up voices, high and deep, are).
"""
import array
import math
import os
import queue
import random
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, REPO)
import brightly_ears as E          # noqa: E402
import brightly_lang as L          # noqa: E402

FAILED, N = [], [0]


def check(name, ok, detail=''):
    N[0] += 1
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"   ({detail})" if detail and not ok else ''))
    if not ok:
        FAILED.append(name)


def tone(seconds, amp, freq=220.0):
    n = int(seconds * E.RATE)
    return array.array('h', [int(amp * math.sin(2 * math.pi * freq * i / E.RATE)) for i in range(n)]).tobytes()


def quiet(seconds, amp=40):
    n = int(seconds * E.RATE)
    return array.array('h', [int(amp * math.sin(i * 0.7)) for i in range(n)]).tobytes()


def chunks_of(pcm):
    step = E.CHUNK_SAMPLES * 2
    return [pcm[i:i + step] for i in range(0, len(pcm), step)]


print("1. the online AI's answer")
for reply, want in [
        ("LANG: de\nTEXT: Wo ist die Bibliothek?", ("Wo ist die Bibliothek?", 'de')),
        ("**LANG:** de\n**TEXT:** Kannst du mir helfen?", ("Kannst du mir helfen?", 'de')),
        ("```\nLANG: hi\nTEXT: लाइब्रेरी कहाँ है?\n```", ("लाइब्रेरी कहाँ है?", 'hi')),
        ("LANG: none\nTEXT: [silence]", ('', None)),
        ("LANG: en-US\nTEXT: \"Rover, where is the office?\"", ("Rover, where is the office?", 'en')),
        ("Where is the principal's office?", ("Where is the principal's office?", None)),
        ("lang: DE text: Hallo Rover", ("Hallo Rover", 'de')),
        ("LANG: iw\nTEXT: שלום", ("שלום", 'he')),
        ("", ('', None))]:
    got = E.parse_heard(reply)
    check(f"parse {reply[:30]!r}", got == want, f"got {got}")

print("2. wake word, lone name, noise")
for text, want in [("Rover, turn left please", (True, 'turn left please')), ("Hey Rover.", (True, '')),
                   ("Okay, Rover!", (True, '')), ("Where is the library, Rover?", (True, 'Where is the library')),
                   ("turn left", (False, 'turn left')), ("Grover, wo ist das Büro?", (True, 'wo ist das Büro?')),
                   ("रोवर, लाइब्रेरी कहाँ है?", (True, 'लाइब्रेरी कहाँ है?')), ("Brightly", (True, '')),
                   ("roverland is a game", (False, 'roverland is a game'))]:
    got = E.split_wake(text)
    check(f"split_wake {text!r}", got == want, f"got {got}")
check("strip_wake_word: name only -> None", E.strip_wake_word("Hey Rover") is None)
check("Hindi is not noise", not E.is_phantom("लाइब्रेरी कहाँ है", online=False))
check("Tamil is not noise", not E.is_phantom("நூலகம் எங்கே", online=False))
check("whisper 'Thank you.' is noise", E.is_phantom("Thank you.", online=False))
check("whisper German TV line is noise", E.is_phantom("Untertitel im Auftrag des ZDF, 2020", online=False))
check("online 'Thank you.' is answered", not E.is_phantom("Thank you.", online=True))
check("online '[silence]' -> '' is noise", E.is_phantom(E.clean_heard("[silence]"), online=True))

print("3. cutting sentences (sound time, not clock time)")
pcm = quiet(1.5) + tone(1.2, 6000) + quiet(1.5)
t0 = time.time()
clips = list(E.utterances(chunks_of(pcm), meter=E.Meter(600)))
check("a buffered stream is cut at once (no waiting for the clock)", time.time() - t0 < 1.0,
      f"{time.time() - t0:.2f} s")
check("one sentence found", len(clips) == 1, f"{len(clips)}")
if clips:
    sec = len(clips[0]) / 2 / E.RATE
    check("it keeps ~0.5 s before and ~0.35 s after (not the whole end pause)", 1.9 <= sec <= 2.2, f"{sec:.2f} s")
busy = [(c, True) for c in chunks_of(tone(1.5, 6000))] + [(c, False) for c in chunks_of(quiet(1.5))]
check("sound recorded while the robot talked is dropped",
      list(E.utterances(busy, meter=E.Meter(600))) == [])
two = quiet(1.0) + tone(0.8, 6000) + quiet(0.5) + tone(0.8, 6000) + quiet(1.5)
check("a short pause (0.5 s) does not split a sentence", len(list(E.utterances(chunks_of(two), meter=E.Meter(600)))) == 1)
check("a click (0.1 s) is not a sentence",
      list(E.utterances(chunks_of(quiet(1) + tone(0.1, 9000) + quiet(1.5)), meter=E.Meter(600))) == [])
udp = [(c, False) for c in chunks_of(quiet(0.5) + tone(1.0, 6000))] + [(b'', False)]
check("UDP: no packets for 1 s ends the sentence", len(list(E.utterances(udp, meter=E.Meter(600)))) == 1)

print("4. overload (clipping) and quiet sentences")
f = E.clip_facts(tone(1.0, 40000 if False else 32767))
check("a sound at the limit counts as clipped", f['clip_pct'] > 1, f"{f}")
f2 = E.clip_facts(tone(1.0, 9000))
check("a loud clean sound is not clipped", f2['clip_pct'] == 0 and f2['peak'] >= 8900, f"{f2}")
soft = tone(1.0, 1000)
up, g = E.louder(soft, 1000)
check("a quiet sentence is made louder (6x at most)", g == 6.0 and E.clip_facts(up)['peak'] <= 6100, f"gain {g}")
same, g1 = E.louder(tone(1.0, 15000), 15000)
check("a loud sentence is left as it is", g1 == 1.0)

print("5. the mic's volume (fake amixer)")
CM108 = """Simple mixer control 'Mic',0
  Capabilities: cvolume cvolume-joined cswitch cswitch-joined
  Capture channels: Mono
  Limits: Capture 0 - 16
  Mono: Capture {v} [{p}%] [{db}dB] [on]
Simple mixer control 'Auto Gain Control',0
  Capabilities: pswitch pswitch-joined
  Playback channels: Mono
  Mono: Playback [on]
"""
BOTH = """Simple mixer control 'Speaker',0
  Capabilities: pvolume pswitch pswitch-joined
  Playback channels: Front Left - Front Right
  Limits: Playback 0 - 151
  Mono:
  Front Left: Playback 44 [29%] [-20.13dB] [on]
  Front Right: Playback 44 [29%] [-20.13dB] [on]
Simple mixer control 'Mic',0
  Capabilities: pvolume pvolume-joined cvolume cvolume-joined pswitch pswitch-joined cswitch cswitch-joined
  Playback channels: Mono
  Capture channels: Mono
  Limits: Playback 0 - 127 Capture 0 - 16
  Mono: Playback 0 [0%] [-23.00dB] [off] Capture 12 [75%] [16.00dB] [on]
"""
c = E.parse_mixer(CM108.format(v=16, p=100, db='23.81'))
check("USB PnP mic: finds 'Mic' 0-16 at 100% and its auto gain", c and (c['name'], c['min'], c['max'], c['value'],
      c['pct'], c['agc']) == ('Mic', 0, 16, 16, 100, True), f"{c}")
c2 = E.parse_mixer(BOTH)
check("headset card: the capture part of 'Mic' (not the speaker)", c2 and (c2['name'], c2['max'], c2['value'], c2['pct'])
      == ('Mic', 16, 12, 75), f"{c2}")
check("a card without a capture volume -> None", E.parse_mixer("Simple mixer control 'PCM',0\n  Capabilities: pvolume\n"
      "  Limits: Playback 0 - 255\n  Mono: Playback 255 [100%] [0.00dB]\n") is None)
check("card names", (E.card_of('plughw:CARD=Device,DEV=0'), E.card_of('plughw:3,0'), E.card_of('default'))
      == ('Device', '3', None))
mixer = {'v': 16}
real_run = subprocess.run


def fake_run(cmd, **kw):
    if cmd[:1] == ['amixer']:
        if 'sset' in cmd:
            mixer['v'] = int(cmd[-1])
            return subprocess.CompletedProcess(cmd, 0, '', '')
        v = mixer['v']
        return subprocess.CompletedProcess(cmd, 0, CM108.format(v=v, p=round(v * 100 / 16), db='0.00'), '')
    return real_run(cmd, **kw)


E.subprocess.run = fake_run
try:
    g = E.MicGain('plughw:CARD=Device,DEV=0')
    g.enabled = True
    ch = g.after_sentence({'clip_pct': 3.0, 'peak': 32767, 'rms': 9000})
    check("heavy clipping: volume down two steps (16 -> 12)", mixer['v'] == 12 and ch, f"{mixer['v']} {ch}")
    g.after_sentence({'clip_pct': 0.1, 'peak': 32000, 'rms': 5000})
    check("one slightly clipped sentence: no change yet", mixer['v'] == 12)
    g.after_sentence({'clip_pct': 0.1, 'peak': 32000, 'rms': 5000})
    check("two in a row: one step down", mixer['v'] == 10, f"{mixer['v']}")
    for _ in range(10):
        g.after_sentence({'clip_pct': 5.0, 'peak': 32767, 'rms': 9000})
    check("never below 30 % (a deaf robot is worse)", mixer['v'] == 4, f"{mixer['v']}")
    for _ in range(3):
        g.after_sentence({'clip_pct': 0.0, 'peak': 1200, 'rms': 300})
    check("three very quiet sentences: one step up", mixer['v'] == 6, f"{mixer['v']}")
    off = E.MicGain('plughw:CARD=Device,DEV=0')
    off.enabled = False
    before = mixer['v']
    off.after_sentence({'clip_pct': 9.0, 'peak': 32767, 'rms': 9000})
    check("EARS_AUTO_VOLUME=0: never changed", mixer['v'] == before)
finally:
    E.subprocess.run = real_run

print("6. online hearing and whisper race (fake whisper program)")
tmp = tempfile.mkdtemp(prefix='hear_')
fake = os.path.join(tmp, 'whisper-cli')
with open(fake, 'w') as fh:
    fh.write("#!/bin/sh\nif [ \"$1\" = --help ]; then echo '--audio-ctx --beam-size --best-of --no-fallback'; exit 0; fi\n"
             "sleep ${FAKE_WHISPER_S:-0.5}\necho ' Wo ist die Bibliothek?'\n"
             "echo 'whisper_full: auto-detected language: de (p = 0.91)' >&2\n")
os.chmod(fake, 0o755)
model = os.path.join(tmp, 'ggml-base.bin')
open(model, 'wb').write(b'0' * 16)
wav = os.path.join(tmp, 'clip.wav')
E.write_wav(wav, tone(1.5, 6000))
E.WHISPER_BIN, E.WHISPER_MODEL, E.WHISPER_MODEL_MULTI, E._FLAGS = fake, model, model, None
E.language_setting = lambda: 'auto'
E.WHISPER_AFTER_S, E.ONLINE_WAIT_S = 0.6, 1.4


def online(delay, reply='LANG: de\nTEXT: Kannst du mir helfen?', fail=None):
    def fn(wavbytes, hear):
        time.sleep(delay)
        if fail:
            raise RuntimeError(fail)
        return reply
    return fn


def run(name, fn, whisper_s, want_engine, want_text, most_s, want_lang=None):
    os.environ['FAKE_WHISPER_S'] = str(whisper_s)
    E.CLOUD_HEAR = fn
    t0 = time.time()
    text, took, err = E.transcribe(wav)
    el = time.time() - t0
    eng = E.LAST_STT.get('engine')
    ok = not err and eng == want_engine and text == want_text and el <= most_s and \
        (want_lang is None or E.LAST_STT.get('lang') == want_lang)
    check(name, ok, f"err={err} engine={eng} text={text!r} lang={E.LAST_STT.get('lang')} {el:.2f}s")


run("online answers fast: its words and language (heard) are used", online(0.1), 0.3, 'online',
    'Kannst du mir helfen?', 0.5, 'de')
check("  ...and the language counts as heard from the voice", E.LAST_STT.get('lang_sure') is True)
run("online fails at once: whisper starts at once", online(0.05, fail='429 busy'), 0.3, 'whisper',
    'Wo ist die Bibliothek?', 0.8, 'de')
check("  ...and the console sees why", '429' in str(E.LAST_STT.get('backup')))
run("online slow but before the limit: online still wins over a finished whisper", online(1.2), 0.2, 'online',
    'Kannst du mir helfen?', 1.4)
run("online much too slow: whisper's answer at the limit", online(5.0), 0.2, 'whisper', 'Wo ist die Bibliothek?', 1.7)
run("online not used now (offline): whisper", lambda w, h: None, 0.2, 'whisper', 'Wo ist die Bibliothek?', 0.6)
run("online hears nobody: empty, no whisper needed", online(0.1, 'LANG: none\nTEXT: [silence]'), 0.2, 'online', '', 0.5)
E.WHISPER_BIN = None
E.CLOUD_HEAR = online(0.05, fail='network error')
text, took, err = E.transcribe(wav)
check("no whisper and online fails: a clear error", bool(err) and 'network error' in err, f"{err}")
E.CLOUD_HEAR = online(0.1)
text, took, err = E.transcribe(wav)
check("no whisper at all: online alone works", not err and text == 'Kannst du mir helfen?', f"{err} {text!r}")
E.WHISPER_BIN = fake

print("7. the robot mic end to end (fake mic + fake online AI)")
replies = queue.Queue()
for r in ["LANG: en\nTEXT: Rover.", "LANG: de\nTEXT: Wo ist die Bibliothek?", "LANG: en\nTEXT: what a nice day",
          "LANG: de\nTEXT: Rover, kannst du mir helfen?"]:
    replies.put(r)
E.CLOUD_HEAR = lambda w, h: replies.get_nowait()
talking = threading.Event()
heard, woke = [], []
sentence = tone(1.0, 6000)
script = [(quiet(1.0), False), (sentence, False), (quiet(1.2), False),       # "Rover."
          (sentence, False), (quiet(1.2), False),                             # "Wo ist die Bibliothek?"
          (tone(1.5, 6000), True), (quiet(1.0), False),                       # its own voice: dropped
          (sentence, False), (quiet(1.2), False),                             # "what a nice day": no wake word
          (sentence, False), (quiet(1.5), False)]                             # "Rover, kannst du..."


def fake_usb(device=None, stop=None):
    for pcm, busy in script:
        for c in chunks_of(pcm):
            if busy:
                talking.set()
            else:
                talking.clear()
            time.sleep(0.004)
            yield c
    while not (stop and stop.is_set()):
        time.sleep(0.05)
        yield quiet(0.032)


E.usb_chunks = fake_usb
E.resolve_device = lambda d: 'plughw:CARD=Fake,DEV=0'
E.MicGain = lambda dev: type('G', (), {'ctl': None, 'enabled': False, 'after_sentence': lambda s, f: None,
                                       'status': lambda s: None})()
ears = E.Ears('usb', heard.append, is_busy=talking.is_set, answer_all=lambda: False, threshold=600,
              on_wake=lambda: woke.append(time.time()))
ears.start()
end = time.time() + 15
while time.time() < end and len(heard) < 2:
    time.sleep(0.1)
ears.stop()
check("a lone 'Rover' -> it answers (on_wake) and waits", len(woke) == 1, f"woke {len(woke)}")
check("the next sentence needs no wake word", heard[:1] == ['Wo ist die Bibliothek?'], f"{heard}")
check("its own voice was not heard; 'what a nice day' (no name) ignored; 'Rover, ...' answered",
      heard == ['Wo ist die Bibliothek?', 'kannst du mir helfen?'], f"{heard}")
check("the console knows the language and engine", (ears.last_heard or {}).get('lang') == 'de'
      and (ears.last_heard or {}).get('engine') == 'online', f"{ears.last_heard}")

print("8. language of a sentence")
for text, hint, sure, want in [("Kannst du mir helfen?", None, False, 'de'), ("Wo ist die Bibliothek?", None, False, 'de'),
                               ("Machst du Musik?", 'de', True, 'de'), ("where is the library", 'de', True, 'en'),
                               ("mujhe library jana hai", 'hi', True, 'hi-en'),
                               ("where is the principal office", 'hi', True, 'en'),
                               ("लाइब्रेरी कहाँ है", 'en', True, 'hi'), ("Gern geschehen!", 'de', False, 'de'),
                               ("Hello, nice to meet you", 'de', False, 'en'), ("Ich möchte zum Direktor", None, False, 'de'),
                               ("¿Dónde está la biblioteca?", None, False, 'es'), ("hej", 'sv', True, 'sv')]:
    got = L.detect(text, hint, sure=sure)
    check(f"detect {text!r} hint={hint} sure={sure}", got == want, f"got {got}")
check("Swedish has a name and a voice", L.name('sv') == 'Swedish' and L.voice_for('sv')[1] in ('sv',) or
      L.voice_for('sv')[0] == 'piper')

print("9. the voice check: keyboard taps, clicks and hiss are not speech (session 16)")
rng = random.Random(5)


def _reson(x, f, bw):
    r = math.exp(-math.pi * bw / E.RATE)
    c = 2 * r * math.cos(2 * math.pi * f / E.RATE)
    y1 = y2 = 0.0
    out = []
    for v in x:
        y = (1 - r) * v + c * y1 - r * r * y2
        out.append(y)
        y2, y1 = y1, y
    return out


def _pcm(y, amp):
    top = max(abs(v) for v in y) or 1.0
    return array.array('h', [int(v / top * amp) for v in y]).tobytes()


def voice(seconds, f0, amp, formants=((700, 110), (1220, 120), (2600, 160))):
    """A made-up voice: glottal pulses at pitch f0 (a little unsteady) through vowel filters, in syllables."""
    n = int(seconds * E.RATE)
    src, t = [0.0] * n, 0.0
    while int(t) < n:
        period = E.RATE / (f0 * (1 + 0.06 * math.sin(2 * math.pi * 1.5 * t / E.RATE))) * (1 + rng.gauss(0, 0.01))
        i, op = int(t), max(2, int(period * 0.6))
        for k in range(min(op, n - i)):
            src[i + k] += math.sin(math.pi * k / op)
        t += period
    src = [v + rng.gauss(0, 0.02) for v in src]
    y = [0.0] * n
    for f, bw in formants:
        y = [a + b for a, b in zip(y, _reson(src, f, bw))]
    syl = int(0.3 * E.RATE)              # syllables: 0.3 s, softer between them
    y = [v * max(0.2, min(1.0, (k % syl) / (0.03 * E.RATE), (syl - k % syl) / (0.05 * E.RATE)))
         for k, v in enumerate(y)]
    return _pcm(y, amp)


def typing(seconds, amp, per_s=7.0, ring=(150, 2500), decay=(0.004, 0.03)):
    """Keyboard taps: a click when the key goes down and a softer one when it comes up, then the key and the desk
    ring a little and die away. Loud enough to start a "sentence" without the voice check (what KK saw)."""
    n = int(seconds * E.RATE)
    y = [rng.gauss(0, 0.003) for _ in range(n)]
    t = 0.05
    while t < seconds - 0.05:
        for t1, a in ((t, rng.uniform(0.6, 1.0)), (t + rng.uniform(0.06, 0.1), rng.uniform(0.3, 0.5))):
            f, d = rng.uniform(*ring), rng.uniform(*decay)
            i0 = int(t1 * E.RATE)
            for k in range(max(0, min(int(0.12 * E.RATE), n - i0))):
                tt = k / E.RATE
                v = a * 0.7 * math.exp(-tt / d) * math.sin(2 * math.pi * f * tt)
                if k < 48:
                    v += a * rng.gauss(0, 1) * math.exp(-k / 10.0)
                y[i0 + k] += v
        t += rng.uniform(0.6, 1.4) / per_s
    return _pcm(y, amp)


def hiss(seconds, amp):
    return _pcm([rng.gauss(0, 1) for _ in range(int(seconds * E.RATE))], amp)


def heard_in(pcm, check_on=True):
    m = E.Meter(300)                     # KK's room: background ~85, so speech counts from ~300
    m.voice_check = check_on
    return list(E.utterances(chunks_of(pcm), meter=m)), m


for name, f0 in [("a voice", 130), ("a child's high voice", 380), ("a deep voice", 85)]:
    got, m = heard_in(quiet(1.0) + voice(1.2, f0, 6000) + quiet(1.5))
    check(f"{name} ({f0} Hz) is speech", len(got) == 1 and (m.last_voice or {}).get('voice'),
          f"{len(got)} clips, {m.last_voice}, ignored {m.rejected_n}")
got, m = heard_in(quiet(1.0) + voice(0.35, 160, 6000) + quiet(1.5))
check("one short word (0.35 s, like 'stop') is speech", len(got) == 1, f"{len(got)} clips, ignored {m.rejected_n}")
got, m = heard_in(quiet(1.0) + typing(3.0, 9000) + quiet(1.5))
check("keyboard typing (3 s) is not speech", got == [] and m.rejected_n >= 1, f"{len(got)} clips")
check("  ...and the console is told why", 'tap' in ((m.last_reject or {}).get('why') or ''), f"{m.last_reject}")
check("  ...and the last sentence's loudness is not overwritten by taps", m.peak_speech == 0, f"{m.peak_speech}")
got, m = heard_in(quiet(1.0) + typing(3.0, 9000, per_s=9, ring=(110, 220), decay=(0.03, 0.06)) + quiet(1.5))
check("the hard case: taps that ring low and long (a desk) are not speech", got == [], f"{len(got)} clips")
got, m = heard_in(quiet(1.0) + hiss(1.0, 6000) + quiet(1.5))
check("a hiss (paper, a fan blowing at it) is not speech", got == [], f"{len(got)} clips")
got, m = heard_in(quiet(1.0) + typing(1.5, 9000) + quiet(1.2) + voice(1.0, 140, 6000) + quiet(1.5))
check("typing, then someone talks: only the talking is written down", len(got) == 1 and m.rejected_n == 1,
      f"{len(got)} clips, ignored {m.rejected_n}")
got, m = heard_in(quiet(1.0) + typing(1.0, 9000) + voice(1.0, 140, 6000) + quiet(1.5))
check("someone talks while typing: it is speech", len(got) == 1, f"{len(got)} clips")
got, m = heard_in(quiet(1.0) + typing(3.0, 9000) + quiet(1.5), check_on=False)
check("voice check off (Settings): taps are written down as before", len(got) >= 1, f"{len(got)} clips")
got, m = heard_in(quiet(1.0) + typing(3.0, 9000) + quiet(1.5), check_on=lambda: False)
check("  ...also when Settings gives it as a function", len(got) >= 1, f"{len(got)} clips")
piece = voice(0.064, 130, 6000)
t0 = time.time()
for _ in range(20):
    E.voice_facts(piece)
ms = (time.time() - t0) / 20 * 1000
check(f"the check is quick ({ms:.1f} ms a piece here; a Pi 4 is ~4x slower)", ms < 8, f"{ms:.1f} ms")
st = ears.status()
check("the console gets the voice check's state", st.get('voice_check') is True and 'last_reject' in st, f"{st}")

print(f"\n{N[0] - len(FAILED)} of {N[0]} ok" + (f"; FAILED: {', '.join(FAILED)}" if FAILED else "; FAILED: none"))
sys.exit(1 if FAILED else 0)

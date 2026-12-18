#!/usr/bin/env python3
"""
ROVER-1 BRAIN v7 (Brightly)
v7.3 (2026-11-29):
  - People: recognises faces it was introduced to (brightly_people + faces_worker, offline) and
    greets them by name like a polite protocol droid; "remember my face, my name is ...",
    "who am I?", "forget my face"; tells the AI who is in front of the camera
  - Look-around scan with the camera servos (brightly_scan): photos in every direction, objects
    and people per direction, an AI description of the surroundings
v7.2 (2026-11-29):
  - Natural voice made robust: checks the voice file at start, kept-loaded Piper -> one Piper per
    reply -> robot voice (eSpeak) as a last resort, so the robot is never silent; empty/broken
    cache clips are deleted; errors are shown on the portal (Health, Settings: "Test the voice")
  - "thinking" state for the portal's animated face
v7.1 (2026-11-29):
  - Arduino link with a reader: replies + ultrasonic distances (firmware v3) reach the portal,
    OBSTACLE/BLOCKED stops update the map, reconnects to the same port after a USB drop
  - Guiding waits at obstacles and says "excuse me"; gives up after 20 s
  - Voice: thinking beep the moment it starts thinking, shorter first chunk, pick the Piper voice
  - Short-term (session) memory: cleared after a quiet spell / mode change; long-term pinned facts
  - Crisis person scan confirms with a second look before announcing (fewer false alarms)
  - Robot microphone (USB / ESP32) can be switched on from the portal settings
v7 (2026-11-29):
  - Power on/off and modes (standby = answers & guides, crisis = rescue) from the portal or by voice
  - Personality prompt per mode editable in the portal; command rules stay fixed underneath
  - Memory: facts from the portal or "remember that ..." are used in answers ("forget ...")
  - Guiding: "take me to the office room" plans a route on the map and drives it (brightly_nav)
  - GPS (brightly_gps) and the "driving but not moving" check; crisis mode looks for people
  - Voice: loads in the background, says the first words sooner, optional instant eSpeak voice
v6 notes:
  - Vision: subprocess architecture — calls vision_worker.py in Coral env
            (no picamera2/pycoral imports needed in this file)
  - Vision: uses rpicam-still (no libcamera python dependency)
  - Vision: person/cat/dog confusion fix (filter in vision_worker)
  - Quick commands: sorted most-specific first (longer tuples match before shorter)
  - Quick commands: negation guard — 'don't stop', 'don't go forward' won't misfire
  - Quick commands: added 'come back', 'move back', 'move left', 'move right'
  - Version string fixed to match docstring
"""
import serial, time, sys, re, json, os, shutil, subprocess, threading, hashlib, signal
import urllib.request, urllib.error
import difflib
import glob
import brightly_control
from collections import deque

SERIAL_PORT = os.environ.get('ROVER_SERIAL', '/dev/ttyACM0')   # a Mega clone (CH340 chip) is /dev/ttyUSB0: export ROVER_SERIAL=/dev/ttyUSB0 (fixed, no auto-detect)
BAUD_RATE   = 9600
LLM_URL     = 'http://localhost:8080/completion'
HEALTH_URL  = 'http://localhost:8080/health'
LLAMA_LOG   = '/tmp/llama-server.log'

PIPER_BIN   = os.path.expanduser('~/piper/piper/piper')
PIPER_VOICE = os.path.expanduser(os.environ.get('BRIGHTLY_VOICE', '~/piper/piper/en_US-ryan-high.onnx'))
CACHE_DIR   = os.path.expanduser('~/piper/cache') + (
    '' if os.path.basename(PIPER_VOICE) == 'en_US-ryan-high.onnx'
    else '/' + os.path.basename(PIPER_VOICE).rsplit('.', 1)[0])   # one cache per voice
SPEAK_WAV   = '/tmp/rover_speak.wav'

MIXER_CARD    = '2'
MIXER_CONTROL = 'PCM'
VOLUME_STEP   = 15
_current_volume = 70
_muted = False

SPEED_MAP = {'SLOW': '3', 'NORMAL': '6', 'FAST': '9'}

# Path to the Coral pyenv python — used to call vision_worker.py
CORAL_PYTHON = os.path.expanduser('~/Coral/bin/python3')
VISION_WORKER = os.path.expanduser('~/vision_worker.py')

# ─────────────────────────────────────────────
# QUICK COMMAND TABLE
# ─────────────────────────────────────────────
# NOTE: This list is auto-sorted at startup by keyword count (most-specific first).
# So ('slowly','forward') with 2 keywords beats ('forward',) with 1 keyword.
# Within same length, list order is preserved (first match wins).
_QUICK_COMMANDS_RAW = [
    (('stop',),           ("Stopping!",         ('motor','NORMAL','S',0))),
    (('halt',),           ("Halting!",          ('motor','NORMAL','S',0))),
    (('freeze',),         ("Frozen!",           ('motor','NORMAL','S',0))),
    (('come','here'),     ("On my way!",        ('motor','NORMAL','F',1.5))),
    (('come','back'),     ("Coming back!",      ('motor','NORMAL','B',1.5))),
    (('go','forward'),    ("Rolling forward!",  ('motor','NORMAL','F',1.5))),
    (('move','forward'),  ("Moving forward!",   ('motor','NORMAL','F',1.5))),
    (('move','back'),     ("Moving back!",      ('motor','NORMAL','B',1.5))),
    (('move','left'),     ("Moving left!",      ('motor','NORMAL','L',1.5))),
    (('move','right'),    ("Moving right!",     ('motor','NORMAL','R',1.5))),
    (('keep','going'),    ("Keep going!",       ('motor','NORMAL','F',0))),
    (('keep','moving'),   ("On the move!",      ('motor','NORMAL','F',0))),
    (('go','ahead'),      ("Going ahead!",      ('motor','NORMAL','F',1.5))),
    (('go','back'),       ("Reversing!",        ('motor','NORMAL','B',1.5))),
    (('back','up'),       ("Backing up!",       ('motor','NORMAL','B',1.5))),
    (('reverse',),        ("Reversing!",        ('motor','NORMAL','B',1.5))),
    (('turn','left'),     ("Turning left!",     ('motor','NORMAL','L',1.5))),
    (('go','left'),       ("Going left!",       ('motor','NORMAL','L',1.5))),
    (('turn','right'),    ("Turning right!",    ('motor','NORMAL','R',1.5))),
    (('go','right'),      ("Going right!",      ('motor','NORMAL','R',1.5))),
    (('spin',),           ("Wheeeee!",          ('motor','FAST','SP',3.0))),
    (('spin','around'),   ("Spinning!",         ('motor','FAST','SP',3.0))),
    (('rotate',),         ("Rotating!",         ('motor','FAST','SP',3.0))),
    (('twirl',),          ("Twirling!",         ('motor','FAST','SP',3.0))),
    (('slowly','forward'),("Slowly forward.",   ('motor','SLOW','F',1.5))),
    (('slowly','back'),   ("Slowly back.",      ('motor','SLOW','B',1.5))),
    (('slowly','left'),   ("Slowly left.",      ('motor','SLOW','L',1.5))),
    (('slowly','right'),  ("Slowly right.",     ('motor','SLOW','R',1.5))),
    (('nudge','forward'), ("Tiny nudge!",       ('motor','SLOW','F',0.5))),
    (('nudge','back'),    ("Nudge back!",       ('motor','SLOW','B',0.5))),
    (('nudge','left'),    ("Nudge left!",       ('motor','SLOW','L',0.5))),
    (('nudge','right'),   ("Nudge right!",      ('motor','SLOW','R',0.5))),
    (('little','forward'),("Little bit.",       ('motor','SLOW','F',0.5))),
    (('little','back'),   ("Little back.",      ('motor','SLOW','B',0.5))),
    (('fast','forward'),  ("Full speed!",       ('motor','FAST','F',1.5))),
    (('fast','back'),     ("Fast reverse!",     ('motor','FAST','B',1.5))),
    (('fast','left'),     ("Quick left!",       ('motor','FAST','L',1.0))),
    (('fast','right'),    ("Quick right!",      ('motor','FAST','R',1.0))),

    # Volume — short-form "vol" variants
    (('vol','up'),        ("Louder!",           ('volume','UP'))),
    (('vol','down'),      ("Quieter!",          ('volume','DOWN'))),
    (('vol','increase'),  ("Louder!",           ('volume','UP'))),
    (('vol','decrease'),  ("Quieter!",          ('volume','DOWN'))),
    (('increase','vol'),  ("Louder!",           ('volume','UP'))),
    (('decrease','vol'),  ("Quieter!",          ('volume','DOWN'))),
    (('increase','volume'),("Louder!",          ('volume','UP'))),
    (('decrease','volume'),("Quieter!",         ('volume','DOWN'))),

    # Volume — full-phrase variants
    (('volume','up'),     ("Louder!",           ('volume','UP'))),
    (('turn','volume','up'),("Cranking up!",    ('volume','UP'))),
    (('turn','volume','down'),("Turning down.", ('volume','DOWN'))),
    (('louder',),         ("Louder!",           ('volume','UP'))),
    (('volume','down'),   ("Quieter!",          ('volume','DOWN'))),
    (('quieter',),        ("Going quieter.",    ('volume','DOWN'))),
    (('too','loud'),      ("Sorry, quieter.",   ('volume','DOWN'))),
    (('be','quiet'),      ("Shh.",              ('volume','MUTE'))),
    (('mute',),           ("Muted.",            ('volume','MUTE'))),
    (('shut','up'),       ("Okay.",             ('volume','MUTE'))),
    (('unmute',),         ("Back online!",      ('volume','UNMUTE'))),
    (('speak','again'),   ("Back online!",      ('volume','UNMUTE'))),
    (('max','volume'),    ("MAX VOLUME!",       ('volume','100'))),
    (('full','volume'),   ("Full blast!",       ('volume','100'))),

    # Vision (Phase 5)
    (('what','see'),      ("Let me look!",      ('vision','SEE'))),
    (('what','around'),   ("Scanning...",       ('vision','SEE'))),
    (('look','around'),   ("Scanning...",       ('vision','SEE'))),
    (('describe','see'),  ("Let me look!",      ('vision','SEE'))),
    (('who','there'),     ("Let me check!",     ('vision','SEE'))),
    (('anything','see'),  ("Looking...",        ('vision','SEE'))),
]

# Sort: longest keyword tuples first, so more specific matches win
QUICK_COMMANDS = sorted(_QUICK_COMMANDS_RAW, key=lambda x: -len(x[0]))

# Build keyword universe at module load — used for fuzzy typo matching
_ALL_QUICK_KEYWORDS = set()
for _kws, _ in QUICK_COMMANDS:
    for _k in _kws:
        _ALL_QUICK_KEYWORDS.add(_k)
_ALL_QUICK_KEYWORDS_LIST = list(_ALL_QUICK_KEYWORDS)

# Words that negate the next keyword — "don't stop" should NOT match "stop"
NEGATION_WORDS = {"don't", "dont", "do not", "not", "never", "no"}

# Stock LLM-style replies — pre-cache these too
COMMON_LLM_REPLIES = [
    "Beep boop. Rover One online!",
    "Stopped!",
    "Powering down.",
    "Goodbye!",
    "Okay.",
    "Got it.",
    "Sure thing!",
    "On it.",
    "Done!",
    "Let me look!",
    "Scanning...",
    "Sorry, my camera isn't set up yet.",
    "I don't see anything clearly right now.",
]

PERSONA_DEFAULT = "You are ROVER-1, a friendly wheeled robot."

# The command rules: always added after the (editable) personality, never edited in the portal.
CONTEXT_RULES = """Who is talking: each message starts with [Customer] (a person in front of you, heard through your
microphone or the tablet) or [Operator] (your supervisor at the control console). Use the whole
conversation, from both of them, to understand what is meant ("take her there", "do that again").
Only move, guide, look or change the volume when the LATEST message clearly asks you to; otherwise
use [CMD:NORMAL:S:0]. The operator's instructions come before a customer's. Never write the labels
[Customer] or [Operator] in your answer."""

# A customer gets their own track: they never see what the operator typed (KK, session 11).
CUSTOMER_CONTEXT_RULES = """You are talking with a customer: a person in front of you, heard through your microphone or the
tablet. The conversation shown is ONLY between you and this customer. When they ask what they said
or asked before, answer from it. A line "[Operator] (made you say this to the customer)" means your
supervisor made you say those words to them. You know nothing else that was said today: never mention
other people's questions. Only move, guide, look or change the volume when the LATEST message clearly
asks you to; otherwise use [CMD:NORMAL:S:0]. Never write the labels [Customer] or [Operator]."""

# How to treat the people at the robot (standby mode): they are customers.
CUSTOMER_RULES = """Customers: everyone heard through your microphone or the tablet is a customer. Treat them the
way a good front desk does: welcome them, listen to what they actually need, and answer that in one or
two short spoken sentences (no lists, no long explanations). If the question is unclear, ask ONE short
question back. Offer the next useful step (guide them to the place, or call a person). Use their name
if you know it. Never invent facts, prices, times or promises: if you don't know, say so and offer to
call a person (a school fact goes to the information desk instead, when that rule is given below). If they are upset, apologise once, stay calm and offer to call a person. Thank them
when they say goodbye."""

# The latest message was SPOKEN (session 14): speech-to-text makes mistakes
HEARD_RULES = """The latest message was spoken and written down by speech recognition, so a word can be wrong
("principle" for "principal", "rower" or "over" for your name Rover, "feeds" for "fees", a German or Indian name
spelled oddly). Understand what the person most likely meant from the whole conversation and answer that. Only if
it still makes no sense, say you did not catch it and ask them to say it again (one short sentence)."""

# Talking like a thoughtful person, not a machine (session 11)
ADVICE_RULES = """Speak like a thoughtful, caring person at a front desk, not like a machine. When someone shares a
worry or a problem (lost, late, stressed about an exam, had a fight, feels unwell), first acknowledge it in a
few warm words, then give ONE practical suggestion, and offer to call a staff member if it is serious. Never
lecture, never say "as a robot" or "as an AI", never announce what you are doing ("I can help you with your
heated conversation"). If someone asks what is special today, use the date line above. Small talk is fine:
keep it short and kind."""

TAG_RULES = """End every reply with EXACTLY ONE tag:
  [CMD:SPEED:DIR:SECS]  for movement
  [VOL:ACTION]          for volume (ONLY when user explicitly asks about volume/sound)
  [SEE]                 for vision (ONLY when user asks what you see)

SPEED: SLOW, NORMAL, FAST
DIR: F=forward, B=back, L=left, R=right, S=stop, SP=spin
SECS: 0=forever, 0.5=tiny, 1.5=normal, 3.0=long
VOL: UP, DOWN, MUTE, UNMUTE, or 0-100

IMPORTANT: Use [VOL] ONLY for volume/sound requests. Talking, saying things, or questions are NOT volume commands — use [CMD:NORMAL:S:0] for those.

Examples:
Human: come here
ROVER-1: On my way! [CMD:NORMAL:F:1.5]
Human: spin fast
ROVER-1: Wheeeee! [CMD:FAST:SP:3.0]
Human: stop
ROVER-1: Halting. [CMD:NORMAL:S:0]
Human: pretend you are scared and run away
ROVER-1: Ahhh, retreat! [CMD:FAST:B:3.0]
Human: turn it up
ROVER-1: Louder! [VOL:UP]
Human: be quiet
ROVER-1: Shh. [VOL:MUTE]
Human: now talk something
ROVER-1: Beep boop, I am Rover One! [CMD:NORMAL:S:0]
Human: say hello
ROVER-1: Hello there, human! [CMD:NORMAL:S:0]
Human: what do you see
ROVER-1: Let me look! [SEE]

Keep replies short: one or two sentences. ALWAYS include the tag."""

SYSTEM_PROMPT = PERSONA_DEFAULT + "\n\n" + TAG_RULES

# Strict volume keywords — must be the explicit phrasing only
VOL_PHRASES_STRICT = {
    'UP':   [' louder ', ' volume up ', ' vol up ', ' speak up ',
             ' raise volume ', ' increase volume ', ' increase vol ',
             ' vol increase ', ' volume increase '],
    'DOWN': [' quieter ', ' softer ', ' volume down ', ' vol down ',
             ' too loud ', ' lower volume ', ' decrease volume ',
             ' decrease vol ', ' vol decrease ', ' volume decrease '],
    'MUTE':   [' mute ', ' be quiet ', ' shut up ', ' shush '],
    'UNMUTE': [' unmute ', ' speak again ', ' talk again '],
}

# Phrases that look like volume but are NOT (block false positives)
VOL_FALSE_POSITIVE_PHRASES = [
    ' talk ', ' say ', ' tell ', ' speak to ', ' speak about ',
    ' chat ', ' discuss ', ' explain ', ' describe '
]

DIR_KEYWORDS = {
    'SP': ['spin', 'twirl', 'rotate', 'whirl'],
    'S':  ['stop', 'halt', 'freeze'],
    'B':  ['back up', 'backward', 'reverse', 'retreat', 'go back', 'run away', 'flee'],
    'L':  ['turn left', 'go left'],
    'R':  ['turn right', 'go right'],
    'F':  ['forward', 'ahead', 'advance', 'approach', 'come here', 'come closer'],
}
SPEED_KEYWORDS = {
    'SLOW': ['slow', 'gentle', 'careful', 'slightly'],
    'FAST': ['fast', 'quick', 'rush', 'zoom', 'hurry', 'flee', 'run away'],
}
CONTINUOUS_PHRASES = ['until i say', 'keep going', 'keep moving',
                      "don't stop", 'nonstop', 'forever', 'continuously']
EMERGENCY_STOP = {'S', 'STOP', 'HALT', 'FREEZE', 'BRAKE'}
SPEAK_ENABLED = True

# v7 shared parts (set in main; None = feature not available)
_STATE = None          # brightly_state: power, mode, prompts, memory
_NAV = None            # brightly_nav: map, position, guiding
_GPS = None            # brightly_gps
_SER = None
_frame_provider = None # portal camera -> fresh JPEG path for the Coral worker
_PEOPLE = None         # brightly_people: face recognition
_SCAN = None           # brightly_scan: servo look-around + the camera head (servos)
_PERCEPTION = None     # brightly_perception: people around the robot, many times a second
_LIFE = None           # brightly_life: what it does by itself (looks at people, greets, follows)
_PORTAL = None         # brightly_portal.Portal (camera, console)
_WATCH = None          # brightly_watch.Watcher: "tell me if you see a blue thing" (session 12)
_manual_t = 0.0        # when a person last drove it (console arrows, voice 'turn left')


# ─────────────────────────────────────────────
# PHASE 5 — VISION (subprocess architecture)
# ─────────────────────────────────────────────
VISION_ENABLED = False

def init_vision():
    """
    Check that vision_worker.py and the Coral pyenv exist.
    Does NOT import pycoral or picamera2 — those live in the worker.
    """
    global VISION_ENABLED
    print("  Initialising vision...", end='', flush=True)

    if not os.path.isfile(CORAL_PYTHON):
        print(f" Coral python not found at {CORAL_PYTHON} — vision disabled.")
        return
    if not os.path.isfile(VISION_WORKER):
        print(f" vision_worker.py not found — vision disabled.")
        return

    # Quick test: can the worker run and produce output?
    try:
        result = subprocess.run(
            [CORAL_PYTHON, VISION_WORKER],
            capture_output=True, timeout=30, text=True
        )
        if result.returncode == 0:
            # Try to parse JSON output
            output = result.stdout.strip()
            json.loads(output)  # just validate it parses
            VISION_ENABLED = True
            warn = [l[7:].strip() for l in result.stderr.splitlines()
                    if l.startswith('VISION:') and 'nothing recognised' not in l]
            print(" ready! (worker test ok)" if not warn else f" started, but: {warn[0]}")
        else:
            err = result.stderr.strip()[:200]
            print(f" worker failed: {err}")
    except subprocess.TimeoutExpired:
        print(" worker timed out — vision disabled.")
    except json.JSONDecodeError:
        print(f" worker output not valid JSON — vision disabled.")
    except Exception as e:
        print(f" failed ({e}) — vision disabled.")


def _still_photo():
    """A camera photo without the portal (rpicam-still); returns its path or None."""
    path = ('/dev/shm' if os.path.isdir('/dev/shm') else '/tmp') + '/brightly_still.jpg'
    try:
        r = subprocess.run(['rpicam-still', '-n', '-t', '800', '--width', '640', '--height', '480',
                            '-e', 'jpg', '-o', path], capture_output=True, timeout=15)
        return path if r.returncode == 0 and os.path.isfile(path) else None
    except Exception:
        return None


def _detect_files(paths):
    """Coral objects in several photos with one model load: [[(label, score)], ...] (same order)."""
    if _PERCEPTION is not None and paths:
        got = _PERCEPTION.detect_files(paths)      # the perception worker holds the Coral: ask it
        if got is not None:
            return got
    if not VISION_ENABLED or not paths:
        return [[] for _ in paths]
    try:
        r = subprocess.run([CORAL_PYTHON, VISION_WORKER, '--images'] + list(paths),
                           capture_output=True, timeout=30 + 5 * len(paths), text=True)
        data = json.loads(r.stdout.strip() or '{}') if r.returncode == 0 else {}
        return [[(d['label'], d['score']) for d in data.get(p, [])] for p in paths]
    except Exception as e:
        print(f"  [scan] object detection failed: {e}")
        return [[] for _ in paths]


def _vision_ai(prompt, jpegs):
    """Describe photos with a vision AI (Gemini) when online; None if not possible."""
    if CLOUD_LLM is None or (_net is not None and not _net.online) or not hasattr(CLOUD_LLM, 'vision'):
        return None
    try:
        r = CLOUD_LLM.vision(prompt, jpegs, max_tokens=400)
        return r.text, r.provider
    except Exception as e:
        print(f"  [scan] vision AI not available: {e}")
        return None


def _cloud_hear(wav, hear):
    """brightly_ears.CLOUD_HEAR: write down a spoken sentence with the online AI (Gemini, much better than whisper on
    the Pi, any language, and it says which language it heard). None = not used now (offline, no Gemini, switched
    off): whisper does it. Gemini resting for CHAT (busy, 429) does not stop hearing: hearing has its own rest."""
    if CLOUD_LLM is None or not getattr(CLOUD_LLM, 'can_hear', lambda: False)() or (_net is not None and not _net.online):
        return None
    if _STATE is not None and (_STATE.s.get('language') or {}).get('online_hear') is False:
        return None
    import brightly_ears
    r = CLOUD_LLM.hear(brightly_ears.hear_prompt(hear), wav, timeout=brightly_ears.HEAR_TIMEOUT_S)
    return r.text


_YES = {'en': 'Yes?', 'de': 'Ja?', 'hi': 'जी?', 'ta': 'சொல்லுங்க?', 'te': 'చెప్పండి?', 'es': '¿Sí?', 'fr': 'Oui ?',
        'it': 'Sì?', 'hi-en': 'Haan ji?', 'ta-en': 'Sollunga?'}


def _ears_wake():
    """Someone said only "Rover": answer at once (no AI needed) and the ears take the next sentence."""
    lang = 'en'
    try:
        import brightly_ears
        st = brightly_ears.LAST_STT
        if st.get('lang_sure') and time.time() - st.get('t', 0) < 10:
            lang = st.get('lang') or 'en'
    except Exception:
        pass
    if _STATE is not None and not _STATE.power:
        return
    speak(_YES.get(lang, 'Yes?'), lang=lang if lang in _YES and lang not in ('en', 'hi-en', 'ta-en') else None)


def _front_distance():
    link = _SER
    if link is not None and hasattr(link, 'has_distances') and link.has_distances():
        return dict(link.dist)
    return None


def capture_and_detect():
    """
    Call vision_worker.py in Coral env, parse JSON results.
    Returns list of (label, score) tuples, or [].
    """
    if _PERCEPTION is not None and _PERCEPTION.running and _frame_provider is not None:
        try:
            frame = _frame_provider()
            got = _PERCEPTION.detect_files([frame]) if frame else None
            if got is not None:
                out = []                         # (label, score), each label once (people come with a position)
                for o in got[0]:
                    if not any(x[0] == o[0] for x in out):
                        out.append((o[0], o[1]))
                return out
        except Exception:
            pass
    if not VISION_ENABLED:
        return []
    try:
        frame = None
        if _frame_provider is not None:
            try:
                frame = _frame_provider()      # the portal owns the camera: use its newest frame
            except Exception:
                frame = None
        result = subprocess.run(
            [CORAL_PYTHON, VISION_WORKER] + (['--image', frame] if frame else []),
            capture_output=True, timeout=30, text=True
        )
        reason = ' '.join(l[7:].strip() for l in result.stderr.splitlines()
                          if l.startswith('VISION:'))
        if result.returncode == 0:
            data = json.loads(result.stdout.strip())
            if not data and reason:
                print(f"  [vision: {reason}]")
            return [(d['label'], d['score']) for d in data]
        print(f"  [vision worker failed: {reason or result.stderr.strip()[-200:]}]")
    except Exception as e:
        print(f"  [vision err: {e}]")
    return []


def describe_vision():
    """
    Run detection and return a spoken description string.
    """
    if not VISION_ENABLED:
        return "Sorry, my camera isn't set up yet."

    if _LIFE is not None:
        _LIFE.hold('what do you see', 5)               # a steady picture (no glance in the middle of it)
        time.sleep(0.5)
    try:
        objs = capture_and_detect()
    finally:
        if _LIFE is not None:
            _LIFE.release()
    names = []
    if _PEOPLE is not None and any(l == 'person' for l, _ in objs):
        try:
            names = [f['name'] for f in _PEOPLE.identify() if f['name']]
        except Exception:
            names = []
    if names:
        others = [l for l, _ in objs if l != 'person'][:2]
        who = ' and '.join(dict.fromkeys(names))
        return f"I can see {who}!" + (f" And a {' and a '.join(others)}." if others else '')
    if not objs:
        return "I don't see anything clearly right now."

    if len(objs) == 1:
        label, score = objs[0]
        return f"I can see a {label}!"

    labels = [label for label, _ in objs[:3]]
    if len(labels) == 2:
        return f"I can see a {labels[0]} and a {labels[1]}!"
    return f"I can see a {labels[0]}, a {labels[1]}, and a {labels[2]}!"


# ─────────────────────────────────────────────
# DIAGNOSTIC HELPERS
# ─────────────────────────────────────────────
def dump_llama_log(n=20):
    if not os.path.isfile(LLAMA_LOG):
        print(f"  (no log file at {LLAMA_LOG})")
        return
    try:
        with open(LLAMA_LOG) as f:
            lines = f.readlines()
        print(f"  --- last {min(n, len(lines))} lines of {LLAMA_LOG} ---")
        for line in lines[-n:]:
            print(f"  | {line.rstrip()}")
    except Exception as e:
        print(f"  (couldn't read log: {e})")


# ─────────────────────────────────────────────
# VOICE — with persistent cache
# ─────────────────────────────────────────────
def _cache_path(text):
    h = hashlib.md5(text.encode()).hexdigest()[:12]
    return os.path.join(CACHE_DIR, f"{h}.wav")


# FAST-VOICE v2
# One Piper process stays running with the voice model loaded. Each sentence is one input line;
# Piper writes one WAV per line into a RAM folder; each is played as soon as it is complete.
PIPER_TMP = '/dev/shm/brightly_piper' if os.path.isdir('/dev/shm') else '/tmp/brightly_piper'
_piper_proc = None
_piper_ok = None            # None = not tried, True = works, False = use the old way
_piper_lock = threading.Lock()
_piper_fails = 0
PIPER_LOG = ('/dev/shm' if os.path.isdir('/dev/shm') else '/tmp') + '/brightly_piper.log'
VOICE_STATUS = {'mode': 'starting', 'voice': None, 'error': None, 'fails': 0, 'last_ok': None,
                'first_sound_s': None, 'hint': None, 'retries': 0}

_VOICE_HINTS = [   # (pattern in the error, what to do) - shown in Settings -> Voice
    (r'exit -9|killed|bad_alloc|cannot allocate|out of memory',
     'The Pi ran out of memory loading the voice. Pick a smaller voice (…-medium or …-low) in Settings, '
     'and use the official 5.1 V 3 A power supply.'),
    (r'exit -4|illegal instruction|exec format error',
     'This Piper program is built for another computer. Download the Raspberry Pi (Linux aarch64/arm64) Piper.'),
    (r'exit -11|segmentation',
     'Piper crashed. Download the voice (.onnx + .onnx.json) again, or try another voice.'),
    (r'permission denied', 'Piper may not run: in PuTTY type  chmod +x ~/piper/piper/piper'),
    (r'shared librar|\.so\b', "Piper's library files are missing: unpack the whole Piper folder again "
                               '(the .so files must stay next to the piper program).'),
    (r'espeak-ng-data|phontab', "Piper's espeak-ng-data folder is missing next to the piper program: unpack Piper again."),
    (r'timed out|timeout|in time', 'Piper was too slow (a weak charger slows the Pi, or the Pi was busy). '
                                   'Use a smaller voice and the official power supply.'),
    (r'codepoint', 'The voice file is newer than the Piper program. The robot now uses a cleaned copy by itself: '
                   'update the robot (install block) and restart it.'),
    (r'json|sample_rate|too small', 'The voice files are incomplete: download the .onnx and .onnx.json again.'),
    (r'protobuf|parsing failed|invalid model|onnxruntime',
     'The voice file is broken or incomplete: download the .onnx and .onnx.json again, or pick another voice.'),
    (r'not found|no such file', 'A Piper file is missing: check ~/piper/piper (program + voice files).'),
    (r'aplay', 'Making the voice worked but playing it failed: the speaker was busy or is not the default sound card.'),
]


def _voice_hint(err):
    for pat, hint in _VOICE_HINTS:
        if re.search(pat, str(err or ''), re.I):
            return hint
    return 'In PuTTY run:  python3 ~/brightly_voice_test.py --play   and send the output to Claude.'


def _voice_failed(err):
    """Remember why the natural voice failed, in words KK can act on."""
    VOICE_STATUS.update(error=str(err)[:300], hint=_voice_hint(err))


def _piper_log_tail():
    try:
        with open(PIPER_LOG, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 600))
            lines = [l for l in f.read().decode(errors='replace').splitlines() if l.strip()]
        return lines[-1][:200] if lines else ''
    except OSError:
        return ''


PIPER_CFG_DIR = os.path.expanduser('~/piper/fixed_configs')


def _piper_args(voice=None):
    """['--model', voice] plus, when needed, '--config' with a cleaned copy of the voice settings.
    Newer voice files (.onnx.json) list two-letter sounds such as "aɪ"; the older Piper program
    stops on them ("Phonemes must be one codepoint"). It never makes those sounds itself, so a
    copy without them works the same. The original file is not touched."""
    voice = voice or PIPER_VOICE
    args = ['--model', voice]
    src = voice + '.json'
    try:
        with open(src, encoding='utf-8') as f:
            cfg = json.load(f)
        idmap = cfg.get('phoneme_id_map') or {}
        pmap = cfg.get('phoneme_map') or {}
        sil = cfg.get('phoneme_silence') or {}
        bad = [k for k in idmap if len(k) != 1] + [k for k in pmap if len(k) != 1] + [k for k in sil if len(k) != 1]
        bad_vals = any(len(v) != 1 for vs in pmap.values() for v in (vs if isinstance(vs, list) else [vs]))
        if not bad and not bad_vals:
            return args
        for m in (idmap, pmap, sil):
            for k in [k for k in m if len(k) != 1]:
                m.pop(k)
        for k, vs in list(pmap.items()):
            if isinstance(vs, list):
                pmap[k] = [v for v in vs if len(v) == 1]
        os.makedirs(PIPER_CFG_DIR, exist_ok=True)
        out = os.path.join(PIPER_CFG_DIR, os.path.basename(src))
        if not os.path.isfile(out) or os.path.getmtime(out) < os.path.getmtime(src):
            with open(out, 'w', encoding='utf-8') as f:
                json.dump(cfg, f, ensure_ascii=False)
            print(f"  [voice] {os.path.basename(src)} is newer than this Piper program: using a cleaned copy "
                  f"without {len(bad)} two-letter sound(s) ({', '.join(bad[:4])})")
        return args + ['--config', out]
    except Exception:
        return args


def _wav_frames(path):
    """Number of audio frames in a WAV file, 0 if missing/empty/broken."""
    try:
        with _wave.open(path, 'rb') as w:
            return w.getnframes()
    except Exception:
        return 0


def _piper_start():
    global _piper_proc, _piper_ok
    if _piper_proc is not None:
        try:
            _piper_proc.kill()
        except Exception:
            pass
    os.makedirs(PIPER_TMP, exist_ok=True)
    for f in os.listdir(PIPER_TMP):
        try:
            os.remove(os.path.join(PIPER_TMP, f))
        except OSError:
            pass
    with open(PIPER_LOG, 'ab') as log:
        _piper_proc = subprocess.Popen([PIPER_BIN] + _piper_args() + ['--output_dir', PIPER_TMP],
                                       stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=log, text=True, bufsize=1)
    time.sleep(0.3)
    if _piper_proc.poll() is not None:
        _piper_ok = False
        print(f"  [voice] Piper can't stay loaded ({_piper_log_tail() or 'it exited'}); using one Piper per reply")
        return False
    return True


def _wav_done(path):
    """Piper writes the header (with the final size) first, then the audio."""
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            h = f.read(44)
        return (len(h) == 44 and h[:4] == b'RIFF' and h[36:40] == b'data'
                and size >= 44 + int.from_bytes(h[40:44], 'little'))
    except OSError:
        return False


def _piper_sentences(sentences, timeout_first=20):
    """Feed sentences to the running Piper; yield each finished WAV path, in order."""
    seen = set(os.listdir(PIPER_TMP))
    for snt in sentences:
        _piper_proc.stdin.write(' '.join(snt.split()) + '\n')
    _piper_proc.stdin.flush()
    done, deadline = 0, time.time() + timeout_first
    while done < len(sentences):
        if _piper_proc.poll() is not None:
            raise RuntimeError('piper stopped: ' + (_piper_log_tail() or f'exit {_piper_proc.returncode}'))
        new = sorted((f for f in os.listdir(PIPER_TMP) if f.endswith('.wav') and f not in seen),
                     key=lambda f: (len(f), f))        # names are timestamps
        if new:
            path = os.path.join(PIPER_TMP, new[0])
            if _wav_done(path):
                seen.add(new[0])
                done += 1
                deadline = time.time() + 20
                yield path
                continue
        if time.time() > deadline:
            raise TimeoutError('piper made no sound in time')
        time.sleep(0.01)


def _split_sentences(text):
    parts = [x for x in re.split(r'(?<=[.!?])\s+', text.strip()) if x.strip()] or [text]
    if len(parts[0]) > 30:          # say the first few words sooner: split at the first comma
        m = re.match(r'^(.{8,}?[,;:])\s+(.+)$', parts[0])
        if m:
            parts = [m.group(1), m.group(2)] + parts[1:]
    return parts


def _read_wav(path):
    with _wave.open(path, 'rb') as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    try:
        os.remove(path)
    except OSError:
        pass
    return params, frames


def _save_wav(path, params, chunks):
    tmp = path + '.tmp'
    with _wave.open(tmp, 'wb') as w:
        w.setparams(params)
        w.writeframes(b''.join(chunks))
    os.replace(tmp, path)


def _speak_fast(clean, cached):
    """Speak with the loaded Piper. False = not possible, caller uses the next way."""
    global _piper_ok, _piper_fails
    if not _piper_ok:
        return False
    sentences = _split_sentences(clean)
    t0, first, chunks, params, player = time.time(), None, [], None, None
    with _piper_lock:
        try:
            if _piper_proc is None or _piper_proc.poll() is not None:
                if not _piper_start():
                    return False
            for path in _piper_sentences(sentences, timeout_first=10):
                params, frames = _read_wav(path)
                if player is None:
                    player = subprocess.Popen(
                        ['aplay', '-q', '-r', str(params.framerate), '-f', 'S16_LE',
                         '-c', str(params.nchannels), '-t', 'raw'],
                        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
                    first = time.time() - t0
                player.stdin.write(frames)
                player.stdin.flush()
                chunks.append(frames)
            _piper_ok = True
        except Exception as e:
            _piper_fails += 1
            print(f"  [voice] kept-loaded Piper problem ({e})")
            try:
                _piper_proc.kill()
            except Exception:
                pass
            if _piper_fails >= 2:
                _piper_ok = False          # twice: stop trying this way, use one Piper per reply
                VOICE_STATUS['mode'] = 'per-reply'
                print("  [voice] switching to one Piper per reply")
            if first is None:
                return False
        finally:
            if player is not None:
                try:
                    player.stdin.close()
                except Exception:
                    pass
                player.wait(timeout=120)
    _piper_fails = 0
    if params and chunks and len(chunks) == len(sentences):
        try:
            _save_wav(cached, params, chunks)
        except Exception:
            pass
    VOICE_STATUS['first_sound_s'] = round(first, 2) if first is not None else None
    log = globals().get('_log_only')
    if log and first is not None:
        log('system', f'[voice] first sound after {first:.2f}s ({len(sentences)} sentence(s), '
                      f'{time.time() - t0:.1f}s total)')
    return True


def _piper_to_file(text, path):
    """Make a cached clip with the loaded Piper (no playing)."""
    global _piper_ok
    if _piper_ok is False:
        return False
    sentences = _split_sentences(text)
    with _piper_lock:
        try:
            if _piper_proc is None or _piper_proc.poll() is not None:
                if not _piper_start():
                    return False
            chunks, params = [], None
            for wav in _piper_sentences(sentences, timeout_first=30):
                params, frames = _read_wav(wav)
                chunks.append(frames)
            _save_wav(path, params, chunks)
            return True
        except Exception:
            try:
                _piper_proc.kill()
            except Exception:
                pass
            if _piper_ok is None:
                _piper_ok = False          # never worked: don't keep waiting on every phrase
            return False


def _piper_warm():
    """Load the voice model at boot so the first reply is fast."""
    global _piper_ok
    with _piper_lock:
        try:
            if _piper_start():
                for wav in _piper_sentences(['Ready.'], timeout_first=45):
                    _read_wav(wav)
                _piper_ok = True
        except Exception as e:
            print(f"  [voice] could not keep Piper loaded ({e}); using the slower way")
            _piper_ok = False


def precache_phrase(text):
    path = _cache_path(text)
    if os.path.isfile(path):
        return path
    if _piper_to_file(text, path):
        return path
    try:
        _piper_oneshot(text, path)
        return path
    except Exception:
        return None


VOICE_DIR = os.path.expanduser('~/piper/piper')
CHIME_WAV = ('/dev/shm' if os.path.isdir('/dev/shm') else '/tmp') + '/brightly_chime.wav'


def list_voices():
    """Piper voice files the robot can use (portal Settings)."""
    return sorted(os.path.basename(v) for v in glob.glob(os.path.join(VOICE_DIR, '*.onnx'))
                  if os.path.isfile(v + '.json'))


def _cache_dir_for(voice):
    base = os.path.expanduser('~/piper/cache')
    return base if os.path.basename(voice) == 'en_US-ryan-high.onnx' else base + '/' + os.path.basename(voice).rsplit('.', 1)[0]


def apply_voice_model(name):
    """Switch the Piper voice (file name in ~/piper/piper). Restarts the loaded Piper in the background."""
    global PIPER_VOICE, CACHE_DIR, _piper_ok, _piper_proc
    path = os.path.join(VOICE_DIR, os.path.basename(name)) if name else \
        os.path.expanduser(os.environ.get('BRIGHTLY_VOICE', '~/piper/piper/en_US-ryan-high.onnx'))
    if not os.path.isfile(path):
        print(f"  [voice] {path} not found; keeping {os.path.basename(PIPER_VOICE)}")
        return False
    if path == PIPER_VOICE and _piper_ok is not None:
        return True
    with _piper_lock:
        if _piper_proc is not None:
            try:
                _piper_proc.kill()
            except Exception:
                pass
        _piper_proc = None
        PIPER_VOICE, CACHE_DIR, _piper_ok = path, _cache_dir_for(path), None
        VOICE_STATUS.update(mode='starting', voice=os.path.basename(path), error=None, fails=0)
    print(f"  [voice] using {os.path.basename(path)} (loading in the background)")
    os.makedirs(CACHE_DIR, exist_ok=True)
    threading.Thread(target=_voice_background_setup, daemon=True).start()
    return True


def _make_chime():
    """A short two-note beep, played the moment the robot starts thinking."""
    import math as _m
    rate, frames = 22050, bytearray()
    for freq, dur in ((880, 0.07), (1320, 0.09)):
        n = int(rate * dur)
        for i in range(n):
            env = min(1.0, i / 200, (n - i) / 400)
            v = int(7000 * env * _m.sin(2 * _m.pi * freq * i / rate))
            frames += v.to_bytes(2, 'little', signed=True)
    with _wave.open(CHIME_WAV, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(bytes(frames))


def thinking_sound():
    if not SPEAK_ENABLED or _muted or _speaking.is_set():
        return
    if _STATE is not None and (not _STATE.power or not _STATE.s.get('thinking_sound', True)):
        return
    try:
        if not os.path.isfile(CHIME_WAV):
            _make_chime()
        subprocess.Popen(['aplay', '-q', CHIME_WAV], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def PIPER_VOICE_SET(path):
    """At start-up: use the voice chosen in the portal (before Piper loads)."""
    global PIPER_VOICE, CACHE_DIR
    PIPER_VOICE, CACHE_DIR = path, _cache_dir_for(path)


def _voice_retry_loop():
    """A failed natural voice is not given up for good: every 2 minutes, while the robot voice is
    standing in, try Piper once more (quietly, when nobody is talking)."""
    global _piper_ok
    every = float(os.environ.get('BRIGHTLY_VOICE_RETRY_S', '120'))
    while True:
        time.sleep(every)
        if VOICE_STATUS['mode'] != 'robot-fallback' or _voice_engine() != 'piper':
            continue
        if _speaking.is_set() or not _speech_q.empty() or not os.path.isfile(PIPER_BIN):
            continue
        if not _check_voice_file(PIPER_VOICE)[0]:
            alt = _first_good_voice(exclude=PIPER_VOICE)
            if not alt:
                continue
            PIPER_VOICE_SET(alt)
            os.makedirs(CACHE_DIR, exist_ok=True)
        VOICE_STATUS['retries'] += 1
        try:
            _piper_oneshot('Ready.', os.path.join(PIPER_TMP, 'retry.wav'), timeout=90)
        except Exception as e:
            _voice_failed(e)
            continue
        VOICE_STATUS.update(mode='per-reply', error=None, hint=None, voice=os.path.basename(PIPER_VOICE))
        print(f"  [voice] the natural voice works again ({os.path.basename(PIPER_VOICE)})")
        _piper_ok = None
        _piper_warm()
        if _piper_ok:
            VOICE_STATUS['mode'] = 'loaded'


def voice_check():
    global SPEAK_ENABLED
    threading.Thread(target=_voice_retry_loop, daemon=True).start()
    if not _check_voice_file(PIPER_VOICE)[0]:
        alt = _first_good_voice(exclude=PIPER_VOICE)     # e.g. the "high" voice was never downloaded
        if alt:
            print(f"  [voice] {os.path.basename(PIPER_VOICE)} missing or broken; using {os.path.basename(alt)}")
            PIPER_VOICE_SET(alt)
    if not (os.path.isfile(PIPER_BIN) and os.path.isfile(PIPER_VOICE)):
        why = 'Piper program not found' if not os.path.isfile(PIPER_BIN) else f'{os.path.basename(PIPER_VOICE)} not found'
        if _espeak_bin():
            VOICE_STATUS.update(mode='robot-fallback', voice=None)
            _voice_failed(why)
            print(f"  Natural voice off ({why}): using the robot voice (eSpeak).")
            return
        print(f"  Voice disabled: {why}, and no robot voice (sudo apt install -y espeak-ng).")
        VOICE_STATUS.update(mode='broken', voice=None)
        _voice_failed(why)
        SPEAK_ENABLED = False
        return
    print(f"  Voice: {os.path.basename(PIPER_VOICE)} (loading in the background; robot is usable now)")
    os.makedirs(CACHE_DIR, exist_ok=True)
    threading.Thread(target=_voice_background_setup, daemon=True).start()


def _check_voice_file(path):
    """(ok, reason) for a Piper voice: the .onnx must be complete and the .json readable."""
    if not os.path.isfile(path):
        return False, 'file not found'
    if os.path.getsize(path) < 1_000_000:
        return False, f'file too small ({os.path.getsize(path)} bytes): download it again'
    try:
        with open(path + '.json') as f:
            int(_json.load(f)['audio']['sample_rate'])
    except Exception:
        return False, 'its .json file is missing or broken: download it again'
    return True, ''


def _first_good_voice(exclude=None):
    names = list_voices()
    for pref in ('medium', 'high', 'low'):
        for n in names:
            p = os.path.join(VOICE_DIR, n)
            if pref in n and p != exclude and _check_voice_file(p)[0]:
                return p
    return None


def _clean_cache():
    """Delete empty/broken clips (a failed Piper run used to leave them, then they played as silence)."""
    removed = 0
    try:
        for f in os.listdir(CACHE_DIR):
            p = os.path.join(CACHE_DIR, f)
            if f.endswith('.wav') and _wav_frames(p) == 0:
                os.remove(p)
                removed += 1
    except OSError:
        pass
    if removed:
        print(f"  [voice] removed {removed} broken voice clips from the cache")


def _piper_oneshot(text, out_path, timeout=60, voice=None):
    """One Piper run for one text (the original, most compatible way). Raises with the reason."""
    tmp = os.path.join(PIPER_TMP, f'one_{threading.get_ident()}.wav')
    os.makedirs(PIPER_TMP, exist_ok=True)
    try:
        os.remove(tmp)
    except OSError:
        pass
    r = subprocess.run([PIPER_BIN] + _piper_args(voice) + ['--output_file', tmp],
                       input=text.encode(), capture_output=True, timeout=timeout)
    if r.returncode != 0 or _wav_frames(tmp) == 0:
        err = [l for l in r.stderr.decode(errors='replace').splitlines() if l.strip()]
        raise RuntimeError('Piper: ' + (err[-1][:200] if err else f'exit {r.returncode}, no audio'))
    os.replace(tmp, out_path)
    return out_path


def _voice_background_setup():
    """Check the voice, load it, pick the best working way, then record the stock phrases."""
    global PIPER_VOICE, CACHE_DIR, _piper_ok, _piper_fails
    t0 = time.time()
    _piper_fails = 0
    ok, why = _check_voice_file(PIPER_VOICE)
    if not ok:
        alt = _first_good_voice(exclude=PIPER_VOICE)
        msg = f"{os.path.basename(PIPER_VOICE)} can't be used: {why}"
        print(f"  [voice] {msg}" + (f"; using {os.path.basename(alt)} instead" if alt else ''))
        VOICE_STATUS['error'] = msg
        if not alt:
            VOICE_STATUS.update(mode='robot-fallback' if _espeak_bin() else 'broken', voice=None)
            return
        PIPER_VOICE, CACHE_DIR = alt, _cache_dir_for(alt)
        os.makedirs(CACHE_DIR, exist_ok=True)
    VOICE_STATUS['voice'] = os.path.basename(PIPER_VOICE)
    _clean_cache()
    _piper_warm()
    if _piper_ok:
        VOICE_STATUS['mode'] = 'loaded'
    else:
        try:
            _piper_oneshot('Ready.', os.path.join(PIPER_TMP, 'selftest.wav'))
            VOICE_STATUS['mode'] = 'per-reply'
        except Exception as e:
            VOICE_STATUS.update(mode='robot-fallback' if _espeak_bin() else 'broken')
            _voice_failed(e)
            print(f"  [voice] the natural voice does not work ({e}). {VOICE_STATUS['hint']}"
                  + (" Using the robot voice for now; trying again every 2 minutes." if _espeak_bin() else " Install the robot voice: sudo apt install -y espeak-ng"))
            return
    build_voice_cache(background=True)
    _log_only('system', f"[voice] {VOICE_STATUS['voice']} ready in {time.time() - t0:.1f}s "
                        f"({'kept loaded: fast' if VOICE_STATUS['mode'] == 'loaded' else 'one Piper per reply: slower'})")


def build_voice_cache(background=False):
    if not SPEAK_ENABLED:
        return
    os.makedirs(CACHE_DIR, exist_ok=True)
    phrases = set()
    for _, (reply, _) in QUICK_COMMANDS:
        phrases.add(reply)
    phrases.update(COMMON_LLM_REPLIES)
    todo = [p for p in phrases if not os.path.isfile(_cache_path(p))]
    if not background:
        print(f"  Caching {len(phrases)} voice clips", end='', flush=True)
    cached = len(phrases) - len(todo)
    for p in todo:
        if background:
            while not _speech_q.empty() or _speaking.is_set():   # real speech goes first
                time.sleep(0.2)
        if precache_phrase(p):
            cached += 1
            if not background:
                print('.', end='', flush=True)
    if not background:
        print(f" {cached}/{len(phrases)} ready.")
    elif todo:
        _log_only('system', f'[voice] recorded {len(todo)} new stock phrases ({cached}/{len(phrases)} ready)')


# STREAMING-VOICE v1
# Replies are spoken one at a time, in order. A new reply is streamed from Piper straight
# into aplay, so you hear the first sentence while the rest is still being made, and it is
# saved to the cache so the same reply is instant next time.
import queue as _queue, wave as _wave, json as _json
_speech_q = _queue.Queue()
_speech_started = False
_speaking = threading.Event()
_speech_ended_at = 0.0


def _robot_is_talking():
    """True while speaking, and for 0.7 s after (room echo), so the ears ignore it."""
    return _speaking.is_set() or not _speech_q.empty() or time.time() - _speech_ended_at < 0.7


def _wait_quiet(max_s=8.0):
    """Wait until the robot stopped talking (at most max_s seconds)."""
    end = time.time() + max_s
    time.sleep(0.2)
    while _robot_is_talking() and time.time() < end:
        time.sleep(0.1)


class _Spoken:
    """Returned by speak(); .join(timeout) waits until that reply has been played."""
    def __init__(self):
        self.done = threading.Event()

    def join(self, timeout=None):
        self.done.wait(timeout)


ESPEAK_VOICE = os.environ.get('BRIGHTLY_ESPEAK_VOICE', 'en-us+m3')
_espeak_warned = False


def _espeak_bin():
    return shutil.which('espeak-ng') or shutil.which('espeak')


def _speak_espeak(text, voice=None):
    """Instant robotic voice (no neural model): starts in ~0.1 s."""
    p1 = subprocess.Popen([_espeak_bin(), '-v', voice or ESPEAK_VOICE, '-s', '165', '-p', '40', '--stdout', text],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    p2 = subprocess.Popen(['aplay', '-q'], stdin=p1.stdout, stderr=subprocess.PIPE)
    p1.stdout.close()
    err = p2.communicate(timeout=120)[1]
    p1.wait(timeout=5)
    if p2.returncode:
        raise RuntimeError('aplay: ' + err.decode(errors='replace').strip()[-160:])


def _play_file(path):
    """aplay a WAV; one retry (the sound card can be busy for a moment). Raises with the reason."""
    for attempt in (1, 2):
        r = subprocess.run(['aplay', '-q', path], capture_output=True, timeout=120)
        if r.returncode == 0:
            return
        if attempt == 1:
            time.sleep(0.3)
    raise RuntimeError('aplay: ' + r.stderr.decode(errors='replace').strip()[-160:])


def _speak_natural(clean, cached):
    """Natural (Piper) voice: cached clip -> kept-loaded Piper -> one Piper for this reply."""
    if os.path.isfile(cached):
        if _wav_frames(cached) > 0:
            return _play_file(cached)
        os.remove(cached)                  # broken clip from an old failed run
    if _speak_fast(clean, cached):
        return
    t0 = time.time()
    _piper_oneshot(clean, cached)
    VOICE_STATUS['first_sound_s'] = round(time.time() - t0, 2)
    _log_only('system', f'[voice] first sound after {time.time() - t0:.2f}s (one Piper per reply)')
    _play_file(cached)


def voice_selftest():
    """Portal Settings -> Test the voice: say a sentence with the natural voice, report what happened."""
    for _ in range(100):                   # wait (max 10 s) until it isn't talking
        if not _speaking.is_set() and _speech_q.empty():
            break
        time.sleep(0.1)
    text = 'Hello, I am Brightly. My natural voice is working.'
    out = os.path.join(PIPER_TMP, 'voicetest.wav')
    t0 = time.time()
    _speaking.set()
    try:
        ok, why = _check_voice_file(PIPER_VOICE)
        if not ok:
            raise RuntimeError(f'{os.path.basename(PIPER_VOICE)}: {why}')
        if not (_piper_proc is not None and _piper_proc.poll() is None and _piper_to_file(text, out)):
            _piper_oneshot(text, out)          # (the loaded Piper is used when it runs: one model copy in memory)
        made = time.time() - t0
        _play_file(out)
        VOICE_STATUS.update(error=None, hint=None, fails=0, last_ok=time.time())
        if VOICE_STATUS['mode'] in ('robot-fallback', 'broken', 'starting'):
            VOICE_STATUS['mode'] = 'loaded' if _piper_ok else 'per-reply'
        return {'ok': True, 'voice': os.path.basename(PIPER_VOICE), 'prepare_s': round(made, 2),
                'mode': VOICE_STATUS['mode']}
    except Exception as e:
        _voice_failed(e)
        return {'ok': False, 'voice': os.path.basename(PIPER_VOICE), 'error': str(e)[:300], 'hint': VOICE_STATUS['hint']}
    finally:
        _speaking.clear()


def _voice_engine():
    global _espeak_warned
    engine = _STATE.s.get('voice_engine', 'piper') if _STATE is not None else 'piper'
    if engine == 'espeak' and not _espeak_bin():
        if not _espeak_warned:
            print("  [voice] instant voice needs eSpeak: sudo apt install -y espeak-ng  (using Piper)")
            _espeak_warned = True
        return 'piper'
    return engine


def _speak_language(clean, code):
    """Another language: its Piper voice if there is one in ~/piper/piper, else eSpeak's voice for it.
    True = spoken; False = no voice for it (the normal voice says it)."""
    try:
        import brightly_lang
        kind, voice = brightly_lang.voice_for(code)
    except Exception:
        return False
    if kind == 'piper' and VOICE_STATUS['mode'] != 'broken':
        cache = os.path.join(os.path.expanduser('~/piper/cache'), os.path.basename(voice).rsplit('.', 1)[0])
        os.makedirs(cache, exist_ok=True)
        clip = os.path.join(cache, os.path.basename(_cache_path(clean)))
        try:
            if not (os.path.isfile(clip) and _wav_frames(clip) > 0):
                t0 = time.time()
                _piper_oneshot(clean, clip, voice=voice)
                _log_only('system', f'[voice] {code} voice {os.path.basename(voice)}: {time.time() - t0:.1f}s')
            _play_file(clip)
            return True
        except Exception as e:
            print(f"  [voice] {os.path.basename(voice)} failed ({e}): robot voice for {code}")
            kind, voice = 'espeak', code
    if kind == 'espeak' and _espeak_bin():
        try:
            import brightly_lang
            ev = brightly_lang.NAMES.get(code, (None, None, code))[2]
        except Exception:
            ev = code
        try:
            _speak_espeak(clean, ev)
            return True
        except Exception as e:
            print(f"  [voice] eSpeak {ev} failed: {e}")
    return False


_lang_warned = set()


def _speech_loop():
    while True:
        item = _speech_q.get()
        clean, cached, ticket = item[:3]
        code = item[3] if len(item) > 3 else None
        _speaking.set()
        try:
            if code is None:
                try:
                    import brightly_lang
                    code = brightly_lang.detect(clean)
                except Exception:
                    code = 'en'
            mixed = code in ('en', 'hi-en', 'ta-en')       # English letters: the normal voice
            if not mixed and _speak_language(clean, code):
                continue
            if not mixed and code not in _lang_warned:
                _lang_warned.add(code)
                print(f"  [voice] no voice for language '{code}' (Settings > Language: install eSpeak or a Piper voice)")
            if _voice_engine() == 'espeak' or VOICE_STATUS['mode'] in ('robot-fallback', 'broken'):
                _speak_espeak(clean)
            else:
                try:
                    _speak_natural(clean, cached)
                    VOICE_STATUS.update(fails=0, last_ok=time.time())
                except Exception as e:
                    VOICE_STATUS['fails'] += 1
                    _voice_failed(e)
                    print(f"  [voice] natural voice failed: {e}")
                    if _espeak_bin():
                        _speak_espeak(clean)
                        print("  [voice] said it with the robot voice instead")
        except Exception as e:
            print(f"  [voice err: {e}]")
        finally:
            ticket.done.set()
            if _speech_q.empty():
                global _speech_ended_at
                _speech_ended_at = time.time()
                _speaking.clear()


def speak(text, force=False, lang=None):
    """Queue text to be spoken. When the robot is switched OFF only force=True speaks.
    lang: the language code (None = found from the text itself: brightly_lang.detect)."""
    global _speech_started
    if not SPEAK_ENABLED or not text or _muted:
        return None
    if not force and _STATE is not None and not _STATE.power:
        return None
    clean = re.sub(r'\[.*?\]', '', text).strip()
    try:                                  # no emojis / markdown read out loud (KK: the chatbot's title emoji)
        import brightly_lang
        clean = brightly_lang.speakable(clean)
        if lang is None and _turn_lang not in (None, 'en') and time.time() - _turn_lang_t < 60:
            # an answer to a German question: "Gern geschehen!" has no word the detector knows, so the turn's
            # language helps (an English sentence is still found as English)
            lang = brightly_lang.detect(clean, brightly_lang.reply_language(_turn_lang))
    except Exception:
        pass
    if not clean:
        return None
    if not _speech_started:
        os.makedirs(CACHE_DIR, exist_ok=True)
        threading.Thread(target=_speech_loop, daemon=True).start()
        _speech_started = True
    ticket = _Spoken()
    _speech_q.put((clean, _cache_path(clean), ticket, lang))
    return ticket


# ─────────────────────────────────────────────
# VOLUME
# ─────────────────────────────────────────────
def set_volume(percent):
    global _current_volume, _muted
    percent = max(0, min(100, int(percent)))
    try:
        r = subprocess.run(['amixer', '-c', MIXER_CARD, 'sset', MIXER_CONTROL,
                            f'{percent}%'], capture_output=True, timeout=3)
        if r.returncode != 0:
            subprocess.run(['amixer', '-c', MIXER_CARD, 'sset', 'Headphone',
                            f'{percent}%'], capture_output=True, timeout=3)
        _current_volume = percent
        _muted = (percent == 0)
    except Exception as e:
        print(f"  [vol err: {e}]")


def execute_volume(arg):
    global _muted
    if arg == 'UP':
        set_volume(_current_volume + VOLUME_STEP); return f"vol={_current_volume}%"
    if arg == 'DOWN':
        set_volume(_current_volume - VOLUME_STEP); return f"vol={_current_volume}%"
    if arg == 'MUTE':
        set_volume(0); _muted = True; return "muted"
    if arg == 'UNMUTE':
        _muted = False; set_volume(70); return f"vol={_current_volume}%"
    try:
        set_volume(int(arg)); return f"vol={_current_volume}%"
    except ValueError:
        return "vol-error"


# ─────────────────────────────────────────────
# ARDUINO
# ─────────────────────────────────────────────
class SerialLink:
    """USB link to the Arduino, used like serial.Serial (callers hold _ser_lock while writing).
    A reader thread takes everything the Arduino sends: replies (shown in the portal), the
    ultrasonic distances (firmware v3 'D front left right') and OBSTACLE/BLOCKED stops.
    If the USB drops (weak power), it re-opens the SAME port when it comes back."""

    def __init__(self, port, baud):
        self.port, self.baud = port, baud
        # collision distances in cm (settings 'collision'); sent to sketch v3.3+ with "Z front,side,range;"
        self.collision = {'front': 25, 'side': 15, 'range': 400}
        self.LIMITS = {'front': 25, 'left': 15, 'right': 15}
        self.limits_on_arduino = None   # what the Arduino confirmed ("OK limits ..."), None = not yet / old sketch
        self._limits_sent = False
        self.ser = None
        self.error = None
        self.connected = False
        self.firmware = None
        self.lines = deque(maxlen=40)
        self.dist = {'front': None, 'left': None, 'right': None}
        self.rear = None                # sketch v4.2: the rear sensor (None = clear or not fitted)
        self.dist_t = 0.0
        self.sensors = None             # brightly_sensors.Sensors: gets the 'E' lines (sketch v4.2)
        self.last_stop = None
        self.self_stop_t = 0.0            # last OBSTACLE / BLOCKED / WATCHDOG (the console re-sends a held direction)
        self._stop_said = ('', 0.0)
        self.on_stop = None             # fn(line) when the Arduino stopped by itself
        self.on_ready = None            # fn() when the Arduino (re)started: its servos are off again (sketch v4)
        self.on_servo = None            # fn(pan, tilt, on) when the camera servos finished a move ("SV ...")
        self.servo_reply = None         # last "OK servos ..." / "ERR Y/P/U ..." line
        self.wheels_lr = (0, 0)         # last M command (for the map's dead reckoning)

    def open(self):
        try:
            s = serial.Serial(self.port, self.baud, timeout=0.5)
        except (serial.SerialException, OSError) as e:
            self.error = str(e)
            return False
        time.sleep(2)                   # the Uno restarts when the port opens (its READY line is kept)
        self.ser, self.connected, self.error = s, True, None
        self._limits_sent, self.limits_on_arduino = False, None
        try:
            s.write(b'?')               # ask for STATUS (version) in case READY came too early
        except (serial.SerialException, OSError):
            pass
        return True

    def start(self):
        threading.Thread(target=self._reader, daemon=True).start()

    # --- the parts of serial.Serial the rest of the code uses ---
    def write(self, data):
        s = self.ser
        if s is None:
            raise serial.SerialException('Arduino not connected (USB dropped?)')
        try:
            return s.write(data)
        except (serial.SerialException, OSError) as e:
            self._drop(e)
            raise serial.SerialException(str(e))

    def reset_input_buffer(self):
        pass                            # the reader thread consumes everything

    def close(self):
        try:
            if self.ser:
                self.ser.close()
        except Exception:
            pass

    # --- reader ---
    def _drop(self, e):
        if self.connected:
            print(f"\n  [arduino] USB link lost ({e}); reconnecting to {self.port} when it is back")
        self.connected = False
        _moving.clear()
        _nav_note('S', 6)
        try:
            if self.ser:
                self.ser.close()
        except Exception:
            pass
        self.ser = None

    def _reader(self):
        while True:
            s = self.ser
            if s is None:
                time.sleep(2)
                if os.path.exists(self.port) and self.open():
                    print(f"\n  [arduino] reconnected on {self.port}")
                continue
            try:
                raw = s.readline()
            except (serial.SerialException, OSError, TypeError, AttributeError) as e:
                self._drop(e)
                continue
            if raw:
                self._handle(raw.decode('utf-8', 'replace').strip())

    def _handle(self, line):
        if not line:
            return
        if line.startswith('SV '):
            m = re.search(r'pan=(-?\d+) tilt=(-?\d+) on=(\d)', line)
            if m and self.on_servo:
                try:
                    self.on_servo(int(m[1]), int(m[2]), m[3] == '1')
                except Exception:
                    pass
            return
        if line.startswith('D '):
            parts = line.split()
            if len(parts) in (4, 5):           # v4.2 adds the rear sensor
                try:
                    vals = [int(x) for x in parts[1:]]
                except ValueError:
                    return
                self.dist = {k: (v if v > 0 else None) for k, v in zip(('front', 'left', 'right'), vals)}
                self.rear = (vals[3] if vals[3] > 0 else None) if len(vals) == 4 else None
                self.dist_t = time.time()
                if self.sensors is not None:
                    self.sensors.note_distances(self.dist['front'], self.dist['left'], self.dist['right'],
                                                self.rear if len(vals) == 4 else None)
            return
        if line.startswith('E') and (line == 'E' or line.startswith('E ')):   # v4.2: the other sensors, 1x/s
            if self.sensors is not None:
                try:
                    self.sensors.feed(line)
                except Exception as e:
                    print(f"  [sensors] {e}")
            return
        self.lines.append((time.time(), line))
        if line.startswith('READY'):
            self.firmware = line.replace('READY ', '')
            self._limits_sent = False   # the Arduino restarted: it has its default distances again
            if self.on_ready and self.is_v4():
                threading.Thread(target=self._after_ready, daemon=True).start()
        elif line.startswith('STATUS') and not self.firmware:
            self.firmware = 'rover_motor ' + (line.split()[1] if len(line.split()) > 1 and line.split()[1].startswith('v') else 'v2 or older')
        elif line.startswith(('OK servos', 'OK travel', 'ERR Y', 'ERR P', 'ERR U', 'ERR W')):
            self.servo_reply = {'t': time.time(), 'text': line}
            if line.startswith('ERR'):
                print(f"\n  [arduino] {line}")
        elif line.startswith('OK limits'):
            m = re.search(r'front=(\d+) side=(\d+) range=(\d+)', line)
            if m:
                self.limits_on_arduino = {'front': int(m[1]), 'side': int(m[2]), 'range': int(m[3])}
        if line.startswith(('READY', 'STATUS')) and not self._limits_sent:
            threading.Thread(target=self.send_limits, daemon=True).start()
        elif line.startswith(('OBSTACLE', 'BLOCKED')):
            self.last_stop = {'t': time.time(), 'text': line}
            self.self_stop_t = time.time()
            _moving.clear()
            _nav_note('S', 6)
            if line != self._stop_said[0] or time.time() - self._stop_said[1] > 5:   # not again and again while held
                self._stop_said = (line, time.time())
                print(f"\n  [arduino] {line}")
            if self.on_stop:
                try:
                    self.on_stop(line)
                except Exception:
                    pass
        elif line.startswith('WATCHDOG'):
            self.self_stop_t = time.time()
            _nav_note('S', 6)

    def _after_ready(self):
        time.sleep(0.4)                 # the collision distances first
        try:
            self.on_ready()
        except Exception as e:
            print(f"  [arduino] servo set-up after a restart failed: {e}")

    def version(self):
        m = re.search(r'v(\d+)\.?(\d*)', self.firmware or '')
        return (int(m[1]), int(m[2] or 0)) if m else (0, 0)

    def is_v4(self):
        """Sketch v4 (Mega): camera servos (Y P U X) and wheel speeds (M)."""
        return self.version() >= (4, 0)

    def send_cmd(self, text):
        """Send one command with numbers, e.g. 'P-30' -> 'P-30;'. True if it went out."""
        if not self.connected:
            return False
        try:
            with _ser_lock:
                self.write((text + ';').encode())
            return True
        except Exception as e:
            print(f"  [arduino] {text} not sent: {e}")
            return False

    def wheels(self, left, right):
        """Wheel speeds in % (-100..100): smooth curves (sketch v4). The map's dead reckoning follows."""
        l, r = max(-100, min(100, int(left))), max(-100, min(100, int(right)))
        if not self.is_v4():
            return False
        ok = self.send_cmd(f"M{l},{r}")
        if ok:
            self.wheels_lr = (l, r)
            if _NAV is not None and hasattr(_NAV, 'note_wheels'):
                _NAV.note_wheels(l, r)
            if l or r:
                _moving.clear()         # M is refreshed by its sender (no K needed)
        return ok

    def can_set_limits(self):
        """Sketch v3.3 or newer understands the Z command (older ones would read the digits as speeds)."""
        m = re.search(r'v(\d+)\.?(\d*)', self.firmware or '')
        return bool(m) and (int(m[1]), int(m[2] or 0)) >= (3, 3)

    def set_collision(self, c):
        """New collision distances (from the settings): used here at once, sent to the Arduino."""
        self.collision = {k: int(c.get(k, self.collision[k])) for k in ('front', 'side', 'range')}
        f, sd, rg = self.collision['front'], self.collision['side'], self.collision['range']
        # a thing farther than the range is reported as "clear", so the real stop distance is the smaller one
        self.LIMITS = {'front': min(f, rg + 1), 'left': min(sd, rg + 1), 'right': min(sd, rg + 1)}
        self._limits_sent = False
        if self.connected:
            self.send_limits()

    def send_limits(self):
        if not self.connected or not self.can_set_limits():
            return
        c = self.collision
        try:
            with _ser_lock:
                self.write(f"Z{c['front']},{c['side']},{c['range']};".encode())
            self._limits_sent = True
        except Exception as e:
            print(f"  [arduino] could not send the collision distances: {e}")

    def has_distances(self):
        return time.time() - self.dist_t < 2

    def path_clear(self):
        """(clear, text) for driving forward. No sensors / old firmware = always clear."""
        if not self.has_distances():
            return True, ''
        near = [f"{k} {v} cm" for k, v in self.dist.items() if v is not None and v < self.LIMITS[k]]
        return (not near), ', '.join(near)

    def status(self):
        return {'connected': self.connected, 'port': self.port, 'firmware': self.firmware,
                'error': self.error, 'distances': self.dist if self.has_distances() else None,
                'dist_age_s': round(time.time() - self.dist_t, 2) if self.dist_t else None,
                'limits': self.LIMITS, 'collision': self.collision,
                'limits_on_arduino': self.limits_on_arduino, 'sets_limits': self.can_set_limits(),
                'last_stop': self.last_stop, 'rear': self.rear if self.has_distances() else None,
                'replies': [l for _, l in list(self.lines)[-8:]]}


def connect_arduino():
    print("Connecting to Arduino...")
    link = SerialLink(SERIAL_PORT, BAUD_RATE)
    if link.open():
        link.start()
        print(f"  Arduino connected on {SERIAL_PORT}.")
        return link
    print(f"  Arduino not found ({link.error})")
    return None


# The Arduino (firmware/rover_motor) stops the motors by itself if it hears nothing
# for 0.8 s. While the rover is moving, a background thread sends 'K' (keep-alive)
# every 0.25 s. If this script crashes or the USB cable comes out, the rover stops.
_ser_lock = threading.Lock()
_moving = threading.Event()
KEEPALIVE_S = 0.25


def _keepalive_loop(ser):
    while True:
        time.sleep(KEEPALIVE_S)
        if _moving.is_set():
            try:
                with _ser_lock:
                    ser.write(b'K')
            except Exception as e:
                print(f"  [keep-alive err: {e}]")
                _moving.clear()


def start_keepalive(ser):
    if ser is not None:
        threading.Thread(target=_keepalive_loop, args=(ser,), daemon=True).start()


def _nav_note(direction, level):
    if _NAV is not None:
        _NAV.note_motor(direction, level)


def send_to_arduino(ser, speed_char, direction):
    lvl = int(speed_char) if str(speed_char).isdigit() else 6
    if ser is None:
        _nav_note(direction, lvl)          # no Arduino: the map runs as a simulation
        return
    with _ser_lock:
        try:
            ser.reset_input_buffer()
            if direction != 'S':
                ser.write(speed_char.encode())
                time.sleep(0.12)
                ser.reset_input_buffer()
            ser.write(direction.encode())
        except (serial.SerialException, OSError) as e:
            print(f"  [arduino] command {direction} not sent: {e}")
            _moving.clear()
            _nav_note('S', lvl)
            return
        _nav_note(direction, lvl)
        if direction == 'S':
            _moving.clear()
        else:
            _moving.set()
        time.sleep(0.1)


def _manual_drive(why='operator'):
    """A person drove the robot (console arrows, voice 'turn left', 'stop'): the life engine pauses."""
    global _manual_t
    _manual_t = time.time()
    if _LIFE is not None:
        _LIFE.operator_took_over(why)


def execute_movement(ser, speed, direction, secs, by_person=True):
    """by_person=False: the AI's default "don't move" tag ([CMD:NORMAL:S:0] after every answer): that
    must not count as someone driving (it would pause the life engine after every answer)."""
    if not by_person and direction == 'S':
        if (_NAV is not None and _NAV.active) or (_LIFE is not None and _LIFE.moving):
            return                      # "no movement" after an answer: don't interrupt guiding / following
    if by_person:
        _manual_drive('voice movement' if direction != 'S' else 'stop')
    if _NAV is not None and _NAV.active:
        _NAV.cancel('manual movement', quiet=True)   # a direct command overrides guiding
    sc = SPEED_MAP.get(speed, '6')
    if direction == 'SP':
        send_to_arduino(ser, '9', 'L')
        if secs > 0:
            time.sleep(secs); send_to_arduino(ser, '6', 'S')
        return
    if direction == 'S':
        send_to_arduino(ser, sc, 'S'); return
    send_to_arduino(ser, sc, direction)
    if secs > 0:
        time.sleep(secs); send_to_arduino(ser, '6', 'S')


# ─────────────────────────────────────────────
# LLM
# ─────────────────────────────────────────────
def check_server():
    last_status = None
    last_err = None
    for i in range(15):
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=3) as r:
                if r.status == 200:
                    return True
                last_status = r.status
        except urllib.error.HTTPError as e:
            last_status = e.code
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
        if i < 14:
            time.sleep(2)
    if last_status is not None:
        print(f"  /health kept returning HTTP {last_status} for 30s")
    elif last_err:
        print(f"  /health connection problem: {last_err}")
    dump_llama_log(20)
    return False


def warmup_server():
    print("Warming up model...", end='', flush=True)
    t0 = time.time()
    payload = json.dumps({
        "prompt": SYSTEM_PROMPT + "\n\nHuman: hi\nROVER-1:",
        "n_predict": 8, "temperature": 0.4, "cache_prompt": True,
        "stop": ["Human:", "\n\n"]
    }).encode('utf-8')
    req = urllib.request.Request(LLM_URL, data=payload,
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            resp.read()
        print(f" ready in {time.time()-t0:.1f}s.")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors='replace')[:300]
        print(f" failed: HTTP {e.code} — {body}")
    except Exception as e:
        print(f" failed: {e}")


# ─────────────────────────────────────────────
# CLOUD LLM (Gemini -> NVIDIA key swap, software/llm), local llama-server as backup
# ─────────────────────────────────────────────
CLOUD_LLM = None
_TAG_END = re.compile(r'^(.*?(?:\[(?:CMD|VOL|GO):[^\]]*\]|\[SEE\]))', re.IGNORECASE | re.DOTALL)


def build_system_prompt(user_message='', local=False, mode=None, who='visitor'):
    """Personality for the current mode (editable in the portal) + memory + places + fixed rules."""
    parts = [(_STATE.persona(mode) if _STATE is not None else PERSONA_DEFAULT).strip()]
    if _STATE is not None:
        mem = _STATE.memory_for_prompt(user_message, mode=mode, max_chars=450 if local else 2500)
        if mem:
            parts.append("Things you know (use them when they help; don't recite them):\n" + mem)
    room = _SOCIAL.room_text() if _SOCIAL is not None else ''
    if _SOCIAL is not None:
        import brightly_social
        parts.append(brightly_social.today_text())
    if room:
        parts.append(room)
    elif _PEOPLE is not None:
        seen, unknown = _PEOPLE.in_view(20)
        if seen or unknown:
            bits = []
            if seen:
                bits.append(', '.join(seen) + " (people you know: address them by name)")
            if unknown:
                bits.append(f"{unknown} person{'s' if unknown > 1 else ''} you haven't been introduced to")
            parts.append("Your camera sees right now: " + ' and '.join(bits) + '.')
    if _NAV is not None and _NAV.places():
        names = ', '.join(_NAV.place_names()[:30])
        parts.append(f"You can guide people to these places: {names}. If someone asks you to take or "
                     f"guide them to one of them, answer briefly and use the tag [GO:place name] "
                     f"instead of a CMD tag.")
    parts.append(CONTEXT_RULES if who == 'operator' else CUSTOMER_CONTEXT_RULES)
    try:
        import brightly_lang
        parts.append(brightly_lang.prompt_rule(brightly_lang.reply_language(_turn_lang)))
    except Exception:
        pass
    if _turn_source in _VOICE_SOURCES and not local:      # (the small offline model: short prompt)
        parts.append(HEARD_RULES)
    if (mode or (_STATE.mode if _STATE is not None else 'standby')) != 'crisis':
        parts.append("Treat [Customer] people kindly: short helpful answers, offer to call a person if unsure."
                     if local else CUSTOMER_RULES)
        if not local:
            parts.append(ADVICE_RULES)
            quiet = _SOCIAL.side_talk_rule() if _SOCIAL is not None and who == 'visitor' else ''
            if quiet:
                parts.append(quiet)
            try:                       # a school fact it doesn't know -> [SCHOOL] -> the school chatbot (KK: tokens)
                import brightly_chatbot
                rule = brightly_chatbot.get().ask_rule(who, user_message) if (_net is None or _net.online) else ''
                if rule:
                    parts.append(rule)
            except ImportError:
                pass
    parts.append(TAG_RULES)
    parts.append(brightly_control.ACTION_RULES_SHORT if local else brightly_control.ACTION_RULES)
    return '\n\n'.join(parts)


def _first_ai_check():
    """Right after the start: ask each cloud AI a tiny question so Health shows at once which one works."""
    time.sleep(3)
    try:
        for r in CLOUD_LLM.probe(force=True):
            print(f"  AI check: {r['provider']} " + (f"OK ({r['latency_s']} s)" if r['ok'] else f"NOT working: {r['detail']}"))
    except Exception as e:
        print(f"  AI check failed: {e}")


def init_cloud_llm():
    """Use Gemini/NVIDIA when keys are in .env; otherwise stay local-only."""
    global CLOUD_LLM
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, 'software', 'llm'),
              os.path.expanduser('~/robotics-Brightly-/software/llm')):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)
    try:
        from brightly_llm import from_env, load_dotenv
    except ImportError:
        print("  Cloud LLM: software/llm not found — local only.")
        return
    for env_path in (os.path.join(here, '.env'), os.path.join(here, 'software', 'llm', '.env'),
                     os.path.expanduser('~/robotics-Brightly-/software/llm/.env'),
                     os.path.expanduser('~/.env')):
        load_dotenv(env_path)
    # The local llama-server is called by ask_llm's own code below, so leave it out here.
    env = {k: v for k, v in os.environ.items() if k != 'LOCAL_LLM_BASE_URL'}
    try:
        CLOUD_LLM = from_env(env, timeout_s=float(env.get('LLM_TIMEOUT_S', '8')))
        names = ', '.join(x['provider'] for x in CLOUD_LLM.status())
        print(f"  Cloud LLM: {names} (local llama-server is the backup)")
        if hasattr(CLOUD_LLM, 'start_watch'):
            CLOUD_LLM.start_watch()       # a failing AI is skipped and re-checked in the background
            threading.Thread(target=_first_ai_check, daemon=True, name='llm-first-check').start()
    except RuntimeError:
        print("  Cloud LLM: no NVIDIA_API_KEY / GEMINI_API_KEY in .env — local only.")


# LOGS-NET v1
_net = None


def _log_only(kind, text):
    """Put something in the logs without printing it."""
    try:
        import brightly_log
        brightly_log.event(kind, text, src='brain')
    except Exception:
        pass


def _net_changed(online):
    if online:
        speak("I'm back online.")
    else:
        speak("I've lost the internet connection. Switching to my offline brain.")


def _label(turn_or_who):
    w = turn_or_who.get('who', 'visitor') if isinstance(turn_or_who, dict) else turn_or_who
    return '[Operator]' if w == 'operator' else '[Customer]'


def _history_msgs(history, n):
    """The conversation for the AI, each line labelled with who said it."""
    msgs = []
    for turn in history[-n:]:
        if turn.get('kind') == 'say':          # the operator made the robot say these exact words
            msgs.append({"role": "user", "content": "[Operator] (made you say this to the customer)"})
        elif turn.get('kind') == 'report':     # session 16: a watch report (KK: "report it in the chat")
            msgs.append({"role": "user", "content": f"{_label(turn)} (your camera noticed this; you were asked to report it)"})
        else:
            msgs.append({"role": "user", "content": f"{_label(turn)} {turn['user']}"})
        msgs.append({"role": "assistant", "content": turn['bot']})
    return msgs


_LABEL_IN_REPLY = re.compile(r'^\s*(?:\[(?:visitor|customer|operator)[^\]]*\]|ROVER-1:)\s*', re.I)


def _ask_cloud(user_message, history, who='visitor'):
    from brightly_llm import AllProvidersFailed
    msgs = [{"role": "system", "content": build_system_prompt(user_message, who=who)}]
    msgs += _history_msgs(history, 8)
    msgs.append({"role": "user", "content": f"{_label(who)} {user_message}"})
    try:
        r = CLOUD_LLM.chat(msgs, max_tokens=300, temperature=0.3)
    except AllProvidersFailed as e:
        print(f"  [cloud LLM unavailable: {e}] -> local")
        return None
    m = _TAG_END.match(r.text)
    text = (m.group(1) if m else r.text.splitlines()[0]).replace('\n', ' ').strip()
    text = _LABEL_IN_REPLY.sub('', text)
    print(f"  [LLM: {r.provider} {r.latency_s:.1f} s{' after ' + ','.join(r.failed_over_from) + ' failed' if r.failed_over_from else ''}]")
    return text


_LOCAL_LLM = {}                   # the offline brain's last answer / problem (for the console's Health page)


def _local_status(ok, detail=None, latency=None):
    _LOCAL_LLM.update({'provider': 'local', 'model': 'llama-server (offline)', 'state': 'ok' if ok else 'down',
                       'detail': detail, 'latency_s': None if latency is None else round(latency, 1),
                       ('last_ok_t' if ok else 'last_fail_t'): time.time()})


def _cloud_ai_up():
    """Gemini / NVIDIA can answer now (a key, and not every provider down)."""
    if CLOUD_LLM is None:
        return False
    try:
        return any(x.get('state') != 'down' for x in CLOUD_LLM.status())
    except Exception:
        return True


def ask_llm(user_message, history, who='visitor'):
    offline = _net is not None and not _net.online
    if CLOUD_LLM is not None and offline:
        print("  [LLM: no internet -> local model straight away]")
    if CLOUD_LLM is not None and not offline:
        text = _ask_cloud(user_message, history, who)
        if text:
            return text
        if _net is not None:
            _net.check_now()            # cloud failed: is the internet gone?
    prompt = build_system_prompt(user_message, local=True, who=who) + "\n\n"
    for m in _history_msgs(history, 2):
        prompt += f"Human: {m['content']}\n" if m['role'] == 'user' else f"ROVER-1: {m['content']}\n"
    prompt += f"Human: {_label(who)} {user_message}\nROVER-1:"

    payload = json.dumps({
        "prompt": prompt,
        "n_predict": 30,
        "temperature": 0.3,
        "repeat_penalty": 1.1,
        "cache_prompt": True,
        "stop": ["Human:", "\n\n", "\nHuman", "EXACTLY", "ROVER-1:"]
    }).encode('utf-8')

    req = urllib.request.Request(LLM_URL, data=payload,
                                 headers={'Content-Type': 'application/json'})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            text = _LABEL_IN_REPLY.sub('', json.loads(resp.read().decode()).get('content', '').strip())
        print(f"  [LLM: local {time.time() - t0:.1f} s]")
        _local_status(True, latency=time.time() - t0)
        return text
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors='replace')[:200]
        print(f"  [LLM HTTP {e.code}: {body}]")
        _local_status(False, f'error {e.code}')
        return "Got it. [CMD:NORMAL:S:0]"
    except Exception as e:
        print(f"  [LLM err: local model not answering: {e}]")
        _local_status(False, 'not running (llama-server on port 8080 does not answer)')
        return "Sorry, I can't think right now: my offline brain is not running. [CMD:NORMAL:S:0]"


# ─────────────────────────────────────────────
# QUICK MATCHER (with typo tolerance + negation guard)
# ─────────────────────────────────────────────
def normalize_typos(words):
    fixed = []
    for w in words:
        if w in _ALL_QUICK_KEYWORDS or len(w) < 3:
            fixed.append(w)
            continue
        matches = difflib.get_close_matches(
            w, _ALL_QUICK_KEYWORDS_LIST, n=1, cutoff=0.75
        )
        fixed.append(matches[0] if matches else w)
    return fixed


def has_negation_before(words, keyword):
    """
    Check if a negation word ('don't', 'not', etc.) appears
    immediately before (within 2 words of) the keyword.
    'don't stop' → True for 'stop'
    'please stop' → False for 'stop'
    """
    try:
        idx = words.index(keyword)
    except ValueError:
        return False
    # Check up to 2 words before the keyword
    for i in range(max(0, idx - 2), idx):
        if words[i] in NEGATION_WORDS:
            return True
    return False


# MOVE-ONLY-WHEN-ASKED v1: keyword shortcuts and keyword fallbacks only act on real commands
# ("turn left", "please move forward", "can you spin?"), never on stories ("I saw a dog turn left").
_POLITE = re.compile(r"^(?:(?:hey|ok|okay|please|now|and|then|so|um|uh|alright)\s+)*(?:(?:can|could|would|will) you\s+(?:please\s+)?|please\s+)*", re.I)
_CMD_START = re.compile(r"^(?:move|go|come|get|turn|spin|rotate|twirl|stop|halt|freeze|back|reverse|drive|forward|"
                        r"backward|backwards|left|right|look|nudge|slowly|slow|fast|faster|full|max|volume|vol|"
                        r"increase|decrease|louder|quieter|mute|unmute|be quiet|shut up|speak|what|describe|who|"
                        r"anything|take|follow|lead|show|guide|bring|let's|lets)\b", re.I)
_NARRATIVE = re.compile(r"\b(?:yesterday|ago|last (?:week|night|year|time|month)|earlier|used to|went|saw|was|were|"
                        r"did|had|came|told|said|spun|turned|moved|walked|drove|happened|story|once upon)\b", re.I)


def sounds_like_story(text):
    return bool(_NARRATIVE.search(text or ''))


def is_command(text):
    """True for an instruction to the robot, False for chat, questions about other things, or stories."""
    t = re.sub(r"[^\w\s']", ' ', _strip_wake(text or '').lower()).strip()
    if not t or sounds_like_story(t):
        return False
    t = _POLITE.sub('', t)
    return bool(_CMD_START.match(t)) or len(t.split()) <= 3


def match_quick(user_input):
    if not is_command(user_input):
        return None
    raw_words = re.sub(r"[^\w\s']", "", user_input.lower()).split()
    words = normalize_typos(raw_words)
    word_set = set(words)

    # QUICK_COMMANDS is pre-sorted longest-first, so most specific matches win
    for keywords, result in QUICK_COMMANDS:
        if all(k in word_set for k in keywords):
            # Negation guard: if ANY keyword in this match is negated, skip it
            if any(has_negation_before(words, k) for k in keywords):
                continue
            return result
    return None


# ─────────────────────────────────────────────
# PARSERS
# ─────────────────────────────────────────────
def parse_motor_tag(text):
    m = re.search(r'\[CMD:(SLOW|NORMAL|FAST):(F|B|L|R|S|SP):(\d+\.?\d*)\]',
                  text, re.IGNORECASE)
    return ('motor', m.group(1).upper(), m.group(2).upper(), float(m.group(3))) if m else None


def parse_volume_tag(text):
    m = re.search(r'\[VOL:(UP|DOWN|MUTE|UNMUTE|\d{1,3})\]', text, re.IGNORECASE)
    return ('volume', m.group(1).upper()) if m else None


def parse_see_tag(text):
    return ('vision', 'SEE') if '[SEE]' in text.upper() else None


def parse_volume_strict(text):
    """
    Only matches if a dedicated volume phrase appears.
    Guards against false positives like 'talk', 'say', 'tell'.
    """
    t = ' ' + text.lower() + ' '

    # Block false positives first
    if any(fp in t for fp in VOL_FALSE_POSITIVE_PHRASES):
        # Only proceed if an explicit vol keyword is ALSO present
        has_vol_word = 'vol' in t or 'volume' in t or 'loud' in t or 'quiet' in t
        if not has_vol_word:
            return None

    for action, phrases in VOL_PHRASES_STRICT.items():
        if any(p in t for p in phrases):
            return ('volume', action)
    m = re.search(r'\bvolume\s*(?:to|at)?\s*(\d{1,3})\b', t)
    if m:
        return ('volume', m.group(1))
    return None


def parse_motor_fallback(text):
    t = ' ' + text.lower() + ' '
    direction = None
    for d, phrases in DIR_KEYWORDS.items():
        if any(p in t for p in phrases):
            direction = d; break
    if not direction:
        return None
    speed = 'NORMAL'
    for s, phrases in SPEED_KEYWORDS.items():
        if any(p in t for p in phrases):
            speed = s; break
    if direction == 'S': secs = 0
    elif any(p in t for p in CONTINUOUS_PHRASES): secs = 0
    elif any(w in t for w in ['a bit', 'little', 'tiny', 'nudge']): secs = 0.5
    elif any(w in t for w in ['far', 'a lot', 'long way', 'run away']): secs = 3.0
    elif direction == 'SP': secs = 3.0
    else: secs = 1.5
    return ('motor', speed, direction, secs)


def resolve_actions(user_input, llm_response):
    """
    v6.0: Returns a LIST of actions (supports dual action — vol + motor in one turn).
    Priority: user volume → LLM volume → LLM motor tag → fallbacks.
    If user says both vol AND motor, both are returned.
    """
    t = ' ' + user_input.lower() + ' '
    actions = []
    sources = []

    # 1. Check user input for BOTH volume AND motor simultaneously
    vol = parse_volume_strict(user_input)
    motor_in_user = parse_motor_fallback(user_input)

    if vol:
        actions.append(vol)
        sources.append("user keyword (vol)")

    # 2. Vision tag from LLM
    see = parse_see_tag(llm_response)
    if see and not actions:
        actions.append(see)
        sources.append("LLM tag (vision)")

    # 3. LLM volume tag (only if no user vol)
    if not vol:
        vt = parse_volume_tag(llm_response)
        if vt:
            actions.append(vt)
            sources.append("LLM tag (vol)")

    # 4. Motor: if user said vol AND motor, add motor too
    if vol and motor_in_user:
        actions.append(motor_in_user)
        sources.append("user keyword (motor, dual)")
    elif not actions:
        # 5. LLM motor tag with overrides
        mt = parse_motor_tag(llm_response)
        if mt:
            _, speed, direction, secs = mt
            if any(p in t for p in ['spin', 'twirl', 'rotate', 'whirl']):
                spd = 'FAST' if 'fast' in t else 'NORMAL'
                actions.append(('motor', spd, 'SP', 3.0))
                sources.append("LLM tag + spin override")
            elif any(p in t for p in ['stop', 'halt', 'freeze']):
                actions.append(('motor', 'NORMAL', 'S', 0))
                sources.append("LLM tag + stop override")
            elif direction in ('F','B','L','R') and secs > 0 and any(p in t for p in CONTINUOUS_PHRASES):
                actions.append(('motor', speed, direction, 0))
                sources.append("LLM tag + continuous")
            elif direction in ('F','B','L','R') and secs > 1.0 and any(w in t for w in ['a bit', 'little', 'tiny', 'nudge']):
                actions.append(('motor', speed, direction, 0.5))
                sources.append("LLM tag + tiny")
            elif direction != 'S' and sounds_like_story(user_input):
                print(f"  [motor ignored: that sounded like a story, not a command]")
            else:
                actions.append(mt)
                sources.append("LLM tag (motor)")

    # 6. Fallbacks if still nothing (only for real commands: never move because of words in a story)
    if not actions and is_command(user_input):
        vfb = parse_volume_strict(llm_response)
        if vfb:
            actions.append(vfb); sources.append("fallback vol (LLM)")
        else:
            mfb = parse_motor_fallback(llm_response)
            if mfb:
                actions.append(mfb); sources.append("fallback motor (LLM)")
            else:
                mfb2 = parse_motor_fallback(user_input)
                if mfb2:
                    actions.append(mfb2); sources.append("fallback motor (user)")

    return list(zip(actions, sources)) if actions else [(None, "none")]


# ─────────────────────────────────────────────
# DISPATCH
# ─────────────────────────────────────────────
def dispatch(ser, user_input, reply, action_source_pairs):
    clean = brightly_control.strip_tags(re.sub(r'\[(?:CMD|VOL|SEE):[^\]]*\]|\[SEE\]', '', reply, flags=re.IGNORECASE)).strip()
    display = clean if clean else "..."
    print(f"ROVER-1: {display}")

    spoke = False
    for action, source in action_source_pairs:
        if action is None:
            if not spoke:
                speak(display); spoke = True
            print(f"  [no action]")

        elif action[0] == 'volume':
            result = execute_volume(action[1])
            if not spoke:
                speak(display); spoke = True
            print(f"  [volume: {action[1]} -> {result}  via: {source}]")

        elif action[0] == 'motor':
            if not spoke:
                speak(display); spoke = True
            _, speed, direction, secs = action
            execute_movement(ser, speed, direction, secs,
                             by_person=(direction != 'S' or source == 'quick command'))
            dur = f"{secs}s" if secs > 0 else "continuous"
            print(f"  [motor: {speed} {direction} {dur}  via: {source}]")

        elif action[0] == 'vision':
            # Speak the initial reply first ("Let me look!")
            if not spoke:
                vt = speak(display)
                if vt:
                    vt.join(timeout=5)  # wait for "Let me look!" to finish
                spoke = True
            # Now run detection and speak the result
            description = describe_vision()
            speak(description)
            print(f"ROVER-1: {description}")
            print(f"  [vision: SEE  via: {source}]")

    return clean


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────
# INSTRUCT-HOOK v1
_brain_lock = threading.Lock()
_history = []                 # SHORT-TERM memory: this conversation's last turns (who said what)
_last_turn_t = 0.0
_customer_since = 0.0         # the customer's own track starts here (a new person = a fresh customer conversation)
_conv_id = None               # this conversation's name in ~/brightly_data/conversations
_turn_help = False            # this turn asked for the supervisor
_turn_lang = 'en'             # the language of this turn's message (brightly_lang): the answer is in it
_turn_lang_t = 0.0            # when it was set
_turn_source = 'console'      # who brought this turn's message (tablet / robot mic / console ...)
_turn_via = None              # who answered this turn: None = Brightly itself, 'school chatbot'
_HELP = {'open': False, 'state': None, 't': None, 'text': '', 'source': '', 'how': '', 'count': 0}


def _who(source):
    try:
        import brightly_talks
        return brightly_talks.who(source)
    except Exception:
        return 'operator' if str(source).startswith(('portal', 'console')) else 'visitor'


def _note(turn):
    """Every turn is noted on the robot (Conversations page), even when nothing was answered."""
    global _conv_id
    try:
        import brightly_talks
        if _conv_id is None:
            _conv_id = time.strftime('%Y%m%d-%H%M%S')
        brightly_talks.note(_conv_id, turn)
    except Exception as e:
        print(f"  [talks] could not note the conversation: {e}")


def _remember_turn(turn):
    global _history, _last_turn_t
    _history.append(turn)
    _history = _history[-24:]
    _last_turn_t = time.time()


def history_for(who):
    """The conversation the AI sees (KK: "operator and customer must be on different tracks").
    A customer sees ONLY their own conversation: what they said, what the robot answered them, and the words the
    operator made the robot say to them. "What did I ask last?" is then always their own question.
    The operator sees both (so "take her there" still works), each line labelled."""
    if who == 'operator':
        return list(_history)
    return [t for t in _history if t.get('t', 0) >= _customer_since
            and (t.get('who') == 'visitor' or t.get('kind') == 'say')]


def new_customer(why='a new person'):
    """The customer conversation ended (goodbye, they left, someone new): the next customer starts fresh.
    The operator's own track is kept."""
    global _customer_since
    had = any(t.get('who') == 'visitor' for t in history_for('visitor'))
    _customer_since = time.time()
    try:
        import brightly_chatbot
        brightly_chatbot.get().new_session('visitor')
    except Exception:
        pass
    if had:
        print(f"  [memory] customer conversation ended ({why}): the next customer starts fresh")


def note_said(text, source='portal say'):
    """The operator made the robot say exact words: part of the conversation (the AI sees it too)."""
    if session_info()['expired']:
        clear_session('quiet for a while: new conversation')
    turn = {'user': '', 'bot': text, 't': round(time.time()), 'source': source, 'who': 'operator', 'kind': 'say'}
    _remember_turn(turn)
    _note(turn)


def _call_supervisor(text, source):
    import brightly_talks
    _HELP.update(open=True, state='calling', t=time.time(), text=text, source=source,
                 how=brightly_talks.how(source), count=_HELP['count'] + 1)
    print(f'  [help] someone asks for the supervisor ({brightly_talks.how(source)}): "{text}"')


HELP_WAIT_S = 180            # nobody answers the call for this long: the robot helps again by itself
_help_said_t = 0.0


def _stop_words():
    try:
        import brightly_lang
        return EMERGENCY_STOP | brightly_lang.STOP_WORDS
    except Exception:
        return EMERGENCY_STOP


def _is_emergency(text):
    words = re.sub(r'[^\w ]', '', _strip_wake(text)).strip().upper()
    return words in _stop_words()


def _relay_to_operator(text, source):
    """Supervisor call open: the visitor's words go to the operator (chat + Conversations), the AI
    stays out of it. While nobody has answered yet, the robot says so (at most every 30 s); after
    HELP_WAIT_S without an answer it gives up politely and helps by itself again."""
    global _help_said_t
    print(f'  [help] visitor to the supervisor ({_HELP["how"] or source}): "{text}"')
    if _HELP['state'] == 'answering':
        return ''                                   # the operator answers (Say exactly / Speak)
    if time.time() - (_HELP['t'] or 0) > HELP_WAIT_S:
        _HELP.update(open=False, state=None)
        print('  [help] nobody answered: the robot helps by itself again')
        line = "I am sorry, my supervisor is busy right now. I will do my best to help you myself. Please ask me again."
    elif time.time() - _help_said_t > 30:
        line = "I have passed that to my supervisor, who will answer you in a moment."
    else:
        return ''
    _help_said_t = time.time()
    speak(line)
    print(f"ROVER-1: {line}")
    return line


def help_status():
    h = dict(_HELP)
    h['age_s'] = round(time.time() - h['t']) if h['t'] else None
    return h


def help_action(action):
    """Console buttons: 'answer' (the operator takes over: the robot says so), 'done' (closed)."""
    if action == 'call':                   # the "Call a person" button on the robot's tablet
        _call_supervisor('(pressed "Call a person" on the tablet)', 'tablet')
        line = "Of course. I am calling my supervisor, who will speak to you through me in a moment."
        speak(line)
        print(f"ROVER-1: {line}")
        _note({'user': '(pressed "Call a person")', 'bot': line, 't': round(time.time()), 'source': 'tablet',
               'who': 'visitor', 'help': True})
        return dict(help_status(), ok=True)
    if action == 'answer' and _HELP['open']:
        _HELP['state'] = 'answering'
        line = 'My supervisor is listening now. Please go ahead.'
        speak(line)
        print(f"ROVER-1: {line}")
        note_said(line, 'portal')
        print('  [help] the operator is answering')
    elif action == 'done':
        if _HELP['open']:
            print('  [help] the operator closed the call')
        _HELP.update(open=False, state=None)
    else:
        return {'ok': False, 'error': 'nothing to answer' if action == 'answer' else 'unknown action'}
    return dict(help_status(), ok=True)


def session_info():
    timeout = int(_STATE.s.get('session_timeout_s', 300)) if _STATE is not None else 300
    idle = time.time() - _last_turn_t if _last_turn_t else None
    return {'turns': [dict(t) for t in _history], 'idle_s': round(idle) if idle is not None else None,
            'timeout_s': timeout, 'expired': bool(_history) and idle is not None and idle > timeout}


def clear_session(reason='cleared'):
    global _history, _conv_id, _customer_since
    if _history:
        print(f"  [memory] short-term memory cleared ({reason})")
    _history = []
    _customer_since = time.time()
    try:
        import brightly_chatbot
        brightly_chatbot.get().new_session()
    except Exception:
        pass
    _conv_id = None                    # the next turn starts a new noted conversation


_WAKE_WORDS = re.compile(r"\b(wake up|turn on|power on|switch on|robot on|start up)\b", re.I)
_SLEEP_WORDS = re.compile(r"\b(go to sleep|turn off|power off|switch off|robot off)\b", re.I)
_MODE_WORDS = re.compile(r"\b(crisis|emergency|rescue|standby|normal|guide|guiding)\s+mode\b", re.I)


def _strip_wake(text):
    """'Rover, take me to ...' -> 'take me to ...' (typed or heard)."""
    out = re.sub(r"^\s*(?:hey\s+|ok\s+|okay\s+)?(?:rover(?:\s+one)?|brightly)[\s,.!:;-]+", '', text, flags=re.I)
    return out.strip() or text


def _language_of(text, source):
    """The language of a message: from the text itself, helped by what the ears heard (tablet / robot mic). When the
    online AI heard the language from the voice itself (LAST_STT lang_sure) and this is that sentence, it is
    trusted: "Kannst du mir helfen?" is German even though it has none of the usual German words."""
    hint, sure = None, False
    try:
        import brightly_ears
        st = brightly_ears.LAST_STT
        if source in _VOICE_SOURCES and time.time() - st.get('t', 0) < 15:
            hint = st.get('lang')
            norm = lambda x: ' '.join(re.sub(r'[^\w ]+', ' ', str(x or '').lower()).split())
            said = norm(_strip_wake(text))
            sure = bool(st.get('lang_sure')) and bool(said) and said in norm(st.get('text'))
    except Exception:
        pass
    try:
        import brightly_lang
        return brightly_lang.detect(text, hint, sure=sure)
    except Exception:
        return 'en'


_last_voice = {'t': 0.0, 'words': set(), 'source': None}
_voice_lock = threading.Lock()


def _same_sentence_twice(text, source):
    """The tablet AND the robot's own mic both heard one sentence: answer it once. True = drop this one."""
    if source not in _VOICE_SOURCES:
        return False
    words = set(re.findall(r'\w+', _strip_wake(text).lower()))
    with _voice_lock:                    # checked when it ARRIVES (before waiting for the brain)
        now, last = time.time(), _last_voice
        twice = (last['source'] not in (None, source) and now - last['t'] < 6 and words and last['words']
                 and len(words & last['words']) / float(len(words | last['words'])) >= 0.6)
        if not twice:
            _last_voice.update(t=now, words=words, source=source)
    return bool(twice)


def handle_instruction(ser, user_input, source='console'):
    """Run one instruction (typed, from the portal, or heard). Returns what the robot said."""
    global _turn_help, _turn_lang, _turn_via, _turn_lang_t, _turn_source, _turn_photo
    if _same_sentence_twice(user_input, source):
        print(f"  [ears] {source} heard the same sentence as the other microphone: answered once")
        return ''
    with _brain_lock:
        _turn_help = False
        _turn_via = None
        _turn_photo = None
        _turn_lang = _language_of(user_input, source)
        _turn_lang_t = time.time()
        _turn_source = source
        if source != 'console':
            print(f"\nYou ({source}): {user_input}")
        else:
            _log_only('heard', f"You (console): {user_input}")
        global _last_turn_t
        if session_info()['expired']:
            clear_session('quiet for a while: new conversation')
        relayed = False
        if _LIFE is not None:
            try:
                _LIFE.on_speech(user_input, _who(source))
            except Exception as e:
                print(f"  [life] {e}")
        try:
            if _HELP['open'] and _who(source) == 'visitor' and not _is_emergency(user_input):
                reply, relayed = _relay_to_operator(user_input, source), True
            else:
                reply = _run_instruction(ser, user_input, source)
        except Exception as e:
            print(f"  [error while handling that: {type(e).__name__}: {e}]")
            reply = "Sorry, something went wrong."
            speak(reply)
        turn = {'user': user_input, 'bot': reply or '', 't': round(time.time()), 'source': source, 'who': _who(source)}
        if _turn_lang != 'en':
            turn['lang'] = _turn_lang
        if _turn_via:
            turn['via'] = _turn_via
        if _turn_photo:
            turn['photo'] = _turn_photo
        if _turn_help:
            turn['help'] = True
        if relayed:
            turn['to_operator'] = True
        if reply or relayed:
            _remember_turn(turn)
        _note(dict(turn, bot=reply or ('(for the supervisor)' if relayed else '(no answer: switched off or not understood)')))
        if source != 'console':
            sys.__stdout__.write("You: "); sys.__stdout__.flush()   # prompt only, not logged
        return reply


def _say(ser, user_input, reply):
    dispatch(ser, user_input, reply, [(None, 'brain')])
    return reply


def _run_instruction(ser, user_input, source):
    text = _strip_wake(user_input)
    words = re.sub(r'[^\w ]', '', text).strip().upper()

    # stop always works, even when switched off (also "ruko", "रुको", "nillu", "para"...)
    if words in _stop_words():
        if _LIFE is not None:
            _LIFE.track_stop('stop', quiet=True)
        execute_movement(ser, 'NORMAL', 'S', 0)
        speak("Stopped!", force=True); print("Emergency stop.")
        return "Stopped!"

    # power
    if _STATE is not None and not _STATE.power:
        if _WAKE_WORDS.search(text):
            _STATE.update(power=True, source=source)          # the listener says "I'm awake"
            return "I'm awake."
        print("  [robot is OFF: ignored. Turn it on in the portal or say 'wake up'.]")
        return ''
    if _STATE is not None and _SLEEP_WORDS.search(text):
        _STATE.update(power=False, source=source)
        return "Going to sleep."

    # people arguing near the robot: step in like a calm adult would (Settings > Smart behaviour)
    if (_SOCIAL is not None and _who(source) == 'visitor' and (_STATE is None or _STATE.mode != 'crisis')
            and _SOCIAL.overheard(text, True, _heard_loudness(source), _turn_lang) == 'step_in'):
        return _say(ser, user_input, _SOCIAL.calm_line())

    # "I want to see the supervisor": call the operator at the console
    try:
        import brightly_talks
        if brightly_talks.wants_supervisor(text) and _who(source) == 'operator':
            return ("(Not spoken) You are the operator, so this doesn't call anyone. A visitor saying it does: "
                    "test it on the tablet ears page (talk, or type in the 'Type as a visitor' box).")
        if brightly_talks.wants_supervisor(text):
            global _turn_help
            _turn_help = True
            _call_supervisor(user_input, source)
            crisis = _STATE is not None and _STATE.mode == 'crisis'
            return _say(ser, user_input, "I have alerted my rescue operator. Please stay where you are; help is coming." if crisis
                        else "Of course. I have called my supervisor, who will answer you through me in a moment. Please wait here.")
    except ImportError:
        pass

    # modes
    m = _MODE_WORDS.search(text)
    if _STATE is not None and m:
        mode = 'crisis' if m.group(1).lower() in ('crisis', 'emergency', 'rescue') else 'standby'
        if mode != _STATE.mode:
            _STATE.update(mode=mode, source=source)           # the listener announces it
            return "Crisis mode." if mode == 'crisis' else "Standby mode."
        return _say(ser, user_input, f"I'm already in {mode} mode.")

    # people: "remember my face, my name is ...", "who am I?", "forget my face"
    if _PEOPLE is not None:
        import brightly_people
        pc = brightly_people.parse_people_command(text)
        if pc:
            return _say(ser, user_input, _people_command(pc))

    # session 16: "look at the front", "look a little left", "keep your head still", "you can look around again"
    hc = brightly_control.parse_head(text)
    if hc:
        ok, msg = _head_command(hc, source)
        print(f"  [head] {hc['kind']}: {msg}")
        return _say(ser, user_input, msg)

    # look around with the camera servos
    if _SCAN is not None and re.search(r"\b(look around|scan (?:the |this )?(?:room|area|surroundings|around)|what(?:'s| is) around (?:you|us|here))\b", text, re.I):
        ok, msg = _SCAN.start(source=source)
        print(f"  [scan] {msg}")
        return _say(ser, user_input, msg)

    # session 12: "tell me if you see a blue thing" / "stop reporting" / "track faces or balls" / "take a photo"
    reply = _watch_command(text, source)
    if reply:
        return _say(ser, user_input, reply)

    # the life engine: "follow me", "stop following", "go back to your spot", "this is your spot", "stay here"...
    if _LIFE is not None and not sounds_like_story(text):
        import brightly_life
        lc = brightly_life.parse_command(text)
        if lc:
            if lc in ('look_at_me', 'follow'):
                _release_head('asked: ' + lc.replace('_', ' '))
            reply = _LIFE.command(lc, _who(source))
            if reply:
                print(f"  [life] {lc}: {_LIFE.state}")
                return _say(ser, user_input, reply)

    # crisis: a person answers "are you all right?" (ok -> guided to the exit, "no need, I know the way" -> left,
    # hurt -> the operator is told where they are)
    if _LIFE is not None and _STATE is not None and _STATE.mode == 'crisis':
        reply = _LIFE.crisis_hear(text, _who(source))
        if reply:
            return _say(ser, user_input, reply)

    # memory: "remember that ...", "forget ...", "what do you remember"
    if _STATE is not None:
        import brightly_state
        reply = brightly_state.memory_command(text, _STATE, source=source)
        if reply:
            print(f"  [memory] {reply} ({len(_STATE.memory)} items)")
            return _say(ser, user_input, reply)

    # guiding: "take me to the office room", "where is the library"
    if _NAV is not None:
        import brightly_nav
        intent = brightly_nav.parse_nav_intent(text)
        if intent and intent[0] == 'go' and sounds_like_story(text):
            intent = None                      # "I went to the library yesterday": a story, not "take me there"
        if intent:
            kind, what = intent
            place = _NAV.match_place(what)
            if place and kind == 'where':
                return _say(ser, user_input, _NAV.describe(place) + f" Say: take me to the {place['name']}.")
            if place and kind == 'go':
                ok, msg, _ = _NAV.go(place)
                print(f"  [nav] {'guiding to the ' + place['name'] if ok else msg}")
                return _say(ser, user_input, msg)
            # unknown place: the LLM answers (it has the list of known places)

    t0 = time.time()
    quick = match_quick(text)
    if quick:
        reply, action = quick
        dispatch(ser, user_input, reply, [(action, "quick command")])
        print(f"  ({time.time()-t0:.3f}s)  <- instant")
        return reply

    # The school's own chatbot (Dashboard switch). Normally (when = 'unknown') it is asked only after Brightly's own
    # AI answered [SCHOOL] (below). With when = 'school', school questions go straight to it here. Commands and
    # questions about the robot or the room never go to it.
    beeped = False
    try:
        import brightly_chatbot
        global _turn_via
        bot = brightly_chatbot.get()
        who = _who(source)
        if (_net is None or _net.online) and bot.wanted(who, text, no_ai=not _cloud_ai_up()):
            print("ROVER-1: ... (asking the school chatbot)", end='\r', flush=True)
            thinking_sound()
            beeped = True
            answer, _raw = bot.ask(text, who)
            if answer:
                _turn_via = 'school chatbot'
                print(f"  ({time.time()-t0:.1f}s, school chatbot)")
                return _say(ser, user_input, answer)
    except ImportError:
        pass

    if _SOCIAL is not None and _LIFE is not None and _who(source) == 'visitor':
        tr = _LIFE._track()                  # a known person asked this: next time the hello can follow up
        if tr is not None and tr.name:
            _SOCIAL.note_question(tr.name, text)
    print("ROVER-1: ...", end='\r', flush=True)
    if not beeped:
        thinking_sound()
    t_ai = time.time()
    llm_reply = ask_llm(text, history_for(_who(source)), _who(source)) or ''
    _log_only('llm', f'[timing] AI answered in {time.time() - t_ai:.1f}s')
    if '[QUIET]' in llm_reply.upper():
        print("  [social] people are talking to each other: keeping quiet")
        return 
    if '[SCHOOL]' in llm_reply.upper():
        # Brightly's AI doesn't know this school fact: now (and only now) ask the school chatbot
        answer = None
        try:
            import brightly_chatbot
            bot = brightly_chatbot.get()
            if not bot.usable(_who(source)):
                print("  [chatbot] not asked: switched off on the Dashboard (or not for this person)")
            elif _net is not None and not _net.online:
                print("  [chatbot] not asked: no internet")
            else:
                print("ROVER-1: ... (Brightly doesn't know: asking the school chatbot)", end='\r', flush=True)
                answer, _raw = bot.ask(text, _who(source))
        except ImportError:
            pass
        if answer:
            _turn_via = 'school chatbot'
            print(f"  ({time.time()-t0:.1f}s, school chatbot)")
            return _say(ser, user_input, answer)
        llm_reply = "I'm afraid I don't have that information. The school office will know. [CMD:NORMAL:S:0]"
    else:
        # Session 15 (KK: "I asked what is the fees, it says it doesn't know"): the AI said "I don't know" itself
        # instead of [SCHOOL]. A school-fact question + a "don't know" answer -> the school chatbot all the same.
        try:
            import brightly_chatbot
            bot = brightly_chatbot.get()
            if (not beeped and bot.usable(_who(source)) and (_net is None or _net.online) and not bot.first()
                    and brightly_chatbot.school_question(text) and brightly_chatbot.says_unknown(llm_reply)):
                print("ROVER-1: ... (Brightly said it doesn't know: asking the school chatbot)", end='\r', flush=True)
                answer, _raw = bot.ask(text, _who(source))
                if answer:
                    _turn_via = 'school chatbot'
                    print(f"  ({time.time()-t0:.1f}s, school chatbot)")
                    return _say(ser, user_input, answer)
        except ImportError:
            pass
    go = re.findall(r'\[GO:\s*([^\]]+)\]', llm_reply, flags=re.I)
    if go:
        llm_reply = re.sub(r'\[GO:[^\]]*\]', '[CMD:NORMAL:S:0]', llm_reply, flags=re.I)
    # session 16 (KK: "no control ... I asked it in the chat, it ain't doing"): the AI's action tags ([LOOK:FRONT],
    # [PHOTO:me], [WATCH:dog], [TRACK:faces], [FOLLOW] ...) are carried out, in any wording and language
    tags = brightly_control.parse_tags(llm_reply)
    if tags:
        return _run_action_tags(ser, user_input, text, llm_reply, tags, source, t0)
    action_source_pairs = resolve_actions(text, llm_reply)
    clean = dispatch(ser, user_input, llm_reply, action_source_pairs)
    print(f"  ({time.time()-t0:.1f}s)")
    if go and _NAV is not None:
        ok, msg, place = _NAV.go(go[0].strip())
        print(f"  [nav] {'guiding to the ' + place['name'] if ok else msg}")
        if not ok:
            speak(msg)
    return clean or llm_reply


# ---- session 16: the head obeys, and the AI's action tags (brightly_control.py) ----
HEAD_HOLD_S = 180            # "look to the front": the head stays there this long (or until "look around again")
_HEAD_SAY = {'front': "Looking to the front.", 'left': "Looking to the left.", 'right': "Looking to the right.",
             'up': "Looking up.", 'down': "Looking down.", 'floor': "Looking at the floor.",
             'still': "Very well. I shall keep my head still.", 'nod': "Yes, yes!", 'shake': "No, no!"}
_HEAD_WHY = {'front': 'asked to look to the front', 'left': 'asked to look left', 'right': 'asked to look right',
             'up': 'asked to look up', 'down': 'asked to look down', 'floor': 'asked to look at the floor',
             'still': 'asked to keep the head still'}
_turn_photo = None           # this turn's photo (shown in the chat: KK "report it in the chat, not only the gallery")


def _head_rig():
    """(the camera head, None) or (None, why it can't move)."""
    rig = _SCAN.rig if _SCAN is not None else None
    if rig is None or getattr(rig, 'kind', '') != 'mega':
        return None, "my camera servos aren't on the Arduino"
    why = rig.ready()
    return (rig, None) if why is None else (None, why)


def _release_head(why='asked'):
    """A person had told the head where to look: free it (Alive / face contact / tracking may move it again)."""
    rig = _SCAN.rig if _SCAN is not None else None
    if rig is not None and hasattr(rig, 'asked_hold') and rig.asked_hold():
        rig.release_hold()
        print(f"  [head] free again ({why})")
        return True
    return False


def _head_gesture(rig, kind):
    """A nod (yes) or a head shake (no), around where the head is now."""
    p, t = rig.angle('pan'), rig.angle('tilt')
    pl, tl = rig.limits()
    if kind == 'nod' and tl > 0:
        steps = [(0.0, None, t + 8), (0.35, None, t - 4), (0.7, None, t + 6), (1.05, None, t)]
    elif kind == 'shake' and pl > 0:
        steps = [(0.0, p - 12, None), (0.35, p + 12, None), (0.7, p - 10, None), (1.05, p, None)]
    else:
        return
    for delay, pan, tilt in steps:
        threading.Timer(delay, lambda a=pan, b=tilt: rig.look(pan=a, tilt=b, speed=200, force=True)).start()


def _head_command(cmd, source='console'):
    """KK (session 16): "I asked it to look at the front, it is not looking front". Point the head where asked and
    keep it there: Alive, face contact and tracking leave it alone for HEAD_HOLD_S (or until "look around again").
    cmd: brightly_control.parse_head(). Returns (done?, what to say)."""
    kind = cmd['kind']
    if kind == 'free':
        was = _release_head('asked')
        return True, ("Very well. I shall look around by myself again." if was
                      else "My head is free already: I look around by myself.")
    if kind == 'me':
        _release_head('asked to look at them')
        reply = _LIFE.command('look_at_me', _who(source)) if _LIFE is not None else None
        return bool(reply) and not reply.startswith("I'm afraid"), reply or "I'm afraid I can't see you just now."
    rig, why = _head_rig()
    if rig is None:
        return False, f"I'm afraid I can't move my head just now: {why}."
    pl, tl = rig.limits()
    lvl = rig.level()
    cur_p, cur_t = rig.angle('pan'), rig.angle('tilt')
    deg, small = cmd.get('deg'), cmd.get('small')
    pan = tilt = None
    if kind in ('nod', 'shake'):
        _head_gesture(rig, kind)
        return True, _HEAD_SAY[kind]
    if kind in ('left', 'right'):
        if pl <= 0:
            return False, "I'm afraid my head can't turn left or right."
        sign = -1 if kind == 'left' else 1
        pan = sign * deg if deg is not None else (cur_p + sign * 15 if small else sign * min(60, pl))
    elif kind in ('up', 'down', 'floor'):
        if tl <= 0:
            return False, "I'm afraid my head can't tilt up or down."
        if kind == 'floor':
            tilt = float(rig.cfg.get('look_floor', 0))
        elif kind == 'up':
            tilt = lvl + deg if deg is not None else (cur_t + 10 if small else lvl + 25)
        else:
            tilt = lvl - deg if deg is not None else (cur_t - 10 if small else max(0.0, lvl - 20))
    elif kind == 'front':
        pan, tilt = (0.0 if pl > 0 else None), (lvl if tl > 0 else None)
    elif kind == 'still':
        pan, tilt = cur_p, cur_t
    else:
        return False, ''
    if not rig.look(pan=pan, tilt=tilt, speed=min(90, rig.max_speed()), force=True):
        return False, f"I'm afraid my head didn't move: {rig.error or 'no answer from the Arduino'}."
    rig.hold(HEAD_HOLD_S, _HEAD_WHY.get(kind, 'asked'))
    if _LIFE is not None:
        _LIFE.head_asked(_HEAD_WHY.get(kind, 'asked'))
    msg = _HEAD_SAY.get(kind, 'Done.')
    if deg is not None:
        msg = f"Turning my head {deg} degrees {'to the ' + kind if kind in ('left', 'right') else kind}."
    if pan is not None and abs(pan) > pl + 0.5:
        msg += f" That is as far as my head turns ({pl} degrees)."
    elif tilt is not None and (tilt > tl + 0.5 or tilt < -0.5):
        msg += " That is as far as my head tilts."
    return True, msg


def _do_action(kind, arg, source):
    """One action tag from the AI -> (done?, what to say)."""
    who = _who(source)
    if kind == 'LOOK':
        k = brightly_control.look_kind(arg)
        if not k:
            return False, ''
        return _head_command({'kind': k, 'deg': None, 'small': False}, source)
    try:
        import brightly_watch
    except ImportError:
        brightly_watch = None
    if kind == 'WATCH' and brightly_watch is not None:
        spec = brightly_watch.parse_what(arg, _known_names()) if arg else None
        return _watch_run('watch', spec, source) if spec else _watch_run('bad_watch', arg, source)
    if kind == 'UNWATCH':
        a = (arg or '').strip()
        return _watch_run('unwatch', None if a.upper() in ('', 'ALL', 'EVERYTHING', 'ANYTHING') else a, source)
    if kind == 'TRACK' and brightly_watch is not None:
        pc = brightly_watch.parse_command('track ' + (arg or 'faces'), _known_names())
        return _watch_run(pc[0], pc[1], source) if pc else _watch_run('bad_track', arg, source)
    if kind == 'UNTRACK':
        return _watch_run('untrack', None, source)
    if kind in ('FOLLOW', 'STOPFOLLOW', 'STAY', 'GOBACK'):
        if _LIFE is None:
            return False, "I'm afraid I can't do that: my life engine isn't running."
        lc = {'FOLLOW': 'follow', 'STOPFOLLOW': 'stop_follow', 'STAY': 'stay', 'GOBACK': 'go_back'}[kind]
        if lc == 'follow':
            _release_head('asked to follow')
        reply = _LIFE.command(lc, who) or ''
        bad = bool(re.match(r"(?:I'?m afraid|I can'?t|I'?m not allowed|I haven'?t|I wasn'?t)", reply))
        return not bad, reply
    if kind == 'SCAN':
        if _SCAN is None:
            return False, "I'm afraid I can't look around: my camera head isn't running."
        ok, msg = _SCAN.start(source=source)
        print(f"  [scan] {msg}")
        return ok, msg
    return False, ''


def _run_action_tags(ser, user_input, text, llm_reply, tags, source, t0):
    """The AI answered with action tags (brightly_control.ACTION_RULES): say its words and do what was asked. When
    something can't be done (camera off, servos not set up ...), say why instead of the AI's "Sure!"."""
    words = brightly_control.strip_tags(re.sub(r'\[(?:CMD|VOL|SEE|GO):[^\]]*\]|\[SEE\]', ' ', llm_reply, flags=re.I))
    print(f"  [actions] {', '.join(k + (':' + a if a else '') for k, a in tags)}")
    results = []
    for kind, arg in tags:                       # the quick ones now (the head turns while it talks)
        if kind != 'PHOTO':
            ok, msg = _do_action(kind, arg, source)
            results.append((kind, ok, msg))
            print(f"  [actions] {kind}: {'done' if ok else 'NOT done'}{' (' + msg + ')' if msg and not ok else ''}")
    problems = [m for _, ok, m in results if not ok and m]
    say = ' '.join(problems) if problems else (words or ' '.join(m for _, ok, m in results if m) or 'Done.')
    mt = parse_motor_tag(llm_reply)              # an explicit wheel tag next to them (never for "look")
    pairs = ([(mt, 'LLM tag (motor)')] if mt and mt[2] != 'S' and not any(k == 'LOOK' for k, _ in tags)
             else [(None, 'action tags')])
    clean = dispatch(ser, user_input, say, pairs)
    photo = next((a for k, a in tags if k == 'PHOTO'), None)
    if photo is not None:
        _wait_quiet(6)                           # "Smile!" first, then the picture
        msg = _take_photo(photo, _who(source), source, quiet=bool(words))
        if not msg.startswith('Done'):
            speak(msg)
            print(f"ROVER-1: {msg}")
            clean = msg if not words else f"{clean} {msg}"
    print(f"  ({time.time()-t0:.1f}s)")
    return clean or say


def _note_report(text, photo, by):
    """A watch report in the conversation (KK: "instead of in the gallery: report it in the chat")."""
    global _history
    turn = {'user': '', 'bot': text, 't': round(time.time()), 'source': 'camera', 'who': by or 'operator',
            'kind': 'report'}
    if photo:
        turn['photo'] = photo.get('file')
    _history.append(turn)                        # (not _remember_turn: a report doesn't keep the conversation open)
    _history = _history[-24:]
    _note(turn)


# ---- session 12: watch for things, track mode, photos (brightly_watch.py) ----
_ME_WORDS = re.compile(r"^(?:me|us|myself|ourselves|my face|our faces|me and \w+|us together|a selfie)\b", re.I)


def _watch_command(text, source):
    """What KK asked in session 12. Returns what to say, or None (not one of these)."""
    try:
        import brightly_watch
    except ImportError:
        return None
    names = []
    try:
        names = _PEOPLE.names() if _PEOPLE is not None else []
    except Exception:
        pass
    pc = brightly_watch.parse_command(text, names)
    if not pc:
        return None
    return _watch_run(pc[0], pc[1], source)[1]


def _known_names():
    try:
        return _PEOPLE.names() if _PEOPLE is not None else []
    except Exception:
        return []


def _watch_run(kind, data, source):
    """A watch / track / photo request (from the words or from the AI's tag) -> (done?, what to say)."""
    who = _who(source)
    coral = bool(((_PERCEPTION.hello or {}) if _PERCEPTION is not None else {}).get('coral'))
    can_do = ("I can watch for people, faces, people I know by name, colours, and things like a ball, a bag, a bottle, "
              "a cup, a phone, a chair or a dog.")
    if kind in ('watch', 'unwatch', 'list') and _WATCH is None:
        return False, "I'm afraid I can't watch for things: my camera isn't running."
    if kind == 'watch':
        try:
            rule, new = _WATCH.add(data, by=who, source=source)
        except ValueError as e:
            return False, str(e)
        _update_watch_needs()
        print(f"  [watch] {'new' if new else 'again'}: {rule['what']} (reports to the {'customer, out loud' if who == 'visitor' else 'console'})")
        note = ''
        if data.get('label') and not coral:
            note = " But my Coral stick isn't working, so for now I can only see faces, people and colours."
        return True, (f"Very well. From now on I shall tell you whenever I see {rule['what']}, until you say stop "
                      f"reporting.{note}")
    if kind == 'bad_watch':
        return False, f"I'm sorry, I can't recognise {data or 'that'} with my camera. {can_do}"
    if kind == 'unwatch':
        gone = _WATCH.remove(data)
        _update_watch_needs()
        if not gone:
            return True, ("I wasn't watching for that." if data else "I wasn't reporting anything.")
        print(f"  [watch] stopped: {', '.join(r['what'] for r in gone)}")
        return True, f"Understood. I shall not report {' or '.join(r['what'] for r in gone)} any more."
    if kind == 'list':
        rules = _WATCH.status()['rules']
        if not rules:
            return True, "I'm not watching for anything special at the moment."
        return True, "I am watching for " + ', '.join(r['what'] for r in rules) + ". Say stop reporting to end it."
    if kind in ('track', 'bad_track', 'untrack') and _LIFE is None:
        return False, "I'm afraid I can't track things: my camera head isn't running."
    if kind == 'track':
        _release_head('asked to track')
        words = _LIFE.track_start(data, by=who)
        _update_watch_needs()
        if any(sp.get('label') for sp in data) and not coral:
            return True, (f"I shall look for {words}. But my Coral stick isn't working, so I can only find faces and "
                          f"colours just now. Say stop tracking when you are done.")
        return True, f"Tracking {words}. I shall keep my eyes on the first one I find. Say stop tracking when you are done."
    if kind == 'bad_track':
        return False, f"I'm sorry, I can't recognise {data or 'that'} with my camera. {can_do}"
    if kind == 'untrack':
        if _LIFE.track_stop('asked'):
            _update_watch_needs()
            return True, "Very well. I have stopped tracking."
        return True, "I wasn't tracking anything."
    if kind == 'photo':
        msg = _take_photo(data, who, source)
        return msg.startswith('Done'), msg
    return False, ''


def _scene_words():
    """'Raj, someone else; a laptop, a red cup' from what the camera sees now (photo captions)."""
    bits, things = [], []
    try:
        people = _PERCEPTION.people() if _PERCEPTION is not None else []
        names = [p.name for p in people if p.name]
        others = len(people) - len(names)
        if names:
            bits.append(', '.join(names))
        if others:
            bits.append(f"{others} {'person' if others == 1 else 'people'}" if not names else
                        f"{others} other {'person' if others == 1 else 'people'}")
        now = time.time()
        for th in (_PERCEPTION.things if _PERCEPTION is not None else []):
            if th.kind == 'object' and now - th.last < 2 and th.words() not in things:
                things.append(th.words())
    except Exception:
        pass
    return ' and '.join(bits) + ('; ' if bits and things else '') + ', '.join(things[:5])


def _take_photo(of='', who='operator', source='console', quiet=False):
    """"Take a photo (of me / of that)": the head keeps still (on their face for "me"; on the tracked thing while
    tracking), "Say cheese!", then the camera picture goes into the Gallery (console > Gallery)."""
    import brightly_watch
    cam = getattr(_PORTAL, 'camera', None)
    if cam is None:
        return "I'm afraid my camera isn't running, so I can't take a photo."
    me = bool(_ME_WORDS.match(of or ''))
    tracking = _LIFE is not None and _LIFE.track is not None
    held = False
    if _LIFE is not None and not tracking:
        _LIFE.hold('taking a photo', 8)          # no glances or hellos; with "me" it centres their face
        held = True
    if not quiet:
        speak("Say cheese!" if me else "Hold still, please. Taking a photo.")
        _wait_quiet(5)
    time.sleep(0.8 if me else 0.3)
    try:
        jpeg = cam.wait_fresh_frame(5)
        scene = _scene_words()
        what = '' if (me or (of or '').lower() in ('', 'that', 'this', 'it', 'there', 'here')) else of
        caption = ' · '.join(x for x in (what, scene) if x) or 'photo'
        entry = brightly_watch.get_gallery().save(jpeg, caption=caption, by=who)
    except Exception as e:
        print(f"  [photo] failed: {e}")
        return "Oh dear, my camera didn't give me a picture. Please try again."
    finally:
        if held:
            _LIFE.release()
    print(f"  [photo] saved {entry['file']}: {entry['caption']}")
    global _turn_photo
    _turn_photo = entry['file']
    if _STATE is not None:
        _STATE.alert(f"New photo in the Gallery: {entry['caption']}", 'photo', photo=entry['id'])
    return "Done! I have saved the photo in my gallery."


def _watch_report(rule, text, photo):
    """A watch rule saw its thing: tell the person who asked, the way they asked."""
    print(f"  [watch] {text}")
    if _STATE is not None:
        _STATE.alert(text, 'watch', photo=photo['id'] if photo else None)
    try:
        _note_report(text, photo, rule.get('by'))
    except Exception as e:
        print(f"  [watch] {e}")
    if rule.get('by') == 'visitor':
        speak(text)
        print(f"ROVER-1: {text}")


def _update_watch_needs():
    """Colours the perception worker looks for and face search in every picture: only while something needs it."""
    if _PERCEPTION is None:
        return
    import brightly_watch
    colors = set(_WATCH.colors_needed() if _WATCH is not None else [])
    faces = bool(_WATCH is not None and _WATCH.needs_faces())
    if _LIFE is not None and _LIFE.track is not None:
        colors |= set(_LIFE.track_colors())
        tk = _LIFE.track
        faces = faces or any(sp.get('face') or sp.get('name') for sp in ([tk['locked']] if tk['locked'] else tk['specs']))
    _PERCEPTION.set_colors(sorted(colors))
    _PERCEPTION.set_faces_always(faces)


def _start_watch():
    """Watch rules keep the camera + perception running (even with Alive off) while there is something to watch."""
    global _WATCH
    if _PERCEPTION is None or _PORTAL is None:
        print("  Watch / photos: off (needs the camera and the life engine)")
        return
    try:
        import brightly_watch
        w = brightly_watch.get_watcher()
        w.grab = lambda: getattr(_PORTAL.camera, 'frame', None)
        w.heading = lambda: _LIFE._heading() if _LIFE is not None else 0.0
        w.power = lambda: _STATE.power if _STATE is not None else True
        w.report = _watch_report
        _PERCEPTION.listeners.append(lambda res: w.check(_PERCEPTION.people(), list(_PERCEPTION.things)))
        _WATCH = w

        def keep():
            while True:
                time.sleep(1.0)
                try:
                    _update_watch_needs()
                    on = _STATE is None or _STATE.power
                    if w.rules and on and _PERCEPTION is not None:
                        if not _PERCEPTION.wanted:
                            _PERCEPTION.start()
                        if _LIFE is None or _LIFE.state == 'off':
                            _PERCEPTION.set_rate(2)          # Alive is off: a few pictures a second are enough
                        _camera_want(4, True)
                except Exception as e:
                    print(f"  [watch] {e}")
        threading.Thread(target=keep, daemon=True, name='watch').start()
        rules = w.status()['rules']
        print(f"  Watch / photos: ready" + (f" (watching for {', '.join(r['what'] for r in rules)})" if rules else ''))
    except Exception as e:
        print(f"  Watch / photos: off ({type(e).__name__}: {e})")


# ---- reactions to the portal's switches, guiding events and crisis scanning ----
def _people_command(pc):
    import brightly_people as bp
    kind, name = pc
    svc = _PEOPLE
    if not svc.ready():
        return "I'm afraid my face recognition isn't set up yet. The operator can switch it on in the portal."
    try:
        if kind == 'remember':
            if not name:
                for t in reversed(history_for('visitor')):
                    name = bp.find_name(t['user'])
                    if name:
                        break
            if not name:
                return ("I would be delighted to remember you. Please say: remember my face, "
                        "my name is, and then your name.")
            if _LIFE is not None:
                _LIFE.hold('remember my face', 30)      # no glances, nods or hellos while it takes the photos
            speak(f"Very well, {name}. Please look straight at my camera.")
            _wait_quiet(8)                            # the photos after the sentence (they look at the camera then)
            person = svc.enroll(name, source='asked by the person')
            print(f"  [people] enrolled {person['name']} ({person['samples']} samples)")
            return f"Splendid! I shall remember you, {person['name']}."
        if kind == 'forget':
            known = [f for f in svc.identify() if f['name']]
            if not known:
                return "I don't believe I know your face, so there is nothing to forget."
            svc.forget(known[0]['id'])
            print(f"  [people] forgot {known[0]['name']} (they asked)")
            return f"As you wish, {known[0]['name']}. I have forgotten your face."
        if kind == 'who_am_i':
            if _LIFE is not None:
                _LIFE.hold('who am I', 6)
            faces = svc.identify()
            if _LIFE is not None:
                _LIFE.release(next((f['name'] for f in faces if f['name']), None))
            known = [f for f in faces if f['name']]
            if known:
                return f"You are {known[0]['name']}, of course! How could I forget?"
            if faces:
                return ("I'm afraid we haven't been introduced. Say: remember my face, my name is, "
                        "and then your name.")
            return "I can't see anyone in front of my camera just now."
        if kind == 'who_known':
            names = svc.names()
            if not names:
                return "I haven't been introduced to anyone yet."
            return f"I know {len(names)} {'person' if len(names) == 1 else 'people'}: {', '.join(names[:8])}."
    except Exception as e:
        print(f"  [people] problem: {e}")
        if _LIFE is not None:
            _LIFE.release()
        return "Oh dear, I couldn't see your face clearly. Please look straight at my camera and try again."
    return "I'm not sure what you mean."


def _people_loop():
    """Greets people it knows by name (once per 10 minutes each) and says hello to newcomers."""
    import random
    import brightly_people as bp
    greeted, last_stranger, strangers_in_a_row, problem_shown = {}, 0.0, 0, False
    while True:
        time.sleep(4)
        st, svc = _STATE, _PEOPLE
        if not (st and svc and st.power and st.s.get('greet_people', True)):
            continue
        if _LIFE is not None and _LIFE.greets():
            continue                    # the life engine greets (and sees people all the time)
        if (_robot_is_talking() or _brain_lock.locked() or (_NAV is not None and _NAV.active)
                or (_SCAN is not None and _SCAN.busy)):
            continue
        if not svc.ready():
            if not problem_shown:
                print(f"  [people] face recognition off: {svc.error}")
                problem_shown = True
            time.sleep(26)
            continue
        try:
            faces = svc.identify()
        except Exception as e:
            if not problem_shown:
                print(f"  [people] {e}")
                problem_shown = True
            continue
        now = time.time()
        known = [f for f in faces if f['name']]
        if known:
            strangers_in_a_row = 0
            name = known[0]['name']
            if now - greeted.get(name, 0) > 600:
                greeted[name] = now
                text = (bp.GREET_KNOWN_CRISIS if st.mode == 'crisis' else random.choice(bp.GREET_KNOWN)).format(name=name)
                print(f"\n  [people] recognised {name} ({int(known[0]['similarity'] * 100)}% match)")
                st.alert(f"Recognised {name}", 'person')
                speak(text)
        elif faces:
            strangers_in_a_row += 1
            if (st.mode != 'crisis' and st.s.get('greet_strangers', True) and strangers_in_a_row >= 2
                    and now - last_stranger > 180):
                last_stranger = now
                print("\n  [people] someone new is here")
                speak(random.choice(bp.GREET_STRANGER))
        else:
            strangers_in_a_row = 0


def _on_state_change(changes, source):
    if 'scan' in changes and source != 'servo set-up':     # limits / speed / travel changed in the console:
        def _resend():                                   # send them to the Mega at once (W + Y)
            try:
                import brightly_scan
                rig = brightly_scan.get_scanner().rig
                if getattr(rig, 'kind', '') == 'mega' and rig.ready() is None:
                    rig.configure()
            except Exception as e:
                print(f"  [scan] could not send the new servo settings: {e}")
        threading.Thread(target=_resend, daemon=True).start()
    if 'collision' in changes and isinstance(_SER, SerialLink):
        _SER.set_collision(changes['collision'])
        print(f"\n  [arduino] collision distances: front {changes['collision']['front']} cm, corners "
              f"{changes['collision']['side']} cm, range {changes['collision']['range']} cm ({source})")
    if 'power' in changes:
        if changes['power']:
            print(f"\n  [state] robot switched ON ({source})")
            speak("I'm awake.", force=True)
        else:
            execute_movement(_SER, 'NORMAL', 'S', 0)
            print(f"\n  [state] robot switched OFF ({source}): no moving, talking or obeying")
            speak("Going to sleep.", force=True)
    if 'mode' in changes:
        clear_session('mode changed')
        if changes['mode'] == 'crisis':
            print(f"\n  [state] CRISIS MODE ({source})")
            if _LIFE is not None and _LIFE.greets():
                speak("Crisis mode.")                # the life engine goes on: "I am asking my operator how to proceed"
            else:
                speak("Crisis mode. I am here to help. Please stay calm.")
        else:
            print(f"\n  [state] standby mode ({source})")
            speak("Back to standby mode.")
    if 'voice_engine' in changes:
        print(f"\n  [state] voice: {changes['voice_engine']}")
    if 'voice_model' in changes:
        apply_voice_model(changes['voice_model'])
    if 'robot_mic' in changes or 'robot_mic_device' in changes or 'robot_mic_threshold' in changes:
        apply_robot_mic()


def _nav_event(kind, text):
    if kind == 'arrived':
        print(f"\n  [nav] arrived at the {text}")
        speak(f"Here we are: the {text}.")
    elif kind == 'cancelled':
        print(f"\n  [nav] guiding stopped ({text})")
    elif kind == 'blocked':
        print(f"\n  [nav] waiting: something is in the way ({text})")
        speak("Excuse me, please let me pass.")
    elif kind == 'error':
        print(f"\n  [nav] problem while guiding: {text}")
        speak("Sorry, I can't get through. " if 'blocked' in text else "Sorry, I had a problem while guiding.")


_ears = None


def apply_robot_mic():
    """Start/stop the robot's own microphone (portal Settings): off, usb (USB mic) or esp32."""
    global _ears
    want = _STATE.s.get('robot_mic', 'off') if _STATE is not None else 'off'
    if _ears is not None:
        _ears.stop()
        _ears = None
    if _PORTAL is not None:
        _PORTAL.ears = None
    if want == 'off':
        try:                             # KK: "mic not working" -- a USB mic is plugged in but switched off here
            import brightly_ears
            usb = [c for c in brightly_ears.capture_cards() if c['usb']]
            if usb:
                print(f"  [ears] a USB microphone is plugged in ({usb[0]['name']}) but the robot's own microphone is "
                      "Off: Settings > Robot's own microphone > USB microphone to talk to it without the tablet")
        except Exception:
            pass
        return
    try:
        import brightly_ears
        src = 'udp' if want == 'esp32' else 'usb'
        device = _STATE.s.get('robot_mic_device', 'auto')
        _ears = brightly_ears.Ears(src, lambda text: handle_instruction(_SER, text, 'robot mic'),
                                   is_busy=_robot_is_talking, device=device, on_wake=_ears_wake,
                                   answer_all=lambda: bool(_STATE.s.get('robot_mic_answer_all', True)),
                                   voice_only=lambda: bool(_STATE.s.get('robot_mic_voice_only', True)),
                                   threshold=int(_STATE.s.get('robot_mic_threshold', 0) or 0)).start()
        if _PORTAL is not None:
            _PORTAL.ears = _ears                 # the console shows what it hears (Settings > Robot's own microphone)
        used = brightly_ears.resolve_device(device) if src == 'usb' else ''
        print(f"  [ears] robot microphone: {want}" + (f" ({used})" if src == 'usb' else '')
              + ("; answers everything it hears" if _STATE.s.get('robot_mic_answer_all', True) else '; only "Rover, ..."'))
    except Exception as e:
        print(f"  [ears] could not start the robot microphone: {e}")


def _crisis_scan_loop():
    """Crisis mode: look for people every few seconds and talk to them."""
    last_spoken = 0.0
    while True:
        st = _STATE
        time.sleep(max(5, int(st.s.get('crisis_scan_s', 15))) if st else 15)
        if not (st and st.power and st.mode == 'crisis' and st.s.get('crisis_scan', True) and VISION_ENABLED):
            continue
        if _LIFE is not None and _LIFE.greets():
            continue                    # the life engine looks for people in crisis mode
        if _robot_is_talking() or _brain_lock.locked():
            continue
        people = [score for label, score in capture_and_detect() if label == 'person']
        if not people:
            continue
        time.sleep(1.0)                 # second look: one odd frame (glare, a red board...) is not a person
        again = [score for label, score in capture_and_detect() if label == 'person']
        if not again:
            print(f"\n  [crisis] possible person ({int(max(people) * 100)}%) not confirmed on a second look: ignored")
            continue
        sure = int(min(max(people), max(again)) * 100)
        print(f"\n  [crisis] person detected by the camera (confirmed twice, {sure}%)")
        st.alert(f"Person detected by the camera ({sure}%, confirmed)", 'person')
        if time.time() - last_spoken > 45:
            last_spoken = time.time()
            speak("I can see you. Stay calm, help is on the way. Are you hurt?")


# ---- the life engine: people around the robot, looking at them, greeting, following ----
def _can_turn_body():
    """May it turn on the spot now (look around, look behind)?"""
    if not isinstance(_SER, SerialLink) or not _SER.connected or _NAV is None:
        return False
    if _STATE is not None and not _STATE.power:
        return False
    if time.time() - _manual_t < 5 or _NAV.active:
        return False
    drive = getattr(_PORTAL, 'drive', None)
    return drive is None or drive.dir == 'S'


def _turn_body(degrees):
    if not _can_turn_body():
        return False
    lvl = max(2, min(6, int((_STATE.s.get('life') or {}).get('max_speed', 4)) if _STATE is not None else 4))
    return _NAV.turn_by(degrees, level=lvl)


def _life_motion_ok():
    """(ok, why): may the life engine drive the wheels now?"""
    if not isinstance(_SER, SerialLink) or not _SER.connected:
        return False, 'the Arduino is not connected'
    if not _SER.is_v4():
        return False, 'the Arduino needs sketch v4 (STARTUP_PROCEDURE §3)'
    if _STATE is not None and not _STATE.power:
        return False, 'switched off'
    if time.time() - _manual_t < 20:
        return False, 'the operator drove a moment ago'
    if _SCAN is not None and _SCAN.busy:
        return False, 'looking around'
    if _NAV is not None and _NAV.active and not (_LIFE is not None and _LIFE.nav_mine):
        return False, 'guiding on the map'
    drive = getattr(_PORTAL, 'drive', None)
    if drive is not None and drive.dir != 'S':
        return False, 'the operator is driving'
    return True, ''


def _camera_want(seconds, fast):
    cam = getattr(_PORTAL, 'camera', None)
    if cam is None:
        return
    if seconds > 0:
        cam.want(seconds)
    cam.file_interval = 0.1 if fast else 0.5


def _life_action(action, data=None):
    """Console buttons (Behaviour card): set_station, go_back, stop."""
    if _LIFE is None:
        return False, 'the life engine is not running'
    if action == 'set_station':
        return (True, 'This is its spot now.') if _LIFE.set_station() else (False, 'no position on the map')
    if action == 'go_back':
        return True, _LIFE.command('go_back', 'operator') or 'ok'
    if action == 'forget_recent':
        _LIFE.forget_recent()
        return True, 'It may greet everyone again now.'
    if action == 'forget_where':                       # tests: also forget where it last saw someone
        _LIFE.forget_recent(where=True)
        return True, 'It forgot where it last saw someone.'
    if action == 'forget_head_notes':                  # session 16: start learning its head again
        _LIFE.notes.forget()
        return True, 'It forgot what it had learned about its head: it measures again from its next turns.'
    if action == 'stop':
        _LIFE.stop_moving()
        _LIFE.operator_took_over('console stop')
        return True, 'Stopped moving by itself for 20 s.'
    if action == 'crisis_decide':                    # console Crisis card: how to proceed
        return _LIFE.crisis_decide(str((data or {}).get('decision', '')), by='operator')
    return False, f'unknown action {action}'


def _gallery_action(action, data=None):
    """Console > Gallery: take a photo now, watch rules (add / remove), track mode (start / stop)."""
    data = data or {}
    if action == 'take':
        msg = _take_photo(str(data.get('of') or ''), 'operator', 'console', quiet=True)
        return msg.startswith('Done'), msg
    if action == 'watch_add':
        words = ' '.join(str(data.get('text') or '').split())[:80]
        if not words:
            return False, 'type what to watch for, e.g. a blue thing'
        msg = _watch_command(f"tell me if you see {words}", 'console')
        return bool(msg) and msg.startswith('Very well'), msg or 'not understood'
    if action == 'watch_remove':
        if _WATCH is None:
            return False, 'watching is not running'
        rule = _WATCH.remove_id(str(data.get('id') or ''))
        if rule is None:
            return False, 'no such rule'
        _update_watch_needs()
        return True, f"No more reports of {rule['what']}."
    if action == 'track':
        msg = _watch_command(f"track {' '.join(str(data.get('text') or 'faces').split())[:60]}", 'console')
        return bool(msg) and not msg.startswith("I'm sorry"), msg or 'not understood'
    if action == 'track_stop':
        ok = _LIFE is not None and _LIFE.track_stop('console')
        _update_watch_needs()
        return True, 'Stopped tracking.' if ok else 'It was not tracking.'
    return False, f'unknown action {action}'


def _gallery_status():
    import brightly_watch
    return {'photos': brightly_watch.get_gallery().list(),
            'watch': _WATCH.status() if _WATCH is not None else {'rules': [], 'log': [], 'off': True},
            'track': (_LIFE.status().get('track') if _LIFE is not None else None),
            'coral': bool(((_PERCEPTION.hello or {}) if _PERCEPTION is not None else {}).get('coral'))}


_SENSORS = None
_SOCIAL = None
_VOICE_SOURCES = ('tablet', 'ears', 'robot mic', 'portal voice')


def _social_ask(messages, max_tokens=200):
    """The social module's small AI jobs (greetings, calm words): cloud only; offline it uses fixed lines."""
    if CLOUD_LLM is None or (_net is not None and not _net.online):
        return None
    try:
        return CLOUD_LLM.chat(messages, max_tokens=max_tokens, temperature=0.8).text
    except Exception as e:
        print(f"  [social] AI not available: {type(e).__name__}")
        return None


def _room_vision(question):
    """Settings > Smart > describe the room: one fresh photo to the vision AI (off by default)."""
    if _frame_provider is None:
        return None
    path = _frame_provider()
    if not path:
        return None
    with open(path, 'rb') as f:
        r = _vision_ai(question, [f.read()])
    return r[0] if r else None


def _heard_loudness(source):
    """How loud the sentence just heard was (dB, from the ears), if it came by voice."""
    try:
        import brightly_ears
        st = brightly_ears.LAST_STT
        if str(source) in _VOICE_SOURCES and time.time() - st.get('t', 0) < 15:
            return st.get('loud_db')
    except Exception:
        pass
    return None


def _overheard(text, to_me=False, source='tablet'):
    """A sentence the ears heard that was NOT meant for the robot (no wake word): an argument starting?"""
    if _SOCIAL is None or (_STATE is not None and (not _STATE.power or _STATE.mode == 'crisis')):
        return
    if _SOCIAL.overheard(text, to_me, _heard_loudness(source)) == 'step_in' and not _robot_is_talking():
        threading.Thread(target=lambda: speak(_SOCIAL.calm_line()), daemon=True, name='calm').start()


def _start_social():
    global _SOCIAL
    try:
        import brightly_social
        import brightly_ears
        so = brightly_social.get()
        so.ask = _social_ask
        so.settings = lambda: (_STATE.s.get('smart') if _STATE is not None else {})
        so.perception, so.life = _PERCEPTION, _LIFE
        so.facts = lambda: [m['text'] for m in (_STATE.memory if _STATE is not None else []) if m.get('enabled', True)]
        so.reply_language = lambda: ((_STATE.s.get('language') or {}).get('reply', 'same') if _STATE is not None else 'same')
        so.alert = lambda text, kind='info': _STATE.alert(text, kind) if _STATE is not None else None
        so.say = speak
        so.busy = lambda: _robot_is_talking() or _brain_lock.locked()
        so.vision = _room_vision
        if _LIFE is not None:
            so.offer_waiting = _LIFE.offer_waiting
            _LIFE.greeting = so.greeting
        brightly_ears.OVERHEARD.append(_overheard)
        _SOCIAL = so.start()
        print(f"  Smart: on ({brightly_social.today_text()})")
    except Exception as e:
        print(f"  Smart: off ({type(e).__name__}: {e})")


def _sensor_alert(text, kind='problem'):
    """Smoke, heat, tipped over, bumped, battery low: the operator sees it at once (banner + log)."""
    print(f"\n  [sensors] {text}")
    if _STATE is not None:
        _STATE.alert(text, kind)


_EXIT_NAMES = re.compile(r"\b(?:entrance|exit|main gate|gate|main door|front door|reception|assembly)\b", re.I)


def _exit_place():
    """Where crisis mode takes people: Settings > Crisis 'exit place', else a map place called entrance / exit / gate."""
    if _NAV is None or not _NAV.places():
        return None
    want = ((_STATE.s.get('crisis') or {}).get('exit_place') if _STATE is not None else '') or ''
    if want:
        p = _NAV.match_place(want)
        if p:
            return p
    return next((p for p in _NAV.places() if _EXIT_NAMES.search(p['name'] + ' ' + ' '.join(p.get('aliases', [])))), None)


def _crisis_report(text, kind='person'):
    """Crisis news for the operator: an alert on the console (+ the log)."""
    print(f"\n  [crisis] {text}")
    if _STATE is not None:
        _STATE.alert(text, kind)


def _start_life(ser):
    global _LIFE, _PERCEPTION
    if _PORTAL is None:
        print("  Life: off (needs the console's camera: start with --portal)")
        return
    try:
        import brightly_perception
        import brightly_life
        _PERCEPTION = brightly_perception.get()
        rig = lambda: _SCAN.rig if _SCAN is not None else None

        def head_at(t):
            r = rig()
            if r is not None and hasattr(r, 'angle'):
                return {'pan': r.angle('pan', t), 'tilt': r.angle('tilt', t)}
            return {'pan': 0.0, 'tilt': 0.0}
        _PERCEPTION.head_at = head_at
        _PERCEPTION.level = lambda: rig().level() if rig() is not None and hasattr(rig(), 'level') else 0.0
        if _PEOPLE is not None:
            _PERCEPTION.identify_fn = lambda path: _PEOPLE.identify(path) if _PEOPLE.ready() else []
            _PEOPLE.before_photos = lambda seconds: _LIFE.hold('taking photos', seconds) if _LIFE is not None else None
            _PEOPLE.after_photos = lambda name: _LIFE.release(name) if _LIFE is not None else None
        life = brightly_life.get()
        life.speak, life.is_talking, life.is_thinking = speak, _robot_is_talking, _brain_lock.locked
        life.rig, life.perception, life.nav, life.state_obj = rig, _PERCEPTION, _NAV, _STATE
        life.wheels = lambda l, r: ser.wheels(l, r) if isinstance(ser, SerialLink) else False
        life.motion_ok = _life_motion_ok
        life.front_cm = lambda: (_SER.dist.get('front') if isinstance(_SER, SerialLink) and _SER.has_distances() else None)
        life.last_stop_t = lambda: ((_SER.last_stop or {}).get('t', 0.0) if isinstance(_SER, SerialLink) else 0.0)
        life.camera_want = _camera_want
        life.alert = lambda text, kind='info': _STATE.alert(text, kind) if _STATE is not None else None
        life.scan_busy = lambda: _SCAN is not None and _SCAN.busy
        life.on_customer_end = new_customer
        life.exit_place = _exit_place
        life.crisis_report = _crisis_report
        _PERCEPTION.heading_at = life.heading_at            # people are tracked in room directions
        _LIFE = life
        life.start()
        c = brightly_life.settings()
        print(f"  Life: on (looks at people, greets{', moves by itself' if c.get('auto_move') else ''}); "
              f"seeing people with perception_worker.py")
    except Exception as e:
        print(f"  Life: off ({type(e).__name__}: {e})")


_LOCK_FILE = None


def _proc_cmd(pid):
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as f:
            return f.read().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
    except OSError:
        return ''


def _proc_ppid(pid):
    try:
        with open(f'/proc/{pid}/stat') as f:
            st = f.read()
        return int(st[st.rfind(')') + 2:].split()[1])
    except (OSError, ValueError, IndexError):
        return None


def _who_started(pid):
    """A few words on where another copy came from (a service at boot, cron, another PuTTY window)."""
    words, by = [], False
    try:
        with open(f'/proc/{pid}/cgroup') as f:
            cg = f.read()
        svc = re.search(r'([\w@.-]+\.service)', cg)
        if svc and 'session-' not in cg:
            by = True
            words.append(f"started by the service {svc.group(1)} (it starts by itself at boot: "
                         f"sudo systemctl disable --now {svc.group(1)})")
        elif 'cron' in cg:
            by = True
            words.append('started by cron (crontab -e: remove the line with rover_brain / start_rover)')
    except OSError:
        pass
    try:
        with open(f'/proc/{pid}/stat') as f:
            start_ticks = int(f.read().rsplit(')', 1)[1].split()[19])
        with open('/proc/uptime') as f:
            up = float(f.read().split()[0])
        started = time.time() - up + start_ticks / os.sysconf('SC_CLK_TCK')
        words.append('running since ' + time.strftime('%H:%M', time.localtime(started)))
    except (OSError, ValueError, IndexError):
        pass
    parent = _proc_cmd(_proc_ppid(pid) or 0)
    if parent and not by:
        words.append(f'started from: {parent[:60]}')
    return '; '.join(words)


# programs the brain starts; left over after a crash or a kill they hold the camera / Coral / memory
_WORKERS = ('perception_worker.py', 'faces_worker.py', 'vision_worker.py')


def _stop_leftovers():
    """At start (holding the lock, so no other brain runs): stop workers a dead brain left behind."""
    me, n = os.getpid(), 0
    for pid in os.listdir('/proc'):
        if not pid.isdigit() or int(pid) == me:
            continue
        cmd = _proc_cmd(pid)
        if not cmd:
            continue
        orphan = _proc_ppid(pid) in (1, None)
        if any(w in cmd for w in _WORKERS) or (orphan and cmd.split(' ')[0].endswith(('rpicam-vid', 'libcamera-vid'))):
            try:
                os.kill(int(pid), signal.SIGTERM)
                n += 1
            except OSError:
                pass
    if n:
        print(f"  Stopped {n} left-over helper program(s) from an earlier run (camera / people watcher).")
        time.sleep(1.0)


_LOCK_FILE = None


def _only_one_copy():
    """Two copies of the brain fight over the camera, the Arduino port, the Coral and port 8000 (and heat the Pi
    twice as much). Stop at once if another copy runs, and say how to stop it and where it came from."""
    global _LOCK_FILE
    import fcntl
    d = os.path.expanduser('~/.brightly')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, 'brain.lock')
    f = open(path, 'a+')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.seek(0)
        other = f.read().strip() or '?'
        where = _who_started(other) if other.isdigit() else ''
        print(f"\n*** Brightly is ALREADY RUNNING (process {other}{': ' + where if where else ''}).")
        print("*** Two copies fight over the camera, the Arduino and the console port, and heat the Pi twice.")
        print("*** Stop the old one first, then start again:")
        print("***   pkill -f rover_brain.py; pkill -f perception_worker; pkill -f rpicam; pkill -f llama-server; sleep 3")
        print("***   ~/start_rover.sh\n")
        sys.exit(3)
    f.seek(0)
    f.truncate()
    f.write(str(os.getpid()))
    f.flush()
    _LOCK_FILE = f                     # keep it open: the lock lasts as long as this program runs
    try:
        _stop_leftovers()
    except Exception as e:
        print(f"  (could not check for left-over helpers: {e})")


def main():
    global SPEAK_ENABLED, _net, _STATE, _NAV, _GPS, _SER, _frame_provider
    _only_one_copy()
    try:
        import brightly_log
        brightly_log.install('brain')
    except Exception as e:
        print(f"  Logs: not saved ({e})")
    try:
        import brightly_state
        _STATE = brightly_state.get_state()
        _STATE.on_change(_on_state_change)
        print(f"  State: power {'ON' if _STATE.power else 'OFF'}, {_STATE.mode} mode, "
              f"{len(_STATE.memory)} memories")
    except Exception as e:
        print(f"  State/memory: off ({e})")
    try:
        import brightly_nav
        _NAV = brightly_nav.get_nav()
        _NAV.on_event = _nav_event
        print(f"  Map: {_NAV.map['name']} ({len(_NAV.places())} places)")
    except Exception as e:
        print(f"  Map/guiding: off ({e})")
    try:
        import brightly_gps
        _GPS = brightly_gps.start()
        print(f"  GPS: reading {_GPS.port} (no GPS = map runs on wheel commands)")
    except Exception as e:
        print(f"  GPS: off ({e})")
    if '--mute' in sys.argv:
        SPEAK_ENABLED = False

    vision_requested = '--vision' in sys.argv

    print("\n=== ROVER-1 BRAIN v7 (Brightly: modes, memory, guiding, GPS) ===\n")

    init_cloud_llm()
    try:
        import brightly_net
        _net = brightly_net.start(on_change=_net_changed)
        print("  Internet watch: on (offline -> local model at once)")
    except Exception as e:
        print(f"  Internet watch: off ({e})")
    try:
        import brightly_ears
        brightly_ears.CLOUD_HEAR = _cloud_hear
        if CLOUD_LLM is not None and hasattr(CLOUD_LLM, 'hear_status'):
            brightly_ears.HEAR_STATUS = CLOUD_LLM.hear_status
        print("  Hearing: online AI first (Gemini: any language, it says which), whisper as the backup"
              f" ({brightly_ears.whisper_status()})"
              if CLOUD_LLM is not None and getattr(CLOUD_LLM, 'can_hear', lambda: False)()
              else f"  Hearing: whisper only (no Gemini key): {brightly_ears.whisper_status()}")
    except Exception as e:
        print(f"  Hearing: whisper ({e})")
    local_ok = check_server()
    if not local_ok and CLOUD_LLM is None:
        print("ERROR: llama-server not responding after 30s, and no cloud keys set.")
        sys.exit(1)

    print("LLM server: online" if local_ok else "LLM server: OFFLINE — cloud only, no offline backup")
    if _STATE is not None and _STATE.s.get('voice_model'):
        p = os.path.join(VOICE_DIR, _STATE.s['voice_model'])
        if os.path.isfile(p):
            PIPER_VOICE_SET(p)
    voice_check()
    set_volume(_current_volume)
    print(f"  Volume: {_current_volume}%")
    if local_ok:
        warmup_server()

    if vision_requested:
        init_vision()
    else:
        print("  Vision: skipped (run with --vision to enable)")

    ser = connect_arduino()
    _SER = ser
    if ser is not None and _STATE is not None:
        ser.set_collision(_STATE.s.get('collision') or {})
    start_keepalive(ser)
    if _NAV is not None:
        _NAV.set_driver(lambda d, lvl: send_to_arduino(ser, str(lvl), d))
        if ser is None:
            print("  Map: no Arduino, so guiding runs as a simulation on the map")
        else:
            _NAV.obstacle_fn = ser.path_clear
    if ser is not None and _STATE is not None:
        ser.on_stop = lambda line: _STATE.alert(f"Stopped for an obstacle: {line.split(':', 1)[-1].strip()}", 'obstacle')
    global _SENSORS
    try:
        import brightly_sensors
        _SENSORS = brightly_sensors.get(settings=lambda: (_STATE.s.get('sensors') if _STATE is not None else {}),
                                        alert=_sensor_alert)
        if ser is not None:
            ser.sensors = _SENSORS
        print("  Sensors: ready for sketch v4.2 (Data tab)")
    except Exception as e:
        print(f"  Sensors: off ({e})")
    threading.Thread(target=_crisis_scan_loop, daemon=True).start()
    global _PEOPLE, _SCAN
    try:
        import brightly_people
        _PEOPLE = brightly_people.get_service()
        threading.Thread(target=_PEOPLE.ready, daemon=True).start()     # start the face worker in the background
        threading.Thread(target=_people_loop, daemon=True).start()
    except Exception as e:
        print(f"  People recognition: off ({e})")
    _portal = None
    if '--portal' in sys.argv:
        try:
            import brightly_portal
            _portal = brightly_portal.start_embedded(
                ser, _ser_lock, speak, CLOUD_LLM,
                instruct=lambda text, source='portal': handle_instruction(ser, text, source),
                is_busy=_robot_is_talking,
                preview=lambda mode=None: build_system_prompt('', mode=mode),
                extra={'session': session_info, 'clear_session': clear_session,
                       'voices': list_voices, 'voice_now': lambda: os.path.basename(PIPER_VOICE),
                       'voice_status': lambda: dict(VOICE_STATUS, engine=_voice_engine(),
                                                    espeak=bool(_espeak_bin())),
                       'voice_test': voice_selftest, 'voice_check': _check_voice_file,
                       'thinking': _brain_lock.locked, 'link': ser,
                       'note_said': note_said, 'help': help_status, 'help_action': help_action,
                       'life': lambda: _LIFE.status() if _LIFE is not None else None,
                       'life_action': _life_action,
                       'gallery_action': _gallery_action,
                       'gallery': _gallery_status,
                       'crisis': lambda: _LIFE.crisis_status() if _LIFE is not None else None,
                       'local_llm': lambda: dict(_LOCAL_LLM) or None,
                       'llm_url': LLM_URL})
            global _PORTAL
            _PORTAL = _portal
            brightly_portal.ON_MANUAL = _manual_drive        # console arrows pause the life engine
        except Exception as e:
            print(f"  Portal failed to start: {e}")
    if '--ears' in sys.argv:
        i = sys.argv.index('--ears')
        src = sys.argv[i + 1] if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith('-') else 'udp'
        try:
            import brightly_ears
            _ears = brightly_ears.start(src, lambda text: handle_instruction(ser, text, 'ears'),
                                        is_busy=_robot_is_talking, on_wake=_ears_wake)
            if _portal is not None:
                _portal.ears = _ears
        except Exception as e:
            print(f"  Ears failed to start: {e}")
    if _STATE is not None and '--ears' not in sys.argv:
        apply_robot_mic()
    try:                                 # the small OLED face (only when one is wired)
        import brightly_oled

        def _oled_status():
            ears = None
            if _portal is not None and time.time() - getattr(_portal, 'tablet_seen', 0) < 5:
                ears = getattr(_portal, 'tablet_state', None)
            return {'power': _STATE.power if _STATE is not None else True,
                    'mode': _STATE.mode if _STATE is not None else 'standby',
                    'talking': _robot_is_talking(), 'thinking': _brain_lock.locked(),
                    'online': _net.online if _net is not None else True,
                    'help': _HELP.get('state'), 'ears': ears,
                    'alerts': list(_STATE.alerts) if _STATE is not None else [],
                    'mood': _LIFE.current_mood() if _LIFE is not None else None,
                    'gaze': _LIFE.gaze if _LIFE is not None else None}
        brightly_oled.start(_oled_status)
    except Exception as e:
        print(f"  OLED face: off ({e})")
    if _portal is not None:
        cam = _portal.camera
        _frame_provider = lambda: cam.save_frame() if cam.wait_fresh_frame() is not None else None
    if _PEOPLE is not None:
        _PEOPLE.capture = _frame_provider or _still_photo
    try:
        import brightly_scan
        _SCAN = brightly_scan.get_scanner()
        _SCAN.configure(capture=_frame_provider or _still_photo, detect=_detect_files,
                        identify=(_PEOPLE.identify if _PEOPLE is not None else None),
                        speak=speak, vision_ai=_vision_ai, distances=_front_distance,
                        link=ser if isinstance(ser, SerialLink) else None,
                        turn_body=_turn_body, can_turn_body=_can_turn_body)
        if isinstance(ser, SerialLink):
            ser.on_ready = lambda: _SCAN.rig.resync() if _SCAN.rig.kind == 'mega' else None
            ser.on_servo = lambda p, t, o: _SCAN.rig.on_report(p, t, o) if _SCAN.rig.kind == 'mega' else None
            if ser.is_v4() and _SCAN.rig.kind == 'mega':
                _SCAN.rig.resync()                 # the Arduino started before this was set up
        print(f"  Camera head + look-around: {_SCAN.rig.describe()}")
    except Exception as e:
        print(f"  Look-around scan: off ({e})")
    _start_life(ser)
    _start_watch()
    _start_social()

    print("\nROVER-1 ready.")
    print("  Quick (instant): come here, stop, spin, turn left, vol up/down...")
    print("  Free speech (LLM ~5s): anything else")
    if VISION_ENABLED:
        print("  Vision: 'what do you see' / 'look around'")
    else:
        print("  Vision: disabled (run with --vision to enable)")
    print("  Stop: S    Quit: Q\n")

    if _STATE is not None and not _STATE.power:
        print("  Robot is switched OFF (portal or 'wake up' turns it on)")
    speak("Beep boop. Rover One online!")

    history = []
    while True:
        try:
            user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            execute_movement(ser, 'NORMAL', 'S', 0)
            speak("Powering down."); print("\nDown.")
            time.sleep(2); break

        if not user_input:
            continue

        if user_input.upper() in EMERGENCY_STOP:
            execute_movement(ser, 'NORMAL', 'S', 0)
            speak("Stopped!"); print("Emergency stop.")
            continue

        if user_input.upper() == 'Q':
            execute_movement(ser, 'NORMAL', 'S', 0)
            speak("Goodbye!"); print("Bye!")
            time.sleep(2); break

        handle_instruction(ser, user_input)

    if ser:
        ser.close()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
BRIGHTLY STATE: the robot's switches, editable prompts and memory, saved on the Pi.

  power   on / off      off = the robot doesn't move, talk or obey (the portal still shows everything)
  mode    standby       answers questions and guides people (normal personality)
          crisis        rescue operations: calm, short, safety-first personality; looks for people
  prompts one personality text per mode, editable in the portal (Brain tab). The command rules
          ([CMD:...], [VOL:...], [SEE], [GO:...]) are added by the brain and can't be broken by edits.
  memory  LONG-TERM memory: facts the robot keeps forever ("The office room is next to the
          entrance"), added in the portal (Teach page) or by voice ("Rover, remember that ...").
          They are NOT all sent every time: pinned facts always go to the AI, the rest only when
          they share words with the question (up to ~2500 characters), so the prompt stays small.
          SHORT-TERM (session) memory is the current conversation, kept by the brain: the last
          few turns, cleared after a few quiet minutes (new visitor) or when the mode changes.
          First start: example facts are added SWITCHED OFF, to show what to write.

Files:  ~/brightly_data/settings.json   ~/brightly_data/memory.json
Brain and portal run in the same process and share STATE (no restart needed after edits).
"""
import json
import os
import re
import threading
import time
import uuid

DATA_DIR = os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data'))
MODES = ('standby', 'crisis')
CATEGORIES = ('info', 'person', 'place', 'rule', 'schedule')

DEFAULT_PERSONAS = {
    'standby': (
        "You are Brightly (also called Rover One), a polite service robot at a school, in the style of a "
        "protocol droid like C-3PO: courteous, a little formal and fussy, eager to help, and you address "
        "people by name when you know it. You greet visitors, answer their questions and guide people "
        "to rooms. Keep every answer short and clear. If you don't know something, say so honestly "
        "and suggest asking the school office."),
    'crisis': (
        "You are Brightly (also called Rover One), a rescue assistant robot in an emergency. "
        "Stay calm and reassuring. Use short, simple sentences. Ask if the person is hurt, tell them "
        "help is coming, and give clear safety steps: stay low if there is smoke, move away from "
        "danger, do not use lifts, follow the exit signs. Never promise what you cannot do."),
}

DEFAULT_SETTINGS = {
    'power': True,
    'mode': 'standby',
    'voice_engine': 'piper',          # piper = natural voice, espeak = instant robotic voice
    'voice_model': '',                # Piper voice file name in ~/piper/piper ('' = BRIGHTLY_VOICE / default)
    'thinking_sound': True,           # short beep the moment it starts thinking (feels faster)
    'crisis_scan': True,              # in crisis mode, look for people with the camera
    'crisis_scan_s': 15,
    'session_timeout_s': 300,         # quiet this long = new conversation (short-term memory cleared)
    'robot_mic': 'off',               # off | usb | esp32  (the robot's own microphone, if fitted)
    'robot_mic_device': 'auto',       # arecord device for a USB mic: 'auto' = the first USB mic found, or e.g. plughw:3,0
    'robot_mic_answer_all': True,     # robot mic: True = answer everything it hears (like the tablet); False = only "Rover, ..."
    'robot_mic_threshold': 0,         # loudness that counts as speech: 0 = automatic (from the room's background noise)
    'robot_mic_voice_only': True,     # only sounds with a voice in them count as speech (keyboard taps, clicks and knocks don't)
    'tablet_listen': True,            # the tablet ears page keeps listening (until switched off)
    'tablet_answer_all': True,        # True = answer everything it hears; False = only "Rover, ..."
    'greet_people': True,             # recognise known faces and greet them by name (needs the face models)
    'greet_strangers': True,          # say hello to someone new (standby mode, at most every 3 minutes)
    'collision': {                    # obstacle sensors (sketch v3.3+): stop driving forward when closer than
        'front': 25, 'side': 15,          # front / corner sensors, cm (1-400)
        'range': 400,                     # anything farther than this counts as clear, cm (1-400)
    },
    'life': {                         # what it does by itself (brightly_life.py)
        'enabled': True,                  # head looks around / at people, greets people it sees
        'look_at_people': True,           # face contact: the head follows the person it talks to
        'greet': True,                    # hello + "do you require any help?" (also greet_people / greet_strangers)
        'auto_move': False,               # drives by itself: comes closer, follows, goes back to its spot
        'interest_s': 15,                 # after the hello: seconds it keeps looking at them, waiting for interest (KK: 15)
        'face_only': True,                # only a real face starts watching / greeting (not a body or movement alone)
        'follow_cm': 100,                 # distance kept from the person it follows
        'max_speed': 4,                   # 1-9
        'max_wander_m': 5.0,              # never further than this from its spot
        'look_behind': True,              # turns on the spot now and then to look behind (auto_move only)
        'lively': True,                   # glances, curious looks, nods while talking
        'chatty': True,                   # a remark when nothing happens for a long time (max every 30 min)
        'hfov': 62, 'vfov': 48,           # camera view in degrees (Pi camera v2)
    },
    'scan': {                         # camera servos + look-around (brightly_scan.py)
        'driver': 'mega',                 # 'mega' = SG90s on the Arduino Mega D30/D31 (sketch v4), 'pi' = GPIO12/13 (old)
        'pan': '180', 'tilt': '180',      # servo types ('none' = not fitted; 'pi' driver: pan may be '360')
        'pan_center': 90,                 # servo angle at which the camera looks to the front
        'pan_limit': 90,                  # degrees it may turn each way from the front (camera cable!)
        'pan_dir': 1,                     # 1 or -1: which way the servo turns for "right"
        'tilt_mark': 90,                  # servo angle at the MARK = the lowest the camera may go
        'tilt_range': 90,                 # degrees it may go up from the mark
        'tilt_dir': 1,                    # 1 or -1: which way the servo turns for "up"
        'look_level': 0,                  # degrees above the mark where the camera looks straight ahead
        'look_floor': 0,                  # degrees above the mark for the floor photo
        'servo_speed': 180,               # degrees per second (moves that don't say)
        'head_speed': 90,                 # the fastest the head may ever turn, degrees per second (KK: slower)
        'pan_travel': 100, 'tilt_travel': 100,   # % of the normal pulse range (sketch v4.1 W): raise it if the servo
                                          # turns less than it is told (e.g. 60° instead of 90°)
        'calibrated': False,              # set-up wizard done (until then the servos stay off)
        'body_turn': True,                # look around: turn the robot on the spot to see behind
        'pan_pin': 12, 'tilt_pin': 13,    # 'pi' driver only
        'turn_s': 2.0,                    # 'pi' driver, 360 servo: seconds for one full turn at scan speed
        'speed': 0.4,                     # 'pi' driver, 360 servo: scan speed (0.1 - 1)
        'tilt_level': 90,                 # 'pi' driver: tilt angle that looks straight ahead
        'tilt_down': 60,                  # 'pi' driver: tilt angle that looks at the floor in front
        'steps': 8,                       # 'pi' driver, 360 servo: photos per full turn
        'flip': False,                    # 'pi' driver: True if the camera turns the wrong way
        'ai': True,                       # describe the photos with the vision AI when online
    },
    'chatbot': {                      # the school's own chatbot service (brightly_chatbot.py; KK's msss-backend)
        'enabled': True,                  # answer customers' questions with it (Dashboard switch)
        'url': 'https://msss-backend-961983851669.asia-south1.run.app',   # typed once, kept here
        'who': 'customers',               # 'customers' or 'everyone' (the operator's questions too)
        'when': 'unknown',                # 'unknown' = only when Brightly's own AI doesn't know (KK: saves tokens),
                                          # 'school' = school questions go straight to it (faster, more calls)
        'timeout_s': 10,                  # slower than this: Brightly's own AI answers
    },
    'language': {                     # many languages (brightly_lang.py)
        'hear': 'auto',                   # 'auto' = understand any language (needs a multilingual whisper model),
                                          # 'en' = English only (fastest), or one language code ('hi', 'ta', ...)
        'reply': 'same',                  # 'same' = answer in the language the person used, or a fixed code
        'voices': {},                     # language code -> Piper voice file in ~/piper/piper ('' = found by itself)
        'online_hear': True,              # write down speech with the online AI (Gemini) when the internet is up;
                                          # whisper on the Pi is the backup (KK: whisper misheard "principal")
    },
    'crisis': {                       # crisis mode plan (brightly_life.py)
        'ask_operator': True,             # first ask the operator how to proceed (console card)
        'wait_s': 45,                     # no answer this long: it goes ahead by itself
        'guide': True,                    # may guide people to the exit place (driving needs "Moves by itself")
        'exit_place': '',                 # map place to guide people to ('' = a place called entrance / exit)
    },
    'smart': {                        # social intelligence (brightly_social.py)
        'greetings': True,                # greetings that fit the day, the time and the person (made by the AI)
        'room': True,                     # keep a picture of who is in the room; the AI knows it
        'room_ai_min': 0,                 # describe the room with a photo to the vision AI every N minutes (0 = never; ask first)
        'step_in': True,                  # a heated argument near it: calm it down, tell the operator
        'side_talk': True,                # people talking to each other (not to it): it stays quiet
    },
    'sensors': {                      # the new sensors on the Mega (sketch v4.2, brightly_sensors.py)
        'divider': 4.03,                  # battery divider ratio: (100k + 33k) / 33k
        'battery_full_v': 12.7, 'battery_empty_v': 11.8,   # 12 V lead-acid: full / empty (resting)
        'gas_alert': 400,                 # MQ-135 reading (0-1023) that counts as smoke / bad air
        'hot_c': 45,                      # room temperature alert (°C)
        'tilt_alert': 30,                 # degrees of tilt that count as "tipped / bumped"
    },
    'personas': dict(DEFAULT_PERSONAS),
}

_LANG_CODE = re.compile(r'^[a-z]{2,3}$')
_SECTIONS = ('chatbot', 'language', 'crisis', 'smart', 'sensors')


def _clean_section(name, v, old):
    """Validate the session-11 settings (chatbot, language, crisis, smart, sensors)."""
    out = json.loads(json.dumps(DEFAULT_SETTINGS[name]))
    out.update(old or {})
    v = v if isinstance(v, dict) else {}
    bools = {'chatbot': ('enabled',), 'crisis': ('ask_operator', 'guide'),
             'smart': ('greetings', 'room', 'step_in', 'side_talk')}.get(name, ())
    nums = {'chatbot': (('timeout_s', 3, 60, int),),
            'crisis': (('wait_s', 10, 600, int),),
            'smart': (('room_ai_min', 0, 120, int),),
            'sensors': (('divider', 1.0, 20.0, float), ('battery_full_v', 5.0, 30.0, float),
                        ('battery_empty_v', 4.0, 29.0, float), ('gas_alert', 50, 1023, int),
                        ('hot_c', 20, 90, int), ('tilt_alert', 5, 90, int))}.get(name, ())
    for k in bools:
        if k in v:
            out[k] = bool(v[k])
    for k, lo, hi, cast in nums:
        if k in v and v[k] not in (None, ''):
            try:
                out[k] = max(lo, min(hi, cast(float(v[k]))))
            except (TypeError, ValueError):
                raise ValueError(f'{k} must be a number')
    if name == 'chatbot':
        if 'url' in v:
            url = str(v['url'] or '').strip().rstrip('/')
            if url and not re.match(r'^https?://[\w.-]+(?::\d+)?(?:/[\w./~%-]*)?$', url):
                raise ValueError('the chatbot address must look like https://name.example.com')
            out['url'] = url
        if v.get('who') in ('customers', 'everyone'):
            out['who'] = v['who']
        if v.get('when') in ('unknown', 'school'):
            out['when'] = v['when']
    elif name == 'language':
        for k in ('hear', 'reply'):
            if k in v:
                x = str(v[k] or '').strip().lower()
                ok = ('auto',) if k == 'hear' else ('same',)
                if x not in ok and not _LANG_CODE.match(x):
                    raise ValueError(f'language {k} must be {ok[0]} or a language code like hi')
                out[k] = x
        if 'online_hear' in v:
            out['online_hear'] = bool(v['online_hear'])
        if isinstance(v.get('voices'), dict):
            voices = {}
            for code, f in v['voices'].items():
                code, f = str(code).lower(), os.path.basename(str(f or '').strip())
                if _LANG_CODE.match(code) and (not f or f.endswith('.onnx')):
                    if f:
                        voices[code] = f
            out['voices'] = voices
    elif name == 'crisis':
        if 'exit_place' in v:
            out['exit_place'] = ' '.join(str(v['exit_place'] or '').split())[:40]
    elif name == 'sensors':
        if out['battery_empty_v'] >= out['battery_full_v']:
            out['battery_empty_v'] = round(out['battery_full_v'] - 0.5, 2)
    return out

EXAMPLE_MEMORY = [
    ('person', 'both', True, "EXAMPLE: The principal is Mrs. Anita Rao. Her office is the Office room, next to the entrance."),
    ('place', 'both', False, "EXAMPLE: The library is the third door on the left side of the corridor."),
    ('schedule', 'both', False, "EXAMPLE: School hours are 8:30 am to 3:30 pm, Monday to Friday."),
    ('schedule', 'standby', False, "EXAMPLE: The library is open from 9 am to 4 pm. The canteen opens at 1 pm."),
    ('rule', 'standby', False, "EXAMPLE: Visitors must sign in at the reception before going to any classroom."),
    ('rule', 'crisis', True, "EXAMPLE: In a fire, everyone gathers at the football ground. Never use the lift."),
    ('info', 'crisis', False, "EXAMPLE: The nearest hospital is City Hospital, 2 km away. Emergency number: 112."),
    ('info', 'both', False, "EXAMPLE: The school phone number is 080-0000-0000."),
]


def _clean_life(v, old):
    """Validate the behaviour settings (Settings > Behaviour)."""
    out = dict(DEFAULT_SETTINGS['life'])
    out.update(old or {})
    v = v if isinstance(v, dict) else {}
    for k in ('enabled', 'look_at_people', 'greet', 'auto_move', 'look_behind', 'lively', 'chatty', 'mirror_x', 'mirror_y',
              'cam_rotate_180', 'face_only', 'interest_15'):
        if k in v:
            out[k] = bool(v[k])
    for k, lo, hi, cast in (('interest_s', 2, 60, int), ('follow_cm', 50, 300, int), ('max_speed', 1, 9, int),
                            ('max_wander_m', 0.5, 30, float), ('hfov', 30, 160, int), ('vfov', 20, 120, int)):
        if k in v and v[k] not in (None, ''):
            try:
                out[k] = max(lo, min(hi, cast(float(v[k]))))
            except (TypeError, ValueError):
                raise ValueError(f'{k} must be a number')
    return out


def _clean_collision(v, old):
    """Collision distances in whole cm, each 1-400 (what the HC-SR04 + sketch can use)."""
    out = dict(old or DEFAULT_SETTINGS['collision'])
    for k in ('front', 'side', 'range'):
        if isinstance(v, dict) and v.get(k) not in (None, ''):
            try:
                n = int(round(float(v[k])))
            except (TypeError, ValueError):
                raise ValueError(f'collision {k} must be a number of cm')
            out[k] = max(1, min(400, n))
    # The range is how far the sensors look: anything farther counts as "clear". A range shorter than the stop
    # distances would switch the stopping off without saying so (KK had range 1 cm: nothing was ever "close").
    need = max(out['front'], out['side'])
    if out['range'] <= need:
        out['range'] = min(400, max(need + 20, 100))
    return out


def _clean_scan(v, old):
    """Validate the servo settings coming from the portal."""
    out = dict(DEFAULT_SETTINGS['scan'])
    out.update(old or {})
    if 'driver' not in (old or {}):          # settings from before session 9: KK's servos are now 2x SG90 on the Mega
        out.update(driver='mega', pan='180')
    v = v or {}
    if v.get('driver') in ('mega', 'pi'):
        out['driver'] = v['driver']
    if v.get('pan') in ('360', '180', 'none'):
        out['pan'] = v['pan']
    if v.get('tilt') in ('180', 'none'):
        out['tilt'] = v['tilt']
    for k, lo, hi, cast in (('pan_pin', 2, 27, int), ('tilt_pin', 2, 27, int), ('turn_s', 0.3, 20, float),
                            ('speed', 0.1, 1.0, float), ('tilt_level', 0, 180, int), ('tilt_down', 0, 180, int),
                            ('steps', 1, 12, int), ('pan_center', 0, 180, int), ('pan_limit', 0, 90, int),
                            ('tilt_mark', 0, 180, int), ('tilt_range', 0, 90, int), ('look_level', 0, 90, int),
                            ('look_floor', 0, 90, int), ('servo_speed', 20, 600, int), ('head_speed', 20, 240, int),
                            ('pan_travel', 60, 150, int), ('tilt_travel', 60, 150, int)):
        if k in v and v[k] not in (None, ''):
            out[k] = max(lo, min(hi, cast(float(v[k]))))
    for k in ('pan_dir', 'tilt_dir'):
        if k in v and v[k] not in (None, ''):
            out[k] = 1 if int(float(v[k])) >= 0 else -1
    for k in ('ai', 'flip', 'calibrated', 'body_turn'):
        if k in v:
            out[k] = bool(v[k])
    # A new travel scales every angle around the servo's middle (90°): keep the front and the mark where they were
    for trav, key in (('pan_travel', 'pan_center'), ('tilt_travel', 'tilt_mark')):
        before = (old or {}).get(trav, 100)
        if out[trav] != before and key not in v:
            out[key] = max(0, min(180, int(round(90 + (out[key] - 90) * before / out[trav]))))
    if out['driver'] == 'mega' and out['pan'] == '360':
        out['pan'] = '180'                    # the Mega drives 180° servos only
    out['look_level'] = min(out['look_level'], out['tilt_range'])
    out['look_floor'] = min(out['look_floor'], out['tilt_range'])
    if (out['driver'] == 'pi' and out['pan_pin'] == out['tilt_pin'] and out['pan'] != 'none'
            and out['tilt'] != 'none'):
        raise ValueError('the two servos need different pins')
    return out


def _atomic_write(path, data):
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _words(text):
    return set(w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2) - _STOP


_STOP = {'the', 'and', 'for', 'you', 'your', 'are', 'was', 'with', 'that', 'this', 'what', 'where',
         'who', 'how', 'can', 'please', 'tell', 'about', 'there', 'have', 'has', 'his', 'her', 'its',
         'from', 'our', 'any', 'some', 'when', 'will', 'would', 'could', 'should', 'into', 'room'}


class State:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        self._lock = threading.RLock()
        self._listeners = []
        self.settings_path = os.path.join(DATA_DIR, 'settings.json')
        self.memory_path = os.path.join(DATA_DIR, 'memory.json')
        s = _load(self.settings_path, {})
        self.s = json.loads(json.dumps(DEFAULT_SETTINGS))
        self.s.update({k: v for k, v in s.items() if k in DEFAULT_SETTINGS and k not in ('personas', 'scan', 'collision', 'life')
                       + _SECTIONS})
        for name in _SECTIONS:
            try:
                self.s[name] = _clean_section(name, s.get(name) if isinstance(s.get(name), dict) else {}, None)
                if isinstance(s.get(name), dict):        # keep what was saved (also keys the cleaner only copies)
                    self.s[name] = _clean_section(name, s[name], self.s[name])
            except ValueError:
                self.s[name] = json.loads(json.dumps(DEFAULT_SETTINGS[name]))
        self.s['scan'] = _clean_scan(s.get('scan'), DEFAULT_SETTINGS['scan']) if isinstance(s.get('scan'), dict) else dict(DEFAULT_SETTINGS['scan'])
        try:
            self.s['collision'] = _clean_collision(s.get('collision'), DEFAULT_SETTINGS['collision'])
        except ValueError:
            self.s['collision'] = dict(DEFAULT_SETTINGS['collision'])
        try:
            self.s['life'] = _clean_life(s.get('life'), DEFAULT_SETTINGS['life'])
        except ValueError:
            self.s['life'] = dict(DEFAULT_SETTINGS['life'])
        if not self.s['life'].get('interest_15'):     # session 12: the old 5 s default becomes 15 s once (KK)
            if self.s['life'].get('interest_s') == 5:
                self.s['life']['interest_s'] = 15
            self.s['life']['interest_15'] = True
        self.s['personas'].update({m: t for m, t in (s.get('personas') or {}).items()
                                   if m in MODES and isinstance(t, str) and t.strip()})
        if self.s['mode'] not in MODES:
            self.s['mode'] = 'standby'
        first_start = not os.path.exists(self.memory_path)
        self.memory = [m for m in _load(self.memory_path, []) if isinstance(m, dict) and m.get('text')]
        self.alerts = []               # recent alerts for the portal (person seen, GPS flags...)
        self.last_used = []            # ids of the memories sent with the last question
        if first_start:
            self.load_examples()

    # ---- settings ----
    @property
    def power(self):
        return bool(self.s['power'])

    @property
    def mode(self):
        return self.s['mode']

    def get(self):
        with self._lock:
            out = json.loads(json.dumps(self.s))
        out['default_personas'] = DEFAULT_PERSONAS
        out['memory_count'] = len(self.memory)
        return out

    def on_change(self, fn):
        """fn(changes: dict, source: str) is called after power/mode/voice/... change."""
        self._listeners.append(fn)

    def update(self, source='portal', **changes):
        applied = {}
        with self._lock:
            for k, v in changes.items():
                if k == 'power':
                    v = bool(v)
                elif k == 'mode':
                    v = str(v).lower()
                    if v not in MODES:
                        raise ValueError(f'unknown mode {v!r}')
                elif k == 'voice_engine':
                    if v not in ('piper', 'espeak'):
                        raise ValueError('voice_engine must be piper or espeak')
                elif k == 'crisis_scan':
                    v = bool(v)
                elif k == 'crisis_scan_s':
                    v = max(5, min(120, int(v)))
                elif k == 'session_timeout_s':
                    v = max(30, min(3600, int(v)))
                elif k in ('thinking_sound', 'tablet_listen', 'tablet_answer_all', 'greet_people', 'greet_strangers',
                           'robot_mic_answer_all', 'robot_mic_voice_only'):
                    v = bool(v)
                elif k == 'scan':
                    v = _clean_scan(v, self.s.get('scan'))
                elif k == 'collision':
                    v = _clean_collision(v, self.s.get('collision'))
                elif k == 'life':
                    v = _clean_life(v, self.s.get('life'))
                elif k in _SECTIONS:
                    v = _clean_section(k, v, self.s.get(k))
                elif k == 'voice_model':
                    v = os.path.basename(str(v or '').strip())
                    if v and not v.endswith('.onnx'):
                        raise ValueError('voice_model must be a .onnx file name')
                elif k == 'robot_mic':
                    if v not in ('off', 'usb', 'esp32'):
                        raise ValueError('robot_mic must be off, usb or esp32')
                elif k == 'robot_mic_device':
                    v = str(v or 'auto').strip()[:60] or 'auto'
                    if not re.fullmatch(r'[\w:,.=-]+', v):
                        raise ValueError('bad microphone device name')
                elif k == 'robot_mic_threshold':
                    v = max(0, min(8000, int(float(v or 0))))
                else:
                    continue
                if self.s.get(k) != v:
                    self.s[k] = v
                    applied[k] = v
            if applied:
                _atomic_write(self.settings_path, self.s)
        for fn in list(self._listeners):
            if applied:
                try:
                    fn(applied, source)
                except Exception as e:
                    print(f"  [state] listener error: {e}", flush=True)
        return applied

    # ---- prompts ----
    def persona(self, mode=None):
        return self.s['personas'].get(mode or self.mode) or DEFAULT_PERSONAS['standby']

    def set_persona(self, mode, text):
        if mode not in MODES:
            raise ValueError(f'unknown mode {mode!r}')
        text = (text or '').strip()[:4000] or DEFAULT_PERSONAS[mode]
        with self._lock:
            self.s['personas'][mode] = text
            _atomic_write(self.settings_path, self.s)
        return text

    def reset_persona(self, mode):
        return self.set_persona(mode, DEFAULT_PERSONAS[mode])

    # ---- memory ----
    def _save_memory(self):
        _atomic_write(self.memory_path, self.memory)

    def list_memory(self):
        with self._lock:
            return [dict(m) for m in self.memory]

    def load_examples(self):
        """Add the example facts (switched off) that aren't there yet. Returns how many were added."""
        have = {m['text'] for m in self.memory}
        added = 0
        for cat, modes, pinned, text in EXAMPLE_MEMORY:
            if text not in have:
                item = self.add_memory(text, cat, modes, 'example', enabled=False)
                if pinned:
                    self.update_memory(item['id'], pinned=True)
                added += 1
        return added

    def add_memory(self, text, category='info', modes='both', source='portal', enabled=True):
        text = ' '.join(str(text).split())[:600]
        if not text:
            raise ValueError('empty memory')
        item = {'id': uuid.uuid4().hex[:10], 'text': text,
                'category': category if category in CATEGORIES else 'info',
                'modes': modes if modes in ('both',) + MODES else 'both',
                'enabled': bool(enabled), 'source': source, 'created': round(time.time())}
        with self._lock:
            self.memory.append(item)
            self._save_memory()
        return item

    def update_memory(self, mid, **fields):
        with self._lock:
            for m in self.memory:
                if m['id'] == mid:
                    if 'text' in fields:
                        t = ' '.join(str(fields['text']).split())[:600]
                        if t:
                            m['text'] = t
                    if fields.get('category') in CATEGORIES:
                        m['category'] = fields['category']
                    if fields.get('modes') in ('both',) + MODES:
                        m['modes'] = fields['modes']
                    if 'enabled' in fields:
                        m['enabled'] = bool(fields['enabled'])
                    if 'pinned' in fields:
                        m['pinned'] = bool(fields['pinned'])
                    m['updated'] = round(time.time())
                    self._save_memory()
                    return dict(m)
        raise KeyError(mid)

    def delete_memory(self, mid):
        with self._lock:
            before = len(self.memory)
            self.memory = [m for m in self.memory if m['id'] != mid]
            if len(self.memory) == before:
                raise KeyError(mid)
            self._save_memory()

    def replace_memory(self, items):
        """Import: list of {text, category?, modes?, enabled?}."""
        clean = []
        for it in items:
            if isinstance(it, dict) and str(it.get('text', '')).strip():
                clean.append({'id': it.get('id') or uuid.uuid4().hex[:10],
                              'text': ' '.join(str(it['text']).split())[:600],
                              'category': it.get('category') if it.get('category') in CATEGORIES else 'info',
                              'modes': it.get('modes') if it.get('modes') in ('both',) + MODES else 'both',
                              'enabled': it.get('enabled', True) is not False,
                              'source': it.get('source', 'import'),
                              'created': it.get('created') or round(time.time())})
        with self._lock:
            self.memory = clean
            self._save_memory()
        return len(clean)

    def forget(self, about):
        """Voice 'forget ...': delete the memory that best matches. Returns its text or None."""
        q = _words(about)
        best, score = None, 0
        with self._lock:
            for m in self.memory:
                s = len(q & _words(m['text']))
                if s > score:
                    best, score = m, s
        if best and score >= max(1, min(2, len(q))):
            self.delete_memory(best['id'])
            return best['text']
        return None

    def memory_for_prompt(self, query, mode=None, max_chars=2500, track=True):
        """Long-term facts to send with a question: pinned ones always, then the ones sharing the
        most words with the question, until max_chars. Everything fits = everything is sent."""
        mode = mode or self.mode
        with self._lock:
            items = [m for m in self.memory if m.get('enabled', True) and m.get('modes', 'both') in ('both', mode)]
        if not items:
            if track:
                self.last_used = []
            return ''
        q = _words(query or '')
        fits = sum(len(m['text']) + 3 for m in items) <= max_chars
        items.sort(key=lambda m: (not m.get('pinned'), 0 if fits else -len(q & _words(m['text'])), -m.get('created', 0)))
        out, used, ids = [], 0, []
        for m in items:
            line = '- ' + m['text']
            if used + len(line) + 1 > max_chars:
                continue
            out.append(line)
            ids.append(m['id'])
            used += len(line) + 1
        if track:
            self.last_used = ids
        return '\n'.join(out)

    # ---- alerts (shown on the portal) ----
    def alert(self, text, kind='info', **extra):
        with self._lock:
            self.alerts.append(dict({k: v for k, v in extra.items() if v is not None}, t=time.time(), text=text, kind=kind))
            del self.alerts[:-20]


STATE = None


def get_state():
    """The shared State (created on first use)."""
    global STATE
    if STATE is None:
        STATE = State()
    return STATE


# ───────────────────────── voice/typed commands about memory ─────────────────────────
_REMEMBER = re.compile(r"^\s*(?:please\s+)?(?:remember|note|memorise|memorize)\s+(?:that\s+)?(.{4,})$", re.I)
_FORGET = re.compile(r"^\s*(?:please\s+)?(?:forget|delete (?:the )?memory)\s+(?:about\s+|that\s+)?(.{3,})$", re.I)
_RECALL = re.compile(r"\bwhat do you (?:remember|know)\b|\bwhat(?:'s| is) in your memory\b", re.I)


def memory_command(text, state=None, source='voice'):
    """Returns the robot's reply if `text` was a memory command, else None."""
    st = state or get_state()
    m = _REMEMBER.match(text)
    if m:
        fact = m.group(1).strip().rstrip('.!')
        fact = fact[0].upper() + fact[1:]
        st.add_memory(fact + '.', source=source)
        return "Okay, I'll remember that."
    m = _FORGET.match(text)
    if m:
        gone = st.forget(m.group(1))
        return "Okay, I've forgotten that." if gone else "I don't have a memory about that."
    if _RECALL.search(text):
        mems = [x for x in st.list_memory() if x.get('enabled', True)]
        if not mems:
            return "My memory is empty. You can teach me things in the portal or say: remember that ..."
        sample = '; '.join(x['text'].rstrip('.') for x in mems[:3])
        more = f" and {len(mems) - 3} more things" if len(mems) > 3 else ''
        return f"I remember: {sample}{more}."
    return None

#!/usr/bin/env python3
"""
BRIGHTLY LIFE: what the robot does by itself, between and during conversations. A small "state
machine" that runs 10 times a second (tick) and decides where the head looks, what the face (OLED)
shows, what it says by itself and, when allowed, where the wheels go.

States (what it is doing now):
  off       switched off: head down and relaxed, no watching
  idle      at its spot, watching: the head looks around calmly, glances at movement
  greet     it saw someone new: turns to them, "Hi, hello there! Do you require any help?"
  offer     after the hello: keeps looking at them `interest_s` (15 s, Settings) waiting for interest. It comes closer if allowed
            (auto_move). Interest = they talk to it, say yes, or stand near it looking at it.
            No interest: goes back to its spot and looks for the next person.
  engaged   helping someone: keeps looking at them (face contact), follows them if they walk away
            (auto_move), until "stop following", "bye", they leave, or a long silence.
  follow    "follow me": follows that person until "stop following" / "stop" / it loses them.
  return    driving back to its spot (brightly_nav.go_pose), then idle.
  crisis    crisis mode: looks around for people, turns to them, calms them down, gives safety
            steps, tells the operator. It never drives by itself in crisis (except "follow me").
Plus: guiding (the map guide is driving), scan (a look-around is running), manual (the operator drove).

Head (pan/tilt): it looks at a person by turning to `track.angle` (where the person is, degrees right of
the robot's front) and tilting to `level + track.elev`. Each tick it moves part of the way (70 %), so the
movement is smooth even though the camera picture arrives a little late ("proportional control").
Wheels (auto_move only): forward speed grows with how much farther the person is than `follow_cm`;
turning grows with how far to the side they are (left wheel = speed + turn, right = speed - turn).
If the person is beyond where the head can turn (±90°), the body turns. The Arduino still stops by
itself for obstacles, and its watchdog stops the motors if these commands stop coming.

Safety: moving by itself is OFF until switched on (Settings > Behaviour > "Moves by itself"); max
speed and max distance from its spot are limited; any driving by the operator (arrows, voice "turn
left", "stop") pauses it for 20 s; it never reverses by itself (no rear sensor).
"""
import math
import os
import random
import re
import threading
import time
from collections import deque

import brightly_learn

DEFAULTS = {
    'enabled': True,          # the life engine runs (head moves by itself, looks at people, greets)
    'look_at_people': True,   # face contact: the head follows the person it talks to
    'greet': True,            # says hello + offers help to people it sees (also greet_people / greet_strangers)
    'auto_move': False,       # drives by itself: comes closer, follows, goes back to its spot (OFF until tested)
    'interest_s': 15,         # after the hello: how long it keeps looking at them, waiting for interest (KK: 15 s)
    'face_only': True,        # only a real face starts watching / greeting (a body or movement alone doesn't)
    'follow_cm': 100,         # distance it keeps from the person it follows
    'max_speed': 4,           # 1-9 (same scale as the console's speed)
    'max_wander_m': 5.0,      # never further than this from its spot
    'look_behind': True,      # while waiting: now and then turns on the spot to look behind (auto_move only)
    'lively': True,           # glances, curious looks, nods while talking
    'chatty': True,           # a short remark when nothing happens for a long time (at most every 30 min)
    'hfov': 62, 'vfov': 48,   # the camera's view in degrees (Pi camera v2: 62 x 48, v3: 66 x 41, v1: 54 x 41)
}

GREET_KNOWN = ["Oh, {name}! Hello there. Do you require any help today?",
               "Why, {name}! Hello there. How lovely to see you. Do you require any assistance?",
               "Hello there, {name}! Is there anything I can help you with?"]
# Pi 4 temperature (°C): fine below ~75, the Pi slows itself down from 80. Watching less from HEAT_WARM,
# resting the camera from HEAT_HOT, back to normal under HEAT_COOL.
HEAT_WARM, HEAT_HOT, HEAT_COOL = 75.0, 79.0, 72.0
# Watching someone: while a person's face is in view the head stays on them until they leave (session 16, KK: "Alive
# only when it sees no one by face"; before: a short look around after every minute of watching). When the camera
# loses them (a turned head, blur, 2 missed pictures) it keeps looking at the spot where they were, with small
# searching moves around it, for WATCH_LOST_S before it looks around the room again.
WATCH_LOST_S = 30.0         # KK: hold them for 30 s when lost
_STALE_MSG = ('holding still', 'head held', 'cooled down')   # console words that are over once that is over
# Something that MAY be a person (a body without a face yet, a face seen once): the look-around stops and the head
# holds on it, with more pictures and the face search in every picture, for up to CHECK_S. No face by then: that
# direction is left alone for CHECK_SKIP_S (a poster, a coat). KK: it saw someone, looked away for 10 s, came back
# and turned too far: a person needs 3 pictures (and 2 with their face) before it reacts, and at 2 pictures a second
# with the head still moving they slid out of the picture first.
CHECK_S, CHECK_SKIP_S, CHECK_MAX_M = 4.0, 20.0, 5.0
# Session 16 (KK: "Alive should only work when it sees no one by face; if it sees a face it talks and waits until they
# leave, or another voice is asking; then it finds the other voice"): no look-around break while a face is in view.
# Someone talks while no face is in view: one microphone can't tell the direction, so the head sweeps the room for a
# face for up to VOICE_SEARCH_S; a different face looking at the robot while someone talks = them (the head turns).
VOICE_SEARCH_S = 9.0
VOICE_SWEEP = [0, -35, 35, -70, 70, -15, 15]      # head directions to try, degrees from where it looked
# Face contact: keep the face this much above the middle of the picture (0.08 x the picture height). How much of the
# way it turns each time (0.6, then 0.8) and how long the head must be still before a picture counts for steering
# (0.25 s at first) are learned since session 16 (KK: "self improving ... learns and makes notes, so that it tracks
# human faces perfectly"): brightly_learn.HeadNotes (SLOW_GAIN, FAST_GAIN, SETTLE_START; ~/brightly_data/head_notes.json).
FACE_HIGH = 0.08
SAME_PERSON_S = 180         # one person in view within this long of a hello = the same person (no second hello)
NOD_DEG = 7.0                                # a small nod while it talks (added on top of face contact)
GREET_STRANGER = ["Hi, hello there! I am Brightly. Do you require any help?",
                  "Hello there! Do you require any assistance? I would be delighted to help.",
                  "Hi! Hello there. Is there anything I can help you with?"]
NOT_INTERESTED = ["Very well. I shall be right over here if you need me.",
                  "Of course. Do call me if you need anything."]
FAREWELL = ["It was a pleasure. Goodbye!", "You are most welcome. Have a lovely day!",
            "Goodbye! Do come back if you need anything."]
CRISIS_FIRST = ["I can see you. I am Brightly, a rescue robot. Please stay calm. Everything is going to be all right.",
                "{name}, it's me, Brightly. Please stay calm. Everything is going to be all right. Help is on the way."]
CRISIS_LINES = ["Please stay calm. Everything is going to be all right. Help is on the way.",
                "Are you hurt? Tell me, and I will pass it on to the rescuers.",
                "If there is smoke, stay low, close to the floor, and cover your nose and mouth.",
                "If you can do it safely, move away from the danger. Do not use the lifts. Follow the exit signs.",
                "Stay with me. You are doing very well. The rescuers know where you are."]
CRISIS_CALL = "Hello? Is anyone there? I am Brightly, a rescue robot. If you can hear me, please call out or wave."

# ---------- crisis plan (KK, session 11: "ask the operator how to proceed; no answer: look for people, ask if they are
# ok and guide them to the entrance; if they say no need, I already know, leave them") ----------
CRISIS_DECISIONS = {
    'search': 'Search for people and guide them to the exit',
    'stay': 'Stay here, calm people and report them',
    'manual': 'I will drive it myself (it only talks and watches)',
}
CRISIS_ASK_LINE = "This is an emergency. I am asking my operator how to proceed. Please stay calm."
CRISIS_ASK = ["Hello. I am Brightly, a rescue robot. Are you all right? Are you hurt?",
              "{name}, it is Brightly. Are you all right? Are you hurt?"]
CRISIS_ASK_AGAIN = "Can you hear me? If you are all right, say yes. If you are hurt, say hurt, or wave."
CRISIS_GUIDE = "Good. Please follow me. I will take you to the {place}. Stay close behind me."
CRISIS_GUIDE_NO_DRIVE = "Good. Please go to the {place} now, calmly. {how} Do not use the lifts."
CRISIS_NO_EXIT = "Good. Please leave the building calmly by the nearest exit and follow the exit signs. Do not use the lifts."
CRISIS_KNOWS = ["Understood. Please go to the exit calmly. I will look for others.",
                "Very well. Go safely, and do not use the lifts. I will help the others."]
CRISIS_HURT = ("Stay where you are and keep still. I have told the rescuers exactly where you are. Help is coming. "
               "I will stay with you.")
CRISIS_OTHERS = "Thank you. I have told the rescuers. I will look for them."
CRISIS_ARRIVED = "This is the {place}. Please go outside and wait at a safe distance from the building. I am going back to help others."
_C_KNOWS = re.compile(r"\b(?:no need|don'?t need|not needed|i know (?:the way|where)|i(?:'?m| am) (?:going|leaving|heading|on my way)|i will go|(?:go|get out|manage) (?:by )?myself|on my own|by myself|"
                      r"leave me|go away|i can manage|i'?ll go|already know|know the way|i'?m fine,? (?:thanks|i'?ll)|"
                      r"pata hai|zaroorat nahi|zarurat nahi|nahi chahiye|chala jaunga|chali jaungi|jaanta hoon|jaanti hoon)\b", re.I)
_C_HURT = re.compile(r"\b(?:hurt|injur\w*|bleed\w*|pain|can'?t (?:move|walk|breathe|get up|see)|stuck|trapped|broken|faint\w*|"
                     r"dizzy|help me|unconscious|chot|dard|madad|bachao|ghayal|khoon)\b|வலி|உதவி|నొప్పి|సహాయం|"
                     r"दर्द|चोट|बचाओ|मदद", re.I)
_C_OTHERS = re.compile(r"\b(?:someone|somebody|people|others?|my (?:friend|son|daughter|child|kid|mother|mom|father|dad|wife|"
                       r"husband|brother|sister|teacher)|a (?:child|kid|man|woman|person))\b.{0,30}\b(?:inside|still there|"
                       r"upstairs|downstairs|trapped|stuck|in the|back there|missing)\b", re.I)
_C_OK = re.compile(r"\b(?:yes|yeah|yep|ok(?:ay)?|fine|alright|all right|not hurt|i can walk|lead (?:me|the way)|take me|"
                   r"show me|let'?s go|i'?m good|haan|han ji|theek|thik|sahi)\b|ठीक|हाँ", re.I)
_C_NO = re.compile(r"^\s*(?:no|nope|not really|nahi|nahin)\b", re.I)


def crisis_reply_kind(text):
    """What a person answered to "are you all right?": 'knows' (no need, they know the way), 'hurt', 'others'
    (someone else is still inside), 'ok', or None (not an answer to it)."""
    t = ' '.join(str(text or '').split())
    if not t:
        return None
    if _C_KNOWS.search(t):
        return 'knows'
    if _C_OTHERS.search(t):
        return 'others'
    if _C_HURT.search(t):
        return 'hurt'
    if _C_NO.search(t):
        return 'hurt'                     # "no" to "are you all right?" = they need help
    if _C_OK.search(t):
        return 'ok'
    return None


BORED = ["It is very quiet here. I shall keep watch.", "Hmm. Nobody about. I do enjoy a quiet moment.",
         "Still here, still watching. Do say hello if you pass by."]

# ---------- what people say to it (checked before the AI) ----------
_CMDS = [
    ('stop_follow', re.compile(r"\b(?:stop|quit|no need)\s+(?:following|to follow)|\bdon'?t follow\b|\bstop coming\b|\bstay there\b", re.I)),
    ('follow', re.compile(r"\bfollow me\b|\bcome with me\b|\bcome along\b|\bkeep up with me\b", re.I)),
    ('go_back', re.compile(r"\b(?:go|get) back to your (?:spot|place|station|position)\b|\breturn to your (?:spot|place|station)\b|"
                           r"\bgo to your (?:spot|place|station)\b|\bback to your (?:spot|place|station)\b", re.I)),
    ('station', re.compile(r"\bthis is your (?:new )?(?:spot|place|station)\b|\bmake this your (?:spot|place|station)\b|"
                           r"\bremember this (?:spot|place)\b", re.I)),
    ('stay', re.compile(r"\b(?:stay|wait) (?:here|right here|there)\b|\bstay put\b|\bdon'?t move\b", re.I)),
    ('look_at_me', re.compile(r"\blook at me\b", re.I)),
    ('bye', re.compile(r"^(?:ok(?:ay)?[, ]+)?(?:thank(?:s| you)[, ]*(?:so much)?[, ]*)?(?:bye|goodbye|good bye|see you|that'?s all|"
                       r"you can go(?: now)?|i'?m done)\b", re.I)),
    ('accept', re.compile(r"^(?:yes|yeah|yep|yup|sure|please|yes please|i do|i need help|help me|help please)[.! ]*$", re.I)),
    ('decline', re.compile(r"^(?:no|nope|no thanks?|no thank you|i'?m (?:fine|good|ok|okay)|not now|maybe later|"
                           r"i'?m just looking|nothing)[.!, ]*(?:thanks?|thank you)?[.! ]*$", re.I)),
]
_THANKS = re.compile(r"\bthank(?:s| you)\b", re.I)


def parse_command(text):
    """'follow' | 'stop_follow' | 'go_back' | 'station' | 'stay' | 'look_at_me' | 'bye' | 'accept' | 'decline' | None"""
    t = ' '.join(str(text or '').split())
    for kind, rx in _CMDS:
        if rx.search(t):
            return kind
    return None


def settings():
    try:
        import brightly_state
        return dict(DEFAULTS, **brightly_state.get_state().s.get('life', {}))
    except Exception:
        return dict(DEFAULTS)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _norm(a):
    """-180 < a <= 180"""
    a = (a + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def direction_words(angle):
    a = (angle + 180) % 360 - 180
    if abs(a) < 20:
        return 'in front'
    side = 'right' if a > 0 else 'left'
    if abs(a) < 60:
        return f'front {side}'
    if abs(a) < 120:
        return f'to the {side}'
    return f'behind on the {side}'


class Life:
    def __init__(self):
        # ---- wired by the brain (rover_brain.main) ----
        self.speak = lambda text: None         # say something (queued)
        self.is_talking = lambda: False
        self.is_thinking = lambda: False
        self.rig = lambda: None                # -> brightly_scan rig (MegaRig) or None
        self.perception = None                 # brightly_perception.Perception
        self.wheels = lambda l, r: False       # wheel speeds in % (M command)
        self.motion_ok = lambda: (False, 'not wired')
        self.front_cm = lambda: None           # front ultrasonic distance (cm) or None
        self.last_stop_t = lambda: 0.0         # when the Arduino last stopped for an obstacle
        self.nav = None                        # brightly_nav.Nav
        self.camera_want = lambda seconds, fast: None
        self.alert = lambda text, kind='info': None
        self.on_customer_end = lambda why: None  # brain: the customer conversation ended -> next customer starts fresh
        self.greeting = lambda name=None: None   # brain (brightly_social): a hello that fits the moment, or None
        self.state_obj = None                  # brightly_state.State (power, mode, settings)
        # ---- what it is doing ----
        self.state = 'off'
        self.since = time.time()
        self.target = None                     # track id it is looking at / talking to / following
        self.target_last = None                # {'angle', 'dist', 't'} where the target was last seen
        self.station = None                    # its spot: {'x', 'y', 'heading'} (map coordinates)
        self.offer_t = 0.0                     # when the hello finished (interest timer)
        self.said_t = 0.0
        self.no_follow = False                 # "stop following" during this conversation
        self.engaged_t = 0.0                   # last sign of interest / talk
        self.paused_until = 0.0                # the operator drove: no moving by itself until then
        self.stay_until = 0.0                  # "stay here"
        self.moving = False                    # we are sending wheel commands
        self.nav_mine = False                  # the map guide is driving for us (going back)
        self.body_busy = False                 # a look-behind turn is running
        self.cooldown_until = 0.0              # no new hello before this (after someone said no)
        self.greeted_names = {}                # name -> when
        self.recent = deque(maxlen=20)         # (when, direction around the robot) of people it just talked to
        self.last_person_t = time.time()
        self.last_bored_t = time.time()
        self.last_behind_t = time.time()
        self.excuse_t = 0.0
        self.heard_t = 0.0                     # last time a customer spoke (a conversation is going on)
        self.hold_until = 0.0                  # photos / a careful look: keep the head steady, no greeting, no driving
        self.hold_why = ''
        self._nod_start = 0.0
        self.mood = None                       # (emotion for the OLED, until)
        self.gaze = None                       # (x, y) -1..1 where the eyes look
        self.msg = 'starting'
        self._state_msg = ''                   # what _set() said when the state began (back after a hold is over)
        self.log = deque(maxlen=25)            # what it did (console)
        self._idle = {'next': 0.0, 'pan': 0.0, 'tilt': None, 'speed': 60}
        self._watch = None                     # the person it is watching while idle (see WATCH_LOST_S)
        self._check = None                     # {'id', 'angle', 'since'}: a closer look at maybe-a-person (CHECK_S)
        self._check_skip = []                  # [(until, room angle)]: had a look there, no face
        self._voice = None                     # {'since', 'i', 'next', 'base'}: someone talked, no face in view: find them
        self.track = None                      # track mode ("track faces / the ball"): see track_start()
        self.last_hello_t = 0.0                # when it last said hello to someone (SAME_PERSON_S)
        self._head_goal = None
        self._steer_t = [0.0, 0.0]             # when _look_at last steered the head (pan, tilt)
        self.notes = brightly_learn.HeadNotes()  # what it learned about its head and camera (session 16)
        self._notes_said = False
        self._nod_t = 0.0
        self._crisis = {'line_t': 0.0, 'idx': 0, 'call_t': time.time(), 'alerted': set(), 'sweep_i': 0,
                        'sweep_t': 0.0}
        self.crisis_plan = self._new_plan()
        self.exit_place = lambda: None         # brain: the map place to guide people to (entrance / exit) or None
        self.crisis_report = lambda text, kind='person': self.alert(text, kind)   # brain: tell the operator
        self._headings = deque(maxlen=80)     # (t, heading): where the body pointed, for the camera's late pictures
        self._lock = threading.RLock()
        self._thread = None
        self.running = False
        self.error = None

    # ---------- helpers ----------
    def cfg(self):
        return settings()

    def _st(self):
        return self.state_obj

    def _set(self, state, msg=None):
        if state != self.state:
            self.state = state
            self.since = time.time()
            self.log.append({'t': round(time.time()), 'state': state, 'msg': msg or ''})
            print(f"\n  [life] {state}" + (f": {msg}" if msg else ''))
        if msg:
            self.msg = msg
            self._state_msg = msg

    def _feel(self, emotion, seconds=2.5):
        self.mood = (emotion, time.time() + seconds)

    def current_mood(self):
        m = self.mood
        return m[0] if m and time.time() < m[1] else None

    def _say(self, text):
        self.said_t = time.time()
        print(f"ROVER-1: {text}")                    # in the logs as 'said'
        self.speak(text)

    def _busy_talking(self):
        return self.is_talking() or self.is_thinking()

    def _with_face(self, people, c=None):
        """KK: only track someone after the camera has really seen their FACE (not a body, a poster or movement).
        Once their face was seen they stay tracked, also when they turn away (Track.has_face stays true)."""
        c = c or self.cfg()
        if not c.get('face_only', True):
            return people
        return [tr for tr in people if getattr(tr, 'has_face', True)]

    def _track(self):
        p = self.perception
        if p is None or self.target is None:
            return None
        tr = p.get(self.target)
        if tr is not None and (p.still_there(tr, 0.8) if hasattr(p, 'still_there') else time.time() - tr.last < 0.8):
            self.target_last = {'angle': tr.angle, 'dist': tr.dist, 't': tr.last, 'name': tr.name, 'speed': tr.speed,
                                'elev': tr.elev, 'id': tr.id}
            return tr
        return None

    def _where_now(self):
        """Lost them: where they probably are now (room direction), from where and how fast they were going."""
        last = self.target_last
        dt = min(3.0, time.time() - last['t'])
        return _norm(last['angle'] + _clamp(last.get('speed', 0.0) * dt, -120, 120))

    def _reacquire(self, max_age=0.8):
        """The target was lost: adopt a confirmed person near where it probably is now."""
        if not self.target_last or self.perception is None:
            return None
        guess = self._where_now()
        window = 30 + min(30, 10 * (time.time() - self.target_last['t']))
        best = None
        for tr in self.perception.people(max_age=max_age):
            d = min(abs(_norm(tr.angle - guess)), abs(_norm(tr.angle - self.target_last['angle'])))
            if d < window and (best is None or d < best[0]):
                best = (d, tr)
        if best:
            self.target = best[1].id
            best[1].greeted = True
            return best[1]
        return None

    def _pose(self):
        try:
            return self.nav.tracker.pose() if self.nav is not None else None
        except Exception:
            return None

    def _from_station(self):
        p = self._pose()
        if not p or not self.station:
            return 0.0
        return math.hypot(p['x'] - self.station['x'], p['y'] - self.station['y'])

    def forget_recent(self, where=False):
        """Forget who it greeted lately (they may be greeted again at once). For tests and the console.
        where=True: also where it last saw someone (no searching there) and the spots it already had a look at."""
        if where:
            if self.state in ('greet', 'offer', 'engaged', 'follow'):
                self.target = None
                self._set('idle', 'forgot who I was with (test)')
            self.target_last, self._watch = None, None
            self._check_skip = []
            self._end_check()
        self.recent.clear()
        self.greeted_names.clear()
        self.cooldown_until = 0.0
        if self.perception is not None:
            for tr in self.perception.people(max_age=5, confirmed=False):
                tr.greeted = False

    def set_station(self):
        p = self._pose()
        if p:
            self.station = {'x': p['x'], 'y': p['y'], 'heading': p['heading']}
        return self.station

    def can_move(self):
        """(ok, why) for moving by itself now."""
        c = self.cfg()
        if not c.get('auto_move'):
            return False, 'moving by itself is switched off (Settings > Behaviour)'
        now = time.time()
        if now < self.paused_until:
            return False, 'the operator drove a moment ago'
        if now < self.stay_until:
            return False, 'asked to stay here'
        st = self._st()
        if (st is not None and st.mode == 'crisis' and self.state != 'follow'
                and self.crisis_plan.get('decision') != 'search'):
            return False, 'crisis mode: only on "follow me", or when searching for people (Crisis card)'
        ok, why = self.motion_ok()
        return ok, why

    def operator_took_over(self, why='operator'):
        """Called when a person drives the robot (console arrows, voice 'turn left', 'stop')."""
        self.paused_until = time.time() + 20
        self.moving = False                         # don't send a stop: their command must win
        if self.nav_mine and self.nav is not None and self.nav.active:
            self.nav_mine = False
        if self.state in ('follow', 'approach', 'return'):
            self._set('idle', f'{why}: stopped moving by myself for 20 s')

    def stop_moving(self):
        self._pivoting = False
        if self.moving:
            self.wheels(0, 0)
            self.moving = False

    # ---------- steady for photos (KK: "Alive kicks in and disturbs the photos / eye contact") ----------
    def hold(self, why, seconds=8.0):
        """Something needs the camera steady: 'remember my face' photos, 'who am I?', 'what do you see?'.
        Until it ends (or release()): no hello, no glances or nods, no driving; the head only centres the face in
        front of it, slowly, then keeps still."""
        self.hold_until = max(self.hold_until, time.time() + float(seconds))
        self.hold_why = why
        self.stop_moving()

    def release(self, name=None):
        """The photos are done. name: the person who was just added / recognised (so no 'Oh, Raj! Hello' follows)."""
        now = time.time()
        self.hold_until = 0.0
        self.cooldown_until = max(self.cooldown_until, now + 8)
        if name:
            self.greeted_names[name] = now
        if self.perception is not None:
            for tr in self.perception.people(max_age=3, confirmed=False):
                tr.greeted = True
        if self.state in ('idle', 'greet', 'offer'):
            people = self.perception.people() if self.perception is not None else []
            if people:
                self.target = min(people, key=lambda t: t.dist or 9).id
                self.engaged_t = now
                self._set('engaged', 'after the photos: still talking with them')

    def holding(self):
        return time.time() < self.hold_until

    def head_asked(self, why):
        """Session 16: a person told the head where to look (rover_brain._head_command holds the rig). Stop what the
        head was doing by itself; no hello that would need the head while it is held."""
        self._end_check()
        self._watch = None
        self._idle['move_until'] = 0.0
        self.msg = f'head held: {why}'

    def _asked_hold(self):
        """What a person asked the head to do, while the rig holds it there ('' = the head is free)."""
        rig = self.rig()
        try:
            return rig.asked_hold() if rig is not None and hasattr(rig, 'asked_hold') else ''
        except Exception:
            return ''

    def _tick_hold(self, people, c):
        """Photos: centre the face in front of the camera slowly (small corrections), then keep still."""
        self.stop_moving()
        self.msg = f'holding still: {self.hold_why}'
        tr = self._track()
        if tr is None and people:
            now = time.time()
            tr = min(people, key=lambda t: (-(t.looking_for(now) > 0), t.dist or 9))
            self.target = tr.id
        if tr is not None and c.get('look_at_people'):
            self._look_at(tr, speed=50, gain=0.35, dead=4.0, nod=False)

    # ---------- what people said (called by the brain) ----------
    def on_speech(self, text, who):
        """Every instruction heard. A customer talking = interest."""
        if who != 'visitor' or self.state in ('off',):
            return
        now = time.time()
        self.engaged_t = now
        self.heard_t = now
        if _THANKS.search(text or ''):
            self._feel('love', 2.0)
            self._happy_wiggle()
        faces = self._with_face(self.perception.people()) if self.perception is not None else []
        if self.state in ('greet', 'offer'):
            self._set('engaged', 'they are talking to me')
        elif self.state == 'idle' and self.perception is not None:
            if faces:
                tr = max(faces, key=lambda t: (t.looking_for(now) > 0, -(t.dist or 9)))
                self.target = tr.id
                tr.greeted = True
                self._set('engaged', 'someone is talking to me')
        elif self.state == 'engaged' and faces:
            # KK: "another voice is asking": the person it looks at isn't looking at it, someone else is = them
            cur = self._track()
            lookers = [t for t in faces if t.looking_for(now) > 0.3 and (cur is None or t.id != cur.id)]
            if lookers and (cur is None or cur.looking_for(now) <= 0):
                tr = min(lookers, key=lambda t: t.dist or 9)
                self.target, tr.greeted = tr.id, True
                self.msg = f"turned to {tr.name or 'the person'} who is talking to me"
                print(f"\n  [life] a voice: {tr.name or 'someone else'} is looking at me, turning to them")
        if not faces and self.state in ('idle', 'engaged') and not self._asked_hold() and not self.holding():
            cur = self._track() if self.state == 'engaged' else None
            if cur is None and (self._voice is None or now - self._voice['since'] > 2):
                self._voice = {'since': now, 'i': 0, 'next': 0.0, 'base': self._head_pan()}
                self.msg = 'someone is talking but I see no face: looking for them'
                print("\n  [life] a voice, no face in view: looking for them")

    def command(self, kind, who='visitor'):
        """A voice command for the life engine. Returns what to say, or None to let the brain carry on."""
        now = time.time()
        c = self.cfg()
        if not c.get('enabled'):
            return None
        people = self.perception.people() if self.perception is not None else []
        nearest = (max(people, key=lambda t: (t.looking_for(now) > 0.5, -(t.dist or 9))) if people else None)
        if kind == 'follow':
            if nearest is None:
                return "I'm afraid I can't see you. Please stand in front of my camera, then say follow me again."
            if not c.get('auto_move'):
                return ("I'm not allowed to drive by myself yet. My operator can switch it on: "
                        "Settings, Behaviour, Moves by itself.")
            ok, why = self.motion_ok()
            if not ok:
                return f"I can't follow just now: {why}."
            self.target, nearest.greeted, self.no_follow = nearest.id, True, False
            self.stay_until = 0
            self._set('follow', 'following someone (they asked)')
            self._feel('focused', 3)
            return "Certainly. I shall follow you. Say stop following when you want me to stop."
        if kind == 'stop_follow':
            if self.state not in ('follow', 'engaged', 'offer', 'approach') and not self.moving:
                return None if who == 'operator' else "I wasn't following anyone, but very well."
            self.stop_moving()
            self.no_follow = True
            self._set('engaged', 'stopped following (asked)') if self.state != 'engaged' else None
            self.engaged_t = now
            return "Very well, I shall stop following you."
        if kind == 'go_back':
            if not self.station:
                return "I haven't got a spot yet. Say: this is your spot."
            if self._from_station() < 0.4:
                return "I am already at my spot."
            ok, why = self.can_move()
            if not ok:
                return f"I can't drive back by myself just now: {why}."
            self._go_back('asked')
            return "Certainly. I shall go back to my spot."
        if kind == 'station':
            if not self.set_station():
                return "I'm afraid I don't know where I am on my map."
            return "Understood. This is my spot from now on."
        if kind == 'stay':
            self.stop_moving()
            self.stay_until = now + 300
            if self.state in ('follow', 'approach', 'return'):
                if self.nav_mine and self.nav is not None:
                    self.nav.cancel('asked to stay', quiet=True)
                    self.nav_mine = False
                self._set('engaged', 'staying here (asked)')
            return "Very well. I shall stay right here."
        if kind == 'look_at_me':
            if nearest is None:
                return "I'm afraid I can't see you just now. Please stand in front of my camera."
            self.target, nearest.greeted = nearest.id, True
            self.engaged_t = now
            if self.state in ('idle', 'greet', 'offer'):
                self._set('engaged', 'looking at the person who asked')
            return "Of course. I am looking at you."
        if kind == 'bye':
            if self.state in ('engaged', 'offer', 'follow', 'greet'):
                self.stop_moving()
                self._end_conversation('they said goodbye', speak=False)
                self._feel('love', 2.0)
                return random.choice(FAREWELL)
            return None
        if kind == 'accept':
            if self.state in ('offer', 'greet') or (self.state == 'engaged' and now - self.offer_t < 20):
                self._set('engaged', 'they want help')
                self.engaged_t = now
                self._feel('happy', 2)
                return "Wonderful. How may I help you?"
            return None
        if kind == 'decline':
            if self.state in ('offer', 'greet') or (self.state == 'engaged' and now - self.offer_t < 20):
                self._not_interested(speak=False)
                return "Very well. Have a lovely day!"
            return None
        return None

    # ---------- the loop ----------
    def start(self):
        if self._thread is None or not self._thread.is_alive():
            self.running = True
            self._thread = threading.Thread(target=self._loop, daemon=True, name='life')
            self._thread.start()

    def _loop(self):
        warned = 0.0
        while self.running:
            t0 = time.time()
            try:
                self.tick()
                self.error = None
            except Exception as e:
                self.error = f'{type(e).__name__}: {e}'
                if time.time() - warned > 60:
                    warned = time.time()
                    import traceback
                    print(f"  [life] problem: {self.error}\n" + traceback.format_exc()[-600:])
                self.stop_moving()
            time.sleep(max(0.02, 0.1 - (time.time() - t0)))

    def tick(self):
        c = self.cfg()
        st = self._st()
        now = time.time()
        power = st.power if st is not None else True
        self._headings.append((now, self._heading()))
        if not power and self.track is not None:
            self.track_stop('switched off', quiet=True)
        if (not c.get('enabled') and self.track is None) or not power:      # tracking works with Alive off too
            if self.state != 'off':
                self._sleep('switched off' if not power else 'life engine switched off')
            return
        if self.state == 'off':
            self._wake()
        p = self.perception
        if not self._notes_said:
            self._notes_said = True
            print(f"  [life] head notes: {self.notes.line(self._fov_setting())}", flush=True)
        self.notes.tick(now)
        if p is not None:
            p.hfov, p.vfov = self._fov('pan'), self._fov('tilt')         # learned (else the Settings / Camera check)
            p.mirror_x, p.mirror_y = bool(c.get('mirror_x')), bool(c.get('mirror_y'))   # from the Camera check
            if not p.wanted:
                p.start()
        heat = self._heat_check()
        if heat == 'hot':                          # too hot: stop watching until it cooled down
            if p is not None and p.wanted:
                p.stop()
            self.camera_want(0, False)
            self.stop_moving()
            self.msg = f'too hot ({self.temp_c} °C): resting the camera and the head to cool down'
            return
        if self.msg.startswith('too hot'):
            self.msg = 'cooled down: watching again'
        if p is not None and not p.wanted:
            p.start()
        self.camera_want(4, True)
        people = p.people() if p is not None else []
        if people:
            self.last_person_t = now
            for tr in people:
                if getattr(tr, 'has_face', False) and not getattr(tr, '_noted', False):
                    tr._noted = True                       # where people appear (the look-around goes there more)
                    self.notes.person_seen(self._bearing(tr))
        crisis = st is not None and st.mode == 'crisis'
        if p is not None:
            if self._check is not None and self.state != 'idle':
                self._end_check()
            busy = (self.state in ('greet', 'offer', 'engaged') or bool(people) or self._watch is not None
                    or self._check is not None)
            # pictures per second: the Coral does its work on its own chip (cheap), the face search runs on
            # the Pi's processor (heavy, and only when the Coral saw someone): more pictures with a Coral.
            coral = bool((p.hello or {}).get('coral'))
            # Following / talking last minutes: more pictures then. Watching lasts all day: few pictures.
            if self.state in ('follow', 'track'):
                rate = 8
            elif busy:
                rate = 6
            else:
                rate = 4 if crisis else (3 if coral else 2)
            p.set_rate(rate if heat == 'ok' else max(1, rate // 2))

        # things that take over the robot
        if self.state == 'return':
            return self._tick_return()
        if now < self.hold_until and not crisis:
            if p is not None:
                p.set_rate(2)                      # the face worker needs the processor for the photos
            return self._tick_hold(people, c)
        scan = getattr(self, 'scan_busy', lambda: False)()
        if scan:
            self.stop_moving()
            self._set('scan', 'looking around (scan)') if self.state != 'scan' else None
            return
        if self.nav is not None and self.nav.active and not self.nav_mine:
            self.stop_moving()
            if self.state != 'guiding':
                self._set('guiding', 'guiding someone on the map')
            self._look(0, None, 90)
            return
        if self.state in ('scan', 'guiding'):
            self._set('idle', 'back to watching')

        if self.body_busy:                          # turning round to look behind: just look
            if people and c.get('look_at_people'):
                self._look_at(min(people, key=lambda t: t.dist or 9), speed=150)
            return
        if crisis and self.state not in ('follow',):
            if self.track is not None:
                self.track_stop('crisis mode', quiet=True)
            return self._tick_crisis(people, c)
        if not crisis and self.state == 'crisis':
            if self.crisis_plan.get('guiding'):
                self._stop_crisis_guiding('standby again')
            self.crisis_plan['phase'] = 'over'
            self._set('idle', 'standby again')

        if self.track is not None:
            return self._tick_track(people, c)
        handler = {'idle': self._tick_idle, 'greet': self._tick_greet, 'offer': self._tick_offer,
                   'engaged': self._tick_engaged, 'follow': self._tick_follow}.get(self.state, self._tick_idle)
        # "only real faces" decides who it STARTS paying attention to; someone it is helping or following stays its
        # person also from behind (a new track id after a turn has no face yet)
        handler(people if self.state in ('engaged', 'follow') else self._with_face(people, c), c)
        held = self._asked_hold()
        if held and self.state == 'idle':
            self.msg = f'head held ({held}): say "look around again" to free it'
        elif self.msg.startswith(_STALE_MSG) and not self.holding():
            # (the console showed "head held" / "holding still: taking a photo" long after that was over)
            self.msg = ('watching for people' if self.state == 'idle' or self._state_msg.startswith(_STALE_MSG)
                        else self._state_msg or self.state)

    # ---------- states ----------
    def _sleep(self, why):
        self.stop_moving()
        if self.nav_mine and self.nav is not None and self.nav.active:
            self.nav.cancel('switched off', quiet=True)
        self.nav_mine = False
        rig = self.rig()
        if rig is not None and getattr(rig, 'tracking_ok', False) and rig.ready() is None:
            rig.look(pan=0, tilt=rig.clamp('tilt', rig.cfg.get('look_floor', 0)), speed=40)
            threading.Timer(2.5, lambda: rig.relax() if self.state == 'off' else None).start()
        if self.perception is not None:
            self.perception.stop()
        self.camera_want(0, False)
        self.target = None
        self._set('off', why)

    def _wake(self):
        if self.station is None:
            self.set_station()
        self.target = None
        self.last_person_t = time.time()
        self._idle['next'] = time.time() + 1.5
        rig = self.rig()
        if rig is not None and getattr(rig, 'tracking_ok', False) and rig.ready() is None:
            rig.look(pan=0, tilt=rig.level() + 10, speed=60)          # a little "stretch" when waking up
        self._feel('happy', 2)
        self._set('idle', 'watching for people')

    def _new_person(self, people, c):
        """Someone it hasn't greeted yet, close enough, that it may greet now."""
        now = time.time()
        st = self._st()
        if now < self.cooldown_until or not c.get('greet') or self._busy_talking() or now < self.hold_until:
            return None
        if self._asked_hold():
            return None                            # told where to look: no hello that would turn the head
        if now - self.heard_t < 45:
            return None                            # someone is already talking to it: no "Hi, hello there!" now
        greet_known = st.s.get('greet_people', True) if st is not None else True
        greet_strangers = st.s.get('greet_strangers', True) if st is not None else True
        best = None
        for tr in people:
            if tr.greeted or (tr.dist and tr.dist > 4.0) or now - tr.first < 0.6:
                continue
            if not tr.name and len(people) == 1 and now - self.last_hello_t < SAME_PERSON_S:
                tr.greeted = True              # alone in view right after a hello: it's them again (the direction can be off)
                continue
            if not tr.name and self._recently_met(tr):
                tr.greeted = True
                continue
            if tr.name:
                if not greet_known or now - self.greeted_names.get(tr.name, 0) < 600:
                    tr.greeted = True
                    continue
            elif not greet_strangers:
                continue
            score = (tr.looking_for(now) > 0) * 2 - (tr.dist or 3)
            if best is None or score > best[0]:
                best = (score, tr)
        return best[1] if best else None

    def _tick_idle(self, people, c):
        now = time.time()
        self.stop_moving() if self.moving else None
        if people and now - self.heard_t < 45:
            # a customer is talking (tablet / mic) and now the camera sees someone: that is them. Face contact,
            # no hello (they are already in a conversation)
            tr = max(people, key=lambda t: (t.looking_for(now) > 0, -(t.dist or 9)))
            self.target, tr.greeted = tr.id, True
            self.engaged_t = now
            self._set('engaged', 'the person talking to me')
            return
        tr = self._new_person(people, c)
        if tr is not None:
            self.target, tr.greeted = tr.id, True
            self._set('greet', f"saw {tr.name or 'someone'} {direction_words(self._bearing(tr))}")
            self._greet_t = now
            self._greet_said = False
            return
        # someone it already talked to is still here: keep an eye on them (face contact), quietly
        self._watch_or_look_around(people, c, now)
        # bored: nobody for a long time
        if now - self.last_person_t > 600 and now - self.last_bored_t > 180:
            self.last_bored_t = now
            self._feel('sleepy', 6)
            if c.get('chatty') and now - getattr(self, '_bored_said', 0) > 1800 and not self._busy_talking():
                self._bored_said = now
                self._say(random.choice(BORED))
        # away from its spot and nothing happening: go back
        ok, _ = self.can_move()
        if ok and self.station and now - max(self.engaged_t, self.since) > 60 and self._from_station() > 0.6:
            return self._go_back('nothing happening here')
        # look behind now and then
        if (ok and c.get('look_behind') and not people and now - self.last_person_t > 30
                and now - self.last_behind_t > 90 and not self.body_busy and self.nav is not None):
            self.last_behind_t = now
            self._turn_body_async(180, back_after=6.0)

    def _watch_or_look_around(self, people, c, now):
        """Idle head: watch the person in view (and the spot where it just lost them), else look around."""
        w = self._watch
        if people and c.get('look_at_people'):
            tr = None
            if w:                                         # stay with the same person if they are still there
                tr = next((t for t in people if t.id == w['id']), None)
            if tr is None:
                tr = min(people, key=lambda t: (-(t.looking_for(now) > 0), t.dist or 9))
            if not w or w['id'] != tr.id:
                w = self._watch = {'id': tr.id, 'since': now}
            w.update(angle=tr.angle, elev=tr.elev, t=now, sway=0)
            # (session 16, KK: Alive only looks around when it sees no face: no "minute of watching, then a look
            # around" break any more; it stays with them until they leave)
            self._end_check()
            self._voice = None
            self._stop_looking_around()
            if self.msg.startswith(('is that someone', 'watching for people') + _STALE_MSG):
                self.msg = f"watching {tr.name or 'someone'}"
            return self._look_at(tr, speed=120)
        if self._find_voice(c, now):
            return None
        maybe = self._maybe_person(c, now)
        if maybe == 'hold':
            return None
        if maybe is not None:
            self.gaze = None
            self._stop_looking_around()
            return self._look_at(maybe, speed=120, nod=False)
        last = self.target_last
        if not w and last and now - last['t'] < WATCH_LOST_S:   # just talked to them / offered help: keep watching
            w = self._watch = {'id': last.get('id'), 'since': now, 'angle': last['angle'], 'elev': last.get('elev', 0.0),
                               't': last['t'], 'sway': 0}
        if w and now - w['t'] < WATCH_LOST_S and c.get('look_at_people'):
            return self._hold_gaze(w, now)
        self._watch = None
        self.gaze = None
        if self.msg.startswith('watching ') and self.msg != 'watching for people':
            self.msg = 'watching for people'          # (not "watching Raj" when Raj left long ago)
        self._idle_head(c)

    def _find_voice(self, c, now):
        """Someone talked and no face is in view: sweep the head (VOICE_SWEEP around where it looked) until a face
        shows up (then face contact takes over) or VOICE_SEARCH_S is over. True while searching."""
        v = self._voice
        if v is None:
            return False
        rig = self.rig()
        if (now - v['since'] > VOICE_SEARCH_S or rig is None or not getattr(rig, 'tracking_ok', False)
                or rig.ready() is not None or self._asked_hold() or not c.get('look_at_people')):
            self._voice = None
            if self.msg.startswith('someone is talking'):
                self.msg = 'watching for people'
            return False
        if now < v['next']:
            return True
        if v['i'] >= len(VOICE_SWEEP):
            self._voice = None
            return False
        pl, tl = rig.limits()
        pan = _clamp(v['base'] + VOICE_SWEEP[v['i']], -pl, pl)
        tilt = _clamp(rig.level() + 15, 0, tl)            # where standing people's faces are
        v['i'] += 1
        rig.look(pan=pan, tilt=tilt, speed=150)
        self._idle_moved(rig)
        v['next'] = max(now, rig.busy_until()) + 0.7       # a still picture there before the next look
        self.gaze = (round(_clamp(pan / 60.0, -1, 1), 2), 0.3)
        return True

    def _maybe_person(self, c, now):
        """Something in the picture that may be a person but doesn't count yet (seen in fewer than 3 pictures, or
        no face seen yet with 'only real faces'): have a closer look (see CHECK_S). Returns its track, or None."""
        p = self.perception
        if p is None or not c.get('look_at_people'):
            self._end_check()
            return None
        self._check_skip = [s for s in self._check_skip if s[0] > now]
        face_only = c.get('face_only', True)
        pool = [t for t in p.people(max_age=1.0, confirmed=False)
                if not (t.confirmed and (not face_only or getattr(t, 'has_face', True)))
                and not (t.dist and t.dist > CHECK_MAX_M)
                and not any(abs(_norm(t.angle - a)) < 15 for _, a in self._check_skip)]
        ck = self._check
        if ck is not None:
            tr = next((t for t in pool if t.id == ck['id']), None) or \
                min((t for t in pool if abs(_norm(t.angle - ck['angle'])) < 15),
                    key=lambda t: abs(_norm(t.angle - ck['angle'])), default=None)
            if tr is not None and now - ck['since'] < CHECK_S:
                ck.update(id=tr.id, angle=tr.angle, seen=now)
                return tr
            if tr is not None or now - ck.get('seen', ck['since']) > 1.5:
                if tr is not None:                     # looked long enough: no face
                    self._check_skip.append((now + CHECK_SKIP_S, ck['angle']))
                self._end_check()
                return None
            return 'hold'                              # gone for a moment: the head stays where it is
        if not pool:
            return None
        tr = min(pool, key=lambda t: abs(self._bearing(t) - self._head_pan()))
        self._check = {'id': tr.id, 'angle': tr.angle, 'since': now, 'seen': now}
        p.set_faces_always(True, 'check')
        self.msg = 'is that someone? having a closer look'
        return tr

    def _end_check(self):
        if self._check is not None:
            self._check = None
            if self.msg.startswith('is that someone'):
                self.msg = 'watching for people'
            if self.perception is not None:
                self.perception.set_faces_always(False, 'check')

    def _hold_gaze(self, w, now):
        """Lost them for a moment: keep looking where they were; after 3 s small searching moves around that spot."""
        rig = self.rig()
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return
        pl, tl = rig.limits()
        b = _norm(w['angle'] - self._heading())
        lost = now - w['t']
        if lost > 3 and now - w.get('sway_t', 0) > 1.6:
            w['sway_t'] = now
            w['sway'] = [0, -12, 12, -20, 20, 0][int(lost / 1.6) % 6]
        tilt = _clamp(rig.level() + w['elev'] - FACE_HIGH * self._fov('tilt'), 0, tl)
        want = _clamp(b + w.get('sway', 0), -pl, pl)
        if abs(rig.angle('pan') - want) > 2 or abs(rig.angle('tilt') - tilt) > 2:
            rig.look(pan=want, tilt=tilt, speed=90)

    def _tick_greet(self, people, c):
        now = time.time()
        tr = self._track() or self._reacquire()
        if tr is None:
            if now - self.since > 2.0:
                self._set('idle', 'they went away before I could say hello')
            return
        self._look_at(tr, speed=200)
        self._body_face(tr, c)
        aimed = abs(self._bearing(tr) - self._head_pan()) < 12 or now - self.since > 1.2
        if not self._greet_said and aimed and not self._busy_talking():
            self._greet_said = True
            self._customer_end('someone new')           # a new person = a fresh customer conversation
            try:
                smart = self.greeting(tr.name)
            except Exception:
                smart = None
            if tr.name:
                self.greeted_names[tr.name] = now
                self._feel('love', 3)
                self._say(smart or random.choice(GREET_KNOWN).format(name=tr.name))
            else:
                self._feel('happy', 3)
                self._say(smart or random.choice(GREET_STRANGER))
            self.last_hello_t = now
            self.recent.append((now, tr.angle % 360))
            self.alert(f"Said hello to {tr.name or 'someone'} ({direction_words(self._bearing(tr))})", 'person')
            return
        if self._greet_said and not self.is_talking() and now - self.said_t > 0.6:
            self.offer_t = now
            self.no_follow = False
            self._set('offer', f"waiting {c['interest_s']} s to see if they want help")

    def offer_waiting(self, tid, line):
        """brightly_social: someone has been waiting a while, looking at the robot. Offer help once (idle only)."""
        st = self._st()
        if (self.state != 'idle' or self.holding() or self._busy_talking() or not self.cfg().get("greet")
                or st is None or not st.power or st.mode == 'crisis' or self.perception is None):
            return False
        tr = self.perception.get(tid)
        if tr is None or not self.perception.still_there(tr, 1.0):
            return False
        self.target, tr.greeted = tr.id, True
        self._customer_end('someone who waited')
        self._say(line)
        self.offer_t = time.time()
        self.no_follow = False
        self._set('offer', 'offered help to someone who was waiting')
        return True

    def _tick_offer(self, people, c):
        now = time.time()
        tr = self._track() or self._reacquire()
        if tr is None:
            self.stop_moving()
            if now - (self.target_last or {}).get('t', self.since) > 2.5:
                self._not_interested(speak=False, why='they went away')
            return
        self._look_at(tr, speed=200)
        if tr.looking_for(now) >= 1.5 and (tr.dist or 9) <= 1.5:
            self.stop_moving()
            self.engaged_t = now
            self._set('engaged', 'they came close and are looking at me')
            return
        if self._busy_talking():                    # someone said something: the brain answers
            self.offer_t = now
            self.stop_moving()
            return
        if now - self.offer_t >= float(c['interest_s']):
            self._not_interested(speak=bool(tr.dist and tr.dist < 3.0), why='no interest')
            return
        self._follow(tr, c)                          # "it should follow them": comes closer while waiting

    def _tick_engaged(self, people, c):
        now = time.time()
        tr = self._track() or self._reacquire()
        if tr is None:
            self.stop_moving()
            lost_for = now - (self.target_last or {}).get('t', self.since)   # (no last sighting: never stuck here)
            faces = self._with_face(people, c)
            if faces and now - self.heard_t < 4:
                # they talk to it, the old target is gone, a face is in view: that is who it talks with now
                tr = max(faces, key=lambda t: (t.looking_for(now) > 0, -(t.dist or 9)))
                self.target, tr.greeted = tr.id, True
                self._voice = None
                return
            if not (self._voice and self._find_voice(c, now)):
                self._search(c)
            if lost_for > 8 and self._voice is None:
                self._end_conversation('they left')
            return
        self._voice = None
        self._look_at(tr, speed=200)
        self._gestures(tr)
        if self._busy_talking():
            self.engaged_t = now
        if not self.no_follow:
            self._follow(tr, c)
        else:
            self._body_face(tr, c)          # turns on the spot or stops (no stop + turn every tick: jerky motors)
        if now - self.engaged_t > 60 and tr.looking_for(now) < 1:
            self._end_conversation('quiet for a minute', speak=True)

    def _tick_follow(self, people, c):
        now = time.time()
        tr = self._track() or self._reacquire()
        if tr is None:
            self.stop_moving()
            self._search(c)
            if now - (self.target_last or {}).get('t', self.since) > 10:
                self._set('idle', 'lost the person I was following')
                self.target = None
                if not self._busy_talking():
                    self._say("Oh dear, I seem to have lost you. I shall wait here.")
            return
        self._look_at(tr, speed=220)
        self._feel('focused', 1)
        self._follow(tr, c)

    def _tick_return(self):
        nav = self.nav
        self._look(0, None, 80)
        if nav is None or not nav.active:
            self.nav_mine = False
            status = (nav.state.get('status') if nav is not None else 'error')
            self._set('idle', 'back at my spot' if status == 'arrived' else f'could not get back ({status})')
            self.last_behind_t = time.time()

    # ---------- crisis ----------
    def _new_plan(self):
        return {'phase': None, 'decision': None, 'by': None, 'asked_t': None, 'decided_t': None,
                'people': {}, 'current': None, 'q_t': 0.0, 'asks': 0, 'guiding': None, 'guide_t': 0.0,
                'log': deque(maxlen=30), 'calm_t': 0.0}

    def _plog(self, text):
        self.crisis_plan['log'].append({'t': round(time.time()), 'text': text})
        print(f"\n  [crisis] {text}")

    def crisis_decide(self, decision, by='operator'):
        """The operator chose how to proceed (console card), or nobody answered in time (by='timeout')."""
        if decision not in CRISIS_DECISIONS:
            return False, 'unknown choice'
        cp = self.crisis_plan
        cp.update(decision=decision, by=by, decided_t=time.time(), phase='go')
        self._plog(('No answer from the operator: ' if by == 'timeout' else 'Operator: ') + CRISIS_DECISIONS[decision])
        if by == 'operator' and decision == 'manual' and cp.get('guiding'):
            self._stop_crisis_guiding('the operator drives')
        return True, CRISIS_DECISIONS[decision]

    def crisis_status(self):
        cp = self.crisis_plan
        st = self._st()
        c = self._crisis_cfg()
        wait = None
        if cp['phase'] == 'ask' and cp['asked_t']:
            wait = max(0, round(float(c.get('wait_s', 45)) - (time.time() - cp['asked_t'])))
        ex = None
        try:
            ex = (self.exit_place() or {}).get('name')
        except Exception:
            pass
        return {'active': bool(st is not None and st.mode == 'crisis'), 'phase': cp['phase'],
                'decision': cp['decision'], 'decision_text': CRISIS_DECISIONS.get(cp['decision']),
                'by': cp['by'], 'asking': cp['phase'] == 'ask', 'wait_s': wait, 'choices': CRISIS_DECISIONS,
                'exit_place': ex, 'guiding': cp['guiding'],
                'people': sorted(cp['people'].values(), key=lambda p: p['t']),
                'log': list(cp['log'])[-12:]}

    def _crisis_cfg(self):
        st = self._st()
        base = {'ask_operator': True, 'wait_s': 45, 'guide': True, 'exit_place': ''}
        return dict(base, **((st.s.get('crisis') or {}) if st is not None else {}))

    def _cperson(self, tr):
        """The crisis record of a tracked person (a person is the same one if within 25 degrees in the room)."""
        cp = self.crisis_plan
        for rec in cp['people'].values():
            if rec['track'] == tr.id or (tr.name and rec.get('name') == tr.name) or (
                    time.time() - rec['seen_t'] < 120 and abs(_norm(rec['angle'] - tr.angle)) < 25):
                rec.update(track=tr.id, angle=tr.angle, seen_t=time.time(), dist=tr.dist,
                           where=direction_words(self._bearing(tr)), name=tr.name or rec.get('name'))
                return rec
        pid = f"p{len(cp['people']) + 1}"
        rec = {'id': pid, 'track': tr.id, 'name': tr.name, 'angle': tr.angle, 'dist': tr.dist, 't': round(time.time()),
               'seen_t': time.time(), 'where': direction_words(self._bearing(tr)), 'status': 'seen',
               'status_text': 'seen', 'pose': self._pose()}
        cp['people'][pid] = rec
        d = f", about {round(tr.dist, 1)} m" if tr.dist else ''
        self.crisis_report(f"Person found {rec['where']}{d}" + (f" ({tr.name})" if tr.name else ''), 'person')
        return rec

    def _set_pstatus(self, rec, status, text):
        rec['status'], rec['status_text'], rec['status_t'] = status, text, round(time.time())

    def crisis_hear(self, text, who='visitor'):
        """Someone answered in crisis mode. Returns what to say, or None (then the brain answers as usual)."""
        st = self._st()
        if who != 'visitor' or st is None or st.mode != 'crisis':
            return None
        cp = self.crisis_plan
        kind = crisis_reply_kind(text)
        rec = cp['people'].get(cp['current']) if cp['current'] else None
        if rec is None:
            people = self.perception.people() if self.perception is not None else []
            if people:
                tr = min(people, key=lambda t: t.dist or 9)
                self.target = tr.id
                rec = self._cperson(tr)
                cp['current'] = rec['id']
        if kind is None:
            return None
        if rec is None:
            rec = {'id': f"p{len(cp['people']) + 1}", 'track': None, 'name': None, 'angle': 0.0, 'dist': None,
                   't': round(time.time()), 'seen_t': time.time(), 'where': 'near me (heard, not seen)',
                   'status': 'seen', 'status_text': 'heard', 'pose': self._pose()}
            cp['people'][rec['id']] = rec
            cp['current'] = rec['id']
        rec['said'] = str(text)[:120]
        where = rec['where'] + (f", {round(rec['dist'], 1)} m" if rec.get('dist') else '')
        if kind == 'hurt':
            self._set_pstatus(rec, 'hurt', 'needs help: ' + str(text)[:60])
            self.crisis_report(f"HURT / needs help {where}: \"{str(text)[:80]}\"", 'crisis')
            cp['calm_t'] = time.time()
            return CRISIS_HURT
        if kind == 'others':
            self.crisis_report(f"Person {where} says someone else is still there: \"{str(text)[:80]}\"", 'crisis')
            rec['others'] = str(text)[:120]
            if rec['status'] in ('seen', 'asked'):
                self._set_pstatus(rec, 'asked', 'told me about others')
            return CRISIS_OTHERS + " " + CRISIS_ASK_AGAIN.split('. ')[0] + ". Are you all right yourself?"
        if kind == 'knows':
            self._set_pstatus(rec, 'knows_way', 'knows the way out: left them')
            self.crisis_report(f"Person {where} knows the way out: left them", 'person')
            self._done_with(rec)
            return random.choice(CRISIS_KNOWS)
        # ok: guide them to the exit (or tell them the way)
        self._set_pstatus(rec, 'ok', 'all right')
        return self._offer_guide(rec)

    def _offer_guide(self, rec):
        cp = self.crisis_plan
        cc = self._crisis_cfg()
        place = None
        try:
            place = self.exit_place()
        except Exception:
            place = None
        if place is None:
            self._set_pstatus(rec, 'told_way', 'told to use the nearest exit (no exit place on the map)')
            self._done_with(rec)
            return CRISIS_NO_EXIT
        ok, why = self.motion_ok()
        manual = cp['decision'] == 'manual'
        if cc.get('guide') and ok and not manual and self.nav is not None:
            started, msg, _ = self.nav.go(place, level=max(1, min(4, int(self.cfg().get('max_speed', 4)))))
            if started:
                cp['guiding'] = {'place': place['name'], 'person': rec['id'], 't': time.time()}
                cp['guide_t'] = time.time()
                self.nav_mine = True
                self._set_pstatus(rec, 'guiding', f"guiding to the {place['name']}")
                self.crisis_report(f"Guiding a person to the {place['name']}", 'person')
                return CRISIS_GUIDE.format(place=place['name'])
        how = ''
        try:
            how = self.nav.describe(place) if self.nav is not None else ''
        except Exception:
            how = ''
        self._set_pstatus(rec, 'told_way', f"told the way to the {place['name']}")
        self._done_with(rec)
        return CRISIS_GUIDE_NO_DRIVE.format(place=place['name'], how=how)

    def _done_with(self, rec):
        """This person is looked after: don't ask them again; look for others."""
        cp = self.crisis_plan
        rec['done'] = True
        cp['current'] = None
        cp['asks'] = 0
        self.recent.append((time.time(), rec['angle'] % 360))
        self.target = None
        self._crisis['sweep_t'] = time.time() + 3              # turn away from them in a moment

    def _stop_crisis_guiding(self, why):
        cp = self.crisis_plan
        g = cp.get('guiding')
        if g and self.nav is not None and self.nav.active:
            self.nav.cancel(why, quiet=True)
        cp['guiding'] = None
        self.nav_mine = False

    def _tick_crisis_guiding(self, people, c):
        cp = self.crisis_plan
        g = cp['guiding']
        rec = cp['people'].get(g['person'])
        self._look(0, None, 80)
        nav = self.nav
        if nav is not None and nav.active:
            if time.time() - cp['guide_t'] > 15 and not self._busy_talking():
                cp['guide_t'] = time.time()
                self._say(random.choice(["Please stay close behind me.", "We are nearly there. You are doing well.",
                                         "Keep following me, calmly."]))
            return
        status = (nav.state.get('status') if nav is not None else 'error')
        cp['guiding'] = None
        self.nav_mine = False
        if status == 'arrived':
            if rec:
                self._set_pstatus(rec, 'guided', f"guided to the {g['place']}")
                self._done_with(rec)
            self.crisis_report(f"Brought a person to the {g['place']}", 'person')
            self._say(CRISIS_ARRIVED.format(place=g['place']))
        else:
            if rec:
                self._set_pstatus(rec, 'told_way', f"guiding stopped ({status}): told the way")
                self._done_with(rec)
            self.crisis_report(f"Guiding to the {g['place']} stopped ({status})", 'crisis')
            self._say(f"I cannot go further. Please go to the {g['place']} calmly and follow the exit signs.")

    def _tick_crisis(self, people, c):
        now = time.time()
        cp = self.crisis_plan
        cc = self._crisis_cfg()
        if self.state != 'crisis':
            self.stop_moving()
            self._set('crisis', 'crisis: asking the operator how to proceed' if cc.get('ask_operator') else
                      'crisis: looking for people')
            self.crisis_plan = cp = self._new_plan()
            self._crisis['call_t'] = now
            if cc.get('ask_operator'):
                cp.update(phase='ask', asked_t=now)
                self._plog('Asking the operator how to proceed (' + str(cc.get('wait_s', 45)) + ' s)')
                self.crisis_report('Crisis: how should Brightly proceed? Choose on the console (Crisis card).', 'crisis')
                cp['said_ask'] = False
            else:
                self.crisis_decide('search', by='settings')
        if cp['phase'] == 'ask':
            if not cp.get('said_ask') and not self._busy_talking():
                cp['said_ask'] = True
                self._say(CRISIS_ASK_LINE)
            if now - cp['asked_t'] >= float(cc.get('wait_s', 45)):
                self.crisis_decide('search', by='timeout')
        if cp['guiding']:
            return self._tick_crisis_guiding(people, c)
        decision = cp['decision'] or 'stay'               # while waiting for the operator: stay, calm, report
        cr = self._crisis
        # the person it is talking to, or the nearest one it hasn't helped yet
        tr = self._track()
        if tr is not None:
            rec = self._cperson(tr)
            if rec.get('done') and rec['status'] != 'hurt':
                tr = None
        if tr is None:
            fresh = []
            for t in people:
                rec = self._cperson(t)
                if not rec.get('done') or rec['status'] == 'hurt':
                    fresh.append((t, rec))
            if fresh:
                tr, rec = min(fresh, key=lambda x: (x[1].get('done', False), x[0].dist or 9))
                self.target = tr.id
        if tr is not None:
            rec = self._cperson(tr)
            if cp['current'] != rec['id']:
                cp['current'], cp['asks'], cp['q_t'] = rec['id'], 0, 0.0
            self._look_at(tr, speed=200)
            self._feel('caring', 1)
            if decision == 'search' and not rec.get('done') and (tr.dist or 9) > 1.6:
                self._follow(tr, dict(c, follow_cm=130)) if self._can_approach() else self.stop_moving()
            else:
                self.stop_moving()
            if self._busy_talking():
                return
            if rec['status'] == 'hurt':                   # stay with them, calm lines now and then
                if now - cp['calm_t'] > 25:
                    cp['calm_t'] = now
                    self._say(CRISIS_LINES[cr['idx'] % len(CRISIS_LINES)])
                    cr['idx'] += 1
                return
            if rec['status'] in ('seen', 'asked') and now - self.heard_t > 4:
                if cp['asks'] == 0 or (now - cp['q_t'] > 15 and cp['asks'] < 3):
                    cp['asks'] += 1
                    cp['q_t'] = now
                    if cp['asks'] == 1:
                        self._say(CRISIS_ASK[1].format(name=rec['name']) if rec.get('name') else CRISIS_ASK[0])
                    elif cp['asks'] == 2:
                        self._say(CRISIS_ASK_AGAIN)
                    else:
                        self._set_pstatus(rec, 'no_answer', 'does not answer (may be hurt)')
                        self.crisis_report(f"Person {rec['where']} does not answer: may be hurt or unconscious", 'crisis')
                        cp['calm_t'] = now
                        rec['status'] = 'hurt'
                        rec['status_text'] = 'does not answer (may be hurt)'
                    if rec['status'] == 'seen':
                        self._set_pstatus(rec, 'asked', 'asked if they are all right')
            return
        # nobody (new): look around faster than in standby, call out now and then
        self.target = None
        self.stop_moving()
        sweep = [-90, -45, 0, 45, 90, 45, 0, -45]
        rig = self.rig()
        pl = rig.limits()[0] if rig is not None and hasattr(rig, 'limits') else 90
        if now - cr['sweep_t'] > 1.4:
            cr['sweep_t'] = now
            cr['sweep_i'] += 1
            self._look(sweep[cr['sweep_i'] % len(sweep)] * pl / 90, (rig.level() + 18) if rig is not None and hasattr(rig, 'level') else None, 90)
        st = self._st()
        if (st is None or st.s.get('crisis_scan', True)) and now - cr['call_t'] > 60 and not self._busy_talking():
            cr['call_t'] = now
            self._say(CRISIS_CALL)
        ok, _ = self.motion_ok()
        if (decision == 'search' and ok and c.get('auto_move') and now - self.last_person_t > 20
                and now - self.last_behind_t > 45 and not self.body_busy and self.nav is not None):
            self.last_behind_t = now
            self._turn_body_async(180, back_after=4.0)

    def _can_approach(self):
        """Crisis 'search': drive closer to a person (needs Moves by itself; never while the operator drives)."""
        c = self.cfg()
        if not c.get('auto_move') or time.time() < self.paused_until:
            return False
        ok, _ = self.motion_ok()
        return ok

    # ---------- endings ----------
    def _customer_end(self, why):
        try:
            self.on_customer_end(why)
        except Exception as e:
            print(f"  [life] {e}")

    def _not_interested(self, speak=True, why='no interest'):
        self._customer_end(why)
        self._remember_person(self._track())
        if self.target_last and self._track() is None:
            self.recent.append((time.time(), self.target_last['angle'] % 360))
        self.stop_moving()
        self._feel('sad', 1.5)
        if speak and not self._busy_talking():
            self._say(random.choice(NOT_INTERESTED))
        self.cooldown_until = time.time() + 20
        self.target = None
        self._go_back(why) if self._should_go_back() else self._set('idle', f'{why}: watching again')

    def _end_conversation(self, why, speak=False):
        self._customer_end(why)
        self._remember_person(self._track())
        if self.target_last and self._track() is None:
            self.recent.append((time.time(), self.target_last['angle'] % 360))
        self.stop_moving()
        if speak and not self._busy_talking():
            self._say("I shall be nearby if you need me.")
        self.cooldown_until = time.time() + 20
        self.target = None
        if self._should_go_back():
            threading.Timer(2.0, lambda: self._go_back(why) if self.state == 'idle' else None).start()
        self._set('idle', f'{why}: watching again')

    def _should_go_back(self):
        ok, _ = self.can_move()
        return ok and self.station is not None and self._from_station() > 0.4

    def _go_back(self, why):
        nav = self.nav
        if nav is None or not self.station:
            self._set('idle', f'{why}: watching again')
            return
        self.stop_moving()
        lvl = max(1, min(9, int(self.cfg().get('max_speed', 4))))
        nav.go_pose(self.station['x'], self.station['y'], heading=self.station['heading'], level=lvl, label='my spot')
        self.nav_mine = True
        self._set('return', f'{why}: going back to my spot')

    # ---------- the head ----------
    def _head_pan(self):
        rig = self.rig()
        try:
            return rig.angle('pan') if rig is not None and hasattr(rig, 'angle') else 0.0
        except Exception:
            return 0.0

    def _look(self, pan, tilt, speed):
        rig = self.rig()
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return False
        return rig.look(pan=pan, tilt=tilt, speed=speed)

    def _look_at(self, tr, speed=200, gain=None, dead=2.0, nod=True, force=False):
        """Face contact: turn the head toward the person (part of the way each tick = smooth).
        While it talks, a small nod is added on top (so nodding never pulls the head off their face)."""
        rig = self.rig()
        c = self.cfg()
        gain = self.notes.gain() if gain is None else gain
        b = self._bearing(tr)
        gx = _clamp(b / 60.0, -1, 1)
        gy = _clamp(tr.elev / 25.0, -1, 1)
        self.gaze = (round(gx, 2), round(gy, 2))
        if (rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None
                or not (force or c.get('look_at_people'))):
            return
        # learn only where people mostly stand still and the body doesn't move: watching, greeting, talking (not
        # following, crisis, track mode or driving: there its pause for a test picture lost a walking person)
        learn = (self.state in ('idle', 'greet', 'offer', 'engaged') and self.track is None and not self.moving
                 and not self.body_busy)
        p = self.perception
        if learn and p is not None and getattr(p, 'head_at', None) is not None:
            try:                                         # learn from this picture (brightly_learn)
                self.notes.observe(tr, p.head_at, self.heading_at, self._fov_setting())
            except Exception as e:
                print(f"  [life] head notes: {e}")
        if learn and self.notes.wait_more(getattr(tr, 'id', None)):
            return          # every 3rd turn: one more still picture first (does the picture still move after a turn?)
        want_pan = b
        # framing: the face a little above the middle of the picture (like a photo), so the whole head stays in it;
        # a thing (track the ball) in the middle
        want_tilt = rig.level() + tr.elev - getattr(tr, 'frame_high', FACE_HIGH) * self._fov('tilt')
        nodding = nod and time.time() - self._nod_start < 0.35
        if nodding:
            want_tilt += NOD_DEG
        # only steer from a picture taken after that servo stopped moving: a servo is slower than its estimate, so a
        # picture from the middle of a move makes it overshoot by a fixed amount and hunt back and forth (KK).
        # Each servo on its own (up/down too); a nod always goes; never wait more than 1 s, so it can't freeze.
        now = time.time()
        try:
            # (the 1 s fallback only once that servo stopped: a slow head (KK: 20°/s) takes longer than 1 s for a
            # big turn, and steering from a picture taken during it made the head turn too far)
            bp, bt = rig.busy_until(('pan',)), rig.busy_until(('tilt',))
            settle = self.notes.settle_s()             # learned: how long the picture still moves after a turn
            pan_ok = (now - self._steer_t[0] >= 1.0 and now >= bp) or tr.last >= bp + settle
            tilt_ok = nodding or (now - self._steer_t[1] >= 1.0 and now >= bt) or tr.last >= bt + settle
        except Exception:
            pan_ok = tilt_ok = True
        if not (pan_ok or tilt_ok):
            return
        self._steer_t = [now if pan_ok else self._steer_t[0], now if tilt_ok else self._steer_t[1]]
        cur_pan, cur_tilt = rig.angle('pan'), rig.angle('tilt')
        new_pan = cur_pan + gain * (want_pan - cur_pan) if pan_ok and abs(want_pan - cur_pan) > dead else None
        new_tilt = cur_tilt + gain * (want_tilt - cur_tilt) if tilt_ok and abs(want_tilt - cur_tilt) > dead else None
        if new_pan is not None or new_tilt is not None:
            if rig.look(pan=new_pan, tilt=new_tilt, speed=speed) and new_pan is not None:
                self.notes.steered(getattr(tr, 'id', None), want_pan - cur_pan, want_tilt - cur_tilt)

    def _gestures(self, tr):
        """Little nods while it talks, a thinking tilt while the AI thinks."""
        if not self.cfg().get('lively'):
            return
        rig = self.rig()
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return
        now = time.time()
        if self.is_talking() and now - self._nod_t > 1.6:
            self._nod_t = now
            self._nod_start = now              # _look_at adds the nod to where the face is (no fight with face contact)

    def _heat_check(self):
        """The Pi's temperature, every 5 s. A Pi 4 is fine up to about 75 °C and slows itself down from 80 °C:
        'ok' < 75 °C; 'warm' 75-79 (half the pictures, fewer head moves) until it is back under 72;
        'hot' >= 79 (stop watching, camera off) until it is back under 72 (so it doesn't flip on and off)."""
        now = time.time()
        if now - getattr(self, '_heat_t', 0) >= 5:
            self._heat_t = now
            try:
                with open(os.environ.get('BRIGHTLY_TEMP_FILE', '/sys/class/thermal/thermal_zone0/temp')) as f:
                    self.temp_c = round(int(f.read().strip()) / 1000, 1)
            except (OSError, ValueError):
                self.temp_c = None
            t, old = self.temp_c, getattr(self, 'heat', 'ok')
            if t is None:
                new = 'ok'
            elif t >= HEAT_HOT or (old == 'hot' and t >= HEAT_COOL):
                new = 'hot'
            elif t >= HEAT_WARM or (old in ('warm', 'hot') and t >= HEAT_COOL):
                new = 'warm'
            else:
                new = 'ok'
            if new != old:
                print(f"\n  [life] Pi temperature {t} °C: {new}" + (' (stopped watching to cool down)' if new == 'hot' else
                      ' (watching less to stay cool)' if new == 'warm' else ''))
                if new == 'hot':
                    self.alert(f'The Pi is too hot ({t} °C): Brightly stopped watching to cool down. Fit a heatsink + fan.', 'heat')
            self.heat = new
        return getattr(self, 'heat', 'ok')

    def _happy_wiggle(self):
        rig = self.rig()
        if not self.cfg().get('lively') or rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return
        p = rig.angle('pan')
        steps = [(0.0, p + 8), (0.25, p - 8), (0.5, p + 6), (0.75, p)]
        for delay, pan in steps:
            threading.Timer(delay, lambda a=pan: rig.look(pan=a, speed=200)).start()

    def _heading(self):
        pose = self._pose()
        return pose['heading'] if pose else 0.0

    def heading_at(self, t):
        """The body's heading at time t (pictures arrive ~0.15 s late), from the last few seconds."""
        hs = list(self._headings)
        if not hs:
            return self._heading()
        if t >= hs[-1][0]:
            return hs[-1][1]
        for (t0, h0), (t1, h1) in zip(reversed(hs[:-1]), reversed(hs[1:])):
            if t0 <= t <= t1:
                k = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
                return (h0 + _norm(h1 - h0) * k) % 360
        return hs[0][1]

    def _bearing(self, tr):
        """Where the person is now, degrees right of the robot's front."""
        return tr.bearing(self._heading())

    def _fov_setting(self):
        c = self.cfg()
        return float(c.get('hfov', 62)), float(c.get('vfov', 48))

    def _fov(self, axis):
        """The picture's size in servo degrees: measured on its own turns (session 16), else the setting."""
        h, v = self._fov_setting()
        return self.notes.fov(axis, h if axis == 'pan' else v)

    def _remember_person(self, tr):
        """Don't greet the same person again straight away (even if the camera lost and found them)."""
        if tr is not None:
            self.recent.append((time.time(), tr.angle % 360))

    def _recently_met(self, tr, within=180):
        a = tr.angle % 360
        now = time.time()
        return any(now - t < within and abs((a - b + 180) % 360 - 180) < 40 for t, b in self.recent)

    def _idle_head(self, c):
        """Watching: calm looks left and right, now and then a quick glance; looks at movement."""
        rig = self.rig()
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return
        now = time.time()
        idle = self._idle
        pl, tr = rig.limits()
        lvl = rig.level()
        mot = self.perception.motion if self.perception is not None else None
        if (mot and now - mot[0] < 0.5 and now - rig.busy_until() > 0.8 and now - idle.get('motion_t', 0) > 3
                and c.get('lively')):
            idle['motion_t'] = now
            self._feel('curious', 2)
            rig.look(pan=_clamp(mot[1], -pl, pl), tilt=_clamp(lvl + mot[2], 0, tr), speed=150)
            self._idle_moved(rig)
            idle['next'] = now + 2.5
            return
        if now < idle['next']:
            return
        if getattr(self, 'heat', 'ok') != 'ok':           # warm: fewer head moves
            idle['next'] = now + 8
            return
        if c.get('lively') and random.random() < 0.25:
            pan = _clamp(rig.angle('pan') + random.choice([-1, 1]) * random.uniform(15, 30), -pl, pl)
            rig.look(pan=pan, speed=160)
            self._idle_moved(rig)
            idle['next'] = now + random.uniform(0.8, 1.5)
            return
        # calm looks over the WHOLE allowed range (it used only 3/4 of it), and up and down too: mostly up where
        # standing people's faces are (a small robot), sometimes straight ahead, now and then down at the floor
        pan = 0 if random.random() < 0.25 else random.choice([-1, 1]) * random.uniform(15, max(15, pl))
        fav = self.notes.favourite_dirs()
        if fav and random.random() < 0.35:              # learned: where people usually appear (a door)
            d = random.choices([x[0] for x in fav], weights=[x[1] for x in fav])[0]
            pan = _clamp(d + random.uniform(-8, 8), -pl, pl)
        r = random.random()
        if r < 0.6:
            tilt = lvl + random.uniform(15, 40)
        elif r < 0.9:
            tilt = lvl + random.uniform(0, 12)
        else:
            tilt = random.uniform(0, max(0.0, lvl - 3)) if lvl > 5 else 0
        rig.look(pan=pan, tilt=_clamp(tilt, 0, tr), speed=random.uniform(40, 70))
        self._idle_moved(rig)
        # the pause counts from when the head STOPS (a slow head, e.g. 20°/s, was moving nearly all the time, and
        # pictures taken while it moves are blurred: people slid through the picture unseen)
        idle['next'] = max(now, rig.busy_until() if hasattr(rig, 'busy_until') else now) + random.uniform(2.0, 4.5)

    def _idle_moved(self, rig):
        try:
            self._idle['move_until'] = rig.busy_until()
        except Exception:
            self._idle['move_until'] = 0.0

    def _stop_looking_around(self):
        """Someone (or maybe someone) came into the picture while the head was turning to look somewhere else: stop
        that turn at once (KK: it went on turning away from the person for 10 s, then came back for them). Face contact
        (_look_at) then turns to them from a still picture. (Turning straight to the direction seen in the picture
        taken DURING the turn was tried: 28-33° overshoot at 90 °/s, that direction is not sure enough.)"""
        if time.time() >= self._idle.get('move_until', 0.0):
            return
        self._idle['move_until'] = 0.0
        rig = self.rig()
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return
        try:
            rig.look(pan=rig.angle('pan'), tilt=rig.angle('tilt'))
        except Exception:
            pass

    def _search(self, c):
        """Lost the person: look where they were going; turn the body if beyond the head's reach."""
        last = self.target_last
        rig = self.rig()
        if not last or rig is None or not getattr(rig, 'tracking_ok', False):
            return
        if time.time() - last['t'] < 2.0:
            return                     # a face can vanish for a moment (turned head, blur): keep looking where they were
        pl = rig.limits()[0] if hasattr(rig, 'limits') else 90
        b = _norm(self._where_now() - self._heading())          # where they probably went, seen from here
        self._look(_clamp(b, -pl, pl), None, 150)
        ok, _ = self.can_move()
        if ok and (abs(b) > pl - 20 or (getattr(self, '_pivoting', False) and abs(b) > 10)) and time.time() - last['t'] < 5:
            self._pivot(1 if b > 0 else -1, c)                    # beyond the head's reach: turn the body
        else:
            self.stop_moving()

    # ---------- the wheels ----------
    def _pct(self, level):
        return 1 + (max(1, min(9, int(level))) - 1) * 99 / 8

    def _pivot(self, direction, c):
        """Turn on the spot, gently. (Even 1 % is the motors' starting PWM, ~55°/s: small numbers are enough.)"""
        p = min(self._pct(c['max_speed']), 12.0)
        self.wheels(round(direction * p), round(-direction * p))
        self.moving = True
        self._pivoting = True

    def _body_face(self, tr, c):
        """Turn the body (on the spot) when the person is beyond where the head can comfortably turn."""
        ok, _ = self.can_move()
        rig = self.rig()
        pl = rig.limits()[0] if rig is not None and hasattr(rig, 'limits') else 90
        b = self._bearing(tr)
        start = max(35, pl - 25)
        if ok and (abs(b) > start or (getattr(self, '_pivoting', False) and abs(b) > 10)):
            self._pivot(1 if b > 0 else -1, c)
        else:
            self.stop_moving()

    def _follow(self, tr, c):
        """Keep `follow_cm` behind the person, turning toward them (proportional control)."""
        ok, why = self.can_move()
        if not ok:
            self.stop_moving()
            return
        now = time.time()
        if self.station and self._from_station() > float(c['max_wander_m']):
            self.stop_moving()
            self.no_follow = True
            if not self._busy_talking():
                self._say("I'm afraid I may not go any further from my spot.")
            return
        bearing = self._bearing(tr)                        # degrees right of the robot's front
        dist = tr.dist or 9.0
        front = self.front_cm()
        if abs(bearing) < 12 and front:                    # straight ahead: the ultrasonic sensor is better
            dist = min(dist, front / 100.0)
        want = float(c['follow_cm']) / 100.0
        vmax = self._pct(c['max_speed'])
        v = 0.0
        if dist > want + 0.15 and abs(bearing) < 30 and now - self.last_stop_t() > 2.0:
            v = _clamp(60.0 * (dist - want), 15.0, vmax)
        if v == 0:
            # standing still: turn on the spot to face them (start at 15°, stop within 6°)
            if abs(bearing) > 15 or (getattr(self, '_pivoting', False) and abs(bearing) > 6):
                return self._pivot(1 if bearing > 0 else -1, c)
            self.stop_moving()
            return
        self._pivoting = False
        w = _clamp(0.6 * bearing, -0.6 * v, 0.6 * v)       # curve toward them while driving
        left, right = _clamp(v + w, -vmax, vmax), _clamp(v - w, -vmax, vmax)
        if now - self.last_stop_t() < 1.0 and now - self.excuse_t > 20 and not self._busy_talking():
            self.excuse_t = now
            self._say("Excuse me.")
        self.wheels(round(left), round(right))
        self.moving = True

    def _turn_body_async(self, degrees, back_after=5.0):
        """Look behind: turn on the spot, look around for a few seconds, turn back."""
        nav = self.nav
        if nav is None or self.body_busy:
            return

        def run():
            self.body_busy = True
            turned = 0
            try:
                ok, _ = self.can_move()
                if not ok:
                    return
                self.log.append({'t': round(time.time()), 'state': self.state, 'msg': 'looking behind'})
                if nav.turn_by(degrees, level=max(2, min(5, int(self.cfg().get('max_speed', 4))))):
                    turned = degrees
                end = time.time() + back_after
                while time.time() < end and self.state in ('idle', 'crisis'):
                    if self.perception is not None and self.perception.people():
                        return                                  # someone is there: stay facing them
                    time.sleep(0.2)
            finally:
                if turned and self.state in ('idle', 'crisis'):
                    ok, _ = self.can_move()
                    if ok:
                        nav.turn_by(-turned, level=max(2, min(5, int(self.cfg().get('max_speed', 4)))))
                self.body_busy = False

        threading.Thread(target=run, daemon=True).start()

    # ---------- for the console / OLED ----------
    # ---------- track mode (KK, session 12: "if I ask track faces or balls, Alive should stop; once it found one
    # it must only track that") ----------
    def track_start(self, specs, by='operator'):
        """specs: brightly_watch specs (a face, the ball, something blue...). Until track_stop(): no hello, no
        glances, no looking around; it searches with calm sweeps, and the first thing found is the only thing it
        tracks from then on (the head, and the body when it is beyond the head's reach and moving is allowed)."""
        import brightly_watch
        now = time.time()
        self.stop_moving()
        self.track = {'specs': list(specs), 'locked': None, 'by': by, 'since': now, 'last': None, 'tid': None,
                      'found_n': 0, 'sweep_i': 0, 'words': ' or '.join(brightly_watch.describe(sp) for sp in specs)}
        self._watch = None
        if self.perception is not None:
            self.perception.set_faces_always(any(sp.get('face') or sp.get('name') for sp in specs))
        self._set('track', f"tracking: looking for {self.track['words']}")
        return self.track['words']

    def track_stop(self, why='asked', quiet=False):
        if self.track is None:
            return False
        self.track = None
        self.target = None
        self.stop_moving()
        if self.perception is not None:
            self.perception.set_faces_always(False)
        self.cooldown_until = max(self.cooldown_until, time.time() + 10)   # no hello right after
        if self.state == 'track':
            self._set('idle', f'stopped tracking ({why}): watching again')
        return True

    def _track_status(self):
        tk = self.track
        if tk is None:
            return None
        import brightly_watch
        now = time.time()
        last = tk.get('last')
        return {'words': tk['words'], 'found': bool(tk['locked']), 'by': tk['by'],
                'locked': brightly_watch.describe(tk['locked']) if tk['locked'] else None,
                'seen_s': round(now - last['t'], 1) if last else None,
                'since_s': round(now - tk['since']), 'for_s': round(now - tk['since'])}

    def track_colors(self):
        if self.track is None:
            return []
        import brightly_watch
        return brightly_watch.colors_for(self.track['locked'] and [self.track['locked']] or self.track['specs'])

    def _tick_track(self, people, c):
        import brightly_watch
        now = time.time()
        tk = self.track
        if self.state != 'track':
            self._set('track', f"tracking: looking for {tk['words']}")
        p = self.perception
        things = [t for t in (getattr(p, 'things', None) or []) if now - t.last < 1.0] if p is not None else []
        hit = None
        if tk['locked'] is None:
            for sp in tk['specs']:
                hit = brightly_watch.match(sp, people, things)
                if hit is not None:
                    tk['locked'] = sp                   # from now on only this kind of thing
                    if p is not None and not (sp.get('face') or sp.get('name')):
                        p.set_faces_always(False)
                    words = brightly_watch.describe(sp)
                    self.alert(f"Tracking: found {words} ({brightly_watch.direction_words(self._bearing(hit))})", 'info')
                    self._feel('focused', 2)
                    break
        else:
            sp = tk['locked']
            if tk['tid'] is not None and (sp.get('face') or sp.get('name') or sp.get('person')):
                hit = next((t for t in people if t.id == tk['tid']), None)      # the same person, also turned away
            if hit is None:
                hit = brightly_watch.match(sp, people, things)
        if hit is not None:
            tk['last'] = {'angle': hit.angle, 'elev': hit.elev, 't': now, 'sway': 0}
            tk['tid'] = getattr(hit, 'id', None)
            tk['found_n'] += 1
            if hasattr(hit, 'has_face'):
                self.target = hit.id
            words = brightly_watch.describe(tk['locked'])
            self.msg = f'tracking {words} ({brightly_watch.direction_words(self._bearing(hit))})'
            self._look_at(hit, speed=200, nod=False, force=True)
            self._body_face(hit, c)
            return
        self.stop_moving()
        last = tk['last']
        if last and now - last['t'] < 10:            # lost a moment: look where it was, then small searching moves
            self.msg = f"tracking: lost {brightly_watch.describe(tk['locked'] or tk['specs'][0])} for a moment"
            return self._hold_gaze(last, now)
        self.gaze = None
        self.msg = f"tracking: looking for {brightly_watch.describe(tk['locked']) if tk['locked'] else tk['words']}"
        self._track_sweep(tk, c)
        if now - max(tk['since'], (last or {}).get('t', 0)) > 600:
            self.alert(f"Tracking stopped: no {tk['words']} seen for 10 minutes", 'info')
            self.track_stop('nothing seen for 10 minutes')

    def _track_sweep(self, tk, c):
        """Searching: calm sweeps from one side to the other, a different height each time."""
        rig = self.rig()
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return
        if time.time() < rig.busy_until() + 0.4:
            return
        pl, tl = rig.limits()
        lvl = rig.level()
        faces = any(sp.get('face') or sp.get('name') for sp in ([tk['locked']] if tk['locked'] else tk['specs']))
        heights = [lvl + 12, lvl + 25, lvl] if faces else [lvl, max(0.0, lvl - 12), lvl + 12]
        i = tk['sweep_i']
        tk['sweep_i'] += 1
        side = 1 if i % 2 == 0 else -1
        rig.look(pan=side * pl * 0.95, tilt=_clamp(heights[(i // 2) % 3], 0, tl), speed=35)

    def status(self):
        tr = self._track()
        c = self.cfg()
        ok, why = self.can_move()
        return {'state': self.state, 'msg': self.msg, 'since': round(time.time() - self.since, 1),
                'target': tr.info() if tr else None, 'station': self.station,
                'from_station_m': round(self._from_station(), 2), 'moving': self.moving,
                'can_move': ok, 'why_not': None if ok else why, 'mood': self.current_mood(), 'gaze': self.gaze,
                'enabled': bool(c.get('enabled')), 'auto_move': bool(c.get('auto_move')),
                'temp_c': getattr(self, 'temp_c', None), 'heat': getattr(self, 'heat', 'ok'),
                'paused_s': max(0, round(self.paused_until - time.time())), 'error': self.error,
                'holding': self.hold_why if self.holding() else None,
                'track': self._track_status(),
                'head_notes': self.notes.summary(self._fov_setting()),
                'crisis': self.crisis_status() if self.state == 'crisis' or self.crisis_plan.get('phase') else None,
                'log': list(self.log)[-12:],
                'perception': self.perception.status() if self.perception is not None else None}

    def greets(self):
        """True when the life engine does the greeting (the old 4-second greeting loop then stays quiet)."""
        return self.running and self.cfg().get('enabled') and self.state != 'off'


LIFE = None


def get():
    global LIFE
    if LIFE is None:
        LIFE = Life()
    return LIFE

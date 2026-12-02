#!/usr/bin/env python3
"""
BRIGHTLY LIFE: what the robot does by itself, between and during conversations. A small "state
machine" that runs 10 times a second (tick) and decides where the head looks, what the face (OLED)
shows, what it says by itself and, when allowed, where the wheels go.

States (what it is doing now):
  off       switched off: head down and relaxed, no watching
  idle      at its spot, watching: the head looks around calmly, glances at movement
  greet     it saw someone new: turns to them, "Hi, hello there! Do you require any help?"
  offer     after the hello: waits `interest_s` (5 s) for interest. It comes closer if allowed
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

DEFAULTS = {
    'enabled': True,          # the life engine runs (head moves by itself, looks at people, greets)
    'look_at_people': True,   # face contact: the head follows the person it talks to
    'greet': True,            # says hello + offers help to people it sees (also greet_people / greet_strangers)
    'auto_move': False,       # drives by itself: comes closer, follows, goes back to its spot (OFF until tested)
    'interest_s': 5,          # after the hello: how long it waits for interest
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
# Face contact: move this part of the way to the person each tick (smaller = smoother, slower), and keep the face
# this much above the middle of the picture (0.08 x the picture height).
HEAD_GAIN, FACE_HIGH = 0.6, 0.08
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
        self.mood = None                       # (emotion for the OLED, until)
        self.gaze = None                       # (x, y) -1..1 where the eyes look
        self.msg = 'starting'
        self.log = deque(maxlen=25)            # what it did (console)
        self._idle = {'next': 0.0, 'pan': 0.0, 'tilt': None, 'speed': 60}
        self._head_goal = None
        self._nod_t = 0.0
        self._crisis = {'line_t': 0.0, 'idx': 0, 'call_t': time.time(), 'alerted': set(), 'sweep_i': 0,
                        'sweep_t': 0.0}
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

    def _track(self):
        p = self.perception
        if p is None or self.target is None:
            return None
        tr = p.get(self.target)
        if tr is not None and time.time() - tr.last < 0.8:
            self.target_last = {'angle': tr.angle, 'dist': tr.dist, 't': tr.last, 'name': tr.name, 'speed': tr.speed}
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

    def forget_recent(self):
        """Forget who it greeted lately (they may be greeted again at once). For tests and the console."""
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
        if st is not None and st.mode == 'crisis' and self.state != 'follow':
            return False, 'crisis mode: only on "follow me"'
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

    # ---------- what people said (called by the brain) ----------
    def on_speech(self, text, who):
        """Every instruction heard. A customer talking = interest."""
        if who != 'visitor' or self.state in ('off',):
            return
        now = time.time()
        self.engaged_t = now
        if _THANKS.search(text or ''):
            self._feel('love', 2.0)
            self._happy_wiggle()
        if self.state in ('greet', 'offer'):
            self._set('engaged', 'they are talking to me')
        elif self.state == 'idle' and self.perception is not None:
            people = self.perception.people()
            if people:
                tr = max(people, key=lambda t: (t.looking_for(now) > 0, -(t.dist or 9)))
                self.target = tr.id
                tr.greeted = True
                self._set('engaged', 'someone is talking to me')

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
        if not c.get('enabled') or not power:
            if self.state != 'off':
                self._sleep('switched off' if not power else 'life engine switched off')
            return
        if self.state == 'off':
            self._wake()
        p = self.perception
        if p is not None:
            p.hfov, p.vfov = float(c['hfov']), float(c['vfov'])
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
        crisis = st is not None and st.mode == 'crisis'
        if p is not None:
            busy = self.state in ('greet', 'offer', 'engaged') or bool(people)
            # pictures per second: the Coral does its work on its own chip (cheap), the face search runs on
            # the Pi's processor (heavy, and only when the Coral saw someone): more pictures with a Coral.
            coral = bool((p.hello or {}).get('coral'))
            # Following / talking last minutes: more pictures then. Watching lasts all day: few pictures.
            if self.state == 'follow':
                rate = 8
            elif busy:
                rate = 6
            else:
                rate = 4 if crisis else (3 if coral else 2)
            p.set_rate(rate if heat == 'ok' else max(1, rate // 2))

        # things that take over the robot
        if self.state == 'return':
            return self._tick_return()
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
            return self._tick_crisis(people, c)
        if not crisis and self.state == 'crisis':
            self._set('idle', 'standby again')

        handler = {'idle': self._tick_idle, 'greet': self._tick_greet, 'offer': self._tick_offer,
                   'engaged': self._tick_engaged, 'follow': self._tick_follow}.get(self.state, self._tick_idle)
        handler(people, c)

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
        if now < self.cooldown_until or not c.get('greet') or self._busy_talking():
            return None
        greet_known = st.s.get('greet_people', True) if st is not None else True
        greet_strangers = st.s.get('greet_strangers', True) if st is not None else True
        best = None
        for tr in people:
            if tr.greeted or (tr.dist and tr.dist > 4.0) or now - tr.first < 0.6:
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
        tr = self._new_person(people, c)
        if tr is not None:
            self.target, tr.greeted = tr.id, True
            self._set('greet', f"saw {tr.name or 'someone'} {direction_words(self._bearing(tr))}")
            self._greet_t = now
            self._greet_said = False
            return
        # someone it already talked to is still here: keep an eye on them (face contact), quietly
        if people and c.get('look_at_people'):
            tr = min(people, key=lambda t: (-(t.looking_for(now) > 0), t.dist or 9))
            self._look_at(tr, speed=120)
        else:
            self.gaze = None
            self._idle_head(c)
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
            if tr.name:
                self.greeted_names[tr.name] = now
                self._feel('love', 3)
                self._say(random.choice(GREET_KNOWN).format(name=tr.name))
            else:
                self._feel('happy', 3)
                self._say(random.choice(GREET_STRANGER))
            self.alert(f"Said hello to {tr.name or 'someone'} ({direction_words(self._bearing(tr))})", 'person')
            return
        if self._greet_said and not self.is_talking() and now - self.said_t > 0.6:
            self.offer_t = now
            self.no_follow = False
            self._set('offer', f"waiting {c['interest_s']} s to see if they want help")

    def _tick_offer(self, people, c):
        now = time.time()
        tr = self._track() or self._reacquire()
        if tr is None:
            self.stop_moving()
            if now - (self.target_last or {}).get('t', now) > 2.5:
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
            lost_for = now - (self.target_last or {}).get('t', now)
            self._search(c)
            if lost_for > 8:
                self._end_conversation('they left')
            return
        self._look_at(tr, speed=200)
        self._gestures(tr)
        if self._busy_talking():
            self.engaged_t = now
        if not self.no_follow:
            self._follow(tr, c)
        else:
            self.stop_moving()
            self._body_face(tr, c)
        if now - self.engaged_t > 60 and tr.looking_for(now) < 1:
            self._end_conversation('quiet for a minute', speak=True)

    def _tick_follow(self, people, c):
        now = time.time()
        tr = self._track() or self._reacquire()
        if tr is None:
            self.stop_moving()
            self._search(c)
            if now - (self.target_last or {}).get('t', now) > 10:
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
    def _tick_crisis(self, people, c):
        now = time.time()
        st = self._st()
        if self.state != 'crisis':
            self.stop_moving()
            self._set('crisis', 'looking for people to help')
            self._crisis['call_t'] = now
        cr = self._crisis
        tr = self._track()
        if tr is None and people:
            tr = min(people, key=lambda t: t.dist or 9)
            self.target = tr.id
        if tr is not None:
            self._look_at(tr, speed=200)
            self._feel('caring', 1)
            if tr.id not in cr['alerted']:
                cr['alerted'].add(tr.id)
                where = direction_words(self._bearing(tr))
                self.alert(f"Person seen {where}, about {round(tr.dist, 1) if tr.dist else '?'} m"
                           + (f" ({tr.name})" if tr.name else ''), 'person')
                print(f"\n  [life] crisis: person {where} ({tr.name or 'unknown'})")
                if not self._busy_talking() and now - cr['line_t'] > 6:
                    cr['line_t'] = now
                    self._say(CRISIS_FIRST[1].format(name=tr.name) if tr.name else CRISIS_FIRST[0])
                    cr['idx'] = 0
            elif now - cr['line_t'] > 22 and now - self.engaged_t > 10 and not self._busy_talking():
                cr['line_t'] = now
                self._say(CRISIS_LINES[cr['idx'] % len(CRISIS_LINES)])
                cr['idx'] += 1
            return
        # nobody: look around (faster than in standby), call out now and then
        self.target = None
        sweep = [-90, -45, 0, 45, 90, 45, 0, -45]
        rig = self.rig()
        pl = rig.limits()[0] if rig is not None and hasattr(rig, 'limits') else 90
        if now - cr['sweep_t'] > 1.4:
            cr['sweep_t'] = now
            cr['sweep_i'] += 1
            self._look(sweep[cr['sweep_i'] % len(sweep)] * pl / 90, (rig.level() + 18) if rig is not None and hasattr(rig, 'level') else None, 90)
        if (st is None or st.s.get('crisis_scan', True)) and now - cr['call_t'] > 60 and not self._busy_talking():
            cr['call_t'] = now
            self._say(CRISIS_CALL)
        ok, _ = self.motion_ok()
        if (ok and c.get('auto_move') and c.get('look_behind') and now - self.last_person_t > 20
                and now - self.last_behind_t > 45 and not self.body_busy and self.nav is not None):
            self.last_behind_t = now
            self._turn_body_async(180, back_after=4.0)

    # ---------- endings ----------
    def _not_interested(self, speak=True, why='no interest'):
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

    def _look_at(self, tr, speed=200):
        """Face contact: turn the head toward the person (part of the way each tick = smooth)."""
        rig = self.rig()
        c = self.cfg()
        b = self._bearing(tr)
        gx = _clamp(b / 60.0, -1, 1)
        gy = _clamp(tr.elev / 25.0, -1, 1)
        self.gaze = (round(gx, 2), round(gy, 2))
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None or not c.get('look_at_people'):
            return
        want_pan = b
        # framing: the face a little above the middle of the picture (like a photo), so the whole head stays in it
        want_tilt = rig.level() + tr.elev - FACE_HIGH * float(c.get('vfov', 48))
        cur_pan, cur_tilt = rig.angle('pan'), rig.angle('tilt')
        new_pan = cur_pan + HEAD_GAIN * (want_pan - cur_pan) if abs(want_pan - cur_pan) > 2.0 else None
        new_tilt = cur_tilt + HEAD_GAIN * (want_tilt - cur_tilt) if abs(want_tilt - cur_tilt) > 2.0 else None
        if new_pan is not None or new_tilt is not None:
            rig.look(pan=new_pan, tilt=new_tilt, speed=speed)

    def _gestures(self, tr):
        """Little nods while it talks, a thinking tilt while the AI thinks."""
        if not self.cfg().get('lively'):
            return
        rig = self.rig()
        if rig is None or not getattr(rig, 'tracking_ok', False) or rig.ready() is not None:
            return
        now = time.time()
        if self.is_talking() and now - self._nod_t > 1.3:
            self._nod_t = now
            t = rig.angle('tilt')
            rig.look(tilt=t + 6, speed=60)
            threading.Timer(0.4, lambda: rig.look(tilt=t, speed=60)).start()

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
            idle['next'] = now + random.uniform(0.8, 1.5)
            return
        # calm looks over the WHOLE allowed range (it used only 3/4 of it), and up and down too: mostly up where
        # standing people's faces are (a small robot), sometimes straight ahead, now and then down at the floor
        pan = 0 if random.random() < 0.25 else random.choice([-1, 1]) * random.uniform(15, max(15, pl))
        r = random.random()
        if r < 0.6:
            tilt = lvl + random.uniform(15, 40)
        elif r < 0.9:
            tilt = lvl + random.uniform(0, 12)
        else:
            tilt = random.uniform(0, max(0.0, lvl - 3)) if lvl > 5 else 0
        rig.look(pan=pan, tilt=_clamp(tilt, 0, tr), speed=random.uniform(40, 70))
        idle['next'] = now + random.uniform(2.5, 6.0)

    def _search(self, c):
        """Lost the person: look where they were going; turn the body if beyond the head's reach."""
        last = self.target_last
        rig = self.rig()
        if not last or rig is None or not getattr(rig, 'tracking_ok', False):
            return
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

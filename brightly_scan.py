#!/usr/bin/env python3
"""
BRIGHTLY LOOK-AROUND SCAN + CAMERA SERVOS ("the head").

The camera sits on two Tower Pro SG90 servos (both 180°): the LOWER one turns it left/right (pan),
the UPPER one tips it up/down (tilt). Since session 9 they are driven by the Arduino Mega (sketch v4:
pins D30 = pan, D31 = tilt). The Mega checks the limits itself, so the camera cable is safe even if a
command from here is wrong:
    pan : at most `pan_limit` (90) degrees left or right of the front
    tilt: never below the MARK (the lowest point KK chose), at most `tilt_range` (90) degrees above it
Set-up once in the console (Settings > Camera servos > Set up): horns off, centre both, check the
directions, horns back on (camera to the front / at the mark). See docs/PARTS_GUIDE.md §10.

Look around: say "Rover, look around" (or press "Look around" in the portal). The head looks
left .. right (5 photos), and the robot turns on the spot to look behind too (setting body_turn),
works out what is where (Coral objects, known faces, distance sensors), asks a vision AI (Gemini,
when online) to describe the surroundings and says a short summary.
Results: ~/brightly_data/scans/<time>/ (photos + report.json, the last 10 scans).

The older way (driver 'pi': servos on the Pi's GPIO12/13 with gpiozero, also a 360° pan servo) is
still here (ServoRig) but not used unless Settings > Camera servos > driver = Pi.
Settings: brightly_state 'scan'.
"""
import collections
import json
import os
import re
import shutil
import threading
import time

DATA = os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data'))
SCANS = os.path.join(DATA, 'scans')
KEEP = 10
SETTLE_S = 0.5            # wait after a move so the photo isn't blurred

DEFAULTS = {'driver': 'mega', 'pan': '180', 'tilt': '180',
            # Mega (sketch v4): servo angle at the front / at the mark, how far they may go, which way
            'pan_center': 90, 'pan_limit': 90, 'pan_dir': 1,
            'tilt_mark': 90, 'tilt_range': 90, 'tilt_dir': 1,
            'look_level': 0,      # degrees above the mark where the camera looks straight ahead
            'look_floor': 0,      # degrees above the mark for the floor photo (0 = the mark itself)
            'servo_speed': 180,   # degrees per second
            'calibrated': False,  # set-up done: until then the servos stay off (no surprise moves)
            'body_turn': True,    # look around: also turn the robot on the spot to see behind
            # Pi GPIO driver (old)
            'pan_pin': 12, 'tilt_pin': 13, 'turn_s': 2.0, 'speed': 0.4,
            'tilt_level': 90, 'tilt_down': 60, 'steps': 8, 'flip': False, 'ai': True}
HEAD_FILE = os.path.join(DATA, 'head.json')      # where the head was last (so switching on doesn't jump)

DIR_NAMES = [(0, 'front'), (45, 'front right'), (90, 'right'), (135, 'back right'), (180, 'behind'),
             (225, 'back left'), (270, 'left'), (315, 'front left'), (360, 'front')]


def direction_name(deg):
    """Degrees clockwise from the front (-180..360) -> 'front', 'left', 'back right'..."""
    d = deg % 360
    return min(DIR_NAMES, key=lambda p: abs(p[0] - d))[1]


def settings():
    try:
        import brightly_state
        return dict(DEFAULTS, **brightly_state.get_state().s.get('scan', {}))
    except Exception:
        return dict(DEFAULTS)


def hfov():
    """How wide the camera sees (degrees across), from Settings > Behaviour (Pi camera v2: 62)."""
    try:
        import brightly_state
        return float(brightly_state.get_state().s.get('life', {}).get('hfov', 62))
    except Exception:
        return 62.0


def _profiles(path, w=160, h=120):
    """A photo as two brightness profiles (column means, row means), each with its slow trend taken out."""
    from PIL import Image
    im = Image.open(path).convert('L').resize((w, h))
    px = list(im.getdata())
    cols = [sum(px[r * w + c] for r in range(h)) / h for c in range(w)]
    rows = [sum(px[r * w:(r + 1) * w]) / w for r in range(h)]

    def detrend(v, k=9):
        n = len(v)
        return [v[i] - sum(v[max(0, i - k):i + k + 1]) / len(v[max(0, i - k):i + k + 1]) for i in range(n)]
    return detrend(cols), detrend(rows)


def _best_shift(a, b, max_frac=0.42):
    """How far profile b is moved against a (+ = toward the end), as a part of the length, and how sure (0-1)."""
    n = len(a)
    m = int(n * max_frac)
    costs = []
    for s in range(-m, m + 1):
        pairs = [(a[i], b[i + s]) for i in range(max(0, -s), min(n, n - s))]
        if len(pairs) < n * 0.4:
            continue
        costs.append((sum(abs(x - y) for x, y in pairs) / len(pairs), s))
    costs.sort()
    best, s = costs[0]
    others = sorted(c for c, t in costs if abs(t - s) > 4)
    typical = others[len(others) // 2] if others else best
    sure = max(0.0, min(1.0, 1 - best / typical)) if typical > 0 else 0.0
    return s / n, sure


def image_shift(path_a, path_b):
    """How far the scene moved from photo a to photo b: (dx, dy, sure) with dx/dy as parts of the width/height
    (+ = to the right / down)."""
    ca, ra = _profiles(path_a)
    cb, rb = _profiles(path_b)
    dx, sx = _best_shift(ca, cb)
    dy, sy = _best_shift(ra, rb)
    return dx, dy, sx, sy


def spread(limit, fov):
    """Photo directions from -limit to +limit with (almost) no overlap: each photo sees fov degrees across,
    so photos ~fov apart don't show the same person twice (they were 45° apart with a 62° camera: 17° overlap)."""
    if limit <= 0:
        return [0]
    n = int(-(-(2 * limit) // fov)) + 1                 # ceil(2*limit / fov) + 1
    return [round(-limit + i * 2 * limit / (n - 1)) for i in range(n)]


def behind_plan(limit, fov):
    """After turning round 180°: only the directions the front photos did not see (no side photographed twice).
    Returns head angles for the turned robot."""
    left = 360 - (2 * limit + fov)                    # degrees still unseen, centred behind
    if left <= 0:
        return []
    half = min(float(limit), max(0.0, left / 2 - fov / 2))   # the head can't turn further than its limit
    return spread(half, fov) if half >= 1 else [0]


def _mode():
    try:
        import brightly_state
        return brightly_state.get_state().mode
    except Exception:
        return 'standby'


# ───────────────────────── the servos ─────────────────────────
class ServoRig:
    """The pan (360 continuous or 180) and tilt (180) servos. Every method is safe to call when the
    servos or gpiozero are missing: it just does nothing and `error` says why."""

    def __init__(self):
        self.cfg = settings()
        self.pan = self.tilt = None
        self.error = None
        self.pos = 0.0                 # pan: degrees clockwise from the front (360: counted, no wrap)
        self._key = None
        self._err_t = 0.0
        self.lock = threading.RLock()

    # ---------- setup ----------
    def _open(self):
        """(Re)create the gpiozero devices when the settings changed."""
        cfg = settings()
        key = (cfg['pan'], cfg['pan_pin'], cfg['tilt'], cfg['tilt_pin'])
        self.cfg = cfg
        if key == self._key and (self.error is None or time.time() - self._err_t < 60):
            return                     # same settings (a failed start is retried once a minute)
        self.close()
        self._key = key
        if cfg['pan'] == 'none' and cfg['tilt'] == 'none':
            self.error = None
            return
        try:
            from gpiozero import AngularServo, Servo
        except ImportError:
            self.error = 'gpiozero is not installed (sudo apt install python3-gpiozero)'
            self._err_t = time.time()
            return
        try:
            # Tower Pro micro servos (KK's): SG90 180° = 0.5-2.4 ms for 0-180°; SG90 / MG90S 360° continuous =
            # 1.5 ms stop, 1.0 / 2.0 ms full speed each way. 2.4 ms (not 2.5) so the SG90 never pushes on its end stop.
            if cfg['pan'] == '360':
                # continuous servo: value -1..1 = full speed one way..the other, None = stop
                self.pan = Servo(cfg['pan_pin'], initial_value=None, min_pulse_width=1 / 1000, max_pulse_width=2 / 1000)
            elif cfg['pan'] == '180':
                self.pan = AngularServo(cfg['pan_pin'], initial_angle=None, min_angle=0, max_angle=180,
                                        min_pulse_width=0.5 / 1000, max_pulse_width=2.4 / 1000)
            if cfg['tilt'] == '180':
                self.tilt = AngularServo(cfg['tilt_pin'], initial_angle=None, min_angle=0, max_angle=180,
                                         min_pulse_width=0.5 / 1000, max_pulse_width=2.4 / 1000)
            self.error = None
            self.pos = 0.0
        except Exception as e:
            self.close()
            self._key = key
            self._err_t = time.time()
            self.error = f'servos could not start: {type(e).__name__}: {e}'[:200]

    def close(self):
        for dev in (self.pan, self.tilt):
            try:
                if dev is not None:
                    dev.close()
            except Exception:
                pass
        self.pan = self.tilt = None
        self._key = None

    @property
    def can_pan(self):
        with self.lock:
            self._open()
            return self.pan is not None

    def describe(self):
        with self.lock:
            self._open()
            cfg = self.cfg
            if self.error:
                return f'servos off ({self.error})'
            parts = []
            if self.pan is not None:
                parts.append(f"{cfg['pan']}° pan servo on GPIO{cfg['pan_pin']}")
            if self.tilt is not None:
                parts.append(f"tilt servo on GPIO{cfg['tilt_pin']}")
            return ' + '.join(parts) if parts else 'no camera servos (the camera looks straight ahead)'

    def status(self):
        with self.lock:
            self._open()
            return {'ok': self.error is None, 'error': self.error, 'text': self.describe(),
                    'pan': self.cfg['pan'] if self.pan is not None else 'none',
                    'tilt': self.cfg['tilt'] if self.tilt is not None else 'none',
                    'pos': round(self.pos % 360), 'settings': self.cfg}

    # ---------- moves ----------
    def _spin(self, seconds, direction):
        """360 servo: turn for `seconds` (direction +1 = clockwise), then stop."""
        if seconds <= 0.02:
            return
        sign = -direction if self.cfg.get('flip') else direction
        try:
            self.pan.value = max(-1.0, min(1.0, sign * float(self.cfg['speed'])))
            time.sleep(seconds)
        finally:
            self.pan.value = None             # detach = stop (no pulses)

    def _angle(self, dev, angle, hold=0.45):
        angle = max(0, min(180, float(angle)))
        try:
            dev.angle = angle
            time.sleep(hold)                  # give it time to get there
        finally:
            dev.angle = None                  # detach: no buzzing or jitter while it waits

    def pan_to(self, deg):
        """Point the camera `deg` degrees clockwise from the front. 360 servo: 0..359 counted from
        the front without wrapping, so going back to 0 always unwinds the cable."""
        with self.lock:
            self._open()
            if self.pan is None:
                return False
            if self.cfg['pan'] == '360':
                diff = deg - self.pos
                self._spin(abs(diff) / 360.0 * float(self.cfg['turn_s']), 1 if diff > 0 else -1)
            else:
                deg = max(-90, min(90, deg))
                self._angle(self.pan, 90 + (deg if self.cfg.get('flip') else -deg))
            self.pos = deg
            return True

    def front(self):
        return self.pan_to(0)

    def tilt_to(self, which):
        """'level', 'down' (floor) or 'up', or an angle."""
        with self.lock:
            self._open()
            if self.tilt is None:
                return False
            level, down = int(self.cfg['tilt_level']), int(self.cfg['tilt_down'])
            angle = {'level': level, 'down': down, 'up': level + (level - down)}.get(which, which)
            self._angle(self.tilt, angle)
            return True

    # ---------- what the scan and the life engine ask every rig ----------
    kind = 'pi'
    tracking_ok = False            # software PWM + detach after every move: too jumpy to follow faces

    def view_plan(self):
        with self.lock:
            self._open()
            if self.pan is None:
                return [0]
            if self.cfg['pan'] == '360':
                n = max(1, int(self.cfg['steps']))
                return [round(i * 360 / n, 1) for i in range(n)]
            return [-90, -45, 0, 45, 90]

    def floor_ok(self):
        with self.lock:
            self._open()
            return self.tilt is not None

    def relax(self):
        pass                       # this driver always switches the signal off after a move

    def head(self):
        return {'pan': round(self.pos), 'tilt': None, 'on': False, 'moving': False}

    # ---------- portal test buttons ----------
    def test(self, action):
        """'left' / 'right' (nudge 1/16 turn, sets that as the new front), 'turn' (one full turn,
        to calibrate turn_s), 'front', 'level' / 'down' / 'up' (tilt), 'wiggle' (quick check)."""
        with self.lock:
            self._open()
            if self.error:
                return False, self.error
            cfg = self.cfg
            if action in ('left', 'right'):
                if self.pan is None:
                    return False, 'no pan servo set up'
                if cfg['pan'] == '360':
                    self._spin(float(cfg['turn_s']) / 16, 1 if action == 'right' else -1)
                    self.pos = 0.0           # wherever it points now is the front
                    return True, f'Nudged {action}. If the camera now looks straight ahead, that is the front.'
                self.pan_to(self.pos + (22.5 if action == 'right' else -22.5))
                return True, f'Turned {action} (now {round(self.pos)}° from the front).'
            if action == 'turn':
                if cfg['pan'] != '360' or self.pan is None:
                    return False, 'only for a 360 servo'
                self._spin(float(cfg['turn_s']), 1)
                return True, (f"Turned for {cfg['turn_s']} s. Not exactly one full turn? Make turn_s bigger "
                              f"if it stopped short, smaller if it went past.")
            if action == 'front':
                return (True, 'Facing the front.') if self.front() else (False, 'no pan servo set up')
            if action in ('level', 'down', 'up'):
                return (True, f'Tilted {action}.') if self.tilt_to(action) else (False, 'no tilt servo set up')
            if action == 'wiggle':
                done = []
                if self.pan is not None:
                    if cfg['pan'] == '360':
                        self._spin(0.25, 1)
                        self._spin(0.25, -1)
                    else:
                        self._angle(self.pan, 70, 0.3)
                        self._angle(self.pan, 110, 0.3)
                        self._angle(self.pan, 90, 0.3)
                    done.append('pan')
                if self.tilt is not None:
                    self._angle(self.tilt, int(cfg['tilt_level']) - 15, 0.3)
                    self._angle(self.tilt, int(cfg['tilt_level']), 0.3)
                    done.append('tilt')
                return (True, 'Wiggled the ' + ' and '.join(done) + ' servo.') if done else (False, 'no servos set up')
            return False, f'unknown test: {action}'


# ───────────────────────── the servos on the Arduino Mega (sketch v4) ─────────────────────────
class MegaRig:
    """Both SG90 servos on the Arduino Mega: D30 = pan (lower), D31 = tilt (upper, the camera).
    Commands over the robot's USB link (rover_brain.SerialLink.send_cmd):
        Y<centre>,<limit>,<dir>,<mark>,<dir>,<range>,<speed>,<start pan>,<start tilt>;   set-up
        P<deg>[,<speed>];  pan, degrees from the front (+ = right)
        U<deg>[,<speed>];  tilt, degrees above the mark (0 = the mark = lowest allowed)
        X                  relax (no pulses)
    The Mega clamps every move to the limits (pan ±limit, tilt 0..range), so the cable is safe.
    Angles here: pan = degrees right of the robot's front (negative = left), tilt = degrees above the mark."""

    kind = 'mega'
    tracking_ok = True

    def __init__(self):
        self.cfg = settings()
        self.link = None                   # rover_brain.SerialLink, set by the brain
        self.lock = threading.RLock()
        self.error = None
        self.configured = False            # Y sent since the Mega last started
        self.setup_mode = False            # the set-up wizard is running (servos centred, horns off)
        self.on = False                    # pulses running (as far as we know)
        self.pos = 0.0                     # pan (the name the old scan code uses)
        saved = _load_json(HEAD_FILE, {})
        self._now = {'pan': float(saved.get('pan', 0)), 'tilt': float(saved.get('tilt', 0))}
        self._move = {a: (0.0, self._now[a], self._now[a], 0.0) for a in ('pan', 'tilt')}   # (t0, from, to, deg/s)
        # the moves before the latest one (session 16): a picture arrives ~0.2 s late, maybe after the next move
        # started; where the head was when it was TAKEN comes from the move running then
        self._past = {a: collections.deque(maxlen=10) for a in ('pan', 'tilt')}
        self._saved = dict(self._now)
        self._saved_t = 0.0
        self.last_report = None
        self.hold_until = 0.0              # the operator is adjusting the head (Settings): nothing else moves it
        self.hold_why = ''                 # session 16: '' = adjusting in Settings, else what was asked ("look to the front")

    # ---------- limits (the same rules as the Mega) ----------
    def limits(self):
        c = self.cfg
        pl = int(c['pan_limit']) if c.get('pan') != 'none' else 0
        tr = int(c['tilt_range']) if c.get('tilt') != 'none' else 0
        return pl, tr

    def clamp(self, axis, deg):
        pl, tr = self.limits()
        if axis == 'pan':
            return max(-pl, min(pl, float(deg)))
        return max(0.0, min(float(tr), float(deg)))

    # ---------- link ----------
    def _ok_link(self):
        link = self.link
        if link is None or not getattr(link, 'connected', False):
            return 'the Arduino is not connected'
        if not link.is_v4():
            return f"the Arduino sketch is older than v4.0 ({link.firmware or '?'}): upload sketch v4 (STARTUP_PROCEDURE §3)"
        return None

    def ready(self, need_setup=True):
        """None if the head can move, else why not (a sentence for the console)."""
        self.cfg = settings()
        if self.cfg.get('pan') == 'none' and self.cfg.get('tilt') == 'none':
            return 'no camera servos chosen (Settings > Camera servos)'
        why = self._ok_link()
        if why:
            return why
        if need_setup and not self.cfg.get('calibrated') and not self.setup_mode:
            return 'the camera servos are not set up yet: Settings > Camera servos > Set up'
        return None

    def _send(self, cmd):
        link = self.link
        if link is None:
            return False
        return link.send_cmd(cmd)

    def has_travel(self):
        """Sketch v4.1 or newer: the servo travel (W) can be set."""
        link = self.link
        return link is not None and hasattr(link, 'version') and link.version() >= (4, 1)

    @staticmethod
    def travel_us(pct):
        return max(1000, min(3000, int(round(1900 * float(pct) / 100))))

    def send_travel(self):
        c = self.cfg
        if not self.has_travel():
            return False
        return self._send(f"W{self.travel_us(c.get('pan_travel', 100))},{self.travel_us(c.get('tilt_travel', 100))}")

    def max_speed(self):
        return max(20, min(240, int(self.cfg.get('head_speed', 90))))

    def configure(self, centre=None, mark=None):
        """Send Y with the settings (or the set-up wizard's middle position). Start = where we think they are."""
        with self.lock:
            self.cfg = c = settings()
            pl, tr = self.limits()
            pc = int(centre if centre is not None else c['pan_center'])
            tm = int(mark if mark is not None else c['tilt_mark'])
            start_p, start_t = round(self.angle('pan')), round(self.angle('tilt'))
            self.send_travel()                     # v4.1: the servo travel first, so the first pulse is right
            cmd = (f"Y{pc},{pl},{1 if int(c['pan_dir']) >= 0 else -1},{tm},{1 if int(c['tilt_dir']) >= 0 else -1},"
                   f"{tr},{min(int(c['servo_speed']), self.max_speed())},{max(-90, min(90, start_p))},{max(0, min(90, start_t))}")
            ok = self._send(cmd)
            self.configured = ok
            self.on = ok
            self.error = None if ok else 'could not send the servo set-up to the Arduino'
            return ok

    def resync(self):
        """The Mega restarted (READY): its servos are off again. Send the set-up if we had one."""
        self.configured = False
        self.on = False
        if self.ready() is None:
            self.configure()

    def on_report(self, pan, tilt, on):
        """'SV pan=.. tilt=.. on=..' from the Mega: a move finished there."""
        self.last_report = {'pan': pan, 'tilt': tilt, 'on': on, 't': time.time()}
        with self.lock:
            now = time.time()
            for axis, v in (('pan', pan), ('tilt', tilt)):
                t0, a0, a1, spd = self._move[axis]
                dur = abs(a1 - a0) / spd if spd else 0
                if now - t0 >= dur - 0.05:         # no newer command on its way: take the Mega's number
                    self._past[axis].append(self._move[axis])
                    self._move[axis] = (now, float(v), float(v), 0.0)
            self.on = bool(on)
            self.pos = self.angle('pan')

    # ---------- where the head is ----------
    def angle(self, axis, t=None):
        """Estimated angle at time t (default now): moves run at a known speed on the Mega."""
        mv = self._move[axis]
        if t is not None and t < mv[0]:
            for old in reversed(list(self._past[axis])):   # before the latest move: the move running then
                if old[0] <= t:
                    mv = old
                    break
        t0, a0, a1, spd = mv
        if not spd or a0 == a1:
            return a1
        dur = abs(a1 - a0) / spd
        k = (( (t or time.time()) - t0) / dur) if dur > 0 else 1.0
        return a0 + (a1 - a0) * max(0.0, min(1.0, k))

    def head(self, t=None):
        return {'pan': round(self.angle('pan', t), 1), 'tilt': round(self.angle('tilt', t), 1), 'on': self.on,
                'moving': any(self.angle(a) != self._move[a][2] for a in ('pan', 'tilt'))}

    def busy_until(self, axes=('pan', 'tilt')):
        return max(self._move[a][0] + (abs(self._move[a][2] - self._move[a][1]) / self._move[a][3]
                                        if self._move[a][3] else 0) for a in axes)

    def _remember(self):
        now = time.time()
        cur = {a: round(self._move[a][2], 1) for a in ('pan', 'tilt')}
        if cur != self._saved and now - self._saved_t > 3:
            self._saved, self._saved_t = cur, now
            try:
                _save_json(HEAD_FILE, cur)
            except OSError:
                pass

    # ---------- moving ----------
    def held(self):
        return time.time() < self.hold_until

    def hold(self, seconds, why=''):
        """Session 16 (KK: "I asked it to look at the front, it is not looking front"): a person told the head where to
        look. Alive, face contact and tracking leave it there for `seconds` (or until release_hold)."""
        self.hold_until = time.time() + float(seconds)
        self.hold_why = why

    def release_hold(self):
        was = self.held()
        self.hold_until = 0.0
        self.hold_why = ''
        return was

    def asked_hold(self):
        """What a person asked the head to do, while it is held for that ('' otherwise)."""
        return self.hold_why if self.held() else ''

    def look(self, pan=None, tilt=None, speed=None, force=False):
        """Point the head (non-blocking). Returns False (and sets error) if it can't move now. While the operator
        adjusts the head in Settings (held), only force=True moves it (the buttons, a look-around)."""
        with self.lock:
            if not force and self.held() and threading.get_ident() != getattr(self, '_button_tid', None):
                return False
            why = self.ready()
            if why:
                self.error = why
                return False
            if not self.configured:
                self.configure()
            # never faster than "Head speed" (Settings > Camera servos; KK: slower than before)
            spd = max(10, min(self.max_speed(), int(speed or self.cfg['servo_speed'])))
            now = time.time()
            ok = True
            for axis, val, letter in (('pan', pan, 'P'), ('tilt', tilt, 'U')):
                if val is None:
                    continue
                goal = round(self.clamp(axis, val))
                cur = self.angle(axis, now)
                if goal == round(self._move[axis][2]) and self.on:
                    continue                       # already going there
                if self._send(f"{letter}{goal},{spd}"):
                    self._past[axis].append(self._move[axis])
                    self._move[axis] = (now, cur, float(goal), float(spd))
                else:
                    ok = False
            self.on = self.on or ok
            self.error = None if ok else 'could not send to the Arduino'
            self.pos = self._move['pan'][2]
            self._remember()
            return ok

    def wait(self, extra=0.0, limit=4.0):
        end = min(time.time() + limit, self.busy_until() + extra)
        while time.time() < end:
            time.sleep(0.02)

    def relax(self):
        with self.lock:
            if self._ok_link() is None and self.on:
                self._send('X')
            self.on = False
            self._saved_t = 0
            self._remember()

    # ---------- what the scan uses ----------
    @property
    def can_pan(self):
        return self.ready() is None and self.limits()[0] > 0

    def level(self):
        return self.clamp('tilt', self.cfg.get('look_level', 0))

    def view_plan(self):
        pl = self.limits()[0] if self.ready() is None else 0
        return spread(pl, hfov())

    def behind_plan(self):
        pl = self.limits()[0] if self.ready() is None else 0
        return behind_plan(pl, hfov()) if pl > 0 else []

    def floor_ok(self):
        return (self.ready() is None and self.limits()[1] > 0
                and self.clamp('tilt', self.cfg.get('look_floor', 0)) + 5 <= self.level())

    def pan_to(self, deg):
        ok = self.look(pan=deg, force=True)
        if ok:
            self.wait(extra=0.15)
        return ok

    def front(self):
        return self.pan_to(0)

    def tilt_to(self, which):
        """'level' (straight ahead), 'down' (the floor photo; never below the mark), 'up', or degrees above the mark."""
        lvl = self.level()
        deg = {'level': lvl, 'down': self.cfg.get('look_floor', 0), 'up': lvl + 30}.get(which, which)
        ok = self.look(tilt=float(deg), force=True)
        if ok:
            self.wait(extra=0.15)
        return ok

    def describe(self):
        why = self.ready(need_setup=False)
        if why:
            return f'camera servos off ({why})'
        pl, tr = self.limits()
        state = 'set up' if self.cfg.get('calibrated') else 'NOT set up yet'
        return (f"SG90 servos on the Arduino Mega (pan D30 ±{pl}°, tilt D31 0..{tr}° above the mark), {state}")

    def status(self):
        self.cfg = settings()
        pl, tr = self.limits()
        why = self.ready()
        return {'ok': why is None, 'error': why or self.error, 'text': self.describe(), 'driver': 'mega',
                'pan': self.cfg['pan'] if pl else 'none', 'tilt': self.cfg['tilt'] if tr else 'none',
                'pos': round(self.angle('pan')), 'head': self.head(), 'limits': {'pan': pl, 'tilt': tr},
                'setup_mode': self.setup_mode, 'calibrated': bool(self.cfg.get('calibrated')),
                'travel_ok': self.has_travel(), 'max_speed': self.max_speed(),
                'held_s': max(0, round(self.hold_until - time.time())), 'held_why': self.asked_hold(),
                'last_report': self.last_report, 'settings': self.cfg}

    # ---------- console buttons and the set-up wizard ----------
    def _save(self, **changes):
        import brightly_state
        st = brightly_state.get_state()
        st.update(source='servo set-up', scan=dict(st.s.get('scan', {}), **changes))
        self.cfg = settings()

    def test(self, action):
        """Console buttons. Set-up wizard: setup_middle, setup_show_right, setup_show_up, setup_flip_pan,
        setup_flip_tilt, setup_done, setup_cancel. Fine-tuning: centre_left/right, mark_up/down, level_up/down,
        save_level. Tests: look_left/right/up/level, front, wiggle, relax."""
        with self.lock:
            self.cfg = c = settings()
            why = self._ok_link()
            if why:
                return False, why
            if action == 'done':                  # "Done adjusting": Alive may move the head again at once
                self.release_hold()
                return True, 'Done: Brightly moves its head by itself again.'
            if not action.startswith('setup_'):
                self.hold(60)                         # Alive / face contact leave the head alone while you adjust it
            self._button_tid = threading.get_ident()   # this thread's moves still go through
            try:
                return self._test(action, c)
            finally:
                self._button_tid = None

    def _test(self, action, c):
        with self.lock:
            if action == 'setup_middle':
                self.setup_mode = True
                self._move = {a: (time.time(), 0.0, 0.0, 0.0) for a in ('pan', 'tilt')}
                self._past = {a: collections.deque(maxlen=10) for a in ('pan', 'tilt')}
                if not self.configure(centre=90, mark=90):
                    return False, 'could not talk to the Arduino'
                self.look(pan=0, tilt=0, speed=60)
                return True, ('Both servos are now in their middle (90°). With the horns OFF, put a small piece of tape '
                              'on each shaft as a pointer, then press the two "show" buttons.')
            if action in ('setup_show_right', 'setup_show_up'):
                if not self.setup_mode:
                    return False, 'press "Centre both" first (step 2)'
                axis = 'pan' if action == 'setup_show_right' else 'tilt'
                self.look(**{axis: 30}, speed=60)
                self.wait(extra=1.0)
                self.look(**{axis: 0}, speed=60)
                self.wait(extra=0.2)
                return True, ('Did the shaft turn the way the camera should turn RIGHT (seen from behind the robot)? '
                              'If not, press "Other way".' if axis == 'pan' else
                              'Did the shaft turn the way that LIFTS the camera? If not, press "Other way".')
            if action in ('setup_flip_pan', 'setup_flip_tilt'):
                key = 'pan_dir' if action == 'setup_flip_pan' else 'tilt_dir'
                self._save(**{key: -int(c[key])})
                if self.setup_mode:
                    self.configure(centre=90, mark=90)
                return True, f"Changed: {'right' if key == 'pan_dir' else 'up'} is now the other way. Press show again to check."
            if action == 'setup_done':
                if not self.setup_mode:
                    return False, 'press "Centre both" first (step 2)'
                self._save(pan_center=90, tilt_mark=90, calibrated=True,
                           look_level=min(int(c.get('look_level', 0)), int(c['tilt_range'])))
                self.setup_mode = False
                self._move = {a: (time.time(), 0.0, 0.0, 0.0) for a in ('pan', 'tilt')}
                self._past = {a: collections.deque(maxlen=10) for a in ('pan', 'tilt')}
                self.configure()
                return True, ('Saved: front = where the camera looks now, mark = its lowest point. It can only go up '
                              'from here. Next: set "looks straight ahead" with ▲ / ▼, then try the test buttons.')
            if action == 'setup_cancel':
                self.setup_mode = False
                self.relax()
                return True, 'Set-up stopped, servos relaxed.'
            # ---- the easy "Head position" card: move it live, then say "this is the front / lowest / ahead" ----
            if action.startswith(('jog_pan:', 'jog_tilt:')):
                if not c.get('calibrated'):
                    return False, 'do the set-up first (once)'
                axis = 'pan' if action.startswith('jog_pan') else 'tilt'
                try:
                    step = max(-30.0, min(30.0, float(action.split(':', 1)[1])))
                except ValueError:
                    return False, 'bad step'
                self.look(**{axis: self._move[axis][2] + step}, speed=40)
                self.wait(extra=0.05, limit=2)
                return True, self._where()
            if action in ('set_front', 'set_mark', 'set_level'):
                if not c.get('calibrated'):
                    return False, 'do the set-up first (once)'
                self.wait(limit=2)
                pan, tilt = round(self.angle('pan')), round(self.angle('tilt'))
                if action == 'set_front':
                    self._save(pan_center=max(0, min(180, int(c['pan_center']) + int(c['pan_dir']) * pan)))
                    self._move['pan'] = (time.time(), 0.0, 0.0, 0.0)
                    self._past['pan'].clear()
                    self.configure()
                    return True, f"Saved: the camera looks to the FRONT here (servo angle {settings()['pan_center']}°). Left/right limits count from here."
                if action == 'set_mark':
                    self._save(tilt_mark=max(0, min(180, int(c['tilt_mark']) + int(c['tilt_dir']) * tilt)),
                               look_level=max(0, int(c.get('look_level', 0)) - tilt),
                               look_floor=max(0, int(c.get('look_floor', 0)) - tilt))
                    self._move['tilt'] = (time.time(), 0.0, 0.0, 0.0)
                    self._past['tilt'].clear()
                    self.configure()
                    return True, (f"Saved: this is the LOWEST point (servo angle {settings()['tilt_mark']}°). "
                                  f"It never goes below it. (Lower than this: 'Lowest point 2° down', only if the cable has room.)")
                self._save(look_level=max(0, min(int(c['tilt_range']), tilt)))
                return True, f'Saved: "straight ahead" = {tilt}° above the lowest point.'
            if action in ('full_left', 'full_right', 'full_up', 'full_down'):
                why = self.ready()
                if why:
                    return False, why
                pl, tr = self.limits()
                mv = {'full_left': {'pan': -pl}, 'full_right': {'pan': pl}, 'full_up': {'tilt': tr}, 'full_down': {'tilt': 0}}[action]
                if not self.look(**mv, speed=60):
                    return False, f"could not move: {self.error or 'no answer from the Arduino'}"
                self.wait(extra=0.1, limit=5)
                # the servo itself only turns 0..180°: a front that is not in its middle leaves less room on one side
                cen, d = int(c['pan_center']), int(c['pan_dir'])
                room = {'full_right': (180 - cen) if d > 0 else cen, 'full_left': cen if d > 0 else (180 - cen)}.get(action)
                if room is not None and room < pl:
                    return True, (self._where() + f' NOTE: the servo can only turn {room}° to that side: the front is at servo angle '
                                  f'{cen}°, not in the servo\'s middle (90°). Fix: First-time set-up (horns off) and fit the horn '
                                  f'with the camera to the front while the servo is centred; or accept {room}°.')
                return True, (self._where() + ' If the camera turned less than you expected (e.g. 60° instead of 90°), raise '
                              '"Turn range" for that servo and try again. Lower it if the servo buzzes at the end.')
            if action in ('centre_left', 'centre_right', 'mark_up', 'mark_down'):
                if not c.get('calibrated'):
                    return False, 'do the set-up first'
                if action.startswith('centre'):
                    step = 2 * int(c['pan_dir']) * (1 if action == 'centre_right' else -1)
                    self._save(pan_center=max(0, min(180, int(c['pan_center']) + step)))
                    self.configure()
                    self.look(pan=0, speed=60)
                    return True, f"Front moved a little {'right' if action == 'centre_right' else 'left'} (centre angle {settings()['pan_center']}°)."
                step = 2 * int(c['tilt_dir']) * (1 if action == 'mark_up' else -1)
                self._save(tilt_mark=max(0, min(180, int(c['tilt_mark']) + step)))
                self.configure()
                self.look(tilt=0, speed=40)
                return True, (f"Mark moved {'up' if action == 'mark_up' else 'DOWN'} 2° (mark angle {settings()['tilt_mark']}°)."
                              + ('' if action == 'mark_up' else ' Careful: only if the cable is not pulled.'))
            if action in ('level_up', 'level_down', 'save_level'):
                if not c.get('calibrated'):
                    return False, 'do the set-up first'
                lvl = self.level()
                if action != 'save_level':
                    lvl = self.clamp('tilt', lvl + (5 if action == 'level_up' else -5))
                    self._save(look_level=int(lvl))
                self.look(tilt=lvl, speed=60)
                return True, f'"Straight ahead" = {int(lvl)}° above the mark.' + (' (the mark itself)' if lvl == 0 else '')
            why = self.ready()
            if why:
                return False, why
            pl, tr = self.limits()
            moves = {'look_left': {'pan': -pl}, 'look_right': {'pan': pl}, 'front': {'pan': 0},
                     'left': {'pan': -min(pl, 45)}, 'right': {'pan': min(pl, 45)},
                     'look_up': {'tilt': min(tr, self.level() + 30)}, 'up': {'tilt': min(tr, self.level() + 30)},
                     'look_level': {'tilt': self.level()}, 'level': {'tilt': self.level()},
                     'down': {'tilt': self.clamp('tilt', c.get('look_floor', 0))}}
            if action in moves:
                self.look(**moves[action], speed=120)
                self.wait(extra=0.1)
                return True, f"{action.replace('_', ' ').capitalize()}: done (pan {round(self.angle('pan'))}°, tilt {round(self.angle('tilt'))}° above the mark)."
            if action == 'wiggle':
                self.look(pan=-20, speed=120); self.wait(0.1)
                self.look(pan=20, speed=120); self.wait(0.1)
                self.look(pan=0, tilt=self.level() + 15, speed=120); self.wait(0.1)
                self.look(tilt=self.level(), speed=120); self.wait(0.1)
                return True, 'Wiggled both servos (pan ±20°, tilt 15° up and back).'
            if action == 'relax':
                self.relax()
                self.hold(5)
                return True, 'Servos relaxed (no power to them until the next move).'
            if action == 'turn':
                return False, 'not needed for 180° servos'
            return False, f'unknown test: {action}'

    def _where(self):
        return (f"Now: {abs(round(self.angle('pan')))}° {'right' if self.angle('pan') >= 0 else 'left'} of the front, "
                f"{round(self.angle('tilt'))}° above the lowest point.")

    def close(self):
        pass


def _load_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(tmp, path)



# ───────────────────────── the scan ─────────────────────────
class Scanner:
    def __init__(self):
        self._rigs = {}
        self.link = None               # the Arduino link (MegaRig sends its commands through it)
        self.turn_body = None          # fn(degrees) -> True when the robot turned on the spot (+ = right)
        self.can_turn_body = None      # fn() -> True when it may turn by itself now
        self.capture = None            # fn() -> path of a fresh JPEG (may reuse one path)
        self.detect = None             # fn([paths]) -> [[(label, score)], ...]
        self.identify = None           # fn(image_path) -> [{'name', 'similarity', ...}]
        self.speak = None              # fn(text)
        self.vision_ai = None          # fn(prompt, [jpeg bytes]) -> (text, provider) or None
        self.distances = None          # fn() -> {'f': cm, 'l': cm, 'r': cm} or None
        self.rotate_camera = None      # fn() restarting the camera after life.cam_rotate_180 changed (rpicam only)
        self.busy = False
        self.progress = ''
        self.last = self._load_last()
        self._lock = threading.Lock()

    def configure(self, **kw):
        for k, v in kw.items():
            if not hasattr(self, k):
                raise AttributeError(k)
            setattr(self, k, v)
        if 'link' in kw and 'mega' in self._rigs:
            self._rigs['mega'].link = kw['link']

    @property
    def rig(self):
        """The servo driver chosen in the settings: 'mega' (Arduino, sketch v4) or 'pi' (GPIO, old)."""
        kind = 'pi' if settings().get('driver') == 'pi' else 'mega'
        if kind not in self._rigs:
            self._rigs[kind] = MegaRig() if kind == 'mega' else ServoRig()
            if kind == 'mega':
                self._rigs[kind].link = self.link
        return self._rigs[kind]

    def status(self):
        return {'busy': self.busy, 'progress': self.progress, 'rig': self.rig.status(),
                'camera': self.capture is not None, 'last': self.last}

    def start(self, source='voice'):
        """Start a scan in the background. Returns (ok, what to say)."""
        if self.capture is None:
            return False, "I'm sorry, my camera isn't available for a look around."
        with self._lock:
            if self.busy:
                return False, "One moment please, I'm already looking around."
            self.busy = True
            self.progress = 'starting'
        can_pan = self.rig.can_pan
        threading.Thread(target=self._run_safe, args=(source,), daemon=True).start()
        if can_pan:
            return True, 'Certainly. Allow me a moment to have a look around.'
        return True, "Certainly. I can't turn my camera, so I shall describe what is in front of me."

    def _run_safe(self, source):
        try:
            report = self.run(source)
            if report.get('spoken') and self.speak:
                self.speak(report['spoken'])
        except Exception as e:
            print(f'  [scan] failed: {type(e).__name__}: {e}')
            if self.speak:
                self.speak("Oh dear. My look around went wrong. Please check my camera.")
        finally:
            self.busy = False
            self.progress = ''

    def camera_check(self, step=16):
        """KK: "there is a disconnect between the camera's left/right and the servos". Turn the head a known
        amount, measure how far the picture really moved, and fix the tracking maths to match: a mirrored or
        upside-down picture, and servos that turn less than told (SG90s) or a different camera lens.
        Saves Settings > Behaviour hfov / vfov (degrees of view per picture, in servo degrees) and mirror_x / mirror_y.
        Point the camera at something with detail (a room, a shelf), not a blank wall. Returns (ok, message)."""
        rig = self.rig
        why = rig.ready()
        if why:
            return False, why
        if self.capture is None:
            return False, 'no camera here'
        import brightly_state
        st = brightly_state.get_state()
        life = dict(st.s.get('life') or {})
        hf, vf = float(life.get('hfov', 62)), float(life.get('vfov', 48))
        folder = os.path.join(SCANS, 'camcheck')
        os.makedirs(folder, exist_ok=True)
        pl, tr = rig.limits()
        lvl = rig.level()
        rig.hold(30)                               # nothing else moves the head meanwhile
        out, notes = {}, []
        try:
            def shot(name, pan, tilt):
                rig.look(pan=pan, tilt=tilt, speed=60, force=True)
                rig.wait(extra=0.2, limit=6)
                time.sleep(1.0)                    # the camera's pictures lag behind the move
                return self._photo(folder, name)
            if pl >= step:
                t0 = min(tr, lvl + 5)
                a = shot('pan_a.jpg', -step / 2, t0)
                b = shot('pan_b.jpg', step / 2, t0)
                dx, _, sure, _ = image_shift(a, b)
                if sure < 0.25 or abs(dx) < 0.02:
                    notes.append("left/right: the picture didn't change enough to measure (point the camera at a room "
                                 "with things in it, not a blank wall)")
                else:
                    seen = -dx * hf                    # degrees the picture says the head turned
                    ratio = seen / step
                    out['mirror_x'] = bool(ratio < 0)       # measured on the raw picture
                    out['hfov'] = int(round(max(30, min(160, hf / abs(ratio)))))
                    notes.append(f"left/right: told to turn {step}°, the picture moved like {abs(seen):.0f}°"
                                 + (" the WRONG way (mirrored picture): fixed" if ratio < 0 else "")
                                 + f"; view width now {out['hfov']}° (was {hf:.0f}°)")
            if tr >= step:
                lo = max(0.0, min(tr - step, lvl - step / 2))
                a = shot('tilt_a.jpg', 0, lo)
                b = shot('tilt_b.jpg', 0, lo + step)
                _, dy, _, sure = image_shift(a, b)
                if sure < 0.25 or abs(dy) < 0.02:
                    notes.append("up/down: the picture didn't change enough to measure")
                else:
                    seen = dy * vf                     # looking up = the scene moves down in the picture
                    ratio = seen / step
                    out['mirror_y'] = bool(ratio < 0)
                    out['vfov'] = int(round(max(20, min(120, vf / abs(ratio)))))
                    notes.append(f"up/down: told to tilt {step}°, the picture moved like {abs(seen):.0f}°"
                                 + (" the WRONG way (upside-down picture): fixed" if ratio < 0 else "")
                                 + f"; view height now {out['vfov']}° (was {vf:.0f}°)")
            rig.look(pan=0, tilt=lvl, force=True)
        except Exception as e:
            return False, f'camera check failed: {e}'
        finally:
            rig.hold(2)
        if not out:
            return False, 'Camera check: ' + '; '.join(notes or ['nothing measured'])
        if out.get('mirror_x') and out.get('mirror_y'):
            # upside down = turned 180°: faces upside down can't be found at all, so the picture itself must turn
            if self.rotate_camera is not None:
                out.update(mirror_x=False, mirror_y=False, cam_rotate_180=not life.get('cam_rotate_180'))
                life.update(out)
                st.update(source='camera check', life=life)
                self.rotate_camera()
                return True, ('Camera check: the picture was UPSIDE DOWN (faces cannot be found like that). '
                              'I turned the picture round; press Camera check once more to measure again.')
            notes.append('the picture is UPSIDE DOWN: faces cannot be found like that. Turn the camera module round '
                         '(or its picture) by 180°, then run the check again')
        life.update(out)
        st.update(source='camera check', life=life)
        return True, 'Camera check: ' + '; '.join(notes) + '. Saved.'

    def _photo(self, folder, name):
        src = None
        for attempt in range(3):            # a camera that is (re)starting can miss one picture
            src = self.capture()
            if src and os.path.isfile(src):
                break
            time.sleep(0.5)
        if not src or not os.path.isfile(src):
            raise RuntimeError('the camera gave no picture')
        dst = os.path.join(folder, name)
        shutil.copy(src, dst)
        return dst

    def run(self, source='portal'):
        """The whole scan (blocking). Returns the report (also saved as report.json)."""
        t0 = time.time()
        sid = time.strftime('%Y%m%d-%H%M%S')
        folder = os.path.join(SCANS, sid)
        os.makedirs(folder, exist_ok=True)
        rig = self.rig
        cfg = settings()
        views, error, floor = [], None, None
        plan = rig.view_plan()
        # the head only turns ±90°: to see behind, the robot turns on the spot (if allowed now)
        body = bool(cfg.get('body_turn', True) and self.turn_body and self.can_turn_body and self.can_turn_body()
                    and (rig.kind == 'mega' or cfg['pan'] != '360'))
        offsets = [0] if not body else ([0, 180] if len(plan) > 1 else [0, 90, 180, 270])
        turned = 0
        with rig.lock:
            try:
                rig.tilt_to('level')
                back_n = len(getattr(rig, 'behind_plan', lambda: [])() or plan) if len(offsets) == 2 else len(plan)
                n_total, i = len(plan) + back_n * (len(offsets) - 1), 0
                for off in offsets:
                    if off != turned:
                        self.progress = 'turning round to look behind'
                        if not self.turn_body(off - turned):
                            break                          # not allowed / failed: keep what we have
                        turned = off
                    back = getattr(rig, 'behind_plan', lambda: [])() if off == 180 and len(offsets) == 2 else []
                    for deg in (plan if off == 0 else list(reversed(back or plan))):
                        self.progress = f'photo {i + 1} of {n_total}'
                        rig.pan_to(deg)
                        time.sleep(SETTLE_S if len(plan) > 1 else 0)
                        where = off + deg
                        views.append({'i': i, 'deg': where, 'dir': direction_name(where),
                                      'image': os.path.basename(self._photo(folder, f'view{i}.jpg'))})
                        i += 1
                if turned:
                    self.progress = 'turning back'
                    rig.pan_to(0)
                    self.turn_body(-turned)            # back the way it came (to where it started)
                    turned = 0
                if rig.floor_ok():
                    self.progress = 'checking the floor'
                    rig.pan_to(0)
                    rig.tilt_to('down')
                    time.sleep(SETTLE_S)
                    floor = os.path.basename(self._photo(folder, 'floor.jpg'))
            except RuntimeError as e:
                error = str(e)
                floor = None
            finally:
                try:
                    if turned and self.turn_body:
                        self.turn_body(-turned)
                    rig.front()                        # always back to the front (and level)
                    rig.tilt_to('level')
                except Exception as e:
                    print(f'  [scan] could not turn back to the front: {e}')
        if not views:
            shutil.rmtree(folder, ignore_errors=True)
            raise RuntimeError(error or 'no photos')

        # ---------- what's where (on the Pi, no internet needed) ----------
        self.progress = 'looking at the photos'
        paths = [os.path.join(folder, v['image']) for v in views]
        if self.detect:
            for v, objs in zip(views, self.detect(paths)):
                v['objects'], v['person_x'] = [], []
                for o in objs:
                    if o[0] == 'person' and len(o) > 2:
                        v['person_x'].append(round(float(o[2]), 3))
                    if not any(x[0] == o[0] for x in v['objects']):
                        v['objects'].append([o[0], round(float(o[1]), 2)])
        for v in views:
            v.setdefault('objects', [])
            v.setdefault('person_x', [])
            v['people'], v['strangers'], v['face_x'] = [], 0, []
            if self.identify:                          # faces: fast, and works without the Coral
                try:
                    img = os.path.join(folder, v['image'])
                    faces = self.identify(img)
                    v['people'] = sorted({f['name'] for f in faces if f.get('name')})
                    v['strangers'] = sum(1 for f in faces if not f.get('name'))
                    width = _width(img)
                    v['face_x'] = [[f.get('name'), round((f['box'][0] + f['box'][2] / 2) / width, 3)]
                                   for f in faces if f.get('box') and width]
                except Exception as e:
                    v['face_error'] = str(e)[:100]
        persons = merge_people(views, hfov())
        dist = None
        if self.distances:
            try:
                dist = self.distances()
            except Exception:
                dist = None
        local = local_summary(views, dist, persons)

        # ---------- the vision AI (Gemini) ----------
        ai_text, provider = None, None
        if cfg.get('ai', True) and self.vision_ai:
            self.progress = 'asking the vision AI'
            jpegs = [open(p, 'rb').read() for p in paths] + ([open(os.path.join(folder, floor), 'rb').read()] if floor else [])
            r = self.vision_ai(vision_prompt(views, floor, dist, _mode(), persons), jpegs)
            if r:
                ai_text, provider = r
        say = None
        if ai_text:
            m = re.search(r'^\s*SAY:\s*(.+)$', ai_text, re.M | re.I)
            say = m.group(1).strip() if m else None
            ai_text = re.sub(r'^\s*SAY:.*$', '', ai_text, flags=re.M | re.I).strip()
        report = {'id': sid, 't': round(t0), 'source': source, 'rig': rig.describe(),
                  'views': views, 'floor': floor, 'distances': dist, 'summary': local['text'], 'persons': persons,
                  'open': local['open'], 'ai': ai_text, 'ai_provider': provider,
                  'spoken': say or local['spoken'], 'error': error, 'took_s': round(time.time() - t0, 1)}
        with open(os.path.join(folder, 'report.json'), 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        self.last = report
        _prune()
        print(f"  [scan] done in {report['took_s']} s: {local['text']}")
        if ai_text:
            print(f"  [scan] saw ({provider}): {ai_text[:300]}")
        return report

    def _load_last(self):
        for sid in list_scans()[:1]:
            return load_report(sid)
        return None


def _width(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size[0]
    except Exception:
        return 640


def _norm(a):
    return (a + 180) % 360 - 180


def merge_people(views, fov, same_deg=12.0):
    """Everyone seen in the photos, ONCE: neighbouring photos can show the same person (at the edges), so each
    face / body gets a direction in the room (photo direction + where it is across the photo) and sightings
    closer than same_deg are one person. Two different names are never merged. A view that only knows
    "there is a person" (no position: old Coral helper) counts one person of its own.
    Returns [{'dir': deg, 'name': name or None, 'view': index of the photo it is most central in}]."""
    items = []                                           # (dir, name, view index, how central 0..0.5)
    for v in views:
        found = []
        for name, x in v.get('face_x', []):
            found.append((_norm(v['deg'] + (x - 0.5) * fov), name, v['i'], abs(x - 0.5)))
        for x in v.get('person_x', []):
            d = _norm(v['deg'] + (x - 0.5) * fov)
            if not any(abs(_norm(d - f[0])) < same_deg for f in found):   # a body whose face was already found
                found.append((d, None, v['i'], abs(x - 0.5)))
        named_here = {f[1] for f in found if f[1]}
        for name in v.get('people', []):                 # names without a box (shouldn't happen): still once
            if name not in named_here:
                found.append((None, name, v['i'], 0.5))
        unplaced = max(v.get('strangers', 0) - sum(1 for f in found if f[0] is not None and not f[1]), 0)
        if not found and not unplaced and any(o[0] == 'person' for o in v.get('objects', [])):
            unplaced = 1
        found += [(None, None, v['i'], 0.5)] * unplaced
        items += found
    people = []
    for d, name, vi, off in sorted(items, key=lambda it: it[3]):
        match = None
        for p in people:
            if name and p['name'] and name != p['name']:
                continue
            if (name and name == p['name']) or (d is not None and p['dir'] is not None and abs(_norm(d - p['dir'])) < same_deg):
                match = p
                break
        if match is None:
            people.append({'dir': None if d is None else round(d), 'name': name, 'view': vi})
        elif name and not match['name']:
            match['name'] = name
    return people


def local_summary(views, dist, persons=None):
    """What the robot works out by itself: things per direction, people (each once), distances, open side."""
    if persons is None:
        persons = merge_people(views, 62.0)
    lines, things_any = [], False
    by_view = {}
    for p in persons:
        by_view.setdefault(p['view'], []).append(p)
    for v in views:
        things = [l for l, s in v['objects'] if l != 'person']
        bits = []
        here = by_view.get(v['i'], [])
        names = [p['name'] for p in here if p['name']]
        if names:
            bits.append(' and '.join(names))
        unknown = sum(1 for p in here if not p['name'])
        if unknown:
            bits.append('a person' if unknown == 1 else f'{unknown} people')
        bits += [f'a {t}' for t in dict.fromkeys(things)]
        if bits:
            things_any = True
            lines.append(f"{v['dir']}: {', '.join(bits)}")
    people_all = list(dict.fromkeys(p['name'] for p in persons if p['name']))
    strangers = sum(1 for p in persons if not p['name'])
    open_side = None
    if dist:
        names = {'f': 'front', 'l': 'left', 'r': 'right'}
        known = {k: v for k, v in dist.items() if k in names and isinstance(v, (int, float)) and v > 0}
        if known:
            lines.append('distances: ' + ', '.join(f"{names[k]} {_m(v)}" for k, v in known.items()))
            best = max(known, key=known.get)
            if known[best] >= 60:
                open_side = names[best]
    text = '; '.join(lines) if lines else 'nothing recognised'
    if people_all:
        spoken = f"I can see {' and '.join(people_all)}" + (
            '' if not strangers else ' and someone I have not met' if strangers == 1 else f' and {strangers} people I have not met') + '.'
    elif strangers:
        spoken = 'I can see a person.' if strangers == 1 else f'I can see {strangers} people.'
    elif things_any:
        firsts = [ln for ln in lines if not ln.startswith('distances')][:2]
        spoken = 'I can see ' + '; and '.join(f"{ln.split(': ', 1)[1]} to the {ln.split(': ', 1)[0]}"
                                               if ln.split(': ', 1)[0] != 'front' else f"{ln.split(': ', 1)[1]} in front"
                                               for ln in firsts) + '.'
    else:
        spoken = "I had a good look around, but I didn't recognise anything in particular."
    if open_side:
        spoken += f' The most open way is to the {open_side}.' if open_side != 'front' else ' The way ahead is clear.'
    return {'text': text, 'spoken': spoken, 'open': open_side}


def _m(cm):
    return f'{cm / 100:.1f} m' if cm >= 100 else f'{int(cm)} cm'


def vision_prompt(views, floor, dist, mode, persons=None):
    order = ', '.join(f"photo {i + 1} = {v['dir']}" for i, v in enumerate(views))
    if floor:
        order += f', photo {len(views) + 1} = the floor just in front'
    facts = []
    for v in views:
        if v['objects'] or v['people']:
            facts.append(f"{v['dir']}: " + ', '.join(v['people'] + [l for l, _ in v['objects']]))
    if persons is not None:
        who = ', '.join(f"{p['name'] or 'someone'} ({direction_name(p['dir']) if p['dir'] is not None else views[p['view']]['dir']})"
                        for p in persons)
        facts.append(f"people, each counted once: {len(persons)}" + (f" = {who}" if who else ''))
    sensors = ''
    if dist:
        sensors = ' Distance sensors (cm): ' + ', '.join(f'{k}={v}' for k, v in dist.items()) + '.'
    focus = ("This is a RESCUE situation: first say if anyone is visible and whether they seem hurt, trapped or "
             "need help, then hazards (fire, smoke, water, broken glass, fallen objects, wires, stairs, holes), "
             "then the safest way to move." if mode == 'crisis' else
             "Say what kind of place this is, the main things and where they are, any people, any obstacles or "
             "hazards (stairs, steps, holes, wires, spills), and the most open direction to drive.")
    return (f"You are the eyes of Brightly, a small wheeled service and rescue robot. Its camera turned around "
            f"on the spot and took these photos: {order}. Neighbouring photos can overlap a little at their edges: "
            f"never count the same person or thing twice.{sensors} Its own object detector found: "
            f"{'; '.join(facts) if facts else 'nothing certain'}. {focus} Use the directions (front, left, "
            f"behind...). Be brief: at most 6 short lines, no markdown. Then a last line starting with 'SAY:' "
            f"with one or two short, polite sentences the robot can say out loud, in the manner of a courteous "
            f"protocol droid.")


# ───────────────────────── saved scans ─────────────────────────
def list_scans():
    try:
        return sorted((d for d in os.listdir(SCANS) if re.fullmatch(r'\d{8}-\d{6}', d)), reverse=True)
    except FileNotFoundError:
        return []


def load_report(sid):
    if not re.fullmatch(r'\d{8}-\d{6}', str(sid)):
        return None
    try:
        with open(os.path.join(SCANS, sid, 'report.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def image_path(sid, name):
    """Path of a scan photo, or None (only names this module writes, so no path tricks)."""
    if not re.fullmatch(r'\d{8}-\d{6}', str(sid)) or not re.fullmatch(r'(view\d{1,2}|floor)\.jpg', str(name)):
        return None
    p = os.path.join(SCANS, sid, name)
    return p if os.path.isfile(p) else None


def _prune():
    for sid in list_scans()[KEEP:]:
        shutil.rmtree(os.path.join(SCANS, sid), ignore_errors=True)


SCANNER = None


def get_scanner():
    global SCANNER
    if SCANNER is None:
        SCANNER = Scanner()
    return SCANNER


if __name__ == '__main__':
    # Quick servo check on the Pi (old Pi-GPIO driver only):  python3 ~/brightly_scan.py wiggle | front | level
    # With the servos on the Arduino Mega (normal since session 9) use the console: Settings > Camera servos,
    # because the robot program holds the Arduino's USB port.
    import sys
    if settings().get('driver') != 'pi':
        print('The camera servos are on the Arduino Mega: use the console, Settings > Camera servos '
              '(set-up wizard and test buttons).')
        sys.exit(0)
    rig = get_scanner().rig
    print(rig.describe())
    if len(sys.argv) > 1:
        print(rig.test(sys.argv[1]))
        rig.close()

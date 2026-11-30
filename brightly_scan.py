#!/usr/bin/env python3
"""
BRIGHTLY LOOK-AROUND SCAN: the camera turns on its servos, takes a photo in every direction,
works out what is where (Coral objects, known faces, distance sensors), then asks a vision AI
(Gemini, when online) to describe the surroundings, and says a short summary.

Say "Rover, look around" (or press "Look around" in the portal). Results are kept in
~/brightly_data/scans/<time>/ (photos + report.json, the last 10 scans).

Wiring (the servos need their OWN 5-6 V supply; the Pi's 5 V pin can't feed them):
    360 servo (pan, turns the camera round)  signal (orange/yellow) -> GPIO12 = header pin 32
    180 servo (tilt, camera up/down)         signal (orange/yellow) -> GPIO13 = header pin 33
    both servos  red   -> + of the 5-6 V servo supply (4xAA, or a 5 V buck converter off the 12 V battery)
    both servos  brown -> - of that supply AND a Pi GND (header pin 34), so they share ground

How the servos are driven: gpiozero (already on Raspberry Pi OS), software PWM. After every move
the signal is switched off ("detached") so the servos don't buzz or jitter and a 360 servo stops.
A 360 servo has no position sensor, so turns are TIMED: set "turn_s" (seconds for one full turn)
in the portal (Settings > Camera servos > Turn once, then adjust until it makes exactly one turn).
The camera always turns back to the front after a scan, so its cable never winds up.
Settings: brightly_state 'scan' (pan '360'|'180'|'none', pins, turn_s, speed, tilt_level, steps, flip, ai).
"""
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

DEFAULTS = {'pan': '360', 'pan_pin': 12, 'tilt': '180', 'tilt_pin': 13, 'turn_s': 2.0, 'speed': 0.4,
            'tilt_level': 90, 'tilt_down': 60, 'steps': 8, 'flip': False, 'ai': True}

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


# ───────────────────────── the scan ─────────────────────────
class Scanner:
    def __init__(self):
        self.rig = ServoRig()
        self.capture = None            # fn() -> path of a fresh JPEG (may reuse one path)
        self.detect = None             # fn([paths]) -> [[(label, score)], ...]
        self.identify = None           # fn(image_path) -> [{'name', 'similarity', ...}]
        self.speak = None              # fn(text)
        self.vision_ai = None          # fn(prompt, [jpeg bytes]) -> (text, provider) or None
        self.distances = None          # fn() -> {'f': cm, 'l': cm, 'r': cm} or None
        self.busy = False
        self.progress = ''
        self.last = self._load_last()
        self._lock = threading.Lock()

    def configure(self, **kw):
        for k, v in kw.items():
            if not hasattr(self, k):
                raise AttributeError(k)
            setattr(self, k, v)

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
        views, error = [], None
        with rig.lock:
            rig._open()
            if rig.pan is None:
                plan = [0]
            elif cfg['pan'] == '360':
                n = max(1, int(cfg['steps']))
                plan = [round(i * 360 / n, 1) for i in range(n)]
            else:
                plan = [-90, -45, 0, 45, 90]
            try:
                rig.tilt_to('level')
                for i, deg in enumerate(plan):
                    self.progress = f'photo {i + 1} of {len(plan)}'
                    rig.pan_to(deg)
                    time.sleep(SETTLE_S if rig.pan is not None else 0)
                    views.append({'i': i, 'deg': deg, 'dir': direction_name(deg),
                                  'image': os.path.basename(self._photo(folder, f'view{i}.jpg'))})
                floor = None
                if rig.tilt is not None:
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
                    rig.front()                        # always turn back (unwinds the cable)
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
                v['objects'] = [[l, round(float(s), 2)] for l, s in objs]
        for v in views:
            v.setdefault('objects', [])
            v['people'], v['strangers'] = [], 0
            if self.identify:                          # faces: fast, and works without the Coral
                try:
                    faces = self.identify(os.path.join(folder, v['image']))
                    v['people'] = sorted({f['name'] for f in faces if f.get('name')})
                    v['strangers'] = sum(1 for f in faces if not f.get('name'))
                except Exception as e:
                    v['face_error'] = str(e)[:100]
        dist = None
        if self.distances:
            try:
                dist = self.distances()
            except Exception:
                dist = None
        local = local_summary(views, dist)

        # ---------- the vision AI (Gemini) ----------
        ai_text, provider = None, None
        if cfg.get('ai', True) and self.vision_ai:
            self.progress = 'asking the vision AI'
            jpegs = [open(p, 'rb').read() for p in paths] + ([open(os.path.join(folder, floor), 'rb').read()] if floor else [])
            r = self.vision_ai(vision_prompt(views, floor, dist, _mode()), jpegs)
            if r:
                ai_text, provider = r
        say = None
        if ai_text:
            m = re.search(r'^\s*SAY:\s*(.+)$', ai_text, re.M | re.I)
            say = m.group(1).strip() if m else None
            ai_text = re.sub(r'^\s*SAY:.*$', '', ai_text, flags=re.M | re.I).strip()
        report = {'id': sid, 't': round(t0), 'source': source, 'rig': rig.describe(),
                  'views': views, 'floor': floor, 'distances': dist, 'summary': local['text'],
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


def local_summary(views, dist):
    """What the robot works out by itself: things per direction, people, distances, open side."""
    lines, things_any, people_all, strangers = [], False, [], 0
    for v in views:
        things = [l for l, s in v['objects'] if l != 'person']
        bits = []
        if v['people']:
            bits.append(' and '.join(v['people']))
            people_all += v['people']
        unknown_people = v['strangers'] or (1 if any(l == 'person' for l, _ in v['objects']) and not v['people'] else 0)
        if unknown_people:
            bits.append('a person' if unknown_people == 1 else f'{unknown_people} people')
            strangers += unknown_people
        bits += [f'a {t}' for t in dict.fromkeys(things)]
        if bits:
            things_any = True
            lines.append(f"{v['dir']}: {', '.join(bits)}")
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
    people_all = list(dict.fromkeys(people_all))
    if people_all:
        spoken = f"I can see {' and '.join(people_all)}" + (' and someone I have not met' if strangers else '') + '.'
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


def vision_prompt(views, floor, dist, mode):
    order = ', '.join(f"photo {i + 1} = {v['dir']}" for i, v in enumerate(views))
    if floor:
        order += f', photo {len(views) + 1} = the floor just in front'
    facts = []
    for v in views:
        if v['objects'] or v['people']:
            facts.append(f"{v['dir']}: " + ', '.join(v['people'] + [l for l, _ in v['objects']]))
    sensors = ''
    if dist:
        sensors = ' Distance sensors (cm): ' + ', '.join(f'{k}={v}' for k, v in dist.items()) + '.'
    focus = ("This is a RESCUE situation: first say if anyone is visible and whether they seem hurt, trapped or "
             "need help, then hazards (fire, smoke, water, broken glass, fallen objects, wires, stairs, holes), "
             "then the safest way to move." if mode == 'crisis' else
             "Say what kind of place this is, the main things and where they are, any people, any obstacles or "
             "hazards (stairs, steps, holes, wires, spills), and the most open direction to drive.")
    return (f"You are the eyes of Brightly, a small wheeled service and rescue robot. Its camera turned around "
            f"on the spot and took these photos: {order}.{sensors} Its own object detector found: "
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
    # Quick servo check on the Pi:  python3 ~/brightly_scan.py wiggle | turn | left | right | front | down | level
    import sys
    rig = get_scanner().rig
    print(rig.describe())
    if len(sys.argv) > 1:
        print(rig.test(sys.argv[1]))
        rig.close()

"""BRIGHTLY LEARNS ITS HEAD: it measures every head move while it looks at a person, corrects its own numbers and
keeps notes (session 16).

KK: "make the robot learn how to operate properly, like self improving on turns and everything: it actually learns
and makes notes, so that it tracks human faces perfectly and not that clumsy".

Why the head was clumsy: to turn to a face, the robot works out how many degrees away the face is from where it sits
in the picture: (x - 0.5) * the camera's view across. That view is set in degrees (62 for a Pi camera v2), but the
servo has its own degrees: a cheap servo turns more or less than it is told. When the two don't match, every turn is
too short (slow, many small turns) or too long (it turns past the face and back: "turns left too much, then
adjusts"). And a servo that is slower than its estimate makes the picture after a turn still move.

What it learns, from the turns it makes anyway (nothing extra to do, nothing extra moves):
 * how wide and high the picture is in the SERVO's degrees: two still pictures of the same person, the head turned
   D degrees between them, the face moved X of the picture's width: the picture is D / X servo degrees across.
   It uses the median of the last 25 measurements: a person who walked spoils one, not the result. The face, not
   the body box (more exact); only a person who stands still (same distance, not walking).
 * how long the head needs before a picture can be trusted after a turn: the face still drifting between the first
   and the second still picture (the servo was not there yet) = wait longer; no drift = it may wait less.
 * how good its turns are: how far off the face still was after each turn (shown, so you can see it improve).
 * where people usually appear (a door): the look-around goes there more often.
 * a picture that looks mirrored against the servos: only a warning (run Settings > Camera check), it changes
   nothing by itself.

Notes: ~/brightly_data/head_notes.json (saved at most once a minute), shown in the console (Settings > Behaviour) and
printed when the brain starts ("[life] head notes: ..."). The Camera check measures the view directly: after it (or
when you change the camera's view in Settings) the measuring starts again. Forget it all: the console's button, or
delete the file.
"""
import json
import os
import statistics
import threading
import time

DATA = os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data'))
NOTES_PATH = os.path.join(DATA, 'head_notes.json')
KEEP = 25                      # the last this many measurements per axis count (their median)
NEED = 6                       # this many before it uses what it measured
MIN_TURN = 4.0                 # a turn smaller than this (servo degrees) is too small to measure
MIN_SHIFT = 0.03               # the face must move at least this part of the picture
GAP_S = 3.0                    # the two pictures at most this far apart (a person moves)
SETTLE_START, SETTLE_MIN, SETTLE_MAX = 0.25, 0.15, 0.8
DRIFT_NEED = 8                 # drift measurements before the waiting time changes
PROBE_EVERY = 3                # every 3rd turn it waits for a second still picture (to see if the picture still moves)
PROBE_WAIT_S = 1.2             # ... but never longer than this
FAST_GAIN, SLOW_GAIN = 0.8, 0.6   # how much of the way it turns: 0.8 once it knows its numbers (one sure turn)
SAVE_EVERY_S = 60.0
LOG_KEEP = 15


def _now():
    return time.time()


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _side(deg):
    if abs(deg) < 12:
        return 'straight ahead'
    return f"{'right' if deg > 0 else 'left'} ({abs(round(deg))}°)"


class HeadNotes:
    """What the robot learned about its head and camera. Thread-safe; the life engine feeds it."""

    def __init__(self, path=None):
        self.path = path or NOTES_PATH
        self.lock = threading.RLock()
        self.n = self._load()
        self._last = None              # the last still picture of the person looked at
        self._after = None             # the first still picture after a turn (for the drift check)
        self._steer = None             # the last turn toward the person: {'id', 't', 'err'}
        self._moved_n = 0              # turns seen (every PROBE_EVERY-th one is checked for drift)
        self._dirty = False
        self._saved_t = _now()

    # ---------- the notes file ----------
    def _fresh(self):
        return {'version': 1, 'since': round(_now()),
                'pan': {'fov': [], 'base': None, 'mirrored': 0},
                'tilt': {'fov': [], 'base': None, 'mirrored': 0},
                'settle_s': SETTLE_START, 'drift': [],
                'turns': 0, 'measured': 0, 'err_first': [], 'err_recent': [], 'overshoots': [],
                'people': {}, 'log': []}

    def _load(self):
        n = self._fresh()
        try:
            with open(self.path) as f:
                got = json.load(f)
            if isinstance(got, dict) and got.get('version') == 1:
                for k, v in got.items():
                    if k in n and type(v) is type(n[k]):
                        n[k] = v
                for ax in ('pan', 'tilt'):
                    a = n[ax]
                    a['fov'] = [float(x) for x in a.get('fov', []) if isinstance(x, (int, float))][-KEEP:]
                n['settle_s'] = _clamp(float(n.get('settle_s', SETTLE_START)), SETTLE_MIN, SETTLE_MAX)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        return n

    def save(self, force=False):
        with self.lock:
            if not (self._dirty or force):
                return False
            data = json.dumps(self.n, indent=1)
            self._dirty = False
            self._saved_t = _now()
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + '.tmp'
            with open(tmp, 'w') as f:
                f.write(data)
            os.replace(tmp, self.path)
            return True
        except OSError as e:
            print(f"  [life] could not save the head notes: {e}")
            return False

    def tick(self, now=None):
        """Called by the life engine: saves the notes at most once a minute."""
        if self._dirty and (now or _now()) - self._saved_t >= SAVE_EVERY_S:
            self.save()

    def forget(self):
        with self.lock:
            self.n = self._fresh()
            self._last = self._after = self._steer = None
            self._note('forgot everything it had learned about its head (asked to)')
        self.save(force=True)

    def _note(self, text):
        self.n['log'] = (self.n.get('log') or [])[-(LOG_KEEP - 1):] + [{'t': round(_now()), 'text': text}]
        self._dirty = True
        print(f"  [life] head notes: {text}", flush=True)

    # ---------- what the life engine uses ----------
    def fov(self, axis, setting):
        """The picture's size in servo degrees: what it measured (once it has NEED measurements, made with this
        setting), else the setting."""
        with self.lock:
            a = self.n[axis]
            setting = float(setting)
            if a.get('base') is not None and abs(float(a['base']) - setting) > 0.01:
                # the view was changed in Settings or by the Camera check: measure again around the new value
                old = statistics.median(a['fov']) if a['fov'] else None
                a['fov'], a['base'], a['mirrored'] = [], setting, 0
                self._note(f"the camera's view {'across' if axis == 'pan' else 'up-down'} was set to {setting:g}°"
                           + (f" (it had measured {old:.0f}°)" if old else '') + ': measuring again')
            if len(a['fov']) < NEED:
                return setting
            return _clamp(statistics.median(a['fov']), 0.4 * setting, 2.5 * setting)

    def learned(self, axis):
        with self.lock:
            return len(self.n[axis]['fov']) >= NEED

    def gain(self):
        """How much of the way to turn toward a face: one sure turn once it knows the picture's size across."""
        return FAST_GAIN if self.learned('pan') else SLOW_GAIN

    def settle_s(self):
        return float(self.n.get('settle_s', SETTLE_START))

    def wait_more(self, track_id, now=None):
        """True while it wants one more still picture before the next turn (every PROBE_EVERY-th turn, at most
        PROBE_WAIT_S): does the picture still move after the head stopped?"""
        af = self._after
        return bool(af and af['rec']['id'] == track_id and (now or _now()) - af['seen'] < PROBE_WAIT_S)

    def steered(self, track_id, err_pan, err_tilt, now=None):
        """The life engine turns the head toward a person who is err_pan / err_tilt degrees away."""
        with self.lock:
            self._steer = {'id': track_id, 't': now or _now(), 'err': (float(err_pan or 0.0), float(err_tilt or 0.0))}

    def person_seen(self, bearing):
        """Someone new appeared, `bearing` degrees right of the robot's front: counted in 15° steps."""
        with self.lock:
            k = str(int(round(_clamp(bearing, -180, 180) / 15.0) * 15))
            ppl = self.n.setdefault('people', {})
            ppl[k] = ppl.get(k, 0) + 1
            self._dirty = True

    def favourite_dirs(self, least=8):
        """[(degrees, share)] where people usually appeared (once it has seen `least` people), most first."""
        with self.lock:
            ppl = {int(k): v for k, v in (self.n.get('people') or {}).items()}
        total = sum(ppl.values())
        if total < least:
            return []
        return sorted(((d, v / total) for d, v in ppl.items()), key=lambda x: -x[1])

    # ---------- measuring ----------
    def observe(self, tr, head_at, heading_at=None, setting=(62.0, 48.0), now=None):
        """Every tick with the person the head is on. A new still picture of them is compared with the last one."""
        if tr is None or head_at is None:
            return
        t = float(getattr(tr, 'last', 0) or 0)
        face = getattr(tr, 'face', None)
        aim = getattr(tr, 'aim', None)
        if not t or not aim or face is None:
            return                                         # only pictures with the face in them are exact enough
        with self.lock:
            last = self._last
            if last is not None and last['id'] == tr.id and t <= last['t'] + 1e-6:
                return                                     # no new picture yet
            settle = self.settle_s()
            try:
                h = head_at(t)
                still = all(abs(head_at(t - d)['pan'] - h['pan']) < 0.4 and abs(head_at(t - d)['tilt'] - h['tilt']) < 0.4
                            for d in (0.1, settle / 2, settle + 0.05))
                hd = heading_at(t) if heading_at is not None else 0.0
            except Exception:
                return
            if not still:
                return                                     # taken while the head moved (or too soon after)
            rec = {'id': tr.id, 't': t, 'ax': float(aim[0]), 'ay': float(aim[1]), 'pan': float(h['pan']),
                   'tilt': float(h['tilt']), 'heading': float(hd or 0.0), 'dist': getattr(tr, 'dist', None),
                   'speed': abs(float(getattr(tr, 'speed', 0.0) or 0.0))}
            self._last = rec
            if last is None or last['id'] != tr.id or t - last['t'] > GAP_S:
                self._after = None
                return
            if abs(((rec['heading'] - last['heading']) + 180) % 360 - 180) > 1.0:
                self._after = None
                return                                     # the body turned: not a head-only measurement
            dpan, dtilt = rec['pan'] - last['pan'], rec['tilt'] - last['tilt']
            if abs(dpan) < 0.5 and abs(dtilt) < 0.5:
                self._drift(rec, setting)                  # same head position: did the picture still move?
                return
            stood = (rec['speed'] < 4.0 and last['speed'] < 4.0 and
                     (not rec['dist'] or not last['dist'] or 0.8 < rec['dist'] / last['dist'] < 1.25))
            self._moved_n += 1
            probe = stood and max(abs(dpan), abs(dtilt)) >= MIN_TURN and self._moved_n % PROBE_EVERY == 0
            self._after = {'rec': rec, 'dpan': dpan, 'dtilt': dtilt, 'seen': now or _now()} if probe else None
            if stood:
                self._measure('pan', dpan, last['ax'] - rec['ax'], setting[0])
                self._measure('tilt', dtilt, rec['ay'] - last['ay'], setting[1])
            self._turn_result(tr, rec, setting)

    def _measure(self, axis, turned, shift, setting):
        """Turned `turned` servo degrees, the face moved `shift` of the picture (the expected way = +)."""
        if abs(turned) < MIN_TURN or abs(shift) < MIN_SHIFT:
            return
        a = self.n[axis]
        if a.get('base') is None:
            a['base'] = float(setting)
        size = turned / shift
        if size < 0:                                   # the face moved the wrong way: mirrored picture?
            if abs(turned) >= 8 and abs(shift) >= 0.05:
                a['mirrored'] = a.get('mirrored', 0) + 1
                if a['mirrored'] == 5:
                    self._note(f"the picture looks {'mirrored' if axis == 'pan' else 'upside down'}: 5 times the face "
                               "moved the wrong way when the head turned. Run Settings > Camera check")
                self._dirty = True
            return
        if not 0.3 * setting <= size <= 3.0 * setting:
            return                                     # a person who moved, a wrong match: not a measurement
        a['mirrored'] = max(0, a.get('mirrored', 0) - 1)
        before = statistics.median(a['fov']) if len(a['fov']) >= NEED else None
        a['fov'] = (a['fov'] + [round(size, 1)])[-KEEP:]
        self.n['measured'] = self.n.get('measured', 0) + 1
        self._dirty = True
        if len(a['fov']) >= NEED:
            now_v = statistics.median(a['fov'])
            what = 'across' if axis == 'pan' else 'up-down'
            if before is None:
                self._note(f"measured the picture {what}: {now_v:.0f} servo degrees (Settings say {setting:g}°)"
                           + (': turns will be right now' if abs(now_v - setting) / setting > 0.1 else ': they match'))
            elif abs(now_v - before) / before > 0.08:
                self._note(f"the picture {what} is {now_v:.0f} servo degrees now (was {before:.0f}°)")

    def _turn_result(self, tr, rec, setting):
        """How far off the face still was after a turn toward it (the error left, in degrees)."""
        s = self._steer
        if not s or s['id'] != tr.id or rec['t'] < s['t'] or rec['t'] - s['t'] > GAP_S:
            return
        self._steer = None
        e0 = s['err'][0]
        if abs(e0) < MIN_TURN:
            return
        fov = self.fov('pan', setting[0])
        e1 = (rec['ax'] - 0.5) * fov                 # still this many degrees to the face
        n = self.n
        n['turns'] = n.get('turns', 0) + 1
        if len(n['err_first']) < 20:
            n['err_first'].append(round(abs(e1), 1))
        n['err_recent'] = (n['err_recent'] + [round(abs(e1), 1)])[-20:]
        n['overshoots'] = (n.get('overshoots', []) + [1 if e1 * e0 < 0 and abs(e1) > 2 else 0])[-20:]
        self._dirty = True

    def _drift(self, rec, setting):
        """Second still picture after a turn, the head not moved: the face drifted the way the turn moves the
        picture = the first one was taken before the servo got there (wait longer)."""
        af = self._after
        self._after = None
        if not af:
            return
        first = af['rec']
        if abs(af['dpan']) >= abs(af['dtilt']):
            d = -(rec['ax'] - first['ax']) * (1 if af['dpan'] > 0 else -1) * self.fov('pan', setting[0])
        else:
            d = (rec['ay'] - first['ay']) * (1 if af['dtilt'] > 0 else -1) * self.fov('tilt', setting[1])
        n = self.n
        n['drift'] = (n.get('drift', []) + [round(d, 2)])[-DRIFT_NEED:]
        self._dirty = True
        if len(n['drift']) < DRIFT_NEED:
            return
        old = n['settle_s']
        moving = sum(1 for d in n['drift'] if d > 1.0)          # the picture still moved by more than 1 degree
        calm = sum(1 for d in n['drift'] if abs(d) < 0.5)
        if moving >= 2:                                        # 2 of 8: turns from such pictures go too far
            n['settle_s'] = round(min(SETTLE_MAX, old + 0.05), 2)
        elif calm >= DRIFT_NEED - 1:                           # (nearly) never: it may trust pictures sooner
            n['settle_s'] = round(max(SETTLE_MIN, old - 0.03), 2)
        n['drift'] = []
        if n['settle_s'] != old:
            self._note(f"waits {n['settle_s']:.2f} s after a turn before it trusts a picture (was {old:.2f} s): "
                       + ('the picture was still moving' if n['settle_s'] > old else 'the head settles quicker'))

    # ---------- for people ----------
    def summary(self, setting=(62.0, 48.0)):
        with self.lock:
            n = self.n
            out = {'turns': n.get('turns', 0), 'measured': n.get('measured', 0), 'settle_s': self.settle_s(),
                   'gain': self.gain(), 'since': n.get('since'), 'log': list(n.get('log') or [])[-6:]}
            for ax, s in (('pan', setting[0]), ('tilt', setting[1])):
                a = n[ax]
                out[ax] = {'setting': float(s), 'samples': len(a['fov']), 'learned': len(a['fov']) >= NEED,
                           'fov': round(self.fov(ax, s), 1), 'mirrored': a.get('mirrored', 0) >= 5}
            ef, er = n.get('err_first') or [], n.get('err_recent') or []
            out['err_first'] = round(sum(ef) / len(ef), 1) if len(ef) >= 5 else None
            out['err_now'] = round(sum(er) / len(er), 1) if len(er) >= 5 else None
            ov = n.get('overshoots') or []
            out['overshoot_pct'] = round(100 * sum(ov) / len(ov)) if len(ov) >= 5 else None
            fav = self.favourite_dirs()
            out['people_dirs'] = [{'deg': d, 'pct': round(100 * p)} for d, p in fav[:3]]
            out['people_n'] = sum((n.get('people') or {}).values())
            return out

    def line(self, setting=(62.0, 48.0)):
        """One line for the log: what it knows."""
        s = self.summary(setting)
        parts = []
        for ax, what in (('pan', 'across'), ('tilt', 'up-down')):
            a = s[ax]
            parts.append(f"picture {what} {a['fov']:.0f}° " + (f"(measured, {a['samples']} turns)" if a['learned'] else
                                                              f"(from Settings; measured {a['samples']} of {NEED})"))
        parts.append(f"waits {s['settle_s']:.2f} s after a turn")
        if s['err_now'] is not None:
            parts.append(f"off by {s['err_now']}° after a turn" + (f" (at first {s['err_first']}°)" if s['err_first'] else ''))
        if s['people_dirs']:
            parts.append('people mostly come from ' + _side(s['people_dirs'][0]['deg']))
        return '; '.join(parts)

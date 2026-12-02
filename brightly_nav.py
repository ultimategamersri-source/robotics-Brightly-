#!/usr/bin/env python3
"""
BRIGHTLY NAV: the map, where the robot thinks it is, and guiding people ("take me to the office").

How the robot knows where it is: there are no wheel encoders yet, so it works it out from the
motor commands it sends ("dead reckoning"): driving forward at speed 5 for 2 s moves it
`speed x 2 s` along its heading; pivoting for 1 s turns it `turn-rate x 1 s`. Calibrate those two
numbers once in the portal (Map tab > Calibrate). Real wheels slip, so the real robot drifts
from the map over time: set its position again on the map (drag it) when it's off.
Without the Arduino connected the same model runs as a simulation/demo.

Guiding: the map is a floor plan (walls in metres + named places). "Take me to the office room"
plans a route around the walls (A* on a 0.2 m grid, keeping 0.3 m from walls), straightens it,
then drives it as turn / straight / turn / straight. NO OBSTACLE SENSOR YET: someone must watch it.

Coordinates: metres, x to the right, y DOWN (like a drawing), heading in degrees,
0 = right (+x), 90 = down (+y). Turning right increases the heading.

Files: ~/brightly_data/map.json (floor plan), ~/brightly_data/nav.json (calibration, last position).
"""
import difflib
import heapq
import json
import math
import os
import re
import threading
import time
from collections import deque

DATA_DIR = os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data'))
CELL = 0.2              # planning grid, metres
CLEARANCE = 0.3         # keep this far from walls (half the robot's width + margin)
MIN_PWM, MAX_PWM = 90, 255   # same as firmware/rover_motor: speed level -> PWM


def _pwm(level):
    level = max(1, min(9, int(level)))
    return MIN_PWM + (MAX_PWM - MIN_PWM) * (level - 1) / 8


def _pwm_pct(p):
    """Wheel speed in % (the M command of sketch v4) -> signed PWM, same formula as the firmware."""
    p = max(-100, min(100, int(p)))
    if p == 0:
        return 0.0
    pwm = MIN_PWM + (MAX_PWM - MIN_PWM) * (abs(p) - 1) / 99
    return pwm if p > 0 else -pwm


TURN_PERCENT = 0.85         # firmware: a pivot (L/R) drives both sides at 85 % of the level's PWM


def _norm_angle(a):
    """-180 < a <= 180"""
    a = (a + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def _walls_with_doors(x1, y1, x2, y2, doors):
    """A straight wall from (x1,y1) to (x2,y2) with door gaps [(start, end), ...] along it."""
    horiz = y1 == y2
    a, b = (x1, x2) if horiz else (y1, y2)
    segs, pos = [], a
    for d0, d1 in sorted(doors):
        if d0 > pos:
            segs.append((pos, d0))
        pos = max(pos, d1)
    if pos < b:
        segs.append((pos, b))
    return [[s, y1, e, y1] if horiz else [x1, s, x1, e] for s, e in segs]


def default_map():
    """A demo school floor (24 m x 14 m). Edit it in the portal to match the real building."""
    walls = [[0, 0, 24, 0], [24, 0, 24, 14], [0, 14, 24, 14], [0, 0, 0, 14]]
    walls += _walls_with_doors(0, 6, 24, 6, [(2.2, 3.8), (8.2, 9.8), (14.2, 15.8), (20.2, 21.8)])
    walls += _walls_with_doors(0, 8, 24, 8, [(1.2, 4.8), (6.7, 8.3), (11.7, 13.3), (19.2, 20.8)])
    for x in (6, 12, 18):
        walls.append([x, 0, x, 6])
    for x in (6, 9, 16):
        walls.append([x, 8, x, 14])
    places = [
        {'name': 'Office room', 'x': 3, 'y': 3, 'aliases': ['office', 'principal', "principal's office", 'admin office']},
        {'name': 'Staff room', 'x': 9, 'y': 3, 'aliases': ['staff', 'staffroom', 'teachers room', "teachers' room"]},
        {'name': 'Library', 'x': 15, 'y': 3, 'aliases': ['books']},
        {'name': 'Classroom 1', 'x': 21, 'y': 3, 'aliases': ['class 1', 'class one', 'classroom one']},
        {'name': 'Corridor', 'x': 12, 'y': 7, 'aliases': ['hallway', 'hall']},
        {'name': 'Entrance', 'x': 3, 'y': 11.5, 'aliases': ['reception', 'main entrance', 'front door', 'home', 'base', 'start']},
        {'name': 'Washroom', 'x': 7.5, 'y': 11, 'aliases': ['toilet', 'restroom', 'bathroom', 'washrooms', 'toilets']},
        {'name': 'Classroom 2', 'x': 12.5, 'y': 11, 'aliases': ['class 2', 'class two', 'classroom two']},
        {'name': 'Science lab', 'x': 20, 'y': 11, 'aliases': ['lab', 'laboratory', 'science laboratory']},
    ]
    return {'name': 'Demo school floor (edit me)', 'width': 24, 'height': 14,
            'wall_height': 2.6, 'walls': walls, 'places': places,
            'home': {'x': 3, 'y': 11, 'heading': 270}}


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


def validate_map(m):
    """Clean a map coming from the portal editor. Raises ValueError if unusable."""
    w = float(m.get('width', 0))
    h = float(m.get('height', 0))
    if not (2 <= w <= 200 and 2 <= h <= 200):
        raise ValueError('map width/height must be 2-200 m')
    walls = []
    for s in m.get('walls', []):
        if len(s) == 4:
            x1, y1, x2, y2 = (round(float(v), 2) for v in s)
            if math.hypot(x2 - x1, y2 - y1) >= 0.05:
                walls.append([x1, y1, x2, y2])
    places, names = [], set()
    for p in m.get('places', []):
        name = ' '.join(str(p.get('name', '')).split())[:40]
        if not name or name.lower() in names:
            continue
        names.add(name.lower())
        aliases = [' '.join(str(a).split())[:40] for a in p.get('aliases', []) if str(a).strip()][:10]
        places.append({'name': name, 'x': round(min(max(float(p['x']), 0), w), 2),
                       'y': round(min(max(float(p['y']), 0), h), 2), 'aliases': aliases})
    home = m.get('home') or {'x': 1, 'y': 1, 'heading': 0}
    return {'name': str(m.get('name', 'Map'))[:60], 'width': w, 'height': h,
            'wall_height': float(m.get('wall_height', 2.6)), 'walls': walls, 'places': places,
            'home': {'x': float(home['x']), 'y': float(home['y']), 'heading': float(home.get('heading', 0)) % 360}}


def _seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == dy == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


# ───────────────────────── where the robot is ─────────────────────────
class Tracker:
    """Dead reckoning from motor commands. note_motor() is called for every F/B/L/R/S sent."""

    def __init__(self, nav):
        self.nav = nav
        self._lock = threading.Lock()
        home = nav.map['home']
        saved = nav.cal.get('pose')
        p = saved if saved else home
        self.x, self.y, self.h = float(p['x']), float(p['y']), float(p.get('heading', 0)) % 360
        self.dir, self.level = 'S', 0
        self.wheels = (0, 0)                        # % left/right while dir == 'M' (smooth curves)
        self.t = time.time()
        self.odo = 0.0                              # metres driven (commanded), ever
        self.odo_hist = deque(maxlen=600)           # (t, odo) every 0.5 s, for the GPS check
        self.trail = deque(maxlen=400)
        self.last_motion = 0.0
        self._saved_at = 0.0

    def speed_mps(self, level):
        c = self.nav.cal
        return c['mps'] * _pwm(level) / _pwm(c['level'])

    def turn_dps(self, level):
        c = self.nav.cal
        return c['dps'] * _pwm(level) / _pwm(c['level'])

    def _integrate(self):
        now = time.time()
        dt = max(0.0, min(now - self.t, 2.0))      # never jump more than 2 s at once
        self.t = now
        if self.dir in 'FB' and self.dir != 'S' and dt:
            v = self.speed_mps(self.level) * (1 if self.dir == 'F' else -1)
            r = math.radians(self.h)
            m = self.nav.map
            self.x = min(max(self.x + v * dt * math.cos(r), 0.0), m['width'])
            self.y = min(max(self.y + v * dt * math.sin(r), 0.0), m['height'])
            self.odo += abs(v) * dt
            self.last_motion = now
            if not self.trail or math.hypot(self.x - self.trail[-1][0], self.y - self.trail[-1][1]) > 0.15:
                self.trail.append((round(self.x, 2), round(self.y, 2)))
        elif self.dir in ('L', 'R') and dt:
            self.h = (self.h + self.turn_dps(self.level) * dt * (1 if self.dir == 'R' else -1)) % 360
            self.last_motion = now
        elif self.dir == 'M' and dt:
            c = self.nav.cal
            ref = _pwm(c['level'])
            ul, ur = _pwm_pct(self.wheels[0]) / ref, _pwm_pct(self.wheels[1]) / ref
            v = c['mps'] * (ul + ur) / 2                      # forward m/s
            w = c['dps'] / TURN_PERCENT * (ul - ur) / 2       # degrees/s, + = turning right
            r = math.radians(self.h + w * dt / 2)
            m = self.nav.map
            self.x = min(max(self.x + v * dt * math.cos(r), 0.0), m['width'])
            self.y = min(max(self.y + v * dt * math.sin(r), 0.0), m['height'])
            self.h = (self.h + w * dt) % 360
            self.odo += abs(v) * dt
            self.last_motion = now
            if not self.trail or math.hypot(self.x - self.trail[-1][0], self.y - self.trail[-1][1]) > 0.15:
                self.trail.append((round(self.x, 2), round(self.y, 2)))
        if not self.odo_hist or now - self.odo_hist[-1][0] >= 0.5:
            self.odo_hist.append((now, self.odo))

    def note_motor(self, direction, level=None):
        with self._lock:
            self._integrate()
            d = (direction or 'S').upper()[:1]
            self.dir = d if d in 'FBLR' else 'S'
            self.wheels = (0, 0)
            if level is not None:
                self.level = max(1, min(9, int(level)))

    def note_wheels(self, left, right):
        """The M command (wheel speeds in %, sketch v4) was sent."""
        with self._lock:
            self._integrate()
            self.wheels = (int(left), int(right))
            self.dir = 'M' if (left or right) else 'S'

    def tick(self):
        with self._lock:
            self._integrate()
            if time.time() - self._saved_at > 5:
                self._saved_at = time.time()
                self.nav.save_pose(self.x, self.y, self.h)

    def pose(self):
        with self._lock:
            self._integrate()
            return {'x': round(self.x, 3), 'y': round(self.y, 3), 'heading': round(self.h, 1),
                    'moving': self.dir, 'level': self.level, 'odo_m': round(self.odo, 2)}

    def set_pose(self, x, y, heading=None):
        with self._lock:
            self._integrate()
            m = self.nav.map
            self.x = min(max(float(x), 0.0), m['width'])
            self.y = min(max(float(y), 0.0), m['height'])
            if heading is not None:
                self.h = float(heading) % 360
            self.trail.clear()
        self.nav.save_pose(self.x, self.y, self.h)

    def odometry_since(self, seconds):
        """Metres the robot was told to drive in the last `seconds`."""
        now = time.time()
        with self._lock:
            self._integrate()
            past = [o for t, o in self.odo_hist if t >= now - seconds]
            return self.odo - (past[0] if past else self.odo)


# ───────────────────────── map + planning + guiding ─────────────────────────
class Nav:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.map_path = os.path.join(DATA_DIR, 'map.json')
        self.cal_path = os.path.join(DATA_DIR, 'nav.json')
        m = _load(self.map_path, None)
        try:
            self.map = validate_map(m) if m else default_map()
        except (ValueError, KeyError, TypeError):
            self.map = default_map()
        if not m:
            _atomic_write(self.map_path, self.map)
        self.cal = {'level': 5, 'mps': 0.35, 'dps': 90.0, 'calibrated': False}
        self.cal.update(_load(self.cal_path, {}))
        self._grid = None
        self._grid_lock = threading.Lock()
        self.tracker = Tracker(self)
        self.driver = None              # fn(direction, level): sends to the Arduino (set by the brain)
        self.obstacle_fn = None         # fn() -> (clear, text) from the ultrasonic sensors (set by the brain)
        self.block_wait_s = 20          # wait this long for a blocked path to clear, then give up
        self._fail = None
        self.on_event = None            # fn(kind, text): 'arrived', 'cancelled', 'error' (brain speaks)
        self.state = {'status': 'idle', 'target': None, 'path': [], 'index': 0,
                      'message': 'Ready', 'started': None, 'eta_s': None}
        self._cancel = threading.Event()
        self._thread = None
        self._last_cal_run = {}
        threading.Thread(target=self._ticker, daemon=True).start()

    # ---- storage ----
    def save_map(self, m):
        m = validate_map(m)
        with self._grid_lock:
            self.map = m
            self._grid = None
        _atomic_write(self.map_path, m)
        return m

    def reset_map(self):
        return self.save_map(default_map())

    def save_pose(self, x, y, h):
        self.cal['pose'] = {'x': round(x, 3), 'y': round(y, 3), 'heading': round(h, 1)}
        try:
            _atomic_write(self.cal_path, self.cal)
        except OSError:
            pass

    def _ticker(self):
        while True:
            time.sleep(0.2)
            self.tracker.tick()

    # ---- motors ----
    def set_driver(self, fn):
        self.driver = fn

    def note_motor(self, direction, level=None):
        self.tracker.note_motor(direction, level)

    def note_wheels(self, left, right):
        self.tracker.note_wheels(left, right)

    def _drive(self, direction, level):
        if self.driver:
            self.driver(direction, level)       # the brain's sender also updates the tracker
        else:
            self.tracker.note_motor(direction, level)   # simulation only

    # ---- places ----
    def places(self):
        return self.map['places']

    def place_names(self):
        return [p['name'] for p in self.map['places']]

    @staticmethod
    def _clean(text):
        t = re.sub(r"[^a-z0-9' ]+", ' ', text.lower())
        t = re.sub(r"\b(the|a|an|my|our|please|now|right)\b", ' ', t)
        return ' '.join(t.split())

    def match_place(self, text):
        t = self._clean(text)
        if not t:
            return None
        cands = []
        for p in self.map['places']:
            for n in [p['name']] + p.get('aliases', []):
                cands.append((self._clean(n), p))
        for n, p in cands:
            if n == t:
                return p
        inside = [(len(n), p) for n, p in cands if n and re.search(r'\b' + re.escape(n) + r'\b', t)]
        if inside:
            return max(inside, key=lambda x: x[0])[1]
        within = [(len(n), p) for n, p in cands if t and re.search(r'\b' + re.escape(t) + r'\b', n)]
        if within:
            return min(within, key=lambda x: x[0])[1]
        names = [n for n, _ in cands]
        close = difflib.get_close_matches(t, names, n=1, cutoff=0.75)
        if close:
            return next(p for n, p in cands if n == close[0])
        return None

    def describe(self, place):
        """'The library is about 9 metres away, ahead and to my right.'"""
        pose = self.tracker.pose()
        dx, dy = place['x'] - pose['x'], place['y'] - pose['y']
        dist = math.hypot(dx, dy)
        if dist < 1.0:
            return f"We are at the {place['name']}."
        rel = _norm_angle(math.degrees(math.atan2(dy, dx)) - pose['heading'])
        if abs(rel) < 30:
            where = 'straight ahead of me'
        elif abs(rel) > 150:
            where = 'behind me'
        else:
            where = ('ahead and ' if abs(rel) < 90 else '') + ('to my right' if rel > 0 else 'to my left')
        return f"The {place['name']} is about {dist:.0f} metres away, {where}."

    # ---- planning ----
    def _build_grid(self):
        m = self.map
        cols, rows = int(math.ceil(m['width'] / CELL)), int(math.ceil(m['height'] / CELL))
        walls = m['walls']
        blocked = bytearray(cols * rows)
        pad = CLEARANCE + CELL * 0.5
        for (x1, y1, x2, y2) in walls:
            c0 = max(0, int((min(x1, x2) - pad) / CELL))
            c1 = min(cols - 1, int((max(x1, x2) + pad) / CELL))
            r0 = max(0, int((min(y1, y2) - pad) / CELL))
            r1 = min(rows - 1, int((max(y1, y2) + pad) / CELL))
            for r in range(r0, r1 + 1):
                cy = (r + 0.5) * CELL
                for c in range(c0, c1 + 1):
                    if not blocked[r * cols + c] and _seg_dist((c + 0.5) * CELL, cy, x1, y1, x2, y2) < CLEARANCE:
                        blocked[r * cols + c] = 1
        return cols, rows, blocked

    def grid(self):
        with self._grid_lock:
            if self._grid is None:
                self._grid = self._build_grid()
            return self._grid

    def _cell(self, x, y):
        cols, rows, _ = self.grid()
        return min(cols - 1, max(0, int(x / CELL))), min(rows - 1, max(0, int(y / CELL)))

    def _nearest_free(self, c, r):
        cols, rows, blocked = self.grid()
        if not blocked[r * cols + c]:
            return c, r
        seen, q = {(c, r)}, deque([(c, r)])
        while q:
            cc, rr = q.popleft()
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nc, nr = cc + dc, rr + dr
                if 0 <= nc < cols and 0 <= nr < rows and (nc, nr) not in seen:
                    if not blocked[nr * cols + nc]:
                        return nc, nr
                    seen.add((nc, nr))
                    q.append((nc, nr))
        return None

    def _line_free(self, a, b):
        cols, rows, blocked = self.grid()
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, int(dist / (CELL * 0.5)))
        for i in range(steps + 1):
            x = a[0] + (b[0] - a[0]) * i / steps
            y = a[1] + (b[1] - a[1]) * i / steps
            c, r = min(cols - 1, int(x / CELL)), min(rows - 1, int(y / CELL))
            if blocked[r * cols + c]:
                return False
        return True

    def plan(self, x0, y0, x1, y1):
        """Waypoints [(x, y), ...] from (x0,y0) to (x1,y1) around the walls, or None."""
        cols, rows, blocked = self.grid()
        s = self._nearest_free(*self._cell(x0, y0))
        g = self._nearest_free(*self._cell(x1, y1))
        if not s or not g:
            return None
        open_, came, cost = [(0.0, s)], {s: None}, {s: 0.0}
        d2 = math.sqrt(2)
        while open_:
            _, cur = heapq.heappop(open_)
            if cur == g:
                break
            cc, cr = cur
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                nc, nr = cc + dc, cr + dr
                if not (0 <= nc < cols and 0 <= nr < rows) or blocked[nr * cols + nc]:
                    continue
                if dc and dr and (blocked[cr * cols + nc] or blocked[nr * cols + cc]):
                    continue                    # don't cut corners
                ncost = cost[cur] + (d2 if dc and dr else 1.0)
                if ncost < cost.get((nc, nr), 1e18):
                    cost[(nc, nr)] = ncost
                    came[(nc, nr)] = cur
                    hx, hy = abs(nc - g[0]), abs(nr - g[1])
                    heapq.heappush(open_, (ncost + max(hx, hy) + (d2 - 1) * min(hx, hy), (nc, nr)))
        if g not in came:
            return None
        cells, cur = [], g
        while cur:
            cells.append(cur)
            cur = came[cur]
        cells.reverse()
        pts = [(x0, y0)] + [((c + 0.5) * CELL, (r + 0.5) * CELL) for c, r in cells[1:-1]] + [(x1, y1)]
        # straighten: keep only the corners needed to stay clear of walls
        out, i = [pts[0]], 0
        while i < len(pts) - 1:
            j = len(pts) - 1
            while j > i + 1 and not self._line_free(pts[i], pts[j]):
                j -= 1
            out.append(pts[j])
            i = j
        return [(round(x, 2), round(y, 2)) for x, y in out]

    # ---- guiding ----
    @property
    def active(self):
        return self._thread is not None and self._thread.is_alive()

    def status(self):
        st = dict(self.state)
        st['pose'] = self.tracker.pose()
        st['trail'] = list(self.tracker.trail)
        st['calibration'] = {k: self.cal[k] for k in ('level', 'mps', 'dps', 'calibrated')}
        st['driver'] = 'robot' if self.driver else 'simulation'
        return st

    def go(self, name_or_place, level=None):
        """Start guiding to a place. Returns (ok, message, place)."""
        place = name_or_place if isinstance(name_or_place, dict) else self.match_place(name_or_place)
        if not place:
            return False, f"I don't know where {name_or_place} is. Add it on the map.", None
        self.cancel('new destination', quiet=True)
        pose = self.tracker.pose()
        path = self.plan(pose['x'], pose['y'], place['x'], place['y'])
        if not path:
            self.state.update(status='error', target=place['name'], path=[], message='No route found')
            return False, f"I can't find a way to the {place['name']} on my map.", place
        lvl = level or self.cal['level']
        eta, h = 0.0, pose['heading']
        for a, b in zip(path, path[1:]):
            bearing = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            eta += abs(_norm_angle(bearing - h)) / max(1.0, self.tracker.turn_dps(lvl)) + 0.5
            eta += math.hypot(b[0] - a[0], b[1] - a[1]) / max(0.05, self.tracker.speed_mps(lvl)) + 0.3
            h = bearing
        self._cancel.clear()
        self.state = {'status': 'starting', 'target': place['name'], 'path': [list(p) for p in path],
                      'index': 0, 'message': f"Going to the {place['name']}", 'started': time.time(),
                      'eta_s': round(eta)}
        self._thread = threading.Thread(target=self._run, args=(place, path, lvl), daemon=True)
        self._thread.start()
        return True, f"Follow me to the {place['name']}.", place

    def go_pose(self, x, y, heading=None, level=None, label='my place'):
        """Drive straight back to a spot (no map planning: used to go back where it started after
        following someone). Turns to `heading` at the end. Quiet (no 'arrived' speech). Returns (ok, msg)."""
        self.cancel('new destination', quiet=True)
        pose = self.tracker.pose()
        path = [(pose['x'], pose['y']), (float(x), float(y))]
        lvl = level or self.cal['level']
        place = {'name': label, 'x': float(x), 'y': float(y), 'quiet': True, 'heading': heading}
        self._cancel.clear()
        self.state = {'status': 'starting', 'target': label, 'path': [list(p) for p in path], 'index': 0,
                      'message': f'Going back to {label}', 'started': time.time(), 'eta_s': None}
        self._thread = threading.Thread(target=self._run, args=(place, path, lvl), daemon=True)
        self._thread.start()
        return True, f'Going back to {label}.'

    def turn_by(self, degrees, level=None, timeout=None):
        """Pivot on the spot by `degrees` (+ = right, may be more than 180), blocking, using the
        dead-reckoning heading. Not while guiding. True when done."""
        if self.active or abs(degrees) < 2:
            return abs(degrees) < 2
        lvl = level or self.cal['level']
        dps = max(1.0, self.tracker.turn_dps(lvl))
        d, sign = ('R', 1) if degrees > 0 else ('L', -1)
        turned, last = 0.0, self.tracker.pose()['heading']
        limit = time.time() + (timeout or abs(degrees) / dps * 2 + 2)
        self._drive(d, lvl)
        try:
            while time.time() < limit:
                h = self.tracker.pose()['heading']
                turned += sign * _norm_angle(h - last)
                last = h
                left = abs(degrees) - turned
                if left <= 1.0:
                    break
                time.sleep(min(0.02, left / dps))
        finally:
            self._drive('S', lvl)
        time.sleep(0.3)
        return abs(degrees) - turned <= 3.0

    def cancel(self, reason='stopped', quiet=False):
        if self.active:
            self._cancel.set()
            self._thread.join(timeout=2)
            self.state.update(status='cancelled', message=f'Stopped: {reason}')
            if not quiet and self.on_event:
                self.on_event('cancelled', reason)

    def _wait(self, seconds):
        """Sleep but wake up at once if cancelled. True = completed."""
        return not self._cancel.wait(seconds)

    def _turn_to(self, bearing, lvl):
        """Pivot until the tracked heading reaches `bearing` (stops on the estimate, so any delay
        in sending the commands doesn't make it overshoot). Counts the degrees turned, so a
        half turn (180°) works too."""
        pose = self.tracker.pose()
        turn = _norm_angle(bearing - pose['heading'])
        if abs(turn) <= 4:
            return True
        d = 'R' if turn > 0 else 'L'
        sign = 1 if turn > 0 else -1
        dps = max(1.0, self.tracker.turn_dps(lvl))
        self.state.update(status='turning', message=f"Turning {'right' if turn > 0 else 'left'} {abs(turn):.0f}°")
        limit = time.time() + abs(turn) / dps * 2 + 2
        turned, last = 0.0, pose['heading']
        self._drive(d, lvl)
        try:
            while not self._cancel.is_set() and time.time() < limit:
                h = self.tracker.pose()['heading']
                turned += sign * _norm_angle(h - last)
                last = h
                left = abs(turn) - turned
                if left <= 1.0:
                    break
                self._cancel.wait(min(0.02, left / dps))
        finally:
            self._drive('S', lvl)
        return not self._cancel.is_set() and self._wait(0.35)

    def _path_clear(self):
        if self.obstacle_fn is None:
            return True, ''
        try:
            return self.obstacle_fn()
        except Exception:
            return True, ''

    def _wait_until_clear(self, why):
        """Something is in front: ask politely and wait (up to block_wait_s). True = clear again."""
        self.state.update(status='waiting', message=f"Something is in the way ({why})")
        if self.on_event:
            self.on_event('blocked', why)
        end, clear_since = time.time() + self.block_wait_s, None
        while time.time() < end:
            if self._cancel.wait(0.2):
                return False
            clear, why = self._path_clear()
            if clear:
                clear_since = clear_since or time.time()
                if time.time() - clear_since >= 1.0:
                    return True
            else:
                clear_since = None
        self._fail = f"the way was blocked for {self.block_wait_s} s ({why})"
        return False

    def _drive_to(self, goal, lvl):
        """Drive straight until the tracked position has covered the distance to `goal`,
        pausing whenever the ultrasonic sensors see something in the way."""
        p0 = self.tracker.pose()
        dist = math.hypot(goal[0] - p0['x'], goal[1] - p0['y'])
        if dist < 0.05:
            return True
        self.state.update(status='driving', message=f"Driving {dist:.1f} m")
        limit = time.time() + dist / max(0.05, self.tracker.speed_mps(lvl)) * 2 + 2
        clear, why = self._path_clear()
        if not clear and not self._wait_until_clear(why):
            return False
        self._drive('F', lvl)
        try:
            while not self._cancel.is_set() and time.time() < limit:
                p = self.tracker.pose()
                left = dist - math.hypot(p['x'] - p0['x'], p['y'] - p0['y'])
                if left <= 0.01:
                    break
                clear, why = self._path_clear()
                if not clear:
                    self._drive('S', lvl)
                    if not self._wait_until_clear(why):
                        return False
                    self.state.update(status='driving', message=f"Driving {left:.1f} m")
                    limit = time.time() + left / max(0.05, self.tracker.speed_mps(lvl)) * 2 + 2
                    self._drive('F', lvl)
                    continue
                self._cancel.wait(min(0.02, left / max(0.05, self.tracker.speed_mps(lvl))))
        finally:
            self._drive('S', lvl)
        return not self._cancel.is_set() and self._wait(0.3)

    def _run(self, place, path, lvl):
        ok = True
        self._fail = None
        try:
            for i in range(1, len(path)):
                self.state['index'] = i
                b = path[i]
                pose = self.tracker.pose()
                bearing = math.degrees(math.atan2(b[1] - pose['y'], b[0] - pose['x']))
                if not self._turn_to(bearing, lvl) or not self._drive_to(b, lvl):
                    ok = False
                    break
        except Exception as e:
            ok = False
            self.state.update(status='error', message=str(e))
            if self.on_event:
                self.on_event('error', str(e))
        finally:
            self._drive('S', lvl)
        if ok and place.get('heading') is not None:
            ok = self._turn_to(float(place['heading']), lvl)
        if ok:
            self.state.update(status='arrived', message=f"Arrived at the {place['name']}", index=len(path) - 1)
            if self.on_event and not place.get('quiet'):
                self.on_event('arrived', place['name'])
        elif self._fail and not self._cancel.is_set():
            self.state.update(status='error', message=f"Stopped: {self._fail}")
            if self.on_event and not place.get('quiet'):
                self.on_event('error', self._fail)

    # ---- calibration ----
    def calibrate_run(self, kind, seconds=2.0):
        """Drive forward (kind='forward') or pivot right (kind='turn') for `seconds` at nav speed."""
        if self.active:
            return False, 'Stop the guiding first.'
        seconds = max(0.5, min(5.0, float(seconds)))
        lvl = self.cal['level']
        d = 'F' if kind == 'forward' else 'R'
        self._last_cal_run[kind] = seconds
        self._drive(d, lvl)
        time.sleep(seconds)
        self._drive('S', lvl)
        what = 'how many centimetres it moved' if kind == 'forward' else 'how many degrees it turned'
        return True, f"Done: {seconds:.1f} s at speed {lvl}. Measure {what} and enter it."

    def set_calibration(self, kind, measured, seconds=None):
        seconds = float(seconds or self._last_cal_run.get(kind) or 2.0)
        measured = float(measured)
        if measured <= 0:
            raise ValueError('measurement must be more than 0')
        if kind == 'forward':
            self.cal['mps'] = round(measured / 100.0 / seconds, 3)
        elif kind == 'turn':
            self.cal['dps'] = round(measured / seconds, 1)
        elif kind == 'level':
            self.cal['level'] = max(1, min(9, int(measured)))
        else:
            raise ValueError('kind must be forward, turn or level')
        self.cal['calibrated'] = True
        _atomic_write(self.cal_path, self.cal)
        return {k: self.cal[k] for k in ('level', 'mps', 'dps', 'calibrated')}


NAV = None


def get_nav():
    global NAV
    if NAV is None:
        NAV = Nav()
    return NAV


def note_motor(direction, level=None):
    """Any code that sends F/B/L/R/S to the Arduino calls this (cheap; safe if nav isn't loaded)."""
    if NAV is not None:
        NAV.note_motor(direction, level)


_NAV_INTENT = re.compile(
    r"^\s*(?:(?:can|could|would|will)\s+you\s+|please\s+)?"
    r"(?:take|bring|guide|lead|walk|escort|show)\s+(?:me|us|him|her|them|this person)?\s*"
    r"(?:the\s+way\s+)?(?:to|towards|till|until)\s+(?P<place>.+?)\s*[.?!]*$"
    r"|^\s*(?:please\s+)?(?:go|drive|head|navigate|move)\s+(?:back\s+)?(?:to|towards)\s+(?P<place2>.+?)\s*[.?!]*$"
    r"|^\s*(?:please\s+)?(?:go|return|come)\s+(?:back\s+)?(?P<home>home|to base|to the base)\s*[.?!]*$"
    r"|^\s*(?:show me\s+)?(?:the\s+)?way to\s+(?P<place3>.+?)\s*[.?!]*$", re.I)
_WHERE = re.compile(r"^\s*(?:excuse me,?\s+)?where(?:'s| is| are)\s+(?:the\s+)?(?P<place>.+?)\s*[.?!]*$", re.I)


def parse_nav_intent(text):
    """('go', place_text) | ('where', place_text) | None"""
    m = _NAV_INTENT.match(text)
    if m:
        if m.group('home'):
            return 'go', 'home'
        return 'go', (m.group('place') or m.group('place2') or m.group('place3')).strip()
    m = _WHERE.match(text)
    if m:
        return 'where', m.group('place').strip()
    return None

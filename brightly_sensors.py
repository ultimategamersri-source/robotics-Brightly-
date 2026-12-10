#!/usr/bin/env python3
"""
Brightly's other sensors (Arduino sketch v4.2): the 'E' line once a second and the rear distance.

  E temp=23.4 hum=51.0 gas=312 batmv=3105 ax=12 ay=-8 az=1003 bump=40 encl=120 encr=118

Each sensor is optional: one that is not plugged in is missing from the line, and the Data tab says so.
Kept here: the newest values, 15 minutes second by second, 24 hours every 10 s (also written to
~/brightly_data/sensors/<day>.csv, kept 30 days), and alerts for the operator:
smoke / bad air, very hot, tipped over, bumped hard, battery low.

The battery: sketch v4.2 sends the millivolts AT PIN A0; the divider (100k + 33k) makes that
about 1/4 of the battery voltage, so battery volts = millivolts / 1000 x 4.03 (Settings > Data).
"""
import csv
import math
import os
import re
import threading
import time
from collections import deque

DATA_DIR = os.path.join(os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data')), 'sensors')
KEYS = ('temp', 'hum', 'gas', 'batmv', 'ax', 'ay', 'az', 'bump', 'encl', 'encr')
CSV_COLS = ('t', 'temp', 'hum', 'gas', 'battery_v', 'tilt', 'bump', 'speed_l', 'speed_r', 'front', 'left', 'right', 'rear')
DEFAULTS = {'divider': 4.03, 'battery_full_v': 12.7, 'battery_empty_v': 11.8, 'gas_alert': 400, 'hot_c': 45,
            'tilt_alert': 30}
BUMP_ALERT_MG = 1500                    # a jolt this hard (1.5 g on top of gravity) = hit or fell
GAS_WARMUP_S = 180                      # a fresh MQ-135 reads high for the first minutes
GONE_S = 5                              # a value older than this = the sensor is not answering

# name: (what it is, where it plugs in, the keys it sends)
SENSORS = {
    'climate': ('Temperature + humidity (DHT22)', 'Mega D26', ('temp', 'hum')),
    'air': ('Smoke / gas (MQ-135)', 'Mega A1', ('gas',)),
    'battery': ('Battery voltage (2 resistors)', 'Mega A0', ('batmv',)),
    'motion': ('Tilt + bumps (MPU6050)', 'Mega D20 SDA / D21 SCL', ('ax', 'ay', 'az', 'bump')),
    'wheels': ('Wheel encoders', 'Mega D18 / D19', ('encl', 'encr')),
    'rear': ('Rear distance (HC-SR04)', 'Mega D24 TRIG / D25 ECHO', ('rear',)),
}

_E = re.compile(r'(\w+)=(-?\d+(?:\.\d+)?)')


def parse_e(line):
    """'E temp=23.4 gas=312' -> {'temp': 23.4, 'gas': 312}"""
    out = {}
    for k, v in _E.findall(line or ''):
        if k in KEYS:
            out[k] = float(v) if '.' in v else int(v)
    return out


class Sensors:
    def __init__(self, settings=None, alert=None):
        self.settings = settings or (lambda: {})     # fn -> the 'sensors' settings
        self.alert = alert or (lambda text, kind='problem': None)
        self.now, self.seen, self.first = {}, {}, {}
        self.dist, self.dist_t = {}, 0.0
        self.live = deque(maxlen=900)                # (t, row) every second: 15 min
        self.hist = deque(maxlen=8640)               # (t, row) every 10 s: 24 h
        self.alerts = deque(maxlen=30)
        self.lines = 0
        self._alert_t, self._over = {}, {}
        self._enc_prev = None
        self._speed = (None, None)
        self._last_hist = 0.0
        self._lock = threading.Lock()
        self._load_today()

    # ---- input ----
    def cfg(self):
        c = dict(DEFAULTS)
        try:
            c.update(self.settings() or {})
        except Exception:
            pass
        return c

    def note_distances(self, front, left, right, rear=None):
        self.dist = {'front': front, 'left': left, 'right': right, 'rear': rear}
        self.dist_t = time.time()
        if rear is not None:
            self.seen['rear'] = self.dist_t
            self.first.setdefault('rear', self.dist_t)

    def feed(self, line, t=None):
        """One 'E ...' line from the Arduino."""
        t = t or time.time()
        vals = parse_e(line)
        with self._lock:
            self.lines += 1
            for k, v in vals.items():
                self.now[k] = v
                self.seen[k] = t
                self.first.setdefault(k, t)
            if 'encl' in vals and 'encr' in vals:
                if self._enc_prev and t > self._enc_prev[0]:
                    dt = t - self._enc_prev[0]
                    self._speed = (round(max(0, vals['encl'] - self._enc_prev[1]) / dt, 1),
                                   round(max(0, vals['encr'] - self._enc_prev[2]) / dt, 1))
                self._enc_prev = (t, vals['encl'], vals['encr'])
            row = self.row(t)
            self.live.append((t, row))
            if t - self._last_hist >= 10:
                self._last_hist = t
                self.hist.append((t, row))
                self._write(t, row)
        self._check(row, t)

    # ---- values ----
    def fresh(self, key, t=None):
        return (t or time.time()) - self.seen.get(key, 0) < GONE_S

    def present(self, t=None):
        t = t or time.time()
        return {name: any(self.fresh(k, t) for k in keys) for name, (_, _, keys) in SENSORS.items()}

    def row(self, t=None):
        """The values that make sense now (None = that sensor is not answering)."""
        t = t or time.time()
        c = self.cfg()
        g = lambda k: self.now.get(k) if self.fresh(k, t) else None
        bat_v = pct = None
        if g('batmv') is not None:
            bat_v = round(g('batmv') / 1000.0 * float(c['divider']), 2)
            full, empty = float(c['battery_full_v']), float(c['battery_empty_v'])
            if full > empty:
                pct = int(max(0, min(100, round((bat_v - empty) / (full - empty) * 100))))
        tilt = pitch = roll = None
        if None not in (g('ax'), g('ay'), g('az')):
            ax, ay, az = g('ax'), g('ay'), g('az')
            mag = math.sqrt(ax * ax + ay * ay + az * az) or 1
            tilt = round(math.degrees(math.acos(max(-1.0, min(1.0, az / mag)))), 1)
            pitch = round(math.degrees(math.atan2(ax, math.sqrt(ay * ay + az * az) or 1e-9)), 1)
            roll = round(math.degrees(math.atan2(ay, az or 1e-9)), 1)
        d = self.dist if time.time() - self.dist_t < 2 else {}
        sl, sr = self._speed if self.fresh('encl', t) else (None, None)
        return {'temp': g('temp'), 'hum': g('hum'), 'gas': g('gas'), 'battery_v': bat_v, 'battery_pct': pct,
                'tilt': tilt, 'pitch': pitch, 'roll': roll, 'bump': g('bump'), 'speed_l': sl, 'speed_r': sr,
                'front': d.get('front'), 'left': d.get('left'), 'right': d.get('right'), 'rear': d.get('rear')}

    # ---- alerts ----
    def _raise(self, key, text, kind='problem', every=300):
        now = time.time()
        if now - self._alert_t.get(key, 0) < every:
            return
        self._alert_t[key] = now
        self.alerts.append({'t': round(now), 'key': key, 'text': text})
        try:
            self.alert(text, kind)
        except Exception:
            pass

    def _held(self, key, cond, n=3):
        """True once cond held for n readings in a row (one odd reading is no alarm)."""
        self._over[key] = self._over.get(key, 0) + 1 if cond else 0
        return self._over[key] >= n

    def _check(self, row, t):
        c = self.cfg()
        gas = row['gas']
        warm = t - self.first.get('gas', t) > GAS_WARMUP_S
        if self._held('gas', gas is not None and warm and gas >= int(c['gas_alert'])):
            self._raise('gas', f"Smoke or bad air: the air sensor reads {gas} (alarm from {c['gas_alert']}). Check the room.")
        if self._held('hot', row['temp'] is not None and row['temp'] >= float(c['hot_c'])):
            self._raise('hot', f"Very hot near the robot: {row['temp']} °C (alarm from {c['hot_c']} °C).")
        if self._held('tilt', row['tilt'] is not None and row['tilt'] >= float(c['tilt_alert']), n=2):
            self._raise('tilt', f"The robot is tilted {row['tilt']}°: has it tipped over or is it on a slope?", every=120)
        if row['bump'] is not None and row['bump'] >= BUMP_ALERT_MG:
            self._raise('bump', f"The robot was bumped hard ({round(row['bump'] / 1000, 1)} g).", 'warn', every=60)
        if self._held('battery', row['battery_pct'] is not None and row['battery_pct'] <= 15, n=10):
            self._raise('battery', f"Battery low: {row['battery_v']} V (about {row['battery_pct']} %). Charge it soon.",
                        every=900)

    # ---- storage ----
    def _path(self, t):
        return os.path.join(DATA_DIR, time.strftime('%Y-%m-%d', time.localtime(t)) + '.csv')

    def _write(self, t, row):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            path = self._path(t)
            new = not os.path.exists(path)
            with open(path, 'a', newline='') as f:
                w = csv.writer(f)
                if new:
                    w.writerow(CSV_COLS)
                    self._tidy()
                w.writerow([round(t)] + ['' if row.get(k) is None else row[k] for k in CSV_COLS[1:]])
        except OSError:
            pass

    @staticmethod
    def _tidy(keep_days=30):
        try:
            files = sorted(f for f in os.listdir(DATA_DIR) if f.endswith('.csv'))
            for f in files[:-keep_days]:
                os.remove(os.path.join(DATA_DIR, f))
        except OSError:
            pass

    def _load_today(self):
        """After a restart the 24-hour charts still show the day so far."""
        cut = time.time() - 86400
        for day in (time.time() - 86400, time.time()):
            try:
                with open(self._path(day), newline='') as f:
                    for r in csv.DictReader(f):
                        t = float(r['t'])
                        if t < cut:
                            continue
                        row = {k: (float(r[k]) if r.get(k) not in (None, '') else None) for k in CSV_COLS[1:]}
                        self.hist.append((t, row))
            except (OSError, ValueError, KeyError):
                pass
        if self.hist:
            self._last_hist = self.hist[-1][0]

    # ---- for the console and the AI ----
    def series(self, seconds=600):
        src = self.live if seconds <= 900 else self.hist
        cut = time.time() - seconds
        pts = [(t, r) for t, r in list(src) if t >= cut]
        keys = ('temp', 'hum', 'gas', 'battery_v', 'tilt', 'bump', 'speed_l', 'speed_r', 'rear')
        return {'t': [round(t) for t, _ in pts], **{k: [r.get(k) for _, r in pts] for k in keys}}

    def status(self, seconds=600):
        t = time.time()
        pres = self.present(t)
        return {'now': self.row(t), 'present': pres, 'any': any(pres.values()),
                'sensors': {n: {'label': v[0], 'where': v[1], 'present': pres[n],
                                'seen_s': self._age(v[2], t)} for n, v in SENSORS.items()},
                'warming_up': bool(pres['air'] and t - self.first.get('gas', t) < GAS_WARMUP_S),
                'lines': self.lines, 'alerts': list(self.alerts)[-10:], 'settings': self.cfg(),
                'series': self.series(seconds)}

    def _age(self, keys, t):
        ages = [t - self.seen[k] for k in keys if k in self.seen]
        return round(min(ages), 1) if ages else None

    def battery_text(self):
        r = self.row()
        if r['battery_v'] is None:
            return None
        return f"{r['battery_v']} V" + (f" (about {r['battery_pct']} %)" if r['battery_pct'] is not None else '')

    def for_ai(self):
        """One line for the AI's prompt (only what is measured)."""
        r = self.row()
        bits = []
        if r['temp'] is not None:
            bits.append(f"{r['temp']} °C" + (f", {round(r['hum'])} % humidity" if r['hum'] is not None else ''))
        if r['gas'] is not None:
            bad = r['gas'] >= int(self.cfg()['gas_alert'])
            bits.append('the air sensor reads HIGH (possible smoke or gas)' if bad else 'the air is normal')
        if r['battery_v'] is not None:
            bits.append(f"battery {self.battery_text()}")
        if r['tilt'] is not None and r['tilt'] >= float(self.cfg()['tilt_alert']):
            bits.append(f"the robot is tilted {r['tilt']}°")
        return ('Sensors near the robot: ' + '; '.join(bits) + '.') if bits else ''


_SENSORS = None


def get(settings=None, alert=None):
    global _SENSORS
    if _SENSORS is None:
        _SENSORS = Sensors(settings, alert)
    elif settings or alert:
        _SENSORS.settings = settings or _SENSORS.settings
        _SENSORS.alert = alert or _SENSORS.alert
    return _SENSORS


if __name__ == '__main__':
    s = Sensors(alert=lambda text, kind='problem': print('ALERT', kind, text))
    for i in range(5):
        s.feed(f'E temp=24.{i} hum=50.0 gas=210 batmv=3080 ax=10 ay=-5 az=999 bump=12 encl={i * 40} encr={i * 38}')
        time.sleep(0.2)
    print(s.row())
    print(s.for_ai())

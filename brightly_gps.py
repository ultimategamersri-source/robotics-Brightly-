#!/usr/bin/env python3
"""
BRIGHTLY GPS: reads a serial GPS module (NEO-6M style, NMEA at 9600 baud) and watches for
"the wheels are driving but the robot isn't going anywhere".

WIRING (GPS module -> Raspberry Pi header):
    GPS VCC -> pin 1 (3.3 V)   (or pin 2, 5 V, only if your module board says 5 V is OK)
    GPS GND -> pin 6 (GND)
    GPS TX  -> pin 10 (GPIO15, RXD)        <- the one that matters
    GPS RX  -> pin 8  (GPIO14, TXD)        (optional)
Turn the port on once:  sudo raspi-config -> Interface Options -> Serial Port ->
    "login shell over serial?" No  -> "serial port hardware enabled?" Yes -> reboot.
Other port (e.g. a USB GPS):  export GPS_PORT=/dev/ttyUSB0   (GPS_BAUD=9600 by default)

States shown in the portal:
    not connected  no GPS sentences for 5 s (unplugged / not wired). The map then simply runs on
                   wheel commands (simulation/demo) and NO problem flags are raised.
    no fix         the module talks but has no satellites yet (needs open sky; indoors it may
                   never get one). No flags.
    fix            latitude/longitude/satellites/accuracy shown; the stuck check is active.

Stuck check (only with a good fix: >= 5 satellites and HDOP <= 3): if the robot was told to drive
at least 4 m in the last 20 s but the GPS moved less than max(2 m, 30% of that), it raises:
"wheels driven but GPS not moving: wheels stuck/slipping, battery too low, or a motor fault".
Consumer GPS is only accurate to ~2-5 m, which is why short moves are never judged.

Test on its own:  python3 ~/brightly_gps.py
"""
import math
import os
import threading
import time
from collections import deque

GPS_PORT = os.environ.get('GPS_PORT', '/dev/serial0')
GPS_BAUD = int(os.environ.get('GPS_BAUD', '9600'))
SILENT_S = 5.0
STUCK_WINDOW_S = 20.0
STUCK_MIN_EXPECTED_M = 4.0


def _checksum_ok(s):
    if not s.startswith('$') or '*' not in s:
        return False
    body, _, cs = s[1:].partition('*')
    x = 0
    for ch in body:
        x ^= ord(ch)
    try:
        return x == int(cs[:2], 16)
    except ValueError:
        return False


def _coord(value, hemi):
    """NMEA ddmm.mmmm / dddmm.mmmm -> decimal degrees."""
    if not value:
        return None
    try:
        dot = value.index('.')
        deg = float(value[:dot - 2])
        minutes = float(value[dot - 2:])
    except (ValueError, IndexError):
        return None
    d = deg + minutes / 60.0
    return -d if hemi in ('S', 'W') else d


def haversine_m(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


class GPS:
    def __init__(self, port=GPS_PORT, baud=GPS_BAUD):
        self.port, self.baud = port, baud
        self.last_sentence = 0.0
        self.sentences = 0
        self.fix = False
        self.quality = 0
        self.lat = self.lon = None
        self.sats = 0
        self.hdop = None
        self.alt_m = None
        self.speed_kmh = None
        self.course = None
        self.utc = None
        self.error = None
        self.track = deque(maxlen=3600)       # (t, lat, lon), one per second while fixed
        self.flags = deque(maxlen=20)
        self._last_flag = 0.0
        self._lock = threading.Lock()

    # ---- reading ----
    @property
    def connected(self):
        return time.time() - self.last_sentence < SILENT_S

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()
        return self

    def _run(self):
        try:
            import serial
        except ImportError:
            self.error = 'pyserial is not installed'
            return
        while True:
            if not os.path.exists(self.port):
                self.error = (f'{self.port} does not exist: turn on the serial port (sudo raspi-config '
                              '-> Interface Options -> Serial Port: login shell No, hardware Yes)'
                              if self.port == '/dev/serial0' else f'{self.port} does not exist')
                time.sleep(5)
                continue
            try:
                ser = serial.Serial(self.port, self.baud, timeout=1)
            except Exception as e:
                self.error = f'{self.port}: {e}'
                time.sleep(5)
                continue
            self.error = None
            try:
                while True:
                    raw = ser.readline()
                    if raw:
                        self.feed(raw.decode('ascii', 'replace').strip())
                    elif not self.connected:
                        self.fix = False
            except Exception as e:
                self.error = f'{self.port}: {e}'
                try:
                    ser.close()
                except Exception:
                    pass
                time.sleep(3)

    def feed(self, s):
        """Parse one NMEA sentence (also used by tests)."""
        if not _checksum_ok(s):
            return
        f = s[1:s.index('*')].split(',')
        kind = f[0][2:]
        with self._lock:
            self.last_sentence = time.time()
            self.sentences += 1
            if kind == 'RMC' and len(f) >= 10:
                self.utc = f[1][:6] or self.utc
                if f[2] == 'A':
                    lat, lon = _coord(f[3], f[4]), _coord(f[5], f[6])
                    if lat is not None and lon is not None:
                        self.lat, self.lon, self.fix = lat, lon, True
                        self.speed_kmh = round(float(f[7] or 0) * 1.852, 1)
                        self.course = float(f[8]) if f[8] else None
                        now = time.time()
                        if not self.track or now - self.track[-1][0] >= 1.0:
                            self.track.append((now, lat, lon))
                else:
                    self.fix = False
            elif kind == 'GGA' and len(f) >= 10:
                self.quality = int(f[6] or 0)
                self.sats = int(f[7] or 0)
                self.hdop = float(f[8]) if f[8] else None
                self.alt_m = float(f[9]) if f[9] else None
                if self.quality == 0:
                    self.fix = False

    # ---- the "moving but not moving" check ----
    def good_fix(self):
        return self.connected and self.fix and self.sats >= 5 and (self.hdop or 99) <= 3.0

    def _watch(self):
        while True:
            time.sleep(2)
            try:
                self.check_stuck()
            except Exception:
                pass

    def check_stuck(self, nav=None, now=None):
        """Returns the flag text if a problem is raised now, else None."""
        if not self.good_fix():
            return None
        if nav is None:
            import brightly_nav
            nav = brightly_nav.NAV
        if nav is None:
            return None
        now = now or time.time()
        expected = nav.tracker.odometry_since(STUCK_WINDOW_S)
        if expected < STUCK_MIN_EXPECTED_M:
            return None
        with self._lock:
            old = [(la, lo) for t, la, lo in self.track if now - STUCK_WINDOW_S <= t <= now - STUCK_WINDOW_S + 4]
            new = [(la, lo) for t, la, lo in self.track if t >= now - 4]
        if not old or not new:
            return None
        avg = lambda pts: (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        moved = haversine_m(avg(old), avg(new))
        if moved >= max(2.0, 0.3 * expected) or now - self._last_flag < 60:
            return None
        self._last_flag = now
        text = (f"Wheels were driven about {expected:.0f} m in the last {STUCK_WINDOW_S:.0f} s but the GPS "
                f"moved only {moved:.1f} m: wheels stuck or slipping, battery too low to drive, or a motor fault.")
        self.flags.append({'t': now, 'text': text})
        print(f"\n  [gps] PROBLEM: {text}", flush=True)
        try:
            import brightly_state
            if brightly_state.STATE:
                brightly_state.STATE.alert(text, 'problem')
        except Exception:
            pass
        return text

    def status(self):
        with self._lock:
            conn = self.connected
            state = 'fix' if conn and self.fix else ('no fix' if conn else 'not connected')
            track = list(self.track)[-600:]
            out = {'state': state, 'port': self.port, 'error': None if conn else self.error,
                   'lat': self.lat if state == 'fix' else None, 'lon': self.lon if state == 'fix' else None,
                   'sats': self.sats if conn else 0, 'hdop': self.hdop if conn else None,
                   'quality': self.quality, 'alt_m': self.alt_m, 'speed_kmh': self.speed_kmh,
                   'course': self.course, 'utc': self.utc, 'good_fix': self.good_fix(),
                   'flags': list(self.flags)[-5:], 'sentences': self.sentences}
        if track:
            la0, lo0 = track[0][1], track[0][2]
            k = math.cos(math.radians(la0))
            out['track_m'] = [[round((lo - lo0) * 111320 * k, 1), round((la - la0) * 110540, 1)]
                              for _, la, lo in track[::max(1, len(track) // 300)]]
        else:
            out['track_m'] = []
        return out


GPS_UNIT = None


def start():
    """Start reading once (shared by the brain and the portal)."""
    global GPS_UNIT
    if GPS_UNIT is None:
        GPS_UNIT = GPS().start()
    return GPS_UNIT


if __name__ == '__main__':
    g = start()
    print(f"reading {g.port} at {g.baud} baud; Ctrl+C to stop")
    try:
        while True:
            time.sleep(2)
            s = g.status()
            print(f"  {s['state']:13} sats={s['sats']} hdop={s['hdop']} lat={s['lat']} lon={s['lon']} "
                  f"{('error: ' + s['error']) if s['error'] else ''}")
    except KeyboardInterrupt:
        pass

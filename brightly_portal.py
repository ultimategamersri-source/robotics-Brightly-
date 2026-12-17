#!/usr/bin/env python3
"""
BRIGHTLY support portal v2: camera, driving, instructions, power + modes, map & guiding (2D/3D),
GPS, editable prompts, memory, logs. Python standard library only; the web page itself is in
~/brightly_static (served from the Pi, works with no internet).

Two ways to run it (use ONE, they can't both own the Arduino):
  Inside the brain (normal):  python3 ~/rover_brain.py --vision --portal
                              shares the brain's Arduino link and voice; you can still type.
  On its own (operator only): python3 ~/brightly_portal.py
                              opens the Arduino and the speaker itself.

Then open  http://<pi-ip>:8000  (find the IP with: hostname -I)
For the operator's microphone open  https://<pi-ip>:8443  instead (browsers only allow the mic
on https; the certificate is self-made, so accept the warning once).
Login: any user name, password = $PORTAL_PASSWORD (a random one is printed if it is not set).

Instruct (main function, needs the brain): the operator types or SAYS an instruction
("go forward", "what do you see", "tell the person help is coming"); it goes to the brain exactly
like a typed command (quick commands, then the LLM). Speech is turned into text on the Pi by
whisper.cpp (brightly_ears.py), so it also works without internet.
"Say this" is still there for speaking an exact sentence through the speaker.

Logs tab: every line the robot printed, everything it heard, said, saw and did, and every
internet drop, saved on the Pi (~/brightly_logs, see brightly_log.py). Open it after reconnecting
to see what happened while you were away; missed events are highlighted.
Offline banner: brightly_net.py notices a lost internet within ~5 s; the page turns red and the
brain answers with the local model straight away.

Tablet ears: put a tablet on the robot and open  https://<pi-ip>:8443/ears  on it, tap Start.
The tablet's own microphone becomes the robot's ears (hands-free, always listening): it hears
"Rover, ..." / "Brightly, ...", the Pi turns it into text and the brain acts on it. It ignores
sound while the robot itself is talking. No ESP32 or USB mic needed.

Safety: driving is "hold to move". The browser repeats the command every 0.2 s while a
button or key is held; if the portal hears nothing for 0.6 s (released, tab closed, Wi-Fi
dropped) it sends S. The Arduino's own 0.8 s watchdog is the second layer.

Camera: rpicam-vid streams MJPEG. While the portal holds the camera, vision_worker.py reads
the latest frame from /dev/shm/brightly_frame.jpg instead of calling rpicam-still.
"""
import base64
import glob
import hmac
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get('PORTAL_PORT', '8000'))
HTTPS_PORT = int(os.environ.get('PORTAL_HTTPS_PORT', '0'))   # off by default (self-made certificate confused the tablet)
CERT_DIR = os.path.expanduser('~/.brightly')
MAX_AUDIO_BYTES = 2_000_000      # about 60 s of 16 kHz mono
# whisper sometimes "hears" these in plain noise; never answer them on their own
PHANTOM_PHRASES = {'', 'you', 'thank you', 'thanks', 'thank you very much', 'thanks for watching', 'bye', 'okay',
                   'the end', 'subtitles by the amaraorg community', 'music', 'applause', 'so'}
CAM_W, CAM_H, CAM_FPS = 640, 480, int(os.environ.get('PORTAL_CAMERA_FPS', '10'))   # 10: less CPU / heat
CAM_QUALITY = int(os.environ.get('PORTAL_JPEG_QUALITY', '70'))
FRAME_FILE = os.environ.get('BRIGHTLY_FRAME', '/dev/shm/brightly_frame.jpg')
SERIAL_PORT = os.environ.get('PORTAL_SERIAL', '/dev/ttyACM0')
BAUD_RATE = 9600
HOLD_TIMEOUT_S = 1.0        # no repeat from the browser for this long -> stop (0.6 stopped on every Wi-Fi hiccup)
REASSERT_S = 1.0            # a held direction is sent again (not just K) at least this often
KEEPALIVE_S = 0.25

ON_MANUAL = None            # fn(why): the brain's life engine pauses when a person drives (set by rover_brain)

PIPER_BIN = os.path.expanduser('~/piper/piper/piper')
PIPER_VOICE = os.path.expanduser('~/piper/piper/en_US-ryan-high.onnx')
CORAL_PYTHON = os.path.expanduser('~/Coral/bin/python3')
VISION_WORKER = os.path.expanduser('~/vision_worker.py')
STATIC_DIR = next((d for d in (os.environ.get('BRIGHTLY_STATIC', ''),
                               os.path.join(os.path.dirname(os.path.abspath(__file__)), 'brightly_static'),
                               os.path.expanduser('~/brightly_static')) if d and os.path.isdir(d)), None)
CONTENT_TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
                 '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml',
                 '.png': 'image/png', '.webp': 'image/webp', '.jpg': 'image/jpeg', '.ico': 'image/x-icon',
                 '.txt': 'text/plain; charset=utf-8'}


def log(msg):
    print(f"  [portal] {msg}", flush=True)


def _state():
    try:
        import brightly_state
        return brightly_state.STATE
    except Exception:
        return None


def _nav():
    try:
        import brightly_nav
        return brightly_nav.NAV
    except Exception:
        return None


def _gps():
    try:
        import brightly_gps
        return brightly_gps.GPS_UNIT
    except Exception:
        return None


def _note_motor(direction, level):
    nav = _nav()
    if nav is not None:
        nav.note_motor(direction, level)


def blog(kind, text):
    """Save to the robot's log (brightly_log.py) without printing."""
    try:
        import brightly_log
        brightly_log.event(kind, text, src='portal')
    except Exception:
        pass


# ───────────────────────── camera ─────────────────────────
class Camera:
    """Runs rpicam-vid ONLY while someone watches (or a look/snapshot needs a frame), at low CPU
    priority, and keeps the newest JPEG frame in memory. Idle camera = more CPU for the voice."""
    IDLE_STOP_S = 15            # stop the camera this long after the last viewer left

    def __init__(self):
        self.clients = 0
        self.want_until = 0.0
        self._wake = threading.Event()
        self.idle = True
        self.frame = None
        self.frame_id = 0
        self.cond = threading.Condition()
        self.error = None
        self.fps = 0.0
        self.file_interval = 0.5        # how often the newest frame is written for the workers (0.1 while watching people)
        self._last_file_write = 0.0
        self._cmd = os.environ.get('PORTAL_CAMERA_CMD', '').split() or [
            'rpicam-vid', '-t', '0', '-n', '--codec', 'mjpeg',
            '--width', str(CAM_W), '--height', str(CAM_H),
            '--framerate', str(CAM_FPS), '--quality', str(CAM_QUALITY), '-o', '-']
        if shutil.which('nice'):
            self._cmd = ['nice', '-n', '10'] + self._cmd    # voice and brain go first

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def wanted(self):
        return self.clients > 0 or time.time() < self.want_until

    def want(self, seconds):
        """Keep the camera on for at least `seconds` (look / snapshot)."""
        self.want_until = max(self.want_until, time.time() + seconds)
        self._wake.set()

    def wait_fresh_frame(self, timeout=5.0):
        """Turn the camera on if needed and wait for a frame newer than now."""
        self.want(timeout + 10)
        with self.cond:
            # running: 2 new frames; just switched on: ~25 frames (1.5 s) so exposure and colour
            # settle (dark first frames made the Coral "see" people that weren't there)
            need = self.frame_id + (2 if self.fps > 0 else 25)
            self.cond.wait_for(lambda: self.frame_id >= need, timeout=timeout)
        return self.frame

    def _cmd_now(self):
        """The camera command; an upside-down camera (Camera check) is turned round by rpicam-vid itself."""
        cmd = list(self._cmd)
        st = _state()
        if any('rpicam' in c for c in cmd) and st is not None and (st.s.get('life') or {}).get('cam_rotate_180'):
            cmd += ['--rotation', '180']
        return cmd

    def restart(self):
        """Start the camera program again (a changed rotation takes effect)."""
        proc = getattr(self, '_proc', None)
        if proc is not None and proc.poll() is None:
            proc.terminate()

    def _stop_when_unwanted(self, proc):
        while proc.poll() is None:
            if not self.wanted():
                proc.terminate()
                return
            time.sleep(1)

    def _run(self):
        while True:
            while not self.wanted():
                self.idle = True
                self._wake.wait(1)
                self._wake.clear()
            self.idle = False
            try:
                proc = subprocess.Popen(self._cmd_now(), stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
                self._proc = proc
            except FileNotFoundError:
                self.error = f"{self._cmd[0]} not found"
                log(f"camera: {self.error}")
                return
            threading.Thread(target=self._drain_stderr, args=(proc,), daemon=True).start()
            threading.Thread(target=self._stop_when_unwanted, args=(proc,), daemon=True).start()
            self._read_frames(proc.stdout)
            proc.wait()
            self.fps = 0.0
            if not self.wanted():
                continue                   # stopped on purpose: nobody is watching
            if not self.error:
                self.error = f"camera stopped (exit {proc.returncode})"
            log(f"camera: {self.error}; retrying in 3 s")
            self.fps = 0.0
            time.sleep(3)

    def _drain_stderr(self, proc):
        for raw in proc.stderr:
            line = raw.decode(errors='replace').strip()
            if re.search(r'error|fail|no cameras|busy', line, re.I):
                self.error = line[:200]

    def _read_frames(self, pipe):
        buf = b''
        t_count, n_count = time.time(), 0
        while True:
            chunk = pipe.read1(65536)
            if not chunk:
                return
            buf += chunk
            while True:
                s = buf.find(b'\xff\xd8')
                if s < 0:
                    buf = buf[-1:]
                    break
                e = buf.find(b'\xff\xd9', s + 2)
                if e < 0:
                    buf = buf[s:]
                    break
                self._new_frame(buf[s:e + 2])
                buf = buf[e + 2:]
                n_count += 1
            if len(buf) > 4_000_000:          # garbage, start over
                buf = b''
            now = time.time()
            if now - t_count >= 2:
                self.fps = n_count / (now - t_count)
                t_count, n_count = now, 0

    def _new_frame(self, jpg):
        with self.cond:
            self.frame = jpg
            self.frame_id += 1
            self.error = None
            self.cond.notify_all()
        now = time.time()
        if now - self._last_file_write >= self.file_interval:
            self._last_file_write = now
            self.save_frame()

    _save_lock = threading.Lock()

    def save_frame(self):
        """Write the newest frame where the workers look for it. Returns the path or None.
        (One writer at a time: the camera thread and a "take a photo" request used to share the
        temporary file, so one of them could fail with "the camera gave no picture".)"""
        frame = self.frame
        if not frame:
            return None
        with self._save_lock:
            try:
                tmp = FRAME_FILE + '.tmp'
                with open(tmp, 'wb') as f:
                    f.write(frame)
                os.replace(tmp, FRAME_FILE)
                return FRAME_FILE
            except OSError:
                return None


# ───────────────────────── drive (dead-man) ─────────────────────────
class Drive:
    """Hold-to-move driving over the Arduino link (firmware/rover_motor)."""

    def __init__(self, send_raw, connected):
        self._send_raw = send_raw          # callable(str) -> None, may raise
        self.connected = connected         # False = simulation: only the map moves
        self.auto = False                  # True = driven by the guide (no browser hold needed)
        self.dir = 'S'
        self.speed = 6
        self.last_cmd = None
        self.last_cmd_at = 0.0
        self.last_hold = 0.0
        self.error = None
        self.dir_t = 0.0                   # when the direction letter itself was last sent
        self.arduino_stop_t = None         # callable -> time the Arduino last stopped by itself (OBSTACLE/BLOCKED/WATCHDOG)
        self.late = 0                      # "still holding" signals that came too late (Wi-Fi / busy Pi)
        self.late_last = None
        self._late_said = 0.0
        self._lock = threading.Lock()
        threading.Thread(target=self._supervise, daemon=True).start()

    def _send(self, s):
        if not self.connected:
            return True                    # simulation
        try:
            self._send_raw(s)
            self.error = None
            return True
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            self.dir = 'S'
            return False

    def command(self, direction, speed=None, auto=False):
        direction = (direction or 'S').upper()[:1]
        if direction not in 'FBLRS':
            return False, 'bad direction'
        st = _state()
        if st is not None and not st.power and direction != 'S':
            return False, 'the robot is switched OFF'
        if not auto:
            nav = _nav()
            if nav is not None and nav.active:
                nav.cancel('operator took over', quiet=True)
            if ON_MANUAL is not None and (direction != 'S' or self.dir != 'S'):
                try:
                    ON_MANUAL('console arrows')
                except Exception:
                    pass
        with self._lock:
            self.auto = auto and direction != 'S'
            self.last_hold = time.time()
            if speed is not None:
                speed = max(1, min(9, int(speed)))
            if direction == 'S':
                changed = self.dir != 'S'
                ok = self._send('S')
                self.dir = 'S'
                _note_motor('S', self.speed)
                if changed:
                    self._note('S')
                return ok, self.error
            out = ''
            if speed is not None and speed != self.speed:
                out += str(speed)
                self.speed = speed
            now = time.time()
            stopped_itself = self.arduino_stop_t is not None and (self.arduino_stop_t() or 0) > self.dir_t
            if direction != self.dir or out:
                out += direction
            elif (stopped_itself and now - self.dir_t >= 0.5) or now - self.dir_t >= REASSERT_S:
                # The Arduino stopped by itself (something close / no signal) but the button is still held:
                # send the direction again, so it goes on as soon as the way is clear (K alone never restarts it).
                out = direction
            else:
                out = 'K'                   # same command held: just keep it alive
            if out != 'K':
                self.dir_t = now
            ok = self._send(out)
            if ok and out != 'K':
                _note_motor(direction, self.speed)
            if ok and direction != self.dir and not auto:
                self._note(f"{direction} speed {self.speed}")
            self.dir = direction if ok else 'S'
            return ok, self.error

    def stop(self, why='stop'):
        with self._lock:
            self._send('S')
            if self.dir != 'S':
                _note_motor('S', self.speed)
                self._note(f"S ({why})")
            self.dir = 'S'
            self.auto = False

    def _note(self, text):
        self.last_cmd = text
        self.last_cmd_at = time.time()
        blog('did', f'portal drive: {text}')

    def _supervise(self):
        while True:
            time.sleep(KEEPALIVE_S)
            if self.dir == 'S':
                continue
            if self.auto:                  # the guide drives: just keep the Arduino awake
                with self._lock:
                    if self.dir != 'S':
                        self._send('K')
                continue
            gap = time.time() - self.last_hold
            if gap > HOLD_TIMEOUT_S:
                self.stop('released / link lost')
                self.late += 1
                self.late_last = time.time()
                if time.time() - self._late_said > 10:
                    self._late_said = time.time()
                    log(f"drive: no 'still holding' signal from the browser for {gap:.1f} s -> stopped for safety "
                        f"({self.late} time(s) so far; it drives on when the next one arrives). Often: weak Wi-Fi / "
                        f"Wi-Fi power saving on the Pi, or the Pi is too busy / hot.")
            else:
                with self._lock:
                    if self.dir != 'S':
                        self._send('K')


# ───────────────────────── standalone voice ─────────────────────────
_say_lock = threading.Lock()


def _speak_blocking(piper_text):
    with _say_lock:
        try:
            rate = 22050
            try:
                with open(PIPER_VOICE + '.json') as f:
                    rate = int(json.load(f)['audio']['sample_rate'])
            except Exception:
                pass
            piper = subprocess.Popen([PIPER_BIN, '--model', PIPER_VOICE, '--output-raw'],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL)
            player = subprocess.Popen(['aplay', '-q', '-r', str(rate), '-f', 'S16_LE', '-c', '1',
                                       '-t', 'raw'], stdin=piper.stdout, stderr=subprocess.DEVNULL)
            piper.stdout.close()            # aplay owns the pipe now
            piper.stdin.write(piper_text.encode())
            piper.stdin.close()
            player.wait(timeout=120)
            piper.wait(timeout=10)
        except Exception as e:
            log(f"voice error: {e}")


# ───────────────────────── telemetry ─────────────────────────
def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ''


TEMP_FILE = os.environ.get('BRIGHTLY_TEMP_FILE', '/sys/class/thermal/thermal_zone0/temp')   # tests: a file
_THROTTLE = {'t': 0.0, 'v': None}


def _throttled():
    """vcgencmd get_throttled, at most every 5 s (it starts a program)."""
    now = time.time()
    if now - _THROTTLE['t'] >= 5:
        _THROTTLE['t'] = now
        try:
            out = subprocess.run(['vcgencmd', 'get_throttled'], capture_output=True, text=True, timeout=2).stdout
            _THROTTLE['v'] = int(out.strip().split('=')[1], 16)
        except Exception:
            _THROTTLE['v'] = None
    return _THROTTLE['v']


# which program uses the processor (and so makes the heat): friendly names for the robot's own parts
_PROGRAMS = [('rover_brain', 'Brightly brain (talk, life, console)'), ('harness.py', 'Brightly brain (talk, life, console)'),
             ('perception_worker', 'Watching people (pictures)'), ('faces_worker', 'Face recognition'),
             ('vision_worker', 'Coral look'), ('rpicam', 'Camera'), ('libcamera', 'Camera'), ('fake_camera', 'Camera'),
             ('llama-server', 'Offline AI (llama)'), ('whisper', 'Speech to text (whisper)'),
             ('piper', 'Natural voice (Piper)'), ('espeak', 'Robot voice (eSpeak)'), ('aplay', 'Speaker'),
             ('chromium', 'Web browser on the Pi'), ('Xorg', 'Desktop screen'), ('labwc', 'Desktop screen'),
             ('wayfire', 'Desktop screen')]
_CPU = {'t': 0.0, 'prev': {}, 'top': [], 'names': {}}
_CPU_LOCK = threading.Lock()


def _program_name(pid, comm):
    name = _CPU['names'].get(pid)
    if name and name[0] == comm:
        return name[1]
    cmd = _read(f'/proc/{pid}/cmdline').replace('\0', ' ')
    friendly = next((n for key, n in _PROGRAMS if key in cmd or key in comm), None)
    if friendly is None:
        friendly = comm if not comm.startswith(('kworker', 'ksoftirq', 'irq/', 'rcu_')) else 'Linux itself'
    _CPU['names'][pid] = (comm, friendly)
    return friendly


def cpu_by_program():
    """[{'name', 'pct'}]: share of the whole Pi (all 4 cores = 100 %) per program since the last call
    (measured over at least 2 s), biggest first. Reads /proc only: cheap."""
    with _CPU_LOCK:
        now = time.time()
        if now - _CPU['t'] < 2:
            return _CPU['top']
        tick, ncpu = os.sysconf('SC_CLK_TCK'), os.cpu_count() or 4
        cur = {}
        for pid in os.listdir('/proc'):
            if not pid.isdigit():
                continue
            st = _read(f'/proc/{pid}/stat')
            r = st.rfind(')')
            if r < 0:
                continue
            f = st[r + 2:].split()
            try:
                cur[pid] = (int(f[11]) + int(f[12]), st[st.index('(') + 1:r])
            except (ValueError, IndexError):
                continue
        dt = now - _CPU['t'] if _CPU['t'] else 0
        if dt > 0:
            groups = {}
            for pid, (ticks, comm) in cur.items():
                old = _CPU['prev'].get(pid)
                if old and old[1] == comm and ticks > old[0]:
                    n = _program_name(pid, comm)
                    groups[n] = groups.get(n, 0) + ticks - old[0]
            top = sorted(((n, 100.0 * d / tick / dt / ncpu) for n, d in groups.items()), key=lambda x: -x[1])
            _CPU['top'] = [{'name': n, 'pct': round(p, 1)} for n, p in top if p >= 0.5][:7]
        _CPU['names'] = {k: v for k, v in _CPU['names'].items() if k in cur}
        _CPU['prev'], _CPU['t'] = cur, now
        return _CPU['top']


class HeatLog:
    """Keeps the Pi's temperature every 15 s for 2 hours (also while nobody has the console open), so the
    Dashboard line and Health can show the last hour, not only the time a page was open."""

    def __init__(self, every=15.0, keep=480):
        self.every, self.keep = every, keep
        self.samples = []                  # [time, °C, load, throttled bits or None]
        self.lock = threading.Lock()

    def start(self):
        threading.Thread(target=self._run, daemon=True, name='heatlog').start()
        return self

    def sample(self):
        temp = _read(TEMP_FILE).strip()
        if not temp.lstrip('-').isdigit():
            return
        try:
            load = round(os.getloadavg()[0], 2)
        except OSError:
            load = None
        with self.lock:
            self.samples.append([round(time.time(), 1), round(int(temp) / 1000, 1), load, _throttled()])
            del self.samples[:-self.keep]

    def _run(self):
        while True:
            try:
                self.sample()
                cpu_by_program()           # keeps the per-program numbers fresh
            except Exception:
                pass
            time.sleep(self.every)

    def summary(self):
        """Last hour: highest °C, minutes at 75 °C or more, minutes the Pi slowed itself down (80 °C)."""
        cut = time.time() - 3600
        with self.lock:
            last = [x for x in self.samples if x[0] >= cut]
        if not last:
            return None
        warm = sum(1 for x in last if x[1] >= 75)
        slow = sum(1 for x in last if (x[3] or 0) & 0xC or x[1] >= 80)    # soft limit / throttling now
        return {'max_c': max(x[1] for x in last), 'warm_min': round(warm * self.every / 60),
                'slowed_min': round(slow * self.every / 60), 'minutes': round((last[-1][0] - last[0][0]) / 60)}

    def history(self, seconds=3600):
        cut = time.time() - seconds
        with self.lock:
            return [x[:2] for x in self.samples if x[0] >= cut]


HEAT = HeatLog()


def pi_telemetry():
    t = {}
    temp = _read(TEMP_FILE).strip()
    t['cpu_temp_c'] = round(int(temp) / 1000, 1) if temp.isdigit() else None
    bits = _throttled()
    if bits is not None:
        t['undervoltage_now'] = bool(bits & 0x1)
        t['undervoltage_since_boot'] = bool(bits & 0x10000)
        t['throttled_now'] = bool(bits & 0x4)
        t['hot_now'] = bool(bits & 0x8)                       # soft temperature limit (the Pi slows down)
        t['hot_since_boot'] = bool(bits & 0x80000) or bool(bits & 0x40000)
        t['throttled_raw'] = hex(bits)
    else:
        t['throttled_raw'] = None
    try:
        t['load_1m'] = round(os.getloadavg()[0], 2)
    except OSError:
        t['load_1m'] = None
    mem = dict(re.findall(r'(\w+):\s+(\d+)', _read('/proc/meminfo')))
    if 'MemTotal' in mem and 'MemAvailable' in mem:
        t['mem_used_pct'] = round(100 - 100 * int(mem['MemAvailable']) / int(mem['MemTotal']))
    up = _read('/proc/uptime').split()
    t['uptime_s'] = int(float(up[0])) if up else None
    # /proc/net/wireless:  wlan0: 0000   54.  -56.  -256 ...
    wifi = None
    for line in _read('/proc/net/wireless').splitlines()[2:]:
        parts = line.split()
        if len(parts) >= 4:
            wifi = {'iface': parts[0].rstrip(':'),
                    'quality': float(parts[2].rstrip('.')),
                    'signal_dbm': float(parts[3].rstrip('.'))}
            break
    t['wifi'] = wifi
    t['cpu_top'] = cpu_by_program()
    t['heat_1h'] = HEAT.summary()
    return t


# ───────────────────────── the portal ─────────────────────────
class Portal:
    def __init__(self, drive, speak, llm=None, mode='standalone', password=None, instruct=None,
                 is_busy=None, preview=None, extra=None):
        self.drive = drive
        self.extra = extra or {}        # brain hooks: session, clear_session, voices, voice_now, link
        self.preview_fn = preview       # brain's build_system_prompt(message) -> full prompt
        self.speak = speak
        self.llm = llm
        self.instruct_fn = instruct     # brain's handle_instruction(text) -> reply, or None
        self.ears = None                # brightly_ears.Ears if the robot's own mic is running
        self._instruct_lock = threading.Lock()
        self._hear_lock = threading.Lock()
        self.is_busy = is_busy or (lambda: False)   # True while the robot is talking
        self.tablet_last = None
        self.tablet_reply = None           # the last answer to the tablet (it polls /api/busy for it)
        self.answering = False
        self.tablet_seen = 0.0           # when the tablet ears page last checked in
        self.tablet_state = None
        self.mode = mode
        self.camera = Camera()
        self.started = time.time()
        self.events = []
        self.last_look = None
        self._look_lock = threading.Lock()
        self.password = password or os.environ.get('PORTAL_PASSWORD') or secrets.token_urlsafe(6)
        self._generated_pw = not (password or os.environ.get('PORTAL_PASSWORD'))

    def event(self, text, kind=None):
        self.events.append({'t': time.time(), 'text': text})
        del self.events[:-30]
        if kind:
            blog(kind, f'[portal] {text}')

    def look(self):
        with self._look_lock:
            self.camera.wait_fresh_frame()
            path = self.camera.save_frame()
            cmd = [CORAL_PYTHON, VISION_WORKER] + (['--image', path] if path else [])
            t0 = time.time()
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                objs = json.loads(r.stdout.strip() or '[]') if r.returncode == 0 else []
                reason = ' '.join(l[7:].strip() for l in r.stderr.splitlines()
                                  if l.startswith('VISION:'))
                if r.returncode != 0 and not reason:
                    reason = (r.stderr.strip().splitlines() or ['vision worker crashed'])[-1][:200]
            except FileNotFoundError:
                objs, reason = [], f"vision not installed ({CORAL_PYTHON} or {VISION_WORKER} missing)"
            except Exception as e:
                objs, reason = [], f"{type(e).__name__}: {e}"
            self.last_look = {'t': time.time(), 'objects': objs, 'note': reason,
                              'took_s': round(time.time() - t0, 1)}
            self.event('look: ' + (', '.join(f"{o['label']} {int(o['score']*100)}%" for o in objs)
                                   or (reason or 'nothing')), 'saw')
            return self.last_look

    def status(self):
        d = self.drive
        llm = None
        if self.llm is not None:
            try:
                llm = self.llm.status()
            except Exception as e:
                llm = str(e)
        if isinstance(llm, list) and self.extra.get('local_llm'):
            loc = self.extra['local_llm']()
            llm = llm + [loc or {'provider': 'local', 'model': 'llama-server (offline)', 'state': 'unused'}]
        link = self.extra.get('link')
        ard = {'connected': d.connected, 'moving': d.dir, 'speed': d.speed, 'last_cmd': d.last_cmd,
               'late_holds': d.late, 'late_last': d.late_last,
               'last_cmd_age_s': round(time.time() - d.last_cmd_at, 1) if d.last_cmd else None,
               'error': d.error}
        if link is not None and hasattr(link, 'status'):
            ls = link.status()
            ard.update({'link_ok': ls['connected'], 'firmware': ls['firmware'], 'distances': ls['distances'],
                        'limits': ls['limits'], 'last_stop': ls['last_stop'], 'replies': ls['replies'],
                        'collision': ls.get('collision'), 'limits_on_arduino': ls.get('limits_on_arduino'),
                        'sets_limits': ls.get('sets_limits', False)})
            if not ls['connected']:
                ard['error'] = ard['error'] or 'USB link lost: waiting for the Arduino to come back'
        return {
            'mode': self.mode,
            'portal_uptime_s': int(time.time() - self.started),
            'arduino': ard,
            'camera': {'ok': self.camera.frame is not None and self.camera.fps > 0,
                       'fps': round(self.camera.fps, 1), 'error': self.camera.error,
                       'idle': self.camera.idle and not self.camera.wanted()},
            'pi': pi_telemetry(),
            'battery': self._battery(),
            'sensors': self._sensors_summary(),
            'llm': llm,
            'vision': self.last_look,
            'events': self.events[-12:],
            'https_port': HTTPS_PORT if getattr(self, 'https_ok', False) else None,
            'instruct': self.instruct_fn is not None,
            'ears': self._ears_status(),
            'tablet_last': self.tablet_last,
            'tablet': {'online': time.time() - getattr(self, 'tablet_seen', 0) < 5,
                       'state': getattr(self, 'tablet_state', None),
                       'seen_s': round(time.time() - self.tablet_seen, 1) if getattr(self, 'tablet_seen', 0) else None},
            'net': self._net_status(),
            'state': self._state_summary(),
            'voice': self.extra['voice_status']() if self.extra.get('voice_status') else None,
            'gps': self._gps_summary(),
            'people': self._people_summary(),
            'scan': self._scan_summary(),
            'help': self.extra['help']() if self.extra.get('help') else None,
            'life': self._life_summary(),
            'oled': self._oled_summary(),
            'chatbot': self._chatbot_summary(),
        }

    @staticmethod
    def _battery():
        try:
            import brightly_sensors
            return brightly_sensors.get().battery_text() or 'not measured (battery divider on A0, sketch v4.2)'
        except Exception:
            return 'not measured'

    @staticmethod
    def _sensors_summary():
        try:
            import brightly_sensors
            s = brightly_sensors.get()
            return {'present': s.present(), 'now': s.row(), 'alerts': list(s.alerts)[-3:]}
        except Exception as e:
            return {'error': str(e)}

    @staticmethod
    def _chatbot_summary():
        try:
            import brightly_chatbot
            c = brightly_chatbot.get().status()
            return {k: c.get(k) for k in ('enabled', 'state', 'detail', 'who', 'latency_s', 'answered')}
        except Exception as e:
            return {'state': 'error', 'detail': str(e)}

    @staticmethod
    def _oled_summary():
        try:
            import brightly_oled
            return brightly_oled.summary()
        except Exception:
            return None

    def _life_summary(self):
        fn = self.extra.get('life')
        if not fn:
            return None
        try:
            lf = fn() or {}
        except Exception as e:
            return {'error': str(e)}
        per = lf.get('perception') or {}
        return {'state': lf.get('state'), 'msg': lf.get('msg'), 'mood': lf.get('mood'), 'moving': lf.get('moving'),
                'auto_move': lf.get('auto_move'), 'enabled': lf.get('enabled'),
                'people': len(per.get('people') or []), 'seeing': per.get('running'), 'error': lf.get('error') or per.get('error'),
                'holding': lf.get('holding'), 'crisis': lf.get('crisis')}

    @staticmethod
    def _people_summary():
        svc = _people()
        if svc is None:
            return None
        names, unknown = svc.in_view(20)
        return {'ready': svc.error is None and svc.proc is not None and svc.proc.poll() is None,
                'error': svc.error, 'known': len(svc.names()), 'in_view': names, 'unknown_in_view': unknown}

    @staticmethod
    def _scan_summary():
        sc = _scanner()
        if sc is None:
            return None
        return {'busy': sc.busy, 'progress': sc.progress, 'rig': sc.rig.describe(),
                'last': (sc.last or {}).get('id')}

    @staticmethod
    def _state_summary():
        st = _state()
        if st is None:
            return None
        return {'power': st.power, 'mode': st.mode, 'voice_engine': st.s.get('voice_engine'),
                'alerts': st.alerts[-5:], 'memory_count': len(st.memory)}

    @staticmethod
    def _gps_summary():
        g = _gps()
        if g is None:
            return None
        s = g.status()
        s.pop('track_m', None)
        return s

    @staticmethod
    def _net_status():
        try:
            import brightly_net
            return brightly_net.MONITOR.status() if brightly_net.MONITOR else None
        except Exception:
            return None

    def _ears_status(self):
        try:
            import brightly_ears
            whisper = brightly_ears.whisper_status()
        except Exception as e:
            whisper = f'brightly_ears.py missing ({e})'
        e = self.ears
        try:
            last_stt = dict(brightly_ears.LAST_STT) or None
        except Exception:
            last_stt = None
        try:
            mics = brightly_ears.capture_cards()
        except Exception:
            mics = []
        try:
            online = brightly_ears.HEAR_STATUS() if brightly_ears.HEAR_STATUS else None
        except Exception:
            online = None
        return {'whisper': whisper, 'last_stt': last_stt, 'online': online,
                'robot_mic': (f"{e.source}" + (f" (error: {e.error})" if e.error else '')) if e else 'off',
                'last_heard': e.last_heard if e else None,
                'mic': e.status() if e is not None and hasattr(e, 'status') else None,
                'mics': mics}

    def instruct(self, text, source='portal'):
        st = _state()
        if st is not None and not st.power and not re.search(r'\b(wake up|turn on|power on|switch on)\b', text, re.I):
            return {'ok': False, 'error': 'the robot is switched OFF (use the power button)'}
        if not self.instruct_fn:
            return {'ok': False, 'error': 'the brain is not running: start the robot with '
                                          '~/start_rover.sh (rover_brain.py --portal)'}
        with self._instruct_lock:
            self.event(f'instruct ({source}): {text}')
            t0 = time.time()
            try:
                try:
                    reply = self.instruct_fn(text, source)      # the brain notes who said it
                except TypeError:
                    reply = self.instruct_fn(text)              # an older brain
            except Exception as e:
                return {'ok': False, 'error': f'{type(e).__name__}: {e}'}
            reply = re.sub(r'\[[^\]]*\]', '', str(reply or '')).strip()
            self.event(f'robot: {reply}')
            return {'ok': True, 'reply': reply, 'took_s': round(time.time() - t0, 1)}

    def hear(self, wav_bytes):
        """Tablet ears: always-on listening. Turns the sound into text, answers at once with what it heard,
        and lets the brain answer in the background (the tablet shows the words ~1 s after you stop talking,
        not after the whole answer). tablet_reply has the answer when it's ready (the tablet polls /api/busy)."""
        st = _state()
        if st is not None and not st.power:
            return {'ok': True, 'ignored': 'robot is switched off'}
        think = self.extra.get('thinking')
        if self.is_busy() or (think and think()):
            return {'ok': True, 'ignored': 'robot was talking or thinking'}
        if not self._hear_lock.acquire(blocking=False):
            return {'ok': True, 'ignored': 'still working on the last sentence'}
        handed_over = False
        try:
            t0 = time.time()
            r = self.listen(wav_bytes, log_event=False)
            if not r.get('ok'):
                return r
            text = r.get('text', '')
            if not text:
                return {'ok': True, 'ignored': 'nothing clear', 'stt_s': r.get('took_s')}
            import brightly_ears
            if brightly_ears.is_phantom(text):      # (any script: Hindi / Tamil were dropped here before)
                return {'ok': True, 'heard': text, 'ignored': 'only noise'}
            found, rest = brightly_ears.split_wake(text)
            st = _state()
            answer_all = st is None or st.s.get('tablet_answer_all', True)
            if found and not rest and not answer_all:
                # only "Rover": the next sentence (within 8 s) is for the robot, no wake word needed
                self._tablet_armed = time.time() + brightly_ears.WAKE_WAIT_S
                self.tablet_last = {'t': time.time(), 'text': text, 'command': None}
                return {'ok': True, 'heard': text, 'ignored': 'only the name: say the question now',
                        'took_s': r.get('took_s')}
            command = (rest or text.strip()) if found else None
            if command is None and (answer_all or time.time() < getattr(self, '_tablet_armed', 0)):
                command = text.strip()              # answer everything mode (or right after "Rover")
            if command is not None:
                self._tablet_armed = 0
            self.tablet_last = {'t': time.time(), 'text': text, 'command': command}
            if command is None:
                blog('heard', f'[tablet] heard (ignored, no wake word): {text}')
                brightly_ears.overheard(text, 'tablet')           # an argument starting? (the brain decides)
                return {'ok': True, 'heard': text, 'ignored': 'no wake word (say "Rover, ...")',
                        'took_s': r.get('took_s')}
            heard_s = round(time.time() - t0, 1)
            self.event(f'tablet heard ({heard_s} s): {text}', 'heard')
            sent_t = time.time()

            def answer():
                try:
                    out = self.instruct(command, 'tablet')
                    self.tablet_reply = {'t': time.time(), 'for_t': sent_t, 'text': out.get('reply', '') if out.get('ok') else '',
                                         'error': None if out.get('ok') else out.get('error'), 'took_s': out.get('took_s')}
                finally:
                    self.answering = False
                    self._hear_lock.release()
            self.answering = True
            handed_over = True
            threading.Thread(target=answer, daemon=True, name='tablet-answer').start()
            return {'ok': True, 'heard': text, 'command': command, 'stt_s': r.get('took_s'), 'heard_s': heard_s,
                    'answering': True, 'for_t': sent_t}
        finally:
            if not handed_over:
                self._hear_lock.release()

    def listen(self, wav_bytes, log_event=True):
        try:
            import brightly_ears
        except ImportError as e:
            return {'ok': False, 'error': f'brightly_ears.py missing: {e}'}
        name = 'brightly_operator.wav' if log_event else 'brightly_tablet.wav'
        path = os.path.join('/dev/shm' if os.path.isdir('/dev/shm') else '/tmp', name)
        with open(path, 'wb') as f:
            f.write(wav_bytes)
        text, took, err = brightly_ears.transcribe(path)
        if err:
            return {'ok': False, 'error': err}
        if log_event:
            self.event(f'heard operator: {text or "(nothing)"}', 'heard')
        return {'ok': True, 'text': text, 'took_s': round(took, 1)}

    def _https_context(self):
        """Self-made certificate in ~/.brightly so the browser allows the microphone."""
        cert, key = os.path.join(CERT_DIR, 'portal_cert.pem'), os.path.join(CERT_DIR, 'portal_key.pem')
        if not (os.path.isfile(cert) and os.path.isfile(key)):
            os.makedirs(CERT_DIR, mode=0o700, exist_ok=True)
            r = subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                                '-days', '3650', '-subj', '/CN=brightly-portal',
                                '-keyout', key, '-out', cert], capture_output=True, timeout=60)
            if r.returncode != 0:
                raise RuntimeError('openssl could not make a certificate')
            os.chmod(key, 0o600)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        return ctx

    def serve_forever(self):
        self.camera.start()
        if not HEAT.samples:
            HEAT.start()
        portal = self

        class Handler(PortalHandler):
            pass
        Handler.portal = portal
        httpd = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
        httpd.daemon_threads = True
        ips = subprocess.run(['hostname', '-I'], capture_output=True, text=True).stdout.split()
        ips = [ip for ip in ips if ':' not in ip and not ip.startswith('172.17.')] or ['<pi-ip>']
        log(f"open {', '.join(f'http://{ip}:{PORT}' for ip in ips)}")
        self.https_ok = False
        if HTTPS_PORT:
            try:
                httpsd = ThreadingHTTPServer(('0.0.0.0', HTTPS_PORT), Handler)
                httpsd.daemon_threads = True
                httpsd.socket = self._https_context().wrap_socket(httpsd.socket, server_side=True)
                threading.Thread(target=httpsd.serve_forever, daemon=True).start()
                self.https_ok = True
                log(f"with microphone: {', '.join(f'https://{ip}:{HTTPS_PORT}' for ip in ips)}"
                    "  (accept the certificate warning once)")
            except Exception as e:
                log(f"https (needed for the mic) not started: {e}")
        if self._generated_pw:
            log(f"password (any user name): {self.password}   "
                f"set PORTAL_PASSWORD in ~/.bashrc to choose your own")
        self.httpd = httpd
        httpd.serve_forever()

    def start_background(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()


class PortalHandler(BaseHTTPRequestHandler):
    portal = None
    server_version = 'Brightly'

    def log_message(self, fmt, *args):     # keep the brain's console clean
        pass

    # --- helpers ---
    def _authorised(self):
        h = self.headers.get('Authorization', '')
        if h.startswith('Basic '):
            try:
                _, _, pw = base64.b64decode(h[6:]).decode().partition(':')
                if hmac.compare_digest(pw, self.portal.password):
                    return True
            except Exception:
                pass
        self.send_response(401)
        self.send_header('WWW-Authenticate', 'Basic realm="Brightly portal"')
        self.send_header('Content-Length', '0')
        self.end_headers()
        return False

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 10_000:
            return None
        try:
            return json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return None

    # --- routes ---
    def do_GET(self):
        if not self._authorised():
            return
        path = self.path.split('?')[0]
        if path in ('/', '/index.html'):
            self._static('index.html')

        elif path == '/ears':
            self._static('ears.html')
        elif path.startswith('/static/'):
            self._static(path[len('/static/'):])
        elif path.startswith('/api/') and path[5:] in API_GET:
            try:
                self._json(API_GET[path[5:]](self.portal, self._query()))
            except Exception as e:
                self._json({'ok': False, 'error': f'{type(e).__name__}: {e}'}, 500)
        elif path.startswith('/people/') or path.startswith('/scans/') or path.startswith('/photos/'):
            self._image(path)
        elif path == '/stream.mjpg':
            self._stream()
        elif path == '/snapshot.jpg':
            f = self.portal.camera.wait_fresh_frame()
            if not f:
                return self._json({'error': 'no camera frame yet'}, 503)
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(f)))
            self.end_headers()
            self.wfile.write(f)
        elif path == '/api/logs':
            from urllib.parse import parse_qs
            q = parse_qs(self.path.partition('?')[2])
            try:
                import brightly_log
            except ImportError as e:
                return self._json({'error': f'brightly_log.py missing: {e}'}, 503)
            day = (q.get('day') or [''])[0]
            day = day if re.fullmatch(r'\d{4}-\d{2}-\d{2}', day or '') else time.strftime('%Y-%m-%d')
            since = int((q.get('since') or ['-1'])[0] or -1)
            self._json({'day': day, 'today': time.strftime('%Y-%m-%d'),
                        'days': brightly_log.days(), 'events': brightly_log.get(day, since)})
        elif path == '/api/busy':
            st = _state()
            think = self.portal.extra.get('thinking')
            q = self._query()
            if q.get('ears'):                    # the tablet page polls this: remember it is there
                self.portal.tablet_seen = time.time()
                self.portal.tablet_state = q.get('state', '')[:20]
            ears_age = time.time() - getattr(self.portal, 'tablet_seen', 0)
            self._json({'busy': bool(self.portal.is_busy()),
                        'thinking': bool(think and think()) or bool(getattr(self.portal, 'answering', False)),
                        'reply': getattr(self.portal, 'tablet_reply', None) if q.get('ears') else None,
                        'ears': self.portal.tablet_state if ears_age < 5 else None,
                        'power': st.power if st else True, 'mode': st.mode if st else 'standby',
                        'listen': st.s.get('tablet_listen', True) if st else True,
                        'answer_all': st.s.get('tablet_answer_all', True) if st else True,
                        'help': (self.portal.extra['help']() or {}).get('state') if self.portal.extra.get('help') else None})
        elif path == '/api/status':
            self._json(self.portal.status())
        elif path == '/api/sensors':             # light and fast: the Drive page asks 4 times a second
            link, d = self.portal.extra.get('link'), self.portal.drive
            ls = link.status() if link is not None and hasattr(link, 'status') else {}
            self._json({'t': time.time(), 'distances': ls.get('distances'), 'limits': ls.get('limits'),
                        'collision': ls.get('collision'), 'limits_on_arduino': ls.get('limits_on_arduino'),
                        'last_stop': ls.get('last_stop'), 'firmware': ls.get('firmware'),
                        'connected': ls.get('connected', d.connected), 'moving': d.dir, 'late': d.late,
                        'dist_age_s': ls.get('dist_age_s')})
        elif path == '/api/heat':
            self._json({'samples': HEAT.history(), 'summary': HEAT.summary(), 'cpu_top': cpu_by_program(),
                        'every_s': HEAT.every})
        else:
            self._json({'error': 'not found'}, 404)

    def do_POST(self):
        if not self._authorised():
            return
        # Browsers can't send this header cross-site without a CORS preflight we never answer,
        # so another web page can't drive the robot with the operator's saved login.
        if self.headers.get('X-Brightly') != '1':
            return self._json({'error': 'missing X-Brightly header'}, 403)
        if self.path.split('?')[0] in ('/api/listen', '/api/hear'):
            n = int(self.headers.get('Content-Length') or 0)
            if not 44 < n <= MAX_AUDIO_BYTES:
                return self._json({'ok': False, 'error': 'audio missing or too long'}, 400)
            audio = self.rfile.read(n)
            if self.path.startswith('/api/hear'):
                return self._json(self.portal.hear(audio))
            return self._json(self.portal.listen(audio))
        data = self._body()
        if data is None:
            return self._json({'error': 'bad JSON'}, 400)
        p = self.portal
        path = self.path.split('?')[0]
        if path == '/api/drive':
            ok, err = p.drive.command(data.get('dir'), data.get('speed'))
            self._json({'ok': ok, 'error': err, 'dir': p.drive.dir}, 200 if ok else 409)
        elif path == '/api/instruct':
            text = str(data.get('text', '')).strip()[:300]
            if not text:
                return self._json({'ok': False, 'error': 'empty'}, 400)
            r = p.instruct(text, data.get('source', 'portal'))
            self._json(r, 200 if r.get('ok') else 409)
        elif path[5:] in API_POST:
            try:
                r = API_POST[path[5:]](p, data)
                self._json(r, 200 if r.get('ok', True) else 409)
            except (ValueError, KeyError, TypeError) as e:
                self._json({'ok': False, 'error': str(e)}, 400)
        elif path == '/api/say':
            text = str(data.get('text', '')).strip()[:300]
            if not text:
                return self._json({'ok': False, 'error': 'empty'}, 400)
            st = _state()
            if st is not None and not st.power:
                return self._json({'ok': False, 'error': 'the robot is switched OFF'}, 409)
            p.speak(text)
            p.event(f'say: {text}', 'said')
            if p.extra.get('note_said'):
                p.extra['note_said'](text)          # noted in the conversation (the AI sees it too)
            self._json({'ok': True})
        elif path == '/api/look':
            self._json(p.look())
        else:
            self._json({'error': 'not found'}, 404)

    def _query(self):
        from urllib.parse import parse_qs
        return {k: v[0] for k, v in parse_qs(self.path.partition('?')[2]).items()}

    def _static(self, rel):
        if STATIC_DIR is None:
            body = (b'<h1>Brightly portal</h1><p>The page files (brightly_static) are missing. '
                    b'Run the install again.</p>')
            self.send_response(500)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        full = os.path.realpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(os.path.realpath(STATIC_DIR) + os.sep) or not os.path.isfile(full):
            return self._json({'error': 'not found'}, 404)
        with open(full, 'rb') as f:
            body = f.read()
        self.send_response(200)
        self.send_header('Content-Type', CONTENT_TYPES.get(os.path.splitext(full)[1], 'application/octet-stream'))
        # page files are never kept by the browser (a tablet kept showing an old console after updates)
        self.send_header('Cache-Control', 'max-age=86400' if '/vendor/' in full else 'no-store, max-age=0')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _image(self, path):
        """Face thumbnails (/people/<id>.jpg) and look-around photos (/scans/<scan id>/<view0.jpg>).
        Only names the robot itself writes are accepted, so no other file can be read."""
        full = None
        parts = path.strip('/').split('/')
        try:
            if parts[0] == 'people' and len(parts) == 2 and parts[1].endswith('.jpg') and _people() is not None:
                full = _people().thumb_path(parts[1][:-4])
            elif parts[0] == 'scans' and len(parts) == 3:
                import brightly_scan
                full = brightly_scan.image_path(parts[1], parts[2])
            elif parts[0] == 'photos' and len(parts) == 2:              # the Gallery (only its own photos)
                import brightly_watch
                full = brightly_watch.get_gallery().path(parts[1])
        except Exception:
            full = None
        if not full:
            return self._json({'error': 'not found'}, 404)
        with open(full, 'rb') as f:
            body = f.read()
        self.send_response(200)
        self.send_header('Content-Type', 'image/jpeg')
        self.send_header('Cache-Control', 'max-age=3600' if parts[0] in ('scans', 'photos') else 'no-cache')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _stream(self):
        cam = self.portal.camera
        cam.clients += 1
        cam._wake.set()
        try:
            self._stream_frames(cam)
        finally:
            cam.clients -= 1
            cam.want(Camera.IDLE_STOP_S)    # keep it warm a little in case they come back

    def _stream_frames(self, cam):
        self.send_response(200)
        self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        last = -1
        try:
            while True:
                with cam.cond:
                    # frame_id starts at 0 with no frame yet, so also wait for a real frame
                    cam.cond.wait_for(lambda: cam.frame is not None and cam.frame_id != last,
                                      timeout=5)
                    if cam.frame is None or cam.frame_id == last:
                        continue
                    frame, last = cam.frame, cam.frame_id
                self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '
                                 + str(len(frame)).encode() + b'\r\n\r\n' + frame + b'\r\n')
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return


# ───────────────────────── APIs: power/modes, prompts, memory, map, guiding, GPS ─────────────────────────
def _need(mod_fn, what):
    obj = mod_fn()
    if obj is None:
        raise ValueError(f'{what} is not running (install brightly_{what}.py)')
    return obj


def _api_state(p, q):
    st = _need(_state, 'state')
    out = st.get()
    out['alerts'] = st.alerts[-10:]
    return out


def _api_state_set(p, d):
    st = _need(_state, 'state')
    # every setting is checked by brightly_state.update (unknown names are ignored);
    # personalities have their own API (/api/prompt)
    changes = {k: v for k, v in d.items() if k != 'personas'}
    applied = st.update(source='portal', **changes)
    if applied:
        blog('system', f'[portal] settings changed: {applied}')
    out = st.get()
    out['ok'] = True
    return out


def _api_prompt_set(p, d):
    st = _need(_state, 'state')
    mode = d.get('mode')
    text = st.reset_persona(mode) if d.get('reset') else st.set_persona(mode, d.get('text', ''))
    blog('system', f'[portal] {mode} personality prompt {"reset" if d.get("reset") else "edited"}')
    return {'ok': True, 'mode': mode, 'text': text}


def _api_prompt_preview(p, q):
    mode = q.get('mode') or None
    if p.preview_fn is None:
        st = _state()
        return {'text': (st.persona(mode) if st else '') +
                        '\n\n(Memory, places and the command rules are added by the brain; start the '
                        'robot with start_rover.sh to see the full prompt.)'}
    return {'text': p.preview_fn(mode)}


def _api_memory(p, q):
    st = _need(_state, 'state')
    return {'items': st.list_memory(), 'last_used': st.last_used}


def _api_session(p, q):
    fn = p.extra.get('session')
    return fn() if fn else {'turns': [], 'note': 'the brain is not running'}


def _api_conversations(p, q):
    import brightly_talks
    days = brightly_talks.days()
    day = q.get('day') or (days[0] if days else time.strftime('%Y-%m-%d'))
    return {'day': day, 'days': days, 'today': time.strftime('%Y-%m-%d'), 'conversations': brightly_talks.load(day)}


def _api_help(p, q):
    fn = p.extra.get('help')
    return fn() if fn else {'open': False, 'note': 'the brain is not running'}


def _api_help_set(p, d):
    fn = p.extra.get('help_action')
    if not fn:
        return {'ok': False, 'error': 'the brain is not running'}
    return fn(str(d.get('action', '')))


def _api_session_set(p, d):
    fn = p.extra.get('clear_session')
    if fn and d.get('action') == 'clear':
        fn('cleared from the portal')
    return {'ok': True}


def _api_voices(p, q):
    voices = p.extra.get('voices')
    now = p.extra.get('voice_now')
    check = p.extra.get('voice_check')
    names = voices() if voices else []
    vdir = os.path.expanduser('~/piper/piper')
    info = {n: (check(os.path.join(vdir, n))[1] if check else '') for n in names}
    status = p.extra.get('voice_status')
    return {'voices': names, 'problems': {n: w for n, w in info.items() if w},
            'current': now() if now else None, 'status': status() if status else None}


def _api_voice_test(p, d):
    fn = p.extra.get('voice_test')
    if not fn:
        return {'ok': False, 'error': 'the brain is not running'}
    return fn()


def _api_profile(p, q):
    st, nav = _state(), _nav()
    heard = 0
    try:
        import brightly_log
        heard = sum(1 for e in brightly_log.get(None, -1, 20000) if e['kind'] == 'heard')
    except Exception:
        pass
    persona = st.persona() if st else ''
    first = re.split(r'(?<=[.!?])\s', persona.strip(), 1)[0] if persona else ''
    first = re.sub(r'^You are\b', 'I am', first)
    first = re.sub(r'\byou\b', 'I', re.sub(r'\byour\b', 'my', first))
    svc, sc = _people(), _scanner()
    vs = p.extra['voice_status']() if p.extra.get('voice_status') else {}
    up = _read('/proc/uptime').split()
    return {'name': 'Brightly', 'model': 'ROVER-1 · Raspberry Pi 4 + Arduino Mega',
            'mode': st.mode if st else 'standby', 'power': st.power if st else True,
            'about': first, 'facts': sum(1 for m in (st.memory if st else []) if m.get('enabled', True)),
            'places': len(nav.places()) if nav else 0, 'heard_today': heard,
            'voice': ('robot voice' if vs.get('engine') == 'espeak' or vs.get('mode') in ('robot-fallback', 'broken')
                      else 'natural voice') if vs else 'unknown',
            'people': len(svc.names()) if svc else 0, 'faces': bool(svc and svc.error is None and svc._started),
            'servos': sc.rig.describe() if sc else None,
            'uptime_s': int(float(up[0])) if up else None}


CHECKS_PATH = os.path.join(os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data')), 'checks.json')


def _api_checks(p, q):
    try:
        with open(CHECKS_PATH) as f:
            return {'results': json.load(f)}
    except (OSError, ValueError):
        return {'results': {}}


def _api_checks_set(p, d):
    res = _api_checks(p, {})['results']
    cid = str(d.get('id', ''))[:40]
    if not cid:
        raise ValueError('missing id')
    if d.get('status') in ('pass', 'fail', 'skip'):
        res[cid] = {'status': d['status'], 'note': str(d.get('note', ''))[:300], 't': round(time.time())}
    else:
        res.pop(cid, None)
    os.makedirs(os.path.dirname(CHECKS_PATH), exist_ok=True)
    tmp = CHECKS_PATH + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(res, f, indent=1)
    os.replace(tmp, CHECKS_PATH)
    return {'ok': True, 'results': res}


DOCS_DIRS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), 'docs'),
             os.path.expanduser('~/robotics-Brightly-/docs')]


def _api_doc(p, q):
    name = os.path.basename(q.get('name', ''))
    if not re.fullmatch(r'[A-Za-z0-9_-]+\.md', name):
        raise ValueError('bad document name')
    for d in DOCS_DIRS:
        path = os.path.join(d, name)
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as f:
                return {'name': name, 'text': f.read()}
    return {'name': name, 'text': f'# {name}\n\nNot found on the robot. Run the install again (it copies the guides).'}


def _api_memory_set(p, d):
    st = _need(_state, 'state')
    act = d.get('action')
    if act == 'add':
        item = st.add_memory(d.get('text', ''), d.get('category', 'info'), d.get('modes', 'both'), 'portal')
        blog('system', f'[portal] memory added: {item["text"]}')
    elif act == 'update':
        item = st.update_memory(d['id'], **{k: d[k] for k in ('text', 'category', 'modes', 'enabled', 'pinned') if k in d})
    elif act == 'delete':
        st.delete_memory(d['id'])
        blog('system', '[portal] memory deleted')
    elif act == 'examples':
        n = st.load_examples()
        blog('system', f'[portal] {n} example memories added (switched off)')
    elif act == 'import':
        items = d.get('items') or []
        if d.get('replace'):
            st.replace_memory(items)
        else:
            for it in items:
                if isinstance(it, dict) and str(it.get('text', '')).strip():
                    st.add_memory(it['text'], it.get('category', 'info'), it.get('modes', 'both'), 'import',
                                  it.get('enabled', True) is not False)
        blog('system', f'[portal] memory imported ({len(items)} items)')
    else:
        raise ValueError('action must be add, update, delete or import')
    return {'ok': True, 'items': st.list_memory()}


def _api_map(p, q):
    return _need(_nav, 'nav').map


def _api_map_set(p, d):
    nav = _need(_nav, 'nav')
    if nav.active:
        raise ValueError('stop the guiding before changing the map')
    m = nav.reset_map() if d.get('reset') else nav.save_map(d.get('map') or {})
    blog('system', f'[portal] map {"reset to the demo" if d.get("reset") else "saved"}: {m["name"]}')
    return {'ok': True, 'map': m}


def _api_nav(p, q):
    nav = _need(_nav, 'nav')
    out = nav.status()
    g = _gps()
    out['gps'] = g.status() if g is not None else None
    return out


def _api_nav_set(p, d):
    nav = _need(_nav, 'nav')
    act = d.get('action')
    st = _state()
    if act in ('go', 'calibrate_run') and st is not None and not st.power:
        return {'ok': False, 'error': 'the robot is switched OFF'}
    if act == 'go':
        ok, msg, place = nav.go(d.get('place', ''))
        if ok:
            p.speak(msg)
        blog('did', f'[portal] guide to {d.get("place")}: {msg}')
        return {'ok': ok, 'message': msg}
    if act == 'stop':
        nav.cancel('stopped from the portal', quiet=True)
        p.drive.stop('guide stopped')
        return {'ok': True}
    if act == 'pose':
        nav.tracker.set_pose(d['x'], d['y'], d.get('heading'))
        blog('system', f'[portal] robot position set on the map: {d["x"]:.1f}, {d["y"]:.1f}')
        return {'ok': True, 'pose': nav.tracker.pose()}
    if act == 'home':
        h = nav.map['home']
        nav.tracker.set_pose(h['x'], h['y'], h.get('heading', 0))
        return {'ok': True, 'pose': nav.tracker.pose()}
    if act == 'set_home':
        pose = nav.tracker.pose()
        m = dict(nav.map)
        m['home'] = {'x': pose['x'], 'y': pose['y'], 'heading': pose['heading']}
        nav.save_map(m)
        return {'ok': True}
    if act == 'calibrate_run':
        ok, msg = nav.calibrate_run(d.get('kind', 'forward'), d.get('seconds', 2))
        return {'ok': ok, 'message': msg}
    if act == 'calibrate_set':
        cal = nav.set_calibration(d.get('kind'), d.get('value'), d.get('seconds'))
        blog('system', f'[portal] calibration: {cal}')
        return {'ok': True, 'calibration': cal}
    raise ValueError('unknown nav action')


def _api_gps(p, q):
    g = _gps()
    return g.status() if g is not None else {'state': 'not running'}


# ───────────────────────── people (faces) and the look-around scan ─────────────────────────
def _people():
    try:
        import brightly_people
        return brightly_people.SERVICE
    except Exception:
        return None


def _scanner():
    try:
        import brightly_scan
        return brightly_scan.SCANNER
    except Exception:
        return None


def _api_people(p, q):
    svc = _people()
    if svc is None:
        return {'status': {'ready': False, 'error': 'face recognition is not running (start the robot with start_rover.sh)'},
                'people': [], 'in_view': []}
    names, unknown = svc.in_view(20)
    st = svc.status() if svc._started else {'ready': False, 'error': svc.error or 'starting',
                                            'people': len(svc.list())}
    return {'status': st, 'people': svc.list(), 'in_view': names, 'unknown_in_view': unknown,
            'last': svc.last}


def _api_people_set(p, d):
    svc = _people()
    if svc is None:
        return {'ok': False, 'error': 'face recognition is not running'}
    act = d.get('action')
    if act in ('enroll', 'add_sample'):
        if act == 'enroll' and not d.get('consent'):
            return {'ok': False, 'error': 'tick the box to confirm the person agreed to be remembered'}
        name = d.get('name') if act == 'enroll' else next((x['name'] for x in svc.list() if x['id'] == d.get('id')), None)
        if not name:
            raise ValueError('a name is needed')
        if svc.capture is None:
            svc.capture = lambda: p.camera.save_frame() if p.camera.wait_fresh_frame() is not None else None
        try:
            r = svc.enroll(name, source='portal', shots=3)
        except RuntimeError as e:
            return {'ok': False, 'error': str(e)}
        blog('saw', f"[people] {'added' if act == 'enroll' else 'more photos of'} {r['name']} ({r['samples']} samples)")
        return {'ok': True, 'person': r, 'people': svc.list()}
    if act == 'rename':
        name = svc.rename(str(d.get('id', '')), d.get('name', ''))
        return {'ok': True, 'name': name, 'people': svc.list()}
    if act == 'delete':
        name = svc.forget(str(d.get('id', '')))
        if not name:
            raise KeyError('no such person')
        blog('system', f'[portal] forgot the face of {name}')
        return {'ok': True, 'people': svc.list()}
    if act == 'identify':
        if svc.capture is None:
            svc.capture = lambda: p.camera.save_frame() if p.camera.wait_fresh_frame() is not None else None
        try:
            faces = svc.identify()
        except RuntimeError as e:
            return {'ok': False, 'error': str(e)}
        return {'ok': True, 'faces': faces}
    raise ValueError('action must be enroll, add_sample, rename, delete or identify')


def _api_life(p, q):
    fn = p.extra.get('life')
    if not fn:
        return {'running': False, 'error': 'the life engine runs with the brain: start the robot with start_rover.sh'}
    out = fn() or {}
    out['running'] = True
    st = _state()
    if st is not None:
        out['settings'] = st.s.get('life', {})
    return out


def _api_life_set(p, d):
    fn = p.extra.get('life_action')
    if not fn:
        return {'ok': False, 'error': 'the life engine runs with the brain'}
    ok, msg = fn(str(d.get('action', '')), d)
    blog('did', f"[life] console: {d.get('action')}: {msg}")
    return {'ok': ok, 'message' if ok else 'error': msg}


def _api_scan(p, q):
    import brightly_scan
    sc = _scanner()
    if q.get('id'):
        r = brightly_scan.load_report(q['id'])
        if r is None:
            raise KeyError('no such scan')
        return r
    past = []
    for sid in brightly_scan.list_scans():
        r = brightly_scan.load_report(sid)
        if r:
            past.append({'id': sid, 't': r.get('t'), 'summary': r.get('summary'), 'views': len(r.get('views', [])),
                         'ai': bool(r.get('ai'))})
    if sc is None:
        rig = brightly_scan.MegaRig() if brightly_scan.settings().get('driver') != 'pi' else brightly_scan.ServoRig()
        return {'busy': False, 'progress': '', 'rig': rig.status(), 'camera': False, 'running': False,
                'last': past and brightly_scan.load_report(past[0]['id']), 'scans': past}
    out = sc.status()
    out.update(running=True, scans=past)
    return out


def _api_scan_set(p, d):
    sc = _scanner()
    if sc is None:
        return {'ok': False, 'error': 'the look-around scan runs with the brain: start the robot with start_rover.sh'}
    st = _state()
    act = d.get('action')
    if act == 'run':
        if st is not None and not st.power:
            return {'ok': False, 'error': 'the robot is switched OFF'}
        ok, msg = sc.start(source='portal')
        if ok:
            p.speak(msg)
            blog('did', '[scan] look-around started from the portal')
        return {'ok': ok, 'message': msg}
    if act == 'test':
        if sc.busy:
            return {'ok': False, 'error': 'a look-around is running: wait for it to finish'}
        if d.get('test') == 'camera_check':
            rot = sc.rotate_camera
            sc.rotate_camera = p.camera.restart if any('rpicam' in c for c in p.camera._cmd) else None
            try:
                ok, msg = sc.camera_check()
            finally:
                sc.rotate_camera = rot
        else:
            ok, msg = sc.rig.test(str(d.get('test', '')))
        blog('did', f"[scan] servo test {d.get('test')}: {msg}")
        return {'ok': ok, 'message' if ok else 'error': msg, 'rig': sc.rig.status()}
    raise ValueError('action must be run or test')


def _api_chatbot(p, q):
    """The school chatbot service: on/off, address, who it answers, and how it is doing."""
    import brightly_chatbot
    return brightly_chatbot.get().status()


def _api_chatbot_set(p, d):
    import brightly_chatbot
    bot = brightly_chatbot.get()
    act = d.get('action')
    if act == 'test':
        r = bot.test()
        blog('llm', f"[portal] chatbot test: {'OK' if r['ok'] else 'FAILED'} ({r['detail']})")
        r['status'] = bot.status()
        return r
    if act == 'new_session':
        bot.new_session()
        return {'ok': True, 'message': 'The chatbot starts fresh conversations now.', 'status': bot.status()}
    raise ValueError('action must be test or new_session')


def _api_crisis(p, q):
    fn = p.extra.get('crisis')
    if not fn:
        return {'running': False, 'error': 'crisis help runs with the brain and the life engine'}
    out = fn() or {}
    out['running'] = True
    st = _state()
    if st is not None:
        out['settings'] = st.s.get('crisis', {})
    return out


def _api_crisis_set(p, d):
    fn = p.extra.get('life_action')
    if not fn:
        return {'ok': False, 'error': 'crisis help runs with the brain and the life engine'}
    if d.get('action') != 'decide':
        raise ValueError('action must be decide')
    ok, msg = fn('crisis_decide', d)
    blog('did', f"[crisis] console: {d.get('decision')}: {msg}")
    return {'ok': ok, 'message' if ok else 'error': msg}


def _api_data(p, q):
    """The Data tab: the new sensors (sketch v4.2). range = seconds of history (600 = 10 min ... 86400 = 24 h)."""
    import brightly_sensors
    try:
        rng = int(q.get('range') or 600)
    except ValueError:
        rng = 600
    rng = max(60, min(86400, rng))
    out = brightly_sensors.get().status(rng)
    link = p.extra.get('link')
    out['firmware'] = getattr(link, 'firmware', None) if link is not None else None
    out['running'] = link is not None
    return out


def _api_room(p, q):
    """Dashboard 'The room now': who is here, groups, waiting, the mood, today (brightly_social)."""
    import brightly_social
    so = brightly_social.get()
    out = so.status()
    out['running'] = so._thread is not None
    return out


def _api_language(p, q):
    """Languages: what it hears, how it answers, which natural voices are installed, what to download."""
    import brightly_lang
    out = brightly_lang.status()
    try:
        import brightly_ears
        hear = brightly_ears.language_setting()
        model, lang, note = brightly_ears.model_for(hear) if brightly_ears.WHISPER_MODEL else (None, None, None)
        out['ears'] = {'status': brightly_ears.whisper_status(), 'model': os.path.basename(model) if model else None,
                       'multi_model': os.path.basename(brightly_ears.WHISPER_MODEL_MULTI or '') or None,
                       'lang': lang, 'note': note, 'last': {k: brightly_ears.LAST_STT.get(k)
                                                           for k in ('lang', 'lang_p', 'lang_sure', 'text', 't', 'model', 'took_s', 'backup', 'engine')}}
    except Exception as e:
        out['ears'] = {'status': f'ears not available: {e}'}
    return out


def _api_gallery(p, q):
    fn = p.extra.get('gallery')
    if fn:
        return fn()
    import brightly_watch                      # portal without the brain: the photos only
    return {'photos': brightly_watch.get_gallery().list(), 'watch': {'rules': [], 'log': [], 'off': True}}


def _api_gallery_set(p, d):
    action = str(d.get('action', ''))
    if action in ('delete', 'caption'):
        import brightly_watch
        g = brightly_watch.get_gallery()
        if action == 'delete':
            ok = g.delete(str(d.get('id', '')))
            if ok:
                blog('did', f"[portal] photo deleted: {d.get('id')}")
            return {'ok': ok, 'message' if ok else 'error': 'Deleted' if ok else 'no such photo'}
        e = g.caption(str(d.get('id', '')), d.get('caption', ''))
        return {'ok': bool(e), 'photo': e} if e else {'ok': False, 'error': 'no such photo'}
    fn = p.extra.get('gallery_action')
    if not fn:
        return {'ok': False, 'error': 'photos and watching run with the brain: start the robot with start_rover.sh'}
    ok, msg = fn(action, d)
    blog('did', f"[gallery] console: {action}: {msg}")
    return {'ok': ok, 'message' if ok else 'error': msg}


API_GET = {'state': _api_state, 'prompt_preview': _api_prompt_preview, 'memory': _api_memory,
           'map': _api_map, 'nav': _api_nav, 'gps': _api_gps, 'session': _api_session,
           'voices': _api_voices, 'checks': _api_checks, 'doc': _api_doc, 'profile': _api_profile,
           'people': _api_people, 'scan': _api_scan, 'conversations': _api_conversations, 'help': _api_help,
           'life': _api_life, 'chatbot': _api_chatbot, 'crisis': _api_crisis, 'language': _api_language,
           'data': _api_data, 'room': _api_room, 'gallery': _api_gallery}
def _api_llm_set(p, d):
    """Test the AI now: a tiny question to each cloud AI (Gemini, NVIDIA) and a check of the offline one."""
    if d.get('action') != 'test':
        raise ValueError('unknown action')
    out = []
    if p.llm is not None and hasattr(p.llm, 'probe'):
        out += p.llm.probe(force=True)
    url = p.extra.get('llm_url')
    if url:
        import urllib.request
        base = url.split('/completion')[0]
        t0 = time.time()
        try:
            with urllib.request.urlopen(base + '/health', timeout=3) as r:
                ok = r.status == 200
            out.append({'provider': 'local', 'ok': ok, 'latency_s': round(time.time() - t0, 1),
                        'detail': None if ok else f'answered {r.status}'})
        except Exception as e:
            out.append({'provider': 'local', 'ok': False, 'latency_s': round(time.time() - t0, 1),
                        'detail': 'offline brain not running (llama-server, port 8080)'})
    blog('llm', '[portal] AI test: ' + ', '.join(f"{r['provider']} {'OK' if r['ok'] else 'FAILED (' + str(r['detail']) + ')'}" for r in out))
    return {'ok': True, 'results': out}


def _api_arduino_set(p, d):
    """Drive > What the Arduino says > Test the obstacle sensors: sketch v4.3's V command (each sensor pinged
    5 times on its own, raw centimetres). The wheels stop for it."""
    if d.get('action') != 'sensor_test':
        raise ValueError('action must be sensor_test')
    link = p.extra.get('link')
    if link is None or not getattr(link, 'connected', False):
        return {'ok': False, 'error': 'the Arduino is not connected'}
    t0 = time.time()
    if not link.send_cmd('V'):
        return {'ok': False, 'error': 'could not send to the Arduino'}
    raw = []
    while time.time() - t0 < 5:
        raw = [l for t, l in list(link.lines) if t >= t0 and l.startswith('RAW ')]
        if any(l == 'RAW done' for l in raw):
            break
        time.sleep(0.1)
    rows = [l[4:] for l in raw if l != 'RAW done']
    if not rows:
        return {'ok': False, 'error': 'no answer: the sensor test needs sketch v4.3 (STARTUP_PROCEDURE §3)'}
    blog('did', '[portal] obstacle sensor test: ' + ' | '.join(rows))
    return {'ok': True, 'rows': rows}


API_POST = {'state': _api_state_set, 'prompt': _api_prompt_set, 'memory': _api_memory_set,
            'map': _api_map_set, 'nav': _api_nav_set, 'session': _api_session_set, 'checks': _api_checks_set,
            'voice_test': _api_voice_test, 'people': _api_people_set, 'scan': _api_scan_set, 'help': _api_help_set,
            'life': _api_life_set, 'llm': _api_llm_set, 'chatbot': _api_chatbot_set, 'crisis': _api_crisis_set,
            'arduino': _api_arduino_set, 'gallery': _api_gallery_set}


# ───────────────────────── entry points ─────────────────────────
def start_embedded(ser, ser_lock, speak_fn, llm=None, instruct=None, is_busy=None, preview=None, extra=None):
    """Called by rover_brain.py --portal. Shares the brain's serial link and voice.
    instruct: the brain's handle_instruction(text) -> reply (enables the Instruct box and mic)."""
    def send_raw(s):
        with ser_lock:
            ser.write(s.encode())
    drive = Drive(send_raw, connected=ser is not None)
    if ser is not None and hasattr(ser, 'self_stop_t'):
        drive.arduino_stop_t = lambda: ser.self_stop_t
    portal = Portal(drive, speak_fn, llm=llm, mode='brain + portal', instruct=instruct,
                    is_busy=is_busy, preview=preview, extra=extra)
    portal.start_background()
    return portal


def _open_serial():
    import serial
    ports = [SERIAL_PORT] + [p for p in sorted(glob.glob('/dev/ttyACM*') + glob.glob('/dev/ttyUSB*'))
                             if p != SERIAL_PORT]
    for port in ports:
        try:
            ser = serial.Serial(port, BAUD_RATE, timeout=1)
            time.sleep(2)                 # the Uno resets when the port opens
            ser.reset_input_buffer()
            log(f"Arduino connected on {port}")
            return ser
        except Exception:
            continue
    log("Arduino not found: driving disabled (camera and voice still work)")
    return None


def main():
    try:
        import brightly_log
        brightly_log.install('portal')
    except Exception as e:
        log(f"logs not saved: {e}")
    try:
        import brightly_net
        brightly_net.start()
    except Exception as e:
        log(f"internet watch off: {e}")
    for mod, fn in (('brightly_state', 'get_state'), ('brightly_nav', 'get_nav'), ('brightly_gps', 'start')):
        try:
            getattr(__import__(mod), fn)()
        except Exception as e:
            log(f"{mod} off: {e}")
    ser = _open_serial()
    lock = threading.Lock()

    def send_raw(s):
        with lock:
            ser.write(s.encode())
    drive = Drive(send_raw, connected=ser is not None)
    nav = _nav()
    if nav is not None:
        nav.set_driver(lambda d, lvl: drive.command(d, lvl, auto=True))
    portal = Portal(drive, _speak_standalone, mode='operator (portal only)')
    try:
        portal.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        drive.stop('portal shut down')
        print("\nPortal stopped, motors stopped.")


def _speak_standalone(text):
    piper_text = re.sub(r'(?<=[.!?])\s+', '\n', text.strip()) + '\n'
    threading.Thread(target=_speak_blocking, args=(piper_text,), daemon=True).start()


if __name__ == '__main__':
    main()

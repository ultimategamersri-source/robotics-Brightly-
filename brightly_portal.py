#!/usr/bin/env python3
"""
BRIGHTLY support portal (phase 4): live camera, drive buttons, "say this", telemetry.
Python standard library only. Runs on the Pi, opened from a browser on the same network.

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
HTTPS_PORT = int(os.environ.get('PORTAL_HTTPS_PORT', '8443'))   # 0 = no https
CERT_DIR = os.path.expanduser('~/.brightly')
MAX_AUDIO_BYTES = 2_000_000      # about 60 s of 16 kHz mono
CAM_W, CAM_H, CAM_FPS = 640, 480, 15
CAM_QUALITY = int(os.environ.get('PORTAL_JPEG_QUALITY', '70'))
FRAME_FILE = os.environ.get('BRIGHTLY_FRAME', '/dev/shm/brightly_frame.jpg')
SERIAL_PORT = os.environ.get('PORTAL_SERIAL', '/dev/ttyACM0')
BAUD_RATE = 9600
HOLD_TIMEOUT_S = 0.6        # no repeat from the browser for this long -> stop
KEEPALIVE_S = 0.25

PIPER_BIN = os.path.expanduser('~/piper/piper/piper')
PIPER_VOICE = os.path.expanduser('~/piper/piper/en_US-ryan-high.onnx')
CORAL_PYTHON = os.path.expanduser('~/Coral/bin/python3')
VISION_WORKER = os.path.expanduser('~/vision_worker.py')


def log(msg):
    print(f"  [portal] {msg}", flush=True)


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

    def wait_fresh_frame(self, timeout=4.0):
        """Turn the camera on if needed and wait for a frame newer than now."""
        self.want(timeout + 10)
        with self.cond:
            # running: 2 new frames; just switched on: 6 frames so the exposure has settled
            need = self.frame_id + (2 if self.fps > 0 else 6)
            self.cond.wait_for(lambda: self.frame_id >= need, timeout=timeout)
        return self.frame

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
                proc = subprocess.Popen(self._cmd, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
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
        if now - self._last_file_write > 0.5:
            self._last_file_write = now
            self.save_frame()

    def save_frame(self):
        """Write the newest frame where vision_worker.py looks for it. Returns the path or None."""
        frame = self.frame
        if not frame:
            return None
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
        self.connected = connected
        self.dir = 'S'
        self.speed = 6
        self.last_cmd = None
        self.last_cmd_at = 0.0
        self.last_hold = 0.0
        self.error = None
        self._lock = threading.Lock()
        threading.Thread(target=self._supervise, daemon=True).start()

    def _send(self, s):
        try:
            self._send_raw(s)
            self.error = None
            return True
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            self.dir = 'S'
            return False

    def command(self, direction, speed=None):
        direction = (direction or 'S').upper()[:1]
        if direction not in 'FBLRS':
            return False, 'bad direction'
        if not self.connected:
            return False, 'Arduino not connected'
        with self._lock:
            self.last_hold = time.time()
            if speed is not None:
                speed = max(1, min(9, int(speed)))
            if direction == 'S':
                changed = self.dir != 'S'
                ok = self._send('S')
                self.dir = 'S'
                if changed:
                    self._note('S')
                return ok, self.error
            out = ''
            if speed is not None and speed != self.speed:
                out += str(speed)
                self.speed = speed
            if direction != self.dir or out:
                out += direction
            else:
                out = 'K'                   # same command held: just keep it alive
            ok = self._send(out)
            if ok and direction != self.dir:
                self._note(f"{direction} speed {self.speed}")
            self.dir = direction if ok else 'S'
            return ok, self.error

    def stop(self, why='stop'):
        with self._lock:
            if self.connected:
                self._send('S')
            if self.dir != 'S':
                self._note(f"S ({why})")
            self.dir = 'S'

    def _note(self, text):
        self.last_cmd = text
        self.last_cmd_at = time.time()
        blog('did', f'portal drive: {text}')

    def _supervise(self):
        while True:
            time.sleep(KEEPALIVE_S)
            if self.dir == 'S':
                continue
            if time.time() - self.last_hold > HOLD_TIMEOUT_S:
                self.stop('released / link lost')
                log("drive: no hold signal from the browser -> stopped")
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


def pi_telemetry():
    t = {}
    temp = _read('/sys/class/thermal/thermal_zone0/temp').strip()
    t['cpu_temp_c'] = round(int(temp) / 1000, 1) if temp.isdigit() else None
    try:
        out = subprocess.run(['vcgencmd', 'get_throttled'], capture_output=True, text=True,
                             timeout=2).stdout
        bits = int(out.strip().split('=')[1], 16)
        t['undervoltage_now'] = bool(bits & 0x1)
        t['undervoltage_since_boot'] = bool(bits & 0x10000)
        t['throttled_now'] = bool(bits & 0x4)
        t['throttled_raw'] = out.strip().split('=')[1]
    except Exception:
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
    return t


# ───────────────────────── the portal ─────────────────────────
class Portal:
    def __init__(self, drive, speak, llm=None, mode='standalone', password=None, instruct=None,
                 is_busy=None):
        self.drive = drive
        self.speak = speak
        self.llm = llm
        self.instruct_fn = instruct     # brain's handle_instruction(text) -> reply, or None
        self.ears = None                # brightly_ears.Ears if the robot's own mic is running
        self._instruct_lock = threading.Lock()
        self._hear_lock = threading.Lock()
        self.is_busy = is_busy or (lambda: False)   # True while the robot is talking
        self.tablet_last = None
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
        return {
            'mode': self.mode,
            'portal_uptime_s': int(time.time() - self.started),
            'arduino': {'connected': d.connected, 'moving': d.dir, 'speed': d.speed,
                        'last_cmd': d.last_cmd,
                        'last_cmd_age_s': round(time.time() - d.last_cmd_at, 1) if d.last_cmd else None,
                        'error': d.error},
            'camera': {'ok': self.camera.frame is not None and self.camera.fps > 0,
                       'fps': round(self.camera.fps, 1), 'error': self.camera.error,
                       'idle': self.camera.idle and not self.camera.wanted()},
            'pi': pi_telemetry(),
            'battery': 'not measured yet (no voltage sensor)',
            'llm': llm,
            'vision': self.last_look,
            'events': self.events[-12:],
            'https_port': HTTPS_PORT if getattr(self, 'https_ok', False) else None,
            'instruct': self.instruct_fn is not None,
            'ears': self._ears_status(),
            'tablet_last': self.tablet_last,
            'net': self._net_status(),
        }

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
        return {'whisper': whisper,
                'robot_mic': (f"{e.source}" + (f" (error: {e.error})" if e.error else '')) if e else 'off',
                'last_heard': e.last_heard if e else None}

    def instruct(self, text, source='portal'):
        if not self.instruct_fn:
            return {'ok': False, 'error': 'the brain is not running: start the robot with '
                                          '~/start_rover.sh (rover_brain.py --portal)'}
        with self._instruct_lock:
            self.event(f'instruct ({source}): {text}')
            t0 = time.time()
            try:
                reply = self.instruct_fn(text)
            except Exception as e:
                return {'ok': False, 'error': f'{type(e).__name__}: {e}'}
            reply = re.sub(r'\[[^\]]*\]', '', str(reply or '')).strip()
            self.event(f'robot: {reply}')
            return {'ok': True, 'reply': reply, 'took_s': round(time.time() - t0, 1)}

    def hear(self, wav_bytes):
        """Tablet ears: always-on listening. Only obeys sentences with the wake word."""
        if self.is_busy():
            return {'ok': True, 'ignored': 'robot was talking'}
        if not self._hear_lock.acquire(blocking=False):
            return {'ok': True, 'ignored': 'still working on the last sentence'}
        try:
            r = self.listen(wav_bytes, log_event=False)
            if not r.get('ok'):
                return r
            text = r.get('text', '')
            if not text:
                return {'ok': True, 'ignored': 'nothing clear'}
            import brightly_ears
            command = brightly_ears.strip_wake_word(text)
            self.tablet_last = {'t': time.time(), 'text': text, 'command': command}
            if command is None:
                blog('heard', f'[tablet] heard (ignored, no wake word): {text}')
                return {'ok': True, 'heard': text, 'ignored': 'no wake word (say "Rover, ...")',
                        'took_s': r.get('took_s')}
            self.event(f'tablet heard: {text}', 'heard')
            out = self.instruct(command, 'tablet')
            out.update({'heard': text, 'command': command, 'stt_s': r.get('took_s')})
            return out
        finally:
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
        if path == '/':
            body = PAGE.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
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
        elif path == '/ears':
            body = EARS_PAGE.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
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
            self._json({'busy': bool(self.portal.is_busy())})
        elif path == '/api/status':
            self._json(self.portal.status())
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
            self._json(r, 200 if r.get('ok') else 503)
        elif path == '/api/say':
            text = str(data.get('text', '')).strip()[:300]
            if not text:
                return self._json({'ok': False, 'error': 'empty'}, 400)
            p.speak(text)
            p.event(f'say: {text}', 'said')
            self._json({'ok': True})
        elif path == '/api/look':
            self._json(p.look())
        else:
            self._json({'error': 'not found'}, 404)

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


# ───────────────────────── page ─────────────────────────
PAGE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Brightly Portal</title>
<style>
:root{--bg:#0f1216;--panel:#181d23;--line:#2a313a;--text:#e6e9ee;--muted:#8b95a3;--accent:#4aa3ff;--ok:#3ecf8e;--warn:#f5b041;--bad:#ff5d5d}
*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{display:flex;align-items:center;gap:12px;padding:10px 16px;border-bottom:1px solid var(--line)}
header h1{font-size:17px;margin:0;font-weight:600}.pill{font-size:12px;padding:3px 9px;border-radius:99px;background:var(--panel);border:1px solid var(--line);color:var(--muted)}
.pill.ok{color:var(--ok);border-color:var(--ok)}.pill.bad{color:var(--bad);border-color:var(--bad)}
main{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:16px;padding:16px;max-width:1300px;margin:0 auto}
@media(max-width:900px){main{grid-template-columns:1fr}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px}
.cam{position:relative;background:#000;border-radius:8px;overflow:hidden;aspect-ratio:4/3}
.cam img{width:100%;height:100%;object-fit:contain;display:block}
.cam .msg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--muted);text-align:center;padding:20px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:0 0 10px;font-weight:600}
.pad{display:grid;grid-template-columns:repeat(3,72px);grid-template-rows:repeat(3,64px);gap:8px;justify-content:center;margin:6px 0 12px;touch-action:none;user-select:none;-webkit-user-select:none}
.pad button{font-size:22px}
button{background:#232a33;color:var(--text);border:1px solid var(--line);border-radius:8px;cursor:pointer;font:inherit;padding:8px 12px}
button:active,button.held{background:var(--accent);color:#fff;border-color:var(--accent)}
button.mic{white-space:nowrap}button.mic.rec{background:var(--bad);border-color:var(--bad);color:#fff}
button:disabled{opacity:.45;cursor:not-allowed}
button.stop{background:var(--bad);border-color:var(--bad);color:#fff;font-weight:700;font-size:15px}
.row{display:flex;gap:8px;align-items:center}.row input[type=text]{flex:1;min-width:0;background:#0f1216;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:9px}
input[type=range]{flex:1}
.stack>*+*{margin-top:14px}
dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0;font-size:14px}dt{color:var(--muted)}dd{margin:0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}
#events{font-size:13px;color:var(--muted);max-height:160px;overflow:auto;margin:0;padding-left:18px}
.hint{font-size:12px;color:var(--muted);text-align:center;margin:0}
nav.tabs{display:flex;gap:6px}nav.tabs button{padding:5px 12px;font-size:14px}nav.tabs button.on{background:var(--accent);border-color:var(--accent);color:#fff}
.badge{display:inline-block;min-width:18px;padding:0 5px;margin-left:5px;border-radius:9px;background:var(--bad);color:#fff;font-size:11px;line-height:18px}
#netbanner{display:none;background:#5a1d1d;color:#ffd7d7;border-bottom:1px solid var(--bad);padding:8px 16px;font-weight:600}
#netbanner.on{display:block}#rebanner{display:none;background:#1d3a5a;color:#d7ebff;padding:8px 16px}#rebanner.on{display:flex;gap:12px;align-items:center}
#logs{max-width:1300px;margin:0 auto;padding:16px}
.lbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px}
.chip{padding:4px 10px;border-radius:99px;font-size:13px}.chip.on{background:var(--accent);border-color:var(--accent);color:#fff}
.lbar input,.lbar select{background:#0f1216;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:6px 9px;font:inherit;font-size:14px}
#loglist{font:13px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:#0b0e12;border:1px solid var(--line);border-radius:10px;height:calc(100vh - 210px);min-height:300px;overflow:auto;padding:8px 10px}
.ev{display:grid;grid-template-columns:72px 58px 1fr;gap:8px;padding:2px 4px;border-left:3px solid transparent;white-space:pre-wrap;overflow-wrap:anywhere}
.ev time{color:var(--muted)}.ev b{font-weight:600;font-size:12px}.ev.missed{border-left-color:var(--warn);background:#2a2412}
.k-heard b{color:#4aa3ff}.k-said b{color:#b48cff}.k-saw b{color:#3ecf8e}.k-did b{color:#f5b041}.k-llm b{color:#8bd5ff}.k-net b{color:#ff8a8a}.k-error b,.k-error span{color:#ff8a8a}.k-system b{color:var(--muted)}
</style></head><body>
<header><h1>Brightly support portal</h1><span id="mode" class="pill">…</span><span id="link" class="pill">connecting</span><nav class="tabs" style="margin-left:auto"><button id="tabc" class="on">Control</button><button id="tabl">Logs<span id="lbadge" class="badge" hidden>0</span></button></nav><a class="pill" href="/ears" style="color:var(--accent);text-decoration:none" title="open this on the tablet mounted on the robot">Tablet ears ↗</a></header>
<div id="netbanner"></div>
<div id="rebanner"><span id="retext"></span><button id="reshow">Show in Logs</button><button id="rehide">✕</button></div>
<section id="logs" hidden>
 <div class="lbar" id="chips"></div>
 <div class="lbar"><input id="lsearch" type="search" placeholder="search the logs" style="flex:1;min-width:160px"><select id="lday"></select>
  <label style="font-size:14px;color:var(--muted)"><input type="checkbox" id="lfollow" checked> follow live</label></div>
 <div id="loglist"></div>
</section>
<main id="control">
 <section class="stack">
  <div class="cam panel" style="padding:0"><img id="cam" alt="camera"><div id="cammsg" class="msg">Starting camera…</div></div>
 </section>
 <aside class="stack">
  <div class="panel"><h2>Drive (hold)</h2>
   <div class="pad" id="pad">
    <span></span><button data-d="F" title="W / ↑">▲</button><span></span>
    <button data-d="L" title="A / ←">◀</button><button class="stop" id="stop" title="Space">STOP</button><button data-d="R" title="D / →">▶</button>
    <span></span><button data-d="B" title="S / ↓">▼</button><span></span>
   </div>
   <div class="row"><span>Speed</span><input type="range" id="speed" min="1" max="9" value="5"><b id="speedv">5</b></div>
   <p class="hint">Keys: W A S D or arrows, Space = stop. Releasing stops the rover.</p>
  </div>
  <div class="panel"><h2>Instruct the robot</h2>
   <form class="row" id="insf"><button type="button" id="mic" class="mic" title="Hold to talk (or hold M)">🎤 Hold</button><input type="text" id="ins" maxlength="300" placeholder="go forward / what do you see / tell them help is coming" autocomplete="off"><button>Send</button></form>
   <p id="insres" class="hint" style="text-align:left;margin-top:8px">Hold the mic and speak, or type. It goes to the robot's brain.</p></div>
  <div class="panel"><h2>Say this (exact words)</h2>
   <form class="row" id="sayf"><input type="text" id="say" maxlength="300" placeholder="Hello, help is on the way." autocomplete="off"><button>Speak</button></form></div>
  <div class="panel"><h2>Vision</h2>
   <div class="row"><button id="look">What do you see?</button><span id="lookres" style="color:var(--muted)">–</span></div></div>
  <div class="panel"><h2>Telemetry</h2><dl id="tele"></dl></div>
  <div class="panel"><h2>Log</h2><ul id="events"></ul></div>
 </aside>
</main>
<script>
const $=id=>document.getElementById(id);
async function post(url,body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Brightly':'1'},body:JSON.stringify(body||{})});return r.json().catch(()=>({}))}
// camera
const cam=$('cam');
function startCam(){cam.src='/stream.mjpg?'+Date.now()}
cam.onload=()=>{$('cammsg').style.display='none'};
cam.onerror=()=>{$('cammsg').style.display='flex';$('cammsg').textContent='Camera stream lost, retrying…';setTimeout(startCam,2000)};
startCam();
document.addEventListener('visibilitychange',()=>{if(document.hidden){cam.removeAttribute('src')}else startCam()});
// drive: repeat every 200 ms while held; server stops after 600 ms of silence
let held=null,timer=null;
const speed=()=>+$('speed').value;
$('speed').oninput=()=>{$('speedv').textContent=speed()};
function send(){if(held)post('/api/drive',{dir:held,speed:speed()})}
function press(d){if(held===d)return;held=d;mark();send();clearInterval(timer);timer=setInterval(send,200)}
function release(){clearInterval(timer);timer=null;if(held){held=null;mark();post('/api/drive',{dir:'S'})}}
function mark(){document.querySelectorAll('#pad [data-d]').forEach(b=>b.classList.toggle('held',b.dataset.d===held))}
document.querySelectorAll('#pad [data-d]').forEach(b=>{
 b.addEventListener('pointerdown',e=>{e.preventDefault();b.setPointerCapture(e.pointerId);press(b.dataset.d)});
 ['pointerup','pointercancel','lostpointercapture'].forEach(ev=>b.addEventListener(ev,release));
 b.addEventListener('contextmenu',e=>e.preventDefault());
});
$('stop').addEventListener('pointerdown',e=>{e.preventDefault();release();post('/api/drive',{dir:'S'})});
const keys={w:'F',arrowup:'F',s:'B',arrowdown:'B',a:'L',arrowleft:'L',d:'R',arrowright:'R'};
document.addEventListener('keydown',e=>{if(e.target.tagName==='INPUT'&&e.target.type==='text')return;const k=e.key.toLowerCase();
 if(k===' '){e.preventDefault();release();post('/api/drive',{dir:'S'});return}
 if(keys[k]){e.preventDefault();press(keys[k])}});
document.addEventListener('keyup',e=>{const k=e.key.toLowerCase();if(keys[k]&&held===keys[k])release()});
window.addEventListener('blur',release);
document.addEventListener('visibilitychange',()=>{if(document.hidden)release()});
// instruct (typed or spoken)
async function instruct(text,source){
 $('insres').textContent='You: '+text+'  …thinking';
 const r=await post('/api/instruct',{text,source});
 $('insres').textContent=r.ok?('You: '+text+'  →  Robot: '+(r.reply||'(done)')+'  ('+r.took_s+'s)'):('Not sent: '+(r.error||'error'));
}
$('insf').onsubmit=e=>{e.preventDefault();const t=$('ins').value.trim();if(!t)return;$('ins').value='';instruct(t,'portal text')};
// microphone: record while held, send 16 kHz WAV to the Pi (whisper.cpp), then instruct
let rec=null;
const micBtn=$('mic');
if(!window.isSecureContext||!navigator.mediaDevices){micBtn.disabled=true;
 micBtn.title='The browser only allows the mic on https';
 $('insres').innerHTML='Mic needs the https page: <a id="httpslink" style="color:var(--accent)" href="#">open it here</a> (accept the certificate warning once). Typing works here.';}
async function micStart(){
 if(rec||micBtn.disabled)return;
 rec={chunks:[],len:0};
 try{
  rec.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
 }catch(e){$('insres').textContent='Mic blocked: '+e.message;rec=null;return}
 if(!rec)return;
 rec.ctx=new (window.AudioContext||window.webkitAudioContext)();
 const src=rec.ctx.createMediaStreamSource(rec.stream);
 rec.node=rec.ctx.createScriptProcessor(4096,1,1);
 rec.node.onaudioprocess=e=>{if(rec&&rec.len<rec.ctx.sampleRate*20){const d=new Float32Array(e.inputBuffer.getChannelData(0));rec.chunks.push(d);rec.len+=d.length}};
 src.connect(rec.node);rec.node.connect(rec.ctx.destination);
 micBtn.classList.add('rec');micBtn.textContent='● Listening';$('insres').textContent='Listening… release to send';
}
async function micStop(){
 if(!rec)return;const r=rec;rec=null;
 micBtn.classList.remove('rec');micBtn.textContent='🎤 Hold';
 if(!r.ctx){return}
 r.node.disconnect();r.stream.getTracks().forEach(t=>t.stop());
 const rate=r.ctx.sampleRate;r.ctx.close();
 if(r.len<rate*0.3){$('insres').textContent='Too short: hold the mic while you speak.';return}
 const all=new Float32Array(r.len);let o=0;for(const c of r.chunks){all.set(c,o);o+=c.length}
 const ratio=rate/16000,n=Math.floor(all.length/ratio),pcm=new Int16Array(n);
 for(let i=0;i<n;i++){let a=0,s=Math.floor(i*ratio),e2=Math.min(all.length,Math.floor((i+1)*ratio));for(let j=s;j<e2;j++)a+=all[j];const v=a/Math.max(1,e2-s);pcm[i]=Math.max(-1,Math.min(1,v))*32767}
 const buf=new ArrayBuffer(44+pcm.length*2),dv=new DataView(buf);
 const w=(p,str)=>{for(let i=0;i<str.length;i++)dv.setUint8(p+i,str.charCodeAt(i))};
 w(0,'RIFF');dv.setUint32(4,36+pcm.length*2,true);w(8,'WAVE');w(12,'fmt ');dv.setUint32(16,16,true);dv.setUint16(20,1,true);dv.setUint16(22,1,true);
 dv.setUint32(24,16000,true);dv.setUint32(28,32000,true);dv.setUint16(32,2,true);dv.setUint16(34,16,true);w(36,'data');dv.setUint32(40,pcm.length*2,true);
 new Int16Array(buf,44).set(pcm);
 $('insres').textContent='Understanding what you said…';
 let res;try{res=await (await fetch('/api/listen',{method:'POST',headers:{'Content-Type':'audio/wav','X-Brightly':'1'},body:buf})).json()}catch(e){res={ok:false,error:e.message}}
 if(!res.ok){$('insres').textContent='Could not understand: '+res.error;return}
 if(!res.text){$('insres').textContent='Heard nothing clear. Try again, a bit louder.';return}
 instruct(res.text,'portal voice');
}
micBtn.addEventListener('pointerdown',e=>{e.preventDefault();micBtn.setPointerCapture(e.pointerId);micStart()});
['pointerup','pointercancel','lostpointercapture'].forEach(ev=>micBtn.addEventListener(ev,micStop));
document.addEventListener('keydown',e=>{if(e.key.toLowerCase()==='m'&&!e.repeat&&!(e.target.tagName==='INPUT'&&e.target.type==='text'))micStart()});
document.addEventListener('keyup',e=>{if(e.key.toLowerCase()==='m')micStop()});
// say
$('sayf').onsubmit=async e=>{e.preventDefault();const t=$('say').value.trim();if(!t)return;$('say').value='';await post('/api/say',{text:t})};
// look
$('look').onclick=async()=>{$('lookres').textContent='looking…';const r=await post('/api/look');
 const o=(r.objects||[]).map(x=>x.label+' '+Math.round(x.score*100)+'%').join(', ');
 $('lookres').textContent=o||('nothing — '+(r.note||'no reason given'))};
// tabs
function showTab(t){$('control').hidden=t!=='control';$('logs').hidden=t!=='logs';$('tabc').classList.toggle('on',t==='control');$('tabl').classList.toggle('on',t==='logs');
 if(t==='logs'){unread=0;$('lbadge').hidden=true;renderLogs();}}
$('tabc').onclick=()=>showTab('control');$('tabl').onclick=()=>showTab('logs');
// logs: everything heard / said / saw / did, saved on the Pi
const KINDS=['heard','said','saw','did','llm','net','error','system'];
let L={day:null,today:null,last:-1,all:[],filter:'all',unread:0,missedFrom:null,loading:false};let unread=0;
function chipBar(){const c={all:L.all.length};KINDS.forEach(k=>c[k]=0);L.all.forEach(e=>c[e.kind]=(c[e.kind]||0)+1);
 $('chips').innerHTML=['all',...KINDS].map(k=>`<button class="chip${L.filter===k?' on':''}" data-k="${k}">${k==='all'?'All':k==='llm'?'LLM':k[0].toUpperCase()+k.slice(1)} ${c[k]||0}</button>`).join('');
 $('chips').querySelectorAll('button').forEach(b=>b.onclick=()=>{L.filter=b.dataset.k;renderLogs()})}
function evHtml(e){const t=new Date(e.t*1000).toLocaleTimeString([], {hour12:false});
 const missed=L.missedFrom!==null&&L.day===L.today&&e.seq>L.missedFrom;
 return `<div class="ev k-${e.kind}${missed?' missed':''}"><time>${t}</time><b>${e.kind}</b><span>${esc(e.text)}</span></div>`}
function visible(e){const q=$('lsearch').value.trim().toLowerCase();return (L.filter==='all'||e.kind===L.filter)&&(!q||e.text.toLowerCase().includes(q))}
function renderLogs(){if($('logs').hidden)return;chipBar();const box=$('loglist');
 box.innerHTML=L.all.filter(visible).slice(-4000).map(evHtml).join('')||'<p class="hint">Nothing logged yet.</p>';
 if($('lfollow').checked)box.scrollTop=box.scrollHeight}
$('lsearch').oninput=renderLogs;
$('lday').onchange=()=>{L.day=$('lday').value;L.last=-1;L.all=[];fetchLogs()};
async function fetchLogs(){if(L.loading)return;L.loading=true;
 try{const r=await (await fetch('/api/logs?day='+(L.day||'')+'&since='+L.last,{cache:'no-store'})).json();
  if(!L.day){L.day=r.day}L.today=r.today;
  const sel=$('lday');if(sel.options.length!==r.days.length){sel.innerHTML=r.days.map(d=>`<option${d===L.day?' selected':''}>${d}</option>`).join('')}
  if(r.events.length){L.all.push(...r.events);if(L.all.length>20000)L.all.splice(0,L.all.length-20000);L.last=L.all[L.all.length-1].seq;
   if($('logs').hidden){unread+=r.events.length;$('lbadge').textContent=unread>999?'999+':unread;$('lbadge').hidden=false}
   else{const box=$('loglist'),atEnd=box.scrollHeight-box.scrollTop-box.clientHeight<40;
    if(L.filter==='all'&&!$('lsearch').value&&box.children.length&&box.firstElementChild.className.startsWith('ev')){chipBar();box.insertAdjacentHTML('beforeend',r.events.filter(visible).map(evHtml).join(''));}
    else renderLogs();
    if($('lfollow').checked&&atEnd)box.scrollTop=box.scrollHeight}}
 }catch(e){}finally{L.loading=false}}
fetchLogs();setInterval(()=>{if(L.day===L.today||L.day===null)fetchLogs()},1500);
// reconnect catch-up
let lostAt=null,lostSeq=null;
function linkLost(){if(lostAt===null){lostAt=new Date();lostSeq=L.last}}
async function linkBack(){if(lostAt===null)return;const since=lostAt,seq=lostSeq;lostAt=null;
 await fetchLogs();const n=L.all.filter(e=>e.seq>seq).length;L.missedFrom=seq;
 $('retext').textContent=`Reconnected. ${n} event${n===1?'':'s'} happened while you were away (since ${since.toLocaleTimeString()}).`;
 $('rebanner').classList.add('on');renderLogs()}
$('reshow').onclick=()=>{$('rebanner').classList.remove('on');showTab('logs')};$('rehide').onclick=()=>$('rebanner').classList.remove('on');
// telemetry
function row(k,v,cls){return `<dt>${k}</dt><dd class="${cls||''}">${v}</dd>`}
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function dur(s){if(s==null)return'–';const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return h?`${h}h ${m}m`:`${m}m ${s%60}s`}
async function poll(){
 try{const r=await fetch('/api/status',{cache:'no-store'});if(!r.ok)throw 0;const s=await r.json();
  $('link').textContent='online';$('link').className='pill ok';$('mode').textContent=s.mode;linkBack();
  const nb=$('netbanner');if(s.net&&!s.net.online){nb.classList.add('on');nb.textContent=`NO INTERNET since ${new Date(s.net.since*1000).toLocaleTimeString()} (${dur(s.net.for_s)}). The robot is using its offline brain. Everything is being logged.`}else nb.classList.remove('on');
  const a=s.arduino,p=s.pi,c=s.camera;let h='';
  h+=row('Arduino',a.connected?(a.error?'error: '+esc(a.error):'connected'):'not connected',a.connected&&!a.error?'ok':'bad');
  h+=row('Moving',a.moving==='S'?'stopped':a.moving+' @ speed '+a.speed);
  h+=row('Last cmd',a.last_cmd?esc(a.last_cmd)+` (${a.last_cmd_age_s}s ago)`:'–');
  h+=row('Camera',c.ok?c.fps+' fps':c.idle?'off (nobody watching, saves CPU)':esc(c.error||'starting…'),c.ok||c.idle?'ok':'warn');
  h+=row('CPU temp',p.cpu_temp_c!=null?p.cpu_temp_c+' °C':'–',p.cpu_temp_c>75?'bad':p.cpu_temp_c>65?'warn':'');
  const uv=p.undervoltage_now?'UNDER-VOLTAGE NOW':p.undervoltage_since_boot?'dipped since boot':'ok';
  h+=row('Pi power',uv,p.undervoltage_now?'bad':p.undervoltage_since_boot?'warn':'ok');
  if(s.net)h+=row('Internet',s.net.online?'online':'OFFLINE '+dur(s.net.for_s),s.net.online?'ok':'bad');
  h+=row('Wi-Fi',p.wifi?`${p.wifi.signal_dbm} dBm (${p.wifi.iface})`:'–',p.wifi&&p.wifi.signal_dbm<-75?'warn':'');
  h+=row('Load / RAM',`${p.load_1m??'–'} / ${p.mem_used_pct??'–'}%`);
  h+=row('Uptime',dur(p.uptime_s));
  h+=row('Battery',esc(s.battery),'');
  if(s.ears){h+=row('Speech-to-text',esc(s.ears.whisper),s.ears.whisper.startsWith('ok')?'ok':'warn');
   h+=row('Robot mic',esc(s.ears.robot_mic)+(s.ears.last_heard?'<br>heard: '+esc(s.ears.last_heard.text):''))}
  if(s.tablet_last)h+=row('Tablet heard',esc(s.tablet_last.text)+(s.tablet_last.command?'':' (no wake word)'));
  if(!s.instruct)h+=row('Brain','not running (portal only)','warn');
  const hl=$('httpslink');if(hl&&s.https_port)hl.href='https://'+location.hostname+':'+s.https_port+'/';
  if(s.llm&&Array.isArray(s.llm))h+=row('LLM',s.llm.map(x=>esc(x.provider)+' '+(x.available?'ok':'resting '+Math.round(x.resting_for_s)+'s')+' ('+x.used_today+' today)').join('<br>'));
  $('tele').innerHTML=h;
  $('events').innerHTML=(s.events||[]).slice().reverse().map(e=>`<li>${new Date(e.t*1000).toLocaleTimeString()} ${esc(e.text)}</li>`).join('');
 }catch(e){$('link').textContent='LINK LOST';$('link').className='pill bad';linkLost()}
}
poll();setInterval(poll,1000);
</script></body></html>'''


# ───────────────────────── tablet ears page ─────────────────────────
EARS_PAGE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Brightly Ears</title>
<style>
:root{--bg:#0f1216;--panel:#181d23;--line:#2a313a;--text:#e6e9ee;--muted:#8b95a3;--idle:#5b6573;--listen:#4aa3ff;--hear:#3ecf8e;--think:#f5b041;--talk:#b48cff;--bad:#ff5d5d}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--text);font:17px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;display:flex;align-items:center;justify-content:center}
main{width:100%;max-width:720px;padding:24px 16px;text-align:center}
.face{width:min(56vw,260px);aspect-ratio:1;border-radius:50%;margin:0 auto 22px;border:6px solid var(--c,var(--idle));display:flex;align-items:center;justify-content:center;gap:18%;transition:border-color .2s}
.face i{width:14%;aspect-ratio:1;border-radius:50%;background:var(--c,var(--idle));transition:transform .15s,background .2s}
.face.listening{--c:var(--listen)}.face.hearing{--c:var(--hear)}.face.thinking{--c:var(--think)}.face.talking{--c:var(--talk)}.face.error{--c:var(--bad)}
.face.hearing i{transform:scaleY(1.35)}.face.thinking i{animation:blink 1s infinite}
@keyframes blink{50%{transform:scaleY(.15)}}
h1{font-size:24px;margin:0 0 8px;font-weight:600}
#heard{color:var(--muted);min-height:1.5em;margin:6px 0}#reply{font-size:22px;min-height:1.5em;margin:6px 0 18px}
button{background:var(--listen);color:#fff;border:0;border-radius:10px;font:inherit;font-weight:600;padding:12px 22px;cursor:pointer}
button.off{background:#2a313a}
.meter{position:relative;height:10px;background:var(--panel);border:1px solid var(--line);border-radius:6px;margin:20px auto 8px;max-width:420px;overflow:hidden}
#lvl{height:100%;width:0;background:var(--hear)}#thr{position:absolute;top:0;bottom:0;width:2px;background:var(--think)}
label{color:var(--muted);font-size:14px;display:flex;gap:10px;align-items:center;justify-content:center}
.hint{color:var(--muted);font-size:14px}a{color:var(--listen)}
</style></head><body><main>
<div id="face" class="face"><i></i><i></i></div>
<h1 id="state">Tap Start so Brightly can listen</h1>
<p id="heard"></p><p id="reply"></p>
<button id="start">Start listening</button>
<div class="meter"><div id="lvl"></div><div id="thr"></div></div>
<label>Sensitivity <input type="range" id="sens" min="1" max="10" value="6"></label>
<p class="hint">Say <b>"Rover, …"</b> or <b>"Brightly, …"</b> then the instruction. Keep this page open and in front; the screen stays on.<br>
<a href="/">← operator portal</a></p>
</main>
<script>
const $=id=>document.getElementById(id);
const PRE_S=0.3,END_S=0.8,MAX_S=10,MIN_LOUD_S=0.25,START_S=0.1;
let ctx=null,node=null,stream=null,wake=null,on=false,busy=false,sending=false;
let noise=0.01,speaking=false,loudRun=0,loudTotal=0,lastLoud=0,buf=[],bufLen=0,pre=[],preLen=0;
function state(cls,text){$('face').className='face '+cls;$('state').textContent=text}
function reset(){speaking=false;loudRun=0;loudTotal=0;buf=[];bufLen=0}
function wav(chunks,len,rate){
 const all=new Float32Array(len);let o=0;for(const c of chunks){all.set(c,o);o+=c.length}
 const ratio=rate/16000,n=Math.floor(all.length/ratio),pcm=new Int16Array(n);
 for(let i=0;i<n;i++){let a=0,s=Math.floor(i*ratio),e=Math.min(all.length,Math.floor((i+1)*ratio));for(let j=s;j<e;j++)a+=all[j];pcm[i]=Math.max(-1,Math.min(1,a/Math.max(1,e-s)))*32767}
 const b=new ArrayBuffer(44+pcm.length*2),v=new DataView(b),w=(p,t)=>{for(let i=0;i<t.length;i++)v.setUint8(p+i,t.charCodeAt(i))};
 w(0,'RIFF');v.setUint32(4,36+pcm.length*2,true);w(8,'WAVE');w(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
 v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);w(36,'data');v.setUint32(40,pcm.length*2,true);
 new Int16Array(b,44).set(pcm);return b}
async function send(chunks,len,rate){
 sending=true;state('thinking','Thinking…');
 let r;try{r=await (await fetch('/api/hear',{method:'POST',headers:{'Content-Type':'audio/wav','X-Brightly':'1'},body:wav(chunks,len,rate)})).json()}
 catch(e){r={ok:false,error:e.message}}
 if(!r.ok){$('heard').textContent='Problem: '+(r.error||'unknown');}
 else if(r.reply!==undefined){$('heard').textContent='Heard: “'+r.heard+'”';$('reply').textContent=r.reply||'(done)'}
 else if(r.heard){$('heard').textContent='Heard: “'+r.heard+'” — '+r.ignored}
 sending=false;if(on)state(busy?'talking':'listening',busy?'Talking…':'Listening');
}
function process(e){
 const d=new Float32Array(e.inputBuffer.getChannelData(0));let sum=0;for(const x of d)sum+=x*x;
 const rms=Math.sqrt(sum/d.length),dur=d.length/ctx.sampleRate,now=ctx.currentTime;
 const sens=+$('sens').value,thr=Math.max(0.003,noise*(1.4+(10-sens)*0.55));
 $('lvl').style.width=Math.min(100,rms/0.1*100)+'%';$('thr').style.left=Math.min(100,thr/0.1*100)+'%';
 if(busy||sending){reset();pre=[];preLen=0;return}
 if(!speaking){noise=rms<noise?noise*0.9+rms*0.1:noise*0.998+rms*0.002}
 const loud=rms>thr;
 if(!speaking){pre.push(d);preLen+=d.length;while(preLen>PRE_S*ctx.sampleRate&&pre.length>1)preLen-=pre.shift().length;
  loudRun=loud?loudRun+dur:0;
  if(loudRun>=START_S){speaking=true;buf=pre;bufLen=preLen;pre=[];preLen=0;loudTotal=loudRun;lastLoud=now;state('hearing','Hearing you…')}
  return}
 buf.push(d);bufLen+=d.length;if(loud){lastLoud=now;loudTotal+=dur}
 if(now-lastLoud>END_S||bufLen>MAX_S*ctx.sampleRate){const c=buf,l=bufLen,lt=loudTotal;reset();
  if(lt>=MIN_LOUD_S)send(c,l,ctx.sampleRate);else state('listening','Listening')}
}
async function keepAwake(){try{if(on&&navigator.wakeLock&&document.visibilityState==='visible')wake=await navigator.wakeLock.request('screen')}catch(e){}}
document.addEventListener('visibilitychange',keepAwake);
async function start(){
 if(!window.isSecureContext||!navigator.mediaDevices){state('error','The mic needs the https page');
  $('heard').innerHTML='Open <a href="https://'+location.hostname+':8443/ears">https://'+location.hostname+':8443/ears</a> and accept the certificate warning once.';return}
 try{stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}})}
 catch(e){state('error','Microphone blocked');$('heard').textContent=e.message;return}
 ctx=new (window.AudioContext||window.webkitAudioContext)();
 node=ctx.createScriptProcessor(2048,1,1);node.onaudioprocess=process;
 ctx.createMediaStreamSource(stream).connect(node);node.connect(ctx.destination);
 on=true;reset();$('start').textContent='Stop listening';$('start').className='off';state('listening','Listening');keepAwake();
}
function stop(){on=false;reset();if(node)node.disconnect();if(stream)stream.getTracks().forEach(t=>t.stop());if(ctx)ctx.close();
 ctx=node=stream=null;if(wake){wake.release();wake=null}$('start').textContent='Start listening';$('start').className='';state('','Stopped. Tap Start to listen')}
$('start').onclick=()=>on?stop():start();
async function poll(){try{const r=await (await fetch('/api/busy',{cache:'no-store'})).json();const was=busy;busy=r.busy;
 if(on&&!sending&&busy!==was)state(busy?'talking':'listening',busy?'Talking…':'Listening')}catch(e){}}
setInterval(poll,300);
</script></body></html>'''


# ───────────────────────── entry points ─────────────────────────
def start_embedded(ser, ser_lock, speak_fn, llm=None, instruct=None, is_busy=None):
    """Called by rover_brain.py --portal. Shares the brain's serial link and voice.
    instruct: the brain's handle_instruction(text) -> reply (enables the Instruct box and mic)."""
    def send_raw(s):
        with ser_lock:
            ser.write(s.encode())
    drive = Drive(send_raw, connected=ser is not None)
    portal = Portal(drive, speak_fn, llm=llm, mode='brain + portal', instruct=instruct,
                    is_busy=is_busy)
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
    ser = _open_serial()
    lock = threading.Lock()

    def send_raw(s):
        with lock:
            ser.write(s.encode())
    drive = Drive(send_raw, connected=ser is not None)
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

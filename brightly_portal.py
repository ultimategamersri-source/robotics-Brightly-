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
Login: any user name, password = $PORTAL_PASSWORD (a random one is printed if it is not set).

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
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get('PORTAL_PORT', '8000'))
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


# ───────────────────────── camera ─────────────────────────
class Camera:
    """Runs rpicam-vid and keeps the newest JPEG frame in memory."""

    def __init__(self):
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

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                proc = subprocess.Popen(self._cmd, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
            except FileNotFoundError:
                self.error = f"{self._cmd[0]} not found"
                log(f"camera: {self.error}")
                return
            threading.Thread(target=self._drain_stderr, args=(proc,), daemon=True).start()
            self._read_frames(proc.stdout)
            proc.wait()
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
    def __init__(self, drive, speak, llm=None, mode='standalone', password=None):
        self.drive = drive
        self.speak = speak
        self.llm = llm
        self.mode = mode
        self.camera = Camera()
        self.started = time.time()
        self.events = []
        self.last_look = None
        self._look_lock = threading.Lock()
        self.password = password or os.environ.get('PORTAL_PASSWORD') or secrets.token_urlsafe(6)
        self._generated_pw = not (password or os.environ.get('PORTAL_PASSWORD'))

    def event(self, text):
        self.events.append({'t': time.time(), 'text': text})
        del self.events[:-30]

    def look(self):
        with self._look_lock:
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
                                   or (reason or 'nothing')))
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
                       'fps': round(self.camera.fps, 1), 'error': self.camera.error},
            'pi': pi_telemetry(),
            'battery': 'not measured yet (no voltage sensor)',
            'llm': llm,
            'vision': self.last_look,
            'events': self.events[-12:],
        }

    def serve_forever(self):
        self.camera.start()
        portal = self

        class Handler(PortalHandler):
            pass
        Handler.portal = portal
        httpd = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
        httpd.daemon_threads = True
        ips = subprocess.run(['hostname', '-I'], capture_output=True, text=True).stdout.split()
        where = ', '.join(f"http://{ip}:{PORT}" for ip in ips if ':' not in ip) or f"http://<pi-ip>:{PORT}"
        log(f"open {where}")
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
            f = self.portal.camera.frame
            if not f:
                return self._json({'error': 'no camera frame yet'}, 503)
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(f)))
            self.end_headers()
            self.wfile.write(f)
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
        data = self._body()
        if data is None:
            return self._json({'error': 'bad JSON'}, 400)
        p = self.portal
        path = self.path.split('?')[0]
        if path == '/api/drive':
            ok, err = p.drive.command(data.get('dir'), data.get('speed'))
            self._json({'ok': ok, 'error': err, 'dir': p.drive.dir}, 200 if ok else 409)
        elif path == '/api/say':
            text = str(data.get('text', '')).strip()[:300]
            if not text:
                return self._json({'ok': False, 'error': 'empty'}, 400)
            p.speak(text)
            p.event(f'say: {text}')
            log(f'say: {text}')
            self._json({'ok': True})
        elif path == '/api/look':
            self._json(p.look())
        else:
            self._json({'error': 'not found'}, 404)

    def _stream(self):
        cam = self.portal.camera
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
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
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
button.stop{background:var(--bad);border-color:var(--bad);color:#fff;font-weight:700;font-size:15px}
.row{display:flex;gap:8px;align-items:center}.row input[type=text]{flex:1;min-width:0;background:#0f1216;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:9px}
input[type=range]{flex:1}
.stack>*+*{margin-top:14px}
dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0;font-size:14px}dt{color:var(--muted)}dd{margin:0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}
#events{font-size:13px;color:var(--muted);max-height:160px;overflow:auto;margin:0;padding-left:18px}
.hint{font-size:12px;color:var(--muted);text-align:center;margin:0}
</style></head><body>
<header><h1>Brightly support portal</h1><span id="mode" class="pill">…</span><span id="link" class="pill">connecting</span></header>
<main>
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
  <div class="panel"><h2>Say this</h2>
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
// say
$('sayf').onsubmit=async e=>{e.preventDefault();const t=$('say').value.trim();if(!t)return;$('say').value='';await post('/api/say',{text:t})};
// look
$('look').onclick=async()=>{$('lookres').textContent='looking…';const r=await post('/api/look');
 const o=(r.objects||[]).map(x=>x.label+' '+Math.round(x.score*100)+'%').join(', ');
 $('lookres').textContent=o||('nothing — '+(r.note||'no reason given'))};
// telemetry
function row(k,v,cls){return `<dt>${k}</dt><dd class="${cls||''}">${v}</dd>`}
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function dur(s){if(s==null)return'–';const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return h?`${h}h ${m}m`:`${m}m ${s%60}s`}
async function poll(){
 try{const r=await fetch('/api/status',{cache:'no-store'});if(!r.ok)throw 0;const s=await r.json();
  $('link').textContent='online';$('link').className='pill ok';$('mode').textContent=s.mode;
  const a=s.arduino,p=s.pi,c=s.camera;let h='';
  h+=row('Arduino',a.connected?(a.error?'error: '+esc(a.error):'connected'):'not connected',a.connected&&!a.error?'ok':'bad');
  h+=row('Moving',a.moving==='S'?'stopped':a.moving+' @ speed '+a.speed);
  h+=row('Last cmd',a.last_cmd?esc(a.last_cmd)+` (${a.last_cmd_age_s}s ago)`:'–');
  h+=row('Camera',c.ok?c.fps+' fps':esc(c.error||'no frames'),c.ok?'ok':'bad');
  h+=row('CPU temp',p.cpu_temp_c!=null?p.cpu_temp_c+' °C':'–',p.cpu_temp_c>75?'bad':p.cpu_temp_c>65?'warn':'');
  const uv=p.undervoltage_now?'UNDER-VOLTAGE NOW':p.undervoltage_since_boot?'dipped since boot':'ok';
  h+=row('Pi power',uv,p.undervoltage_now?'bad':p.undervoltage_since_boot?'warn':'ok');
  h+=row('Wi-Fi',p.wifi?`${p.wifi.signal_dbm} dBm (${p.wifi.iface})`:'–',p.wifi&&p.wifi.signal_dbm<-75?'warn':'');
  h+=row('Load / RAM',`${p.load_1m??'–'} / ${p.mem_used_pct??'–'}%`);
  h+=row('Uptime',dur(p.uptime_s));
  h+=row('Battery',esc(s.battery),'');
  if(s.llm&&Array.isArray(s.llm))h+=row('LLM',s.llm.map(x=>esc(x.provider)+' '+(x.available?'ok':'resting '+Math.round(x.resting_for_s)+'s')+' ('+x.used_today+' today)').join('<br>'));
  $('tele').innerHTML=h;
  $('events').innerHTML=(s.events||[]).slice().reverse().map(e=>`<li>${new Date(e.t*1000).toLocaleTimeString()} ${esc(e.text)}</li>`).join('');
 }catch(e){$('link').textContent='LINK LOST';$('link').className='pill bad'}
}
poll();setInterval(poll,1000);
</script></body></html>'''


# ───────────────────────── entry points ─────────────────────────
def start_embedded(ser, ser_lock, speak_fn, llm=None):
    """Called by rover_brain.py --portal. Shares the brain's serial link and voice."""
    def send_raw(s):
        with ser_lock:
            ser.write(s.encode())
    drive = Drive(send_raw, connected=ser is not None)
    portal = Portal(drive, speak_fn, llm=llm, mode='brain + portal')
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

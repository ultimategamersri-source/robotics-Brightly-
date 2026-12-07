#!/usr/bin/env python3
"""
BRIGHTLY EARS: speech -> text on the Pi, offline, with whisper.cpp (~/whisper.cpp).

Used by:
  * the support portal's mic button  (brightly_portal.py -> transcribe())
  * the robot's own microphone        (rover_brain.py --ears udp | --ears usb)

Robot microphone sources:
  udp  Sriram's ESP32-S3 + INMP441 mic running firmware/esp32_ears/esp32_ears.ino.
       It streams raw 16 kHz, 16-bit, mono PCM over Wi-Fi as UDP packets to this Pi, port 5005.
  usb  a USB microphone plugged into the Pi (arecord).

How listening works: a simple loudness detector finds where speech starts and ends, the clip is
transcribed with whisper.cpp, and if it contains the wake word ("rover" or "brightly" by default)
the rest of the sentence is handed to the brain as an instruction, exactly as if it was typed.
While the robot itself is talking, the ears ignore sound (so it doesn't hear itself).

Test on its own (prints what it hears, does not move anything):
  python3 ~/brightly_ears.py udp      # or: usb   or: file some.wav

Settings (environment variables, all optional):
  WHISPER_BIN    path to whisper-cli   (default: found under ~/whisper.cpp)
  WHISPER_MODEL  path to a ggml model  (default: base.en, else tiny.en, else any in ~/whisper.cpp/models)
  EARS_PORT      UDP port for the ESP32 stream (default 5005)
  EARS_USB_DEVICE  arecord device, e.g. plughw:3,0 (default: "default")
  EARS_WAKE      comma-separated wake words (default "rover,brightly,bright"); set to "" to accept everything
  EARS_THRESHOLD loudness (RMS) that counts as speech (default 900; raise it in a noisy room)
"""
import array
import glob
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import wave

RATE = 16000                       # whisper wants 16 kHz mono 16-bit
UDP_PORT = int(os.environ.get('EARS_PORT', '5005'))
USB_DEVICE = os.environ.get('EARS_USB_DEVICE', 'default')
THRESHOLD = int(os.environ.get('EARS_THRESHOLD', '900'))
WAKE_WORDS = [w.strip().lower() for w in os.environ.get('EARS_WAKE', 'rover,brightly,bright').split(',')
              if w.strip()]
START_CHUNKS = 3                   # this many loud 32 ms chunks in a row = speech started
MIN_LOUD_S = 0.25                  # less loud audio than this in a clip = a click or bump, ignored
END_SILENCE_S = 0.8                # this much quiet = speech ended
MAX_UTTERANCE_S = 12
PRE_ROLL_S = 0.3                   # keep a little audio from before the start
CHUNK_SAMPLES = 512                # 32 ms
# Words the robot is likely to hear; helps whisper pick the right spelling.
WHISPER_PROMPT = ("Rover, Brightly. Move forward, go back, turn left, turn right, stop, spin, "
                  "come here, what do you see, look around, volume up, volume down.")


# ───────────────────────── whisper.cpp ─────────────────────────
def _find_whisper():
    home = os.path.expanduser('~/whisper.cpp')
    bins = [os.environ.get('WHISPER_BIN', '')] + [
        f'{home}/build/bin/whisper-cli', f'{home}/build/bin/main', f'{home}/whisper-cli', f'{home}/main']
    binary = next((b for b in bins if b and os.path.isfile(b) and os.access(b, os.X_OK)), None)
    models = [os.environ.get('WHISPER_MODEL', '')]
    for name in ('base.en', 'tiny.en', 'base', 'tiny', 'small.en'):
        models.append(f'{home}/models/ggml-{name}.bin')
    models += sorted(glob.glob(f'{home}/models/ggml-*.bin'))
    model = next((m for m in models if m and os.path.isfile(m) and os.path.getsize(m) > 1_000_000), None)
    return binary, model


WHISPER_BIN, WHISPER_MODEL = _find_whisper()


def whisper_status():
    if not WHISPER_BIN:
        return 'whisper.cpp program not found (build it in ~/whisper.cpp, or set WHISPER_BIN)'
    if not WHISPER_MODEL:
        return ('no whisper model found: cd ~/whisper.cpp && '
                'sh ./models/download-ggml-model.sh base.en')
    return f'ok ({os.path.basename(WHISPER_MODEL)})'


_FLAGS = None


def _whisper_flags():
    """Which speed options this whisper.cpp build knows (older builds lack some): read once from --help."""
    global _FLAGS
    if _FLAGS is None:
        try:
            r = subprocess.run([WHISPER_BIN, '--help'], capture_output=True, text=True, timeout=10)
            h = r.stdout + r.stderr
        except Exception:
            h = ''
        _FLAGS = {f for f in ('--audio-ctx', '--beam-size', '--best-of', '--no-fallback') if f in h}
    return _FLAGS


def _wav_seconds(path):
    try:
        with wave.open(path, 'rb') as w:
            return w.getnframes() / float(w.getframerate() or RATE)
    except Exception:
        return 0.0


def whisper_args(seconds):
    """Speed options for a clip of this length. whisper normally works on a 30 s window even for a 2 s
    sentence and tries 5 guesses at once (beam search): on a Pi 4 that is ~4-5 s per sentence. Here:
      --audio-ctx  only as much of the window as the clip needs (+1 s, at least 10 s): ~3x less work
      --beam-size 1 --best-of 1   one guess (greedy): much faster, nearly the same words for short commands
      --no-fallback               no slow second/third tries on noise
    WHISPER_AUDIO_CTX=0 switches the window trick off (full 30 s window); WHISPER_FAST=0 switches all off."""
    if os.environ.get('WHISPER_FAST', '1') == '0':
        return []
    flags, args = _whisper_flags(), []
    ac_env = os.environ.get('WHISPER_AUDIO_CTX', '').strip()
    if '--audio-ctx' in flags and ac_env != '0' and seconds > 0:
        # 50 encoder steps per second of sound, rounded up to a multiple of 64; at least 512 (10 s): very short
        # windows make whisper less sure of itself. 1500 = the full 30 s.
        ctx = int(ac_env) if ac_env.isdigit() else min(1500, max(512, -(-int((seconds + 1.0) * 50) // 64) * 64))
        args += ['--audio-ctx', str(ctx)]
    if '--beam-size' in flags:
        args += ['--beam-size', '1']
    if '--best-of' in flags:
        args += ['--best-of', '1']
    if '--no-fallback' in flags:
        args += ['--no-fallback']
    return args


LAST_STT = {}                  # the last transcription: seconds of sound, seconds taken, options (for Health)


def transcribe(wav_path, timeout=60):
    """Return (text, seconds_taken, error). text is '' if nothing was understood."""
    if not WHISPER_BIN or not WHISPER_MODEL:
        return '', 0.0, whisper_status()
    t0 = time.time()
    dur = _wav_seconds(wav_path)
    fast = whisper_args(dur)
    base = [WHISPER_BIN, '-m', WHISPER_MODEL, '-f', wav_path, '-l', 'en', '-nt', '-np',
            '-t', str(min(4, os.cpu_count() or 4)), '--prompt', WHISPER_PROMPT]
    try:
        r = subprocess.run(base + fast, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0 and fast:        # an option this build doesn't like: once more the plain way
            r = subprocess.run(base, capture_output=True, text=True, timeout=timeout)
            fast = []
    except subprocess.TimeoutExpired:
        return '', time.time() - t0, 'whisper timed out'
    except OSError as e:
        return '', time.time() - t0, f'whisper failed to start: {e}'
    if r.returncode != 0:
        last = (r.stderr.strip().splitlines() or [f'exit {r.returncode}'])[-1]
        return '', time.time() - t0, f'whisper error: {last[:200]}'
    text = ' '.join(r.stdout.split())
    text = re.sub(r'\[[^\]]*\]|\([^)]*\)', '', text).strip()   # [BLANK_AUDIO], (wind), ...
    took = time.time() - t0
    LAST_STT.update({'t': time.time(), 'audio_s': round(dur, 1), 'took_s': round(took, 2),
                     'fast': ' '.join(fast) or 'off', 'model': os.path.basename(WHISPER_MODEL)})
    return text, took, None


def write_wav(path, pcm_bytes, rate=RATE):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm_bytes)


def strip_wake_word(text):
    """'Rover, turn left please' -> 'turn left please'. Returns None if no wake word."""
    if not WAKE_WORDS:
        return text.strip() or None
    low = text.lower()
    for w in WAKE_WORDS:
        m = re.search(r'\b' + re.escape(w) + r'\b[\s,.!?:;-]*', low)
        if m:
            rest = (text[:m.start()] + ' ' + text[m.end():]).strip(' ,.!?')
            return rest or None
    return None


# ───────────────────────── audio sources ─────────────────────────
def udp_chunks(port=UDP_PORT, stop=None):
    """Yield raw PCM chunks sent by the ESP32 (any packet size)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(('0.0.0.0', port))
    sock.settimeout(1.0)
    print(f"  [ears] listening for the ESP32 mic on UDP port {port}", flush=True)
    sender = None
    while not (stop and stop.is_set()):
        try:
            data, addr = sock.recvfrom(4096)
        except socket.timeout:
            yield b''                  # lets the caller notice silence / no stream
            continue
        if addr != sender:
            sender = addr
            print(f"  [ears] audio arriving from {addr[0]}", flush=True)
        yield data
    sock.close()


def usb_chunks(device=USB_DEVICE, stop=None):
    cmd = ['arecord', '-q', '-D', device, '-f', 'S16_LE', '-r', str(RATE), '-c', '1', '-t', 'raw']
    print(f"  [ears] recording from USB mic ({device})", flush=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        while not (stop and stop.is_set()):
            data = proc.stdout.read(CHUNK_SAMPLES * 2)
            if not data:
                err = proc.stderr.read().decode(errors='replace').strip().splitlines()
                raise RuntimeError(f"arecord stopped ({err[-1] if err else 'exit ' + str(proc.wait())}); "
                                   "check the device with: arecord -l")
            yield data
    finally:
        proc.kill()


def _rms(pcm):
    a = array.array('h', pcm[:len(pcm) // 2 * 2])
    if not a:
        return 0
    return int(math.sqrt(sum(x * x for x in a) / len(a)))


def utterances(chunks, is_busy=lambda: False):
    """Cut a stream of PCM chunks into utterances (bytes) with a loudness detector."""
    pre = []
    pre_max = int(PRE_ROLL_S * RATE * 2)
    buf = bytearray()
    loud_run = 0
    loud_total = 0
    speaking = False
    last_loud = 0.0
    min_loud = int(MIN_LOUD_S * RATE / CHUNK_SAMPLES)

    def done():
        return bytes(buf) if loud_total >= min_loud else None

    for chunk in chunks:
        now = time.time()
        if is_busy():                  # robot is talking: drop what we hear
            buf.clear(); pre.clear(); loud_run = 0; speaking = False
            continue
        if not chunk:
            if speaking and now - last_loud > END_SILENCE_S:
                speaking = False
                clip = done()
                if clip:
                    yield clip
                buf.clear()
            continue
        loud = _rms(chunk) > THRESHOLD
        if not speaking:
            pre.append(chunk)
            while sum(map(len, pre)) > pre_max:
                pre.pop(0)
            loud_run = loud_run + 1 if loud else 0
            if loud_run >= START_CHUNKS:
                speaking = True
                loud_total = loud_run
                last_loud = now
                buf = bytearray(b''.join(pre))
                pre.clear()
            continue
        buf += chunk
        if loud:
            last_loud = now
            loud_total += 1
        if now - last_loud > END_SILENCE_S or len(buf) > MAX_UTTERANCE_S * RATE * 2:
            speaking = False
            loud_run = 0
            clip = done()
            if clip:
                yield clip
            buf = bytearray()


# ───────────────────────── listener ─────────────────────────
class Ears:
    def __init__(self, source, on_instruction, is_busy=lambda: False, device=None):
        self.source = source
        self.device = device or USB_DEVICE
        self.on_instruction = on_instruction
        self.is_busy = is_busy
        self.last_heard = None         # for the portal's telemetry
        self.error = None
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()

    def _run(self):
        if not WHISPER_BIN or not WHISPER_MODEL:
            self.error = whisper_status()
            print(f"  [ears] disabled: {self.error}", flush=True)
            return
        while not self._stop.is_set():
            try:
                chunks = (udp_chunks(stop=self._stop) if self.source == 'udp'
                          else usb_chunks(self.device, stop=self._stop))
                for pcm in utterances(chunks, self.is_busy):
                    if self._stop.is_set():
                        break
                    self._handle(pcm)
            except Exception as e:
                self.error = str(e)
                print(f"  [ears] {e}; trying again in 5 s", flush=True)
                self._stop.wait(5)
        print(f"  [ears] {self.source} microphone stopped", flush=True)

    def _handle(self, pcm):
        path = '/dev/shm/brightly_ears.wav' if os.path.isdir('/dev/shm') else '/tmp/brightly_ears.wav'
        write_wav(path, pcm)
        text, took, err = transcribe(path)
        if err:
            self.error = err
            print(f"  [ears] {err}", flush=True)
            return
        if not text:
            return
        command = strip_wake_word(text)
        self.last_heard = {'t': time.time(), 'text': text, 'command': command, 'took_s': round(took, 1)}
        if command is None:
            print(f"  [ears] heard (no wake word, ignored): {text}", flush=True)
            return
        print(f"\n  [ears] heard: {text}  ->  {command}   ({took:.1f}s)", flush=True)
        try:
            self.on_instruction(command)
        except Exception as e:
            print(f"  [ears] instruction failed: {e}", flush=True)


def start(source, on_instruction, is_busy=lambda: False):
    """Called by rover_brain.py --ears udp|usb."""
    return Ears(source, on_instruction, is_busy).start()


if __name__ == '__main__':
    src = sys.argv[1] if len(sys.argv) > 1 else 'udp'
    print(f"whisper: {whisper_status()}")
    if src == 'file':
        text, took, err = transcribe(sys.argv[2])
        print(err or f"{took:.1f}s: {text!r} -> command {strip_wake_word(text)!r}")
        sys.exit(0)
    Ears(src, lambda c: print(f"  >>> would send to the brain: {c!r}")).start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass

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
  python3 ~/brightly_ears.py mics     # which microphones the Pi has (and which one 'auto' picks)
  python3 ~/brightly_ears.py level    # a loudness bar: is the mic loud enough?

Settings (environment variables, all optional):
  WHISPER_BIN    path to whisper-cli   (default: found under ~/whisper.cpp)
  WHISPER_MODEL  path to a ggml model  (default: base.en, else tiny.en, else any in ~/whisper.cpp/models)
  EARS_PORT      UDP port for the ESP32 stream (default 5005)
  EARS_USB_DEVICE  arecord device, e.g. plughw:3,0 (default: "auto" = the first USB microphone found)
  EARS_WAKE      comma-separated wake words (default "rover,brightly,bright"); set to "" to accept everything
  EARS_THRESHOLD loudness (RMS) that counts as speech (default 0 = automatic: a few times the room's
                 background noise; a number like 900 = fixed, raise it in a noisy room)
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
USB_DEVICE = os.environ.get('EARS_USB_DEVICE', 'auto')
THRESHOLD = int(os.environ.get('EARS_THRESHOLD', '0'))      # 0 = automatic (from the room's background noise)
AUTO_MIN, AUTO_MAX, AUTO_TIMES = 180, 4000, 3.5             # automatic: 3.5 x the background, within these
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
                  "come here, what do you see, look around, volume up, volume down. "
                  "Principal, vice principal, headmaster, teacher, staff room, office, admission, fees, library, "
                  "canteen, classroom, laboratory, timetable, exam, parents, school.")

# Online hearing (KK: whisper on the Pi misheard "principal"): when the brain sets CLOUD_HEAR (Gemini, internet up,
# Settings > Languages > "Hear with the online AI"), each sentence goes there first; whisper is the backup.
# fn(wav_bytes, hear) -> text ('' = no speech) or None (not used now); raises on a problem.
CLOUD_HEAR = None
CLOUD_HEAR_PROMPT = (
    "Write down exactly what the person says in this audio clip. They are talking to a school greeter robot called "
    "Brightly (its wake word is 'Rover'), so school words are likely (principal, vice principal, admission, fees, "
    "library, office, staff room, canteen, classroom, exam). Write each language in its own script (Tamil in Tamil "
    "script, Hindi in Devanagari), and English words as English, as they were spoken. Do NOT answer, translate or "
    "explain: output only the spoken words, nothing else. If nobody speaks, output [silence].")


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


def _find_multi():
    """A MULTILINGUAL model (any language; the .en models only know English). WHISPER_MODEL_MULTI, else in
    ~/whisper.cpp/models: base (best for Indian languages on a Pi 4), then tiny, then the quantised ones."""
    home = os.path.expanduser('~/whisper.cpp')
    models = [os.environ.get('WHISPER_MODEL_MULTI', '')]
    if WHISPER_MODEL and '.en' not in os.path.basename(WHISPER_MODEL):
        models.append(WHISPER_MODEL)
    for name in ('base', 'base-q5_1', 'base-q8_0', 'tiny', 'tiny-q5_1', 'tiny-q8_0', 'small-q5_1', 'small'):
        models.append(f'{home}/models/ggml-{name}.bin')
    return next((m for m in models if m and os.path.isfile(m) and os.path.getsize(m) > 1_000_000), None)


WHISPER_MODEL_MULTI = _find_multi()


def language_setting():
    try:
        import brightly_state
        return (brightly_state.get_state().s.get('language') or {}).get('hear', 'auto') or 'auto'
    except Exception:
        return os.environ.get('WHISPER_LANG', 'en')


def model_for(hear):
    """(model path, whisper -l value, note) for Settings > Language > hear ('en', 'auto' or a code)."""
    if hear == 'en' or not WHISPER_MODEL_MULTI:
        note = None if hear == 'en' else ('only English: no multilingual whisper model yet (Settings > Language '
                                          'shows the download block)')
        return WHISPER_MODEL, 'en', note
    return WHISPER_MODEL_MULTI, hear, None


def whisper_status():
    hear = language_setting()
    if WHISPER_BIN and WHISPER_MODEL and hear != 'en':
        m, l, note = model_for(hear)
        if note:
            return f'ok ({os.path.basename(m)}, {note})'
        return f'ok ({os.path.basename(m)}, language: {"any" if l == "auto" else l})'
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


_DETECTED = re.compile(r"auto-detected language:\s*([a-z]{2,3})\s*\(p\s*=\s*([0-9.]+)\)")


def loudness_db(wav_path):
    """How loud the speech was: dB below full scale of the loudest 0.3 s (about -12 = shouting into it, -30 = normal
    talk a metre away, -45 = quiet). None if unreadable."""
    try:
        with wave.open(wav_path, 'rb') as w:
            if w.getsampwidth() != 2:
                return None
            rate, n = w.getframerate() or RATE, w.getnframes()
            data = array.array('h', w.readframes(min(n, rate * 20)))
            ch = w.getnchannels() or 1
        if ch > 1:
            data = data[::ch]
        step = max(1, int(rate * 0.3))
        best = 0.0
        for i in range(0, max(1, len(data) - step + 1), max(1, step // 2)):
            part = data[i:i + step]
            if part:
                rms = math.sqrt(sum(x * x for x in part[::4]) / max(1, len(part[::4])))
                best = max(best, rms)
        return round(20 * math.log10(best / 32768.0), 1) if best > 0 else -90.0
    except Exception:
        return None


def transcribe(wav_path, timeout=60, hear=None):
    """Return (text, seconds_taken, error). text is '' if nothing was understood.
    LAST_STT then also says the language ('lang') whisper heard and how loud it was ('loud_db')."""
    t0 = time.time()
    dur = _wav_seconds(wav_path)
    hear = hear or language_setting()
    cloud_err = None
    if CLOUD_HEAR is not None and dur > 0.3:
        try:
            with open(wav_path, 'rb') as f:
                text = CLOUD_HEAR(f.read(), hear)
            if text is None:                   # not used now (offline, switched off): whisper
                raise LookupError('not used')
            text = re.sub(r'\[[^\]]*\]|\([^)]*\)', '', ' '.join(str(text or '').split())).strip().strip('"')
            took = time.time() - t0
            try:
                import brightly_lang
                heard = brightly_lang.detect(text) if text else None
            except Exception:
                heard = None
            LAST_STT.update({'t': time.time(), 'audio_s': round(dur, 1), 'took_s': round(took, 2), 'fast': 'online',
                             'model': 'online AI', 'lang': heard, 'lang_p': None, 'loud_db': loudness_db(wav_path),
                             'text': text[:200], 'backup': None})
            return text, took, None
        except LookupError:
            pass
        except Exception as e:
            cloud_err = str(e)[:120]
            print(f"  [ears] online hearing failed ({cloud_err}): using whisper", flush=True)
    if not WHISPER_BIN or not WHISPER_MODEL:
        return '', time.time() - t0, whisper_status()
    fast = whisper_args(dur)
    model, lang, _ = model_for(hear)
    # The English word list helps English; with other languages it would push whisper to English
    prompt = WHISPER_PROMPT if lang == 'en' else 'Rover, Brightly.'
    base = [WHISPER_BIN, '-m', model, '-f', wav_path, '-l', lang, '-nt', '-np',
            '-t', str(min(4, os.cpu_count() or 4)), '--prompt', prompt]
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
    m = _DETECTED.search(r.stderr or '')
    heard = m.group(1) if m else (lang if lang != 'auto' else None)
    LAST_STT.update({'t': time.time(), 'audio_s': round(dur, 1), 'took_s': round(took, 2),
                     'fast': ' '.join(fast) or 'off', 'model': os.path.basename(model),
                     'lang': heard, 'lang_p': float(m.group(2)) if m else None, 'loud_db': loudness_db(wav_path),
                     'text': text[:200], 'backup': cloud_err})
    return text, took, None


def write_wav(path, pcm_bytes, rate=RATE):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm_bytes)


OVERHEARD = []                 # fn(text, to_me, source): sentences not meant for the robot (the brain's social sense)


def overheard(text, source='tablet'):
    for fn in list(OVERHEARD):
        try:
            fn(text, False, source)
        except Exception as e:
            print(f"  [ears] overheard hook: {e}", flush=True)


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


def capture_cards():
    """Sound cards that can record (a microphone): [{'card': 3, 'id': 'Device', 'name': 'USB PnP Sound Device',
    'usb': True, 'device': 'plughw:CARD=Device,DEV=0'}]. Read from /proc/asound (no arecord needed)."""
    out = []
    for d in sorted(glob.glob('/proc/asound/card[0-9]*')):
        try:
            num = int(re.sub(r'\D', '', os.path.basename(d)))
            pcms = sorted(glob.glob(os.path.join(d, 'pcm*c')))
            if not pcms:
                continue                                   # playback only (speaker, HDMI)
            cid = open(os.path.join(d, 'id')).read().strip()
            name = cid
            try:
                for line in open('/proc/asound/cards'):
                    m = re.match(r'\s*(\d+)\s+\[[^\]]*\]:\s*(.*)', line)
                    if m and int(m.group(1)) == num:
                        name = m.group(2).strip()
            except OSError:
                pass
            dev = int(re.sub(r'\D', '', os.path.basename(pcms[0]).replace('c', '')) or 0)
            usb = os.path.exists(os.path.join(d, 'usbid')) or 'usb' in name.lower()
            out.append({'card': num, 'id': cid, 'name': name, 'usb': usb, 'device': f'plughw:CARD={cid},DEV={dev}'})
        except (OSError, ValueError):
            continue
    return out


def resolve_device(device):
    """'auto' / 'default' / '' -> the first USB microphone (by its card NAME, which stays the same after a reboot,
    unlike the card number). Anything else is used as typed (e.g. plughw:3,0)."""
    d = str(device or '').strip()
    if d.lower() not in ('', 'auto', 'default'):
        return d
    cards = capture_cards()
    usb = [c for c in cards if c['usb']] or cards
    if usb:
        return usb[0]['device']
    return 'default'


def usb_chunks(device=USB_DEVICE, stop=None):
    device = resolve_device(device)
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


class Meter:
    """How loud the microphone is now, the room's background noise and the loudness that counts as speech."""
    def __init__(self, fixed=None):
        self.fixed = THRESHOLD if fixed is None else int(fixed or 0)
        self.recent = []               # RMS of the last ~10 s of chunks (while nobody speaks)
        self.noise = None
        self.level = 0                 # loudest chunk in the last half second
        self._lvl_t = 0.0
        self.peak_speech = 0           # loudest chunk of the last sentence (to check the mic's volume)

    def threshold(self):
        if self.fixed > 0:
            return self.fixed
        if self.noise is None:
            return 900
        return int(max(AUTO_MIN, min(AUTO_MAX, self.noise * AUTO_TIMES)))

    def add(self, rms, speaking):
        now = time.time()
        if rms >= self.level or now - self._lvl_t > 0.5:
            self.level, self._lvl_t = rms, now
        if speaking:
            self.peak_speech = max(self.peak_speech, rms)
            return
        self.recent.append(rms)
        if len(self.recent) > 320:
            del self.recent[:len(self.recent) - 320]
        if len(self.recent) >= 30 and len(self.recent) % 15 == 0:
            q = sorted(self.recent)
            self.noise = q[len(q) // 4]          # the quieter quarter = the background

    def status(self):
        return {'level': self.level, 'noise': self.noise, 'threshold': self.threshold(),
                'auto': self.fixed <= 0, 'peak_speech': self.peak_speech}


def utterances(chunks, is_busy=lambda: False, meter=None):
    """Cut a stream of PCM chunks into utterances (bytes) with a loudness detector."""
    meter = meter or Meter()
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
        rms = _rms(chunk)
        loud = rms > meter.threshold()
        meter.add(rms, speaking or loud)
        if not speaking:
            pre.append(chunk)
            while sum(map(len, pre)) > pre_max:
                pre.pop(0)
            loud_run = loud_run + 1 if loud else 0
            if loud_run >= START_CHUNKS:
                speaking = True
                meter.peak_speech = rms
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
# Whisper writes these for noise / silence: never an instruction.
PHANTOM_PHRASES = {'', 'you', 'thank you', 'thanks', 'thank you very much', 'thanks for watching', 'bye', 'okay',
                   'the end', 'subtitles by the amaraorg community', 'music', 'applause', 'so', 'silence'}


class Ears:
    def __init__(self, source, on_instruction, is_busy=lambda: False, device=None, answer_all=None, threshold=None):
        self.source = source
        self.device = device or USB_DEVICE
        self.device_used = None
        self.on_instruction = on_instruction
        self.is_busy = is_busy
        # answer_all: fn() -> True = everything it hears is for the robot (no "Rover" needed), like the tablet
        self.answer_all = answer_all or (lambda: False)
        self.meter = Meter(threshold)
        self.last_heard = None         # for the portal's telemetry
        self.heard_n = 0
        self.state = 'starting'
        self.error = None
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()

    def status(self):
        out = {'source': self.source, 'state': self.state, 'error': self.error, 'device': self.device,
               'device_used': self.device_used, 'answer_all': bool(self.answer_all()), 'heard_n': self.heard_n,
               'last_heard': self.last_heard, 'wake_words': WAKE_WORDS}
        out.update(self.meter.status())
        return out

    def _run(self):
        if not WHISPER_BIN or not WHISPER_MODEL:
            if CLOUD_HEAR is None:
                self.error = whisper_status()
                self.state = 'error'
                print(f"  [ears] disabled: {self.error}", flush=True)
                return
        while not self._stop.is_set():
            try:
                if self.source == 'udp':
                    chunks = udp_chunks(stop=self._stop)
                else:
                    self.device_used = resolve_device(self.device)
                    chunks = usb_chunks(self.device_used, stop=self._stop)
                self.state = 'listening'
                self.error = None
                for pcm in utterances(chunks, self.is_busy, self.meter):
                    if self._stop.is_set():
                        break
                    self._handle(pcm)
            except Exception as e:
                self.error = str(e)
                self.state = 'error'
                print(f"  [ears] {e}; trying again in 5 s", flush=True)
                self._stop.wait(5)
        self.state = 'off'
        print(f"  [ears] {self.source} microphone stopped", flush=True)

    def _handle(self, pcm):
        path = '/dev/shm/brightly_ears.wav' if os.path.isdir('/dev/shm') else '/tmp/brightly_ears.wav'
        write_wav(path, pcm)
        self.state = 'hearing'
        try:
            text, took, err = transcribe(path)
        finally:
            self.state = 'listening'
        if err:
            self.error = err
            print(f"  [ears] {err}", flush=True)
            return
        if not text or re.sub(r'[^a-z ]', '', text.lower()).strip() in PHANTOM_PHRASES:
            return
        self.heard_n += 1
        command = strip_wake_word(text)
        why = None
        if command is None and self.answer_all():
            command = text.strip()                         # answer-everything mode: no wake word needed
        elif command is None:
            why = 'no wake word: start with "Rover, ..." (or switch on "Answer everything it hears")'
        self.last_heard = {'t': time.time(), 'text': text, 'command': command, 'took_s': round(took, 1),
                           'ignored': why}
        if command is None:
            print(f"  [ears] heard (no wake word, ignored): {text}", flush=True)
            overheard(text, 'ears')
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
    if src in ('mics', 'list'):
        cards = capture_cards()
        for c in cards:
            print(f"card {c['card']}: {c['name']}{'  (USB)' if c['usb'] else ''}  ->  {c['device']}")
        print(f"auto picks: {resolve_device('auto')}" if cards else "NO MICROPHONE FOUND (is it plugged in? arecord -l)")
        sys.exit(0)
    if src == 'level':
        # python3 ~/brightly_ears.py level [device]: a loudness bar for 15 s (robot program stopped, or another mic)
        dev = resolve_device(sys.argv[2] if len(sys.argv) > 2 else 'auto')
        import shutil
        if not shutil.which('arecord'):
            print("arecord is missing: sudo apt install -y alsa-utils")
            sys.exit(1)
        if not capture_cards() and dev == 'default':
            print("NO USB MICROPHONE FOUND (is it plugged in? try another USB port; arecord -l)")
            sys.exit(1)
        test = subprocess.run(['arecord', '-q', '-D', dev, '-f', 'S16_LE', '-r', '16000', '-c', '1', '-d', '1',
                               '/dev/null'], capture_output=True, text=True, timeout=10)
        if test.returncode != 0:
            err = (test.stderr or '').strip().splitlines()[-1:] or ['?']
            print(f"the mic {dev} can't record: {err[0]}")
            if 'busy' in err[0].lower():
                print("It is busy: the robot program is using it. Stop the robot (Ctrl+C in its window), then try again.")
            sys.exit(1)
        meter = Meter()
        print(f"mic: {dev}  -- stay quiet 3 s, then talk normally from 1 m away (15 s)")
        end = time.time() + 15
        for chunk in usb_chunks(dev):
            r = _rms(chunk)
            meter.add(r, r > meter.threshold() and meter.noise is not None)
            if int(time.time() * 4) != int((time.time() - 0.032) * 4):
                bar = '#' * min(50, r // 80)
                print(f"\r{r:5d} {bar:<50} speech from {meter.threshold()} (background {meter.noise})", end='', flush=True)
            if time.time() > end:
                break
        print(f"\nloudest talking: {meter.peak_speech}.  Under 600 = the mic is too quiet: raise its volume "
              f"(alsamixer, F6, pick the USB card, F4 = capture).")
        sys.exit(0)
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

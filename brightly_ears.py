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

How listening works: a simple loudness detector finds where speech starts and ends, a voice check drops sounds
with no voice in them (keyboard taps, clicks, knocks: a voice has a pitch, a tap has none), the clip is
written down by the online AI (Gemini: any language, and it says WHICH language, so the answer and the voice
follow it) with whisper.cpp on the Pi as the backup, and if it contains the wake word ("rover" or "brightly" by
default) the rest of the sentence is handed to the brain as an instruction, exactly as if it was typed. A lone
"Rover" makes the robot answer "Yes?" and take the next sentence. While the robot itself is talking, the ears
ignore sound (so it doesn't hear itself). An overloaded (clipping) USB mic is turned down by itself.

Test on its own (robot program stopped; prints what it hears, does not move anything):
  python3 ~/brightly_ears.py test     # say ONE sentence: shows loudness, clipping, what online AI + whisper heard
  python3 ~/brightly_ears.py volume   # the mic's recording volume  (volume 60% = set it)
  python3 ~/brightly_ears.py udp      # or: usb   or: file some.wav
  python3 ~/brightly_ears.py mics     # which microphones the Pi has (and which one 'auto' picks)
  python3 ~/brightly_ears.py level    # a loudness bar: is the mic loud enough? does it clip?

Settings (environment variables, all optional):
  WHISPER_BIN    path to whisper-cli   (default: found under ~/whisper.cpp)
  WHISPER_MODEL  path to a ggml model  (default: base.en, else tiny.en, else any in ~/whisper.cpp/models)
  EARS_PORT      UDP port for the ESP32 stream (default 5005)
  EARS_USB_DEVICE  arecord device, e.g. plughw:3,0 (default: "auto" = the first USB microphone found)
  EARS_WAKE      comma-separated wake words (default "rover,brightly,bright"); set to "" to accept everything
  EARS_THRESHOLD loudness (RMS) that counts as speech (default 0 = automatic: a few times the room's
                 background noise; a number like 900 = fixed, raise it in a noisy room)
  EARS_AUTO_VOLUME  0 = never change the USB mic's volume (default 1: down when it clips, up when very quiet)
  HEAR_TIMEOUT_S    longest wait for the online AI per sentence (default 5)
  EARS_WHISPER_AFTER_S  whisper also starts when the online AI has not answered after this long (default 2)
  EARS_END_SILENCE  seconds of quiet that end a sentence (default 0.8)
  EARS_VOICE_CHECK  0 = no voice check: every loud sound is written down (default 1; also in Settings)
"""
import array
import glob
import itertools
import math
import operator
import os
import queue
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
# How the online AI / whisper sometimes write the name (and how it looks in other scripts). Only used when the
# wake words are the normal ones.
WAKE_SPELLINGS = ['rover', 'rovar', 'rova', 'roover', 'rowver', 'grover', 'brightly', 'brightley', 'brightlee',
                  'brightli', 'bright', 'रोवर', 'रोवार', 'ரோவர்', 'ரோவர', 'రోవర్', 'ರೋವರ್', 'റോവർ', 'রোভার', 'ब्राइटली']
FILLER_WORDS = {'hey', 'hi', 'ok', 'okay', 'um', 'uh', 'hmm', 'hm', 'yo', 'oh', 'and', 'so', 'please', 'hallo', 'he'}
WAKE_WAIT_S = 8.0                  # after a lone "Rover": the next sentence within this long is for the robot
START_CHUNKS = 3                   # this many loud 32 ms chunks in a row = speech started
MIN_LOUD_S = 0.25                  # less loud audio than this in a clip = a click or bump, ignored
END_SILENCE_S = float(os.environ.get('EARS_END_SILENCE', '0.8'))   # this much quiet = speech ended
KEEP_AFTER_S = 0.35                # quiet kept after the last loud part (the rest of the end-pause is cut off)
MAX_UTTERANCE_S = 12
PRE_ROLL_S = 0.5                   # keep audio from before the start (soft first sounds like the "R" of Rover)
CHUNK_SAMPLES = 512                # 32 ms
# Voice check (KK: "it is thinking that my keyboard tap is actually a voice"): loudness alone lets taps, clicks and
# knocks through. A voice has a pitch: its sound repeats itself every 2-15 ms and stays steady for a while; a tap
# rings and dies away within a few milliseconds. A sound only counts as speech when it has VOICE_RUN voiced pieces in
# a row (two loud 32 ms chunks each, so ~100 ms of a vowel). Tested on recordings: keyboard typing 0 of 19 clips
# let through, sentences 12 of 12 kept, single short words 17 of 19 kept. Whispering has no pitch: it is ignored.
VOICE_CHECK = os.environ.get('EARS_VOICE_CHECK', '1') != '0'   # Settings can switch it off too
VOICE_MIN = 0.7                    # each piece repeats itself at least this well (0..1; a vowel ~0.8-0.99)
VOICE_PEAK = 0.85                  # ... and one of them at least this well
VOICE_STEADY = 0.25                # quietest / loudest quarter of a piece: a tap starts or dies away inside it
VOICE_STEADY_PEAK = 0.4            # ... and one of them at least this steady
VOICE_RUN = 2
VOICE_LAGS = (8, 60)               # pitch periods at 4 kHz: 500 Hz (a child's voice) .. 67 Hz (a deep voice)
CLIP_LEVEL = 32000                 # a sample this big = the mic is overloaded (distorted sound is hard to understand)
# Online hearing gets this long before whisper also starts (both run; the first good answer wins, online preferred)
WHISPER_AFTER_S = float(os.environ.get('EARS_WHISPER_AFTER_S', '2.0'))
ONLINE_WAIT_S = float(os.environ.get('EARS_ONLINE_WAIT_S', '4.0'))  # after this, whisper's answer is used if ready
# Words the robot is likely to hear; helps whisper pick the right spelling.
WHISPER_PROMPT = ("Rover, Brightly. Move forward, go back, turn left, turn right, stop, spin, "
                  "come here, what do you see, look around, volume up, volume down. "
                  "Principal, vice principal, headmaster, teacher, staff room, office, admission, fees, library, "
                  "canteen, classroom, laboratory, timetable, exam, parents, school.")

# Online hearing (KK: whisper on the Pi misheard "principal"): when the brain sets CLOUD_HEAR (Gemini, internet up,
# Settings > Languages > "Hear with the online AI"), each sentence goes there first; whisper is the backup.
# fn(wav_bytes, hear) -> the AI's answer ('LANG: de / TEXT: ...', or just the words) or None (not used now);
# raises on a problem.
CLOUD_HEAR = None
HEAR_STATUS = None             # fn() -> online hearing's health for the console (set by the brain)
CLOUD_HEAR_PROMPT = (
    "Listen to this audio clip and write down exactly what the person says. They are talking to a school greeter "
    "robot whose name is 'Rover' (also 'Brightly'), so school words are likely (principal, vice principal, "
    "admission, fees, library, office, staff room, canteen, classroom, exam). They may speak ANY language (English, "
    "German, Hindi, Tamil, Telugu, Spanish, French, ...) or mix two. Write each word in the language and script it "
    "was spoken in (German as German, Hindi in Devanagari, Tamil in Tamil script, English words as English), but "
    "always write the robot's name as 'Rover' or 'Brightly' in English letters. Do NOT answer, translate, correct "
    "or explain.\n"
    "Reply with exactly two lines:\n"
    "LANG: <the language spoken, as a two-letter ISO 639-1 code such as en, de, hi, ta, es; none if nobody speaks>\n"
    "TEXT: <the spoken words; [silence] if nobody speaks>")
HEAR_TIMEOUT_S = float(os.environ.get('HEAR_TIMEOUT_S', '5'))   # the online AI's longest wait for one sentence


def hear_prompt(hear='auto'):
    """The online AI's instructions for one sentence; hear = Settings > Language > hear ('auto' or a code)."""
    if hear and hear not in ('auto', ''):
        try:
            import brightly_lang
            return CLOUD_HEAR_PROMPT + f"\nThe person most likely speaks {brightly_lang.name(hear)}."
        except Exception:
            pass
    return CLOUD_HEAR_PROMPT


ISO_FIX = {'iw': 'he', 'in': 'id', 'ji': 'yi', 'nb': 'no', 'nn': 'no', 'jw': 'jv', 'fil': 'tl', 'zh-cn': 'zh',
           'zh-tw': 'zh', 'cmn': 'zh', 'eng': 'en', 'deu': 'de', 'ger': 'de', 'hin': 'hi', 'tam': 'ta', 'tel': 'te',
           'spa': 'es', 'fra': 'fr', 'fre': 'fr'}
NO_LANG = {'', 'none', 'unknown', 'und', 'n/a', 'na', 'null', 'silence', 'zxx', 'xx'}


def clean_heard(text):
    """Remove what is not spoken words: [silence], (laughs), quotes, markdown marks."""
    t = ' '.join(str(text or '').split())
    t = re.sub(r'\[[^\]]*\]|\([^)]*\)', '', t)
    t = t.replace('**', '').replace('`', '')
    return t.strip().strip('"“”\'').strip()


def parse_heard(reply):
    """The online AI's answer -> (words, language code or None). Takes 'LANG: de\\nTEXT: Wo ist ...' and also a
    plain sentence (an AI that ignored the format), never throws."""
    raw = str(reply or '').strip()
    raw = re.sub(r'^```[a-z]*\s*|\s*```$', '', raw)
    lang = None
    m = re.search(r'(?i)\blang(?:uage)?\s*\**\s*[:=]\s*\**\s*([A-Za-z_-]{2,8})\b', raw)
    if m:
        code = m.group(1).lower().replace('_', '-')
        if code not in NO_LANG:
            code = ISO_FIX.get(code, code)
            code = ISO_FIX.get(code.split('-')[0], code.split('-')[0])
            lang = code if 2 <= len(code) <= 3 else None
    t = re.search(r'(?is)\btext\s*\**\s*[:=]\s*(.*)$', raw)
    if t:
        text = t.group(1)
    else:
        text = re.sub(r'(?im)^\W*lang(?:uage)?\s*\**\s*[:=].*$', '', raw)
    text = clean_heard(text)
    if not text:
        lang = None
    return text, lang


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


class _Whisper:
    """whisper.cpp working on one clip in the background (so online hearing and whisper can run at the same time)."""
    def __init__(self, wav_path, dur, hear, timeout):
        self.fast = whisper_args(dur)
        self.model, self.lang, _ = model_for(hear)
        # The English word list helps English; with other languages it would push whisper to English
        prompt = WHISPER_PROMPT if self.lang == 'en' else 'Rover, Brightly.'
        self.base = [WHISPER_BIN, '-m', self.model, '-f', wav_path, '-l', self.lang, '-nt', '-np',
                     '-t', str(min(4, os.cpu_count() or 4)), '--prompt', prompt]
        self.end = time.time() + timeout
        self.proc = None
        self.result = None             # (text, lang, lang_p, error)
        self._start(self.base + self.fast)

    def _start(self, cmd):
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        except OSError as e:
            self.result = ('', None, None, f'whisper failed to start: {e}')

    def poll(self):
        """None while it works; then (text, lang, lang_p, error)."""
        if self.result is not None:
            return self.result
        if self.proc.poll() is None:
            if time.time() > self.end:
                self.kill()
                self.result = ('', None, None, 'whisper timed out')
            return self.result
        out, err = self.proc.communicate()
        if self.proc.returncode != 0 and self.fast:     # an option this build doesn't like: once more the plain way
            self.fast = []
            self._start(self.base)
            return self.result
        if self.proc.returncode != 0:
            last = ((err or '').strip().splitlines() or [f'exit {self.proc.returncode}'])[-1]
            self.result = ('', None, None, f'whisper error: {last[:200]}')
            return self.result
        text = clean_heard(out)                          # [BLANK_AUDIO], (wind), ...
        m = _DETECTED.search(err or '')
        self.result = (text, m.group(1) if m else (self.lang if self.lang != 'auto' else None),
                       float(m.group(2)) if m else None, None)
        return self.result

    def kill(self):
        try:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(timeout=2)
        except Exception:
            pass


def _note_stt(info, **facts):
    """LAST_STT: the latest transcription, for the console and the brain (one update, no empty moment)."""
    out = {'t': time.time(), 'clip_pct': None, 'peak': None, 'mic_volume': None, 'source': None}
    out.update(facts)
    out.update(info or {})
    LAST_STT.update(out)


def _ask_online(wav_bytes, hear, box):
    try:
        r = CLOUD_HEAR(wav_bytes, hear)
        if r is None:
            box['unused'] = True                         # not used now (offline, switched off)
        else:
            box['reply'] = r
    except Exception as e:
        box['error'] = str(e)[:160]
    finally:
        box['t'] = time.time()
        box['done'].set()


def transcribe(wav_path, timeout=60, hear=None, info=None):
    """Return (text, seconds_taken, error). text is '' if nothing was understood.

    Online hearing (Gemini) goes first. If it has not answered after WHISPER_AFTER_S (2 s), whisper starts too
    and the first good answer is used (online preferred until ONLINE_WAIT_S, 4 s): a slow internet costs ~1-2 s, not
    a 6 s wait plus whisper. If online fails, whisper's answer is used at once.
    LAST_STT then also says the language ('lang', and 'lang_sure' when the online AI heard it from the voice
    itself), which engine wrote it ('engine') and how loud it was ('loud_db'). info: extra facts for LAST_STT
    (the robot mic adds clipping, volume)."""
    t0 = time.time()
    dur = _wav_seconds(wav_path)
    hear = hear or language_setting()
    box, cloud_err = None, None
    if CLOUD_HEAR is not None and dur > 0.3:
        try:
            with open(wav_path, 'rb') as f:
                wav = f.read()
            box = {'done': threading.Event()}
            threading.Thread(target=_ask_online, args=(wav, hear, box), daemon=True, name='hear-online').start()
        except OSError as e:
            cloud_err = str(e)[:160]
    can_whisper = bool(WHISPER_BIN and WHISPER_MODEL)
    w, waited = None, None
    try:
        while True:
            el = time.time() - t0
            if box is not None and box['done'].is_set():
                if 'reply' in box:
                    text, lang = parse_heard(box['reply'])
                    sure = bool(lang)
                    if not lang and text:
                        try:
                            import brightly_lang
                            lang = brightly_lang.detect(text)
                        except Exception:
                            lang = None
                    took = box['t'] - t0
                    _note_stt(info, audio_s=round(dur, 1), took_s=round(took, 2), fast='online', model='online AI',
                              engine='online', lang=lang, lang_sure=sure, lang_p=None,
                              loud_db=loudness_db(wav_path), text=text[:200], backup=None, whisper_too=w is not None)
                    return text, took, None
                if 'error' in box:
                    cloud_err = box['error']
                    print(f"  [ears] online hearing failed ({cloud_err}): using whisper", flush=True)
                box = None
            if w is None and can_whisper and (box is None or el >= WHISPER_AFTER_S):
                w = _Whisper(wav_path, dur, hear, timeout)
            if w is not None and w.poll() is not None:
                text, lang, lang_p, err = w.result
                if box is None or (el >= ONLINE_WAIT_S and not err):     # whisper failed: online may still come
                    took = time.time() - t0
                    if err:
                        return '', took, err if not cloud_err else f'{err} (online hearing: {cloud_err})'
                    if box is not None:
                        cloud_err = cloud_err or f'online AI slower than {ONLINE_WAIT_S:g} s'
                    _note_stt(info, audio_s=round(dur, 1), took_s=round(took, 2), fast=' '.join(w.fast) or 'off',
                              model=os.path.basename(w.model), engine='whisper', lang=lang, lang_sure=False,
                              lang_p=lang_p, loud_db=loudness_db(wav_path), text=text[:200], backup=cloud_err,
                              whisper_too=True)
                    return text, took, None
            if box is None and w is None:                # no online hearing now and no whisper
                return '', time.time() - t0, (whisper_status() if not cloud_err else
                                              f'online hearing failed ({cloud_err}) and {whisper_status()}')
            if el > timeout + 10:
                return '', time.time() - t0, 'hearing timed out'
            time.sleep(0.03)
    finally:
        if w is not None:
            w.kill()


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


def _wake_list():
    words = list(WAKE_WORDS)
    if set(WAKE_WORDS) <= {'rover', 'brightly', 'bright'}:        # the normal names: also their usual misspellings
        words += [w for w in WAKE_SPELLINGS if w not in words]
    return words


def split_wake(text):
    """'Rover, turn left please' -> (True, 'turn left please'); 'Hey Rover.' -> (True, '') = only the name was said;
    'turn left' -> (False, 'turn left'). With no wake words at all everything counts as (True, text)."""
    t = str(text or '').strip()
    if not WAKE_WORDS:
        return True, t
    low = t.lower()
    best = None
    for w in _wake_list():
        m = re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)[\s,.!?:;।-]*', low)
        if m and (best is None or m.start() < best.start()):
            best = m
    if best is None:
        return False, t
    before = t[:best.start()]
    if all(x in FILLER_WORDS for x in re.findall(r'\w+', before.lower())):
        before = ''                                   # "Okay Rover, stop!" -> "stop!"
    rest = (before.rstrip(' ,;:-') + ' ' + t[best.end():]).strip().lstrip(',.!?;:-। ').rstrip(' ,;:-')
    if all(x in FILLER_WORDS for x in re.findall(r'\w+', rest.lower())):
        rest = ''                                     # "Hey Rover", "Okay Rover": only the name
    return True, rest


def strip_wake_word(text):
    """'Rover, turn left please' -> 'turn left please'. Returns None if no wake word (or only the name)."""
    found, rest = split_wake(text)
    return (rest or None) if found else None


def is_phantom(text, online=None):
    """True for what whisper writes for plain noise ('thank you', 'you', German TV subtitles...): never a question.
    online=True (the online AI wrote it): only empty / noise words count, a real "Thank you" is answered.
    online=None: from the latest transcription. Works for every script (before session 14 a Hindi or Tamil
    sentence counted as 'nothing' here and was dropped)."""
    norm = ' '.join(re.sub(r'[^\w ]+', ' ', str(text or '').lower()).split())
    if online is None:
        online = LAST_STT.get('engine') == 'online' and LAST_STT.get('text', '')[:60] == str(text or '')[:60]
    return norm in NOISE_WORDS if online else (not norm or norm in PHANTOM_PHRASES)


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


def voice_facts(pcm):
    """(repeats, steady) of a short piece of sound (two chunks, ~64 ms).

    steady: the quietest quarter's energy / the loudest quarter's (a vowel ~0.3-1; a tap that starts or dies away
    inside the piece ~0). repeats: how well the sound repeats itself at a voice's pitch, 0..1 (a vowel 0.8-0.99,
    a tap, rustle or hiss much less). Pure Python: about 1-3 ms on a Pi 4, only for loud sound."""
    a = array.array('h', pcm[:len(pcm) // 2 * 2])
    n = len(a) // 4 * 4
    if n < 4 * 2 * VOICE_LAGS[1]:
        return 0.0, 0.0
    add, mul = operator.add, operator.mul
    d = list(map(add, map(add, a[0:n:4], a[1:n:4]), map(add, a[2:n:4], a[3:n:4])))   # 4 kHz (and a low-pass)
    N = len(d)
    mean = sum(d) // N
    d = [x - mean for x in d]
    sq = list(map(mul, d, d))
    q = N // 4
    quarters = [sum(sq[i * q:(i + 1) * q]) for i in range(4)]
    top = max(quarters)
    if top <= 0:
        return 0.0, 0.0
    steady = min(quarters) / top
    if steady < VOICE_STEADY:
        return 0.0, steady             # not steady: no need to look for a pitch
    acc = [0]
    acc.extend(itertools.accumulate(sq))
    best = 0.0
    for lag in range(VOICE_LAGS[0], VOICE_LAGS[1] + 1):
        e = acc[N - lag] * (acc[N] - acc[lag])
        if e <= 0:
            continue
        s = sum(map(mul, d[:N - lag], d[lag:]))
        if s > 0:
            r = s / math.sqrt(e)
            if r > best:
                best = r
    return best, steady


class Meter:
    """How loud the microphone is now, the room's background noise and the loudness that counts as speech."""
    def __init__(self, fixed=None):
        self.fixed = THRESHOLD if fixed is None else int(fixed or 0)
        self.recent = []               # RMS of the last ~10 s of chunks (while nobody speaks)
        self.noise = None
        self.level = 0                 # loudest chunk in the last half second
        self._lvl_t = 0.0
        self.peak_speech = 0           # loudest chunk of the last sentence (to check the mic's volume)
        self.voice_check = VOICE_CHECK  # True/False or fn() -> bool: only sounds with a voice in them are speech
        self.last_voice = None         # the last sentence's voice check: {'voiced_s', 'best'}
        self.last_reject = None        # the last sound that was ignored (no voice in it): for the console
        self.rejected_n = 0
        self._said_reject = 0.0

    def voice_on(self):
        v = self.voice_check
        try:
            return bool(v() if callable(v) else v)
        except Exception:
            return True

    def reject(self, seconds, why):
        """A loud sound with no voice in it (taps, clicks, knocks): it is not sent to be written down."""
        now = time.time()
        self.rejected_n += 1
        self.last_reject = {'t': now, 'seconds': round(seconds, 1), 'why': why, 'n': self.rejected_n}
        if now - self._said_reject > 30:
            self._said_reject = now
            print(f"  [ears] ignored a sound with no voice in it ({seconds:.1f} s: {why})", flush=True)

    def threshold(self):
        if self.fixed > 0:
            return self.fixed
        if self.noise is None:
            return 900
        return int(max(AUTO_MIN, min(AUTO_MAX, self.noise * AUTO_TIMES)))

    def add(self, rms, speaking, in_sentence=None):
        """speaking: loud or inside a sentence (not the background); in_sentence: inside a sentence (its peak)."""
        now = time.time()
        if rms >= self.level or now - self._lvl_t > 0.5:
            self.level, self._lvl_t = rms, now
        if speaking:
            if speaking if in_sentence is None else in_sentence:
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
                'auto': self.fixed <= 0, 'peak_speech': self.peak_speech, 'voice_check': self.voice_on(),
                'last_reject': self.last_reject, 'rejected_n': self.rejected_n}


def utterances(chunks, is_busy=lambda: False, meter=None):
    """Cut a stream of PCM chunks into utterances (bytes) with a loudness detector.

    chunks: bytes, or (bytes, busy) pairs from the Ears' reader thread: busy = the robot was talking when that
    sound was RECORDED (asking is_busy() when it is read can be seconds late). b'' = no sound came for ~1 s (UDP).
    Time is counted in sound, not on the clock, so sound that waited in a buffer is cut the same way. The end
    pause is cut down to KEEP_AFTER_S (less to send, less for whisper)."""
    meter = meter or Meter()
    pre = []
    pre_max = int(PRE_ROLL_S * RATE * 2)
    keep_after = int(KEEP_AFTER_S * RATE) * 2
    buf = bytearray()
    loud_run = 0
    loud_total = 0
    speaking = False
    audio_t = 0.0                     # seconds of sound so far
    last_loud = 0.0
    end_of_loud = 0                   # where in buf the last loud chunk ends
    min_loud = int(MIN_LOUD_S * RATE / CHUNK_SAMPLES)
    prev, prev_loud = None, False     # the chunk before (a voice piece = two loud chunks)
    vrun = []                         # the voiced pieces in a row so far: (repeats, steady)
    voiced = False                    # this clip has a voice in it (VOICE_RUN voiced pieces in a row)
    voiced_n = 0                      # voiced pieces in this clip
    peak_before = 0

    def done():
        if loud_total < min_loud:
            return None
        if not voiced and meter.voice_on():
            meter.peak_speech = peak_before        # not a sentence: keep the last sentence's loudness
            meter.reject(loud_total * CHUNK_SAMPLES / float(RATE), 'taps, clicks or knocks: no voice in it')
            return None
        meter.last_voice = {'voiced_s': round(voiced_n * CHUNK_SAMPLES / float(RATE), 2), 'voice': voiced}
        return bytes(buf[:end_of_loud + keep_after])

    def voice_piece(chunk, loud):
        """Is this chunk (with the one before) a piece of a voice? Keeps count of voiced pieces in a row."""
        nonlocal prev, prev_loud, vrun
        piece = False
        if loud and prev_loud and prev is not None and meter.voice_on():
            rep, steady = voice_facts(prev + chunk)
            piece = rep >= VOICE_MIN and steady >= VOICE_STEADY
            vrun = vrun + [(rep, steady)] if piece else []
        else:
            vrun = []
        prev, prev_loud = chunk, loud
        last = vrun[-VOICE_RUN:]
        return piece, (len(last) >= VOICE_RUN and max(r for r, _ in last) >= VOICE_PEAK
                       and max(st for _, st in last) >= VOICE_STEADY_PEAK)

    for item in chunks:
        if isinstance(item, tuple):
            chunk, busy = item
        else:
            chunk, busy = item, is_busy()
        if busy:                       # robot is talking: drop what we hear
            buf.clear(); pre.clear(); loud_run = 0; speaking = False
            prev, prev_loud, vrun = None, False, []
            audio_t += len(chunk or b'') / (2.0 * RATE)
            continue
        if not chunk:
            prev, prev_loud, vrun = None, False, []
            audio_t += 1.0             # the UDP stream sends nothing for ~1 s: that is quiet
            if speaking and audio_t - last_loud > END_SILENCE_S:
                speaking = False
                clip = done()
                if clip:
                    yield clip
                buf.clear()
            continue
        audio_t += len(chunk) / (2.0 * RATE)
        rms = _rms(chunk)
        loud = rms > meter.threshold()
        meter.add(rms, speaking or loud, speaking)
        piece, run_ok = voice_piece(chunk, loud)
        if not speaking:
            pre.append(chunk)
            while sum(map(len, pre)) > pre_max:
                pre.pop(0)
            loud_run = loud_run + 1 if loud else 0
            if loud_run >= START_CHUNKS:
                speaking = True
                peak_before = meter.peak_speech
                meter.peak_speech = rms
                loud_total = loud_run
                last_loud = audio_t
                buf = bytearray(b''.join(pre))
                end_of_loud = len(buf)
                pre.clear()
                voiced, voiced_n = run_ok, len(vrun)
            continue
        buf += chunk
        voiced = voiced or run_ok
        voiced_n += piece
        if loud:
            last_loud = audio_t
            loud_total += 1
            end_of_loud = len(buf)
        if audio_t - last_loud > END_SILENCE_S or len(buf) > MAX_UTTERANCE_S * RATE * 2:
            speaking = False
            loud_run = 0
            clip = done()
            if clip:
                yield clip
            buf = bytearray()


# ───────────────────────── sound quality: overload (clipping) and the mic's volume ─────────────────────────
def clip_facts(pcm):
    """{'peak': biggest sample, 'clip_pct': % of samples at the limit (distorted), 'rms': loudness}."""
    a = array.array('h', pcm[:len(pcm) // 2 * 2])
    if not a:
        return {'peak': 0, 'clip_pct': 0.0, 'rms': 0}
    peak = max(max(a), -min(a))
    clipped = sum(1 for x in a if x >= CLIP_LEVEL or x <= -CLIP_LEVEL)
    rms = int(math.sqrt(sum(x * x for x in a[::2]) / max(1, len(a[::2]))))
    return {'peak': peak, 'clip_pct': round(100.0 * clipped / len(a), 3), 'rms': rms}


def louder(pcm, peak, target=16000, most=6.0):
    """A quiet sentence made louder (up to 6x) so whisper and the online AI hear it better. Never clips."""
    if peak <= 0 or peak >= target / 1.5:
        return pcm, 1.0
    gain = min(most, target / float(peak))
    a = array.array('h', pcm[:len(pcm) // 2 * 2])
    for i, x in enumerate(a):
        a[i] = max(-32767, min(32767, int(x * gain)))
    return a.tobytes(), round(gain, 1)


def card_of(device):
    """'plughw:CARD=Device,DEV=0' -> 'Device'; 'plughw:3,0' / 'hw:3' -> '3'; others -> None."""
    d = str(device or '')
    m = re.search(r'CARD=([^,]+)', d)
    if m:
        return m.group(1)
    m = re.match(r'(?:plug)?hw:(\d+)', d)
    return m.group(1) if m else None


def parse_mixer(text):
    """`amixer -c X scontents` -> the control that sets the mic's recording volume:
    {'name', 'min', 'max', 'value', 'pct', 'db', 'agc': True/False/None}. None if the card has no such control."""
    controls, cur = [], None
    for line in str(text or '').splitlines():
        m = re.match(r"Simple mixer control '([^']+)',(\d+)", line)
        if m:
            cur = {'name': m.group(1), 'index': int(m.group(2)), 'caps': '', 'min': None, 'max': None,
                   'value': None, 'pct': None, 'db': None, 'switch': None}
            controls.append(cur)
            continue
        if cur is None:
            continue
        line = line.strip()
        if line.startswith('Capabilities:'):
            cur['caps'] = line
        m = re.search(r'Capture\s+(-?\d+)\s*-\s*(-?\d+)', line) if line.startswith('Limits:') else None
        if m:
            cur['min'], cur['max'] = int(m.group(1)), int(m.group(2))
        elif line.startswith('Limits:') and 'cvolume' in cur['caps'] and 'pvolume' not in cur['caps']:
            m = re.search(r'(-?\d+)\s*-\s*(-?\d+)', line)
            if m:
                cur['min'], cur['max'] = int(m.group(1)), int(m.group(2))
        if re.match(r'(Mono|Front Left|Front Right|Left|Right)\s*:', line):
            cap = line.split('Capture', 1)[1] if 'Capture' in line else (line if 'pvolume' not in cur['caps'] else '')
            m = re.search(r'(-?\d+)\s*\[(\d+)%\](?:\s*\[(-?[\d.]+)dB\])?', cap)
            if m and cur['value'] is None:
                cur['value'], cur['pct'] = int(m.group(1)), int(m.group(2))
                cur['db'] = float(m.group(3)) if m.group(3) else None
            sw = re.search(r'\[(on|off)\]', cap or line)
            if sw:
                cur['switch'] = sw.group(1) == 'on'
    agc = next((c['switch'] for c in controls if 'gain control' in c['name'].lower() or c['name'].lower() == 'agc'),
               None)
    vols = [c for c in controls if 'cvolume' in c['caps'] and c['min'] is not None and c['value'] is not None]
    vols.sort(key=lambda c: (0 if 'mic' in c['name'].lower() else 1 if 'capture' in c['name'].lower() else 2))
    if not vols:
        return None
    c = vols[0]
    return {'name': c['name'], 'min': c['min'], 'max': c['max'], 'value': c['value'], 'pct': c['pct'],
            'db': c['db'], 'agc': agc}


class MicGain:
    """The USB mic's own recording volume (ALSA mixer). Cheap USB mics often record at full volume: talking at
    1 m then overloads them (clipped, distorted sound that whisper and the online AI misunderstand; KK's mic
    peaked at 9075 average loudness). Lowered a little when sentences clip, raised when they are very quiet.
    EARS_AUTO_VOLUME=0 switches this off."""
    def __init__(self, device):
        self.card = card_of(device)
        self.enabled = os.environ.get('EARS_AUTO_VOLUME', '1') != '0' and self.card is not None
        self.ctl = None
        self.note = None               # the last change, in words
        self._clips = 0
        self._quiet = 0
        self.read()

    def read(self):
        if self.card is None:
            return None
        try:
            r = subprocess.run(['amixer', '-c', self.card, 'scontents'], capture_output=True, text=True, timeout=3)
            self.ctl = parse_mixer(r.stdout) if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            self.ctl = None
        return self.ctl

    def set(self, value):
        c = self.ctl
        if not c:
            return False
        value = max(c['min'], min(c['max'], int(value)))
        old = c['value']
        for cmd in (['capture', str(value)], [str(value)]):    # 'capture' first: a mic control may also play
            try:
                subprocess.run(['amixer', '-c', self.card, '-q', 'sset', c['name']] + cmd,
                               capture_output=True, text=True, timeout=3)
            except (OSError, subprocess.SubprocessError):
                return False
            if self.read() is not None and self.ctl['value'] != old:
                return True
            if self.ctl is None:
                return False
        return False

    def after_sentence(self, facts):
        """Called with clip_facts() of each sentence: maybe change the volume. Returns the change in words."""
        c = self.ctl
        if not self.enabled or not c or c['max'] <= c['min']:
            return None
        span = c['max'] - c['min']
        step = max(1, int(round(span * 0.12)))
        floor = c['min'] + int(span * 0.3)              # never below 30 %: a deaf robot is worse
        if facts['clip_pct'] >= 0.05:
            self._clips += 1
            self._quiet = 0
        elif facts['peak'] < 2500:
            self._quiet += 1
            self._clips = 0
        else:
            self._clips = self._quiet = 0
        change = None
        if (facts['clip_pct'] >= 0.5 or self._clips >= 2) and c['value'] > floor:
            old = c['pct']
            if self.set(max(floor, c['value'] - step * (2 if facts['clip_pct'] >= 2 else 1))):
                change = f"mic was overloaded (clipping {facts['clip_pct']:.1f}%): its volume {old}% -> {self.ctl['pct']}%"
            self._clips = 0
        elif self._quiet >= 3 and c['value'] < c['max']:
            old = c['pct']
            if self.set(c['value'] + step):
                change = f"mic was very quiet: its volume {old}% -> {self.ctl['pct']}%"
            self._quiet = 0
        if change:
            self.note = {'t': time.time(), 'text': change}
            print(f"  [ears] {change}", flush=True)
        return change

    def status(self):
        c = self.ctl
        return None if not c else {'control': c['name'], 'pct': c['pct'], 'db': c['db'], 'agc': c['agc'],
                                   'auto': self.enabled, 'last_change': self.note}


# ───────────────────────── listener ─────────────────────────
# Whisper writes these for noise / silence: never an instruction.
PHANTOM_PHRASES = {'', 'you', 'thank you', 'thanks', 'thank you very much', 'thanks for watching', 'bye', 'okay',
                   'the end', 'subtitles by the amaraorg community', 'subtitles by the amara org community', 'music',
                   'applause', 'so', 'silence', 'blank audio', 'please subscribe', 'thank you for watching',
                   'untertitel im auftrag des zdf', 'untertitel im auftrag des zdf 2017',
                   'untertitel im auftrag des zdf 2018', 'untertitel im auftrag des zdf 2020',
                   'untertitel der amara org community', 'vielen dank', 'vielen dank fürs zuschauen',
                   'danke fürs zuschauen', 'bis zum nächsten mal', 'musik', 'applaus', 'sous titrage st 501',
                   'subtítulos realizados por la comunidad de amara org'}
NOISE_WORDS = {'', 'silence', 'blank audio', 'music', 'applause', 'musik', 'applaus', 'noise', 'inaudible',
               'unintelligible', 'no speech'}


class Ears:
    """The robot's own microphone. A reader thread keeps taking sound from the mic all the time and marks what was
    recorded while the robot talked (so it never answers itself, even when the brain was busy for seconds); the
    listener cuts sentences, checks the sound (overloaded? too quiet?), writes them down (online AI, whisper as the
    backup) and hands questions to the brain."""
    MAX_QUEUE_S = 30                   # more waiting sound than this: the oldest is dropped

    def __init__(self, source, on_instruction, is_busy=lambda: False, device=None, answer_all=None, threshold=None,
                 on_wake=None, voice_only=None):
        self.source = source
        self.device = device or USB_DEVICE
        self.device_used = None
        self.on_instruction = on_instruction
        self.is_busy = is_busy
        # answer_all: fn() -> True = everything it hears is for the robot (no "Rover" needed), like the tablet
        self.answer_all = answer_all or (lambda: False)
        self.on_wake = on_wake         # fn(): someone said only "Rover": the robot answers ("Yes?") and waits
        self.meter = Meter(threshold)
        if voice_only is not None:     # fn() -> bool (Settings): only sounds with a voice in them count as speech
            self.meter.voice_check = voice_only
        self.gain = None               # MicGain: the USB mic's recording volume
        self.last_heard = None         # for the portal's telemetry
        self.last_sound = None         # how the last sentence sounded (peak, clipping)
        self.heard_n = 0
        self.state = 'starting'
        self.error = None
        self.dropped_s = 0.0           # sound dropped because the robot was far behind
        self._armed_until = 0.0        # after a lone "Rover": the next sentence is for the robot
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True, name='ears').start()
        return self

    def stop(self):
        self._stop.set()

    def status(self):
        out = {'source': self.source, 'state': self.state, 'error': self.error, 'device': self.device,
               'device_used': self.device_used, 'answer_all': bool(self.answer_all()), 'heard_n': self.heard_n,
               'last_heard': self.last_heard, 'wake_words': WAKE_WORDS, 'last_sound': self.last_sound,
               'volume': self.gain.status() if self.gain is not None else None,
               'waiting_for_question': time.time() < self._armed_until}
        out.update(self.meter.status())
        return out

    # the reader: always takes sound from the mic, so nothing piles up in the mic's buffer
    def _reader(self, chunks, q, stop_run):
        most = int(self.MAX_QUEUE_S * RATE * 2 / (CHUNK_SAMPLES * 2))
        try:
            for pcm in chunks:
                if stop_run.is_set() or self._stop.is_set():
                    break
                try:
                    busy = bool(self.is_busy())
                except Exception:
                    busy = False
                q.put((pcm, busy))
                if q.qsize() > most:
                    try:
                        old = q.get_nowait()
                        self.dropped_s += len(old[0] or b'') / (2.0 * RATE) if isinstance(old, tuple) else 0
                    except Exception:
                        pass
        except Exception as e:
            q.put(('__error__', e))
        finally:
            q.put(None)
            try:
                chunks.close()
            except Exception:
                pass

    def _queued(self, q):
        while not self._stop.is_set():
            try:
                item = q.get(timeout=0.5)
            except Exception:
                continue
            if item is None:
                return
            if item[0] == '__error__':
                raise item[1]
            yield item

    def _run(self):
        if not WHISPER_BIN or not WHISPER_MODEL:
            if CLOUD_HEAR is None:
                self.error = whisper_status()
                self.state = 'error'
                print(f"  [ears] disabled: {self.error}", flush=True)
                return
        while not self._stop.is_set():
            stop_run = threading.Event()
            try:
                if self.source == 'udp':
                    chunks = udp_chunks(stop=self._stop)
                else:
                    used = resolve_device(self.device)
                    if self.gain is None or used != self.device_used:
                        self.gain = MicGain(used)
                        if self.gain.ctl:
                            v = self.gain.ctl
                            print(f"  [ears] mic volume: {v['name']} {v['pct']}%"
                                  + (f" ({v['db']:+.1f} dB)" if v['db'] is not None else '')
                                  + ('' if v['agc'] is None else f", automatic gain {'on' if v['agc'] else 'off'}")
                                  + ('' if self.gain.enabled else ' (auto volume off)'), flush=True)
                    self.device_used = used
                    chunks = usb_chunks(self.device_used, stop=self._stop)
                q = queue.Queue()
                threading.Thread(target=self._reader, args=(chunks, q, stop_run), daemon=True,
                                 name='ears-reader').start()
                self.state = 'listening'
                self.error = None
                for pcm in utterances(self._queued(q), meter=self.meter):
                    if self._stop.is_set():
                        break
                    self._handle(pcm)
            except Exception as e:
                self.error = str(e)
                self.state = 'error'
                print(f"  [ears] {e}; trying again in 5 s", flush=True)
                self._stop.wait(5)
            finally:
                stop_run.set()
        self.state = 'off'
        print(f"  [ears] {self.source} microphone stopped", flush=True)

    def _handle(self, pcm):
        facts = clip_facts(pcm)
        pcm, boost = louder(pcm, facts['peak'])
        self.last_sound = {'t': time.time(), 'seconds': round(len(pcm) / (2.0 * RATE), 1), 'peak': facts['peak'],
                           'clip_pct': facts['clip_pct'], 'boost': boost}
        if facts['clip_pct'] >= 0.5:
            print(f"  [ears] the mic was overloaded in that sentence ({facts['clip_pct']:.1f}% clipped): "
                  "distorted sound is hard to understand", flush=True)
        if self.gain is not None:
            try:
                self.gain.after_sentence(facts)
            except Exception as e:
                print(f"  [ears] mic volume: {e}", flush=True)
        path = '/dev/shm/brightly_ears.wav' if os.path.isdir('/dev/shm') else '/tmp/brightly_ears.wav'
        write_wav(path, pcm)
        self.state = 'hearing'
        info = {'clip_pct': facts['clip_pct'], 'peak': facts['peak'], 'source': 'robot mic',
                'mic_volume': (self.gain.ctl or {}).get('pct') if self.gain is not None else None}
        try:
            text, took, err = transcribe(path, info=info)
        finally:
            self.state = 'listening'
        if err:
            self.error = err
            print(f"  [ears] {err}", flush=True)
            return
        self.error = None
        if not text or is_phantom(text):
            return
        self.heard_n += 1
        engine, lang = LAST_STT.get('engine'), LAST_STT.get('lang')
        found, rest = split_wake(text)
        now = time.time()
        if found and not rest:                             # only "Rover": answer and wait for the question
            self._armed_until = now + WAKE_WAIT_S
            self.last_heard = {'t': now, 'text': text, 'command': None, 'took_s': round(took, 1), 'ignored': None,
                               'wake_only': True, 'engine': engine, 'lang': lang}
            print(f"\n  [ears] heard the name only ({text}): waiting {WAKE_WAIT_S:g} s for the question", flush=True)
            if self.on_wake is not None:
                try:
                    self.on_wake()
                except Exception as e:
                    print(f"  [ears] {e}", flush=True)
            return
        why = None
        if found:
            command = rest
        elif now < self._armed_until or self.answer_all():
            command = text.strip()                         # after "Rover", or answer-everything mode
        else:
            command = None
            why = 'no wake word: start with "Rover, ..." (or switch on "Answer everything it hears")'
        if command is not None:
            self._armed_until = 0.0
        self.last_heard = {'t': now, 'text': text, 'command': command, 'took_s': round(took, 1), 'ignored': why,
                           'engine': engine, 'lang': lang}
        if command is None:
            print(f"  [ears] heard (no wake word, ignored): {text}", flush=True)
            overheard(text, 'ears')
            return
        print(f"\n  [ears] heard: {text}  ->  {command}   ({took:.1f}s, {engine or '?'}"
              + (f", {lang}" if lang and lang != 'en' else '') + ")", flush=True)
        try:
            self.on_instruction(command)
        except Exception as e:
            print(f"  [ears] instruction failed: {e}", flush=True)


def start(source, on_instruction, is_busy=lambda: False, on_wake=None):
    """Called by rover_brain.py --ears udp|usb."""
    return Ears(source, on_instruction, is_busy, on_wake=on_wake).start()


# ───────────────────────── tests from PuTTY (robot program stopped) ─────────────────────────
def cli_online_hearing():
    """For the commands below: online hearing with the Gemini key from the environment / .env, like the robot.
    Returns (fn(wav, hear) -> reply, None) or (None, why not)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, 'software', 'llm'), os.path.expanduser('~/robotics-Brightly-/software/llm')):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)
    try:
        from brightly_llm import from_env, load_dotenv
    except ImportError:
        return None, 'software/llm (the AI package) not found'
    for env_path in (os.path.join(here, '.env'), os.path.join(here, 'software', 'llm', '.env'),
                     os.path.expanduser('~/robotics-Brightly-/software/llm/.env'), os.path.expanduser('~/.env')):
        load_dotenv(env_path)
    try:
        llm = from_env({k: v for k, v in os.environ.items() if k != 'LOCAL_LLM_BASE_URL'}, timeout_s=8)
    except RuntimeError:
        return None, 'no GEMINI_API_KEY in this window (check ~/.bashrc, then: source ~/.bashrc)'
    if not llm.can_hear():
        return None, 'no GEMINI_API_KEY (only Gemini can hear)'
    return (lambda wav, hear: llm.hear(hear_prompt(hear), wav, timeout=HEAR_TIMEOUT_S).text), None


def _mic_ready(dev):
    """Can this mic record now? Prints why not."""
    import shutil
    if not shutil.which('arecord'):
        print("arecord is missing: sudo apt install -y alsa-utils")
        return False
    if not capture_cards() and dev == 'default':
        print("NO USB MICROPHONE FOUND (is it plugged in? try another USB port; arecord -l)")
        return False
    test = subprocess.run(['arecord', '-q', '-D', dev, '-f', 'S16_LE', '-r', '16000', '-c', '1', '-d', '1',
                           '/dev/null'], capture_output=True, text=True, timeout=10)
    if test.returncode != 0:
        err = (test.stderr or '').strip().splitlines()[-1:] or ['?']
        print(f"the mic {dev} can't record: {err[0]}")
        if 'busy' in err[0].lower():
            print("It is busy: the robot program is using it. Stop the robot first:  pkill -f rover_brain.py")
        return False
    return True


def _volume_line(g):
    c = g.ctl if g else None
    if not c:
        return "mic volume: no volume control found for this mic (some mics have none)"
    agc = '' if c['agc'] is None else f", automatic gain {'on' if c['agc'] else 'off'}"
    return f"mic volume: {c['name']} {c['pct']}%" + (f" ({c['db']:+.1f} dB)" if c['db'] is not None else '') + agc


def _verdict(facts):
    if facts['clip_pct'] >= 0.5:
        return (f"OVERLOADED: {facts['clip_pct']:.1f}% of the sound was clipped (distorted). Turn the mic down: "
                "python3 ~/brightly_ears.py volume 60%   (the robot also does this by itself now)")
    if facts['clip_pct'] > 0:
        return f"a little clipping ({facts['clip_pct']:.2f}%): fine, or turn it down a bit (volume 70%)"
    if facts['peak'] < 2500:
        return "QUIET: talk closer, or turn the mic up: python3 ~/brightly_ears.py volume 85%"
    return "good: loud and clean"


def cli_test(dev):
    """python3 ~/brightly_ears.py test: record ONE sentence and show how each way of hearing understood it."""
    dev = resolve_device(dev)
    if not _mic_ready(dev):
        sys.exit(1)
    g = MicGain(dev)
    print(_volume_line(g))
    print("Stay quiet for 1 second, then say ONE sentence (any language), e.g. 'Rover, wo ist die Bibliothek?'")
    meter, end = Meter(), time.time() + 20

    def until_deadline():
        for c in usb_chunks(dev):
            yield c
            if time.time() > end:
                return
    gen = utterances(until_deadline(), meter=meter)
    clip = next(gen, None)
    gen.close()                                          # stops arecord
    if not clip:
        print("Heard no sentence in 20 s. Try: python3 ~/brightly_ears.py level")
        sys.exit(1)
    facts = clip_facts(clip)
    sound, boost = louder(clip, facts['peak'])
    path = '/tmp/brightly_test.wav'
    write_wav(path, sound)
    print(f"\nrecorded {len(clip) / (2.0 * RATE):.1f} s · loudest sample {facts['peak']} of 32767 · "
          f"background {meter.noise} · {_verdict(facts)}" + (f" · made {boost}x louder" if boost > 1 else ''))
    v = meter.last_voice or {}
    print(f"voice check: {'a voice' if v.get('voice') else 'NO voice found'} ({v.get('voiced_s', 0)} s of it)"
          + (f" · ignored {meter.rejected_n} sound(s) before it with no voice in them (taps, clicks, knocks)"
             if meter.rejected_n else '') + ('' if VOICE_CHECK else ' · (switched off: EARS_VOICE_CHECK=0)'))
    fn, why = cli_online_hearing()
    hear = language_setting()
    if fn is None:
        print(f"online AI: not tried ({why})")
    else:
        t0 = time.time()
        try:
            text, lang = parse_heard(fn(open(path, 'rb').read(), hear))
            print(f"online AI ({time.time() - t0:.1f} s): language {lang or '?'} · \"{text}\"")
        except Exception as e:
            print(f"online AI FAILED after {time.time() - t0:.1f} s: {str(e)[:200]}")
    if WHISPER_BIN and WHISPER_MODEL:
        t0 = time.time()
        w = _Whisper(path, _wav_seconds(path), hear, 60)
        while w.poll() is None:
            time.sleep(0.05)
        text, lang, p, err = w.result
        m = os.path.basename(w.model)
        print(f"whisper ({m}, {time.time() - t0:.1f} s): " + (f"ERROR {err}" if err else
              f"language {lang or '?'} · \"{text}\"") + ("   (English-only model)" if '.en' in m else ''))
    else:
        print(f"whisper: {whisper_status()}")
    print(f"(saved as {path})")


def cli_volume(dev, want=None):
    """python3 ~/brightly_ears.py volume [60%]: show or set the USB mic's recording volume."""
    dev = resolve_device(dev)
    g = MicGain(dev)
    if not g.ctl:
        print(f"{dev}: no volume control found (or amixer missing: sudo apt install -y alsa-utils)")
        sys.exit(1)
    if want:
        c = g.ctl
        pct = int(re.sub(r'\D', '', want) or 0)
        ok = g.set(c['min'] + round((c['max'] - c['min']) * max(0, min(100, pct)) / 100.0))
        print("changed" if ok else "not changed (already there, or the mixer refused)")
    print(_volume_line(g))


if __name__ == '__main__':
    src = sys.argv[1] if len(sys.argv) > 1 else 'udp'
    print(f"whisper: {whisper_status()}")
    if src in ('mics', 'list'):
        cards = capture_cards()
        for c in cards:
            print(f"card {c['card']}: {c['name']}{'  (USB)' if c['usb'] else ''}  ->  {c['device']}")
        print(f"auto picks: {resolve_device('auto')}" if cards else "NO MICROPHONE FOUND (is it plugged in? arecord -l)")
        sys.exit(0)
    if src == 'test':
        cli_test(sys.argv[2] if len(sys.argv) > 2 else 'auto')
        sys.exit(0)
    if src == 'volume':
        cli_volume('auto', sys.argv[2] if len(sys.argv) > 2 else None)
        sys.exit(0)
    if src == 'level':
        # python3 ~/brightly_ears.py level [device]: a loudness bar for 15 s (robot program stopped, or another mic)
        dev = resolve_device(sys.argv[2] if len(sys.argv) > 2 else 'auto')
        if not _mic_ready(dev):
            sys.exit(1)
        print(_volume_line(MicGain(dev)))
        meter, worst = Meter(), {'peak': 0, 'clip_pct': 0.0}
        print(f"mic: {dev}  -- stay quiet 3 s, then talk normally from 1 m away (15 s)")
        end = time.time() + 15
        for chunk in usb_chunks(dev):
            r = _rms(chunk)
            meter.add(r, r > meter.threshold() and meter.noise is not None)
            f = clip_facts(chunk)
            worst = {'peak': max(worst['peak'], f['peak']), 'clip_pct': max(worst['clip_pct'], f['clip_pct'])}
            if int(time.time() * 4) != int((time.time() - 0.032) * 4):
                bar = '#' * min(50, r // 80)
                print(f"\r{r:5d} {bar:<50} speech from {meter.threshold()} (background {meter.noise})"
                      + ('  CLIPPING' if f['clip_pct'] > 0 else '          '), end='', flush=True)
            if time.time() > end:
                break
        print(f"\nloudest talking: {meter.peak_speech} (average), loudest sample {worst['peak']} of 32767.")
        print(_verdict(worst) if worst['peak'] >= 2500 or meter.peak_speech >= 600 else
              "Under 600 = the mic is too quiet: python3 ~/brightly_ears.py volume 85%")
        sys.exit(0)
    if src == 'file':
        fn, why = cli_online_hearing()
        CLOUD_HEAR = fn
        if fn is None:
            print(f"online AI: not used ({why})")
        text, took, err = transcribe(sys.argv[2])
        print(err or f"{took:.1f}s ({LAST_STT.get('engine')}, language {LAST_STT.get('lang')}): {text!r} "
                     f"-> command {strip_wake_word(text)!r}")
        sys.exit(0)
    CLOUD_HEAR, why = cli_online_hearing()               # like the robot: online AI first when a key is set
    print("online AI: " + ("used first" if CLOUD_HEAR else f"not used ({why})"))
    Ears(src, lambda c: print(f"  >>> would send to the brain: {c!r}"),
         on_wake=lambda: print("  >>> only the name: the robot would say 'Yes?' and wait")).start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass

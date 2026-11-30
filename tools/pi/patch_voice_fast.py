"""Faster voice for ~/rover_brain.py (run once; safe to rerun). Needs patch_voice.py first.

Why the voice was slow: every new reply started a NEW Piper process, which loads the voice model
(the ryan-high model is ~120 MB) before saying anything: about 1-3 s on a Pi 4, more when the Pi
is throttled by a weak charger or busy with the camera.

What this does:
  * keeps ONE Piper process running with the model loaded (started and warmed up at boot);
  * sends each sentence as one line; Piper writes one WAV per sentence into RAM (/dev/shm) and
    the first sentence starts playing the moment it is ready, while Piper works on the next;
  * all sentences go into one aplay stream (no gaps), and the whole reply is cached so the same
    reply is instant next time; the 63 start-up clips are also made by the loaded Piper;
  * BRIGHTLY_VOICE=/path/to/voice.onnx (in ~/.bashrc) picks another voice, e.g. the faster
    en_US-ryan-medium; each voice gets its own cache folder;
  * logs "[voice] first sound after X s" so you can see the real delay in the portal's Logs tab.
If this Piper can't run that way, it falls back to the previous method automatically.
Backup: ~/rover_brain.py.bak_voicefast
"""
import os
import shutil
import sys

p = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/rover_brain.py')
s = open(p).read()
MARK = '# FAST-VOICE v2'
if MARK in s:
    sys.exit('already patched')


def swap(old, new, what):
    global s
    if s.count(old) != 1:
        sys.exit(f'NOT patched ({what} not found). Run patch_voice.py first, or send ~/rover_brain.py to Claude.')
    s = s.replace(old, new)


swap("PIPER_VOICE = os.path.expanduser('~/piper/piper/en_US-ryan-high.onnx')\n"
     "CACHE_DIR   = os.path.expanduser('~/piper/cache')\n",
     "PIPER_VOICE = os.path.expanduser(os.environ.get('BRIGHTLY_VOICE', '~/piper/piper/en_US-ryan-high.onnx'))\n"
     "CACHE_DIR   = os.path.expanduser('~/piper/cache') + (\n"
     "    '' if os.path.basename(PIPER_VOICE) == 'en_US-ryan-high.onnx'\n"
     "    else '/' + os.path.basename(PIPER_VOICE).rsplit('.', 1)[0])   # one cache per voice\n",
     'PIPER_VOICE / CACHE_DIR lines')

swap("def precache_phrase(text):\n", MARK + '''
# One Piper process stays running with the voice model loaded. Each sentence is one input line;
# Piper writes one WAV per line into a RAM folder; each is played as soon as it is complete.
PIPER_TMP = '/dev/shm/brightly_piper' if os.path.isdir('/dev/shm') else '/tmp/brightly_piper'
_piper_proc = None
_piper_ok = None            # None = not tried, True = works, False = use the old way
_piper_lock = threading.Lock()


def _piper_start():
    global _piper_proc, _piper_ok
    if _piper_proc is not None:
        try:
            _piper_proc.kill()
        except Exception:
            pass
    os.makedirs(PIPER_TMP, exist_ok=True)
    for f in os.listdir(PIPER_TMP):
        try:
            os.remove(os.path.join(PIPER_TMP, f))
        except OSError:
            pass
    _piper_proc = subprocess.Popen([PIPER_BIN, '--model', PIPER_VOICE, '--output_dir', PIPER_TMP],
                                   stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, text=True, bufsize=1)
    time.sleep(0.3)
    if _piper_proc.poll() is not None:
        _piper_ok = False
        print("  [voice] this Piper can't stay loaded; using the slower way")
        return False
    return True


def _wav_done(path):
    """Piper writes the header (with the final size) first, then the audio."""
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            h = f.read(44)
        return (len(h) == 44 and h[:4] == b'RIFF' and h[36:40] == b'data'
                and size >= 44 + int.from_bytes(h[40:44], 'little'))
    except OSError:
        return False


def _piper_sentences(sentences, timeout_first=20):
    """Feed sentences to the running Piper; yield each finished WAV path, in order."""
    seen = set(os.listdir(PIPER_TMP))
    for snt in sentences:
        _piper_proc.stdin.write(' '.join(snt.split()) + '\\n')
    _piper_proc.stdin.flush()
    done, deadline = 0, time.time() + timeout_first
    while done < len(sentences):
        if _piper_proc.poll() is not None:
            raise RuntimeError('piper stopped')
        new = sorted((f for f in os.listdir(PIPER_TMP) if f.endswith('.wav') and f not in seen),
                     key=lambda f: (len(f), f))        # names are timestamps
        if new:
            path = os.path.join(PIPER_TMP, new[0])
            if _wav_done(path):
                seen.add(new[0])
                done += 1
                deadline = time.time() + 20
                yield path
                continue
        if time.time() > deadline:
            raise TimeoutError('piper made no sound in time')
        time.sleep(0.01)


def _split_sentences(text):
    return [x for x in re.split(r'(?<=[.!?])\\s+', text.strip()) if x.strip()] or [text]


def _read_wav(path):
    with _wave.open(path, 'rb') as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    try:
        os.remove(path)
    except OSError:
        pass
    return params, frames


def _save_wav(path, params, chunks):
    tmp = path + '.tmp'
    with _wave.open(tmp, 'wb') as w:
        w.setparams(params)
        w.writeframes(b''.join(chunks))
    os.replace(tmp, path)


def _speak_fast(clean, cached):
    """Speak with the loaded Piper. False = not possible, caller uses the old way."""
    global _piper_ok
    if _piper_ok is False:
        return False
    sentences = _split_sentences(clean)
    t0, first, chunks, params, player = time.time(), None, [], None, None
    with _piper_lock:
        try:
            if _piper_proc is None or _piper_proc.poll() is not None:
                if not _piper_start():
                    return False
            for path in _piper_sentences(sentences):
                params, frames = _read_wav(path)
                if player is None:
                    player = subprocess.Popen(
                        ['aplay', '-q', '-r', str(params.framerate), '-f', 'S16_LE',
                         '-c', str(params.nchannels), '-t', 'raw'],
                        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
                    first = time.time() - t0
                player.stdin.write(frames)
                player.stdin.flush()
                chunks.append(frames)
            _piper_ok = True
        except Exception as e:
            print(f"  [voice] fast voice problem ({e}); restarting Piper")
            try:
                _piper_proc.kill()
            except Exception:
                pass
            if first is None and _piper_ok is None:
                _piper_ok = False          # never worked: stay on the old way
            if first is None:
                return False
        finally:
            if player is not None:
                try:
                    player.stdin.close()
                except Exception:
                    pass
                player.wait(timeout=120)
    if params and chunks and len(chunks) == len(sentences):
        try:
            _save_wav(cached, params, chunks)
        except Exception:
            pass
    log = globals().get('_log_only')
    if log and first is not None:
        log('system', f'[voice] first sound after {first:.2f}s ({len(sentences)} sentence(s), '
                      f'{time.time() - t0:.1f}s total)')
    return True


def _piper_to_file(text, path):
    """Make a cached clip with the loaded Piper (no playing)."""
    if _piper_ok is False:
        return False
    sentences = _split_sentences(text)
    with _piper_lock:
        try:
            if _piper_proc is None or _piper_proc.poll() is not None:
                if not _piper_start():
                    return False
            chunks, params = [], None
            for wav in _piper_sentences(sentences, timeout_first=60):
                params, frames = _read_wav(wav)
                chunks.append(frames)
            _save_wav(path, params, chunks)
            return True
        except Exception:
            try:
                _piper_proc.kill()
            except Exception:
                pass
            return False


def _piper_warm():
    """Load the voice model at boot so the first reply is fast."""
    global _piper_ok
    with _piper_lock:
        try:
            if _piper_start():
                for wav in _piper_sentences(['Ready.'], timeout_first=90):
                    _read_wav(wav)
                _piper_ok = True
        except Exception as e:
            print(f"  [voice] could not keep Piper loaded ({e}); using the slower way")
            _piper_ok = False


def precache_phrase(text):
''', 'precache_phrase')

swap('''def precache_phrase(text):
    path = _cache_path(text)
    if os.path.isfile(path):
        return path
''', '''def precache_phrase(text):
    path = _cache_path(text)
    if os.path.isfile(path):
        return path
    if _piper_to_file(text, path):
        return path
''', 'precache_phrase start')

swap('''    print("  Voice: ready.")
''', '''    print(f"  Voice: ready ({os.path.basename(PIPER_VOICE)}), loading it into memory...")
    os.makedirs(CACHE_DIR, exist_ok=True)
    _piper_warm()
''', 'voice_check')

swap('''            else:
                _speak_stream(clean, cached, rate)
''', '''            elif not _speak_fast(clean, cached):
                _speak_stream(clean, cached, rate)
''', 'speech loop')

bak = p + '.bak_voicefast'
if not os.path.exists(bak):
    shutil.copy(p, bak)
open(p, 'w').write(s)
print('patched', p, '(backup:', bak + ')')

"""Make ROVER-1 speak sooner: stream Piper straight to the speaker, one reply at a time."""
import os, shutil, sys
p = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/rover_brain.py')
s = open(p).read()
MARK = '# STREAMING-VOICE v1'
if MARK in s:
    sys.exit('already patched')
start = s.find('def speak(text):')
end = s.find('# VOLUME', start)
end = s.rfind('# ─', start, end)          # keep the "# ───" line above "# VOLUME"
if start < 0 or end < 0:
    sys.exit('NOT patched: speak() not found, send it to Claude')
new = '''MARK
# Replies are spoken one at a time, in order. A new reply is streamed from Piper straight
# into aplay, so you hear the first sentence while the rest is still being made, and it is
# saved to the cache so the same reply is instant next time.
import queue as _queue, wave as _wave, json as _json
_speech_q = _queue.Queue()
_speech_started = False


class _Spoken:
    """Returned by speak(); .join(timeout) waits until that reply has been played."""
    def __init__(self):
        self.done = threading.Event()

    def join(self, timeout=None):
        self.done.wait(timeout)


def _voice_rate():
    try:
        with open(PIPER_VOICE + '.json') as f:
            return int(_json.load(f)['audio']['sample_rate'])
    except Exception:
        return 22050


def _speak_stream(clean, cached, rate):
    # One sentence per line: Piper speaks line by line, so audio starts after sentence 1.
    lines = '\\n'.join(x for x in re.split(r'(?<=[.!?])\\s+', clean) if x) + '\\n'
    piper = subprocess.Popen([PIPER_BIN, '--model', PIPER_VOICE, '--output-raw'],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL)
    player = subprocess.Popen(['aplay', '-q', '-r', str(rate), '-f', 'S16_LE', '-c', '1', '-t', 'raw'],
                              stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    piper.stdin.write(lines.encode())
    piper.stdin.close()
    pcm = bytearray()
    while True:
        chunk = piper.stdout.read1(4096)
        if not chunk:
            break
        pcm += chunk
        try:
            player.stdin.write(chunk)
        except BrokenPipeError:
            break
    try:
        player.stdin.close()
    except BrokenPipeError:
        pass
    player.wait(timeout=60)
    piper.wait(timeout=10)
    if pcm and piper.returncode == 0:
        tmp = cached + '.tmp'
        with _wave.open(tmp, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(bytes(pcm))
        os.replace(tmp, cached)


def _speech_loop():
    rate = _voice_rate()
    while True:
        clean, cached, ticket = _speech_q.get()
        try:
            if os.path.isfile(cached):
                subprocess.run(['aplay', '-q', cached], timeout=30)
            else:
                _speak_stream(clean, cached, rate)
        except Exception as e:
            print(f"  [voice err: {e}]")
        finally:
            ticket.done.set()


def speak(text):
    global _speech_started
    if not SPEAK_ENABLED or not text or _muted:
        return None
    clean = re.sub(r'\\[.*?\\]', '', text).strip()
    if not clean:
        return None
    if not _speech_started:
        os.makedirs(CACHE_DIR, exist_ok=True)
        threading.Thread(target=_speech_loop, daemon=True).start()
        _speech_started = True
    ticket = _Spoken()
    _speech_q.put((clean, _cache_path(clean), ticket))
    return ticket


'''.replace('MARK', MARK, 1)
bak = p + '.bak_voice'
if not os.path.exists(bak):
    shutil.copy(p, bak)
open(p, 'w').write(s[:start] + new + s[end:])
print('patched', p, '(backup:', bak + ')')

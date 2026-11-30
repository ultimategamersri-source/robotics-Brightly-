#!/usr/bin/env python3
"""Why is the voice slow / silent? Run on the Pi:   python3 ~/brightly_voice_test.py   (add --play to hear it)

Measures, with the voice set in BRIGHTLY_VOICE (or ryan-high):
  1. the old way: a new Piper per sentence (model load + speech)
  2. the fast way: Piper kept loaded (load once, then each sentence)
  3. the instant robot voice (eSpeak), if installed
and shows whether the Pi is being slowed down by a weak power supply.
"""
import os, shutil, subprocess, sys, time, wave

PIPER = os.path.expanduser('~/piper/piper/piper')
VOICE = os.path.expanduser(os.environ.get('BRIGHTLY_VOICE', '~/piper/piper/en_US-ryan-high.onnx'))
TMP = '/dev/shm/brightly_voicetest'
TEXT = 'Hello there, I am Brightly. How can I help you today?'
PLAY = '--play' in sys.argv


def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception as e:
        return f'({e})'


def wav_seconds(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


print(f"voice : {VOICE} ({'found' if os.path.isfile(VOICE) else 'MISSING'})")
print(f"piper : {PIPER} ({'found' if os.path.isfile(PIPER) else 'MISSING'})")
print(f"power : {sh(['vcgencmd', 'get_throttled'])}   (0x0 = fine; anything else = weak supply, Pi slowed down)")
print(f"cpu   : {sh(['vcgencmd', 'measure_clock', 'arm'])}   temp {sh(['vcgencmd', 'measure_temp'])}")
if not (os.path.isfile(PIPER) and os.path.isfile(VOICE)):
    sys.exit('Piper or the voice file is missing, so there is nothing to test.')
os.makedirs(TMP, exist_ok=True)
for f in os.listdir(TMP):
    os.remove(os.path.join(TMP, f))

print('\n1) old way (new Piper process, loads the model every time)')
t = time.time()
out = os.path.join(TMP, 'old.wav')
r = subprocess.run([PIPER, '--model', VOICE, '--output_file', out], input=TEXT.encode(), capture_output=True, timeout=120)
if r.returncode or not os.path.isfile(out):
    print('   FAILED:', r.stderr.decode(errors='replace').strip().splitlines()[-1:])
else:
    took = time.time() - t
    print(f'   {took:.2f} s before any sound for {wav_seconds(out):.1f} s of speech')
    if PLAY:
        subprocess.run(['aplay', '-q', out])

print('\n2) fast way (Piper stays loaded, one file per sentence)')
outdir = os.path.join(TMP, 'dir')
os.makedirs(outdir, exist_ok=True)
p = subprocess.Popen([PIPER, '--model', VOICE, '--output_dir', outdir], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)


def wait_file(before, limit):
    end = time.time() + limit
    while time.time() < end:
        if p.poll() is not None:
            return None
        new = [f for f in os.listdir(outdir) if f.endswith('.wav') and f not in before]
        if new:
            path = os.path.join(outdir, sorted(new)[0])
            try:
                with open(path, 'rb') as fh:
                    h = fh.read(44)
                if len(h) == 44 and os.path.getsize(path) >= 44 + int.from_bytes(h[40:44], 'little'):
                    return path
            except OSError:
                pass
        time.sleep(0.01)
    return None


t = time.time()
before = set(os.listdir(outdir))
p.stdin.write('Ready.\n'); p.stdin.flush()
f1 = wait_file(before, 60)
if not f1:
    err = p.stderr.read() if p.poll() is not None else '(still running, no file after 60 s)'
    print('   FAILED: this Piper does not work this way:', str(err).strip()[-300:])
    print('   -> the robot falls back to the old way automatically.')
else:
    print(f'   model load + first word: {time.time() - t:.2f} s (happens once, in the background, at start)')
    first = TEXT.split(', ')[0] + ','
    rest = TEXT[len(first):].strip()
    t = time.time()
    before = set(os.listdir(outdir))
    p.stdin.write(first + '\n' + rest + '\n'); p.stdin.flush()
    f2 = wait_file(before, 30)
    if f2:
        print(f'   first sound of a NEW reply after: {time.time() - t:.2f} s   <- this is the delay you hear')
        if PLAY:
            subprocess.run(['aplay', '-q', f2])
    else:
        print('   FAILED: no audio for the reply')
p.kill()

print('\n3) instant robot voice (eSpeak)')
es = shutil.which('espeak-ng') or shutil.which('espeak')
if not es:
    print('   not installed: sudo apt install -y espeak-ng')
else:
    t = time.time()
    r = subprocess.run([es, '-v', 'en-us+m3', '--stdout', TEXT], capture_output=True, timeout=30)
    print(f'   {time.time() - t:.2f} s for the whole sentence')
    if PLAY:
        subprocess.run(['aplay', '-q'], input=r.stdout)
print('\nSend these numbers to Claude if the voice still feels slow.')

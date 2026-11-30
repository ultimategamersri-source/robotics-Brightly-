#!/usr/bin/env python3
"""Voice doctor: why does the natural voice fail / sound slow? Run on the Pi (robot may keep running):

    python3 ~/brightly_voice_test.py --play

Checks, one by one, with the voice the robot uses (Settings -> Voice, else BRIGHTLY_VOICE, else ryan-high):
  0. the Pi: model, memory, power (a weak charger slows everything)
  1. the files: piper program (+ can it run), espeak-ng-data, every voice (.onnx + .onnx.json)
  2. a new Piper for one sentence (how the robot falls back)
  3. Piper kept loaded (the fast way the robot uses)
  4. the speaker (aplay) and the robot voice (eSpeak)
and ends with what to do. Send the whole output to Claude.
"""
import json, os, platform, re, shutil, subprocess, sys, time, wave

HOME = os.path.expanduser('~')
PIPER = os.path.join(HOME, 'piper/piper/piper')
VOICE_DIR = os.path.dirname(PIPER)
TMP = '/dev/shm/brightly_voicetest' if os.path.isdir('/dev/shm') else '/tmp/brightly_voicetest'
TEXT = 'Hello there, I am Brightly. How can I help you today?'
PLAY = '--play' in sys.argv
problems = []
no_data = False
ok = False


def sh(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout + r.stderr).strip()
    except Exception as e:
        return f'({e})'


def wav_seconds(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def tail(text, n=6):
    lines = [l for l in str(text).splitlines() if l.strip()]
    return '\n      '.join(lines[-n:]) if lines else '(no message)'


def clean_config(voice):
    """Like the robot: a copy of the .onnx.json without two-letter sounds ("aɪ") for older Piper programs."""
    try:
        with open(voice + '.json', encoding='utf-8') as f:
            cfg = json.load(f)
    except Exception:
        return None, []
    bad = []
    for key in ('phoneme_id_map', 'phoneme_map', 'phoneme_silence'):
        m = cfg.get(key) or {}
        for k in [k for k in m if len(k) != 1]:
            bad.append(k)
            m.pop(k)
    if not bad:
        return None, []
    os.makedirs(TMP, exist_ok=True)
    out = os.path.join(TMP, os.path.basename(voice) + '.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False)
    return out, bad


def voice_ok(path):
    if not os.path.isfile(path):
        return 'missing'
    if os.path.getsize(path) < 1_000_000:
        return f'too small ({os.path.getsize(path)} bytes): download again'
    try:
        with open(path + '.json') as f:
            int(json.load(f)['audio']['sample_rate'])
    except Exception:
        return '.onnx.json missing or broken: download again'
    return 'ok'


# which voice does the robot use?
voice = None
try:
    with open(os.path.join(HOME, 'brightly_data/settings.json')) as f:
        name = json.load(f).get('voice_model')
    if name:
        voice = os.path.join(VOICE_DIR, os.path.basename(name))
        src = 'Settings -> Voice'
except Exception:
    pass
if not voice:
    voice = os.path.expanduser(os.environ.get('BRIGHTLY_VOICE', '~/piper/piper/en_US-ryan-high.onnx'))
    src = 'BRIGHTLY_VOICE' if os.environ.get('BRIGHTLY_VOICE') else 'default'

print('0) the Pi')
try:
    model = open('/proc/device-tree/model').read().strip(chr(0))
except OSError:
    model = platform.machine()
print(f"   model : {model}   ({platform.machine()}, python {platform.python_version()})")
mem = sh(['free', '-m']).splitlines()
print(f"   memory: {mem[1] if len(mem) > 1 else mem}   (MB: total used free shared cache available)")
thr = sh(['vcgencmd', 'get_throttled'])
print(f"   power : {thr}   (0x0 = all fine since start-up)")
try:
    bits = int(thr.split('=')[1], 16)
except (IndexError, ValueError):
    bits = 0
if bits & 0x10001:
    problems.append('Weak power supply (under-voltage): the Pi slows down and Piper can time out. Use the official 5.1 V 3 A supply.')
if bits & 0x80008:
    problems.append('The Pi got hot (soft temperature limit since start-up), so it slowed down. Add a heatsink / fan, '
                    'keep it out of the sun.')
if bits & 0x60006 and not bits & 0x10001:
    problems.append('The Pi was throttled (slowed down) since start-up: check cooling and the power supply.')

print('\n1) the files')
if not os.path.isfile(PIPER):
    print(f'   piper : {PIPER} MISSING')
    problems.append('The piper program is missing: unpack Piper into ~/piper (so ~/piper/piper/piper exists).')
else:
    runs = os.access(PIPER, os.X_OK)
    print(f"   piper : {PIPER} ({'can run' if runs else 'NOT allowed to run'})   {sh(['file', '-b', PIPER])[:90]}")
    if not runs:
        problems.append('Piper is not allowed to run:  chmod +x ~/piper/piper/piper')
    data = os.path.isdir(os.path.join(VOICE_DIR, 'espeak-ng-data'))
    print(f"   espeak-ng-data next to piper: {'yes' if data else 'MISSING'}")
    no_data = not data
    ldd = sh(['ldd', PIPER])
    if 'not found' in ldd:
        print('   MISSING LIBRARIES:\n      ' + tail('\n'.join(l for l in ldd.splitlines() if 'not found' in l)))
        problems.append("Piper's .so library files are missing: unpack the whole Piper folder again.")
voices = sorted(f for f in os.listdir(VOICE_DIR) if f.endswith('.onnx')) if os.path.isdir(VOICE_DIR) else []
for v in voices:
    print(f"   voice : {v:32} {voice_ok(os.path.join(VOICE_DIR, v))}")
print(f'   the robot uses: {os.path.basename(voice)} (from {src}) -> {voice_ok(voice)}')
if voice_ok(voice) != 'ok':
    alt = next((os.path.join(VOICE_DIR, v) for pref in ('medium', 'high', 'low') for v in voices
                if pref in v and voice_ok(os.path.join(VOICE_DIR, v)) == 'ok'), None)
    problems.append(f'The chosen voice {os.path.basename(voice)} is {voice_ok(voice)}. '
                    + (f'The robot uses {os.path.basename(alt)} instead; pick it in Settings -> Voice.' if alt
                       else 'Download a voice (see the commands in Settings -> Voice).'))
    if alt:
        voice = alt
        print(f'   testing with {os.path.basename(alt)} instead (what the robot falls back to)')
if not os.path.isfile(PIPER) or voice_ok(voice) != 'ok':
    print('\nCannot test speaking without the program and a good voice.')
else:
    os.makedirs(TMP, exist_ok=True)
    for f in os.listdir(TMP):
        try:
            os.remove(os.path.join(TMP, f))
        except OSError:
            pass
    print('\n2) a new Piper for one sentence (loads the model every time)')
    out = os.path.join(TMP, 'one.wav')
    args = ['--model', voice]
    cfg, bad = clean_config(voice)
    if cfg:
        print(f'   note: {os.path.basename(voice)}.json lists {len(bad)} two-letter sound(s) ({", ".join(bad[:4])}).')
        print('         Older Piper programs stop on these; testing with a cleaned copy, like the robot does now.')
        args += ['--config', cfg]
    t = time.time()
    try:
        r = subprocess.run([PIPER] + args + ['--output_file', out], input=TEXT.encode(), capture_output=True, timeout=120)
        ok = r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 44
        if ok:
            print(f'   OK: {time.time() - t:.1f} s to make {wav_seconds(out):.1f} s of speech')
        else:
            print(f'   FAILED (exit {r.returncode}):\n      {tail(r.stderr.decode(errors="replace"))}')
            if 'codepoint' in r.stderr.decode(errors='replace'):
                problems.append('The voice file has sounds this Piper program cannot read, even after cleaning: '
                                'send this output to Claude.')
            elif r.returncode == -9:
                problems.append('Piper was killed: the Pi ran out of memory. Use a smaller voice (medium / low).')
            elif r.returncode in (-4, 126) or 'format error' in r.stderr.decode(errors='replace').lower():
                problems.append('This Piper is built for another computer: download the Linux aarch64 (arm64) Piper.')
            elif no_data or 'phontab' in r.stderr.decode(errors='replace'):
                problems.append("Piper's espeak-ng-data folder is missing: unpack the whole Piper download again.")
            else:
                problems.append('Piper could not speak: send this output to Claude.')
    except subprocess.TimeoutExpired:
        ok = False
        print('   FAILED: no audio after 120 s')
        problems.append('Piper is far too slow: weak power supply or a too big voice. Try the medium or low voice.')
    if ok and PLAY:
        print('   playing it now…')
        pr = subprocess.run(['aplay', '-q', out], capture_output=True, text=True)
        print('   played' if pr.returncode == 0 else f'   aplay FAILED: {tail(pr.stderr)}')
        if pr.returncode:
            problems.append('aplay could not play: check the speaker (aplay -l) and the default sound card.')

    print('\n3) Piper kept loaded (the fast way)')
    outdir = os.path.join(TMP, 'dir')
    os.makedirs(outdir, exist_ok=True)
    p = subprocess.Popen([PIPER] + args + ['--output_dir', outdir], stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, bufsize=1)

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
    p.stdin.write('Ready.\n'); p.stdin.flush()
    f1 = wait_file(set(), 60)
    if not f1:
        err = p.stderr.read() if p.poll() is not None else '(still running, no file after 60 s)'
        print(f'   not possible with this Piper: {tail(err, 3)}\n   (fine: the robot then uses step 2 for every reply)')
    else:
        print(f'   model load + first word: {time.time() - t:.1f} s (once, at start-up)')
        t = time.time()
        before = set(os.listdir(outdir))
        p.stdin.write(TEXT + '\n'); p.stdin.flush()
        f2 = wait_file(before, 30)
        print(f'   a new reply starts after: {time.time() - t:.2f} s   <- the delay you hear' if f2 else '   FAILED: no audio for the reply')
    p.kill()

print('\n4) the robot voice (eSpeak)')
es = shutil.which('espeak-ng') or shutil.which('espeak')
if not es:
    print('   not installed:  sudo apt install -y espeak-ng')
else:
    t = time.time()
    r = subprocess.run([es, '-v', 'en-us+m3', '--stdout', TEXT], capture_output=True, timeout=30)
    print(f'   OK: {time.time() - t:.2f} s')
    if PLAY:
        subprocess.run(['aplay', '-q'], input=r.stdout)

print('\nRESULT')
cleaned = os.path.isfile(PIPER) and voice_ok(voice) == 'ok' and clean_config(voice)[0] and ok
if cleaned:
    print('  The natural voice works with the cleaned voice settings. The updated robot does this by itself:')
    print('  restart it (~/start_rover.sh) and press Settings -> Voice -> Test the voice.')
if problems:
    for i, pr in enumerate(dict.fromkeys(problems), 1):
        print(f'  {i}. {pr}')
elif not cleaned:
    print('  The natural voice works here. If the robot still says FAILED: restart it (~/start_rover.sh),')
    print('  then Settings -> Voice -> Test the voice.')
print('Send this whole output to Claude if it still does not work.')

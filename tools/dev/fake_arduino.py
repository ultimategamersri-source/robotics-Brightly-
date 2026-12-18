# Fake Mega with firmware v4.2 on a pty (W = servo travel, kept in servos.json 'travel'): replies, D distance stream, obstacle guard, Z collision distances,
# M wheel speeds, camera servos (Y set-up, P pan, U tilt, X relax) with the same limits as the real sketch.
# Distances come from the file given as argv[1] ("front left right [rear]", -1 = clear); every received character
# is logged to argv[2]; the servo positions are written to argv[3] (JSON) if given.
# v4.2 sensors: an "E ..." line every second. Values from sensors.json next to the distance file if it exists
# ({"temp": 24.1, "gas": 650, "ax": 0, ...}; a key set to null = that sensor is unplugged), else made-up normal ones.
import json, math, os, pty, sys, time, tty, select
m, s = pty.openpty(); tty.setraw(s)
print(os.ttyname(s), flush=True)
distf, logf = sys.argv[1], open(sys.argv[2], 'w')
servof = sys.argv[3] if len(sys.argv) > 3 else None
d, speed, last_rx, last_d, last_e = [-1, -1, -1, -1], 6, time.time(), 0, 0
SLOW = float(os.environ.get("FAKE_SERVO_SLOW", "1"))   # session 16: the real servo is slower than the brain thinks
sensf = os.path.join(os.path.dirname(os.path.abspath(distf)), 'sensors.json')
enc = [0.0, 0.0]
lim, rng = [25, 15, 15], 400
cmd, buf, cmd_t = None, '', 0.0
dir_, wheels = 'S', (0, 0)
sv = {'cfg': None, 'on': False, 'pan': 0.0, 'tilt': 0.0, 'pg': 0.0, 'tg': 0.0, 'ps': 180.0, 'ts': 180.0,
      'moving': False, 'log': [], 'travel': [1900, 1900]}


def out(t): os.write(m, (t + '\r\n').encode())
def near():
    return [f"{n} {v}cm" for n, v, l in zip(('front', 'left', 'right'), d, lim) if 0 < v <= rng and v < l]
def near_back():
    return [f"rear {d[3]}cm"] if len(d) > 3 and 0 < d[3] <= rng and d[3] < lim[1] else []
def fwd(): return dir_ == 'F' or (dir_ == 'M' and wheels[0] + wheels[1] > 0)
def back(): return dir_ == 'B' or (dir_ == 'M' and wheels[0] + wheels[1] < 0)


def e_line(now):
    """The v4.2 'E' line: like a robot standing in a classroom, unless sensors.json says otherwise."""
    base = {'temp': round(26.0 + 0.6 * math.sin(now / 300), 1), 'hum': round(52.0 + 2 * math.sin(now / 500), 1),
            'gas': int(180 + 15 * math.sin(now / 90)), 'batmv': int(3080 - (now % 3600) / 40),
            'ax': 8, 'ay': -12, 'az': 998, 'bump': 30 if dir_ != 'S' else 4}
    try:
        with open(sensf) as f:
            base.update(json.load(f))
    except (OSError, ValueError):
        pass
    if dir_ in 'FB' or dir_ == 'M':
        l, r = (wheels if dir_ == 'M' else ((speed * 10,) * 2 if dir_ == 'F' else (-speed * 10,) * 2))
        enc[0] += abs(l) * 0.6; enc[1] += abs(r) * 0.6
    elif dir_ in 'LR':
        enc[0] += speed * 5; enc[1] += speed * 5
    if base.get('encl', 0) is not None and (enc[0] or enc[1]):
        base['encl'], base['encr'] = int(enc[0]), int(enc[1])
    parts = []
    for k in ('temp', 'hum', 'gas', 'batmv', 'ax', 'ay', 'az', 'bump', 'encl', 'encr'):
        v = base.get(k)
        if v is not None:
            parts.append(f"{k}={v:.1f}" if k in ('temp', 'hum') else f"{k}={int(v)}")
    return 'E' + ''.join(' ' + p for p in parts)
def nums(b):
    try:
        return [int(x) for x in b.split(',')] if b else []
    except ValueError:
        return None


def clamp_pan(x): c = sv['cfg']; return max(-c[1], min(c[1], x))
def clamp_tilt(x): c = sv['cfg']; return max(0, min(c[5], x))


def run_cmd(k, b):
    global lim, rng, dir_, wheels
    v = nums(b)
    if v is None:
        out(f'ERR {k} bad numbers (got {b})'); return
    if k == 'Z':
        if len(v) != 3 or not all(1 <= x <= 400 for x in v):
            out(f'ERR Z needs 3 numbers 1-400 (got {b})'); return
        lim, rng = [v[0], v[1], v[1]], v[2]; out(f'OK limits front={v[0]} side={v[1]} range={v[2]}')
    elif k == 'M':
        if len(v) != 2 or not all(-100 <= x <= 100 for x in v):
            out(f'ERR M needs 2 numbers -100..100 (got {b})'); return
        if v == [0, 0]:
            dir_, wheels = 'S', (0, 0); return
        if v[0] + v[1] > 0 and near():
            dir_, wheels = 'S', (0, 0); out('BLOCKED forward: ' + ' '.join(near())); return
        if v[0] + v[1] < 0 and near_back():
            dir_, wheels = 'S', (0, 0); out('BLOCKED backward: ' + ' '.join(near_back())); return
        dir_, wheels = 'M', (v[0], v[1])
    elif k == 'W':
        if len(v) != 2 or not all(1000 <= x <= 3000 for x in v):
            out(f'ERR W needs 2 numbers 1000-3000 (got {b})'); return
        sv['travel'] = v; out(f'OK travel pan={v[0]} tilt={v[1]}')
    elif k == 'Y':
        ok = (len(v) in (7, 9) and 0 <= v[0] <= 180 and 0 <= v[1] <= 90 and v[2] in (1, -1) and 0 <= v[3] <= 180
              and v[4] in (1, -1) and 0 <= v[5] <= 90 and 10 <= v[6] <= 600)
        if not ok:
            out(f'ERR Y needs Y<centre>,<limit>,<dir>,<mark>,<dir>,<range>,<speed>[,<pan>,<tilt>] (got {b})'); return
        was_on, old = sv['on'], sv['cfg']
        sv['cfg'] = v[:7]
        if not was_on or old is None:
            sv['pan'] = sv['pg'] = clamp_pan(v[7] if len(v) == 9 else 0)
            sv['tilt'] = sv['tg'] = clamp_tilt(v[8] if len(v) == 9 else 0)
        else:   # like the real sketch: keep the servo's real angle, expressed from the NEW centre / mark
            sv['pan'] = (old[0] + old[2] * sv['pan'] - v[0]) * v[2]
            sv['tilt'] = (old[3] + old[4] * sv['tilt'] - v[3]) * v[4]
            sv['pg'], sv['tg'] = clamp_pan(sv['pan']), clamp_tilt(sv['tilt']); sv['moving'] = True
        sv['ps'] = sv['ts'] = float(v[6]); sv['on'] = True
        out(f'OK servos pan centre={v[0]} limit={v[1]} dir={v[2]} tilt mark={v[3]} range={v[5]} dir={v[4]} speed={v[6]}')
        if not sv['moving']:
            out(f"SV pan={round(sv['pan'])} tilt={round(sv['tilt'])} on=1")
    elif k in 'PU':
        if len(v) not in (1, 2) or (len(v) == 2 and not 10 <= v[1] <= 600):
            out(f'ERR {k} needs degrees[,speed] (got {b})'); return
        if sv['cfg'] is None:
            out(f'ERR {k} servos are not set up yet (Y command)'); return
        if k == 'P':
            sv['pg'] = clamp_pan(v[0]); sv['ps'] = float(v[1] if len(v) == 2 else sv['cfg'][6])
        else:
            sv['tg'] = clamp_tilt(v[0]); sv['ts'] = float(v[1] if len(v) == 2 else sv['cfg'][6])
        sv['on'] = True; sv['moving'] = True
        sv['log'].append([round(time.time(), 2), k, v[0]]); del sv['log'][:-60]


def step_to(now, goal, st):
    if goal > now: return goal if goal - now <= st else now + st
    return goal if now - goal <= st else now - st


time.sleep(0.5); out('READY rover_motor v4.3 mega range=400cm (F B L R S 1-9 K ? T V + - X Z M Y P U W)')
out('PINS ENA=5 IN1=6 IN2=7 ENB=10 IN3=8 IN4=9 US front=3/4 left=22/23 right=11/12 rear=24/25 SERVO pan=30 tilt=31 DHT=26 GAS=A1 BAT=A0 I2C=20/21 ENC=18/19')
last_tick, last_write = time.time(), 0
while True:
    r, _, _ = select.select([m], [], [], 0.02)
    if r:
        for ch in os.read(m, 256).decode(errors='ignore'):
            last_rx = time.time()
            logf.write(f"{time.time():.2f} {ch}\n"); logf.flush()
            if cmd:
                if ch in ';\r\n':
                    run_cmd(cmd, buf); cmd = None; continue
                if (ch.isdigit() or ch in ',-') and time.time() - cmd_t < 0.3:
                    buf += ch; continue
                cmd = None                                   # a letter: drop the half command
            c = ch.upper()
            if c in ' ;\r\n': continue
            if c in 'ZMYPUW': cmd, buf, cmd_t = c, '', time.time(); continue
            if c.isdigit():
                speed = int(c); out(f'OK speed {speed}')
            elif c == 'F':
                if near(): dir_ = 'S'; out('BLOCKED forward: ' + ' '.join(near()))
                else: dir_ = 'F'; out('OK F')
            elif c == 'B':
                if near_back(): dir_ = 'S'; out('BLOCKED backward: ' + ' '.join(near_back()))
                else: dir_ = 'B'; out('OK B')
            elif c in 'LR': dir_ = c; out('OK ' + c)
            elif c == 'S': dir_, wheels = 'S', (0, 0); out('OK S')
            elif c == 'X': sv['on'] = False; sv['moving'] = False; out('OK servos relaxed')
            elif c == 'V':                                   # v4.3 raw sensor test
                dir_, wheels = 'S', (0, 0)
                for name, v in zip(('front', 'left', 'right', 'rear'), (d + [-1, -1, -1, -1])[:4]):
                    out(f"RAW {name} idle={'HIGH' if name == 'rear' and v <= 0 else 'LOW'} "
                        + ' '.join([str(v) if v > 0 else 'none'] * 5))
                out('RAW done')
            elif c == '?':
                out(f'STATUS v4.3 mega range={rng}cm front={lim[0]}cm side={lim[1]}cm dir={dir_} speed={speed} guard=on '
                    f"servos={'on' if sv['on'] else 'not-set-up' if sv['cfg'] is None else 'relaxed'} dist=" + ' '.join(map(str, d)))
    now = time.time()
    dt, last_tick = min(0.1, now - last_tick), now
    if sv['on'] and sv['moving']:
        sv['pan'] = step_to(sv['pan'], sv['pg'], sv['ps'] * SLOW * dt)       # FAKE_SERVO_SLOW: slower than told
        sv['tilt'] = step_to(sv['tilt'], sv['tg'], sv['ts'] * SLOW * dt)
        if sv['pan'] == sv['pg'] and sv['tilt'] == sv['tg']:
            sv['moving'] = False; out(f"SV pan={round(sv['pan'])} tilt={round(sv['tilt'])} on=1")
    if servof and now - last_write > 0.1:
        last_write = now
        with open(servof + '.tmp', 'w') as f:
            json.dump({'pan': round(sv['pan'], 1), 'tilt': round(sv['tilt'], 1), 'on': sv['on'], 'cfg': sv['cfg'], 'travel': sv['travel'],
                       'dir': dir_, 'wheels': wheels, 'speed': speed, 'log': sv['log'][-20:]}, f)
        os.replace(servof + '.tmp', servof)
    try:
        d = [int(x) for x in open(distf).read().split()]
        d = (d + [-1, -1, -1, -1])[:4]
    except Exception: pass
    if fwd() and near(): dir_, wheels = 'S', (0, 0); out('OBSTACLE stopped: ' + ' '.join(near()))
    if back() and near_back(): dir_, wheels = 'S', (0, 0); out('OBSTACLE stopped: ' + ' '.join(near_back()))
    if now - last_e > 1.0: last_e = now; out(e_line(now))
    if dir_ != 'S' and now - last_rx > 0.8: dir_, wheels = 'S', (0, 0); out('WATCHDOG stop (no command from Pi)')
    if now - last_d > 0.25: last_d = now; out('D ' + ' '.join(str(v if v <= rng else -1) for v in d))

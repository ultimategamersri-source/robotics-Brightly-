# Fake Mega with firmware v3.3 on a pty (Z front,side,range; sets the collision distances): replies, D distance stream, obstacle guard.
# Distances come from the file given as argv[1] ("front left right", -1 = clear).
import os, pty, sys, time, tty, select
m, s = pty.openpty(); tty.setraw(s)
print(os.ttyname(s), flush=True)
distf, logf = sys.argv[1], open(sys.argv[2], 'w')
d, speed, last_rx, last_d = [-1, -1, -1], 6, time.time(), 0
lim, rng, zbuf = [25, 15, 15], 400, None
def out(t): os.write(m, (t + '\r\n').encode())
def near():
    return [f"{n} {v}cm" for n, v, l in zip(('front', 'left', 'right'), d, lim) if 0 < v <= rng and v < l]
time.sleep(0.5); out('READY rover_motor v3.3 mega range=400cm (F B L R S 1-9 K ? T + - Z)')
while True:
    r, _, _ = select.select([m], [], [], 0.05)
    if r:
        for ch in os.read(m, 64).decode(errors='ignore'):
            last_rx = time.time(); c = ch.upper()
            logf.write(f"{time.time():.2f} {c}\n"); logf.flush()
            if zbuf is not None:
                if c in ';\r\n':
                    try:
                        v = [int(x) for x in zbuf.split(',')]
                        assert len(v) == 3 and all(1 <= x <= 400 for x in v)
                        lim, rng = [v[0], v[1], v[1]], v[2]; out(f'OK limits front={v[0]} side={v[1]} range={v[2]}')
                    except Exception: out('ERR Z needs 3 numbers 1-400, e.g. Z25,15,400; got ' + zbuf)
                    zbuf = None
                else: zbuf += c
                continue
            if c == 'Z': zbuf = ''
            elif c.isdigit(): speed = int(c); out(f'OK speed {speed}')
            elif c == 'F':
                if near(): d_ = 'S'; out('BLOCKED forward: ' + ' '.join(near()))
                else: out('OK F')
                dir_ = 'F' if not near() else 'S'; globals()['dir'] = dir_
            elif c in 'BLR': globals()['dir'] = c; out('OK ' + c)
            elif c == 'S': globals()['dir'] = 'S'; out('OK S')
            elif c == '?': out(f'STATUS v3.3 mega range={rng}cm front={lim[0]}cm side={lim[1]}cm dir=' + globals().get('dir', 'S') + ' speed=' + str(speed) + ' guard=on dist=' + ' '.join(map(str, d)))
    try: d = [int(x) for x in open(distf).read().split()]
    except Exception: pass
    if globals().get('dir', 'S') == 'F' and near(): globals()['dir'] = 'S'; out('OBSTACLE stopped: ' + ' '.join(near()))
    if globals().get('dir', 'S') != 'S' and time.time() - last_rx > 0.8: globals()['dir'] = 'S'; out('WATCHDOG stop (no command from Pi)')
    if time.time() - last_d > 0.25: last_d = time.time(); out('D ' + ' '.join(str(v if v <= rng else -1) for v in d))

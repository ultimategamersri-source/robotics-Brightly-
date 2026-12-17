#!/usr/bin/env python3
"""Whole-story tests for the camera head + life engine on the fake robot, in a closed loop:
fake_world.py draws a person (a face photo) into the camera picture from where the head and body point,
the real face detector finds them, the real life engine moves the head / wheels, the fake Arduino
(sketch v4) moves the servos within their limits, and fake_world.py moves the robot.

    cd /tmp/brightly_fake && python3 ~/robotics-Brightly-/tools/dev/life_scenarios.py FACE.jpg
Needs the fake robot started with VENV (OpenCV + face models): see tools/dev/README.md.
Prints "FAILED: none" when every check passed.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import base64

W = os.environ.get('W', '/tmp/brightly_fake')
URL = 'http://localhost:8830'
AUTH = 'Basic ' + base64.b64encode(b'a:pw').decode()
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fails = []


def api(path, body=None):
    req = urllib.request.Request(URL + '/api/' + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={'Authorization': AUTH, 'X-Brightly': '1', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def jread(name, default=None):
    try:
        with open(os.path.join(W, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def person(angle, dist, visible=True):
    with open(os.path.join(W, 'person.json.tmp'), 'w') as f:
        json.dump({'angle': angle, 'dist': dist, 'visible': visible}, f)
    os.replace(os.path.join(W, 'person.json.tmp'), os.path.join(W, 'person.json'))


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f' | {extra}' if extra else ''), flush=True)
    if not ok:
        fails.append(name)


def wait_for(fn, timeout, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(step)
    return None


def life():
    return api('life')


def said_since(t0, text):
    try:
        day = time.strftime('%Y-%m-%d')
        with open(os.path.join(W, 'logs', f'{day}.jsonl')) as f:
            return any(text.lower() in json.loads(l).get('text', '').lower() and json.loads(l).get('t', 0) >= t0
                       for l in f if l.strip())
    except OSError:
        return False


def main():
    face = sys.argv[1]
    person(0, 6.0, visible=False)
    world = subprocess.Popen([sys.executable, os.path.join(REPO, 'tools/dev/fake_world.py'), W, face],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        run()
    finally:
        world.terminate()
        api('state', {'mode': 'standby', 'power': True, 'life': {'auto_move': False}})
    print('FAILED: ' + (', '.join(fails) if fails else 'none'))
    return 1 if fails else 0


def run():
    api('life', {'action': 'forget_recent'})                 # other tests may have shown this face already
    api('life', {'action': 'set_station'})                   # its spot = where the fake world starts
    api('state', {'power': True, 'mode': 'standby', 'greet_people': True, 'greet_strangers': True,
                  'life': {'enabled': True, 'auto_move': False, 'interest_s': 5, 'lively': False, 'look_behind': False,
                           'hfov': 62, 'vfov': 48, 'mirror_x': False, 'mirror_y': False}})
    # ---------- 1. servos stay off until set up; the set-up wizard ----------
    api('state', {'scan': {'calibrated': False, 'pan_dir': 1, 'tilt_dir': 1, 'look_level': 0}})
    time.sleep(1.0)
    st = api('scan')
    check('servos: not set up -> console says so', 'not set up' in (st['rig'].get('error') or ''), st['rig'].get('error'))
    r = api('scan', {'action': 'test', 'test': 'setup_middle'})
    sv = wait_for(lambda: (jread('servos.json') or {}).get('cfg'), 3)
    check('wizard: centre both -> Y with centre 90 / mark 90', r.get('ok') and sv and sv[0] == 90 and sv[3] == 90, str(sv))
    r = api('scan', {'action': 'test', 'test': 'setup_show_right'})
    log = (jread('servos.json') or {}).get('log', [])
    check('wizard: show right = P30 then back to P0', r.get('ok') and any(l[1] == 'P' and l[2] == 30 for l in log)
          and abs((jread('servos.json') or {}).get('pan', 9)) < 1, str(log[-3:]))
    r = api('scan', {'action': 'test', 'test': 'setup_flip_tilt'})
    check('wizard: other way flips tilt_dir', api('state')['scan']['tilt_dir'] == -1)
    api('scan', {'action': 'test', 'test': 'setup_flip_tilt'})
    r = api('scan', {'action': 'test', 'test': 'setup_done'})
    s = api('state')['scan']
    check('wizard: done -> calibrated, centre/mark 90', r.get('ok') and s['calibrated'] and s['pan_center'] == 90
          and s['tilt_mark'] == 90, r.get('message') or r.get('error'))
    for t, want in (('look_left', -90), ('look_right', 90), ('front', 0)):
        api('scan', {'action': 'test', 'test': t})
        got = wait_for(lambda: abs((jread('servos.json') or {}).get('pan', 999) - want) < 1.5 and jread('servos.json'), 4)
        check(f'test button {t} -> pan {want}', bool(got), str((jread('servos.json') or {}).get('pan')))
    api('scan', {'action': 'test', 'test': 'level_up'})
    api('scan', {'action': 'test', 'test': 'level_down'})
    check('level up/down keeps 0..range', 0 <= api('state')['scan']['look_level'] <= 90)
    # ---------- 1b. the easy Head position card (session 10b) ----------
    api('scan', {'action': 'test', 'test': 'front'}); time.sleep(0.8)
    c0 = api('state')['scan']['pan_center']
    api('scan', {'action': 'test', 'test': 'jog_pan:10'})
    p1 = (jread('servos.json') or {}).get('pan')
    check('head card: jog 10° right moves the head 10° (Alive holds still meanwhile)', p1 is not None and abs(p1 - 10) <= 1.5, str(p1))
    time.sleep(1.5)
    check('head card: Alive leaves the head alone while you adjust it', abs((jread('servos.json') or {}).get('pan', 99) - 10) <= 1.5,
          str((jread('servos.json') or {}).get('pan')))
    r = api('scan', {'action': 'test', 'test': 'set_front'})
    c1 = api('state')['scan']['pan_center']
    check('head card: "This is the FRONT" moves the centre by 10°', c1 == c0 + 10, f'{c0} -> {c1} | {r.get("message")}')
    api('scan', {'action': 'test', 'test': 'jog_pan:-10'}); api('scan', {'action': 'test', 'test': 'set_front'})
    check('head card: and back', api('state')['scan']['pan_center'] == c0)
    api('state', {'scan': {'pan_travel': 120}})
    tv = wait_for(lambda: ((jread('servos.json') or {}).get('travel') or [0])[0] == 2280 and jread('servos.json'), 4)
    check('turn range 120 % -> W2280 sent to the Arduino', bool(tv), str((jread('servos.json') or {}).get('travel')))
    api('state', {'scan': {'pan_travel': 100}})
    wait_for(lambda: ((jread('servos.json') or {}).get('travel') or [0])[0] == 1900, 4)
    check('turn range back to 100 % keeps the front', api('state')['scan']['pan_center'] == c0, str(api('state')['scan']['pan_center']))
    # ---------- 1c. Camera check (KK: "a disconnect between the camera's left/right and the servos") ----------
    # FAKE_CAM_MIRROR=x (or xy) makes the fake camera mirrored (upside down): the check must find and fix it
    mirror = os.environ.get('FAKE_CAM_MIRROR', '')
    r = api('scan', {'action': 'test', 'test': 'camera_check'})
    lf = api('state')['life']
    check('camera check measures the view and the mirroring', r.get('ok') and 55 <= lf['hfov'] <= 76 and 42 <= lf['vfov'] <= 60
          and lf.get('mirror_x') == ('x' in mirror) and lf.get('mirror_y') == ('y' in mirror),
          f"{r.get('message') or r.get('error')} | {lf.get('hfov')} {lf.get('vfov')} {lf.get('mirror_x')} {lf.get('mirror_y')}")
    api('scan', {'action': 'test', 'test': 'done'})
    # ---------- 2. someone appears: turns to them, says hello, offers help ----------
    t0 = time.time()
    # 2.3 m: the fake camera's faces read ~20 % too close (2.0 m -> 1.54 m after the Camera check's 69° view), right at
    # the 1.5 m "came close" line, so 2.0 m failed "no interest" on a few cm of noise once the head centred faces better
    person(20, 2.3)
    g = wait_for(lambda: life()['state'] in ('greet', 'offer') and life(), 25)   # walking there + confirming takes a while
    check('person at +20°: greet', bool(g), (g or life())['state'])
    ok = wait_for(lambda: any(said_since(t0, w) for w in ('help', 'assist', 'do for you')), 8)   # session 11: the hello can mention the day
    check('said hello + offers help', bool(ok))
    aim = wait_for(lambda: abs((jread('world_state.json') or {}).get('off', 99)) < 8 and jread('world_state.json'), 8)
    ws = jread('world_state.json') or {}
    check('head turned to the person (face near the middle of the picture)', bool(aim),
          f"pan {ws.get('pan')} bearing {ws.get('bearing')} off {ws.get('off')}")
    check('tilt went up to the face (never below the mark)', (ws.get('tilt') or 0) > 5, str(ws.get('tilt')))
    lf = wait_for(lambda: life()['state'] == 'idle' and life(), 16)
    check('no interest for 5 s -> back to watching', bool(lf), (lf or life())['msg'])
    check('not moving by itself (auto_move off)', (jread('servos.json') or {}).get('dir') == 'S')
    # ---------- 3. the head keeps looking at people it already greeted ----------
    person(-40, 2.0)
    ok = wait_for(lambda: abs((jread('world_state.json') or {}).get('off', 99)) < 10
                  and (jread('world_state.json') or {}).get('pan', 0) < -20, 12)
    ws = jread('world_state.json') or {}
    check('person walks to -40°: head follows', bool(ok), f"pan {ws.get('pan')} off {ws.get('off')}")
    # ---------- 4. talking to it = interest ----------
    api('instruct', {'text': 'hello robot, can you help me', 'source': 'tablet'})
    lf = wait_for(lambda: life()['state'] == 'engaged' and life(), 5)
    check('a customer talks -> engaged', bool(lf), life()['state'])
    # ---------- 5. follow me (moving by itself switched on) ----------
    r = api('instruct', {'text': 'follow me', 'source': 'tablet'})
    check('follow me with moving OFF -> polite refusal', 'not allowed to drive' in (r.get('reply') or ''), r.get('reply'))
    api('state', {'life': {'auto_move': True, 'max_speed': 5, 'follow_cm': 100}})
    r = api('instruct', {'text': 'follow me', 'source': 'tablet'})
    check('follow me -> "I shall follow you"', 'follow you' in (r.get('reply') or ''), r.get('reply'))
    check('state follow', life()['state'] == 'follow', life()['state'])
    person(-40, 3.0)
    moved = wait_for(lambda: (jread('servos.json') or {}).get('dir') == 'M', 6)
    check('person walks away -> wheels drive (M command)', bool(moved), str((jread('servos.json') or {}).get('wheels')))
    close = wait_for(lambda: 0.7 < (jread('world_state.json') or {}).get('dist', 9) < 1.5, 20)
    ws = jread('world_state.json') or {}
    check('caught up to ~1 m behind the person', bool(close), f"dist {ws.get('dist')} robot {ws.get('robot')}")
    stopped = wait_for(lambda: (jread('servos.json') or {}).get('dir') == 'S', 6)
    check('stops at the follow distance', bool(stopped), str((jread('servos.json') or {}).get('dir')))
    # ---------- 6. beyond the head's reach: the body turns ----------
    rob0 = (jread('world_state.json') or {}).get('robot', [0, 0, 0])[2]
    person(150, 1.5)
    turned = wait_for(lambda: abs(((jread('world_state.json') or {}).get('robot', [0, 0, 0])[2] - rob0)) > 60, 15)
    ws = jread('world_state.json') or {}
    check('person goes behind -> the body turns toward them', bool(turned), f"robot {ws.get('robot')} bearing {ws.get('bearing')}")
    # ---------- 7. stop following ----------
    r = api('instruct', {'text': 'stop following me', 'source': 'tablet'})
    check('stop following -> reply + engaged', 'stop following' in (r.get('reply') or '') and life()['state'] == 'engaged',
          f"{r.get('reply')} / {life()['state']}")
    person(150, 3.0)
    time.sleep(2.5)
    sv = jread('servos.json') or {}
    w = sv.get('wheels') or [0, 0]
    on_spot = sv.get('dir') in ('S', 'L', 'R') or (sv.get('dir') == 'M' and w[0] == -w[1])   # turning to face them is fine
    check('after stop following it does not drive after them (may turn on the spot)',
          on_spot and (jread('world_state.json') or {}).get('dist', 0) > 2.0, f"{sv.get('dir')} {w} {jread('world_state.json')}")
    # ---------- 8. go back to its spot ----------
    r = api('instruct', {'text': 'go back to your spot', 'source': 'tablet'})
    check('go back to your spot -> going', 'go back' in (r.get('reply') or ''), r.get('reply'))
    back = wait_for(lambda: life()['state'] == 'idle' and life(), 40)
    ws = jread('world_state.json') or {}
    rx, ry, rh = ws.get('robot', [9, 9, 0])
    check('back at its spot (within 0.5 m of the start)', bool(back) and (rx * rx + ry * ry) ** 0.5 < 0.5,
          f"robot {ws.get('robot')} life {(back or life())['msg']}")
    # ---------- 8b. watching (session 11, KK: "stop and look at them for a minute, then search") ----------
    person(30, 2.0)
    trace = []

    def on_them():
        ws_ = jread('world_state.json') or {}
        trace.append(f"{ws_.get('off')}/{life()['state'][:3]}")
        return abs(ws_.get('off', 99)) < 10 and ws_
    seen = wait_for(on_them, 45, step=0.5)            # they may be beside / behind it after going back: finding takes a while
    time.sleep(6)
    ws = jread('world_state.json') or {}
    check('idle: keeps watching a person in view (head stays on them)', bool(seen) and abs(ws.get('off', 99)) < 12,
          f"off {ws.get('off')} pan {ws.get('pan')} state {life()['state']} | trace {' '.join(trace[-40:])}")
    person(30, 2.0, visible=False)
    time.sleep(7)
    ws = jread('world_state.json') or {}
    check('idle: lost them -> keeps looking at their spot (no look-around)', abs(ws.get('bearing', 0) - ws.get('pan', 99)) < 25,
          f"pan {ws.get('pan')} bearing {ws.get('bearing')}")
    # ---------- 9. crisis plan (session 11): ask the operator, ask people if they are ok, leave the ones who know ----------
    api('state', {'life': {'auto_move': False}, 'crisis': {'ask_operator': True, 'wait_s': 45}})
    person(20, 2.0)
    t0 = time.time()
    api('state', {'mode': 'crisis'})
    check('crisis: tells people it asks the operator', bool(wait_for(lambda: said_since(t0, 'asking my operator'), 12)))
    cr = api('crisis')
    check('crisis: console card asks how to proceed, with a countdown',
          cr.get('asking') and (cr.get('wait_s') or 0) > 20 and 'search' in (cr.get('choices') or {}), str(cr)[:200])
    al = [a.get('text', '') for a in (api('state').get('alerts') or [])]
    check('crisis: the operator gets an alert to choose', any('how should Brightly proceed' in a for a in al), str(al[-3:]))
    check('crisis: person seen -> asks if they are all right',
          bool(wait_for(lambda: said_since(t0, 'are you all right'), 15)))
    al = [a.get('text', '') for a in (api('state').get('alerts') or [])]
    check('crisis: the operator gets an alert with the direction', any('Person found' in a for a in al), str(al[-3:]))
    r = api('crisis', {'action': 'decide', 'decision': 'stay'})
    cr = api('crisis')
    check('crisis: operator chooses "stay" on the console',
          cr.get('decision') == 'stay' and cr.get('by') == 'operator' and not cr.get('asking'), str(r)[:120])
    r = api('instruct', {'text': 'no need, I already know the way', 'source': 'tablet'})
    cr = api('crisis')
    ppl = cr.get('people') or []
    check('crisis: "no need, I know the way" -> leaves them and looks for others',
          'others' in (r.get('reply') or '') and any(p.get('status') == 'knows_way' for p in ppl),
          f"{r.get('reply')} | {[p.get('status') for p in ppl]}")
    api('state', {'mode': 'standby'})
    time.sleep(1.5)
    # nobody answers the operator question -> it searches by itself; a hurt person -> report + stay with them
    api('state', {'crisis': {'wait_s': 10}})
    person(-30, 1.5)
    t0 = time.time()
    api('state', {'mode': 'crisis'})
    got = wait_for(lambda: (lambda c: c.get('decision') == 'search' and c.get('by') == 'timeout' and c)(api('crisis')), 20)
    check('crisis: no answer from the operator in time -> searches by itself', bool(got), str(api('crisis'))[:160])
    wait_for(lambda: said_since(t0, 'are you all right'), 15)
    r = api('instruct', {'text': "I'm hurt, I can't walk", 'source': 'tablet'})
    al = [a.get('text', '') for a in (api('state').get('alerts') or [])]
    check('crisis: "I am hurt" -> stays with them + tells the operator',
          'stay with you' in (r.get('reply') or '') and any('HURT' in a for a in al), f"{r.get('reply')} | {al[-2:]}")
    api('state', {'mode': 'standby', 'crisis': {'wait_s': 45}})
    # ---------- 10. switched off: head down + relaxed, no watching ----------
    api('state', {'power': False})
    off = wait_for(lambda: life()['state'] == 'off' and not (jread('servos.json') or {}).get('on'), 8)
    check('power off -> life off, servos relaxed', bool(off), f"{life()['state']} {jread('servos.json')}")
    check('power off -> perception stopped', not life()['perception']['running'])
    api('state', {'power': True})
    on = wait_for(lambda: life()['state'] == 'idle' and life()['perception']['running'] and life(), 12)
    check('power on -> watching again', bool(on), life()['state'])
    # ---------- 11. heat guard (session 10): warm from 75 °C, rests from 79 °C until under 72 °C ----------
    tf = os.path.join(W, 'temp.txt')
    for c, want in ((76500, 'warm'), (79500, 'hot'), (74000, 'hot'), (71000, 'ok')):
        open(tf, 'w').write(str(c))
        got = wait_for(lambda: life().get('heat') == want, 12)
        check(f'heat: {c / 1000:g} °C -> {want}', bool(got), str(life().get('heat')))
        if want == 'hot' and c == 79500:
            check('heat: hot -> stopped watching (perception off)', bool(wait_for(lambda: not life()['perception']['running'], 6)))
    check('heat: cooled down -> watching again', bool(wait_for(lambda: life()['perception']['running'], 12)))
    open(tf, 'w').write('55000')
    # ---------- limits were never broken ----------
    sv = jread('servos.json') or {}
    check('servo log: pan never beyond ±90, tilt never below the mark',
          all(-90 <= l[2] <= 90 for l in sv.get('log', []) if l[1] == 'P')
          and all(l[2] >= 0 for l in sv.get('log', []) if l[1] == 'U'), str(sv.get('log', [])[-6:]))


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Session 16 checks on the fake robot (KK: "i asked it to look at the front .. it is not looking front ... i want it to
have some control, some intelligence"; "alive only when it sees no one by face ... wait until they leave or another
voice is asking"; "make the robot learn ... so that it tracks perfectly human faces and not that clumsy").

    FAKE_CLOUD=1 VENV=/tmp/cvenv MODELS=/tmp/models tools/dev/run_fake_robot.sh
    cd /tmp/brightly_fake && python3 ~/robotics-Brightly-/tools/dev/session16.py FACE.jpg
FACE.jpg: a face photo (like life_scenarios.py). Takes about 6 minutes. Prints "FAILED: none" when every check passed.
Parts: 1 head commands (quick words and the AI's action tags), 2 photo / watch / a report in the chat, 3 Alive stays with
a face (no look-around break), 4 a voice but no face in view -> it looks for them, 5 head notes, 6 the head learns a
picture size that is wrong in Settings (fake_world with FAKE_SERVO_SCALE=1.6: the head turns 1.6x what the servo says).
"""
import math
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from life_scenarios import api, jread, person, check, fails, wait_for, W, REPO   # noqa: E402


def say(text, source='portal'):
    r = api('instruct', {'text': text, 'source': source})
    return r.get('reply') or r.get('error') or ''


def servo():
    return jread('servos.json') or {}


def world():
    return jread('world_state.json') or {}


def held():
    return (api('scan').get('rig') or {}).get('held_why') or ''


def brain_log():
    try:
        with open(os.path.join(W, 'brain.log')) as f:
            return f.read()
    except OSError:
        return ''


def life():
    return api('life')


def gallery():
    return api('gallery')


def start_world(face, **env):
    return subprocess.Popen([sys.executable, os.path.join(REPO, 'tools/dev/fake_world.py'), W, face],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ, **env))


def on_person(limit=8.0):
    s = world()
    return s.get('seen') and abs(s.get('off', 99)) < limit


def part1_head():
    print('--- 1 head commands', flush=True)
    person(25, 3.0, visible=False)                         # 3 m: the face is in the picture with the head level
    time.sleep(2.0)
    n0 = len(brain_log())
    r = say('turn your head to the right')
    ok = wait_for(lambda: servo().get('pan', 0) > 40, 5)
    check('"turn your head to the right" -> the head turns right', 'right' in r.lower() and bool(ok),
          f"{r} | pan {servo().get('pan')}")
    check('... and is held there (Alive leaves it alone)', 'right' in held(), held())
    r = say('look at the front')
    ok = wait_for(lambda: abs(servo().get('pan', 99)) < 1.5, 5)
    check('"look at the front" -> the head looks to the front', r.startswith('Looking to the front') and bool(ok),
          f"{r} | pan {servo().get('pan')}")
    check('... held: "asked to look to the front"', 'front' in held(), held())
    person(25, 3.0, visible=True)                          # someone in the picture: Alive would turn to them
    t0, worst, seen = time.time(), 0.0, False
    while time.time() - t0 < 8:
        worst = max(worst, abs(servo().get('pan', 0)))
        seen = seen or bool(world().get('seen'))
        time.sleep(0.2)
    check('a face in the picture for 8 s: the head STAYS at the front (KK asked)', seen and worst < 1.5,
          f'seen {seen}, max pan {worst:.1f}')
    r = say('look around again')
    check('"look around again" -> free again', 'look around by myself' in r and held() == '', f'{r} | held {held()!r}')
    ok = wait_for(lambda: on_person(), 15)
    check('... and now it turns to the person', bool(ok), str(world())[:160])
    check('no wheel moved for any of these', '[motor:' not in brain_log()[n0:] and servo().get('dir', 'S') == 'S',
          servo().get('dir'))
    # words the quick commands don't know: the AI answers with an action tag ([LOOK:FRONT]), the robot does it
    person(25, 3.0, visible=False)
    time.sleep(1.0)
    say('look to the left')
    wait_for(lambda: servo().get('pan', 0) < -40, 5)
    r = say("could you point your gaze at what's ahead of you")
    ok = wait_for(lambda: abs(servo().get('pan', 99)) < 1.5, 5)
    check('AI path: "point your gaze at what\'s ahead of you" -> front', bool(ok) and 'front' in held(),
          f"{r} | pan {servo().get('pan')} held {held()!r}")
    check('... the tag is not said or shown', '[' not in r and r.strip() != '', r)
    r = say('do your own thing with your head')
    check('AI path: "do your own thing with your head" -> free', held() == '' and '[' not in r, f'{r} | {held()!r}')
    n1 = len(brain_log())
    tilt0 = servo().get('tilt', 0)
    r = say('tip your noggin back')
    ok = wait_for(lambda: servo().get('tilt', 0) > tilt0 + 10, 5)
    dirs = set()
    t0 = time.time()
    while time.time() - t0 < 3.5:
        dirs.add(servo().get('dir', 'S'))
        time.sleep(0.1)
    check('AI path: "tip your noggin back" -> looks up', bool(ok), f"{r} | tilt {tilt0} -> {servo().get('tilt')}")
    check('... the AI also wrote a wheel tag: the wheels do NOT move for a head request',
          dirs == {'S'} and '[motor:' not in brain_log()[n1:], f'{dirs}')
    say('look around again')


def part2_photo_watch():
    print('--- 2 photo, watch, a report in the chat', flush=True)
    person(0, 1.6, visible=True)
    wait_for(lambda: on_person(), 15)
    n0 = len(gallery().get('photos', []))
    r = say('take a selfie of me', source='tablet')
    ok = wait_for(lambda: len(gallery().get('photos', [])) > n0, 15)
    check('"take a selfie of me" -> a photo in the Gallery', bool(ok), r)
    turns = api('session').get('turns', [])
    t = next((x for x in reversed(turns) if x.get('user') == 'take a selfie of me'), {})
    check('... and the photo is in the chat (the turn has it)', bool(t.get('photo')), str(t)[:200])
    n0 = len(gallery().get('photos', []))
    r = say('could you capture this moment with me', source='tablet')
    ok = wait_for(lambda: len(gallery().get('photos', [])) > n0, 20)
    turns = api('session').get('turns', [])
    t = next((x for x in reversed(turns) if 'capture this moment' in x.get('user', '')), {})
    check('AI path ([PHOTO:me]): "capture this moment with me" -> a photo, shown in the chat',
          bool(ok) and bool(t.get('photo')) and '[' not in t.get('bot', ''), f"{r} | {str(t)[:160]}")
    r = say('give me a shout whenever a cat walks in')
    rules = [x['what'] for x in gallery()['watch']['rules']]
    check('AI path ([WATCH:cat]): "give me a shout whenever a cat walks in" -> a watch rule',
          any('cat' in w for w in rules), f'{r} | {rules}')
    r = say('call off all the lookouts')        # ("forget ..." is the memory's word: "forget my birthday")
    check('AI path ([UNWATCH:ALL]): "call off all the lookouts" -> no rules', gallery()['watch']['rules'] == [],
          f"{r} | {gallery()['watch']['rules']}")
    person(0, 1.6, visible=False)
    time.sleep(3.0)
    r = say('report me if you see a face')
    t0 = time.time() - 1
    person(0, 1.6, visible=True)
    rep = wait_for(lambda: [x for x in api('session').get('turns', []) if x.get('kind') == 'report' and x['t'] >= t0], 25)
    check('a watch report appears IN THE CHAT (KK: "instead of in the gallery report")', bool(rep),
          str(api('session').get('turns', [])[-2:])[:200])
    if rep:
        check('... with its photo', bool(rep[-1].get('photo')), str(rep[-1])[:160])
    say('stop reporting')


def part3_stays():
    print('--- 3 a face in view: it stays with them (no look-around break after a minute)', flush=True)
    person(0, 1.6, visible=False)
    time.sleep(2.0)
    person(20, 2.0, visible=False)                         # walks there unseen, then stands there
    time.sleep(1.5)
    person(20, 2.0, visible=True)
    ok = wait_for(lambda: on_person(6), 20)
    check('turns to the person', bool(ok), str(world())[:120])
    t0, n, good, worst, msgs = time.time(), 0, 0, 0.0, set()
    while time.time() - t0 < 75:
        s = world()
        n += 1
        if s.get('seen') and abs(s.get('off', 99)) < 10:
            good += 1
        else:
            worst = max(worst, abs(s.get('off', 99)))
        if n % 10 == 0:
            msgs.add(life().get('msg', ''))
        time.sleep(0.5)
    check('75 s with a face in view: the head stays on them (95% of the time)', good >= 0.95 * n,
          f'{good}/{n}, worst {worst:.0f}°')
    check('... the console says what it does (not a hold that is over)',
          not any(m.startswith(('holding still', 'head held')) for m in msgs), '; '.join(sorted(msgs))[:200])


def part4_voice():
    print('--- 4 a voice, no face in view: it looks for them', flush=True)
    person(20, 2.0, visible=False)
    ok = wait_for(lambda: life().get('state') == 'idle', 60, step=0.5)
    check('they left -> back to idle', bool(ok), life().get('state'))
    person(-55, 2.0, visible=False)                        # walks there unseen: out of the picture (head at +20)
    time.sleep(3.5)
    person(-55, 2.0, visible=True)
    time.sleep(0.3)
    was_seen = bool(world().get('seen'))
    say('hello? can you help me', source='tablet')
    msg = wait_for(lambda: 'talking but I see no face' in life().get('msg', '') and life()['msg'], 3, step=0.1)
    check('a voice, no face in view -> "someone is talking but I see no face: looking for them"',
          bool(msg) and not was_seen, f'{msg} (in the picture before: {was_seen})')
    ok = wait_for(lambda: on_person(), 16)
    check('... the head sweeps and finds them at -55°', bool(ok), str(world())[:160])


def part5_notes():
    print('--- 5 head notes', flush=True)
    hn = life().get('head_notes') or {}
    check('status has head notes', all(k in hn for k in ('pan', 'tilt', 'settle_s', 'gain', 'turns')), str(hn)[:200])
    print(f"  notes so far: turns {hn.get('turns')}, measured {hn.get('measured')}, pan {hn.get('pan')}, "
          f"settle {hn.get('settle_s')}", flush=True)
    check('its turns to people were counted', (hn.get('turns') or 0) >= 1, str(hn.get('turns')))
    r = api('life', {'action': 'forget_head_notes'})
    hn = life().get('head_notes') or {}
    check('"Forget head notes" starts again', r.get('ok') is not False and hn.get('measured') == 0
          and hn.get('pan', {}).get('samples') == 0, str(hn)[:200])


def part6_learns(face, w):
    print('--- 6 the head turns 1.6x what the servo says: it learns that', flush=True)
    w.terminate()
    w.wait()
    w = start_world(face, FAKE_SERVO_SCALE='1.6')
    api('life', {'action': 'forget_head_notes'})
    side, hn = 1, {}
    for i in range(16):
        s = world()
        base = s.get('pan', 0.0)                           # where the head really looks now
        person(base + side * 22, 2.0, visible=False)
        time.sleep(2.0)
        person(base + side * 22, 2.0, visible=True)
        wait_for(lambda: on_person(5), 10)
        time.sleep(1.5)
        side = -side
        hn = life().get('head_notes') or {}
        if (hn.get('pan') or {}).get('learned') and i >= 9:
            break
    p = hn.get('pan') or {}
    print(f"  after {i + 1} turns: {p}, turns {hn.get('turns')}, off after a turn {hn.get('err_now')}° "
          f"(at first {hn.get('err_first')}°), overshoot {hn.get('overshoot_pct')}%", flush=True)
    # a real (rectilinear) lens, like fake_world's: near the middle of the picture a face moves ~10% less per degree
    # than "62° across" says (2*tan(31°) = 68.9° there); the notes measure the middle, where the head steers
    real = math.degrees(2 * math.tan(math.radians(31))) / 1.6
    check('it measured the picture size by itself (6 turns or more)', p.get('learned') is True, str(p))
    check(f'... about {real:.0f} servo degrees (Settings say 62)', abs((p.get('fov') or 0) - real) < 0.12 * real,
          str(p.get('fov')))
    log = ' '.join(x.get('text', '') if isinstance(x, dict) else str(x) for x in hn.get('log') or [])
    check('... and noted it in its own words', 'measured the picture across' in log, log[:200])
    return w


def main():
    face = sys.argv[1]
    person(0, 6.0, visible=False)
    w = start_world(face)
    try:
        api('life', {'action': 'forget_recent'})
        api('life', {'action': 'forget_head_notes'})
        api('state', {'power': True, 'mode': 'standby', 'greet_people': True, 'greet_strangers': True,
                      'life': {'enabled': True, 'auto_move': False, 'lively': False, 'look_behind': False,
                               'look_at_people': True, 'hfov': 62, 'vfov': 48, 'mirror_x': False, 'mirror_y': False},
                      'scan': {'calibrated': True, 'pan_dir': 1, 'tilt_dir': 1, 'look_level': 0, 'pan_center': 90,
                               'tilt_mark': 90, 'pan_travel': 100, 'head_speed': 90}})
        time.sleep(1.5)
        part1_head()
        part2_photo_watch()
        part3_stays()
        part4_voice()
        part5_notes()
        w = part6_learns(face, w)
    finally:
        w.terminate()
        api('state', {'mode': 'standby', 'power': True, 'life': {'auto_move': False}})
    print('FAILED: ' + (', '.join(fails) if fails else 'none'))
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())

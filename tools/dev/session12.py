#!/usr/bin/env python3
"""Session 12 checks on the fake robot (KK's asks): take a photo -> Gallery, "report me if you see a blue
thing" until "stop reporting", "track faces or balls", the school chatbot only when Brightly doesn't know
(+ no emojis spoken), robot mic settings.

    FAKE_CLOUD=1 VENV=/tmp/cvenv MODELS=/tmp/models tools/dev/run_fake_robot.sh
    python3 tools/dev/session12.py FACE.jpg BLUE.jpg PLAIN.jpg
FACE.jpg: a face photo. BLUE.jpg: a plain picture with a blue box in it. PLAIN.jpg: the same without the box.
Prints "FAILED: none" when every check passed.
"""
import base64
import json
import os
import sys
import time
import urllib.request

W = os.environ.get('W', '/tmp/brightly_fake')
URL = 'http://localhost:8830'
AUTH = 'Basic ' + base64.b64encode(b'a:pw').decode()
fails = []


def api(path, body=None, raw=False):
    req = urllib.request.Request(URL + ('/' if raw else '/api/') + path,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={'Authorization': AUTH, 'X-Brightly': '1', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            return (r.status, data) if raw else json.loads(data)
    except urllib.error.HTTPError as e:
        data = e.read()
        return (e.code, data) if raw else json.loads(data or b'{}')


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f' | {extra}' if extra else ''), flush=True)
    if not ok:
        fails.append(name)


def wait_for(fn, timeout, step=0.3):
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


def camera(path):
    with open(os.path.join(W, 'camsrc'), 'w') as f:
        f.write(path or '')


def say(text, source='portal'):
    r = api('instruct', {'text': text, 'source': source})
    return r.get('reply') or r.get('error') or ''


def gallery():
    return api('gallery')


def spoken_since(n0):
    """Lines spoken (the fake aplay log) after line n0."""
    try:
        with open(os.path.join(W, 'aplay.log')) as f:
            return f.read().splitlines()[n0:]
    except OSError:
        return []


def log_lines():
    day = time.strftime('%Y-%m-%d')
    try:
        with open(os.path.join(W, 'logs', f'{day}.jsonl')) as f:
            return [json.loads(l) for l in f if l.strip()]
    except OSError:
        return []


def said_text_since(t0):
    return [e.get('text', '') for e in log_lines()                 # "ROVER-1: I can see ..." is logged as 'saw'
            if e.get('t', 0) >= t0 and (e.get('kind') == 'said' or e.get('text', '').startswith('ROVER-1:'))]


def main():
    face, blue, plain = sys.argv[1:4]
    api('state', {'life': {'enabled': True}})
    camera(plain)
    time.sleep(2)

    # 1 take a photo -> Gallery
    n0 = len(gallery().get('photos', []))
    r = say('take a photo')
    check('"take a photo" -> saved', 'saved the photo in my gallery' in r, r)
    g = gallery()
    check('Gallery has one more photo', len(g.get('photos', [])) == n0 + 1, str(len(g.get('photos', []))))
    p = g['photos'][0] if g.get('photos') else {}
    code, body = api('photos/' + p.get('file', 'x.jpg'), raw=True)
    check('the photo is served as a JPEG', code == 200 and body[:2] == b'\xff\xd8', f'{code} {len(body)} bytes')
    code, _ = api('photos/..%2Fsettings.json', raw=True)
    check('no other file can be read through /photos/', code == 404, str(code))
    r = api('gallery', {'action': 'take'})
    check('console "Take a photo now" works', r.get('ok') is True, json.dumps(r)[:120])
    r = say('can students take photos in the library?')
    check('a question about photos is NOT a photo command', 'saved the photo' not in r, r[:80])
    r = api('gallery', {'action': 'caption', 'id': p.get('id'), 'caption': 'test caption'})
    check('caption a photo', r.get('ok') and r['photo']['caption'] == 'test caption', json.dumps(r)[:120])
    r = api('gallery', {'action': 'delete', 'id': p.get('id')})
    check('delete a photo', r.get('ok') is True and all(x['id'] != p.get('id') for x in gallery()['photos']))

    # 2 "report me if you see a blue thing" ... until "stop reporting"
    r = say('report me if u see blue thing')
    check('watch rule accepted', r.startswith('Very well') and 'blue' in r, r)
    w = gallery()['watch']
    check('Gallery lists the rule', [x['what'] for x in w['rules']] == ['something blue'], json.dumps(w['rules'])[:160])
    t0 = time.time()
    camera(blue)
    rep = wait_for(lambda: [a for a in api('state').get('alerts', []) if a.get('kind') == 'watch' and a['t'] >= t0], 15)
    check('blue thing in view -> reported (console alert)', bool(rep), rep[-1]['text'] if rep else '')
    if rep:
        check('the report has a photo in the Gallery', any(x['id'] == rep[-1].get('photo') and x.get('kind') == 'report'
                                                           for x in gallery()['photos']), str(rep[-1].get('photo')))
    time.sleep(4)
    n = len([a for a in api('state').get('alerts', []) if a.get('kind') == 'watch' and a['t'] >= t0])
    check('still in view: reported once, not again and again', n == 1, str(n))
    camera(plain)
    time.sleep(8)                                   # gone for > 6 s
    t1 = time.time()
    camera(blue)
    rep = wait_for(lambda: [a for a in api('state').get('alerts', []) if a.get('kind') == 'watch' and a['t'] >= t1], 25)
    check('it comes back -> reported again (at most every 20 s)', bool(rep))
    r = say('stop reporting')
    check('"stop reporting" ends it', 'not report' in r and 'blue' in r, r)
    check('no rules left', gallery()['watch']['rules'] == [])
    camera(plain)
    time.sleep(8)
    t2 = time.time()
    camera(blue)
    time.sleep(6)
    n = len([a for a in api('state').get('alerts', []) if a.get('kind') == 'watch' and a['t'] >= t2])
    check('after "stop reporting": never tells again', n == 0, str(n))
    camera(plain)

    # voice ask -> the report is also spoken
    r = say('tell me if you see a blue thing', source='tablet')
    check('watch rule by voice accepted', r.startswith('Very well'), r)
    time.sleep(7)
    t3 = time.time()
    camera(blue)
    ok = wait_for(lambda: any('blue' in s.lower() and 'see' in s.lower() for s in said_text_since(t3)), 15)
    check('asked by voice -> the report is said out loud too', bool(ok), str(said_text_since(t3))[:200])
    say('stop reporting the blue thing', source='tablet')
    check('removed again', gallery()['watch']['rules'] == [])
    camera(plain)

    # console add / remove
    r = api('gallery', {'action': 'watch_add', 'text': 'a red thing'})
    check('console: watch for a red thing', r.get('ok') is True, json.dumps(r)[:120])
    rid = gallery()['watch']['rules'][0]['id']
    r = api('gallery', {'action': 'watch_remove', 'id': rid})
    check('console: stop reporting it', r.get('ok') is True and gallery()['watch']['rules'] == [], json.dumps(r)[:120])
    r = say('tell me when you see a unicorn')
    check('a thing it cannot see -> says so', "can't recognise" in r, r[:100])

    # 3 track faces or balls: the first one found, then only that kind
    api('state', {'life': {'enabled': False}})          # works with Alive off too
    time.sleep(1)
    r = say('track faces or balls')
    check('"track faces or balls" accepted', r.startswith('Tracking') or 'look for' in r, r)
    tk = wait_for(lambda: gallery().get('track'), 5)
    check('tracking (Alive off)', bool(tk) and not tk.get('found'), json.dumps(tk))
    camera(face)
    tk = wait_for(lambda: (gallery().get('track') or {}).get('locked'), 20)
    check('found a face -> locked on faces only', tk == 'a face', str(tk))
    lf = api('life')
    check('life state = track', lf.get('state') == 'track', lf.get('state'))
    r = say('stop tracking')
    check('"stop tracking" ends it', 'stopped tracking' in r.lower(), r)
    check('no tracking any more', not gallery().get('track'))
    api('state', {'life': {'enabled': True}})
    camera(plain)

    # 4 the face watching: 15 s default, only real faces
    life_cfg = api('state').get('life') or {}
    check('face watching default 15 s, only real faces', life_cfg.get('interest_s') == 15 and life_cfg.get('face_only') is True,
          json.dumps({k: life_cfg.get(k) for k in ('interest_s', 'face_only')}))

    # 5 school chatbot only when Brightly doesn't know (needs FAKE_CLOUD=1)
    cl = os.path.join(W, 'chatbot.log')
    n_bot = len(open(cl).read().splitlines()) if os.path.exists(cl) else 0
    api('state', {'chatbot': {'enabled': True, 'who': 'everyone', 'when': 'unknown'}})
    r = say('hello, how are you today?', source='tablet')
    bot_calls = (open(cl).read().splitlines() if os.path.exists(cl) else [])[n_bot:]
    check('small talk: the school chatbot is NOT asked', not any('/ask' in l for l in bot_calls), f'{r[:60]} | {bot_calls[-1:]}')
    t4 = time.time()
    r = say('what time does the library open?', source='tablet')
    bot_calls = (open(cl).read().splitlines() if os.path.exists(cl) else [])[n_bot:]
    check('school fact Brightly does not know -> the school chatbot answers', 'library is open' in r.lower(), r[:120])
    check('one chatbot call', sum('/ask' in l for l in bot_calls) == 1, str(len(bot_calls)))
    said = ' '.join(said_text_since(t4))
    check('no emoji / title / ** in what it says', not any(ord(ch) > 0x2000 and not ch.isalpha() for ch in said)
          and '**' not in said and 'School information' not in said, said[:160])
    n_bot = len(open(cl).read().splitlines())
    r = say('turn left', source='tablet')
    bot_calls = open(cl).read().splitlines()[n_bot:]
    check('a command never goes to the chatbot', not any('/ask' in l for l in bot_calls), r[:60])

    # 6 robot mic settings
    st = api('chatbot')
    check('chatbot "when" setting shown', st.get('when') == 'unknown', json.dumps(st)[:120])
    print('\nFAILED:', ', '.join(fails) or 'none')


if __name__ == '__main__':
    main()

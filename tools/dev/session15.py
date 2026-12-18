#!/usr/bin/env python3
"""Session 15 checks on the fake robot (KK: "the service URL doesn't get used: I asked what is the fees, it says it
doesn't know"). The real AI sometimes answers "I don't know" itself instead of handing the school fact over with
[SCHOOL]; now a school question + a "don't know" answer goes to the school chatbot all the same.

    FAKE_CLOUD=1 VENV=/tmp/cvenv MODELS=/tmp/models tools/dev/run_fake_robot.sh
    python3 tools/dev/session15.py
Prints "FAILED: none" when every check passed.
"""
import base64
import json
import os
import time
import urllib.request

W = os.environ.get('W', '/tmp/brightly_fake')
URL = 'http://localhost:8830'
AUTH = 'Basic ' + base64.b64encode(b'a:pw').decode()
UNSURE = os.path.join(W, 'ai_unsure')
CL = os.path.join(W, 'chatbot.log')
fails = []


def api(path, body=None):
    req = urllib.request.Request(URL + '/api/' + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={'Authorization': AUTH, 'X-Brightly': '1', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b'{}')


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f' | {extra}' if extra else ''), flush=True)
    if not ok:
        fails.append(name)


def asks():
    try:
        return sum('/ask' in l for l in open(CL).read().splitlines())
    except OSError:
        return 0


def say(text, source='tablet'):
    n = asks()
    r = api('instruct', {'text': text, 'source': source})
    return (r.get('reply') or r.get('error') or ''), asks() - n


def main():
    api('state', {'chatbot': {'enabled': True, 'who': 'customers', 'when': 'unknown'}})
    open(UNSURE, 'w').close()
    try:
        r, n = say('what is the fees')
        check('AI says "I don\'t know" to the fees -> the school chatbot answers', 'accounts office' in r.lower() and n == 1,
              f'{n} call(s): {r[:100]}')
        r, n = say('Was kosten die Gebühren?')
        check('German fees question, AI unsure -> the school chatbot is asked', n == 1, f'{n} call(s): {r[:100]}')
        r, n = say('hello, how are you today?')
        check('small talk still never goes to the chatbot', n == 0, f'{n}: {r[:60]}')
        r, n = say('turn left')
        check('a command never goes to the chatbot', n == 0, f'{n}: {r[:60]}')
        r, n = say('what is the fees', source='portal')
        check('the operator\'s question (chatbot set to customers) is not sent', n == 0, f'{n}: {r[:60]}')
    finally:
        os.remove(UNSURE)
    r, n = say('what is the fees')
    check('the AI hands it over with [SCHOOL] -> exactly one chatbot call', 'accounts office' in r.lower() and n == 1,
          f'{n} call(s): {r[:100]}')
    try:
        prompt = open(os.path.join(W, 'cloud_prompt.txt')).read()
    except OSError:
        prompt = ''
    check('the prompt says the [SCHOOL] rule wins over "say you don\'t know"', 'This rule wins over' in prompt, prompt[-200:])
    check('"fees" is no longer given as a mishearing of "keys"', '"fees" for "keys"' not in prompt)
    api('state', {'chatbot': {'enabled': False}})
    open(UNSURE, 'w').close()
    try:
        r, n = say('what is the fees')
        check('chatbot switched off on the Dashboard -> not asked', n == 0, f'{n}: {r[:60]}')
    finally:
        os.remove(UNSURE)
        api('state', {'chatbot': {'enabled': True}})
    print('\nFAILED:', ', '.join(fails) or 'none')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Brightly conversations: every turn is noted on the robot (who said it, how, what the robot
answered), one file per day: ~/brightly_data/conversations/YYYY-MM-DD.jsonl (kept 90 days).
The console shows them on the Conversations page. Also: who is talking (the OPERATOR at the
console or a VISITOR at the robot), and spotting "I want to see the supervisor".

Run on its own to see today's conversations:  python3 brightly_talks.py [YYYY-MM-DD]
"""
import json
import os
import re
import threading
import time

DATA = os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data'))
DIR = os.path.join(DATA, 'conversations')
KEEP_DAYS = 90
_lock = threading.Lock()
_last_cleanup = 0.0

# where an instruction came from -> who said it
SOURCE_WORDS = {
    'portal text': 'operator, typed in the console', 'portal voice': 'operator, spoken in the console',
    'portal say': 'operator, "say exactly"', 'portal test': 'operator, testing the personality',
    'portal': 'operator, console', 'console': 'operator, typed on the Pi',
    'tablet': 'customer, heard by the tablet', 'ears': "customer, heard by the robot's microphone",
    'robot mic': "customer, heard by the robot's microphone",
}


def who(source):
    """'operator' (the person at the control console) or 'visitor' (someone at the robot)."""
    return 'operator' if str(source or '').startswith(('portal', 'console')) else 'visitor'


def how(source):
    return SOURCE_WORDS.get(str(source or ''), f'{who(source)}, {source}')


# "I want to see the supervisor", "can I talk to a real person", "call your manager", "I want to complain"
_HELP_WHO = (r"(?:the |a |an |your |some |to )?(?:supervisor|manager|boss|operator|controller|person in charge|"
             r"someone in charge|somebody in charge|real person|actual person|real human|human being|human|"
             r"staff(?: member)?|someone real|somebody real|person|people|someone|somebody)")
_HELP_ASK = re.compile(
    r"\b(?:want|need|like|wanna|can i|could i|may i|let me|call|get|bring|fetch|see|talk|speak|contact|reach|"
    r"connect me|put me through)\b[\w\s',]{0,25}?\b" + _HELP_WHO + r"\b(?!'s|\s+(?:office|room|desk|is|was))"
    r"|\b(?:i want to|i'd like to|i would like to|i wish to|can i|let me|i need to)\s+(?:make a |file a )?complain", re.I)
_HELP_NEEDS = re.compile(r"supervisor|manager|boss|operator|controller|in charge|real|human|staff|complain|put me through|connect me|"
                         r"(?:talk|speak)\s+(?:to|with)\s+(?:a |some)?(?:one|body|person|people)", re.I)


_ASSIST = re.compile(r"\b(?:need|want|get|request|call|ask for|looking for|i'd like|i would like)\b[\w\s',]{0,20}?"
                     r"\b(?:assistance|an assistant|customer (?:service|care|support)|help ?desk|staff help|human help)\b"
                     r"|^\s*(?:assistance|help me please|i need help|please help me|can someone help me|"
                     r"can somebody help me|someone help me|i need some help)\s*[.!?]*\s*$", re.I)


def wants_supervisor(text):
    """True when a visitor asks for a supervisor, a real person or assistance (not directions to the office)."""
    t = ' '.join(str(text or '').split())
    return bool((_HELP_ASK.search(t) and _HELP_NEEDS.search(t)) or _ASSIST.search(t))


# ---------- the notes on disk ----------
def _path(day):
    return os.path.join(DIR, f'{day}.jsonl')


def note(conv, turn):
    """Append one turn. turn: {'t', 'source', 'who', 'user', 'bot', optional 'help', 'kind'}."""
    global _last_cleanup
    rec = dict(turn, conv=conv)
    rec.setdefault('t', time.time())
    rec['t'] = round(rec['t'], 1)
    day = time.strftime('%Y-%m-%d', time.localtime(rec['t']))
    with _lock:
        os.makedirs(DIR, exist_ok=True)
        with open(_path(day), 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        if time.time() - _last_cleanup > 3600:
            _last_cleanup = time.time()
            for name in os.listdir(DIR):
                try:
                    if time.time() - os.path.getmtime(os.path.join(DIR, name)) > KEEP_DAYS * 86400:
                        os.remove(os.path.join(DIR, name))
                except OSError:
                    pass


def days():
    try:
        return sorted((n[:-6] for n in os.listdir(DIR) if re.fullmatch(r'\d{4}-\d{2}-\d{2}\.jsonl', n)), reverse=True)
    except OSError:
        return []


def load(day):
    """Conversations of one day, newest first: [{'id', 'start', 'end', 'turns', 'who', 'help'}]."""
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day or ''):
        return []
    convs = {}
    try:
        with open(_path(day), encoding='utf-8') as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                c = convs.setdefault(r.get('conv') or '?', {'id': r.get('conv') or '?', 'turns': []})
                c['turns'].append(r)
    except OSError:
        return []
    out = []
    for c in convs.values():
        ts = [t.get('t', 0) for t in c['turns']]
        c.update(start=min(ts), end=max(ts), who=sorted({t.get('who', 'visitor') for t in c['turns']}),
                 help=any(t.get('help') for t in c['turns']))
        out.append(c)
    return sorted(out, key=lambda c: c['start'], reverse=True)


if __name__ == '__main__':
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else time.strftime('%Y-%m-%d')
    for c in reversed(load(d)):
        print(f"\n=== {time.strftime('%H:%M', time.localtime(c['start']))}  {', '.join(c['who'])}"
              f"{'  (asked for the supervisor)' if c['help'] else ''}")
        for t in c['turns']:
            if t.get('user'):
                print(f"  {t.get('who', '?'):8} {t['user']}")
            if t.get('bot'):
                print(f"  {'robot':8} {t['bot']}")

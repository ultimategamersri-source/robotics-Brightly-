#!/usr/bin/env python3
"""
BRIGHTLY CHATBOT: the school's own chatbot (KK's service, the "msss-backend" on Cloud Run) as Brightly's
knowledge for customers.

KK (session 11): "the other repo is the chatbot operating on the service url: use it on the rover; in the
dashboard I can switch it off or on, without typing it all in again."

How it works
  * The service answers POST <url>/ask  {"question": "...", "session_id": "..."}  ->  {"answer": "...",
    "session_id": "..."} (read from its api.py; nothing in that service is changed). It keeps its own short
    memory per session_id, so each TRACK gets its own session: the customer's and the operator's never mix,
    and a new customer gets a new session.
  * Settings (saved in ~/brightly_data/settings.json, so the URL is typed once): chatbot {enabled, url, who,
    timeout_s}. who = 'customers' (only what customers ask) or 'everyone' (the operator's questions too).
  * Only questions reach it: commands (move, follow, guide, look, remember my face, ...) are handled by the robot
    first, and questions about the robot itself or the room ("what do you see", "who is here") stay with
    Brightly's own AI (it knows the room). If the service is slow, down, switched off in its own dashboard or
    has no answer, Brightly's own AI answers (nobody waits more than timeout_s).
  * Answers are cleaned for speaking (no emojis, no ** or bullet points, at most a few sentences).
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request

DEFAULT_URL = 'https://msss-backend-961983851669.asia-south1.run.app'
DEFAULTS = {'enabled': True, 'url': DEFAULT_URL, 'who': 'customers', 'when': 'unknown', 'timeout_s': 10}

# KK (session 12): "every command takes the google service link; use it only if the bot doesn't know". So by
# default (when = 'unknown') Brightly's own AI answers first; only when it replies [SCHOOL] (a school fact it doesn't
# have) is the chatbot asked. Commands and requests to the robot never go to the chatbot in either mode.
SCHOOL_TAG = '[SCHOOL]'
SCHOOL_RULE = ("The school's information desk (a separate chatbot) knows the school's facts. If the LATEST message "
               "asks for a fact about this school (fees, admissions, timings, timetable, holidays, events, exams, "
               "results, staff or teacher names, the principal, rules, uniform, transport, contact details) and the "
               "answer is NOT in 'Things you know', reply with only " + SCHOOL_TAG + " and nothing else (no other "
               "tag). For anything else (greetings, small talk, the robot, the room, requests, general knowledge) "
               "answer yourself as usual.")
# A request to the robot ("take a photo", "track faces", "tell me if you see...", "look left"): never the chatbot.
_COMMAND = re.compile(
    r"^(?:(?:hey|ok(?:ay)?|please|rover|brightly|can you|could you|would you|will you|i want you to)[, ]+)*"
    r"(?:take|track|report|tell me (?:if|when)|let me know|notify|alert|watch|look|turn|move|go|come|stop|start|"
    r"follow|find|search|show|switch|open|close|play|say|repeat|speak|remember|forget|photograph|snap|capture|"
    r"click|record|scan|count|point|face|spin|dance|wave|nod|wake|sleep|keep|don'?t|do not|never)\b", re.I)

# Questions that are about the robot itself, the room or what it does: Brightly's own AI knows those better.
_ROBOT_TOPIC = re.compile(
    r"\b(?:what (?:do|can) you see|what(?:'s| is) (?:in front of you|around)|who(?:'s| is) (?:here|there|in (?:the|this) room)|"
    r"how many (?:people|persons)|your (?:camera|battery|sensors?|wheels?|head|eyes?|servos?|temperature|map)|"
    r"can you (?:move|drive|walk|turn|dance|spin|see|hear|follow)|are you a robot|look at (?:me|this|that)|"
    r"(?:follow|guide|take|bring|lead|show) (?:me|us|him|her|them)\b|come (?:here|with me|closer)|"
    r"\bmove\b|\bdrive\b|\bturn (?:left|right|around)\b|emergency|fire|smoke|hurt|injured|bleeding|"
    # about the robot itself: its eyes, where it looks, how it feels, what it heard / said, the people here
    r"(?:are|were) you (?:looking|watching|seeing|listening|facing|going|moving|following|ok|okay|fine|tired|happy|sad|angry)|"
    r"(?:which|what) (?:way|direction|side) (?:are|do) you|where (?:are you|do you) (?:look|looking|go|going|face|facing)|"
    r"how are you|who are you|what(?:'s| is) your name|your name|tell me about yourself|what can you do|"
    r"what did (?:i|you) (?:just )?(?:say|ask|tell)|what was (?:my|the last) (?:question|thing)|repeat that|say (?:it|that) again|"
    r"do you (?:know|remember|recognise|recognize) me|who am i|remember (?:me|my face|my name)|"
    r"what time is it|what(?:'s| is) (?:the )?(?:date|day) today|what(?:'s| is) special (?:today|about today)|"
    r"\b(?:louder|quieter|volume|stop|wait|stay|sleep|wake up|robot|brightly|rover)\b)", re.I)

# The service's own "can't answer" lines: then Brightly's AI tries.
_NO_ANSWER = re.compile(r"having trouble right now|please try again|chatbot is (?:currently )?(?:off|disabled|unavailable)|"
                        r"temporarily unavailable|(?:i'?m|i am) not sure (?:about|of) (?:that|this)|"
                        r"(?:i )?(?:don'?t|do not) have (?:any |that |enough )?(?:information|details|data)|"
                        r"(?:couldn'?t|could not|can'?t|cannot) find (?:any |that |the )?(?:information|answer|details)|"
                        r"\bno (?:information|answer|details) (?:about|on|for)|(?:i )?(?:don'?t|do not) know (?:that|about)", re.I)

_EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿️‍←-⇿⬀-⯿]+')


def settings():
    try:
        import brightly_state
        return dict(DEFAULTS, **(brightly_state.get_state().s.get('chatbot') or {}))
    except Exception:
        return dict(DEFAULTS)


def clean_url(url):
    url = str(url or '').strip().rstrip('/')
    for tail in ('/ask', '/health', '/ask/stream'):
        if url.endswith(tail):
            url = url[:-len(tail)]
    return url


def for_speech(text, max_chars=420):
    """The chatbot writes for a web page: make it something a robot can say."""
    t = str(text or '')
    try:
        import brightly_lang                                                # emojis (all of them), markdown, links
        t = brightly_lang.speakable(brightly_lang.drop_title(t))
    except ImportError:
        t = re.sub(r'\[([^\]]+)\]\((?:https?://)?[^)]+\)', r'\1', t)      # [label](link) -> label
        t = re.sub(r'https?://\S+', 'the website', t)
        t = _EMOJI.sub('', t)
        t = re.sub(r'[*_`#>]+', '', t)                                      # **bold**, # headings, > quotes
        t = re.sub(r'(?m)^\s*(?:[-•▪●]|\d+[.)])\s+', '', t)                 # bullet / numbered lines
    t = re.sub(r'\s*\n+\s*', '. ', t)
    t = re.sub(r'\.\s*\.', '.', t)
    t = re.sub(r'\s{2,}', ' ', t).strip(' .') + '.'
    t = t.replace(':.', ':').replace('?.', '?').replace('!.', '!')
    if len(t) > max_chars:                                                  # keep whole sentences
        cut = t[:max_chars]
        end = max(cut.rfind('. '), cut.rfind('? '), cut.rfind('! '))
        t = cut[:end + 1] if end > 80 else cut.rsplit(' ', 1)[0] + '…'
    return t.strip()


class Chatbot:
    def __init__(self):
        self.sessions = {'visitor': None, 'operator': None}
        self.lock = threading.Lock()
        self.stat = {'state': 'unknown', 'detail': '', 'latency_s': None, 'last_ok_t': None, 'last_fail_t': None,
                     'calls': 0, 'fails': 0, 'answered': 0, 'last_q': '', 'last_a': '', 'last_t': None}
        self.transport = None            # tests: fn(method, url, body, timeout) -> (status, dict)

    # ---------- settings ----------
    def cfg(self):
        return settings()

    def usable(self, who):
        """Switched on, an address saved, and this person's questions may go to it."""
        c = self.cfg()
        if not c.get('enabled') or not clean_url(c.get('url')):
            return False
        return who == 'visitor' or c.get('who') == 'everyone'

    def first(self):
        """True = school questions go straight to the chatbot ('school'); False = only when Brightly doesn't know."""
        return self.cfg().get('when') == 'school'

    def wanted(self, who, text='', no_ai=False):
        """Should this question go to the school chatbot BEFORE Brightly's own AI? Mode 'school', or no_ai: the cloud AI
        is not there (no key / all down) and the small offline brain can't say [SCHOOL], so the chatbot goes first."""
        if not self.usable(who) or not (self.first() or no_ai):
            return False
        t = text or ''
        return not _ROBOT_TOPIC.search(t) and not _COMMAND.search(t.strip())

    def ask_rule(self, who, text=''):
        """The prompt rule that lets Brightly's AI hand a school fact it doesn't know to the chatbot ([SCHOOL])."""
        if not self.usable(who) or self.first() or _COMMAND.search((text or '').strip()):
            return ''
        return SCHOOL_RULE

    # ---------- talking to the service ----------
    def _http(self, method, url, body=None, timeout=10):
        if self.transport is not None:
            return self.transport(method, url, body, timeout)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={'Content-Type': 'application/json', 'User-Agent': 'brightly-robot'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode('utf-8', 'replace')
                return r.status, (json.loads(raw) if raw.strip().startswith('{') else {'text': raw})
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read().decode('utf-8', 'replace') or '{}')
            except ValueError:
                return e.code, {}

    def _fail(self, why):
        self.stat.update(state='down' if self.stat['fails'] >= 2 else 'trouble', detail=why, last_fail_t=time.time())
        self.stat['fails'] += 1

    def ask(self, question, who='visitor'):
        """(answer text for speaking, raw answer) or (None, why) when Brightly's own AI should answer."""
        c = self.cfg()
        url = clean_url(c.get('url'))
        if not url:
            return None, 'no address set'
        t0 = time.time()
        self.stat['calls'] += 1
        sid = self.sessions.get(who)
        try:
            code, data = self._http('POST', url + '/ask', {'question': question, 'session_id': sid},
                                    timeout=float(c.get('timeout_s') or 10))
        except Exception as e:
            why = 'took too long' if 'timed out' in str(e).lower() else f'not reachable ({type(e).__name__})'
            self._fail(why)
            print(f"  [chatbot] {why}: Brightly's own AI answers")
            return None, why
        lat = round(time.time() - t0, 1)
        if code != 200 or not isinstance(data, dict):
            self._fail(f'error {code}')
            print(f"  [chatbot] error {code}: Brightly's own AI answers")
            return None, f'error {code}'
        if data.get('session_id') is not None or 'session_id' in data:
            with self.lock:
                self.sessions[who] = data.get('session_id')       # None after a goodbye: the next one is new
        answer = str(data.get('answer') or '').strip()
        self.stat.update(state='ok', detail='', latency_s=lat, last_ok_t=time.time(), fails=0, last_t=time.time(),
                         last_q=question[:200], last_a=for_speech(answer)[:300])
        if data.get('disabled'):
            self.stat.update(state='off_there', detail='switched off in the chatbot\'s own dashboard')
            return None, 'switched off in its own dashboard'
        if not answer or _NO_ANSWER.search(answer):
            return None, 'it had no answer'
        self.stat['answered'] += 1
        print(f"  [chatbot: {lat} s]")
        return for_speech(answer), answer

    def new_session(self, who=None):
        """A new customer (or a new conversation): forget the session(s) here and tell the service (in the background)."""
        with self.lock:
            whos = [who] if who else list(self.sessions)
            ended = [(w, self.sessions.get(w)) for w in whos]
            for w in whos:
                self.sessions[w] = None
        url = clean_url(self.cfg().get('url'))
        for w, sid in ended:
            if sid and url:
                threading.Thread(target=self._end, args=(url, sid), daemon=True).start()

    def _end(self, url, sid):
        try:
            self._http('POST', url + '/session/end', {'session_id': sid}, timeout=8)
        except Exception:
            pass

    def test(self):
        """Console 'Test': /health, then a hello (the service answers a greeting without its AI: cheap)."""
        c = self.cfg()
        url = clean_url(c.get('url'))
        if not url:
            return {'ok': False, 'detail': 'type the chatbot address first'}
        t0 = time.time()
        try:
            code, data = self._http('GET', url + '/health', None, timeout=float(c.get('timeout_s') or 10))
        except Exception as e:
            self._fail(f'not reachable ({type(e).__name__})')
            return {'ok': False, 'detail': f'not reachable from the robot: {e}'}
        if code != 200:
            self._fail(f'error {code}')
            return {'ok': False, 'detail': f'the address answered with error {code} (is it the right address?)'}
        try:
            code, data = self._http('POST', url + '/ask', {'question': 'hello', 'session_id': None},
                                    timeout=float(c.get('timeout_s') or 10))
        except Exception as e:
            self._fail('no answer to a question')
            return {'ok': False, 'detail': f'it is online but did not answer a question: {e}'}
        lat = round(time.time() - t0, 1)
        if code == 200 and isinstance(data, dict) and data.get('answer'):
            if data.get('session_id'):
                self._end(url, data['session_id'])
            if data.get('disabled'):
                self.stat.update(state='off_there', detail="switched off in the chatbot's own dashboard")
                return {'ok': False, 'detail': "it answers, but it is switched off in its own dashboard"}
            self.stat.update(state='ok', detail='', latency_s=lat, last_ok_t=time.time(), fails=0)
            return {'ok': True, 'detail': f'working ({lat} s): "{for_speech(data["answer"], 120)}"'}
        self._fail(f'error {code}')
        return {'ok': False, 'detail': f'it answered with error {code}'}

    def status(self):
        c = self.cfg()
        out = dict(self.stat, enabled=bool(c.get('enabled')), url=clean_url(c.get('url')), who=c.get('who'),
                   when=c.get('when') or 'unknown', timeout_s=c.get('timeout_s'), has_session={w: bool(s) for w, s in self.sessions.items()})
        if not c.get('enabled'):
            out['state'] = 'off'
        return out


_BOT = None


def get():
    global _BOT
    if _BOT is None:
        _BOT = Chatbot()
    return _BOT


if __name__ == '__main__':
    import sys
    bot = get()
    if len(sys.argv) > 1 and sys.argv[1] != 'test':
        print(bot.ask(' '.join(sys.argv[1:]))[0])
    else:
        print(bot.test())

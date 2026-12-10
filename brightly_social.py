#!/usr/bin/env python3
"""
Brightly's social sense (session 11): the things a thoughtful person at a front desk would notice.

* Greetings that fit the moment: the day, the time of day, a special day ("Do you know what is special
  about today?"), what the school's notes say about today, and for people it knows: what they asked last
  time. Made by the cloud AI in the background (so the hello is never slower); offline it uses fixed lines.
* A picture of the room: who is here (known by name or not), for how long, who stands together, who has
  been waiting. The AI gets it with every question, the Dashboard shows it ("The room now").
  Optional: every N minutes the vision AI describes what people are doing (Settings > Smart, off by default).
* Heated arguments: angry words (several languages), shouting (louder than usual) and fast back-and-forth.
  Brightly steps in like a calm adult would, with no robot talk, and tells the operator.
* Someone waiting a long time while looking at the robot gets a gentle offer of help.

Everything here only reads the camera tracks and what the ears heard; it never moves the robot.
"""
import json
import os
import random
import re
import threading
import time
from collections import deque

DATA = os.path.join(os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data')), 'social.json')
DEFAULTS = {'greetings': True, 'room': True, 'room_ai_min': 0, 'step_in': True, 'side_talk': True}

# Days with a fixed date (India + the world). Moving festivals (Diwali, Holi, Eid, Pongal, Onam...) change
# every year: add them in Teach as a fact, e.g. "Diwali is on 8 November", and the greetings use them.
SPECIAL_DAYS = {
    (1, 1): "New Year's Day", (1, 12): 'National Youth Day (Swami Vivekananda\'s birthday)', (1, 26): 'Republic Day',
    (2, 28): 'National Science Day', (3, 8): "International Women's Day", (3, 14): 'Pi Day (3.14)',
    (3, 22): 'World Water Day', (4, 22): 'Earth Day', (4, 23): 'World Book Day', (5, 1): 'Labour Day',
    (6, 5): 'World Environment Day', (6, 21): 'International Yoga Day', (7, 1): "National Doctors' Day",
    (8, 12): 'International Youth Day', (8, 15): 'Independence Day', (8, 29): 'National Sports Day',
    (9, 5): "Teachers' Day", (9, 8): 'International Literacy Day', (9, 14): 'Hindi Diwas',
    (9, 15): "Engineers' Day", (10, 2): 'Gandhi Jayanti', (10, 5): "World Teachers' Day",
    (11, 14): "Children's Day", (12, 10): 'Human Rights Day', (12, 22): 'National Mathematics Day (Ramanujan\'s birthday)',
    (12, 25): 'Christmas', (12, 31): "New Year's Eve",
}
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December']

FALLBACK_GREET = ["Good {part}! Hello there. Is there anything I can help you with?",
                  "Hello, and a very good {part} to you! Do you require any assistance?",
                  "Good {part}! How lovely to see you. Can I help you find something?"]
FALLBACK_SPECIAL = ["Good {part}! Did you know today is {special}? How can I help you?",
                    "Hello there! A happy {special} to you. Is there anything I can do for you?"]
FALLBACK_KNOWN = ["Good {part}, {name}! Lovely to see you again. How can I help today?",
                  "{name}! Hello again. What can I do for you this {part}?"]
CALM_LINES = ["Hey, let's take a breath for a second. You both clearly care about this, and it'll be easier to sort out calmly.",
              "Okay, let's slow down a moment. One at a time, so each of you can be properly heard.",
              "I can hear this is getting heated. How about a short pause? A teacher can help you two sort it out fairly."]
CALM_AGAIN = ["This still sounds upsetting. Let's pause here, and I'll ask a teacher to come and help you both."]
WAITING_LINES = ["Excuse me, you've been waiting a little while. Can I help you find something, or shall I call someone?",
                 "Sorry to keep you waiting! Is there anything I can do for you?"]

# Angry words and phrases (English, Hindi / Hinglish, Tamil, Telugu, Kannada, Malayalam, Bengali, Marathi, a few more).
# Only counted with other signs (loud, fast back-and-forth): one rude word alone is no argument.
_ANGRY = re.compile(
    r"\b(shut up|shut your|stupid|idiot|moron|liar|lying|hate you|how dare|get lost|get out|nonsense|"
    r"bloody|damn|useless|pathetic|leave me alone|don'?t touch|stop it|your fault|you always|you never|"
    r"chup|chup kar|bakwas|pagal|bewakoof|badtameez|nalayak|gadha|jhoot|jhootha|dimaag|"
    r"loosu|vaaya moodu|po da|poda|muttaal|"
    r"nuvvu|chupu|vedhava|"
    r"baay mucchu|"
    r"mindathe|pottan|"
    r"chup koro|boka|"
    r"gappa bas|"
    r"c[aá]llate|idiota|tais[- ]toi|imb[eé]cile|halt die klappe)\b"
    r"|चुप|पागल|बेवकूफ|बकवास|झूठ|மூடு|லூசு|ముయ్యి|ಬಾಯಿ ಮುಚ್ಚು|മിണ്ടാതെ|চুপ",
    re.I)
_TO_ROBOT = re.compile(r'\b(rover|brightly|robot)\b', re.I)


def part_of_day(t=None):
    h = time.localtime(t or time.time()).tm_hour
    return 'morning' if 5 <= h < 12 else 'afternoon' if 12 <= h < 17 else 'evening'


def special_day(t=None):
    lt = time.localtime(t or time.time())
    return SPECIAL_DAYS.get((lt.tm_mon, lt.tm_mday))


def upcoming(t=None, days=7):
    t = t or time.time()
    for d in range(1, days + 1):
        lt = time.localtime(t + d * 86400)
        name = SPECIAL_DAYS.get((lt.tm_mon, lt.tm_mday))
        if name:
            return name, d
    return None, None


def today_text(t=None):
    lt = time.localtime(t or time.time())
    s = f"Today is {time.strftime('%A', lt)} {lt.tm_mday} {MONTHS[lt.tm_mon - 1]} {lt.tm_year}, {part_of_day(t)}, " \
        f"{time.strftime('%H:%M', lt)}."
    sp = special_day(t)
    if sp:
        s += f" Special today: {sp}."
    nxt, d = upcoming(t)
    if nxt:
        s += f" Coming up: {nxt} in {d} day{'s' if d > 1 else ''}."
    return s


def _ago(s):
    if s < 3600:
        return f"{max(1, int(s // 60))} minutes ago"
    if s < 86400:
        return f"{int(s // 3600)} hours ago"
    d = int(s // 86400)
    return 'yesterday' if d == 1 else f"{d} days ago"


def _mins(s):
    return f"{max(1, round(s / 60))} min" if s >= 60 else f"{int(s)} s"


def _clean_lines(text, n=8):
    out = []
    for ln in (text or '').splitlines():
        ln = re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*', '', ln).strip().strip('"').strip()
        if 8 <= len(ln) <= 220 and not ln.lower().startswith(('here are', 'sure', 'greetings:')):
            out.append(ln)
    return out[:n]


class Social:
    def __init__(self):
        # ---- wired by the brain ----
        self.ask = lambda messages, max_tokens=200: None    # cloud AI: messages -> text, or None (offline)
        self.settings = lambda: {}
        self.perception = None
        self.life = None
        self.facts = lambda: []                            # the operator's facts (Teach): strings
        self.reply_language = lambda: 'en'
        self.alert = lambda text, kind='info': None
        self.say = lambda text: None
        self.busy = lambda: False                          # talking or thinking
        self.vision = None                                 # fn(question) -> text: the vision AI on a fresh photo
        self.offer_waiting = None                          # fn(track id, line) -> bool (life engine)
        # ---- greetings ----
        self.pool, self.pool_key, self.pool_t, self.pool_fail_t = [], None, 0.0, 0.0
        self.person_lines = {}                             # name -> (line, made_t)
        self._person_try = {}                              # name -> when its hello was last made
        self.last_greeting = None
        # ---- people it knows: last visit, last question ----
        self.known = self._load()
        # ---- what it hears ----
        self.heard = deque(maxlen=40)                      # {'t', 'text', 'loud', 'to_me', 'score'}
        self.loud_base = deque(maxlen=80)
        self.heat = {'score': 0.0, 'level': 'calm', 'why': '', 't': 0.0, 'stepped_t': 0.0, 'steps': 0}
        # ---- the room ----
        self.room = {'people': [], 'groups': 0, 'count': 0, 'text': '', 'mood': 'quiet', 't': 0.0}
        self.room_ai = {'text': None, 't': 0.0, 'busy': False}
        self.offered = {}                                  # track id -> when it was offered help while waiting
        self.recent_heads = deque(maxlen=720)              # (t, people in view) every 10 s: 2 h
        self._lock = threading.Lock()
        self._thread = None

    def cfg(self):
        c = dict(DEFAULTS)
        try:
            c.update(self.settings() or {})
        except Exception:
            pass
        return c

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name='social')
            self._thread.start()
            threading.Thread(target=self._ai_loop, daemon=True, name='social-ai').start()
        return self

    # ───────────── greetings ─────────────
    def _today_facts(self, t=None):
        """The operator's facts that mention today (weekday / date) or are school-wide notes."""
        lt = time.localtime(t or time.time())
        day, wd = lt.tm_mday, time.strftime('%A', lt).lower()
        mon, mon3 = MONTHS[lt.tm_mon - 1].lower(), MONTHS[lt.tm_mon - 1][:3].lower()
        pat = re.compile(rf"\b(today|{wd}s?|{day}(?:st|nd|rd|th)? (?:of )?(?:{mon}|{mon3})|(?:{mon}|{mon3}) {day}(?:st|nd|rd|th)?|"
                         rf"{day:02d}[/.-]{lt.tm_mon:02d}|{day}[/.-]{lt.tm_mon})\b", re.I)
        try:
            facts = [str(f) for f in (self.facts() or [])]
        except Exception:
            facts = []
        return [f for f in facts if pat.search(f)][:4]

    def _key(self, t=None):
        return (time.strftime('%Y-%m-%d', time.localtime(t or time.time())), part_of_day(t),
                tuple(self._today_facts(t)), self.reply_language())

    def _lang_rule(self):
        code = self.reply_language()
        if code and code not in ('en', 'same'):
            try:
                import brightly_lang
                return f" Write them in {brightly_lang.name(code)}."
            except Exception:
                pass
        return ' Write them in English.'

    SYSTEM = ("You write what a friendly greeter robot at a school says when someone walks up to it. Style: warm, "
              "polite and a little formal, cheerful, like a well-mannered protocol droid, but natural and human. "
              "Each greeting: one or two short sentences, at most 22 words, ending with an offer of help or a light "
              "question. Do not start with 'I am Brightly'. No emojis, no hashtags. Never invent facts about the school: "
              "only use the facts given. Never mention the weather (you can't see it).")

    def _make_pool(self):
        now = time.time()
        sp = special_day(now)
        nxt, d = upcoming(now)
        ctx = [today_text(now)]
        facts = self._today_facts(now)
        if facts:
            ctx.append('Notes from the school about today: ' + ' | '.join(facts))
        ask = (f"Context: {' '.join(ctx)}\nWrite 6 different greetings, one per line, no numbering. "
               + (f"Two of them should mention {sp} naturally (for example ask if they know what is special about today). "
                  if sp else (f"One may mention that {nxt} is coming in {d} days. " if nxt and d <= 3 else ''))
               + ("One may mention the school note above. " if facts else '')
               + f"The others: a warm hello that fits the {part_of_day(now)}." + self._lang_rule())
        text = self.ask([{'role': 'system', 'content': self.SYSTEM}, {'role': 'user', 'content': ask}], max_tokens=320)
        return _clean_lines(text)

    def _fallback_greeting(self, name=None):
        part, sp = part_of_day(), special_day()
        if name:
            return random.choice(FALLBACK_KNOWN).format(name=name, part=part)
        if sp and random.random() < 0.5:
            return random.choice(FALLBACK_SPECIAL).format(special=sp, part=part)
        return random.choice(FALLBACK_GREET).format(part=part)

    def greeting(self, name=None):
        """The hello for someone walking up (None = the life engine uses its own lines)."""
        if not self.cfg().get('greetings'):
            return None
        now = time.time()
        line = None
        if name:
            pl = self.person_lines.pop(name, None)
            if pl and now - pl[1] < 1800:
                line = pl[0]
            self._note_visit(name)
        else:
            with self._lock:
                if self.pool and self.pool_key == self._key():
                    line = self.pool.pop(random.randrange(len(self.pool)))
        line = line or self._fallback_greeting(name)
        self.last_greeting = {'t': now, 'text': line, 'name': name}
        return line

    def _make_person_line(self, name):
        k = self.known.get(name) or {}
        bits = [today_text()]
        if k.get('last_t'):
            bits.append(f"Last time you saw {name}: {_ago(time.time() - k['last_t'])}.")
        if k.get('last_q') and time.time() - k.get('last_q_t', 0) < 30 * 86400:
            bits.append(f"Last time {name} asked you: \"{k['last_q']}\".")
        if k.get('visits', 0) <= 1:
            bits.append(f"You have met {name} only once or twice.")
        ask = (f"Context: {' '.join(bits)}\nWrite ONE greeting for {name}, who just walked up to you. Use their name. "
               f"If it fits, kindly follow up on what they asked last time (e.g. whether they found it). Otherwise use "
               f"the day or the time." + self._lang_rule().replace('them', 'it'))
        lines = _clean_lines(self.ask([{'role': 'system', 'content': self.SYSTEM}, {'role': 'user', 'content': ask}],
                                      max_tokens=120), 1)
        return lines[0] if lines and name.lower() in lines[0].lower() else None

    # ───────────── people it knows ─────────────
    def _load(self):
        try:
            with open(DATA) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(DATA), exist_ok=True)
            with open(DATA + '.tmp', 'w') as f:
                json.dump(self.known, f, indent=1)
            os.replace(DATA + '.tmp', DATA)
        except OSError:
            pass

    def _note_visit(self, name):
        k = self.known.setdefault(name, {'visits': 0})
        if time.time() - k.get('last_t', 0) > 1800:
            k['visits'] = k.get('visits', 0) + 1
        k['last_t'] = time.time()
        self._save()

    def note_question(self, name, text):
        """A known person asked something: next time the hello can follow up on it."""
        if not name or not text or len(text) < 6:
            return
        k = self.known.setdefault(name, {'visits': 1})
        k.update(last_q=text.strip()[:140], last_q_t=time.time(), last_t=time.time())
        self._save()

    def forget(self, name):
        if self.known.pop(name, None) is not None:
            self._save()

    # ───────────── the room ─────────────
    def _bearing(self, tr):
        try:
            return self.life._bearing(tr) if self.life is not None else tr.angle
        except Exception:
            return tr.angle

    def update_room(self):
        p, now = self.perception, time.time()
        if p is None or not getattr(p, 'running', False):
            self.room = dict(self.room, people=[], count=0, groups=0, text='', mood='unknown', t=now, seeing=False)
            return self.room
        try:
            from brightly_life import direction_words
        except Exception:
            direction_words = lambda a: f"{int(a)} degrees"
        with p.lock:
            tracks = [tr for tr in p.tracks.values() if tr.confirmed and now - tr.last < 45]
        target = getattr(self.life, 'target', None) if self.life is not None else None
        people = []
        for tr in sorted(tracks, key=lambda t: t.first):
            here = now - tr.first
            in_view = p.still_there(tr, 1.0, now) if hasattr(p, 'still_there') else now - tr.last < 1.0
            b = self._bearing(tr)
            waiting = (in_view and tr.id != target and here > 60 and tr.looking_for(now) > 3)
            people.append({'id': tr.id, 'name': tr.name, 'here_s': round(here), 'in_view': in_view,
                           'where': direction_words(b), 'bearing': round(b), 'dist': round(tr.dist, 1) if tr.dist else None,
                           'talking': tr.id == target, 'waiting': waiting, 'looking': tr.looking_for(now) > 1})
        # who stands together: close in direction and distance
        groups, used = [], set()
        for a in people:
            if a['id'] in used:
                continue
            g = [a]
            used.add(a['id'])
            for b in people:
                if b['id'] in used:
                    continue
                if abs(((a['bearing'] - b['bearing']) + 180) % 360 - 180) < 20 and (
                        a['dist'] is None or b['dist'] is None or abs(a['dist'] - b['dist']) < 0.9):
                    g.append(b)
                    used.add(b['id'])
            groups.append(g)
        for i, g in enumerate(groups):
            for m in g:
                m['group'] = i if len(g) > 1 else None
        mood = 'heated' if self.heat['level'] == 'heated' else 'tense' if self.heat['level'] == 'tense' else (
            'busy' if len(people) >= 4 else 'calm' if people else 'quiet')
        self.room = {'people': people, 'count': len(people), 'groups': sum(1 for g in groups if len(g) > 1),
                     'text': self._room_words(people, groups), 'mood': mood, 't': now, 'seeing': True}
        return self.room

    @staticmethod
    def _room_words(people, groups):
        if not people:
            return 'Nobody is in view.'
        parts = []
        for g in groups:
            names = [m['name'] for m in g if m['name']]
            unknown = len(g) - len(names)
            if len(g) == 1:
                m = g[0]
                who = m['name'] + ' (someone you know)' if m['name'] else 'a person you don\'t know yet'
            else:
                who = ', '.join(names + ([f"{unknown} other{'s' if unknown > 1 else ''}"] if unknown else []))
                who = f"{len(g)} people together ({who})" if names else f"{len(g)} people standing together"
            m = max(g, key=lambda x: x['here_s'])
            bits = [m['where'] + (f", about {m['dist']} m" if m['dist'] else ''), f"here {_mins(m['here_s'])}"]
            if any(x['talking'] for x in g):
                bits.append('talking with you now')
            if any(x['waiting'] for x in g):
                bits.append('waiting and looking at you')
            if not any(x['in_view'] for x in g):
                bits.append('not in view this moment')
            parts.append(f"{who}: {', '.join(bits)}")
        n = len(people)
        return f"{n} {'person' if n == 1 else 'people'} here. " + '; '.join(parts) + '.'

    def room_text(self):
        """For the AI's prompt: who is here + (if fresh) what the vision AI saw + the mood."""
        c = self.cfg()
        if not c.get('room'):
            return ''
        r = self.room if time.time() - self.room.get('t', 0) < 3 else self.update_room()
        if not r.get('seeing'):
            return ''
        out = 'The room right now (from your camera): ' + r['text']
        ai = self.room_ai
        mins = int(c.get('room_ai_min') or 0)
        if ai['text'] and mins and time.time() - ai['t'] < mins * 120:
            out += f" A few minutes ago it looked like this: {ai['text']}"
        if self.heat['level'] != 'calm' and time.time() - self.heat['t'] < 120:
            out += f" The mood: {self.heat['level']} (raised voices / angry words just now)."
        return out

    def several_people(self):
        return self.room.get('count', 0) >= 2 and time.time() - self.room.get('t', 0) < 5

    # ───────────── what it hears: side talk and heated arguments ─────────────
    def overheard(self, text, to_me=False, loud=None, lang=None):
        """Every sentence the ears heard (also the ones not meant for the robot).
        Returns 'step_in' (calm them: the caller speaks calm_line()), or None."""
        now = time.time()
        text = (text or '').strip()
        if not text:
            return None
        score = 0.0
        angry = _ANGRY.findall(text)
        score += min(4, 2 * len(angry))
        score += min(2, text.count('!'))
        if sum(1 for w in re.findall(r"[A-Za-z']{3,}", text) if w.isupper()) >= 2:
            score += 1
        base = sorted(self.loud_base)[len(self.loud_base) // 2] if len(self.loud_base) >= 5 else None
        if loud is not None:
            if base is not None and loud > base + 10:
                score += 2
            elif base is not None and loud > base + 6:
                score += 1
            elif base is None and loud > -15:          # no normal level known yet: only real shouting counts
                score += 1
            if not angry:
                self.loud_base.append(loud)
        if to_me and _TO_ROBOT.search(text) and not angry:
            score = max(0.0, score - 1)               # someone excited to talk to the robot is not an argument
        self.heard.append({'t': now, 'text': text[:200], 'loud': loud, 'to_me': to_me, 'score': score, 'lang': lang})
        recent = [h for h in self.heard if now - h['t'] < 45]
        fast = sum(1 for h in recent if now - h['t'] < 30)
        total = sum(h['score'] * (0.5 if now - h['t'] > 20 else 1.0) for h in recent)
        level = 'heated' if (total >= 6 and fast >= 3) or score >= 6 else 'tense' if total >= 3 else 'calm'
        self.heat.update(score=round(total, 1), level=level, t=now if level != 'calm' else self.heat['t'],
                         why=', '.join(sorted(set(a.lower() for a in angry)))[:80])
        c = self.cfg()
        if level == 'heated' and c.get('step_in') and now - self.heat['stepped_t'] > 90:
            if now - self.heat['stepped_t'] > 600:
                self.heat['steps'] = 0
            self.heat['stepped_t'] = now
            self.heat['steps'] += 1
            return 'step_in'
        return None

    CALM_SYSTEM = ("You are a calm, kind, wise adult standing nearby at a school (you are actually the school's helper "
                   "robot, but never mention that). Two or more people are arguing. Say ONE or TWO short sentences, at "
                   "most 30 words, that would really calm things down: notice the feelings, suggest a pause or a fair "
                   "way forward (a breath, one at a time, sitting down, asking a teacher). Never take sides, never "
                   "lecture, threaten or joke, never say you are a robot, never offer 'help with your conversation'. "
                   "Answer in the language they speak.")

    def calm_line(self):
        """What to say to cool an argument down (made by the AI from what was said; fixed lines offline)."""
        again = self.heat['steps'] > 1
        said = [h['text'] for h in list(self.heard)[-6:] if time.time() - h['t'] < 60]
        line = None
        if said:
            ask = ("What was just said (oldest first):\n" + '\n'.join(f'- "{s}"' for s in said)
                   + ("\nYou already asked them once to calm down; it did not help. Say you will ask a teacher to "
                      "come, kindly." if again else ''))
            lines = _clean_lines(self.ask([{'role': 'system', 'content': self.CALM_SYSTEM},
                                           {'role': 'user', 'content': ask}], max_tokens=120), 2)
            line = ' '.join(lines) if lines else None
        line = line or random.choice(CALM_AGAIN if again else CALM_LINES)
        last = said[-1] if said else ''
        self.alert(("People are STILL arguing near the robot: please go and check. " if again else
                    "Heated argument near the robot. ") + (f'Last words: "{last[:90]}". ' if last else '')
                   + f'Brightly said: "{line[:120]}"', 'problem' if again else 'warn')
        print(f"\n  [social] stepping in ({self.heat['why'] or 'raised voices'}): {line}")
        return line

    def side_talk_rule(self):
        """For the AI: when people are talking to each other, keep quiet."""
        if not self.cfg().get('side_talk') or not self.several_people():
            return ''
        return ("Several people are here. If the words are clearly people talking to EACH OTHER and not to you "
                "(they answer each other, use each other's names, chat among themselves), reply with exactly [QUIET] "
                "and nothing else. If it may be meant for you, answer briefly.")

    # ───────────── the loop: room, greetings in the background, waiting people ─────────────
    def _loop(self):
        last_room = last_heads = 0.0
        while True:
            time.sleep(1.0)
            try:
                now = time.time()
                c = self.cfg()
                if now - last_room >= 1.0:
                    last_room = now
                    self.update_room()
                if now - last_heads >= 10:
                    last_heads = now
                    self.recent_heads.append((round(now), self.room.get('count', 0)))
                if self.heat['level'] != 'calm' and now - self.heat['t'] > 60:
                    self.heat.update(level='calm', score=0.0, why='')
                if int(c.get('room_ai_min') or 0) > 0:
                    self._maybe_room_ai(now, int(c['room_ai_min']))
                self._waiting(now)
            except Exception as e:
                print(f"  [social] {type(e).__name__}: {e}")

    def _ai_loop(self):
        """The AI work (greetings) in its own thread, so a slow AI never holds up the room picture."""
        while True:
            time.sleep(2.0)
            try:
                if self.cfg().get('greetings'):
                    now = time.time()
                    self._prepare_people(now)
                    self._keep_pool(now)
            except Exception as e:
                print(f"  [social] {type(e).__name__}: {e}")

    def _keep_pool(self, now):
        key = self._key(now)
        if (key != self.pool_key or len(self.pool) < 2) and now - self.pool_t > 120 and now - self.pool_fail_t > 600:
            self.pool_t = now
            lines = self._make_pool()
            with self._lock:
                if lines:
                    self.pool, self.pool_key = lines, key
                    print(f"  [social] {len(lines)} new greetings for this {part_of_day()}")
                else:
                    self.pool_fail_t = now

    def _prepare_people(self, now):
        """A known face just appeared: make their personal hello now, so it is ready when the robot greets."""
        for m in list(self.room.get('people', [])):
            name = m.get('name')
            if not name or m['here_s'] > 60 or now - self._person_try.get(name, 0) < 1800:
                continue
            self._person_try[name] = now
            line = self._make_person_line(name)
            if line:
                self.person_lines[name] = (line, now)

    def _maybe_room_ai(self, now, mins):
        if self.vision is None or self.room_ai['busy'] or now - self.room_ai['t'] < mins * 60:
            return
        if self.room.get('count', 0) == 0 or self.busy():
            return
        self.room_ai['busy'] = True
        self.room_ai['t'] = now

        def run():
            try:
                text = self.vision("In one or two short sentences: what are the people in this picture doing, and "
                                   "what is the general mood (e.g. waiting, chatting, studying, upset, in a hurry)? "
                                   "Do not describe faces, looks, age, gender or clothes, and do not guess who they are.")
                if text:
                    self.room_ai['text'] = text.strip()[:300]
            except Exception as e:
                print(f"  [social] room description failed: {e}")
            finally:
                self.room_ai['busy'] = False
        threading.Thread(target=run, daemon=True, name='room-ai').start()

    def _waiting(self, now):
        if self.offer_waiting is None or self.busy():
            return
        for m in self.room.get('people', []):
            if m['waiting'] and now - self.offered.get(m['id'], 0) > 300 and m['here_s'] > 90:
                self.offered[m['id']] = now
                if self.offer_waiting(m['id'], random.choice(WAITING_LINES)):
                    print(f"  [social] offered help to someone waiting {_mins(m['here_s'])}")
                return

    # ───────────── for the console ─────────────
    def status(self):
        c = self.cfg()
        r = self.room
        return {'settings': c, 'room': r, 'room_ai': {k: self.room_ai[k] for k in ('text', 't')},
                'heat': dict(self.heat), 'heard': [dict(h) for h in list(self.heard)[-8:]],
                'today': today_text(), 'special': special_day(), 'greetings_ready': len(self.pool),
                'last_greeting': self.last_greeting, 'known': len(self.known),
                'heads': list(self.recent_heads)[-360:]}


_SOCIAL = None


def get():
    global _SOCIAL
    if _SOCIAL is None:
        _SOCIAL = Social()
    return _SOCIAL


if __name__ == '__main__':
    s = Social()
    print(today_text())
    print('greeting:', s.greeting())
    for line, loud in [('can you pass the book', 50), ('no it is mine!', 58), ('SHUT UP you are lying!', 70),
                       ('you always do this, idiot!', 72)]:
        print(f"{line!r:40} -> {s.overheard(line, loud=loud)} {s.heat['level']} {s.heat['score']}")
    print('calm:', s.calm_line())

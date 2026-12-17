#!/usr/bin/env python3
"""
BRIGHTLY WATCH: things KK asked for in session 12, all about "what the camera sees on request".

  * Watch rules (KK: "if I say report me if you see a blue thing, it should report me from then on, until I say
    stop reporting; then it never tells again"):
        "tell me if you see a blue thing" / "report when you see a dog" / "let me know if Raj comes" / "watch for a
        red ball"  -> a rule, kept on the robot (~/brightly_data/watch.json, survives a restart)
        "stop reporting (the blue thing)" / "stop watching for the dog" / "what are you watching for?"
    Each time the thing APPEARS (seen in 2 pictures in a row) it reports once, with where it is and a photo in the
    Gallery. While it stays in view it does not repeat; gone for 6 s and back = a new report (at most every 20 s).
    It reports the way it was asked: asked in the console -> a console alert (banner + Logs + photo); asked by voice
    (tablet / robot mic) -> it also says it out loud.
  * Track mode targets (KK: "if I ask track faces or balls, Alive should stop; once it found one it must only track
    that"): parse_track() + match(); the head control is in brightly_life (state 'track').
  * Photos (KK: "take a photo of that: keep it in its own gallery tab"): Gallery = ~/brightly_data/photos/*.jpg +
    photos.json; the console's Gallery tab shows them.

What it can recognise: the Coral's 80 COCO things (person, ball = "sports ball", cup, bottle, chair, dog, cat, phone,
laptop, book, backpack, ...) with their colour, coloured patches (red, orange, yellow, green, blue, purple, pink,
white, black, grey: perception_worker looks for those only while a rule or the track mode needs them), faces (YuNet,
no Coral needed) and people it knows by name. Without the Coral: faces, names and colours only.
"""
import json
import os
import re
import threading
import time
import uuid

DATA = os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data'))
WATCH_FILE = os.path.join(DATA, 'watch.json')
PHOTO_DIR = os.path.join(DATA, 'photos')
PHOTO_INDEX = os.path.join(PHOTO_DIR, 'photos.json')
MAX_PHOTOS = 500
MAX_RULES = 12
REPORT_GAP_S = 20.0          # never two reports of the same rule closer than this
GONE_S = 6.0                 # not seen this long = gone (next sighting = a new report)

COLORS = ('red', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'white', 'black', 'grey')
_COLOR_SYN = {'gray': 'grey', 'violet': 'purple', 'navy': 'blue', 'golden': 'yellow', 'gold': 'yellow',
              'maroon': 'red', 'crimson': 'red', 'scarlet': 'red', 'lime': 'green', 'magenta': 'pink',
              'cyan': 'blue', 'sky blue': 'blue', 'dark blue': 'blue', 'light blue': 'blue', 'dark green': 'green',
              'light green': 'green', 'silver': 'grey', 'saffron': 'orange'}
# words people use -> the Coral's COCO label
OBJECTS = {
    'ball': 'sports ball', 'football': 'sports ball', 'soccer ball': 'sports ball', 'cricket ball': 'sports ball',
    'tennis ball': 'sports ball', 'basketball': 'sports ball', 'sports ball': 'sports ball',
    'phone': 'cell phone', 'mobile': 'cell phone', 'mobile phone': 'cell phone', 'cell phone': 'cell phone',
    'cellphone': 'cell phone', 'smartphone': 'cell phone',
    'bag': 'backpack', 'school bag': 'backpack', 'backpack': 'backpack', 'handbag': 'handbag', 'purse': 'handbag',
    'suitcase': 'suitcase', 'luggage': 'suitcase', 'umbrella': 'umbrella',
    'bottle': 'bottle', 'water bottle': 'bottle', 'cup': 'cup', 'mug': 'cup', 'glass': 'wine glass', 'bowl': 'bowl',
    'chair': 'chair', 'sofa': 'couch', 'couch': 'couch', 'table': 'dining table', 'bed': 'bed', 'bench': 'bench',
    'plant': 'potted plant', 'flower pot': 'potted plant', 'potted plant': 'potted plant', 'vase': 'vase',
    'tv': 'tv', 'television': 'tv', 'monitor': 'tv', 'screen': 'tv', 'laptop': 'laptop', 'computer': 'laptop',
    'keyboard': 'keyboard', 'mouse': 'mouse', 'remote': 'remote', 'book': 'book', 'clock': 'clock',
    'scissors': 'scissors', 'teddy': 'teddy bear', 'teddy bear': 'teddy bear', 'toy': 'teddy bear',
    'dog': 'dog', 'puppy': 'dog', 'cat': 'cat', 'kitten': 'cat', 'bird': 'bird', 'cow': 'cow', 'horse': 'horse',
    'car': 'car', 'bike': 'bicycle', 'bicycle': 'bicycle', 'cycle': 'bicycle', 'motorbike': 'motorcycle',
    'motorcycle': 'motorcycle', 'scooter': 'motorcycle', 'bus': 'bus', 'truck': 'truck', 'lorry': 'truck',
    'banana': 'banana', 'apple': 'apple', 'orange fruit': 'orange', 'cake': 'cake', 'pizza': 'pizza',
    'sandwich': 'sandwich', 'knife': 'knife', 'fridge': 'refrigerator', 'refrigerator': 'refrigerator',
    'microwave': 'microwave', 'oven': 'oven', 'sink': 'sink', 'toilet': 'toilet', 'kite': 'kite',
    'frisbee': 'frisbee', 'bat': 'baseball bat', 'racket': 'tennis racket', 'skateboard': 'skateboard',
    'fire hydrant': 'fire hydrant', 'stop sign': 'stop sign', 'traffic light': 'traffic light', 'tie': 'tie',
    'toothbrush': 'toothbrush', 'hair dryer': 'hair drier',
}
_PEOPLE = r'(?:a |any |some |the )?(?:person|people|persons|human|humans|someone|somebody|anyone|anybody|visitors?|man|woman|men|women|kids?|child(?:ren)?|students?)'
_FACES = r'(?:a |any |the |my |your |their |his |her )?(?:faces?|me|us|him|her|them)'
_THING = r'(?:thing|things|object|objects|item|stuff|one)'


def _clean(text):
    t = ' '.join(str(text or '').lower().replace('’', "'").split())
    return t.strip(' .!?,')


def parse_what(words, known_names=()):
    """'a blue thing' -> spec. A spec: {'what': words, 'face': bool, 'person': bool, 'name': str|None,
    'label': COCO label|None, 'color': colour|None}. None if it can't be understood."""
    w = _clean(words)
    w = re.sub(r"^(?:if |when |whenever |once )?(?:you )?(?:see|spot|find|notice|detect|look for|watch for)\s+", '', w)
    w = re.sub(r'\b(?:again|please|for me|now|here|around|anywhere|coming|comes|appears?|in (?:the )?(?:room|view|front of you))\b',
               '', w)
    w = ' '.join(w.split()).strip(' .,')
    if not w:
        return None
    spec = {'what': w, 'face': False, 'person': False, 'name': None, 'label': None, 'color': None}
    for n in known_names:
        if n and re.search(r'\b' + re.escape(n.lower()) + r'\b', w):
            spec.update(name=n, person=True)
            return spec
    if re.fullmatch(_FACES, w) or re.search(r'\bfaces?\b', w):
        spec['face'] = True
        return spec
    if re.fullmatch(_PEOPLE, w) or re.search(r'\b(?:person|people|someone|somebody|anyone|anybody|human)\b', w):
        spec['person'] = True
        return spec
    for syn in sorted(_COLOR_SYN, key=len, reverse=True):
        if re.search(r'\b' + re.escape(syn) + r'\b', w):
            spec['color'] = _COLOR_SYN[syn]
            w = re.sub(r'\b' + re.escape(syn) + r'\b', ' ', w)
            break
    if not spec['color']:
        for c in COLORS:
            if re.search(r'\b' + c + r'(?:ish)?\b', w) and not (c == 'orange' and re.search(r'\borange (?:fruit)\b', w)):
                spec['color'] = c
                w = re.sub(r'\b' + c + r'(?:ish)?\b', ' ', w)
                break
    w = ' '.join(w.split())
    for word in sorted(OBJECTS, key=len, reverse=True):
        if re.search(r'\b' + re.escape(word) + r's?\b', w):
            spec['label'] = OBJECTS[word]
            break
    if spec['label'] is None and spec['color'] is None:
        return None                       # "a unicorn": not something it can recognise
    return spec


def describe(spec):
    if spec.get('name'):
        return spec['name']
    if spec.get('face'):
        return 'a face'
    if spec.get('person'):
        return 'a person'
    label = {'sports ball': 'ball', 'cell phone': 'phone', 'dining table': 'table', 'tv': 'TV'}.get(spec.get('label'),
                                                                                                   spec.get('label'))
    if label and spec.get('color'):
        return f"a {spec['color']} {label}"
    if label:
        return ('an ' if label[0] in 'aeiou' else 'a ') + label
    return f"something {spec['color']}"


# ---------- what people say ----------
_WATCH_RX = re.compile(
    r"^(?:(?:please|hey|ok(?:ay)?|brightly|rover|can you|could you|will you|would you)[, ]+)*"
    r"(?:(?:report|tell|notify|alert|inform|warn|call|ping|message)(?: (?:me|us|the operator))?(?: (?:about|of))?"
    r"|let me know|give me a shout)\s+"
    r"(?:if|when|whenever|once|every time|each time|as soon as)\s+(?:you |u )?(?:can )?"
    r"(?:see|spot|find|notice|detect|catch sight of)\s+(?P<what>.+)$"
    r"|^(?:(?:please|hey|ok(?:ay)?|brightly|rover)[, ]+)*(?:keep )?(?:watch|look) (?:out )?for\s+(?P<what2>.+?)"
    r"(?:\s+and (?:report|tell me|let me know).*)?$", re.I)
_UNWATCH_RX = re.compile(
    r"\b(?:stop|quit|no more|don'?t|do not|never)\s+(?:reporting|report|telling me|tell me|notifying|alerting|"
    r"watching for|looking for|watching out for)\b(?:\s+(?:me\s+)?(?:about\s+|of\s+|if you see\s+|when you see\s+)?(?P<what>.+))?"
    r"|\b(?:forget|cancel)\s+(?:about\s+)?(?:the\s+)?(?:report|watch|alert)s?\b(?:\s+(?:for|about)\s+(?P<what2>.+))?", re.I)
_LIST_RX = re.compile(r"\bwhat (?:are|do) you (?:watching|looking|reporting) (?:for|out for|on)\b|"
                      r"\bwhat (?:are )?(?:your )?(?:reports|watches)\b|\bwhat will you (?:report|tell me)\b", re.I)
_TRACK_RX = re.compile(
    r"^(?:(?:please|hey|ok(?:ay)?|brightly|rover|can you|could you|now)[, ]+)*"
    r"(?:track|keep track of|keep (?:your )?eyes on|keep looking at|lock on(?:to| to)?|"
    r"follow (?P<what0>.+?) with your (?:eyes|head|camera)|look for and (?:track|follow))\s*(?P<what>.*)$", re.I)
_UNTRACK_RX = re.compile(r"\b(?:stop|quit|end|cancel)\s+(?:the\s+)?(?:tracking|track mode|following the ball)\b|"
                         r"\bdon'?t track\b|\bstop looking at (?:the )?(?:ball|it|that)\b", re.I)
_PREFIX = r"^(?:(?:please|hey|ok(?:ay)?|brightly|rover|can you|could you|will you|would you|now|go ahead and|quickly)[, ]+)*"
_PHOTO_RX = re.compile(
    _PREFIX + r"(?:take|click|snap|capture|shoot|grab)(?: (?:me|us))? (?:a |an |one |another |some |the |my |our )?"
    r"(?:quick |nice |good |new )?(?:photo|picture|pic|snap|snapshot|selfie|image|photograph)s?\b(?:\s+(?:of|with)\s+(?P<of>.+))?"
    r"|" + _PREFIX + r"(?:photograph|snap)\s+(?P<of2>.+)$|\bsay cheese\b", re.I)
_ARRIVES_RX = re.compile(
    _PREFIX + r"(?:report|tell(?: me)?|let me know|notify(?: me)?|alert(?: me)?|inform(?: me)?)\s+"
    r"(?:if|when|whenever|once|as soon as)\s+(?P<what>.+?)\s+(?:comes?(?: in| here| back)?|arrives?|appears?|"
    r"shows? up|is here|walks? in|enters?|turns up)\b", re.I)


def parse_command(text, known_names=()):
    """-> (kind, data) or None. kind: 'watch' (spec), 'unwatch' (words or None), 'list', 'track' ([specs]),
    'untrack', 'photo' (what of, or ''), 'bad_watch' / 'bad_track' (words it can't recognise)."""
    t = _clean(text)
    if not t:
        return None
    if _UNTRACK_RX.search(t):
        return ('untrack', None)
    m = _UNWATCH_RX.search(t)
    if m:
        what = _clean(re.sub(r'\b(?:any ?more|again|from now on|please)\b', '', m.group('what') or m.group('what2') or ''))
        what = re.sub(r'^(?:the|that|it|this|things?|anything|everything|all)$', '', what)
        return ('unwatch', what or None)
    if _LIST_RX.search(t):
        return ('list', None)
    m = _WATCH_RX.search(t)
    m2 = None if m else _ARRIVES_RX.search(t)
    if m or m2:
        words = (m.group('what') or m.group('what2') or '') if m else m2.group('what')
        spec = parse_what(words, known_names)
        return ('watch', spec) if spec else ('bad_watch', _clean(words))
    m = _PHOTO_RX.search(t)
    if m:
        return ('photo', _clean(m.group('of') or m.group('of2') or ''))
    m = _TRACK_RX.search(t)
    if m:
        words = _clean(m.group('what0') or m.group('what') or '')
        if not words or words in ('it', 'that', 'this'):
            words = 'faces'
        specs = []
        for part in re.split(r'\s*(?:,|\bor\b|\band\b|/)\s*', words):
            sp = parse_what(part, known_names) if part else None
            if sp and not any(sp == x for x in specs):
                specs.append(sp)
        if not specs:
            return ('bad_track', words)
        for sp in specs:
            if sp['person']:
                sp.update(person=False, face=True)       # tracking people = their faces (KK)
        return ('track', specs)
    return None


# ---------- does the camera see it? ----------
def match(spec, people, things):
    """The person (Track) or Thing that fits the spec, or None. people: confirmed tracks."""
    if spec.get('name'):
        n = spec['name'].lower()
        return next((p for p in people if (p.name or '').lower() == n), None)
    if spec.get('face'):
        cand = [p for p in people if getattr(p, 'has_face', True)]
        return min(cand, key=lambda p: p.dist or 9) if cand else None
    if spec.get('person') or spec.get('label') == 'person':
        return min(people, key=lambda p: p.dist or 9) if people else None
    label, color = spec.get('label'), spec.get('color')
    best = None
    for th in things:
        if label:
            if th.kind != 'object' or th.label != label or (color and th.color != color):
                continue
        elif color:
            if th.color != color:
                continue
        score = (th.kind == 'object') * 1.0 + float(th.score or 0)
        if best is None or score > best[0]:
            best = (score, th)
    return best[1] if best else None


def colors_for(specs):
    """Colour patches the worker should look for: only for colour-only specs (objects carry their own colour)."""
    return sorted({s['color'] for s in specs if s.get('color') and not s.get('label')})


def direction_words(bearing):
    a = (bearing + 180) % 360 - 180
    if abs(a) < 12:
        return 'straight in front of me'
    side = 'right' if a > 0 else 'left'
    if abs(a) < 40:
        return f'in front, a little to my {side}'
    if abs(a) < 100:
        return f'on my {side}'
    return f'behind me on my {side}'


# ---------- the gallery ----------
class Gallery:
    def __init__(self, folder=PHOTO_DIR):
        self.folder = folder
        self.index = os.path.join(folder, 'photos.json')
        self.lock = threading.Lock()

    def _load(self):
        try:
            with open(self.index) as f:
                items = json.load(f)
            return [p for p in items if isinstance(p, dict) and p.get('file')]
        except (OSError, ValueError):
            return []

    def _write(self, items):
        os.makedirs(self.folder, exist_ok=True)
        tmp = self.index + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(items, f, indent=1)
        os.replace(tmp, self.index)

    def list(self):
        with self.lock:
            return sorted(self._load(), key=lambda p: -p.get('t', 0))

    def save(self, jpeg, caption='', by='operator', kind='photo', box=None):
        """jpeg: bytes. box: [x, y, w, h] (0..1) to outline (a report: what it saw). Returns the photo's entry."""
        if not jpeg:
            raise ValueError('no picture from the camera')
        if box:
            jpeg = _outline(jpeg, box) or jpeg
        now = time.time()
        pid = time.strftime('%Y%m%d-%H%M%S', time.localtime(now)) + '-' + uuid.uuid4().hex[:4]
        entry = {'id': pid, 'file': pid + '.jpg', 't': round(now), 'caption': str(caption or '')[:200],
                 'by': by, 'kind': kind}
        with self.lock:
            os.makedirs(self.folder, exist_ok=True)
            with open(os.path.join(self.folder, entry['file']), 'wb') as f:
                f.write(jpeg)
            items = self._load()
            items.append(entry)
            items.sort(key=lambda p: p.get('t', 0))
            for old in items[:-MAX_PHOTOS]:                 # keep the newest 500
                try:
                    os.remove(os.path.join(self.folder, old['file']))
                except OSError:
                    pass
            self._write(items[-MAX_PHOTOS:])
        return entry

    def delete(self, pid):
        with self.lock:
            items = self._load()
            keep = [p for p in items if p.get('id') != pid]
            if len(keep) == len(items):
                return False
            for p in items:
                if p.get('id') == pid:
                    try:
                        os.remove(os.path.join(self.folder, p['file']))
                    except OSError:
                        pass
            self._write(keep)
            return True

    def caption(self, pid, text):
        with self.lock:
            items = self._load()
            for p in items:
                if p.get('id') == pid:
                    p['caption'] = str(text or '')[:200]
                    self._write(items)
                    return p
        return None

    def path(self, name):
        """The file for /photos/<name> (only names in the index: nothing else can be read)."""
        name = os.path.basename(str(name or ''))
        if not re.fullmatch(r'[\w-]+\.jpg', name):
            return None
        with self.lock:
            if not any(p.get('file') == name for p in self._load()):
                return None
        full = os.path.join(self.folder, name)
        return full if os.path.isfile(full) else None


def _outline(jpeg, box):
    """Draw a thin yellow box around what it saw (Pillow; skipped if Pillow is missing)."""
    try:
        import io
        from PIL import Image, ImageDraw
        im = Image.open(io.BytesIO(jpeg)).convert('RGB')
        W, H = im.size
        x, y, w, h = box
        d = ImageDraw.Draw(im)
        for k in range(3):
            d.rectangle([x * W - k, y * H - k, (x + w) * W + k, (y + h) * H + k], outline=(255, 210, 0))
        out = io.BytesIO()
        im.save(out, 'JPEG', quality=88)
        return out.getvalue()
    except Exception:
        return None


# ---------- the watch rules ----------
class Watcher:
    def __init__(self, path=WATCH_FILE):
        self.path = path
        self.lock = threading.RLock()
        self.rules = self._load()
        self.state = {}                                  # rule id -> {'streak', 'last', 'visible', 'reported_t'}
        # wired by the brain
        self.report = lambda rule, text, photo: None     # tell the person who asked
        self.grab = lambda: None                         # -> newest camera JPEG bytes
        self.heading = lambda: 0.0
        self.power = lambda: True
        self.gallery = None
        self.log = []                                    # recent reports (console)

    def _load(self):
        try:
            with open(self.path) as f:
                rules = json.load(f)
            return [r for r in rules if isinstance(r, dict) and isinstance(r.get('spec'), dict)]
        except (OSError, ValueError):
            return []

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(self.rules, f, indent=1)
        os.replace(tmp, self.path)

    def add(self, spec, by='operator', source='console'):
        with self.lock:
            what = describe(spec)
            for r in self.rules:
                if describe(r['spec']) == what:
                    r.update(by=by, source=source)       # asked again: the newest way of reporting wins
                    self._save()
                    return r, False
            if len(self.rules) >= MAX_RULES:
                raise ValueError(f'I am already watching for {MAX_RULES} things. Say: stop reporting, first.')
            r = {'id': uuid.uuid4().hex[:8], 'spec': spec, 'what': what, 'by': by, 'source': source,
                 't': round(time.time()), 'reports': 0}
            self.rules.append(r)
            self._save()
            return r, True

    def remove(self, words=None):
        """None = all. Else the rules whose description / words fit. Returns the removed rules."""
        with self.lock:
            if not words:
                gone, self.rules = self.rules, []
            else:
                spec = parse_what(words) or {}
                w = _clean(words)

                def fits(r):
                    d = r['what'].lower()
                    rs = r['spec']
                    if w and (w in d or w in rs.get('what', '') or d.split()[-1] in w):
                        return True
                    if spec and (spec.get('label') or spec.get('color')):
                        return ((not spec.get('label') or spec['label'] == rs.get('label'))
                                and (not spec.get('color') or spec['color'] == rs.get('color')))
                    if spec.get('face') or spec.get('person'):
                        return bool(rs.get('face') or rs.get('person'))
                    return False
                gone = [r for r in self.rules if fits(r)]
                self.rules = [r for r in self.rules if r not in gone]
            for r in gone:
                self.state.pop(r['id'], None)
            if gone:
                self._save()
            return gone

    def remove_id(self, rid):
        """Console: remove one rule by its id. Returns the rule or None."""
        with self.lock:
            r = next((r for r in self.rules if r['id'] == rid), None)
            if r is not None:
                self.rules.remove(r)
                self.state.pop(rid, None)
                self._save()
            return r

    def colors_needed(self):
        with self.lock:
            return colors_for([r['spec'] for r in self.rules])

    def needs_faces(self):
        with self.lock:
            return any(r['spec'].get('face') or r['spec'].get('name') for r in self.rules)

    def status(self):
        with self.lock:
            return {'rules': [{'id': r['id'], 'what': r['what'], 'by': r['by'], 't': r['t'], 'reports': r.get('reports', 0),
                               'visible': bool(self.state.get(r['id'], {}).get('visible'))} for r in self.rules],
                    'log': self.log[-10:]}

    def check(self, people, things, now=None):
        """After every picture: report each rule's thing when it appears."""
        if not self.rules or not self.power():
            return []
        now = now or time.time()
        out = []
        with self.lock:
            for r in list(self.rules):
                st = self.state.setdefault(r['id'], {'streak': 0, 'last': 0.0, 'visible': False, 'reported_t': 0.0})
                hit = match(r['spec'], people, things)
                if hit is None:
                    st['streak'] = 0
                    if st['visible'] and now - st['last'] > GONE_S:
                        st['visible'] = False
                    continue
                st['streak'] += 1
                st['last'] = now
                if st['visible'] or st['streak'] < 2:
                    continue
                if now - st['reported_t'] < REPORT_GAP_S:      # back too soon: report it once the gap is over
                    continue
                st['visible'] = True
                st['reported_t'] = now
                out.append((r, hit))
        for r, hit in out:
            self._report(r, hit, now)
        return out

    def _report(self, r, hit, now):
        bearing = hit.bearing(self.heading())
        what = hit.words() if hasattr(hit, 'words') else (hit.name or describe(r['spec']))
        if r['spec'].get('face') and not getattr(hit, 'name', None):
            what = 'a face'
        text = f"I can see {what}, {direction_words(bearing)}."
        photo = None
        if self.gallery is not None:
            try:
                jpeg = self.grab()
                box = getattr(hit, 'box', None)
                if jpeg:
                    photo = self.gallery.save(jpeg, caption=f"{text} (you asked: tell me if you see {r['what']})",
                                              by='report', kind='report', box=box)
            except Exception as e:
                print(f"  [watch] photo failed: {e}")
        with self.lock:
            r['reports'] = r.get('reports', 0) + 1
            r['last_t'] = round(now)
            self.log.append({'t': round(now), 'text': text, 'what': r['what'], 'photo': photo['id'] if photo else None})
            del self.log[:-30]
            try:
                self._save()
            except OSError:
                pass
        try:
            self.report(r, text, photo)
        except Exception as e:
            print(f"  [watch] report failed: {e}")


_WATCHER = None
_GALLERY = None


def get_watcher():
    global _WATCHER
    if _WATCHER is None:
        _WATCHER = Watcher()
        _WATCHER.gallery = get_gallery()
    return _WATCHER


def get_gallery():
    global _GALLERY
    if _GALLERY is None:
        _GALLERY = Gallery()
    return _GALLERY


if __name__ == '__main__':
    import sys
    for line in (sys.argv[1:] or ["tell me if you see a blue thing", "report me when you see a red ball",
                                  "stop reporting the blue thing", "track faces or balls", "take a photo of that",
                                  "let me know if Raj comes", "what are you watching for?", "stop tracking"]):
        print(f"{line!r:55} -> {parse_command(line, known_names=('Raj',))}")

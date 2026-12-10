#!/usr/bin/env python3
"""
BRIGHTLY PEOPLE: recognise people the robot has been introduced to, and greet them by name.

How it works: faces_worker.py (OpenCV YuNet + SFace, offline, on the Pi) finds faces in a camera
frame and turns each into 128 numbers. A person is remembered as their name + a few of those
number lists + a small 96x96 thumbnail for the portal. No full photos are kept.

Consent: people are only added when they ask ("Rover, remember my face, my name is Raj") or when
the operator adds them in the portal with the consent box ticked. "Forget my face" or the portal's
Delete removes them completely (numbers and thumbnail).

Files: ~/brightly_data/people.json, ~/brightly_data/people/<id>.jpg (thumbnails)
Models: bash ~/robotics-Brightly-/tools/pi/get_face_models.sh  (into ~/brightly_models)
"""
import json
import os
import select
import shutil
import subprocess
import sys
import threading
import time
import uuid

DATA = os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data'))
PEOPLE_JSON = os.path.join(DATA, 'people.json')
THUMBS = os.path.join(DATA, 'people')
TMP = '/dev/shm' if os.path.isdir('/dev/shm') else '/tmp'
WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'faces_worker.py')
PYTHONS = [os.environ.get('FACES_PYTHON', ''), os.path.expanduser('~/Coral/bin/python3'), sys.executable]
MAX_SAMPLES = 6


def _atomic_write(path, data):
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def clean_name(name):
    name = ' '.join(str(name or '').replace('_', ' ').split()).strip(' .,!?')[:40]
    return ' '.join(w[:1].upper() + w[1:] for w in name.split())


class PeopleService:
    def __init__(self):
        os.makedirs(THUMBS, exist_ok=True)
        self.proc = None
        self.error = None
        self.opencv = None
        self.lock = threading.Lock()
        self.capture = None          # fn() -> path of a fresh JPEG (set by the brain / portal)
        self.before_photos = None    # fn(seconds) -> the life engine keeps the head still for that long (brain)
        self.after_photos = None     # fn(name or None) -> the life engine carries on (no new hello for them)
        self.seen = {}               # name -> time last seen
        self.last = {'t': 0, 'faces': []}
        self._started = False

    # ---------- the worker process ----------
    def _python(self):
        return next((p for p in PYTHONS if p and os.path.isfile(p)), sys.executable)

    def _start(self):
        if self.proc and self.proc.poll() is None:
            return True
        self._started = True
        try:
            self.proc = subprocess.Popen([self._python(), WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, bufsize=1)
        except OSError as e:
            self.error = f'could not start the face worker: {e}'
            return False
        r = self._ask_raw({'cmd': 'ping'}, timeout=60)
        if not r or not r.get('ok'):
            err = (r or {}).get('error') or self._stderr_tail() or 'the face worker did not answer'
            if 'cv2' in err or 'No module named' in err:
                err = 'OpenCV (cv2) is missing in ' + self._python()
            self.error = err
            return False
        self.opencv, self.error = r.get('opencv'), None
        return True

    def _stderr_tail(self):
        try:
            if self.proc and self.proc.poll() is not None:
                return (self.proc.stderr.read() or '').strip().splitlines()[-1][:200]
        except Exception:
            pass
        return ''

    def _ask_raw(self, cmd, timeout=15):
        try:
            self.proc.stdin.write(json.dumps(cmd) + '\n')
            self.proc.stdin.flush()
            ready, _, _ = select.select([self.proc.stdout], [], [], timeout)
            if not ready:
                self.proc.kill()
                return {'ok': False, 'error': 'the face worker took too long'}
            line = self.proc.stdout.readline()
            return json.loads(line) if line else None
        except (OSError, ValueError, BrokenPipeError) as e:
            return {'ok': False, 'error': str(e)}

    def _ask(self, cmd, timeout=15):
        with self.lock:
            if not self._start():
                return {'ok': False, 'error': self.error}
            r = self._ask_raw(cmd, timeout) or {'ok': False, 'error': self._stderr_tail() or 'no answer'}
            if not r.get('ok') and self.proc.poll() is not None:
                self.error = r.get('error')
            return r

    def ready(self):
        if not self._started:
            with self.lock:
                self._start()
        return self.error is None and self.proc is not None and self.proc.poll() is None

    def status(self):
        return {'ready': self.ready(), 'error': self.error, 'opencv': self.opencv,
                'people': len(self._load()), 'python': self._python()}

    # ---------- the people list ----------
    def _load(self):
        try:
            with open(PEOPLE_JSON, encoding='utf-8') as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, people):
        os.makedirs(DATA, exist_ok=True)
        _atomic_write(PEOPLE_JSON, people)

    def list(self):
        return [{'id': p['id'], 'name': p['name'], 'created': p.get('created'), 'source': p.get('source'),
                 'samples': len(p.get('embeddings', [])), 'thumb': bool(os.path.isfile(os.path.join(THUMBS, p['id'] + '.jpg'))),
                 'last_seen': self.seen.get(p['name'])} for p in self._load()]

    def names(self):
        return [p['name'] for p in self._load()]

    def thumb_path(self, pid):
        if not all(c.isalnum() for c in pid):
            return None
        p = os.path.join(THUMBS, pid + '.jpg')
        return p if os.path.isfile(p) else None

    # ---------- camera ----------
    def _frames(self, n=1, gap=0.5, wait_s=0.0):
        """n fresh frames copied to their own files (the capture function reuses one path).
        wait_s: how long to wait for the first picture (the camera only runs while someone
        watches it, so right after opening a page it can still be starting)."""
        if self.capture is None:
            raise RuntimeError('no camera available')
        if self.before_photos is not None:
            try:
                self.before_photos(n * gap + wait_s + 3)
                time.sleep(0.4)                  # let the head settle: a moving camera gives blurred faces
            except Exception:
                pass
        out = []
        for i in range(n):
            src = self.capture()
            end = time.time() + (wait_s if i == 0 else 0)
            while not src and time.time() < end:
                time.sleep(0.5)
                src = self.capture()
            if not src:
                raise RuntimeError('the camera gave no picture')
            dst = os.path.join(TMP, f'brightly_face_{uuid.uuid4().hex[:8]}.jpg')
            shutil.copy(src, dst)
            out.append(dst)
            if i < n - 1:
                time.sleep(gap)
        return out

    # ---------- the main jobs ----------
    def identify(self, image=None):
        """Faces in a photo (default: a fresh camera frame) -> [{'name' or None, 'similarity', 'box'}]."""
        path = image or self._frames(1)[0]
        try:
            r = self._ask({'cmd': 'identify', 'image': path})
        finally:
            if not image:
                _rm(path)
        if not r.get('ok'):
            raise RuntimeError(r.get('error'))
        now = time.time()
        for f in r['faces']:
            if f['name']:
                self.seen[f['name']] = now
        self.last = {'t': now, 'faces': r['faces']}
        return r['faces']

    def enroll(self, name, source='portal', images=None, shots=3):
        """Remember the biggest face in `shots` camera frames under `name`. Returns the person."""
        name = clean_name(name)
        if not name:
            raise ValueError('a name is needed')
        paths = images or self._frames(shots, gap=0.6, wait_s=5)
        embs, thumb = [], None
        try:
            for path in paths:
                r = self._ask({'cmd': 'embed', 'image': path}, timeout=20)
                if r.get('ok') and r['faces']:
                    embs.append(r['faces'][0]['embedding'])
                    thumb = thumb or r['faces'][0].get('thumb')
                elif not r.get('ok'):
                    raise RuntimeError(r.get('error'))
        finally:
            if not images:
                for p in paths:
                    _rm(p)
        if not embs:
            raise RuntimeError("no face was seen clearly: look straight at the camera, closer and in good light")
        people = self._load()
        person = next((p for p in people if p['name'].lower() == name.lower()), None)
        if person is None:
            person = {'id': uuid.uuid4().hex[:12], 'name': name, 'created': round(time.time()),
                      'source': source, 'consent': True, 'embeddings': []}
            people.append(person)
        person['embeddings'] = (person['embeddings'] + embs)[-MAX_SAMPLES:]
        person['updated'] = round(time.time())
        if thumb and os.path.isfile(thumb):
            shutil.move(thumb, os.path.join(THUMBS, person['id'] + '.jpg'))
        self._save(people)
        self.seen[name] = time.time()
        if self.after_photos is not None:
            try:
                self.after_photos(name)
            except Exception:
                pass
        return {'id': person['id'], 'name': name, 'samples': len(person['embeddings']), 'added': len(embs)}

    def forget(self, who):
        people = self._load()
        keep = [p for p in people if p['id'] != who and p['name'].lower() != str(who).lower()]
        gone = [p for p in people if p not in keep]
        if not gone:
            return None
        self._save(keep)
        for p in gone:
            _rm(os.path.join(THUMBS, p['id'] + '.jpg'))
            self.seen.pop(p['name'], None)
        return gone[0]['name']

    def rename(self, pid, name):
        name = clean_name(name)
        if not name:
            raise ValueError('a name is needed')
        people = self._load()
        for p in people:
            if p['id'] == pid:
                old = p['name']
                p['name'] = name
                self._save(people)
                if old in self.seen:
                    self.seen[name] = self.seen.pop(old)
                return name
        raise KeyError(pid)

    def in_view(self, within=20):
        """Names seen in the last `within` seconds, and how many unknown faces were in the last look."""
        now = time.time()
        names = [n for n, t in self.seen.items() if now - t <= within]
        unknown = sum(1 for f in self.last['faces'] if not f['name']) if now - self.last['t'] <= within else 0
        return names, unknown


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


SERVICE = None


def get_service():
    global SERVICE
    if SERVICE is None:
        SERVICE = PeopleService()
    return SERVICE


# ---------- what people say to it ----------
import re  # noqa: E402

_NAME = r"(?:my name is|my name's|i am|i'm|call me|this is)\s+([a-z][a-z .'-]{0,30}?)\s*(?:[,.!?]|$|\s+(?:and|please|remember))"
_REMEMBER_FACE = re.compile(r"\b(?:remember|learn|save|memori[sz]e)\s+(?:my\s+face|me|who i am)\b", re.I)
_FORGET_FACE = re.compile(r"\bforget\s+(?:my\s+face|me|who i am)\b", re.I)
_WHO_AM_I = re.compile(r"\b(?:who am i|do you (?:know|recogni[sz]e) me|what(?:'s| is) my name|can you see me)\b", re.I)
_WHO_KNOWN = re.compile(r"\bwho do you (?:know|recogni[sz]e)\b|\bwho can you recogni[sz]e\b", re.I)


def find_name(text):
    m = re.search(_NAME, text.strip() + ' ', re.I)
    if not m:
        return None
    name = clean_name(m.group(1))
    return None if name.lower() in ('here', 'back', 'fine', 'ok', 'okay', 'good', 'not', 'a') else name


def parse_people_command(text):
    """('remember', name|None) | ('forget', None) | ('who_am_i', None) | ('who_known', None) | None"""
    if _FORGET_FACE.search(text):
        return 'forget', None
    if _REMEMBER_FACE.search(text):
        return 'remember', find_name(text)
    if _WHO_AM_I.search(text):
        return 'who_am_i', None
    if _WHO_KNOWN.search(text):
        return 'who_known', None
    return None


# Polite protocol-droid greetings (in the spirit of a certain golden droid).
GREET_KNOWN = [
    "Oh, {name}! How delightful to see you again. How may I be of service?",
    "Greetings, {name}. What a pleasure. Do tell me if you need anything at all.",
    "Why, it's {name}! Welcome back. I am entirely at your service.",
    "Good day, {name}. I do hope you are well. How may I assist you?",
]
GREET_KNOWN_CRISIS = "{name}, it's me, Brightly. Please stay calm. Help is on the way. Are you hurt?"
GREET_STRANGER = [
    "Oh! Hello there. I don't believe we've been introduced. I am Brightly, a service robot. How may I help you?",
    "Greetings! I am Brightly, at your service. If you would like me to remember you, just say: remember my face, my name is, and then your name.",
]

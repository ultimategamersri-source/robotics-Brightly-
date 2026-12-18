#!/usr/bin/env python3
"""
BRIGHTLY PERCEPTION (brain side): starts perception_worker.py (Coral people + YuNet faces, ~8 pictures a
second), and keeps a list of the people it sees ("tracks") with WHERE they are around the robot, so the
head can look at them and the wheels can follow them.

From a position in the picture to a direction around the robot:
    The camera sees `hfov` degrees from its left edge to its right edge (Pi camera v2: about 62°).
    Something at x (0 = left edge, 1 = right edge) is (x - 0.5) * hfov degrees right of where the camera
    points; the camera points `pan` degrees right of the robot's front (the head's angle at the moment the
    picture was taken), and the robot's front points `heading` degrees (the map's dead reckoning). So the
    person's direction in the ROOM is:   angle = heading + pan + (x - 0.5) * hfov
    and seen from the robot now:          bearing = angle - heading_now      (+ = right, - = left)
    Keeping room directions means turning the robot doesn't make people seem to move.
    Up/down the same way:         elevation = (tilt - level) + (0.5 - y) * vfov   (+ = above straight ahead)
Distance (rough): a face is about 16 cm wide and an adult about 1.6 m tall; the smaller they look, the
farther away:  distance = real size * focal / size in the picture,  focal = 0.5 / tan(fov / 2).

Tracks: each new detection goes to the track with the nearest direction (and a similar distance); a
detection with no track nearby starts a new one. A track counts only after 3 sightings (one odd picture
is not a person) and is dropped 3 s after it was last seen. Names come from face recognition
(brightly_people), asked in the background for faces big enough to recognise.
"""
import json
import math
import os
import select
import shutil
import subprocess
import sys
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, 'perception_worker.py')
PYTHONS = [os.environ.get('PERCEPTION_PYTHON', ''), os.environ.get('FACES_PYTHON', ''),
           os.path.expanduser('~/Coral/bin/python3'), sys.executable]
FRAME = os.environ.get('BRIGHTLY_FRAME', '/dev/shm/brightly_frame.jpg')
TMP = '/dev/shm' if os.path.isdir('/dev/shm') else '/tmp'
FACE_W_M, PERSON_H_M, SHOULDERS_M = 0.16, 1.6, 0.5
CONFIRM_HITS = 3
FORGET_S = 3.0
# The picture file is written some time after the camera took it (rpicam-vid's MJPEG pipe, ~1 frame at 10 fps): the
# head angle of THEN is what counts, else a picture during a turn is read as "they are further along" = overshoot.
CAM_LAG_S = float(os.environ.get('PERCEPTION_CAM_LAG', '0.12'))
# A picture taken while the head was turning (or had just stopped: a servo lags behind its estimate) gives a less
# sure direction: it moves a person's direction only a little and doesn't count as them walking (KK: turned too far).
MOVING_WIN_S, MOVING_DEG = 0.3, 1.5


def norm(a):
    """-180 < a <= 180"""
    a = (a + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


class Track:
    def __init__(self, tid, det, t):
        self.id = tid
        self.first = self.last = t
        self.hits = 0
        self.face_frac = None               # where their face sits in their body box (0 = top), learned when seen
        self._steady_aim(det)
        self.name = None
        self.similarity = 0.0
        self.identify_t = 0.0
        self.angle = det['angle']
        self.elev = det['elev']
        self.dist = det['dist']
        self.speed = 0.0                    # degrees per second (+ = moving to the robot's right)
        self.frontal_since = None
        self.greeted = False                # the life engine marks people it already talked to
        self.seen_n = 0                     # the perception's picture count when they were last seen
        self.face_hits = 0                  # pictures in which a real face was found for this person
        self.face_t = 0.0                   # when their face was last seen
        self.update(det, t)

    def update(self, det, t):
        dt = max(1e-3, t - self.last)
        self._steady_aim(det)
        if self.hits:
            moving = det.get('moving')
            a = 0.3 if moving else 0.65
            diff = norm(det['angle'] - self.angle)
            self.speed = 0.6 * self.speed + (0.0 if moving else 0.4 * max(-90.0, min(90.0, diff / dt)))
            self.angle = norm(self.angle + a * diff)
            self.elev = a * det['elev'] + (1 - a) * self.elev
            if det['dist'] and self.dist:
                self.dist = 0.5 * det['dist'] + 0.5 * self.dist
            else:
                self.dist = det['dist'] or self.dist
        self.box, self.face, self.kind = det['box'], det['face'], det['kind']
        self.score = det['score']
        self.aim = det['aim']
        if det['face']:
            self.face_hits += 1
            self.face_t = t
        frontal = bool(det['face'] and det['face'][5])
        if frontal:
            self.frontal_since = self.frontal_since or t
        else:
            self.frontal_since = None
        self.last = t
        self.hits += 1

    def _steady_aim(self, det):
        """Up/down: the face, when the camera sees one, is the aim; without it the aim was a guess (14 % down the body
        box), so the head jumped up or down each time the face came and went (KK). Learn where THIS person's face sits
        in their body box and use that when the face is missed; a body cut off at the top = the face is above the
        picture, so aim at the top edge (the head tilts up until it sees the face)."""
        if det['kind'] != 'person' or 'elev0' not in det:
            return
        x, y, w, h = det['box']
        flip = det.get('mirror_y')                      # upside-down picture: work in the real up/down
        if flip:
            y = 1.0 - (y + h)
        if det['face']:
            f = det['face']
            fcy = f[1] + f[3] / 2
            frac = max(0.0, min(0.6, (((1.0 - fcy) if flip else fcy) - y) / max(0.02, h)))
            self.face_frac = frac if self.face_frac is None else 0.7 * self.face_frac + 0.3 * frac
            return
        if y <= 0.02:
            ay = 0.05
        elif self.face_frac is not None:
            ay = y + self.face_frac * h
        else:
            return
        det['aim'] = [det['aim'][0], round(ay, 3)]
        det['elev'] = det['elev0'] + (0.5 - ay) * det['vfov']

    @property
    def confirmed(self):
        return self.hits >= CONFIRM_HITS

    @property
    def has_face(self):
        """A real face was seen for this person (twice: one odd picture isn't a face). Once true it stays true, so the
        robot keeps tracking them when they turn away (KK: only track a face after seeing it once)."""
        return self.face_hits >= 2

    def looking_for(self, now=None):
        """Seconds this person has been looking straight at the robot (0 if not now)."""
        return ((now or time.time()) - self.frontal_since) if self.frontal_since else 0.0

    def predict(self, t):
        """Room direction now (a little ahead along how they were moving)."""
        return norm(self.angle + self.speed * max(0.0, min(0.3, t - self.last)))

    def bearing(self, heading_now, t=None):
        """Degrees right of the robot's front, now (+ = right)."""
        return norm(self.predict(t or time.time()) - heading_now)

    def info(self, now=None, heading=0.0):
        now = now or time.time()
        return {'id': self.id, 'name': self.name, 'kind': self.kind, 'angle': round(norm(self.angle - heading), 1),
                'elev': round(self.elev, 1), 'dist': round(self.dist, 2) if self.dist else None,
                'box': self.box, 'face': self.face[:4] if self.face else None, 'looking': round(self.looking_for(now), 1),
                'age': round(now - self.first, 1), 'seen_ago': round(now - self.last, 2), 'hits': self.hits,
                'greeted': self.greeted, 'confirmed': self.confirmed, 'has_face': self.has_face}


class Thing:
    """Something that is not a person, in the latest picture: a Coral object ('sports ball', 'cup', with its colour)
    or a patch of a colour Brightly was asked to look for ('blue'). angle / elev like a Track (room direction), so the
    head can look at it the same way (track the ball) and reports can say where it is."""
    frame_high = 0.0                       # aim at its middle (a face is aimed a little above the middle)

    def __init__(self, kind, label, color, box, score, angle, elev, t):
        self.kind, self.label, self.color, self.box, self.score = kind, label, color, box, score
        self.angle, self.elev, self.last = angle, elev, t
        self.speed = 0.0
        self.name = None
        self.id = f'{kind}:{label}:{color}'

    def bearing(self, heading_now, t=None):
        return norm(self.angle - heading_now)

    def words(self):
        """'a blue sports ball' -> 'a blue ball'; 'blue' -> 'something blue'."""
        if self.kind == 'color':
            return f'something {self.color}'
        what = {'sports ball': 'ball', 'cell phone': 'phone', 'dining table': 'table', 'tv': 'TV'}.get(self.label, self.label)
        what = f'{self.color} {what}' if self.color else what
        return ('an ' if what[0] in 'aeiou' else 'a ') + what

    def info(self, heading=0.0):
        return {'kind': self.kind, 'label': self.label, 'color': self.color, 'box': self.box,
                'angle': round(norm(self.angle - heading), 1), 'elev': round(self.elev, 1)}


class Perception:
    def __init__(self):
        self.proc = None
        self.hello = None
        self.error = None
        self.wanted = False
        self.hz = 8.0
        self.tracks = {}
        self._next_id = 1
        self.lock = threading.RLock()
        self.head_at = None          # fn(t) -> {'pan': deg, 'tilt': deg above the mark} (the head's angle then)
        self.heading_at = None       # fn(t) -> the robot's heading then (degrees, dead reckoning)
        self.level = lambda: 0.0     # fn() -> degrees above the mark where the camera looks straight ahead
        self.hfov, self.vfov = 62.0, 48.0
        self.mirror_x = self.mirror_y = False   # the picture is mirrored / upside down against the servos (Camera check)
        self.identify_fn = None      # fn(image_path) -> faces [{'box': [x,y,w,h] px, 'name', 'similarity'}], size
        self.listeners = []          # fn(result) after every picture
        self.last = None             # the last picture's result
        self.things = []             # Thing: objects (not people) + colour patches in the last picture
        self.want_colors = []        # colours the worker looks for (watch rules / track mode)
        self.faces_always = False    # the worker looks for faces in every picture ("track faces")
        self.motion = None           # (t, angle, elev) where something moved
        self.fps = 0.0
        self.result_n = 0            # pictures analysed so far (to tell "no new picture yet" from "they are gone")
        self.result_t = 0.0          # when the newest picture was taken
        self._n, self._n_t = 0, time.time()
        self._detect = {}            # id -> [event, result]
        self._detect_id = 0
        self._identifying = False
        self._starts = 0
        self._thread = None

    # ---------- the worker ----------
    def _python(self):
        return next((p for p in PYTHONS if p and os.path.isfile(p)), sys.executable)

    def start(self):
        """Keep the worker running (restarts it if it stops)."""
        self.wanted = True
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._keep, daemon=True, name='perception')
            self._thread.start()

    def stop(self):
        self.wanted = False
        p = self.proc
        if p and p.poll() is None:
            try:
                p.stdin.write('{"cmd": "quit"}\n')
                p.stdin.flush()
                p.wait(timeout=3)
            except Exception:
                p.kill()
        with self.lock:
            self.tracks.clear()

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None and bool(self.hello)

    def _keep(self):
        while self.wanted:
            args = [self._python(), WORKER]
            fake = os.environ.get('PERCEPTION_FAKE')
            if fake:
                args += ['--fake', fake]
            try:
                self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, text=True, bufsize=1)
            except OSError as e:
                self.error = f'could not start the perception worker: {e}'
                time.sleep(10)
                continue
            self._starts += 1
            threading.Thread(target=self._stderr, args=(self.proc,), daemon=True).start()
            self._rate_sent = False
            self.set_rate(self.hz)
            if self.want_colors:
                self._send({'cmd': 'colors', 'want': self.want_colors})
            if self.faces_always:
                self._send({'cmd': 'faces', 'always': True})
            for line in self.proc.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if 'hello' in msg:
                    self.hello = msg['hello']
                    self.error = '; '.join(self.hello.get('errors') or []) or None
                    if not (self.hello.get('coral') or self.hello.get('faces') or self.hello.get('fake')):
                        self.error = 'no detector works: ' + (self.error or '?')
                elif 'detect' in msg:
                    w = self._detect.get(msg.get('id'))
                    if w:
                        w[1] = msg['detect']
                        w[0].set()
                elif 't' in msg:
                    self._on_result(msg)
            self.proc.wait()
            self.hello = None
            with self.lock:
                self.tracks.clear()
            if self.wanted:
                if not self.error:
                    self.error = f'the perception worker stopped (exit {self.proc.returncode})'
                time.sleep(min(30, 3 * self._starts))

    def _stderr(self, proc):
        for line in proc.stderr:
            line = line.strip()
            if line and 'WARN' not in line:
                self.last_stderr = line[:200]

    def _send(self, obj):
        p = self.proc
        if p is None or p.poll() is not None:
            return False
        try:
            p.stdin.write(json.dumps(obj) + '\n')
            p.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def set_rate(self, hz):
        """Pictures per second (8 when someone is around, 3 while waiting, 0 = pause)."""
        hz = max(0.0, min(15.0, float(hz)))
        changed = hz != self.hz
        self.hz = hz
        if changed or not getattr(self, '_rate_sent', False):
            self._rate_sent = self._send({'cmd': 'rate', 'hz': hz})

    def set_colors(self, colors):
        """Colours to look for in every picture (only when asked: it costs a little processor time)."""
        colors = sorted(set(c for c in colors if c))[:6]
        if colors != self.want_colors:
            self.want_colors = colors
            self._send({'cmd': 'colors', 'want': colors})

    def set_faces_always(self, on, why='main'):
        """Face search in every picture while any reason wants it: 'main' (track faces, watch rules: rover_brain) or
        'check' (the life engine has a closer look at something that may be a person)."""
        self._face_whys = getattr(self, '_face_whys', set())
        (self._face_whys.add if on else self._face_whys.discard)(why)
        on = bool(self._face_whys)
        if on != self.faces_always:
            self.faces_always = on
            self._send({'cmd': 'faces', 'always': on})

    def detect_files(self, paths, timeout=15.0):
        """Coral objects in photo files [[(label, score)], ...]; None if the worker can't (then the
        caller uses vision_worker.py). The Coral can only be used by one program at a time."""
        if not self.running or not (self.hello or {}).get('coral'):
            return None
        self._detect_id += 1
        i = self._detect_id
        self._detect[i] = [threading.Event(), None]
        try:
            if not self._send({'cmd': 'detect', 'id': i, 'paths': list(paths)}):
                return None
            if not self._detect[i][0].wait(timeout):
                return None
            res = self._detect[i][1] or {}
            # (label, score) or, for people, (label, score, x across the photo 0..1)
            return [[tuple(o[:3]) if o[0] == 'person' and len(o) > 2 else (o[0], o[1]) for o in res.get(p, [])] for p in paths]
        finally:
            self._detect.pop(i, None)

    # ---------- one picture -> tracks ----------
    def _focal(self, fov):
        return 0.5 / math.tan(math.radians(fov) / 2)

    def _detections(self, res, head):
        persons = [o for o in res.get('objects', []) if o[0] == 'person']
        faces = list(res.get('faces', []))
        pan, tilt = head['pan'], head['tilt']
        base = self.heading_at(float(res.get('t') or time.time())) if self.heading_at else 0.0
        lvl = self.level() if self.level else 0.0
        fx, fy = self._focal(self.hfov), self._focal(self.vfov)
        dets, used = [], set()
        for _, score, x, y, w, h in persons:
            face = None
            for i, f in enumerate(faces):                    # a face in the top part of this body
                cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
                if i not in used and x <= cx <= x + w and y <= cy <= y + 0.45 * h:
                    face = f
                    used.add(i)
                    break
            dets.append({'kind': 'person', 'box': [x, y, w, h], 'face': face, 'score': score})
        for i, f in enumerate(faces):
            if i not in used:
                dets.append({'kind': 'face', 'box': f[:4], 'face': f, 'score': f[4]})
        for d in dets:
            x, y, w, h = d['box']
            if d['face']:
                f = d['face']
                ax, ay = f[0] + f[2] / 2, f[1] + f[3] / 2
                dist = FACE_W_M * fx / max(0.01, f[2])
            else:
                ax, ay = x + w / 2, (y + h - 0.14 * h) if self.mirror_y else (y + 0.14 * h)   # where the face would be
                if y > 0.02 and y + h < 0.98:
                    dist = PERSON_H_M * fy / max(0.02, h)        # the whole body is in the picture
                else:
                    dist = SHOULDERS_M * fx / max(0.02, w)       # cut off: use the width
            if self.mirror_x:
                ax = 1.0 - ax
            if self.mirror_y:
                ay = 1.0 - ay
            d['aim'] = [round(ax, 3), round(ay, 3)]
            d['angle'] = norm(base + pan + (ax - 0.5) * self.hfov)     # direction in the room
            d['elev'] = (tilt - lvl) + (0.5 - ay) * self.vfov
            d['elev0'], d['vfov'], d['mirror_y'] = tilt - lvl, self.vfov, self.mirror_y
            d['dist'] = round(max(0.2, min(8.0, dist)), 2)
        return dets

    def _aim(self, box, head, t):
        """(room angle, elevation) of the middle of a box in the picture taken at t."""
        x, y, w, h = box
        ax, ay = x + w / 2, y + h / 2
        if self.mirror_x:
            ax = 1.0 - ax
        if self.mirror_y:
            ay = 1.0 - ay
        base = self.heading_at(t) if self.heading_at else 0.0
        lvl = self.level() if self.level else 0.0
        return norm(base + head['pan'] + (ax - 0.5) * self.hfov), (head['tilt'] - lvl) + (0.5 - ay) * self.vfov

    def _things(self, res, head, t):
        out = []
        cols = res.get('ocolors') or []
        for i, o in enumerate(res.get('objects') or []):
            if o[0] == 'person' or len(o) < 6:
                continue
            a, e = self._aim(o[2:6], head, t)
            out.append(Thing('object', o[0], cols[i] if i < len(cols) else None, o[2:6], o[1], a, e, t))
        for c in res.get('colors') or []:
            a, e = self._aim(c[1:5], head, t)
            out.append(Thing('color', None, c[0], c[1:5], c[5], a, e, t))
        return out

    def _on_result(self, res):
        t = float(res.get('t') or time.time()) - CAM_LAG_S
        head = self.head_at(t) if self.head_at else {'pan': 0.0, 'tilt': 0.0}
        head = head or {'pan': 0.0, 'tilt': 0.0}
        before = (self.head_at(t - MOVING_WIN_S) if self.head_at else None) or head
        moving = (abs(head['pan'] - before['pan']) > MOVING_DEG or abs(head['tilt'] - before['tilt']) > MOVING_DEG)
        dets = self._detections(res, head)
        for d in dets:
            d['moving'] = moving
        now = time.time()
        with self.lock:
            self.result_n += 1
            self.result_t = t
            # match: nearest direction first, similar distance
            pairs = []
            for tr in self.tracks.values():
                age = t - tr.last
                for j, d in enumerate(dets):
                    da = abs(norm(d['angle'] - tr.predict(t)))
                    ok_dist = (not d['dist'] or not tr.dist or 0.55 < d['dist'] / tr.dist < 1.8)
                    if da < 12 + 25 * min(2.0, age) and ok_dist:
                        pairs.append((da + (0 if d['kind'] == tr.kind else 4), tr.id, j))
            pairs.sort()
            took_t, took_d = set(), set()
            for _, tid, j in pairs:
                if tid in took_t or j in took_d:
                    continue
                self.tracks[tid].update(dets[j], t)
                self.tracks[tid].seen_n = self.result_n
                took_t.add(tid)
                took_d.add(j)
            for j, d in enumerate(dets):
                if j not in took_d:
                    tr = Track(self._next_id, d, t)
                    tr.seen_n = self.result_n
                    self.tracks[tr.id] = tr
                    self._next_id += 1
            # forget someone only when NEW pictures came without them (a busy Pi, e.g. while the voice talks,
            # gives fewer pictures: that is not the person leaving)
            for tid in [k for k, tr in self.tracks.items()
                        if now - tr.last > FORGET_S and (self.result_n - tr.seen_n >= 3 or now - tr.last > 10)]:
                del self.tracks[tid]
            self.things = self._things(res, head, t)
            if res.get('motion'):
                cx, cy, _ = res['motion']
                cx, cy = (1 - cx) if self.mirror_x else cx, (1 - cy) if self.mirror_y else cy
                base = self.heading_at(t) if self.heading_at else 0.0
                self.motion = (t, norm(base + head['pan'] + (cx - 0.5) * self.hfov),
                               (head['tilt'] - (self.level() if self.level else 0)) + (0.5 - cy) * self.vfov)
            self.last = res
        self._n += 1
        if now - self._n_t >= 2:
            self.fps = round(self._n / (now - self._n_t), 1)
            self._n, self._n_t = 0, now
        self._maybe_identify(res)
        for fn in list(self.listeners):
            try:
                fn(res)
            except Exception as e:
                print(f"  [perception] listener error: {e}")

    # ---------- names (face recognition, in the background) ----------
    def _maybe_identify(self, res):
        if self.identify_fn is None or self._identifying:
            return
        now = time.time()
        with self.lock:
            todo = {tr.id: tr.face for tr in self.tracks.values()
                    if tr.face and tr.face[2] >= 0.06 and tr.last >= float(res.get('t') or 0) - 0.01
                    and now - tr.identify_t > (12 if tr.name else 4)}
        if not todo:
            return
        try:
            if abs(os.path.getmtime(FRAME) - float(res.get('t') or 0)) > 0.02:
                return                                       # the picture already changed: next time
            path = os.path.join(TMP, f'brightly_id_{uuid.uuid4().hex[:8]}.jpg')
            shutil.copy(FRAME, path)
        except OSError:
            return
        self._identifying = True
        with self.lock:
            for tid in todo:
                if tid in self.tracks:
                    self.tracks[tid].identify_t = now
        threading.Thread(target=self._identify, args=(path, todo), daemon=True).start()

    def _identify(self, path, todo):
        try:
            W, H = _jpeg_size(path) or (640, 480)        # before identify: it may delete the file
            faces = self.identify_fn(path) or []
            with self.lock:
                for tid, fbox in todo.items():
                    tr = self.tracks.get(tid)
                    if tr is None:
                        continue
                    best = None
                    for f in faces:
                        x, y, w, h = f['box']
                        iou = _iou((x / W, y / H, w / W, h / H), fbox[:4])
                        if iou > 0.3 and (best is None or iou > best[0]):
                            best = (iou, f)
                    if best and best[1].get('name') and best[1].get('similarity', 0) >= tr.similarity - 0.05:
                        tr.name, tr.similarity = best[1]['name'], float(best[1].get('similarity', 0))
        except Exception as e:
            self.error = self.error or f'face recognition: {e}'
        finally:
            self._identifying = False
            try:
                os.remove(path)
            except OSError:
                pass

    # ---------- what the life engine asks ----------
    def missed(self, tr):
        """How many newer pictures did NOT show this person (0 = no new picture since: the Pi is just slow)."""
        return max(0, self.result_n - getattr(tr, 'seen_n', self.result_n))

    def still_there(self, tr, max_age=0.7, now=None):
        """Seen within max_age, or not seen only because no new picture came yet (slow pictures while the robot
        talks: the voice uses the processor). A person is only 'gone' when 2 newer pictures missed them."""
        age = (now or time.time()) - tr.last
        return age <= max_age or (self.missed(tr) < 2 and age <= 3.0)

    def people(self, max_age=0.7, confirmed=True):
        now = time.time()
        with self.lock:
            return [tr for tr in self.tracks.values()
                    if self.still_there(tr, max_age, now) and (tr.confirmed or not confirmed)]

    def get(self, tid):
        with self.lock:
            return self.tracks.get(tid)

    def status(self):
        h = self.hello or {}
        return {'running': self.running, 'wanted': self.wanted, 'coral': bool(h.get('coral')),
                'faces': bool(h.get('faces')), 'fake': bool(h.get('fake')), 'error': self.error,
                'fps': self.fps, 'hz': self.hz, 'ms': (self.last or {}).get('ms'),
                'people': [tr.info(heading=self.heading_at(time.time()) if self.heading_at else 0.0)
                           for tr in self.people(max_age=1.0, confirmed=False)],
                # other things the Coral sees in the latest picture (tv, chair, laptop, ...), for the dashboard boxes
                'objects': [o for o in (self.last or {}).get('objects', []) if o[0] != 'person'][:10],
                'objects_ago': round(time.time() - float((self.last or {}).get('t') or 0), 2) if self.last else None,
                'ocolors': [c for o, c in zip((self.last or {}).get('objects', []), (self.last or {}).get('ocolors') or [])
                            if o[0] != 'person'][:10],
                'colors': (self.last or {}).get('colors') or [], 'want_colors': self.want_colors}


def _iou(a, b):
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    x0, y0 = max(ax0, bx0), max(ay0, by0)
    x1, y1 = min(ax0 + aw, bx0 + bw), min(ay0 + ah, by0 + bh)
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _jpeg_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


PERCEPTION = None


def get():
    global PERCEPTION
    if PERCEPTION is None:
        PERCEPTION = Perception()
    return PERCEPTION

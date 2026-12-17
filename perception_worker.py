#!/usr/bin/env python3
"""
BRIGHTLY PERCEPTION WORKER: looks at the live camera picture several times a second and reports
where people (and faces) are. Runs as its own process in the Coral Python (~/Coral/bin/python3),
started by brightly_perception.py (the brain). Python 3.9 compatible.

For every new picture:
  * Coral Edge TPU (SSD MobileNet v2, COCO, the same model as vision_worker.py): people and other
    objects with their boxes. Needs the Coral plugged in (blue USB 3 port).
  * YuNet (OpenCV, on the Pi's processor): faces + 5 face points (eyes, nose, mouth corners), used for
    "is this person looking at me?" (nose between the eyes = facing the camera).
  * A tiny "did something move?" check (difference to the previous picture, 64x48 grey).
Either detector alone is enough: no Coral = faces only, no face model = Coral only.

The picture: the newest camera JPEG, /dev/shm/brightly_frame.jpg (BRIGHTLY_FRAME), which the
portal's camera writes about 10 times a second while the brain asks for it.

Output: one JSON line per picture on stdout (coordinates 0..1 of the picture's width/height):
  {"t": <picture time>, "objects": [[label, score, x, y, w, h], ...], "ocolors": [colour of each object, ...],
   "faces": [[x, y, w, h, score, frontal 0/1], ...], "motion": [cx, cy, area] | null, "ms": 31}
The first line says what works: {"hello": {"coral": true, "faces": true, "errors": [...]}}
Commands on stdin, one JSON per line:
  {"cmd": "rate", "hz": 8}                 pictures per second to look at (0 = pause)
  {"cmd": "colors", "want": ["blue"]}     also find patches of these colours in every picture (Brightly's "tell me
                                            if you see a blue thing" / "track the red ball"): "colors": [[colour, x, y, w,
                                            h, share of the picture], ...]; [] = off (default)
  {"cmd": "faces", "always": true}         look for faces in every picture, even when the Coral saw nobody ("track faces")
  {"cmd": "detect", "id": 3, "paths": [..]} objects in photo files (the look-around scan and
                                            "what do you see?" use this, because the Coral can only be
                                            used by ONE program at a time) -> {"detect": {path: [[label, score], ...]}, "id": 3}
Test mode: --fake FILE  reports the detections written in FILE (JSON {"objects": [...], "faces": [...]})
instead of running models (the fake robot in tools/dev uses this).
"""
import json
import os
import queue
import sys
import threading
import time

FRAME = os.environ.get('BRIGHTLY_FRAME', '/dev/shm/brightly_frame.jpg')
MODELS = os.path.expanduser(os.environ.get('BRIGHTLY_MODELS', '~/brightly_models'))
CORAL_MODEL = os.path.expanduser(os.environ.get('CORAL_MODEL', '~/coral_models/ssd_mobilenet_v2_coco_quant_postprocess_edgetpu.tflite'))
CORAL_LABELS = os.path.expanduser(os.environ.get('CORAL_LABELS', '~/coral_models/coco_labels.txt'))
OBJECT_MIN = 0.50
PERSON_MIN = float(os.environ.get('PERCEPTION_PERSON_MIN', '0.55'))   # the brain also needs 3 sightings in a row
FACE_MIN = 0.6                     # YuNet confidence (the brain also needs 3 sightings in a row)
FACE_W = int(os.environ.get('PERCEPTION_FACE_W', '480'))   # face search at this width: 320 misses faces beyond ~1.5 m
PERSON_CONFUSION = {'cat', 'dog', 'bird', 'bear', 'horse'}            # MobileNet mixes these up with people


def say(obj):
    try:
        sys.stdout.write(json.dumps(obj, separators=(',', ':')) + '\n')
        sys.stdout.flush()
    except (BrokenPipeError, OSError):          # the brain went away: stop quietly
        os._exit(0)


def load_labels(path):
    labels = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split(maxsplit=1)
            if parts[0].isdigit():
                labels[int(parts[0])] = parts[1] if len(parts) == 2 else parts[0]
            else:
                labels[len(labels)] = line
    return labels


class Coral:
    def __init__(self):
        from pycoral.utils.edgetpu import make_interpreter
        from pycoral.adapters import common, detect
        if not os.path.isfile(CORAL_MODEL) or not os.path.isfile(CORAL_LABELS):
            raise RuntimeError(f'Coral model or labels missing ({CORAL_MODEL})')
        self.common, self.detect = common, detect
        self.labels = load_labels(CORAL_LABELS)
        self.it = make_interpreter(CORAL_MODEL)
        self.it.allocate_tensors()
        self.w, self.h = common.input_size(self.it)

    def objects(self, rgb):
        """rgb: numpy HxWx3 uint8 -> [[label, score, x, y, w, h], ...] (0..1)."""
        import cv2
        H, W = rgb.shape[:2]
        small = cv2.resize(rgb, (self.w, self.h))           # the model was trained on stretched 300x300 pictures
        self.common.set_input(self.it, small)
        self.it.invoke()
        out = []
        for o in self.detect.get_objects(self.it, score_threshold=OBJECT_MIN)[:12]:
            label = self.labels.get(o.id, f'object_{o.id}')
            if label == 'person' and o.score < PERSON_MIN:
                continue
            b = o.bbox
            x0, y0 = max(0.0, b.xmin / self.w), max(0.0, b.ymin / self.h)
            x1, y1 = min(1.0, b.xmax / self.w), min(1.0, b.ymax / self.h)
            if x1 > x0 and y1 > y0:
                out.append([label, round(float(o.score), 2), round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)])
        if any(o[0] == 'person' for o in out):
            out = [o for o in out if o[0] not in PERSON_CONFUSION]
        return out


class Faces:
    def __init__(self):
        import cv2
        self.cv2 = cv2
        self.det = None
        errors = []
        for name in ('face_detection_yunet_2023mar.onnx', 'face_detection_yunet_2022mar.onnx'):
            path = os.path.join(MODELS, name)
            if not os.path.isfile(path):
                errors.append(f'{name} missing')
                continue
            try:
                self.det = cv2.FaceDetectorYN.create(path, '', (FACE_W, FACE_W * 3 // 4), FACE_MIN, 0.3, 20)
                break
            except Exception as e:
                errors.append(f'{name}: needs OpenCV 4.8+ ({str(e)[:60]})')
        if self.det is None:
            raise RuntimeError('no face detector: ' + '; '.join(errors) + ' (run tools/pi/get_face_models.sh)')

    def faces(self, bgr):
        """-> [[x, y, w, h, score, frontal], ...] (0..1)."""
        H, W = bgr.shape[:2]
        scale = min(1.0, float(FACE_W) / W)
        small = self.cv2.resize(bgr, (max(1, int(W * scale)), max(1, int(H * scale)))) if scale < 1 else bgr
        self.det.setInputSize((small.shape[1], small.shape[0]))
        _, found = self.det.detect(small)
        out = []
        sw, sh = float(small.shape[1]), float(small.shape[0])
        for f in (found if found is not None else []):
            x, y, w, h = [float(v) for v in f[:4]]
            if w < 12 or h < 12:                               # too small (far away) to be sure
                continue
            rex, rey, lex, ley, nx, ny = [float(v) for v in f[4:10]]
            eye_d = abs(lex - rex) + 1e-6
            yaw = (nx - (rex + lex) / 2) / eye_d                 # 0 = nose exactly between the eyes
            frontal = 1 if abs(yaw) < 0.28 and eye_d / w > 0.28 else 0
            out.append([round(max(0.0, x / sw), 4), round(max(0.0, y / sh), 4), round(w / sw, 4), round(h / sh, 4),
                        round(float(f[14]), 2), frontal])
        out.sort(key=lambda f: -f[2] * f[3])
        return out[:8]


class Motion:
    def __init__(self):
        import cv2
        self.cv2 = cv2
        self.prev = None

    def check(self, bgr):
        cv2 = self.cv2
        g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(bgr, (64, 48)), cv2.COLOR_BGR2GRAY), (5, 5), 0)
        prev, self.prev = self.prev, g
        if prev is None:
            return None
        d = cv2.absdiff(g, prev)
        _, m = cv2.threshold(d, 25, 255, cv2.THRESH_BINARY)
        area = float(cv2.countNonZero(m)) / (64 * 48)
        if area < 0.02 or area > 0.6:                          # nothing / the whole picture (camera moved, light)
            return None
        mo = cv2.moments(m, True)
        if not mo['m00']:
            return None
        return [round(mo['m10'] / mo['m00'] / 64, 3), round(mo['m01'] / mo['m00'] / 48, 3), round(area, 3)]


# Colours on OpenCV's hue circle (0-179): name -> list of (low hue, high hue). White / black / grey use brightness.
HUES = {'red': [(0, 7), (171, 179)], 'orange': [(8, 19)], 'yellow': [(20, 33)], 'green': [(34, 85)],
        'blue': [(86, 128)], 'purple': [(129, 150)], 'pink': [(151, 170)]}
COLOR_MIN_SHARE = 0.012            # a patch must cover at least 1.2 % of the picture (a ball ~1.5 m away)
SAT_MIN = {'red': 140, 'orange': 155, 'pink': 125}   # skin is red/orange/pink but never this strong; others: 110


def color_mask(hsv, name):
    cv2 = __import__('cv2')
    import numpy as np
    if name in HUES:
        m = None
        for lo, hi in HUES[name]:
            part = cv2.inRange(hsv, np.array([lo, SAT_MIN.get(name, 110), 60], np.uint8),
                               np.array([hi, 255, 255], np.uint8))
            m = part if m is None else cv2.bitwise_or(m, part)
        return m
    if name == 'white':
        return cv2.inRange(hsv, np.array([0, 0, 200], np.uint8), np.array([179, 35, 255], np.uint8))
    if name == 'black':
        return cv2.inRange(hsv, np.array([0, 0, 0], np.uint8), np.array([179, 255, 40], np.uint8))
    if name == 'grey':
        return cv2.inRange(hsv, np.array([0, 0, 70], np.uint8), np.array([179, 30, 190], np.uint8))
    return None


def color_patches(bgr, want, faces=()):
    """The biggest patch of each wanted colour: [[colour, x, y, w, h, share], ...] (0..1).
    faces: face boxes (0..1) of this picture: skin is never "a red / orange / pink thing"."""
    import cv2
    small = cv2.resize(bgr, (160, 120))
    hsv = cv2.cvtColor(cv2.GaussianBlur(small, (5, 5), 0), cv2.COLOR_BGR2HSV)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    out = []
    for name in want:
        m = color_mask(hsv, name)
        if m is None:
            continue
        if name in SAT_MIN:
            for f in faces or ():                          # the face and the neck under it
                fx, fy, fw, fh = f[:4]
                x0, y0 = int(max(0, fx - fw * 0.3) * 160), int(max(0, fy - fh * 0.3) * 120)
                x1, y1 = int(min(1, fx + fw * 1.3) * 160), int(min(1, fy + fh * 1.8) * 120)
                m[y0:y1, x0:x1] = 0
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, kernel)
        found = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cnts = found[0] if len(found) == 2 else found[1]
        if not cnts:
            continue
        c = max(cnts, key=cv2.contourArea)
        share = cv2.contourArea(c) / (160.0 * 120.0)
        need = COLOR_MIN_SHARE * (4 if name in ('white', 'black', 'grey') else 1)    # walls and shadows: bigger only
        if share < need or share > 0.6:
            continue
        x, y, w, h = cv2.boundingRect(c)
        out.append([name, round(x / 160.0, 3), round(y / 120.0, 3), round(w / 160.0, 3), round(h / 120.0, 3),
                    round(share, 3)])
    return out


def color_name(bgr, box):
    """The main colour of the middle of a box ('blue', 'white'... or None): "a red cup", "the blue ball"."""
    import cv2
    import numpy as np
    H, W = bgr.shape[:2]
    x, y, w, h = box
    x0, x1 = int((x + w * 0.25) * W), int((x + w * 0.75) * W)
    y0, y1 = int((y + h * 0.25) * H), int((y + h * 0.75) * H)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    hsv = cv2.cvtColor(cv2.resize(bgr[y0:y1, x0:x1], (24, 24)), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    sat = hsv[(hsv[:, 1] > 90) & (hsv[:, 2] > 50)]
    if len(sat) > len(hsv) * 0.3:
        hue = int(np.median(sat[:, 0]))
        for name, ranges in HUES.items():
            if any(lo <= hue <= hi for lo, hi in ranges):
                return name
    v = float(np.median(hsv[:, 2]))
    return 'white' if v > 190 else 'black' if v < 45 else 'grey'


def big_person(objects):
    """A person taking up a good part of the picture (close): look for their face every picture."""
    return any(o[0] == 'person' and o[5] > 0.45 for o in objects)


def commands(q):
    for line in sys.stdin:
        try:
            q.put(json.loads(line))
        except ValueError:
            continue
    q.put({'cmd': 'quit'})


def detect_files(coral, paths):
    """Like vision_worker.py --images: top labels per photo (for the look-around and "what do you see")."""
    import cv2
    out = {}
    for p in paths:
        img = cv2.imread(p)
        if img is None or coral is None:
            out[p] = []
            continue
        seen, res, persons = set(), [], []
        for label, score, x, y, w, h in coral.objects(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)):
            if label == 'person':                       # every person, with where it is across the photo (0..1):
                persons.append([label, score, round(x + w / 2, 3)])   # the look-around merges people seen twice
                continue
            if label not in seen and len(res) < 5:
                seen.add(label)
                res.append([label, score])
        out[p] = persons + res
    return out


def main():
    fake = sys.argv[sys.argv.index('--fake') + 1] if '--fake' in sys.argv else None
    errors, coral, faces, motion = [], None, None, None
    if not fake:
        try:
            coral = Coral()
        except Exception as e:
            msg = f'{type(e).__name__}: {e}'
            if 'pycoral' in msg:
                msg = 'pycoral is missing in this Python (use ~/Coral/bin/python3): only faces, no whole people'
            elif 'delegate' in msg.lower() or 'edgetpu' in msg.lower() or 'No such device' in msg:
                msg = 'the Coral USB stick is not found (plug it into a blue USB 3 port): only faces, no whole people'
            errors.append(f'Coral: {msg}'[:200])
        try:
            faces = Faces()
        except Exception as e:
            errors.append(f'faces: {type(e).__name__}: {e}'[:200])
        try:
            motion = Motion()
        except Exception as e:
            errors.append(f'motion: {e}'[:120])
    say({'hello': {'coral': coral is not None, 'faces': faces is not None, 'fake': bool(fake), 'errors': errors,
                   'pid': os.getpid()}})
    if not fake and coral is None and faces is None:
        return 2
    q = queue.Queue()
    threading.Thread(target=commands, args=(q,), daemon=True).start()
    hz, last_mtime, last_t, n_frame = 8.0, 0.0, 0.0, 0
    want_colors, always_faces = [], False
    cv2 = None
    while True:
        try:
            while True:
                c = q.get_nowait()
                if c.get('cmd') == 'quit':
                    return 0
                if c.get('cmd') == 'rate':
                    hz = max(0.0, min(15.0, float(c.get('hz', 8))))
                elif c.get('cmd') == 'colors':
                    want_colors = [str(x) for x in (c.get('want') or []) if str(x) in HUES or x in ('white', 'black', 'grey')][:6]
                elif c.get('cmd') == 'faces':
                    always_faces = bool(c.get('always'))
                elif c.get('cmd') == 'detect':
                    say({'detect': detect_files(coral, c.get('paths') or []), 'id': c.get('id')})
        except queue.Empty:
            pass
        if hz <= 0 or time.time() - last_t < 1.0 / hz:
            time.sleep(0.01)
            continue
        if fake:
            last_t = time.time()
            try:
                with open(fake) as f:
                    d = json.load(f)
            except (OSError, ValueError):
                d = {}
            say({'t': round(time.time(), 3), 'objects': d.get('objects', []), 'faces': d.get('faces', []),
                 'motion': d.get('motion'), 'ocolors': d.get('ocolors', []),
                 'colors': [x for x in d.get('colors', []) if x[0] in want_colors], 'ms': 1})
            continue
        try:
            m = os.path.getmtime(FRAME)
        except OSError:
            time.sleep(0.05)
            continue
        if m <= last_mtime:
            time.sleep(0.01)
            continue
        last_mtime, last_t = m, time.time()
        if cv2 is None:
            import cv2
        bgr = cv2.imread(FRAME)
        if bgr is None:
            continue
        t0 = time.time()
        res = {'t': round(m, 3), 'objects': [], 'faces': [], 'motion': None}
        try:
            if coral is not None:
                res['objects'] = coral.objects(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            # The face search runs on the Pi's processor (the heavy part): with the Coral, only when it saw someone,
            # and at most every other picture while nobody is close. Without the Coral: every picture.
            people_seen = any(o[0] == 'person' for o in res['objects'])
            n_frame += 1
            if faces is not None and (coral is None or always_faces
                                      or (people_seen and (n_frame % 2 == 0 or big_person(res['objects'])))):
                res['faces'] = faces.faces(bgr)
            if motion is not None:
                res['motion'] = motion.check(bgr)
            if res['objects']:
                res['ocolors'] = [None if o[0] == 'person' else color_name(bgr, o[2:6]) for o in res['objects']]
            if want_colors:
                res['colors'] = color_patches(bgr, want_colors, res['faces'])
        except Exception as e:
            res['error'] = f'{type(e).__name__}: {e}'[:160]
        res['ms'] = int((time.time() - t0) * 1000)
        say(res)


if __name__ == '__main__':
    sys.exit(main() or 0)

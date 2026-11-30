#!/usr/bin/env python3
"""
BRIGHTLY FACES WORKER: finds faces in a photo and tells who they are. Runs as its own process
(started by brightly_people.py) in a Python that has OpenCV (the Coral env ~/Coral/bin/python3).

Models (download once with: bash ~/robotics-Brightly-/tools/pi/get_face_models.sh):
  ~/brightly_models/face_detection_yunet_2023mar.onnx   (finds faces; ~0.2 MB; needs OpenCV >= 4.8)
  ~/brightly_models/face_recognition_sface_2021dec.onnx (turns a face into 128 numbers; ~37 MB)

Protocol: one JSON command per line on stdin, one JSON answer per line on stdout.
  {"cmd": "identify", "image": "/path.jpg"}  -> {"ok": true, "faces": [{"box": [x,y,w,h], "score": .9,
                                                  "name": "Raj" | null, "id": "...", "similarity": .52}]}
  {"cmd": "embed", "image": "/path.jpg"}     -> {"ok": true, "faces": [{"box": [...], "embedding": [128 floats],
                                                  "thumb": "/path_thumb.jpg"}]}   (biggest face first)
  {"cmd": "ping"}                            -> {"ok": true, "opencv": "4.8.0"}
The people list (names + embeddings, no photos) is ~/brightly_data/people.json, re-read when it changes.
Only the numbers are compared; a match needs cosine similarity >= MATCH (OpenCV's advice is 0.363).
"""
import json
import os
import sys

import cv2
import numpy as np

MODELS = os.path.expanduser(os.environ.get('BRIGHTLY_MODELS', '~/brightly_models'))
PEOPLE = os.path.join(os.path.expanduser(os.environ.get('BRIGHTLY_DATA', '~/brightly_data')), 'people.json')
MATCH = float(os.environ.get('FACE_MATCH', '0.40'))
MIN_FACE = 48            # pixels: smaller faces are too far away to recognise reliably


def load_detector():
    errors = []
    for name in ('face_detection_yunet_2023mar.onnx', 'face_detection_yunet_2022mar.onnx'):
        path = os.path.join(MODELS, name)
        if not os.path.isfile(path):
            errors.append(f'{name} missing')
            continue
        try:
            return cv2.FaceDetectorYN.create(path, '', (320, 320), 0.8, 0.3, 50)
        except Exception as e:                # 2023mar needs OpenCV >= 4.8
            errors.append(f'{name} does not load in OpenCV {cv2.__version__} (needs 4.8+: '
                          f"pip install 'opencv-python-headless>=4.8,<4.11'): {str(e)[:60]}")
    raise RuntimeError('no face detector: ' + '; '.join(errors) + ' (run tools/pi/get_face_models.sh)')


def load_recognizer():
    path = os.path.join(MODELS, 'face_recognition_sface_2021dec.onnx')
    if not os.path.isfile(path) or os.path.getsize(path) < 1_000_000:
        raise RuntimeError('face_recognition_sface_2021dec.onnx missing (run tools/pi/get_face_models.sh)')
    return cv2.FaceRecognizerSF.create(path, '')


class People:
    def __init__(self):
        self.mtime = None
        self.items = []                       # (id, name, matrix of normalised embeddings)

    def refresh(self):
        try:
            m = os.path.getmtime(PEOPLE)
        except OSError:
            self.items, self.mtime = [], None
            return
        if m == self.mtime:
            return
        self.mtime = m
        try:
            with open(PEOPLE, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        items = []
        for p in data:
            embs = np.array(p.get('embeddings') or [], dtype=np.float32)
            if embs.ndim == 2 and embs.shape[1] == 128 and len(embs):
                embs /= np.linalg.norm(embs, axis=1, keepdims=True) + 1e-9
                items.append((p['id'], p['name'], embs))
        self.items = items

    def best(self, emb):
        e = emb / (np.linalg.norm(emb) + 1e-9)
        best = (None, None, 0.0)
        for pid, name, embs in self.items:
            sim = float(np.max(embs @ e))
            if sim > best[2]:
                best = (pid, name, sim)
        return best


def faces_in(img, det):
    h, w = img.shape[:2]
    scale = 1.0
    if max(h, w) > 640:                       # detection on a smaller copy is faster
        scale = 640 / max(h, w)
        small = cv2.resize(img, (int(w * scale), int(h * scale)))
    else:
        small = img
    det.setInputSize((small.shape[1], small.shape[0]))
    _, found = det.detect(small)
    out = []
    for f in (found if found is not None else []):
        f = f.copy()
        f[:14] /= scale                       # box + 5 landmarks back to full size
        if f[2] >= MIN_FACE and f[3] >= MIN_FACE:
            out.append(f)
    out.sort(key=lambda f: -f[2] * f[3])      # biggest (closest) first
    return out


def main():
    try:
        det, rec = load_detector(), load_recognizer()
        problem = None
    except Exception as e:
        det = rec = None
        problem = str(e)
    people = People()
    for line in sys.stdin:
        try:
            cmd = json.loads(line)
        except ValueError:
            continue
        try:
            if cmd.get('cmd') == 'ping':
                out = {'ok': problem is None, 'opencv': cv2.__version__, 'error': problem}
            elif problem:
                out = {'ok': False, 'error': problem}
            else:
                img = cv2.imread(cmd.get('image', ''))
                if img is None:
                    raise ValueError('could not read the image')
                faces = faces_in(img, det)
                res = []
                if cmd['cmd'] == 'identify':
                    people.refresh()
                    for f in faces[:6]:
                        emb = rec.feature(rec.alignCrop(img, f)).flatten()
                        pid, name, sim = people.best(emb)
                        known = sim >= MATCH
                        res.append({'box': [int(v) for v in f[:4]], 'score': round(float(f[14]), 2),
                                    'name': name if known else None, 'id': pid if known else None,
                                    'similarity': round(sim, 3)})
                elif cmd['cmd'] == 'embed':
                    for i, f in enumerate(faces[:1]):
                        crop = rec.alignCrop(img, f)
                        thumb = cmd['image'] + f'.face{i}.jpg'
                        cv2.imwrite(thumb, cv2.resize(crop, (96, 96)))
                        res.append({'box': [int(v) for v in f[:4]], 'embedding': [round(float(v), 5) for v in rec.feature(crop).flatten()],
                                    'thumb': thumb})
                else:
                    raise ValueError('unknown command')
                out = {'ok': True, 'faces': res, 'size': [img.shape[1], img.shape[0]]}
        except Exception as e:
            out = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
        sys.stdout.write(json.dumps(out) + '\n')
        sys.stdout.flush()


if __name__ == '__main__':
    main()

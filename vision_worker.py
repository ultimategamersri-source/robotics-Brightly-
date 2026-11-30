#!/usr/bin/env python3
"""
ROVER-1 Vision Worker
Standalone script — runs inside the Coral pyenv.
Grabs one frame via rpicam-still, runs Coral Edge TPU inference,
prints JSON results to stdout, then exits.

Called by rover_brain.py as:
    subprocess.run(['~/Coral/bin/python3', '~/vision_worker.py'], ...)

Output format (one line of JSON):
    [{"label": "person", "score": 0.87}, {"label": "bottle", "score": 0.72}]
    or [] if nothing detected

When the result is [] because something FAILED (Coral missing, camera busy...), the reason
is written to stderr as one line starting with "VISION:" so rover_brain can show it.

Frame source, in this order:
    --image PATH                  a JPEG file you pass in
    --images P1 P2 ...            several photos in one go (the look-around scan); prints
                                  {"P1": [...], "P2": [...]} so the model loads only once
    /dev/shm/brightly_frame.jpg   the support portal's live frame, if under 3 s old
                                  (the portal holds the camera, so rpicam-still can't)
    rpicam-still                  otherwise
"""
import os, sys, subprocess, json, time
import numpy as np
from PIL import Image
from pycoral.utils.edgetpu import make_interpreter
from pycoral.adapters import common, detect

MODEL_PATH  = os.path.expanduser('~/coral_models/ssd_mobilenet_v2_coco_quant_postprocess_edgetpu.tflite')
LABELS_PATH = os.path.expanduser('~/coral_models/coco_labels.txt')
THRESHOLD   = 0.50
# A "person" needs more confidence: MobileNet sometimes calls a red board or a coat a person at ~0.5
PERSON_MIN  = float(os.environ.get('VISION_PERSON_MIN', '0.62'))
PORTAL_FRAME = os.environ.get('BRIGHTLY_FRAME', '/dev/shm/brightly_frame.jpg')
PORTAL_FRAME_MAX_AGE_S = 3.0

# Classes that MobileNet often confuses with "person"
PERSON_CONFUSION = {'cat', 'dog', 'bird', 'bear', 'horse'}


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


def why(msg):
    """Explain an empty result on stderr (stdout stays pure JSON)."""
    print(f"VISION: {msg}", file=sys.stderr)


def load_jpeg(path):
    try:
        return Image.open(path).convert('RGB')
    except Exception as e:
        why(f"could not read image {path}: {e}")
        return None


def capture_frame(image_path=None):
    """Return a PIL Image (RGB) or None (with the reason on stderr)."""
    if image_path:
        return load_jpeg(image_path)
    try:
        if time.time() - os.path.getmtime(PORTAL_FRAME) < PORTAL_FRAME_MAX_AGE_S:
            return load_jpeg(PORTAL_FRAME)
    except OSError:
        pass
    try:
        result = subprocess.run(
            ['rpicam-still', '-n', '-t', '800',      # 0.8 s so exposure/white balance settle
             '--width', '640', '--height', '480',     # (--immediate gave dark first frames ->
             '-e', 'jpg', '-o', '-'],                 #  false "person" detections)
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=10
        )
    except FileNotFoundError:
        why("rpicam-still is not installed")
        return None
    except subprocess.TimeoutExpired:
        why("rpicam-still timed out (camera busy or not detected)")
        return None
    if result.returncode != 0 or len(result.stdout) <= 100:
        err = result.stderr.decode(errors='replace').strip().splitlines()
        last = err[-1] if err else f"exit code {result.returncode}"
        why(f"camera capture failed: {last[:160]}")
        return None
    try:
        arr = np.frombuffer(result.stdout, dtype=np.uint8)
        import cv2
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is not None:
            return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        why("camera returned an image OpenCV could not decode")
    except Exception as e:
        why(f"decoding the camera image failed: {e}")
    return None


def fix_person_confusion(results):
    """
    If 'person' is detected, suppress cat/dog/bird/bear that are likely
    misidentifications of the same person (overlapping detections).
    """
    has_person = any(r['label'] == 'person' for r in results)
    if not has_person:
        return results
    return [r for r in results if r['label'] not in PERSON_CONFUSION]


def detect_one(interpreter, labels, img, model_w, model_h):
    img_resized = img.resize((model_w, model_h), Image.LANCZOS)
    common.set_input(interpreter, img_resized)
    interpreter.invoke()
    objs = detect.get_objects(interpreter, score_threshold=THRESHOLD)
    results, seen = [], set()
    for obj in objs[:8]:
        label = labels.get(obj.id, f'object_{obj.id}')
        if label == 'person' and obj.score < PERSON_MIN:
            continue
        if label not in seen:
            results.append({'label': label, 'score': round(obj.score, 2)})
            seen.add(label)
        if len(results) >= 5:
            break
    return fix_person_confusion(results)


def main():
    # Check files exist
    image_path = None
    if '--image' in sys.argv:
        i = sys.argv.index('--image')
        image_path = sys.argv[i + 1] if i + 1 < len(sys.argv) else None
    many = sys.argv[sys.argv.index('--images') + 1:] if '--images' in sys.argv else None

    if not os.path.isfile(MODEL_PATH) or not os.path.isfile(LABELS_PATH):
        why(f"model or labels missing: {MODEL_PATH} / {LABELS_PATH}")
        print('{}' if many is not None else '[]')
        return

    labels = load_labels(LABELS_PATH)

    # Load Coral
    try:
        interpreter = make_interpreter(MODEL_PATH)
        interpreter.allocate_tensors()
        model_w, model_h = common.input_size(interpreter)
    except Exception as e:
        why(f"Coral Edge TPU not available (is it plugged into a blue USB 3 port?): {e}")
        print('{}' if many is not None else '[]')
        return

    if many is not None:
        out = {}
        for path in many:
            img = load_jpeg(path)
            out[path] = detect_one(interpreter, labels, img, model_w, model_h) if img is not None else []
        print(json.dumps(out))
        return

    # Capture frame
    img = capture_frame(image_path)
    if img is None:
        print('[]')
        return

    # Resize, infer, deduplicate (top 5), fix person/animal confusion
    results = detect_one(interpreter, labels, img, model_w, model_h)
    if not results:
        why(f"camera and Coral worked; nothing recognised above {int(THRESHOLD*100)}% confidence")

    print(json.dumps(results))


if __name__ == '__main__':
    main()


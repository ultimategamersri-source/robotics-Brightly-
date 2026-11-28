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
"""
import os, sys, subprocess, json
import numpy as np
from PIL import Image
from pycoral.utils.edgetpu import make_interpreter
from pycoral.adapters import common, detect

MODEL_PATH  = os.path.expanduser('~/coral_models/ssd_mobilenet_v2_coco_quant_postprocess_edgetpu.tflite')
LABELS_PATH = os.path.expanduser('~/coral_models/coco_labels.txt')
THRESHOLD   = 0.50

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


def capture_frame():
    """Grab one JPEG via rpicam-still, return as PIL Image (RGB) or None."""
    try:
        result = subprocess.run(
            ['rpicam-still', '-n', '--immediate',
             '--width', '640', '--height', '480',
             '-e', 'jpg', '-o', '-'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=10
        )
        if result.returncode == 0 and len(result.stdout) > 100:
            arr = np.frombuffer(result.stdout, dtype=np.uint8)
            import cv2
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is not None:
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                return Image.fromarray(rgb)
    except Exception:
        pass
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


def main():
    # Check files exist
    if not os.path.isfile(MODEL_PATH) or not os.path.isfile(LABELS_PATH):
        print('[]')
        return

    labels = load_labels(LABELS_PATH)

    # Load Coral
    try:
        interpreter = make_interpreter(MODEL_PATH)
        interpreter.allocate_tensors()
        model_w, model_h = common.input_size(interpreter)
    except Exception:
        print('[]')
        return

    # Capture frame
    img = capture_frame()
    if img is None:
        print('[]')
        return

    # Resize and infer
    img_resized = img.resize((model_w, model_h), Image.LANCZOS)
    common.set_input(interpreter, img_resized)
    interpreter.invoke()
    objs = detect.get_objects(interpreter, score_threshold=THRESHOLD)

    # Build results (deduplicated, top 5)
    results = []
    seen = set()
    for obj in objs[:8]:
        label = labels.get(obj.id, f'object_{obj.id}')
        if label not in seen:
            results.append({'label': label, 'score': round(obj.score, 2)})
            seen.add(label)
        if len(results) >= 5:
            break

    # Fix person/animal confusion
    results = fix_person_confusion(results)

    print(json.dumps(results))


if __name__ == '__main__':
    main()


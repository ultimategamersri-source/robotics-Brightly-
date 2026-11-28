#!/usr/bin/env python3
"""
ROVER-1 Vision Test — standalone
Run in coral310 env:  python test_vision.py

Tests: picamera2 capture → tflite-runtime + Coral Edge TPU → object detection
No rover_brain dependency — safe to run any time.
"""
import sys, os, time

MODEL_PATH  = os.path.expanduser('~/coral_models/ssd_mobilenet_v2_coco_quant_postprocess_edgetpu.tflite')
LABELS_PATH = os.path.expanduser('~/coral_models/coco_labels.txt')

# ── 1. Check files ────────────────────────────────────────────
print("\n=== ROVER-1 Vision Test ===\n")
for path, name in [(MODEL_PATH, 'Model'), (LABELS_PATH, 'Labels')]:
    if os.path.isfile(path):
        print(f"  ✓ {name}: {path}")
    else:
        print(f"  ✗ {name} NOT FOUND: {path}")
        print("    Run: cd ~/coral_models && wget <url>")
        sys.exit(1)

# ── 2. Load labels ────────────────────────────────────────────
with open(LABELS_PATH) as f:
    labels = {}
    for line in f:
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if parts[0].isdigit():
            # Format: "0 person"
            labels[int(parts[0])] = parts[1] if len(parts) == 2 else parts[0]
        else:
            # Format: "person" or "traffic light" — no index prefix
            labels[len(labels)] = line
print(f"  ✓ Labels loaded: {len(labels)} classes")

# ── 3. Load TFLite interpreter with Edge TPU delegate ─────────
print("\nLoading Edge TPU interpreter...", end='', flush=True)
try:
    from tflite_runtime.interpreter import Interpreter, load_delegate
    interpreter = Interpreter(
        model_path=MODEL_PATH,
        experimental_delegates=[load_delegate('libedgetpu.so.1')]
    )
    interpreter.allocate_tensors()
    print(" ✓ Edge TPU ready!")
except Exception as e:
    print(f" ✗ FAILED: {e}")
    print("\n  Troubleshoot:")
    print("  - Is Coral USB plugged in?")
    print("  - Did you run: sudo apt install libedgetpu1-std")
    print("  - Are you in coral310 env?  pyenv activate coral310")
    sys.exit(1)

# Get model input size
input_details  = interpreter.get_input_details()
output_details = interpreter.get_output_details()
input_shape = input_details[0]['shape']  # e.g. [1, 300, 300, 3]
h, w = input_shape[1], input_shape[2]
print(f"  Model input size: {w}×{h}")

# ── 4. Init camera ────────────────────────────────────────────
print("\nInitialising camera...", end='', flush=True)
try:
    from picamera2 import Picamera2
    cam = Picamera2()
    cfg = cam.create_still_configuration(
        main={"size": (640, 480), "format": "RGB888"}
    )
    cam.configure(cfg)
    cam.start()
    time.sleep(1.5)  # sensor warmup
    print(" ✓ Camera ready!")
except Exception as e:
    print(f" ✗ FAILED: {e}")
    print("  Is picamera2 installed?  pip install picamera2")
    sys.exit(1)

# ── 5. Capture + detect ───────────────────────────────────────
print("\nCapturing frame and running inference...\n")
import numpy as np
from PIL import Image

try:
    frame = cam.capture_array()
    print(f"  Frame captured: {frame.shape}")

    # Resize to model input
    img = Image.fromarray(frame)
    img_resized = img.resize((w, h), Image.LANCZOS)
    input_data = np.expand_dims(np.array(img_resized, dtype=np.uint8), axis=0)

    interpreter.set_tensor(input_details[0]['index'], input_data)

    t0 = time.time()
    interpreter.invoke()
    elapsed_ms = (time.time() - t0) * 1000

    # Parse outputs — SSD MobileNet v2 output format:
    # [0] = bounding boxes  [1] = class ids  [2] = scores  [3] = count
    boxes   = interpreter.get_tensor(output_details[0]['index'])[0]
    classes = interpreter.get_tensor(output_details[1]['index'])[0]
    scores  = interpreter.get_tensor(output_details[2]['index'])[0]
    count   = int(interpreter.get_tensor(output_details[3]['index'])[0])

    print(f"  Inference time: {elapsed_ms:.1f} ms")
    print(f"  Raw detections: {count}\n")

    THRESHOLD = 0.4
    found = []
    for i in range(count):
        score = float(scores[i])
        if score >= THRESHOLD:
            cls_id = int(classes[i])
            label  = labels.get(cls_id, f'class_{cls_id}')
            found.append((label, score))

    if found:
        print(f"  ✓ Detected {len(found)} object(s) above {THRESHOLD} threshold:")
        for label, score in found:
            print(f"    • {label:20s}  {score:.0%}")
    else:
        print(f"  No objects detected above {THRESHOLD} threshold.")
        print("  (Try pointing camera at something obvious — a person, bottle, chair)")

except Exception as e:
    print(f"  ✗ Inference failed: {e}")
    import traceback; traceback.print_exc()
finally:
    cam.stop()
    cam.close()

print("\n=== Vision test complete ===\n")

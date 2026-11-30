#!/bin/bash
# Downloads the face models for people recognition into ~/brightly_models (about 38 MB, once)
# and checks that the Coral Python's OpenCV can use them.
# Models: OpenCV Zoo (Apache-2.0): YuNet face detector + SFace face recogniser.
set -e
D="${BRIGHTLY_MODELS:-$HOME/brightly_models}"
mkdir -p "$D"
cd "$D"
BASE=https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models
for f in face_detection_yunet/face_detection_yunet_2023mar.onnx \
         face_recognition_sface/face_recognition_sface_2021dec.onnx; do
  n=$(basename "$f")
  if [ -s "$n" ] && [ "$(stat -c%s "$n")" -gt 100000 ]; then echo "have $n"; continue; fi
  echo "downloading $n ..."
  curl -fL --retry 3 -o "$n.part" "$BASE/$f" && mv "$n.part" "$n"
done
ls -la "$D"
PY="$HOME/Coral/bin/python3"; [ -x "$PY" ] || PY=python3
"$PY" - <<'PYEOF' || true
import sys
try:
    import cv2
except ImportError:
    sys.exit(f"OpenCV is missing in {sys.executable}. Install it: {sys.executable} -m pip install 'opencv-python-headless>=4.8,<4.11'")
v = tuple(int(x) for x in cv2.__version__.split('.')[:2])
print('OpenCV', cv2.__version__, 'in', sys.executable)
if v < (4, 8):
    print("This OpenCV is too old for the face detector (needs 4.8 or newer). Upgrade it with:")
    print(f"  {sys.executable} -m pip install 'opencv-python-headless>=4.8,<4.11'")
else:
    print("OK: restart the robot; Teach > People should say 'Face recognition ready'.")
PYEOF

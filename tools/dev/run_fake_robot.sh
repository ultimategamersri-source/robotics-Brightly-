#!/bin/bash
# Start the whole robot on a PC/cloud box with fakes: Arduino (pty), camera, Piper, aplay, eSpeak,
# whisper, llama-server, servos (gpiozero mock pins). Portal: http://localhost:8830  password: pw
# Needs: python3 with pyserial + pillow; optional venv with opencv-python-headless>=4.8 + numpy +
# gpiozero (VENV=/path/to/venv) for faces and servos; face models in $MODELS (get_face_models.sh).
# Stop: pkill -f harness.py; pkill -f fake_
set -e
REPO="$(cd "$(dirname "$0")/../.." && pwd)"; DEV="$REPO/tools/dev"
W="${W:-/tmp/brightly_fake}"; VENV="${VENV:-}"; MODELS="${MODELS:-$HOME/brightly_models}"
pkill -f "$DEV/harness.py" 2>/dev/null || true; pkill -f fake_arduino.py 2>/dev/null || true
pkill -f fake_llama.py 2>/dev/null || true; pkill -f fake_camera.py 2>/dev/null || true; pkill -f fake_chatbot.py 2>/dev/null || true; sleep 1
rm -rf "$W"; mkdir -p "$W/home/piper/piper" "$W/data" "$W/gpz"
cp "$DEV/bin/piper" "$W/home/piper/piper/piper"
for v in en_US-ryan-medium en_US-ryan-low; do        # fake voices: >1 MB + a valid .json
  head -c 1500000 /dev/zero > "$W/home/piper/piper/$v.onnx"
  echo '{"audio": {"sample_rate": 22050}, "phoneme_id_map": {"_": [0], "a": [14], "aɪ": [161]}}' > "$W/home/piper/piper/$v.onnx.json"; done
echo codepoint > "$W/fake_mode"     # like KK's Pi: an older Piper program with newer voice files
echo "-1 -1 -1" > "$W/dist.txt"; : > "$W/camsrc"; echo "what is your name" > "$W/say.txt"; head -c 1100000 /dev/zero > "$W/ggml-fake.bin"
head -c 1100000 /dev/zero > "$W/ggml-base.bin"         # a fake multilingual whisper model (languages)
echo '{"chatbot": {"url": "http://127.0.0.1:8840"}}' > "$W/data/settings.json"   # the fake school chatbot
EXTRA=""
if [ -n "$VENV" ]; then
  SP="$(ls -d "$VENV"/lib/python3*/site-packages)"
  for d in "$SP"/gpiozero* "$SP"/colorzero*; do ln -s "$d" "$W/gpz/"; done
  EXTRA="FACES_PYTHON=$VENV/bin/python PERCEPTION_PYTHON=$VENV/bin/python"
fi
(python3 "$DEV/fake_llama.py" > /dev/null 2>&1 < /dev/null &)
(python3 "$DEV/fake_chatbot.py" 8840 "$W/chatbot.log" > /dev/null 2>&1 < /dev/null &)
(python3 "$DEV/fake_arduino.py" "$W/dist.txt" "$W/ard.log" "$W/servos.json" > "$W/pty.txt" 2>/dev/null < /dev/null &)
sleep 1.2
rm -f "$W/fifo"; mkfifo "$W/fifo"; (sleep 86400 > "$W/fifo" 2>/dev/null < /dev/null &)
(cd "$W" && env REPO="$REPO" W="$W" HOME="$W/home" PATH="$DEV/bin:$PATH" PYTHONPATH="$W/gpz" \
  GPIOZERO_PIN_FACTORY=mock GPIOZERO_MOCK_PIN_CLASS=mockpwmpin $EXTRA BRIGHTLY_MODELS="$MODELS" \
  WHISPER_BIN="$DEV/bin/whisper-cli" WHISPER_MODEL="$W/ggml-fake.bin" WHISPER_MODEL_MULTI="$W/ggml-base.bin" FAKE_SAY_FILE="$W/say.txt" APLAY_LOG="$W/aplay.log" FAKE_MODE_FILE="$W/fake_mode" BRIGHTLY_VOICE_RETRY_S="${BRIGHTLY_VOICE_RETRY_S:-120}" \
  BRIGHTLY_DATA="$W/data" BRIGHTLY_LOG_DIR="$W/logs" GPS_PORT=/dev/nonexistent PORTAL_PORT=8830 PORTAL_PASSWORD=pw \
  PORTAL_CAMERA_CMD="python3 $DEV/fake_camera.py $W/camsrc" BRIGHTLY_FRAME="$W/frame.jpg" BRIGHTLY_STATIC="$REPO/brightly_static" \
  BRIGHTLY_TEMP_FILE="$W/temp.txt" OLED="file:$W/oled.png" PERCEPTION_FAKE="${PERCEPTION_FAKE:-}" PERCEPTION_FACE_W="${PERCEPTION_FACE_W:-640}" NET_CHECK_HOSTS=127.0.0.1:8080 python3 -u "$DEV/harness.py" < "$W/fifo" > "$W/brain.log" 2>&1 &)
sleep 8; head -30 "$W/brain.log"
echo; echo "Portal: http://localhost:8830 (any user, password pw).  Obstacles: echo '18 80 -1' > $W/dist.txt"
echo "Camera shows a photo: echo /path/face.jpg > $W/camsrc   Tablet 'hears': echo 'hello' > $W/say.txt"
echo "Sensors (sketch v4.2): echo '{\"gas\": 650, \"temp\": null}' > $W/sensors.json   Rear: echo '-1 -1 -1 12' > $W/dist.txt"
echo "School chatbot: fake on :8840 (log $W/chatbot.log; touch $W/chatbot.log.down = it fails)"

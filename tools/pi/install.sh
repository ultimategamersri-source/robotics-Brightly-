#!/bin/bash
# Brightly installer / updater for the Pi (user pixel). Run from an unpacked copy of the repo:
#   bash tools/pi/install.sh
# Copies the robot's programs into your home folder, the web page into ~/brightly_static,
# and the AI key-swap package into ~/robotics-Brightly-/software/llm (your .env is kept).
# Everything it replaces is copied first to ~/brightly_backup/<date-time>/.
# Your data (~/brightly_data: memory, prompts, map, calibration; ~/brightly_logs) is never touched.
set -e
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
STAMP="$(date +%Y%m%d-%H%M%S)"
BAK="$HOME/brightly_backup/$STAMP"
mkdir -p "$BAK"
echo "Installing Brightly from $SRC"

FILES="rover_brain.py rover_controller.py vision_worker.py brightly_portal.py brightly_log.py brightly_net.py
       brightly_ears.py brightly_state.py brightly_nav.py brightly_gps.py
       brightly_people.py faces_worker.py brightly_scan.py brightly_talks.py brightly_oled.py
       brightly_perception.py perception_worker.py brightly_life.py
       brightly_chatbot.py brightly_lang.py brightly_social.py brightly_sensors.py brightly_watch.py
       brightly_control.py brightly_learn.py"
for f in $FILES; do
  [ -f "$HOME/$f" ] && cp -p "$HOME/$f" "$BAK/"
  cp "$SRC/$f" "$HOME/$f"
done
cp "$SRC/tools/pi/voice_test.py" "$HOME/brightly_voice_test.py"

# web page: swap the whole folder at once
if [ -d "$HOME/brightly_static" ]; then cp -rp "$HOME/brightly_static" "$BAK/"; fi
rm -rf "$HOME/brightly_static.new"
cp -r "$SRC/brightly_static" "$HOME/brightly_static.new"
rm -rf "$HOME/brightly_static"
mv "$HOME/brightly_static.new" "$HOME/brightly_static"

# AI key-swap package (keeps software/llm/.env)
LLM="$HOME/robotics-Brightly-/software/llm"
mkdir -p "$LLM"
if [ -d "$LLM/brightly_llm" ]; then cp -rp "$LLM/brightly_llm" "$BAK/brightly_llm"; fi
rm -rf "$LLM/brightly_llm"
cp -r "$SRC/software/llm/brightly_llm" "$LLM/brightly_llm"
mkdir -p "$LLM/tools"
cp "$SRC/software/llm/tools/gemini_diag.py" "$LLM/tools/" 2>/dev/null || true
cp "$SRC/software/llm/.env.example" "$LLM/.env.example"

# reference copies (Arduino sketches, docs)
mkdir -p "$HOME/robotics-Brightly-/firmware" "$HOME/robotics-Brightly-/docs"
cp -r "$SRC/firmware/." "$HOME/robotics-Brightly-/firmware/"
cp -r "$SRC/docs/." "$HOME/robotics-Brightly-/docs/"
mkdir -p "$HOME/robotics-Brightly-/tools/pi"
cp "$SRC/tools/pi/get_face_models.sh" "$HOME/robotics-Brightly-/tools/pi/"

cd "$HOME"
python3 -m py_compile $FILES brightly_voice_test.py
echo
echo "INSTALLED OK. Backup of the old files: $BAK"
echo "Start the robot as usual:  ~/start_rover.sh   (it must run rover_brain.py with --portal)"
grep -q -- "--portal" "$HOME/start_rover.sh" 2>/dev/null || echo "NOTE: ~/start_rover.sh has no --portal; the web console won't start. Send it to Claude."
[ -f "$HOME/brightly_models/face_recognition_sface_2021dec.onnx" ] || echo "Face recognition: run once:  bash ~/robotics-Brightly-/tools/pi/get_face_models.sh"

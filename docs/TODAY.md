# Getting it working today (PuTTY steps)

Do these on the Pi, one block at a time. Paste each block into PuTTY (right-click pastes). Lift the wheels off the ground before step 4.

## 1. Check the main code is the new version
```
grep -c init_cloud_llm ~/rover_brain.py
```
`0` means it's still old: paste `15_UPDATE_MAIN_CODE.txt` first. `1` or more means it's up to date.

## 2. Fix the LLM settings
```
cd ~/robotics-Brightly-/software/llm
grep -q GEMINI_THINKING_LEVEL .env || echo "GEMINI_THINKING_LEVEL=low" >> .env
grep -q LLM_TIMEOUT_S= .env || echo "LLM_TIMEOUT_S=60" >> .env
set -a; . ./.env; set +a
curl -s https://integrate.api.nvidia.com/v1/models -H "Authorization: Bearer $NVIDIA_API_KEY" | python3 -c "import sys,json; [print(m['id']) for m in json.load(sys.stdin)['data'] if 'instruct' in m['id'] and any(k in m['id'] for k in ('llama','qwen','mistral','gemma'))]"
```
Pick a small chat model from the list (8B or fewer parameters), then put its name in place of `NAME_FROM_LIST`:
```
sed -i 's#^NVIDIA_MODEL=.*#NVIDIA_MODEL=NAME_FROM_LIST#' .env
python3 -m brightly_llm --both "hi"
```
Both should answer. If Gemini rejects "thinkingLevel", run `sed -i '/GEMINI_THINKING_LEVEL/d' .env` and try again.

## 3. Flash the Uno from the Pi (no PC needed)
Plug the Uno into the Pi over USB. These commands install arduino-cli once, compile the sketch, and upload it:
```
mkdir -p ~/bin && cd ~ && curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | BINDIR=~/bin sh
~/bin/arduino-cli core update-index && ~/bin/arduino-cli core install arduino:avr
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
~/bin/arduino-cli compile --fqbn arduino:avr:uno ~/robotics-Brightly-/firmware/rover_motor
~/bin/arduino-cli upload -p /dev/ttyACM0 --fqbn arduino:avr:uno ~/robotics-Brightly-/firmware/rover_motor
```
If `ls` shows `/dev/ttyUSB0` instead (a clone Uno), use that in the upload line and in `SERIAL_PORT` in the two Python files.
Stop `rover_brain.py` before uploading, because only one program can use the port at a time.

## 4. Test the auto-stop (wheels in the air)
```
python3 -c "import serial,time;s=serial.Serial('/dev/ttyACM0',9600,timeout=1);time.sleep(2);print(s.read(200).decode());s.write(b'3F');time.sleep(3);print(s.read(300).decode())"
```
The wheels should spin forward slowly for about 1 s and then stop by themselves. The output should end with `WATCHDOG stop (no command from Pi)`.
If one side spins backwards, set `INVERT_LEFT` or `INVERT_RIGHT` to `true` in the sketch and upload again.

## 5. Drive by hand
```
python3 ~/rover_controller.py
```
Type `F`: it keeps going. `S` stops it. `?` shows the status. Try `L`, `R`, `B` and speeds `1`–`9`. Press Ctrl+C while it's moving: it should stop within 1 s.

## 6. Run the brain
Start it the way you normally do (`./start_rover.sh`), or start llama-server and then run:
```
python3 ~/rover_brain.py --vision
```
Type "come here", "turn left", "what do you see" and a free question. Each LLM reply shows which model answered, e.g. `[LLM: gemini]`.

## Safety with the 12 V lead-acid battery
- Put an inline fuse (about 3 to 5 A) on the battery's + wire. Lead-acid can push very high current into a short.
- With 12 V in, the L298N gives the motors about 10 V at full speed. If your motors are small 3–6 V "TT" motors, lower `MAX_PWM` in the sketch (to about 150) so they aren't over-driven.
- Join the grounds of the battery, the L298N and the Uno.

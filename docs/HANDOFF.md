# Brightly rover: handoff for the next session

Paste this whole note into a new chat so it knows where things stand. Updated 2026-11-28, 3:40 PM IST.

## The goal
A service and rescue robot that acts like C-3PO (polite, talks, guides people) and R2-D2 (helps in emergencies). It has three modes:
1. **Institutional:** the online chatbot on the school sites https://schooltesting3.netlify.app/ and https://modern-web-management.netlify.app/ (password `aaaa`).
2. **Standby:** talks to visitors, shows them where to go, and does what the instructor tells it.
3. **Crisis:** helps and rescues people, and works offline using what runs on the Pi itself. A **human support portal** on the web shows the camera and telemetry, and a human operates the robot until there is signal and the GPS location is shared. Then the robot takes over talking and moving. (Confirmed by KK, but it's for **later**. The robot heads for the GPS location on its own **only** when the operator disconnects and tells it to finish the job outside signal range. Until then the human operator is in charge.)

Accuracy matters. Say what was tested and what wasn't.

## Hardware
- **KK has:** Raspberry Pi 4B, Pi camera (CSI, `rpicam-*`), Google Coral USB Edge TPU, a speaker (ALSA card 2), Arduino Uno and Mega, L298N driver, and a 4x4 chassis with 4 motors.
- **Motor battery:** a 12 V Zebronics lead-acid battery feeding the L298N. Lead-acid can give very high current, so add an inline fuse (about 3 to 5 A). The motors' voltage rating is unknown; if they are 3–6 V TT motors, lower `MAX_PWM` in the sketch.
- **The Uno is already wired as the motor board** with the sketch's pins (ENA 5, IN1 7, IN2 8, ENB 6, IN3 9, IN4 10, confirmed by KK). The Mega is spare.
- **KK doesn't have:** a microphone (commands are typed for now) or a GPS module.
- **Sriram's (a friend, not available, don't plan tests that need these):** ESP32-S3, DHT22, MQ-135, MPU6050, HC-SR04, INMP441 mic, MAX98357A amp.

## Repo: github.com/ultimategamersri-source/robotics-Brightly- (public)
Main has KK's upload (commit 6e2da09):
- `rover_brain.py`: ROVER-1 v6.0. Typed commands go through instant "quick commands" first, and anything else goes to a local llama.cpp server on `localhost:8080`. Replies end in tags like `[CMD:SPEED:DIR:SECS]`, `[VOL:x]` or `[SEE]`. It speaks with Piper TTS (cached clips), and `--vision` runs Coral detection through `~/vision_worker.py` in the `~/Coral` Python env. It drives the Arduino over `/dev/ttyACM0` at 9600 baud.
- `rover_controller.py`: manual serial driver (`F B L R S`, speed `1-9`).
- `vision_worker.py`, `vision_live.py`, `test_vision.py`: Coral SSD MobileNet v2 COCO with `rpicam`.
- `jarvissriramcode.ino` (Sriram): ESP32 voice assistant on Gemini Live, with tools and Google Sheet memory. It has a hard-coded key and Wi-Fi password, and KK accepted that risk.
- `Interplanetary_Rover_Steering_Fixed (1)sriramcode.ino` (Sriram): ESP32 hotspot dashboard. It drives an L298N directly, streams sensor data, and stops on its own after 600 ms with no command. Its MQ-135 "ppm" values are not calibrated.

**Work merged to `main` in PR #1 (2026-11-28):**
- `firmware/rover_motor/rover_motor.ino`: one sketch for the Uno or the Mega with the L298N. Pins: ENA 5, IN1 7, IN2 8, ENB 6, IN3 9, IN4 10. Commands: `F B L R S`, `1-9`, `K` (keep-alive) and `?` (status). **It stops the motors by itself after 800 ms with no input.** Tested only in a PC simulation, not compiled for AVR and not run on hardware.
- `rover_brain.py` and `rover_controller.py`: send `K` every 0.25 s while moving, using a serial lock. In `rover_brain.py`, `ask_llm()` tries the cloud first (Gemini, then NVIDIA) and falls back to the local llama-server. With no keys it runs local-only, as before. It can also run cloud-only when llama-server is down.
- `software/llm/brightly_llm`: a client that uses only the Python standard library and swaps keys automatically.
  - On a failure it puts that provider on pause: 429 for Retry-After or 60 s, a bad key for 1 h (Gemini reports a bad key as 400 `API_KEY_INVALID`), 5xx or network errors for 15 s.
  - Optional daily caps per provider, an optional usage-state file, and `status()` for the portal.
  - Settings come from env vars in `software/llm/.env`: `GEMINI_API_KEY`, `NVIDIA_API_KEY`, `LLM_PROVIDER_ORDER`, `GEMINI_MODEL` (default gemini-3.8-flash), `NVIDIA_MODEL` (the old default meta/llama-3.1-8b-instruct was retired on 2026-08-26, so this must be set), `GEMINI_THINKING_LEVEL=low` (Gemini 3.x) or `GEMINI_THINKING_BUDGET=0` (2.5 only), `LLM_TIMEOUT_S`, `*_DAILY_LIMIT`.
  - Tests: 14 offline tests pass (`python3 -m unittest` in `software/llm`). The NVIDIA endpoint was never reached live.
- `docs/PLAN.md`: inventory, phases, the ROS 2 decision, and open questions. `README.md` has the run steps.

## Decisions made
- **No ROS 2 for now.** There are no encoders or lidar yet, so Nav2 gains nothing, and ROS 2 Jazzy wants Ubuntu 24.04 (the Pi runs Raspberry Pi OS, with Piper and Coral already set up). Revisit at the autonomy phase.
- Keep the Pi to Arduino link as USB serial (no 3.3 V vs 5 V issues).
- Never commit keys; use `.env`, which is git-ignored.
- KK wants **every file also given as a copy-paste block for PuTTY**, using `cat > path <<'BRIGHTLY_EOF' ... BRIGHTLY_EOF`.

## Pi layout and live test status (as of 2026-11-28 3:15 PM IST)
- The Pi user is `pixel` (hostname MrSanDisk), and KK connects with PuTTY. The **main code KK runs lives in `~`**: `~/rover_brain.py`, `~/rover_controller.py`, `~/vision_worker.py`, `~/vision_live.py`, `~/test_vision.py` and `~/start_rover.sh` (contents not seen yet). Also in `~`: `~/Coral` (pyenv), `~/coral_models`, `~/llama.cpp`, `~/whisper.cpp` (so speech-to-text is possible once a mic arrives) and `~/models`.
- `~/robotics-Brightly-` holds the key-swap package (`software/llm`) and the sketch. `~/rover_brain.py` loads `brightly_llm` from `~/robotics-Brightly-/software/llm` and reads `.env` from there.
- The paste file `pi-paste/15_UPDATE_MAIN_CODE.txt` updates `~/rover_brain.py` and `~/rover_controller.py` (keeping the original as `.bak`) plus the llm package. KK may not have pasted it yet. Check with `grep -c init_cloud_llm ~/rover_brain.py`, where 0 means it's still the old version.
- Live results:
  - The unit tests pass on the Pi.
  - The first `--both` run showed both keys are valid. Gemini returned 404 (gemini-2.5-flash is not available to new users; use gemini-3.8-flash) and NVIDIA returned 410 (llama-3.1-8b-instruct was retired).
  - The second run, with gemini-3.8-flash and NVIDIA model `nvidia/riva-translate-4b-instruct-v2`, had **both calls time out (read timeout, 20 s)**. The connection worked but no answer came back in time.
  - Likely causes: Gemini 3 thinking slowly by default (`GEMINI_THINKING_LEVEL=low` was added for this), and the NVIDIA pick is a **translation** model, not a chat model, so a general instruct model should be chosen.
  - Still to check: rerun with `LLM_TIMEOUT_S=60` to see the real latency.
- KK pasted both API keys in plain text in the chat. Suggest making new keys at some point. KK has said the keys are free and isn't worried.

## What to do next (in order)
1. **Get both LLMs answering.**
   - Paste `15_UPDATE_MAIN_CODE.txt`.
   - In `.env`: add `GEMINI_THINKING_LEVEL=low` and `LLM_TIMEOUT_S=60`, and set `NVIDIA_MODEL` to a general chat/instruct model taken from `curl -s https://integrate.api.nvidia.com/v1/models -H "Authorization: Bearer $NVIDIA_API_KEY"` (look for llama, qwen, mistral or gemma with "instruct" in the name).
   - Run `python3 -m brightly_llm --both "hi"`.
   - If Gemini rejects `thinkingLevel`, remove that line.
   - Once latency is known, lower `LLM_TIMEOUT_S` (`rover_brain.py` defaults it to 8 s so the robot falls back to the local model quickly).
2. **Flash `rover_motor.ino` to the Uno** from the Pi with arduino-cli (`--fqbn arduino:avr:uno`, port `/dev/ttyACM0`; steps are in `docs/TODAY.md`). Remove the ENA/ENB jumpers. Lift the wheels and type `F` in the Serial Monitor (9600 baud, "No line ending"); it should stop after about 1 s. Then `python3 ~/rover_controller.py`, where `F` keeps going until `S` and Ctrl+C stops it. Then run `python3 ~/rover_brain.py --vision`.
3. GitHub access now works (PR #1 merged). Open new PRs from a `claude/...` branch.
4. **Build the support portal on the Pi (LAN):** an `rpicam-vid` MJPEG stream, drive buttons that send keep-alives, a "say this" box that speaks through Piper, and telemetry (mode, last command, LLM `status()`, Wi-Fi strength, CPU temperature, Coral detections).
5. **Add a mode state machine** (institutional, standby, crisis):
   - Institutional: a chat HTTP API for the school sites.
   - Crisis: cached offline phrases, person detection, and operator control.
6. **Put the portal on the internet** (Tailscale or Cloudflare Tunnel, with a login) and build the handover logic.
7. **Later:** a USB mic with whisper.cpp for voice, the ESP32 as a sensor board, GPS, encoders, then autonomy (ROS 2 could be reconsidered then).

**Working style KK asked for:** give every new or changed file as a PuTTY paste block (`cat > path <<'BRIGHTLY_EOF' ... BRIGHTLY_EOF`) aimed at the **main files in `~`**, keep `.bak` backups, and keep messages short and practical. Don't assume any model name is still available; check live.

## Open questions for KK
1. What voltage are the motors rated for? With 12 V in and about 2 V lost in the L298N, they get roughly 10 V at full speed.
2. Later, which GPS module should be bought? A NEO-6M or NEO-M8N on the Pi's serial port is the usual choice.

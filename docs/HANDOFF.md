# Brightly rover: handoff for the next session

Paste this whole note into a new chat so it knows where things stand. Updated 2026-11-28.

## The goal
A service and rescue robot that acts like C-3PO (polite, talks, guides people) and R2-D2 (helps in emergencies). It has three modes:
1. **Institutional:** the online chatbot on the school sites https://schooltesting3.netlify.app/ and https://modern-web-management.netlify.app/ (password `aaaa`).
2. **Standby:** talks to visitors, shows them where to go, and does what the instructor tells it.
3. **Crisis:** helps and rescues people, and works offline using what runs on the Pi itself. A **human support portal** on the web shows the camera and telemetry, and a human operates the robot until there is signal and the GPS location is shared. Then the robot takes over talking and moving. (This handover reading is assumed and still waiting on KK's confirmation.)

Accuracy matters. Say what was tested and what wasn't.

## Hardware
- **KK has:** Raspberry Pi 4B, Pi camera (CSI, `rpicam-*`), Google Coral USB Edge TPU, a speaker (ALSA card 2), Arduino Uno and Mega, L298N driver, and a 4x4 chassis with 4 motors.
- **KK doesn't have:** a microphone (commands are typed for now). It's unknown whether there is a GPS module or a motor battery.
- **Sriram's (a friend, not available, don't plan tests that need these):** ESP32-S3, DHT22, MQ-135, MPU6050, HC-SR04, INMP441 mic, MAX98357A amp.

## Repo: github.com/ultimategamersri-source/robotics-Brightly- (public)
Main has KK's upload (commit 6e2da09):
- `rover_brain.py`: ROVER-1 v6.0. Typed commands go through instant "quick commands" first, and anything else goes to a local llama.cpp server on `localhost:8080`. Replies end in tags like `[CMD:SPEED:DIR:SECS]`, `[VOL:x]` or `[SEE]`. It speaks with Piper TTS (cached clips), and `--vision` runs Coral detection through `~/vision_worker.py` in the `~/Coral` Python env. It drives the Arduino over `/dev/ttyACM0` at 9600 baud.
- `rover_controller.py`: manual serial driver (`F B L R S`, speed `1-9`).
- `vision_worker.py`, `vision_live.py`, `test_vision.py`: Coral SSD MobileNet v2 COCO with `rpicam`.
- `jarvissriramcode.ino` (Sriram): ESP32 voice assistant on Gemini Live, with tools and Google Sheet memory. It has a hard-coded key and Wi-Fi password, and KK accepted that risk.
- `Interplanetary_Rover_Steering_Fixed (1)sriramcode.ino` (Sriram): ESP32 hotspot dashboard. It drives an L298N directly, streams sensor data, and stops on its own after 600 ms with no command. Its MQ-135 "ppm" values are not calibrated.

**Work done in that session, not on GitHub yet** (the Claude GitHub app had no write access, so the push was refused; it's on branch `claude/project-thread-8p5r6m` locally and in the zip and paste files):
- `firmware/rover_motor/rover_motor.ino`: one sketch for the Uno or the Mega with the L298N. Pins: ENA 5, IN1 7, IN2 8, ENB 6, IN3 9, IN4 10. Commands: `F B L R S`, `1-9`, `K` (keep-alive) and `?` (status). **It stops the motors by itself after 800 ms with no input.** Tested only in a PC simulation, not compiled for AVR and not run on hardware.
- `rover_brain.py` and `rover_controller.py`: send `K` every 0.25 s while moving, using a serial lock. In `rover_brain.py`, `ask_llm()` tries the cloud first (Gemini, then NVIDIA) and falls back to the local llama-server. With no keys it runs local-only, as before. It can also run cloud-only when llama-server is down.
- `software/llm/brightly_llm`: a client that uses only the Python standard library and swaps keys automatically.
  - On a failure it puts that provider on pause: 429 for Retry-After or 60 s, a bad key for 1 h (Gemini reports a bad key as 400 `API_KEY_INVALID`), 5xx or network errors for 15 s.
  - Optional daily caps per provider, an optional usage-state file, and `status()` for the portal.
  - Settings come from env vars in `software/llm/.env`: `GEMINI_API_KEY`, `NVIDIA_API_KEY`, `LLM_PROVIDER_ORDER`, `GEMINI_MODEL` (default gemini-2.5-flash), `NVIDIA_MODEL` (meta/llama-3.1-8b-instruct), `GEMINI_THINKING_BUDGET=0`, `*_DAILY_LIMIT`.
  - Tests: 14 offline tests pass (`python3 -m unittest` in `software/llm`). The NVIDIA endpoint was never reached live.
- `docs/PLAN.md`: inventory, phases, the ROS 2 decision, and open questions. `README.md` has the run steps.

## Decisions made
- **No ROS 2 for now.** There are no encoders or lidar yet, so Nav2 gains nothing, and ROS 2 Jazzy wants Ubuntu 24.04 (the Pi runs Raspberry Pi OS, with Piper and Coral already set up). Revisit at the autonomy phase.
- Keep the Pi to Arduino link as USB serial (no 3.3 V vs 5 V issues).
- Never commit keys; use `.env`, which is git-ignored.
- KK wants **every file also given as a copy-paste block for PuTTY**, using `cat > path <<'BRIGHTLY_EOF' ... BRIGHTLY_EOF`.

## What to do next (in order)
1. **KK tests on hardware:** flash `rover_motor.ino` (check the pins and remove the ENA/ENB jumpers). Lift the wheels and type `F` in the Serial Monitor (9600 baud, "No line ending"); it should stop after about 1 s. Then `python3 rover_controller.py`, where `F` keeps going until `S` and Ctrl+C stops it. Then put the keys in `.env`, run `python3 -m brightly_llm --both "hi"`, then `python3 rover_brain.py --vision`.
2. **Fix GitHub write access**, then push the branch and open a PR. Install the Claude app with write access at https://github.com/apps/claude/installations/select_target. The other way is for KK to upload the zip contents through GitHub's web "Add files".
3. **Build the support portal on the Pi (LAN):** an `rpicam-vid` MJPEG stream, drive buttons that send keep-alives, a "say this" box that speaks through Piper, and telemetry (mode, last command, LLM `status()`, Wi-Fi strength, CPU temperature, Coral detections).
4. **Add a mode state machine** (institutional, standby, crisis):
   - Institutional: a chat HTTP API for the school sites.
   - Crisis: cached offline phrases, person detection, and operator control.
5. **Put the portal on the internet** (Tailscale or Cloudflare Tunnel, with a login) and build the handover logic.
6. **Later (needs Sriram's parts or new ones):** the ESP32 as a sensor board for the Pi, a mic for voice, GPS, encoders, then autonomy (possibly ROS 2 at that point).

## Open questions for KK
1. Does the current Arduino wiring use the same pins as the sketch?
2. Is there a GPS module and a motor battery?
3. Is the handover right? A human drives through the portal until the GPS location is shared, then the robot takes over.
4. Which board is the motor Arduino: the Uno or the Mega?

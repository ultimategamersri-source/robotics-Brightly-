# Brightly rover: handoff for the next session

Paste this whole note into a new chat so it knows where things stand. Updated 2026-11-28, evening IST (session 2).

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
- `firmware/rover_motor/rover_motor.ino`: one sketch for the Uno or the Mega with the L298N. Pins: ENA 5, IN1 6, IN2 7, IN3 8, IN4 9, ENB 10. Commands: `F B L R S`, `1-9`, `K` (keep-alive) and `?` (status). **It stops the motors by itself after 800 ms with no input.** Tested only in a PC simulation, not compiled for AVR and not run on hardware.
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

## Status after session 2 (2026-11-28, evening)
**Working on the real robot (tested by KK):**
- Motors: Uno + L298N + 12 V lead-acid. **Real wiring: ENA 5, IN1 6, IN2 7, IN3 8, IN4 9, ENB 10.** Sketch `rover_motor v2` is flashed; all four directions work; `?` prints version + pins; `T` (Serial Monitor) tests one side at a time.
- `~/rover_controller.py` drives it; it now reconnects after a USB drop and finds `ttyACM0`/`ttyACM1`.
- Cloud LLMs: keys and models are exported in `~/.bashrc` (not in `.env`): `GEMINI_MODEL` = Gemini 3.5 Flash Lite (KK picked it; exact id not seen by Claude), `NVIDIA_MODEL=minimaxai/minimax-m3.1-flash`, `GEMINI_THINKING_LEVEL=low`, `LLM_TIMEOUT_S=10`. Env vars win over `.env`.
  - Gemini 3.5-flash and 3.8-flash returned **503 "high demand"** (shown by `software/llm/tools/gemini_diag.py`); the earlier "read timeouts" were the same overload.
  - NVIDIA minimax answers in ~11-15 s; Gemini when healthy ~3-4 s.
- `~/start_rover.sh` starts llama-server (Qwen 0.5B) then `rover_brain.py --vision`. Always use it (quitting the brain kills llama-server).
- Voice: `speak()` now streams Piper into aplay (starts after sentence 1), queues replies in order, caches new replies. Tested on PC with fakes; KK applied it, sounded OK as far as known.

**Problems seen:**
- **Pi under-voltage** (`throttled=0x50000`, all USB devices dropped at once). Needs the official 5.1 V 3 A supply, or a 5 A buck converter if powered from the battery. Not fixed yet.
- Vision always said "I don't see anything clearly" in 1.5 s. Coral was missing from `lsusb` at one point. `vision_worker.py` now prints the reason on stderr (`VISION: ...`) and the brain shows it. Not yet re-tested on the Pi.
- KK said the Uno port is reliable, so **don't add port auto-detection to `rover_brain.py`** (it was added and reverted at KK's request).

**Added in session 2, not yet run on the Pi:**
- `brightly_portal.py` (phase 4): browser portal on port 8000, password `$PORTAL_PASSWORD`. Live MJPEG camera (`rpicam-vid`), hold-to-drive buttons and WASD keys (stops 0.6 s after release / tab closed / link lost), "say this" via Piper, "what do you see" via the Coral worker, telemetry (Arduino, camera fps, CPU temp, under-voltage, Wi-Fi dBm, load, LLM status, event log). Runs inside the brain with `rover_brain.py --vision --portal`, or alone with `python3 ~/brightly_portal.py`. Tested here with a fake camera, a fake serial port and Playwright.
- While the portal holds the camera, `vision_worker.py` reads `/dev/shm/brightly_frame.jpg` instead of calling `rpicam-still`.

**Added late in session 2 (tested on a PC with fakes, not yet on the Pi):**
- Portal "Instruct the robot" box + 🎤 hold-to-talk (operator speaks on phone → WAV → whisper.cpp on the Pi → `handle_instruction()`). Mic needs `https://<pi-ip>:8443` (self-made cert). "Say this" kept for exact words.
- `brightly_ears.py`: `transcribe()` (whisper.cpp, offline) + the robot's own ears: `--ears udp` (ESP32-S3 + INMP441 via `firmware/esp32_ears/esp32_ears.ino`) or `--ears usb`. Wake word "rover"/"brightly"; ignores the robot's own voice.
- `tools/pi/patch_instruct.py`: `handle_instruction()` in the brain (one path for console, portal, ears), speaking flag, `--ears`.
- KK's `start_rover.sh` keeps the program in a variable (`BRAIN=rover_brain.py`); `--portal` was added with `sed '/BRAIN/ s/--vision/--vision --portal/'`.
- Where Sriram's parts go and tomorrow's plan: `docs/VOICE_INTEGRATION.md`.

**Later still in session 2:**
- KK chose **tablet ears** over the ESP32 mic: `/ears` page in the portal (hands-free, wake word, ignores the robot's own voice via `is_busy`). `tools/pi/patch_tablet.py` passes `_robot_is_talking` to the portal.
- **The Pi keeps shutting down suddenly.** Most likely power (under-voltage was seen earlier). `tools/pi/powerlog.sh` logs throttled/temp/volts every 5 s to `~/power_log.txt` to catch it. KK still hasn't said how the Pi is powered.

**Crisis logging + offline switch (end of session 2, tested on a PC with fakes):**
- `brightly_log.py`: every printed line + errors + portal actions saved to `~/brightly_logs/<day>.jsonl` (fsync every 1 s), sorted into heard/said/saw/did/llm/net/error/system. Portal **Logs tab** (filters, search, day picker, live follow); after a link drop it says "N events happened while you were away" and highlights them.
- `brightly_net.py`: internet check every 3 s (TCP to 1.1.1.1/8.8.8.8/9.9.9.9:443); 2 fails = OFFLINE → brain skips the cloud and uses the local llama-server at once, says "I've lost the internet...", portal shows a red banner. 2 OKs = back.
- `tools/pi/patch_logs.py` wires both into the brain. Patch order on the Pi: patch_voice → patch_phase4 → patch_instruct → patch_tablet → patch_logs.
- **Pi power: KK uses a Samsung Galaxy Tab A9 charger** (about 5 V 2 A for a Pi): cause of the sudden shutdowns. Needs the official 5.1 V 3 A supply. KK's Pi was missing patch_voice (fixed with the install block).
- Future, info only (not to build yet): face recognition of everyday people, pan/tilt servos for 360° view; see PLAN.md section 6.

**Voice speed (end of session 2):** KK said the voice got slow. Cause: every new reply started a new Piper process that loads the ~120 MB ryan-high model (1-3 s, worse when throttled by the weak charger and with the camera encoding MJPEG). `tools/pi/patch_voice_fast.py`: one Piper stays loaded (`--output_dir` in /dev/shm, one WAV per sentence, played as soon as complete), warmed at boot, caches replies, logs "[voice] first sound after X s", falls back to the old way if Piper can't. `BRIGHTLY_VOICE` picks a voice (ryan-medium suggested, own cache folder). Portal camera now runs only while watched (+15 s), at `nice 10`. Tested with a fake Piper only; real Piper `--output_dir` behaviour not verified here.

## What to do next (in order)
1. KK: install the portal (paste blocks from session 2), run `~/start_rover.sh` with `--portal`, open `http://<pi-ip>:8000` from a phone/laptop on the same Wi-Fi.
2. Fix the Pi power supply; plug the Coral into a blue USB 3 port; check the vision reason messages.
3. Quick commands: add `forward`, `backward`, `move backward`, `left`, `right` (offered, not done).
4. Mode state machine (institutional / standby / crisis); institutional = chat HTTP API for the school sites.
5. Portal on the internet (Tailscale or Cloudflare Tunnel) + handover logic (robot goes to the GPS site on its own only if the operator disconnects and says "get it done"). Needs a GPS module (KK has none) and a battery-voltage sensor.
6. Later: USB mic + whisper.cpp, ESP32 sensor board, encoders, autonomy (ROS 2 then).
- Merge branch `claude/practical-wozniak-pm2xy4` into `main` when KK asks (PR not opened yet).

**Working style KK asked for:** give every new or changed file as a PuTTY paste block (`cat > path <<'BRIGHTLY_EOF' ... BRIGHTLY_EOF`) aimed at the **main files in `~`**, keep `.bak` backups, and keep messages short and practical. Don't assume any model name is still available; check live.

## Answers from KK (2026-11-28)
1. Actual wiring: ENA 5, IN1 6, IN2 7, IN3 8, IN4 9, ENB 10 (sketch updated to match; first guess was wrong, F and R failed).
2. No GPS module. Motor battery: 12 V Zebronics lead-acid.
3. Handover confirmed (future work). Extra rule: the robot goes to the GPS site on its own **only if** the operator disconnects and explicitly tells it to "get it done" out of signal range.
4. The Uno is wired to the L298N now. A Mega can be wired later if more pins are needed.

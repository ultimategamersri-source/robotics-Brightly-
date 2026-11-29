# Brightly rover: handoff for the next session

Paste this note into a new chat so it knows where things stand. Updated 2026-11-29 (session 4).
Accuracy matters: say what was tested on the real robot and what only with fakes.

## The goal
A service and rescue robot that acts like C-3PO (polite, talks, guides people) and R2-D2 (helps in
emergencies). Modes:
1. **Institutional:** the chatbot on the school sites https://schooltesting3.netlify.app/ and
   https://modern-web-management.netlify.app/ (password `aaaa`). Not built into the robot yet.
2. **Standby** (in the robot now): talks to visitors, answers questions, guides people to rooms.
3. **Crisis** (in the robot now): rescue operations; calm personality, looks for people, works
   offline. An operator portal shows camera + telemetry and can drive. Agreed handover (future):
   a human drives until there's signal and the GPS location is shared; the robot only goes to the
   GPS site on its own if the operator disconnects AND tells it "get it done" out of signal range.

## Hardware (KK)
Raspberry Pi 4B (user `pixel`, host MrSanDisk, IP was 192.168.68.109, PuTTY), Pi camera (rpicam),
Coral USB TPU, speaker (ALSA card 2), Arduino Uno on USB serial (`/dev/ttyACM0`, sometimes ACM1),
L298N, 4x4 chassis, 12 V Zebronics lead-acid for the motors. Tablet (Samsung) used as the robot's
ears. **3x HC-SR04 ultrasonic sensors (new, session 4)**. **No GPS module yet**, no wheel encoders,
no battery-voltage sensor.
**Pi power: KK uses a Samsung Galaxy Tab A9 charger (~5 V 2 A)** -> under-voltage
(`throttled=0x50000`), USB drop-outs and sudden shutdowns. Needs the official 5.1 V 3 A supply.
Friend Sriram's parts (not available now): ESP32-S3, INMP441 mic, MAX98357A, DHT22, MQ-135,
MPU6050, HC-SR04. See docs/VOICE_INTEGRATION.md for where each would go.

**Motor wiring (real):** ENA 5, IN1 6, IN2 7, IN3 8, IN4 9, ENB 10. Sketch v2 was flashed and all
four directions work (tested by KK). **Sketch v3** (session 4, NOT yet flashed) adds the 3 ultrasonic
sensors: FRONT TRIG D2 / ECHO D3, LEFT TRIG D4 / ECHO D11, RIGHT TRIG D12 / ECHO D13 (5V/GND),
stops forward driving under 25 cm (front) / 15 cm (corners), streams `D f l r` every 0.25 s.
Full pin maps and every future part: docs/PARTS_GUIDE.md. Test list: docs/TEST_SHEET.md.

## How the Pi is set up
* Programs live in `~` (KK's choice): `rover_brain.py` (v7), `brightly_*.py`, `vision_worker.py`,
  `rover_controller.py`, web page in `~/brightly_static/`. Data: `~/brightly_data/` (settings,
  prompts, memory, map, calibration), logs: `~/brightly_logs/<day>.jsonl`.
* AI key-swap package: `~/robotics-Brightly-/software/llm` (folder is NOT a git checkout).
* Keys + models are exported in `~/.bashrc`: GEMINI/NVIDIA keys, `GEMINI_MODEL` = Gemini 3.5 Flash
  Lite (exact id typed by KK), `NVIDIA_MODEL=minimaxai/minimax-m3.1-flash`,
  `GEMINI_THINKING_LEVEL=low`, `LLM_TIMEOUT_S=10`, `BRIGHTLY_VOICE=~/piper/piper/en_US-ryan-medium.onnx`,
  `PORTAL_PASSWORD`. (3.5-flash / 3.8-flash gave 503 "high demand".)
* `~/start_rover.sh` starts llama-server (Qwen 0.5B) then `$BRAIN --vision --portal`
  (it keeps the program name in a variable `BRAIN=rover_brain.py`).
* **Install/update = one block** (tools/pi/install.sh, backs up to `~/brightly_backup/<time>/`):
  `cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/<commit> | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh`
  The old `tools/pi/patch_*.py` scripts are superseded (the repo's rover_brain.py already has them).
* KK wants copy-paste blocks for PuTTY, short practical messages, `.bak` backups.

## What exists (and how it was tested)
| Part | File | Tested |
|---|---|---|
| Motor sketch v2 (watchdog 0.8 s, `?` pins, `T` wheel test) | firmware/rover_motor | real robot |
| Manual driver with USB-drop reconnect | rover_controller.py | real robot |
| Brain v7: quick commands, cloud LLM (Gemini->NVIDIA) -> local llama | rover_brain.py | real robot (v6 parts), v7 with fakes |
| Power on/off, standby/crisis modes, per-mode editable personality | brightly_state.py + brain | fakes + browser |
| Memory (portal + "remember that / forget / what do you remember") | brightly_state.py | fakes + browser |
| Map, dead reckoning from motor commands, A* guiding, "take me to X", "where is X", [GO:x] tag from the AI | brightly_nav.py | simulation (arrives within 1 cm in the model); NOT on the real floor |
| GPS reader (NMEA on /dev/serial0), "driving but not moving" flag, demo mode when unplugged | brightly_gps.py | fake GPS over a pty |
| Crisis person scan (Coral every 15 s, speaks, portal alert) | brain | not tested (needs Coral + camera) |
| Portal v2: Control, Map & guide (2D editor + 3D three.js), Brain, Memory, Logs, power, modes | brightly_portal.py + brightly_static/ | Playwright with fakes |
| Tablet ears page `/ears` (hands-free, wake word "Rover"/"Brightly") | brightly_static/ears.html | fake mic in Chromium |
| Logs (everything heard/said/saw/did/AI/net/errors, catch-up after reconnect) | brightly_log.py | fakes |
| Internet watch: offline -> local model at once, red banner | brightly_net.py | fakes |
| Voice: Piper kept loaded (background), first-comma split, optional eSpeak instant voice | brain | fake Piper only. KK reported "voice upgrade ain't working" on session 2's patch; cause unknown -> `python3 ~/brightly_voice_test.py` measures it |
| Vision reasons ("Coral not available", ...) | vision_worker.py | not yet re-tested with the Coral plugged in |
| **Session 4:** sketch v3 obstacle guard + distance stream | firmware/rover_motor | g++ simulation with fake echoes |
| Arduino link with reader thread (replies, distances, OBSTACLE/BLOCKED, reconnect to the same port) | rover_brain.py `SerialLink` | fake Arduino on a pty |
| Guiding waits at obstacles ("Excuse me"), gives up after 20 s | brightly_nav.py | simulation + fake Arduino |
| Drive pad: tap = 0.65 s step, hold = continuous (KK's "drive button not working" was most likely taps) | app.js | Playwright + fake Arduino |
| Voice: thinking beep, first chunk up to the first comma, Piper voice picker, eSpeak option | brain + Settings | fakes only |
| Short-term memory (session) auto-clears after 5 min quiet / mode change; long-term pinned facts; "used in last answer"; 8 example facts (switched off) | brain + brightly_state | fakes + browser |
| Crisis person scan needs 2 sightings in a row; person threshold 0.62; camera settles 1.5 s before looking; rpicam-still no longer --immediate | brain, vision_worker, portal | fakes (KK saw a red board reported as a person) |
| Portal v3: Home tiles + pages (Drive, Talk, Map, Teach, Personality, Health, Logs, Settings, Checks & help), Mic check, test checklist saved on the robot, guides viewer | brightly_static/ | Playwright, desktop + phone |
| Robot's own mic (USB / ESP32) switchable in Settings | brain + brightly_ears | not on hardware |

## Tablet microphone (session 4: KK set the flag and it still didn't work; cause unknown)
Likely causes to check with Talk → 🎤 Mic check on the tablet: the flag value must be exactly
`http://192.168.68.109:8000` (with the port, no trailing slash), Relaunch pressed, Chrome (not
Samsung Internet), and the site's microphone permission not blocked. The :8443 https server is now
off by default (it showed a blank page).

Browsers allow the mic only on "secure" pages. The self-signed https on :8443 showed a security
screen on the tablet, so the chosen fix is Chrome's flag
`chrome://flags/#unsafely-treat-insecure-origin-as-secure` = `http://<pi-ip>:8000` (Enabled,
Relaunch). The ears page shows these steps. If the Pi's IP changes, update the flag (or reserve
the IP in the router).

## Known limits (be honest about these)
* Position on the map is dead reckoning from commands: drifts; calibrate (Map tab) and correct by
  dragging. No obstacle sensor: someone must watch the robot while guiding.
* GPS doesn't work indoors; the stuck check only runs with a good fix (>= 5 sats, HDOP <= 3) and
  judges >= 4 m of commanded driving per 20 s.
* The Pi's weak charger can still shut it down; logs are fsynced every second.

## Next steps
1. KK: install (one block in the README), flash sketch v3, wire the 3 ultrasonic sensors
   (docs/PARTS_GUIDE.md part 1), then go through Checks & help (44 tests) and report fails.
2. Voice speed: KK says it is still slow. Get the numbers (`python3 ~/brightly_voice_test.py`, Logs
   "[voice] first sound after" and "[timing] AI answered in"), try the ryan-low voice and the
   instant eSpeak voice, fix the power supply (throttling slows Piper).
3. Tablet mic: run the Mic check on the tablet and report what it says.
4. Coral + crisis scan re-test (false person on a red board should be gone).
5. Battery voltage divider → A0 → portal; HC-SR04 on the real floor; calibrate and try guiding.
6. Later: USB mic (Settings), GPS module, institutional chat API, internet access + handover.

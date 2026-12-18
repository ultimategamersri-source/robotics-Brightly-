# Brightly rover: full handoff for the next session

Updated 2026-12-18, **session 16** (§7m): the head obeys ("look at the front", from voice or chat, in any words: the
AI's action tags), photos and watch reports in the chat, Alive looks around only when it sees no face and looks for a
voice it can't see, the USB mic ignores keyboard taps (only real voices), and the head learns its own turning numbers
(head notes). Session 15: wiring cards, and the school chatbot is asked when the AI says "I don't know" to a school fact (§10). Sessions 13 + 14 are merged (PR #14); sessions 15 + 16 are on branch `claude/amazing-hamilton-bs3a8j`. Before that: **session 14** (§7l: hearing: the language comes from the voice (German!), online hearing no
longer silently skipped, whisper races it after 2 s, the USB mic turns itself down when it clips, a lone "Rover" →
"Yes?", Hindi / Tamil no longer dropped as noise, the tablet + robot mic answer a sentence once; new
`python3 ~/brightly_ears.py test`). Session 13 (§7k: the head turning to people: no overshoot, no 10 s wander) is on the
same branch. Session 12 (§7j: USB mic finds itself + automatic
loudness, the school chatbot only when Brightly doesn't know + no emojis spoken, 15 s face watching + only real faces,
"track faces or balls", "report me if you see a blue thing" until "stop reporting", "take a photo" → the new **Gallery**
tab, sketch v4.4 DHT11 or DHT22, a parts guide for KK's new parts) is in `main` (PR #13, merged 2026-12-17); session
11b too (PR #12). Sessions 13 + 14 are on branch `claude/amazing-hamilton-bs3a8j` (restarted from `main`), not merged
yet: see §9 step 0.

Before that: session 11b (after PR #10: watching people, no repeat hello, steady head aim, object
boxes, Tanglish, online hearing, Camera check, sketch v4.3 quicker + filtered obstacle sensors with a raw test; all on
branch `claude/install-main-1796918624`, NOT merged yet, see §9 step 0).
Before that, session 11 (Alive steady for photos + face contact while talking, separate customer / operator
conversations, the school chatbot service, many languages, a real crisis plan, social sense, sketch v4.2 sensors + Data
tab, Checks & help tab removed). This file is the single source of truth for continuing the
project in a fresh chat. It covers every part of the project; read all of it before changing code.
Be honest in every message to KK: say what was tested **on the real robot** and what only **with fakes**.

---

## 0. Start of the next session (copy this prompt into the new chat)

> Continue the Brightly robot project (repo `ultimategamersri-source/robotics-Brightly-`).
> `main` has sessions 11 to 14 (PRs #10, #12, #13, #14); sessions 15 + 16 are on branch
> `claude/amazing-hamilton-bs3a8j` (not merged yet: start from that branch unless it was merged). First read
> `docs/HANDOFF.md` completely (sections 7l and 7m are the newest work), then `docs/PARTS_GUIDE.md`, `docs/HOW_IT_WORKS.md`, `docs/TEST_SHEET.md`,
> `docs/STARTUP_PROCEDURE.md` and `tools/dev/README.md`. Start the fake robot with
> `tools/dev/run_fake_robot.sh` to test changes. Develop on the branch your session is given. Then do the "Next session: to-do list" in section 9,
> in order. Keep messages short and practical; give me copy-paste blocks for PuTTY.

---

## 1. Working rules (KK's preferences and the project's rules)

* **Who:** KK (owner, beginner-friendly explanations, uses PuTTY on Windows to reach the Pi).
  Friend Sriram has extra parts (see §3). Use they/them for anyone whose pronouns aren't known.
* **Style:** short practical messages; **copy-paste blocks** for PuTTY; one block per step;
  make `.bak` backups / the installer makes backups; beginner-friendly wording in the UI.
* **Check model names live** (APIs), never assume a model exists.
* **Secrets:** never commit keys. `software/llm/.env` is git-ignored. On the Pi the keys are
  exported in `~/.bashrc` (GEMINI / NVIDIA keys). Never put KK's email or personal data in
  requests to outside services.
* **Arduino port:** KK said *"no dont add this there .. i am sure the uno is detected 100% correct"*.
  Do **not** add port auto-detection to `rover_brain.py` (its `SerialLink` only reconnects to the
  same `SERIAL_PORT`, `/dev/ttyACM0`). (The standalone `brightly_portal.py` main() has its own
  fallback scan; that's older code and only used when the portal runs without the brain.)
* **Git:** session 11 worked on `claude/nice-goodall-h5xhx7` (started from `main` after PR ultimategamersri-source/robotics-Brightly-#8 = session 10);
  merged into `main` as PR ultimategamersri-source/robotics-Brightly-#10 on 2026-12-10. The install block (README, STARTUP_PROCEDURE §2, §4 here) uses
  `main`. Next session: start from `main`.
  Session 10 worked on `claude/youthful-hopper-9ifnry` (merged as #8). PR ultimategamersri-source/robotics-Brightly-#7 (branch `claude/friendly-ride-uxm4pa` → main) held all of session 9 and is merged. Session 9 worked on `claude/friendly-ride-uxm4pa` (started from `claude/gallant-knuth-l20x3a` = sessions 6–8; sessions 4–5: `claude/practical-wozniak-pm2xy4`).
  PRs #4, #5 merged into `main`; #6 (startup procedure) open at the end of session 8, plus the session-8
  handover commit on the branch. A new session: start from `main` (after merging the open PR) or from
  `claude/friendly-ride-uxm4pa`, whichever is newer; develop on the branch your session is given.
  When a PR is merged, merge `main` into the branch (no rebase) and open a new PR for newer work.
  The install block (§4) uses the branch name: change it in §4, README and STARTUP_PROCEDURE if the
  branch changes. Develop on
  the branch your own session is given, starting from the newest of these. No pull request unless
  KK asks. Commit messages end with the attribution lines your session's system gives, e.g.:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_013Hw1MGzrnf3od75C7FzFU3
  ```
  (a new session should use the attribution lines its own system gives). No model identifiers in
  commits, code comments or docs.
* **Handover rule (agreed, not built yet):** in crisis a human drives until there's signal and the
  GPS location is shared; the robot goes to the GPS site on its own **only** if the operator
  disconnects **and** explicitly tells it "get it done" out of signal range.
* **Don't recreate existing games/brands:** the personality is "in the style of a protocol droid
  like C-3PO" (polite, formal, a bit fussy). Don't copy film lines, names or art beyond that.

---

## 2. The goal

A service and rescue robot that acts like C-3PO (polite, talks, guides people, recognises people)
and R2-D2 (helps in emergencies). Modes:
1. **Institutional** (future): the chatbot of the school sites https://schooltesting3.netlify.app/
   and https://modern-web-management.netlify.app/ (password `aaaa`). Not built into the robot.
2. **Standby** (built): talks to visitors, answers questions, guides people to rooms, greets
   people it knows by name.
3. **Crisis** (built): rescue operations; calm personality, looks for people, works offline,
   operator portal with camera/telemetry/driving.
Plus **power ON/OFF** (off = stops, quiet, ignores everything except "wake up").

---

## 3. Hardware (KK)

* **Raspberry Pi 4B**: user `pixel`, hostname `MrSanDisk`, IP was `192.168.68.109`, reached with
  PuTTY. Raspberry Pi OS (Bookworm, Python 3). Pi camera (rpicam-*). **Coral USB TPU** (not
  always plugged in). Speaker on ALSA card 2.
* **Pi power problem:** KK powers the Pi with a **Samsung Galaxy Tab A9 charger (~5 V 2 A)** →
  under-voltage (`vcgencmd get_throttled` = `0x50000`), USB drop-outs, sudden shutdowns, slower
  Piper. Needs the official 5.1 V 3 A supply. `tools/pi/powerlog.sh` logs it.
* **Arduino: moving from the Uno to a Mega 2560** (KK, 2026-12-01: "all in Arduino Mega, no ESP32").
  Same pin numbers for everything, sketch v3.3 (says `uno` / `mega`). **KK's Mega is a CH340 clone on
  `/dev/ttyUSB0`**: `export ROVER_SERIAL=/dev/ttyUSB0` is in KK's `~/.bashrc` and **works** (KK, 2026-12-01).
  Explicit setting, still no auto-detect. 9600 baud. Mega pin plan for new parts: PARTS_GUIDE "Arduino Mega 2560" table.
  **L298N** motor driver, 4x4 chassis, **12 V Zebronics lead-acid** battery for the motors
  (KK's motors failed when it was down to 9 V; charged to 12.5 V they work).
* **Motor pins (real wiring, KK confirmed):** ENA 5, IN1 6, IN2 7, IN3 8, IN4 9, ENB 10.
  All four directions worked with sketch v2 (session 3).
* **3x HC-SR04 ultrasonic** (working since 2026-11-30). **KK re-wired them (session 9) for tidier wiring:**
  FRONT (middle) TRIG **D3** / ECHO **D4**, LEFT TRIG **D22** / ECHO **D23**, RIGHT TRIG **D11** / ECHO **D12**,
  VCC 5 V, GND. Sketch **v4.0** has these pins (Mega only).
* **Camera servos: 2x Tower Pro SG90 180°** (KK, session 9: "both are SG90, so 180"; there is NO 360° one).
  Since session 9 on the **Mega**: lower (pan) signal **D30**, upper (tilt, camera) signal **D31**, power from their
  **own 5–6 V supply** (buck converter / 4xAA), its minus to a Mega GND. KK's rules (built in, enforced by the
  Arduino): pan **±90° around the front** (centre = where the camera faced when the horn was fitted), tilt **only
  up from the mark** (the lowest point; lower rips the camera cable), at most 90°. A person beyond ±90°: the body
  turns. Set-up wizard in Settings → Camera servos. Not wired/tested on the real robot yet.
  **Order:** the lower servo (pan) at the bottom, the upper servo (tilt) on top of it, the camera on the upper one.
* **OLED face (session 9): works on the Pi** (KK first had SDA/SCL on the Arduino; moved to the Pi's pins 3/5).
  128×64 I2C SSD1306 (or SH1106): VCC pin 17 (3.3 V), GND pin 9, SDA pin 3 (GPIO2), SCL pin 5 (GPIO3).
* **Tablet** (Samsung, Chrome) on the robot = the robot's ears (page `/ears`).
* **Not present yet:** GPS module (planned on UART GPIO14/15), a microphone on the Pi.
* **New sensors coming (KK, session 11):** rear HC-SR04, DHT22, MQ-135, MPU6050, battery divider, wheel encoders.
  Sketch **v4.2** reads all of them (pins: PARTS_GUIDE pin map + "Where to fit the new sensors"); console → **Data**.
* **School chatbot (KK's other repo `ultimategamersri-source/msss-testing`, folder `Brightly/`):** a FastAPI service
  on Cloud Run, `https://msss-backend-961983851669.asia-south1.run.app` (`POST /ask {question, session_id}` →
  `{answer, session_id}`, `GET /health`, `POST /session/end`). **KK: never change that repo** ("just find and paste the
  URL, everything is fine already"). It has its own dashboard / on-off. Its folder holds a credential file
  (`sheets-test/…key.json`): never read, copy or print it.
* **No ESP32** (KK's decision, session 9): robot mic = USB mic; sensors go on the Mega.
* **Friend Sriram's parts** (not available now): ESP32-S3 (not used), INMP441 mic, MAX98357A amp, DHT22,
  MQ-135, MPU6050, HC-SR04. Where each would go: docs/VOICE_INTEGRATION.md and docs/PARTS_GUIDE.md.

---

## 4. How the Pi is set up

* Programs live in the home folder `~` (KK's choice): `rover_brain.py`, `brightly_*.py`,
  `faces_worker.py`, `vision_worker.py`, `rover_controller.py`; the web page in `~/brightly_static/`.
* Data: `~/brightly_data/` (settings.json, memory, map, calibration, checks.json, **people.json +
  people/<id>.jpg**, **scans/<time>/**). Logs: `~/brightly_logs/<day>.jsonl`. Face models:
  `~/brightly_models/`. Backups from the installer: `~/brightly_backup/<time>/`.
* AI key-swap package: `~/robotics-Brightly-/software/llm` (that folder is **not** a git checkout;
  it holds copies, docs, firmware, tools).
* `~/.bashrc` exports: GEMINI/NVIDIA keys, `GEMINI_MODEL` = Gemini 3.5 Flash Lite (exact id typed
  by KK), `NVIDIA_MODEL=minimaxai/minimax-m3.1-flash`, `GEMINI_THINKING_LEVEL=low`,
  `LLM_TIMEOUT_S=10`, `BRIGHTLY_VOICE=~/piper/piper/en_US-ryan-medium.onnx`, `PORTAL_PASSWORD`.
  (Gemini 3.5-flash / 3.8-flash gave 503 "high demand" → KK chose Flash Lite.)
* Local LLM: llama-server with Qwen 0.5B on `127.0.0.1:8080` (offline brain).
* Piper TTS: `~/piper/piper/piper`, voices `~/piper/piper/*.onnx` (+ `.onnx.json`). Default code
  voice is `en_US-ryan-high.onnx` unless `BRIGHTLY_VOICE` or the portal's voice setting says
  otherwise. eSpeak-ng = instant robot voice (`sudo apt install -y espeak-ng`).
* whisper.cpp in `~/whisper.cpp` (tiny.en / base.en) for speech-to-text (portal mic, tablet ears).
* Coral python env: `~/Coral/bin/python3` (pycoral, PIL, numpy, OpenCV). Vision worker and the
  face worker run there.
* `~/start_rover.sh` starts llama-server then `$BRAIN --vision --portal` (program name kept in
  `BRAIN=rover_brain.py`). It must contain `--portal` for the web console.
* **Portal:** `http://192.168.68.109:8000` (Basic auth, any user name, `PORTAL_PASSWORD`).
  HTTPS :8443 is **off** by default (`PORTAL_HTTPS_PORT` to enable). Tablet mic uses the Chrome flag
  `chrome://flags/#unsafely-treat-insecure-origin-as-secure` = `http://192.168.68.109:8000`.
* **Install / update = one block** (tools/pi/install.sh; backs up first; never touches data):
  ```
  cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/main | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh
  ```
  Then restart: `~/start_rover.sh`. The old `tools/pi/patch_*.py` scripts are superseded.

---

## 5. Architecture

One process does everything: `rover_brain.py --portal` runs the brain and starts the portal
(`brightly_portal.start_embedded`) in the same process, so they share singletons:
`brightly_state.get_state()` (power, mode, settings, personalities, memory, alerts),
`brightly_nav.get_nav()` (map, dead reckoning, A* guiding), `brightly_gps.start()`,
`brightly_people.get_service()` (faces), `brightly_scan.get_scanner()` (servo look-around),
`brightly_net` (internet watch), `brightly_log` (copies every printed line into the day's log).

**Brain flow** (`_run_instruction`, in order): emergency stop → power → modes → **people commands**
("remember my face, my name is…", "forget my face", "who am I?", "who do you know?") →
**look-around** ("look around", "scan the room", "what's around you") → memory commands →
navigation ("take me to…", "where is…") → quick commands (instant, cached voice) → LLM
(Gemini → NVIDIA → local llama; the reply may carry `[GO:place]` / `[CMD:…]` tags).
Session (short-term) memory: last turns, cleared after `session_timeout_s` quiet or a mode change.
Long-term memory: facts in brightly_state; pinned ones always in the prompt, others by relevance.

**Arduino link** (`SerialLink` in rover_brain): reader thread, keeps replies, parses `D f l r`
distance lines, OBSTACLE / BLOCKED messages, `SV pan tilt on` servo reports, reconnects to the same port
(`ROVER_SERIAL`, KK: /dev/ttyUSB0), sends `?` after opening; after every READY it re-sends the collision
distances (Z) and the servo set-up (Y). Sketch v4.0 commands: `F B L R S`, `1-9` speed, `K` keep-alive, `?`
status, `T` wheel test, `+`/`-` guard, `X` servos relax; with numbers ending in `;` (only digits , -; a letter
cancels a half command): `Z f,s,r` collision, `M l,r` wheel % (-100..100), `Y centre,limit,dir,mark,dir,range,
speed[,pan,tilt]` servo set-up, `P deg[,spd]` pan, `U deg[,spd]` tilt above the mark. Watchdog 0.8 s.

**Life engine** (session 9, `brightly_life.py`, started by `_start_life()` in rover_brain when the portal runs):
tick 10x/s, states off/idle/greet/offer/engaged/follow/return/crisis (+guiding/scan). Gets people from
`brightly_perception` (worker `perception_worker.py` in the Coral python: Coral SSD people + YuNet faces at 480
px + motion; tracks in ROOM directions = heading + pan + picture offset), moves the head via `brightly_scan.MegaRig`
(P/U through SerialLink.send_cmd), the wheels via `SerialLink.wheels` (M), goes back via `brightly_nav.go_pose`.
Hooks: `handle_instruction` → `_LIFE.on_speech` (customer speech = interest); `_run_instruction` → life voice
commands before memory/nav/quick commands; `execute_movement(by_person)` + portal `ON_MANUAL` (console arrows) →
`operator_took_over` (no moving by itself for 20 s; the AI's default `[CMD:NORMAL:S:0]` does NOT count); the old
`_people_loop` / `_crisis_scan_loop` step aside while the life engine runs; Coral photos for the scan / "what do
you see" go through the worker (`_detect_files`, `capture_and_detect`: the Coral is held by one process). OLED
status gets `mood` + `gaze`. Settings `life{...}` (Settings → Behaviour); `auto_move` OFF by default.

**Voice** (rover_brain): Piper kept loaded in the background (`_piper_start`, stderr to
`/dev/shm/brightly_piper.log`); first chunk up to the first comma; cached stock phrases;
`VOICE_STATUS` = mode `starting | loaded | per-reply | robot-fallback | broken`, voice, error,
fails, last_ok, first_sound_s. Fallbacks: kept-loaded → one Piper per reply (`_piper_oneshot`)
→ eSpeak. `_check_voice_file` (onnx > 1 MB, json with sample_rate), `_first_good_voice`,
`_clean_cache` (deletes empty clips), `voice_selftest()` (portal "Test the voice").
Thinking beep (`thinking_sound`). Volume via amixer.

**Portal HTTP API** (Basic auth; every POST needs header `X-Brightly: 1`):
* Pages: `/` (console), `/ears` (tablet), `/static/*`, `/stream.mjpg`, `/snapshot.jpg`,
  `/people/<id>.jpg` (face thumbnails), `/scans/<scan id>/<view0.jpg|floor.jpg>`.
* GET `/api/…`: `status`, `busy` (+ `?ears=1&state=…` = tablet heartbeat), `state`, `profile`,
  `prompt_preview?mode=`, `memory`, `session`, `voices`, `map`, `nav`, `gps`, `logs?day=&since=`,
  `checks`, `doc?name=X.md`, `people`, `scan` (`?id=` for one report).
* POST `/api/…`: `drive {dir,speed}`, `instruct {text,source}`, `say {text}`, `look`,
  `listen` (WAV body → text), `hear` (tablet WAV → text → answer), `state {any setting}`,
  `prompt {mode,text|reset}`, `memory {action:add|update|delete|examples|import}`,
  `session {action:clear}`, `map`, `nav {action:go|stop|pose|home|set_home|calibrate_run|calibrate_set}`,
  `checks {id,status,note}`, `voice_test`, `people {action:enroll(name,consent)|add_sample(id)|rename(id,name)|delete(id)|identify}`,
  `help {action:answer|done}` (supervisor call). GET also `conversations?day=`, `help`; status has `help`.
  Session 9: GET `life` (state, target, station, perception: people with boxes, fps), POST `life {action:
  set_station|go_back|stop|forget_recent}`; `scan {action:test, test: setup_middle|setup_show_right|setup_show_up|
  setup_flip_pan|setup_flip_tilt|setup_done|setup_cancel|centre_left|centre_right|mark_up|mark_down|level_up|
  level_down|look_left|look_right|look_up|look_level|front|wiggle|relax}`; status has `life` (summary).
  Session 10: GET `sensors` (light: distances, limits, last_stop, moving, late; the Drive radar polls it 4x/s), GET `heat`
  (temperature samples 1 h + summary + cpu_top), POST `llm {action:'test'}`; `hear` answers after speech-to-text with
  `answering`, the reply comes on GET `busy?ears=1` as `reply`; status has `oled`, `pi.cpu_top`, `pi.heat_1h`,
  `ears.last_stt`, `arduino.late_holds`, and `llm` entries with `state/detail/fails_in_row/down_since_t` (+ `local`).
  `instruct` takes `source` (`portal text|portal voice|portal test|tablet|ears`): the brain notes who said it;
  `say` is noted as the operator's exact words.
  `scan {action:run | test, test:wiggle|left|right|turn|front|level|down|up}`.

**Settings** (`~/brightly_data/settings.json`, all changed via POST /api/state, validated in
`brightly_state.update`): `power, mode, voice_engine (piper|espeak), voice_model, thinking_sound,
crisis_scan, crisis_scan_s, session_timeout_s, robot_mic (off|usb|esp32), robot_mic_device,
tablet_listen, tablet_answer_all, greet_people, greet_strangers, collision{front,side,range},
scan{driver 'mega'|'pi', pan '180'|'none', tilt '180'|'none', pan_center 90, pan_limit 90, pan_dir 1, tilt_mark 90,
tilt_range 90, tilt_dir 1, look_level 0, look_floor 0, servo_speed 180, calibrated false, body_turn true, ai true,
+ old pi-driver keys}, life{enabled, look_at_people, greet, auto_move false, interest_s 5, follow_cm 100,
max_speed 4, max_wander_m 5, look_behind, lively, chatty, hfov 62, vfov 48}`, plus `personas{standby,crisis}`.
`~/brightly_data/head.json` = where the head was last (start values for Y).

**Environment variables** used by the code: `BRIGHTLY_DATA, BRIGHTLY_LOG_DIR, BRIGHTLY_STATIC,
BRIGHTLY_FRAME, BRIGHTLY_MODELS, BRIGHTLY_VOICE, BRIGHTLY_ESPEAK_VOICE, FACES_PYTHON, FACE_MATCH,
PORTAL_PORT (8000), PORTAL_PASSWORD, PORTAL_HTTPS_PORT, PORTAL_SERIAL, PORTAL_CAMERA_CMD,
PORTAL_JPEG_QUALITY, GPS_PORT, GPS_BAUD, WHISPER_BIN, WHISPER_MODEL, EARS_PORT, EARS_USB_DEVICE,
EARS_WAKE, EARS_THRESHOLD, VISION_PERSON_MIN, NET_CHECK_HOSTS`, the LLM ones in
software/llm (`GEMINI_*`, `NVIDIA_*`, `LLM_TIMEOUT_S`), and for tests `GPIOZERO_PIN_FACTORY=mock`.

---

## 6. Every file (what it is, status)

| File | What | Tested |
|---|---|---|
| `rover_brain.py` (v7.3) | the brain (see §5) | v6 parts on the real robot; v7.x with fakes |
| `brightly_portal.py` | web server, camera (rpicam-vid only while watched, settles 25 frames), drive dead-man, APIs | fakes + Playwright |
| `brightly_static/index.html, app.js, app.css` | **console v5** (session 6): left page tabs, Dashboard, chat panel on the right, navy / night looks | Playwright with fakes: desktop 1366/1440, tablet 1024, phone 375 |
| `brightly_static/brightly-avatar.webp`, `brightly-icon.png` | KK's Brightly logo (round crop): chat picture, page tabs, favicon; **session 9: KK's new logo** (white robot with headset, blue/yellow rings) | – |
| `brightly_static/face.js` | animated SVG face (`createFace`), **session 9: redrawn as KK's new logo robot** (headset, visor, ^^ eyes, orbit ring, sparkles); only on the tablet ears page; `FACE_WORDS` is also used by the chat state line | Playwright screenshots |
| `brightly_oled.py` (session 9, driver rewritten session 10) | OLED face: 15 emotions; SSD1306/SH1106 driver writing `/dev/i2c-1` directly (one transfer per changed screen area, smbus only as fallback), one retry per transfer, set-up + full redraw every 10 s; `summary()` for Health; `demo`, `show <emotion>`, `sheet out.png`, `doctor [seconds]` (+ wire test); env `OLED`, `OLED_ADDR`, `OLED_BUS`, `OLED_FLIP` | session 10: simulated SSD1306/SH1106 chip decoding the bytes back to pixels, with 5 % injected I2C errors (0 wrong pictures); **KK's real OLED still drops out (old driver)** |
| `brightly_static/ears.html` | **tablet ears v2** (session 5): 24 h listening, face | Chromium fake mic |
| `brightly_static/map.js` | map page: 2D editor + 3D (three.js r160 in `vendor/`) | Playwright |
| `brightly_static/checks.json` | test checks used by `tools/make_test_sheet.py` (the Checks & help page was removed in session 11, KK) | – |
| `brightly_state.py` | power, modes, settings, personalities, memory, alerts, examples | unit + browser |
| `brightly_nav.py` | map, dead reckoning, A*, closed-loop moves, obstacle waits | simulation only |
| `brightly_gps.py` | NMEA reader, stuck flag, demo mode | fake GPS on a pty |
| `brightly_log.py` | logs every line, kinds heard/said/saw/did/llm/net/error/system; `[people]`, `[scan] done/saw` → saw | fakes |
| `brightly_net.py` | internet watch → local model when offline | fakes |
| `brightly_ears.py` | whisper.cpp transcribe (session 10: `whisper_args()` = `--audio-ctx` sized to the clip, min 512, + `--beam-size 1 --best-of 1 --no-fallback`, options detected from `--help`; `WHISPER_FAST=0` / `WHISPER_AUDIO_CTX=n` to change; `LAST_STT` timing), wake words, robot mic (USB / ESP32 UDP) | fakes; options checked on a real whisper.cpp build (exit 0, 3.4x faster on the test model); **real timing on the Pi not measured** |
| `brightly_talks.py` (session 7) | conversation notes (`~/brightly_data/conversations/<day>.jsonl`, 90 days), who = operator/visitor, `wants_supervisor()`; `python3 brightly_talks.py` prints today | fakes |
| `brightly_people.py` (new) | people store + face worker client, commands, C-3PO greetings | real photos (Lena) via the fake robot |
| `faces_worker.py` (new) | OpenCV YuNet 2023mar (needs OpenCV ≥ 4.8) + SFace; JSON lines; match ≥ 0.40 | real photos: same person 0.90–1.0, stranger 0.16 |
| `brightly_scan.py` | **MegaRig** (session 9: servos via the Mega, limits, set-up wizard, angle estimate) + old ServoRig (Pi GPIO) + look-around (±90 + body turn to see behind) | fake Mega + fake world |
| `brightly_life.py` (session 9) | the life engine (behaviour state machine, head/body control, crisis plan (s11), hold for photos (s11), liveliness, voice commands) | fake world: life_scenarios.py 53 checks (s11) |
| `brightly_perception.py` (session 9) | starts perception_worker, tracks people in room directions, distances, names in the background | fake world |
| `perception_worker.py` (session 9) | Coral people + YuNet faces (480 px) + motion, JSON lines; `detect` command for photo files; `--fake` | YuNet on photos; **Coral path NOT tested** (no Coral here) |
| `vision_worker.py` | Coral detection; `--image P`, new `--images P1 P2…` batch (one model load) | batch mode NOT tested with a Coral |
| `rover_controller.py` | manual keyboard driver | real robot |
| `brightly_watch.py` (session 12) | "report me if you see X" rules (`~/brightly_data/watch.json`, kept over restarts), `parse_command()` (watch / unwatch / list / track / untrack / photo), `match()` (people, faces, names, Coral objects, colours), the **Gallery** (`~/brightly_data/photos/` + `photos.json`, newest 500); `python3 brightly_watch.py` = parser self-test | fake robot: `tools/dev/session12.py` (35 checks) + `session12.js` (17) |
| `brightly_control.py` (session 16) | the head obeys: `parse_head()` quick head words (EN/DE/HI/TA: front, left, right, up, down, floor, still, free, nod, shake, degrees, "a little"); `ACTION_RULES` for the AI + `parse_tags()` / `strip_tags()` / `look_kind()` (LOOK, PHOTO, WATCH, UNWATCH, TRACK, UNTRACK, FOLLOW, STOPFOLLOW, STAY, SCAN, GOBACK) | `tools/dev/control_words.py` + session16.py (fake AI) |
| `brightly_learn.py` (session 16) | **head notes** (`HeadNotes`): measures the picture size in servo degrees from its own turns, the wait after a turn, overshoot, where people appear; `~/brightly_data/head_notes.json` | `tools/dev/head_learn.py` (simulation) + session16.py part 6 (fake world) |
| `brightly_chatbot.py` (session 11) | the school chatbot service as Brightly's answerer for customers' school questions; sessions per customer; robot/room questions and "no answer" replies stay with Brightly; status for the Dashboard card | fake chatbot (`tools/dev/fake_chatbot.py`); **the real service was not reachable from the cloud box (proxy)** |
| `brightly_lang.py` (session 11) | language of a message (script + Hinglish words), names, reply rule for the AI, Piper voice per language / eSpeak | unit + fake whisper `-l auto` |
| `brightly_social.py` (session 11) | social sense: date + special days, AI-made greetings (pool + personal), people it knows (`~/brightly_data/social.json`), room picture, heated-argument scoring + calm lines, side-talk [QUIET] rule, someone waiting | self-test + fake robot (no cloud AI there: fallback lines) |
| `brightly_sensors.py` (session 11) | sketch v4.2 E lines → values, battery %, tilt, wheel speed, history (15 min / 24 h), CSV per day (30 days), alerts | self-test + fake Arduino + session11.js |
| `firmware/rover_motor/rover_motor.ino` (**v4.4**, session 12: DHT11 or DHT22 on D26; v4.3 quicker sonars; **v4.2**, session 11: rear sonar guard D24/D25, DHT22 D26, MQ-135 A1, battery A0, MPU6050 D20/D21, encoders D18/D19, `E` line) | Mega only: motors, 3+1 sonars, guard, Z, **M**, camera servos **Y/P/U/X** with limits, W, the new sensors | v3.x on the real robot; v4.0: `tools/dev/firmware_test` (40 checks, g++ mock) only | v3.1 on the real Uno (sensors + upload work, KK 2026-12-01); v3.2 on KK's Mega (works); v3.3 g++ mock only (both boards) |
| `firmware/esp32_ears` | ESP32-S3 + INMP441 mic → UDP | not on hardware |
| `software/llm/brightly_llm/` | FailoverLLM (Gemini, NVIDIA), `vision()` + `GeminiProvider.see()`; session 10: per-provider state (ok / trouble / down + plain reason, `plain_reason()`), longer rests while failing (15→30→…→300 s, 404 = 10 min), `probe()`, `start_watch()` (failing provider skipped, re-checked in the background) | 22 unit tests pass |
| `tools/pi/install.sh` | installer (now also people/faces/scan files + get_face_models.sh) | earlier version tested from a tarball |
| `tools/pi/get_face_models.sh` (new) | downloads YuNet + SFace into ~/brightly_models, checks OpenCV version | URLs checked in session 5 |
| `tools/pi/voice_test.py` (→ `~/brightly_voice_test.py`) | **voice doctor** (session 7): Pi/memory/power, piper + libs + espeak-ng-data, every voice, one-shot + kept-loaded Piper, aplay, eSpeak, then RESULT with fixes | fake Piper only |
| `tools/pi/powerlog.sh` | power logger | – |
| `tools/dev/*` | **fake robot test rig** (see tools/dev/README.md); session 11: `fake_chatbot.py`, `session11.js` (33 console checks), `sensors.json`, `say_lang.txt`; `smoke.js` (all pages, chat, theme, phone drawers, scan, ears) and new `scenarios.js` (crisis colours, add a person, ears sync, power off, offline) | used in sessions 5–6 |
| `docs/PARTS_GUIDE.md` | where to plug every part; §10 camera servos, §10b face recognition (session 6) | – |
| `docs/TEST_SHEET.md` | printable **74** tests, generated by `tools/make_test_sheet.py` from checks.json | – |
| `docs/VOICE_INTEGRATION.md`, `docs/PLAN.md`, `README.md` | voice/mic options, plan, install + "what's new" | – |

---

## 7. What session 5 built (all uncommitted work is now pushed with this file)

KK's requests (messages 35–36) and what was done:
1. **"Natural voice not working, robotic works."** Rewrote the voice path (v7.2): checks the voice
   file, falls back to another good voice, cleans broken cache clips, kept-loaded → per-reply →
   eSpeak, `VOICE_STATUS`, Settings **Test the voice** button + status, Health card.
   **Found two likely causes:** (a) the portal silently **dropped most settings** (voice model,
   beep, robot mic, session timeout) because `_api_state_set` only passed 5 keys. Fixed: all keys go
   to `brightly_state.update` (which validates). (b) if the default `en_US-ryan-high.onnx` was
   missing, `voice_check()` switched speech **off entirely**. Fixed: picks another good voice, else
   the robot voice. **Not verified on the real Pi yet.**
2. **Drive and Talk merged** into one "Drive & talk" page (camera + talk box with Ask / Say exactly
   + conversation on the left; move pad, sensors, Arduino replies, mic check on the right).
   Old links `#talk` → `#drive`, `#personality` → `#teach/talks`.
3. **Teach with sub-tabs:** What it knows (memory) · How it talks (personality) · People (faces).
4. **Tablet ears 24 h:** `/ears` listens until Stop is pressed or the program stops; the on/off is
   kept on the robot (`tablet_listen`) so it survives reloads and can be switched from Settings;
   answers everything (`tablet_answer_all`, no "Rover" needed) or only wake-word sentences;
   pauses while the robot talks/thinks (+0.8 s echo guard); restarts the mic itself (watchdog,
   track ended, tab visible again); keeps the screen on; "tap anywhere" overlay if Chrome needs a
   tap to start audio; reports its state to the robot (`/api/busy?ears=1&state=`).
5. **Animated face + profile + live camera on Home:** face follows the robot (talking, thinking,
   tablet hearing/listening, off, offline; red in crisis); profile ("Hello, I am Brightly", about
   line from the personality, facts/people/places/heard today/uptime, status chips); live camera
   with LIVE badge, "Brightly sees: Raj" overlay, Pause button (remembered per browser).
   One camera stream at a time (home / drive / people), stopped when the tab is hidden.
6. **Professional look:** new top bar with page links + icons (drawn SVG, no downloads), cards,
   tiles, settings grid, consistent statuses. Logs badge no longer counts the first load.
7. **Person identification, C-3PO style:** faces_worker + brightly_people. Add people by voice
   ("Rover, remember my face, my name is Raj") or in Teach → People (consent box required).
   Greets known people by name (once per 10 min each), says hello to new faces in standby (every
   3 min max), crisis greeting is calm. "Who am I?", "Who do you know?", "Forget my face".
   Only a 96x96 face thumbnail + numbers are stored (people.json), never full photos.
   Default standby personality is now a polite protocol droid; the old one is an example.
8. **Servo look-around ("topography"):** `brightly_scan.py`. 360 servo turns in timed steps
   (8 photos per turn), tilt servo takes a floor photo, always turns back to the front (cable never
   winds up). Then on the Pi: Coral objects per direction (batch), known faces, distance sensors,
   a local summary + most open side; then the **vision AI** (Gemini via `CLOUD_LLM.vision`, all
   photos in one request) describes place, people, hazards, open direction and gives a `SAY:` line
   in protocol-droid style; the robot speaks it. Reports saved in `~/brightly_data/scans/` (last
   10). Look around page shows photos per direction, AI text, history. Settings → Camera servos:
   types, pins, turn seconds, speed, photos per turn, tilt angles, flip, AI on/off, test buttons
   (wiggle, nudge left/right = new front, turn once to calibrate, face front, tilt ahead/floor).
   CLI on the Pi: `python3 ~/brightly_scan.py wiggle|turn|left|right|front|down|level`.
   If gpiozero/servos are missing it still works with one photo straight ahead.
9. **Bug sweep so far:** settings-drop bug, voice-off bug, empty scan folder on failure, unused
   `_detect_file` removed, people loop skips during scans, logs badge, icon boxes.

**Tested in session 5 (fakes only, via tools/dev):** all 12 routes load with no JS errors; talk
works; servo test (mock pins) works; scan with 8 views + floor + fake vision AI + spoken line;
tablet ears page listens with Chromium's fake mic and the home face follows it; add Lena via API,
identify 100%, "who am I?" → "You are Lena, of course!", automatic greeting "recognised Lena";
AI client unit tests (16) pass. **Nothing of session 5 has run on the real Pi yet.**

## 7b. What session 6 built

KK's requests (session 6): do the §9 to-do list; use the Brightly logo (yellow robot with headset in a
starry ring) as the **chatbot's profile picture**; dashboard like two example pictures KK sent:
(1) a dark analytics dashboard with stat cards, a big central picture (there a map: here **the camera
as the big screen**) and an **AI chat panel on the right**; (2) a navy admin dashboard with **page tabs
on the left**, navy stat tiles with round + buttons, an area chart, "recent activity" list and a light
info strip. Only the layout ideas were used, no copying of those products.

1. **Console v5** (index.html / app.css / app.js rewritten around the same IDs and APIs):
   * Left: navy page tabs with the logo (Dashboard, Drive, Map & guide, Teach, Look around, Health,
     Logs, Settings, Checks & help), Tablet ears link, **Night look / Navy look** switch (saved per
     browser in `localStorage brightly.theme`). Crisis turns accents + tabs red in both looks.
   * Dashboard: 4 navy number tiles (people, talks today, facts, places; round buttons go to the
     page), **live camera as the big screen** (LIVE, fps, "Brightly sees: …", Pause), Robot status
     (8 checks + OK/check/problem bar), Activity today (heard / said / did & saw per hour from the
     logs; colour-blind-safe colours checked with a validator, hover tooltip, "Show the numbers"
     table), CPU temperature line (kept while the page is open) + load/RAM/Wi-Fi/uptime, Recent
     activity (plain words, motor lines left to Logs), People it knows (thumbnails), tip strip.
   * Right: **chat with Brightly** (logo as the picture; ring shows listening / hearing / thinking /
     talking, grey when off/offline), greeting, the short-term conversation (also what the tablet
     heard), typing dots, Ask / Say exactly, hold-to-talk mic, suggestions, ⟳ new conversation.
     Docked on screens ≥ 1280 px (✕ hides it, remembered); a slide-in drawer below that (round
     Brightly button bottom right); page tabs become a ☰ drawer below 1000 px. The talk box moved
     from Drive into this chat (Drive keeps camera, sensors, move pad, Arduino replies, mic check).
   * Grids follow the space really left (CSS container queries), so the chat never squeezes pages.
   * Map stage stays dark in both looks (map.js reads its colours from the stage).
2. **Docs:** parts guide §10 camera servos (wiring pins 32/33/34, own supply, calibration) and §10b
   face recognition; 15 new checks (59 total) + old wording fixed for v5; README "what's new".
3. **Fixes found by testing:** adding a person right after opening Teach → People failed with "the
   camera gave no picture" (camera still starting) → `brightly_people._frames(wait_s=5)` for
   enrolling; look-around floor photo could fail the same way → `brightly_scan._photo` retries 3×;
   portal serves `.webp` / `.jpg` static files.

**Tested in session 6 (fakes only):** smoke.js (12 routes, chat answer, theme switch, servo wiggle,
scan 8 views + floor + spoken line, ears page, phone 375 px: no sideways scroll, drawers open/close)
and scenarios.js (24 checks: crisis colours in both looks, add a person in the browser with the
consent tick, "who am I?" → name, dashboard card, forget; ears Stop ↔ Settings ↔ reload; power OFF on
chat + ears + banner + refused instruction; offline banner and back). Screenshots looked at for
desktop 1366/1440 (chat docked and closed), tablet 1024, phone 375, night look, crisis.
**Still nothing of sessions 5–6 has run on the real Pi.**

## 7c. What session 7 built

KK's feedback after session 6: "natural voice FAILED"; holding the mic button is annoying (tap to
start, tap to stop); touch driving doesn't work; put "speak exactly" on Drive instead of the "Talk to
Brightly" card; every conversation should be noted; the robot should understand using the context of
both the operator and the person talking, and act only when asked; a visitor saying "I want to see
the supervisor" should reach the operator; update the checks to test everything from fresh.

1. **Voice:** the fallback to eSpeak is no longer for good: `_voice_retry_loop` tries Piper again every
   2 min (`BRIGHTLY_VOICE_RETRY_S`); every failure gets a plain "What to do" (`_voice_hint`: out of
   memory, wrong Piper build, crash, permissions, missing .so / espeak-ng-data, too slow, broken
   voice file, aplay) shown in Settings → Voice and the Test result; Test the voice uses the loaded
   Piper when it runs (one model copy in memory). `tools/pi/voice_test.py` rewritten as a voice doctor.
   **Cause found (KK's doctor output):** `"aɪ" is not a single codepoint … Phonemes must be one
   codepoint (phoneme id map)`, exit -6: KK's voice `.onnx.json` files are newer than the Piper
   program (old C++ Piper rejects multi-letter phoneme keys). Fix: `_piper_args()` gives Piper
   `--config ~/piper/fixed_configs/<voice>.onnx.json`, a copy without those keys (old Piper never
   produces them); the original file is untouched. The doctor tests the same way. The fake rig now
   copies this situation (`fake_mode` = `codepoint` by default). **Not yet confirmed on the Pi.**
   KK's Pi showed `throttled=0x80000` = it got hot (soft temperature limit), not under-voltage
   (the doctor now decodes the bits).
2. **Mic tap/tap** (chat + Drive → Speak exactly), red Stop button, auto-stop after 20 s.
3. **Touch driving:** real touch events (`bindPress`: touch → touch events, mouse/pen → pointer events),
   vibration tick, **Tap to go** mode (default on touch screens: tap = go, tap again/STOP = stop,
   auto-stop 15 s, keep-alive every 200 ms) or **Hold**. It worked in Chrome touch emulation before
   too, so the old failure on KK's device is not reproduced, only made more robust.
4. **Drive → Speak exactly** card (type / mic / phrase chips), replacing the "Talk to Brightly" card.
5. **Conversations:** the portal now passes the source to the brain (it used to pass only "portal",
   even for the tablet). Each turn has `who` (operator = console/Pi keyboard, visitor = tablet/robot
   mic) and is noted on disk; operator "say exactly" lines are turns too (`kind: say`). New
   Conversations page (day list, search, "asked for the supervisor" filter). The chat shows visitors
   on the left with a person icon.
6. **Context + act only when asked:** the AI gets the last 8 turns labelled [Visitor]/[Operator]
   (local model: 2) and CONTEXT_RULES (use the whole conversation; move/guide/look only when the
   latest message asks; operator first). `is_command()` / `sounds_like_story()`: keyword shortcuts,
   keyword fallbacks and "go to" intents only act on commands; an AI movement tag is ignored when the
   sentence is a story. Before this, "I saw a dog turn left" or "my friend came here yesterday" made
   the robot move (found while testing).
7. **Supervisor call:** `brightly_talks.wants_supervisor()` ("I want to see the supervisor", "can I
   talk to a real person", "call your manager", "I want to complain"; not "where is the manager's
   office"). The robot answers politely (crisis: "I have alerted my rescue operator…"); the console
   shows a pulsing banner, rings every 8 s, "!" on Conversations, tab title; **Answer** → robot says
   "My supervisor is listening now", chat switches to Say exactly; **Done** closes it.
8. **Checks rebuilt for a fresh run:** 74 checks in 13 groups (install → power → voice → chat →
   ears → driving → memory → people → camera → map → internet → GPS → power).

**Tested in session 7 (fakes only):** scenarios.js 56/56 (incl. supervisor flow, conversations page,
labelled prompt, mic tap/tap with Chromium's fake mic, Speak exactly, touch tap-to-go + hold on an
emulated touch phone, voice failure → "What to do" → comes back, stories don't move it, commands do),
smoke.js no script errors. Fake rig fixes: fake whisper model is now > 1 MB (speech-to-text really
runs), fake Piper can be broken at run time (`$W/fake_mode`), fake llama saves the last prompt.

**Session 7, later:** KK said the mic button / Drive card / supervisor call weren't changed. They
were in the installed version (the doctor output proved it was installed), so most likely the
browser showed a cached old console. Now: page files are sent with `Cache-Control: no-store`,
`app.js?v=5.3`, and a **"console v5.3 · session 7"** label at the bottom of the page tabs to check.
Added: tablet ears **🙋 Call a person** button (POST `/api/help {action:'call'}`; `/api/busy` has
`help`), "I need assistance / I need help / customer service" also call; answering banner has a
**🎤 Speak** button (tap/tap, robot says the operator's words). KK's servos: **Tower Pro SG90 (180°
tilt) + Tower Pro 360° micro servo (pan)**: 180° pulses now 0.5–2.4 ms. scenarios.js 61/61.

---

## 7d. What session 8 built (2026-11-30 / 12-01)

* **Obstacle sensors work on the real robot** (KK wired front D2/D3, left D4/D11, right D12/D13;
  sketch v3 on the Uno). KK asked for troubleshooting range: sketch **v3.1** `RANGE_CM = 10`
  (farther = clear; normal 400). Not yet uploaded by KK at the end of the session: uploading from
  the Pi failed with "not in sync / unable to open port" = the robot program held `/dev/ttyACM0`
  (fix: STARTUP_PROCEDURE §3 A3). It's an **Uno** (not a Nano). The "L" LED on D13 follows the right
  sensor's ECHO (normal).
* **Docs cleaned:** `docs/README.md` (index, which sketch on which board, all pins),
  `docs/STARTUP_PROCEDURE.md` (every command: start/stop, update, Arduino upload from Pi or PC with
  an error table, RANGE_CM, checks), PARTS_GUIDE = the one wiring source, PLAN marked as history,
  wrong HC-SR04 pins in VOICE_INTEGRATION fixed. Console Guides button for the startup procedure.
* **Supervisor handover fixed** (KK: "the robot answers what the supervisor should answer; operator
  and customer got mixed up"): while a call is open, visitor speech **does not go to the AI**
  (`_relay_to_operator`): before Answer the robot only says "I have passed that to my supervisor"
  (max every 30 s); after Answer it says nothing, the operator replies (Say exactly / 🎤 Speak); the
  console chat shows the visitor's words with a "for you" tag (`to_operator`). "stop" still works.
  Nobody answers for 3 min (`HELP_WAIT_S`) → the robot apologises and helps by itself. Only a
  **visitor** can call; the operator typing "I want to see the supervisor" gets a not-spoken hint.
  The tablet ears page has a **"Type as a visitor"** box (source `tablet`) for testing from one place.
* Servos: KK's are **Tower Pro SG90 (180° tilt) + Tower Pro 360° micro (pan)**: 180° pulses 0.5–2.4 ms.
* Tests: scenarios.js **66/66** (fakes), 76 checks in the test list.

## 7e. What session 9 built (2026-12-01)

KK's requests: servo pins and which servo is on top; new logo as the chatbot picture + the tablet
face animated from it; what the robot's listener (tablet / robot mic) hears = **customers**, tune the AI
for that; KK is adding an **OLED face**: emotions that look good.
* New logo: `brightly-avatar.webp` (256 px round) + `brightly-icon.png` (64 px) from KK's picture.
* `face.js` redrawn as that robot (same `createFace` API, same states). Console v5.4 · session 9 label,
  `app.js?v=5.4`, `face.js?v=9` on the ears page (cache).
* Customers: `CONTEXT_RULES` label [Customer] (was [Visitor]); `CUSTOMER_RULES` (front-desk rules) added
  in standby (short line for the local model); crisis unchanged. Internally `who` stays `'visitor'`
  (old conversation files keep working); UI words say "Customer". `'robot mic'` source added to
  `brightly_talks.SOURCE_WORDS`.
* `brightly_oled.py` + hook in `rover_brain` main (after the ears): status = power, mode, talking,
  thinking, online, help, tablet state, alerts (person → love 3.5 s, obstacle → surprised 2.5 s).
  Fake rig: `OLED=file:$W/oled.png`. Installer copies it. 5 new checks (81), PARTS_GUIDE §12.
* **KK confirmed on the real robot:** sketch v3.1 upload works, the natural voice works (the session-7 fix).
* KK goes **all Arduino Mega, no ESP32**: sketch v3.2 (board-aware READY/STATUS, same pins), `ROVER_SERIAL`
  env override in rover_brain (for CH340 clones), Mega upload commands in STARTUP_PROCEDURE §3, Mega pin map
  in PARTS_GUIDE (A0 battery, A1 MQ-135, D18/D19 encoders, D20/D21 I2C, D22 DHT22, D24/D25 rear sonar,
  D30/D31 servos later), ESP32 marked "not planned", check "mega" (82 checks).
* KK: the Mega works on `/dev/ttyUSB0` with ROVER_SERIAL. KK asked for the **collision distance in the
  console** (1 cm … 4 m): sketch **v3.3** `Z<front>,<side>,<range>;` (each 1–400, answers `OK limits …`,
  too-long input skipped, not read as speeds); setting `collision {front 25, side 15, range 400}` in
  brightly_state (validated 1–400); `SerialLink.set_collision/send_limits` sends it after every READY/STATUS
  (only to v3.3+, older sketches would read the digits as speeds); `limits` used by guiding follow it;
  status has `collision`, `limits_on_arduino`, `sets_limits`. Drive page card "Collision distance" (3 fields,
  quick choices 5 cm … 4 m, ✓ when the Arduino confirms); radar scale follows the range. Default is now
  normal (25/15/400) instead of the 10 cm troubleshooting range. Check "collision-set" (83 checks).
* Tests (fakes only): smoke.js `ERRORS: none`; scenarios.js `FAILED: none` (labels updated to Customer);
  OLED follows thinking → talking → idle during a chat; byte packing for SSD1306/SH1106 checked with a fake bus.

---

## 7f. What session 9 built later (Brightly comes alive)

KK's requests: new sonar pins (front 3/4, left 22/23, right 11/12) "for non-wire mess"; where to connect the servos;
upper (tilt) only 90° up and never below KK's point (cable!), lower (pan) 90° right/left with the current position
as the centre; see a human → "hi hello there", offer help ("do you require help"), follow them (KK's answer: follow
~5 s after the hello; no interest → go back to the initial area, look around, next person, same again); "stop
following"; face contact (camera follows humans, observing them while talking); crisis: look around, calm people,
"everything is going to be all right", the right steps; "more sense of living"; explain how it works (to learn).
KK's answers: both servos SG90 180°; the body turns when the person is out of the head's range; OLED is on the Pi;
Coral normally plugged in.
* Firmware v4.0, MegaRig + wizard, perception worker + tracks, life engine, nav M dead reckoning + go_pose +
  turn_by (+ fix: `_turn_to` ended at once for ~180° turns, so go-back drove AWAY; found by the fake world),
  OLED curious/sleepy/focused/caring + gaze (+ fix: reactions stopped after 20 alerts), portal frame-file race
  fixed (exposed by 10 Hz frame writes: "the camera gave no picture"), Settings → Camera servos (wizard) and
  Behaviour cards, Dashboard boxes + state tag, docs/HOW_IT_WORKS.md (learning guide), 93 checks.
* Tests (fakes only): firmware 40/40, life_scenarios 34/34 (twice in a row), scenarios.js FAILED none, smoke.js
  ERRORS none. **Nothing of this has run on the real robot.** The Coral person path is untested (no Coral here).

---

## 7g. What session 10 built (2026-12-02)

KK's messages: (1) heat: "73-76 °C is acceptable, throttling from 80, do the needful"; (2) "OLED is not fixed" (still
"[oled] … [Errno 5]"); (3) "change the operator suggestions to the tablet ears: only a visitor needs them"; (4) "hearing is
very slow, 7 s"; (5) "Health doesn't show that Gemini is down"; later (6) "collision data is very slow and makes driving
impossible even after the obstacle is gone" with a log: `collision distances: front 5 cm, corners 5 cm, range 1 cm` and many
`drive: no hold signal from the browser -> stopped`, Gemini 503 → NVIDIA (8.8 s), OLED Errno 5 dropouts (old driver).
* **Heat:** brightly_life `HEAT_WARM, HEAT_HOT, HEAT_COOL = 75, 79, 72` (warm = half the pictures + fewer head moves,
  hot = camera + watching off until < 72). Console: temperature amber from 75, red from 80 or when the Pi slows down
  (`hot_now` = throttled bit 0x8). Portal: `cpu_by_program()` (from /proc, friendly names, % of the whole Pi) and
  `HeatLog` (temperature every 15 s for 2 h, also with no page open) → `pi.cpu_top`, `pi.heat_1h`, GET `/api/heat`;
  Health cards "CPU temperature" (last hour max / minutes at 75+) and "What uses the processor"; Dashboard line = 1 hour.
  `vcgencmd get_throttled` cached 5 s. Fake rig: `$W/temp.txt` in millidegrees (`echo 77000 > …`).
* **Two copies:** the lock refusal now says where the other copy came from (`_who_started`: a .service / cron / its parent
  command, since when); at start `_stop_leftovers()` stops perception/faces/vision workers and orphaned rpicam-vid left by
  a crashed brain.
* **OLED:** see the file table. Dropout message has the Pi's state at that moment (temperature, power low, slowing down);
  Health card "OLED face" (dropouts, glitches fixed by the retry, last problem). `doctor` shows the I2C speed and runs a
  wire test (draws flat out, counts bad transfers; KK touches each wire while it runs). No python3-smbus needed any more.
* **Hearing:** whisper was running a 30 s window with 5-beam search for every 2 s sentence (the current whisper.cpp
  `--help` confirms `--beam-size [5]`): now `--audio-ctx` (≥512) + greedy + no fallback. `/api/hear` returns the words right
  after speech-to-text (`answering: true`, `heard_s`, `for_t`) and answers in a background thread (keeps `_hear_lock` until
  done; `/api/busy` has `thinking` incl. answering, and `reply` {for_t, text} for the tablet). Tablet end-of-speech 0.8 → 0.7 s.
  Health "Speech-to-text" shows the last clip's time (`ears.last_stt`). Expected on the Pi: ~1-1.5 s instead of ~4-5 s
  for whisper (not measured yet: test block in STARTUP_PROCEDURE §4).
* **Suggestions:** console chat chips = operator commands only ("Commands": look around, what do you see, stop, go back
  to your spot, …). Tablet `/ears` has "Tap to ask" chips (What can you do?, Take me to <first 3 map places>, washroom,
  who am I, remember my face…, fun fact), sent like the type box (source `tablet`).
* **AI health:** Health has one card per AI (Gemini / NVIDIA / Offline brain): Working / Problem / DOWN + reason + since
  when + "skipped: answers come from NVIDIA"; **Test the AI now** button (POST `/api/llm {action:'test'}`: tiny question to
  each + llama `/health`). The brain calls `start_watch()` + a first check 3 s after start (prints `AI check: gemini OK`);
  a failing Gemini is skipped (no 10 s waits) until the watcher sees it answer. Brain prints `[LLM: nvidia 1.2 s]`.
* **Driving (KK's log):** real bug: after the Arduino stopped by itself (OBSTACLE / BLOCKED / WATCHDOG) a held arrow only
  sent `K`, so it never moved again until released and pressed again. Now `Drive.command` re-sends the direction 0.5 s
  after a self-stop (`SerialLink.self_stop_t`) and at least every 1 s; BLOCKED printed at most every 5 s.
  `HOLD_TIMEOUT_S` 0.6 → 1.0 s (Wi-Fi hiccups), the "no hold signal" message says how late + count (once per 10 s),
  status `arduino.late_holds`. Fast GET `/api/sensors` polled 4x/s by the Drive page radar (was the 1 s full status).
  Collision range shorter than the stop distances is raised (range 1 cm = sensors switched off without saying so).
* Console v5.7 · session 10, `app.js?v=5.7`.
* **Tests (fakes only):** scenarios.js `FAILED: none` (with 17 new session-10 checks), smoke.js `ERRORS: none`, LLM unit
  tests 22/22, firmware 40/40, life_scenarios 40 checks (6 new heat checks pass every time). life_scenarios needs a
  photo laid out like Lena's (fake_world crops x 35-74 %, y 31-80 %); with the scikit-image astronaut photo fitted that
  way: old code 33, 34, 34 of 34; new code (40 checks) 33/34 + 34/34 back-to-back, then fresh runs 37, 40, 39, 40 of 40;
  every miss was greet / follow / "back within 0.5 m" timing in the closed-loop simulation (see §8).
  **Nothing of session 10 has run on the real robot.**

---

## 7h. Session 10, later: KK's real-robot results + the head

**KK's results on the real Pi (session 10):** `brightly_oled.py doctor 30`: I2C at 50 kHz (KK had set it), OLED at 0x3c,
**wire test 322 transfers, 0 glitches, 0 failures** (so the session-9 dropouts were most likely two brains / the old
driver; which test picture looked right is still unanswered). Whisper on KK's Pi, 11 s jfk sample: base.en **20.1 s → 6.5 s**
with the new options; **tiny.en 4.5 s** with every word right (user 9.5 s: part of it was loading). KK set
`WHISPER_MODEL=~/whisper.cpp/models/ggml-tiny.en.bin` in `~/.bashrc`. Note: `build/bin/main` on KK's Pi is a deprecated
stub (prints a warning, does nothing); the robot uses `whisper-cli` (found first). The doctor's bus scan used read_byte
(an OLED doesn't answer reads → "NONE"): now write_quick like i2cdetect.

**KK (servos):** "they move ~60° each side, not 90"; "the bot never uses the upper servo in most of Alive"; "face
tracking / keeping their face in the frame still needs work"; "changing the servo settings at the start is still a haze:
let me set the centre etc. easily in Settings"; "a bigger range must not be a threat to the camera"; "move a little
slower"; "look around recognises the same person twice".
* **Sketch v4.1** (`W<pan travel>,<tilt travel>;`, µs of pulse for 180°, 1000–3000, normal 1900; pulse = 1450 + (a − 90) ×
  travel / 180, clamped 400–2700 µs; the middle never moves). Identical pulses to v4.0 at 1900. firmware_test 50 checks.
  `SerialLink` notes `OK travel` / `ERR W`. **KK must upload v4.1** for Turn range (all else works with v4.0).
* Settings `scan.head_speed` (20–240, default 90: every head move is capped in `MegaRig.look`), `scan.pan_travel` /
  `tilt_travel` (60–150 %, sent as W before every Y; changing a travel rescales `pan_center` / `tilt_mark` so the front
  and the mark stay physically put). Saving any scan setting re-sends W + Y (`_on_state_change`).
* `MegaRig.test`: `jog_pan:<deg>`, `jog_tilt:<deg>`, `set_front`, `set_mark`, `set_level`, `full_left/right/up/down`,
  `done`. Every non-wizard button holds the head for 60 s (`hold_until`; `look(force=True)` and the look-around still move
  it; `done` releases). Status: `travel_ok`, `max_speed`, `held_s`.
* Console v5.8: Settings → Camera servos starts with **Head position** (pad, 1° steps, "This is the FRONT / STRAIGHT
  AHEAD / LOWEST point", tests, sliders); the wizard is folded away once calibrated; "Limits and options" keeps driver,
  servo types, floor photo, body turn, AI.
* Life: idle looks use the full pan limit (was 75 %) and the tilt far more (60 %: 15–40° above straight ahead, 30 %: 0–12°,
  10 %: below straight ahead); face framing `FACE_HIGH` 0.08 (face slightly above the picture's middle), `HEAD_GAIN` 0.6
  (was 0.7), dead band 2° both axes; nods ±6°.
* Look-around: `spread()` = as few photos as possible with no blind strip (±90°: −90/−30/30/90, was 5 at 45° steps =
  17° overlap each); behind the robot `behind_plan()` only the unseen part (±90°: 2 photos at ±28°; before, both sides
  were photographed twice). `merge_people()`: each face / body gets a room direction (photo direction + position across
  the photo × hfov); within 12° = one person; different names never merge. perception_worker's `detect` now returns every
  person with its x; `capture_and_detect` still returns (label, score) pairs. Report has `persons`; the vision AI gets
  "people, each counted once: N" and "never count the same person twice". `tools/dev/test_scan.py` (20 checks).
* Fake rig: fake Arduino v4.1 (W, `travel` in servos.json) and Y-while-on keeps the real angle like the sketch.
* After this: Full left / right now say when the servo has less room on one side (front not at the servo's middle
  angle 90°) and report a failed move (KK reported "Full right not working" without the error text; it works on the
  fake robot; ask KK for the exact ✗ line). KK asked for next steps: the roadmap is §9 (check on the real robot →
  heatsink/fan + official supply → floor tests follow/go back/guiding + Coral → battery divider A0, USB mic, rear
  sonar, encoders, GPS, MPU6050 → supervisor call to a phone, school chatbot, crisis test day). Offered: battery % code.
* **Tests (fakes only):** firmware 50/50, test_scan ALL OK, life_scenarios 46/46 (6 new head-card checks), scenarios.js
  `FAILED: none`, smoke.js `ERRORS: none`, LLM 22/22. **Not on the real robot yet** (needs the update + sketch v4.1).

---

## 7i. What session 11 built (2026-12-10)

KK's list (session start): (1) "Alive ruins the other functions: remember me, picture taking, Alive kicks in and disturbs
eye contact, photos…"; (2) multilingual; (3) use the school chatbot service (other repo) on the rover, with a Dashboard
on/off that keeps the address; (4) "the bot never follows (face tracking) while talking"; (5) operator and customer
conversation memory mixed ("what was the last thing I asked" gave the operator's question): separate tracks; (6) remove
the Checks & help tab; (7) crisis mode should do something useful: ask the operator how to proceed, no answer → look for
people, ask if they are OK, guide them to the entrance, leave those who say "no need, I already know" ("improve this
seriously"); (8) **never change the chatbot repo**; (9) real intelligence: context-aware greetings (the day), a real
picture of who is in the room, notice a heated argument and stop it, advice like a human (not "I am Brightly, do you need
help in a heated conversation"); (10) more ideas; (11) new sensors: where to fit them + a **Data** tab.

* **(1) Steady for photos:** `Life.hold(why, s)` / `release(name)` / `holding()`, `_tick_hold` (head eases onto the person,
  slow small corrections, no hello / glances / nods / driving, perception at 2 pictures/s). Used by "remember my face"
  (brain: hold 30 s, waits until it stopped talking, then the photos), the people photos in the console
  (`PeopleService.before_photos/after_photos`) and "what do you see". The learned person counts as greeted.
* **(4) Face contact while talking:** `Perception.result_n` + `Track.seen_n`: "still there" counts pictures, not seconds
  (a slow / hot Pi no longer drops the person); while a customer talks (`heard_t` < 45 s) the person in view is them →
  engaged + face contact, no "Hi, hello there!"; a face lost for a moment keeps the head on their last place; the talking
  nod is added on top of face contact (`_nod_start`, `NOD_DEG`) instead of fighting it.
* **(5) Tracks:** `history_for(who)`: customer = only their own lines (+ "[Operator] (made you say this…)" lines),
  operator = everything labelled; `new_customer(why)` at goodbye / they left / someone new (`Life.on_customer_end`), also
  starts a new chatbot session. `CUSTOMER_CONTEXT_RULES` in the customer's prompt.
* **(3) School chatbot:** `brightly_chatbot.py`, settings `chatbot{enabled, url, who: customers|everyone, timeout_s}`
  (URL = KK's service by default). Routing in `_run_instruct`: customers' questions that are not about the robot / room /
  moving / emergencies (`_ROBOT_TOPIC`) go to `/ask` with that customer's session id; slow (> 10 s), down, "disabled" or an
  "I'm not sure / no information" answer (`_NO_ANSWER`) → Brightly's own AI. Dashboard card "School chatbot": switch,
  address + Save, who, **Test it**, status (working / not answering / switched off in its own dashboard, last Q→A).
* **(2) Languages:** `brightly_lang.py` + ears: multilingual whisper model found by itself (`WHISPER_MODEL_MULTI`, else
  `~/whisper.cpp/models/ggml-base.bin`…), `-l auto` with the detected language + probability (`LAST_STT`); settings
  `language{hear: auto|en|code, reply: same|code, voices}`; the AI answers in the turn's language; speech: Piper voice for
  that language if present (suggested names in `PIPER_SUGGEST`, **not checked live: huggingface was blocked here**; the
  console's download block checks the URL with `curl -fsI` first), else eSpeak; stop words in Hindi / Tamil / Telugu /
  Kannada… Settings → Languages card (status, lists, help blocks).
* **(7) Crisis plan:** see HOW_IT_WORKS §7 "Crisis". `crisis{ask_operator, wait_s 45 (10-600), guide, exit_place}`;
  `CRISIS_DECISIONS` search / stay / manual; GET `/api/crisis`, POST `{action:'decide', decision}`; Dashboard Crisis card
  (question + countdown, people with their state, plan log) + choice buttons in the crisis banner on every page; Settings
  → Crisis plan card. Brain: `crisis_hear()` before the AI in crisis mode, `_exit_place()` (setting, else a map place
  called entrance / exit / gate / main door / reception / assembly), `_crisis_report()` → console alerts.
* **(9/10) Social sense:** `brightly_social.py` (HOW_IT_WORKS §7 "Social sense"); prompt gets `today_text()` (special
  days, fixed dates only: no lunar festivals like Diwali, they move every year), `room_text()`, `ADVICE_RULES`, the
  `[QUIET]` side-talk rule; ears/tablet lines without the wake word go to `overheard()` (loudness from whisper's clip,
  `loud_db`); step-in → calm line (AI-made, fallback lines) + operator alert; `offer_waiting()`; greetings pool via the
  cloud AI (`Life.greeting` hook). Settings → Smart behaviour (greetings, room, room photo every N min = **0 by default**,
  asks before enabling because photos go to the cloud, step in, side talk). Dashboard "The room now" card.
* **(11) Sensors:** sketch **v4.2** (firmware_test 72 checks: D with 4 distances, E line, rear guard for B / M / OBSTACLE,
  DHT22 good / negative / bad checksum / unplugged, analog present / floating, MPU6050 found / 45° / unplugged, bump,
  encoders, status list). `SerialLink` parses 4-5 numbers in D (rear) and `E` lines → `brightly_sensors`. GET
  `/api/data?range=600|3600|86400`. Console **Data** tab: 7 tiles (missing sensor = "not plugged in · where"), one
  chart per measure (small multiples, crosshair + tooltip, gaps where a sensor was unplugged), sensor list with pins,
  alerts, alarm levels, a numbers table; nav badge on a fresh alert. Fitting positions: PARTS_GUIDE.
* **(6)** Checks & help tab removed: old links `#help` → Settings → **Guides** (the docs viewer). `checks.json` stays for
  the printable test sheet.
* Other: the console shows "Raspberry Pi 4 + Arduino Mega"; installer copies the 4 new modules; console v5.9 · session 11.
* **Tests (fakes only):** firmware 72/72; life_scenarios 3 runs of 53 checks, 52 each time, a different miss each time:
  the old greeting-text check (now accepts the day-aware hello), "after stop following it does not drive" (the body was
  turning on the spot with stop + turn sent 10 times a second: fixed in `_tick_engaged`, the check now allows turning on
  the spot), and once "person at +20°: greet" (greeted later than the 15 s window: the known timing flakiness, §8); new crisis checks (ask operator, countdown, alert,
  "are you all right", decide stay, "no need I know the way" → left, timeout → search, "I'm hurt" → HURT alert) all pass;
  scenarios.js 81 checks `FAILED: none` (2 old checks rewritten: the customer's prompt must NOT show the operator's lines);
  session11.js 33/33; smoke.js `ERRORS: none`; test_scan ALL OK; LLM 22/22. Chatbot routing on the fake chatbot
  (library/fee → chatbot, "which direction are you looking?" → Brightly, Hindi → Brightly's AI, Hinglish "mujhe library
  ka time batao" → chatbot). **Nothing of session 11 has run on the real robot; the real chatbot URL and the Piper voice
  names could not be reached from the cloud box.**
* **Session 11, after the merge (branch `claude/install-main-1796918624`), from KK's real-robot complaints:**
  - Idle watching: the head stays on the person it sees for `WATCH_S` 60 s, one 8 s look around, back to them; when the
    camera loses them it keeps looking at their spot (small searching sways) for `WATCH_LOST_S` 30 s.
  - No second hello: one unnamed person in view within `SAME_PERSON_S` 180 s of a hello = the same person.
  - Face contact steers each servo only from a picture taken after that servo stopped (`HEAD_SETTLE_S` 0.25 s, at most
    1 s wait): KK saw the head jump a fixed ~30° and hunt.
  - Up/down: each track learns where its face sits in its body box (`Track.face_frac`) and uses it when the face is
    missed (the tilt no longer jumps when the face comes and goes); a body cut off at the top aims at the top edge.
  - Dashboard camera: thin green boxes + label for the other Coral objects (tv, chair, laptop…; `perception.status()
    ['objects']`). Needs the Coral. The COCO model has no "fan" class.
  - Fake robot: life_scenarios 55/55. Not tried on the real robot yet.
  - Tanglish (Tamil in English letters, e.g. "library enga irukku") is detected like Hinglish (`ta-en`): the AI answers
    the same way, the normal English voice speaks it. Tamil script → Tamil answer → eSpeak `ta` (no Piper Tamil voice known).
  - session11.js: run it at least 3 min after the fake robot starts (`GAS_WARMUP_S` 180), or the 3 gas checks fail.
  - Hearing (KK: whisper wrote "principal" as "pince i n palm"): `brightly_ears.CLOUD_HEAR` = `_cloud_hear` in the brain:
    each sentence goes to Gemini first (`FailoverLLM.hear()` / `GeminiProvider.hear()`, WAV inline, `HEAR_TIMEOUT_S` 6)
    when online and Settings → Languages → "Hear with the online AI" is on (`language.online_hear`, default on); whisper
    is the backup (offline / error; a hearing failure does not rest Gemini for chat). Whisper's English prompt now has
    school words. Health shows who heard it (`LAST_STT.model` = 'online AI' / the whisper file, `backup` = the error).
    Tested with fakes only (no Gemini call from the cloud box): the Gemini audio request shape is untested for real.
  - **Camera check** (KK: "a disconnect between the camera's left/right and the servos"): Settings → Camera servos →
    Head position → *Camera check*. `Scanner.camera_check()` turns the head ±8° then tilts 16°, measures how far the
    picture moved (`image_shift`: brightness profiles, pure Python + Pillow) and saves `life.hfov` / `life.vfov` (degrees
    of view in SERVO degrees, so servos that turn short are covered) and `life.mirror_x` / `mirror_y` (perception flips x / y
    before its angle maths). Fake world now draws a 360° room that moves with head + body; `FAKE_CAM_MIRROR=x|xy` makes a
    mirrored / upside-down fake camera: life_scenarios then passes after the check (normal 54-55, mirrored 55).
    Upside down (both reversed) = faces can't be detected at all, so the check sets `life.cam_rotate_180` and restarts
    rpicam-vid with `--rotation 180` (`Camera._cmd_now`); with a custom PORTAL_CAMERA_CMD it only warns. Not tried on the
    real Pi camera yet.
  - **Sketch v4.3** (KK: "the obstacle sensors are so slow"): front HC-SR04 every other turn (`US_ORDER` {0,1,0,2,0,3}, gap
    45 ms → front every 90 ms, was 160 ms; sides / rear every 270 ms), an echo pin already HIGH (no sensor / busy) is
    skipped (no 25 ms wait), the stop distance grows with speed (+`STOP_EXTRA_CM_FULL` 20 cm at full PWM), slow-down zone
    (stop + `SLOW_ZONE_CM` 40 cm ahead → forward PWM capped at `SLOW_PWM` 120), `D` lines every 0.1 s. Each distance =
    filtered from its last 3 readings (`usHist`, `filtered()`: a MISSED echo -1 is "no reading", not "far": 3 → middle,
    2 → larger, 1 → that one), a stop needs 2 close RAW readings in a row (`nearCount`). History: first v4.3 had a 30 ms
    gap (the next sensor heard the previous one's echo from a 5 m wall) → 45 ms; then a median that counted -1 as far made
    KK's front show CLEAR and the right flip → `filtered()`. Copies of the HC-SR04 that hold ECHO high after a silent ping:
    `readCm` waits up to 30 ms for it to drop (only the rear's pulled-up pin means "not fitted"). **V** = raw test (5 pings
    per sensor, `RAW front idle=LOW 52 52 none 52 52`); console Drive → What the Arduino says → *Test the obstacle
    sensors* shows it with a verdict per sensor. firmware_test 85/85 (front stop 100-165 ms in the fake). Compiled with g++ only: arduino-cli could not be
    downloaded on the cloud box, so the first real compile is KK's (STARTUP_PROCEDURE §3).

## 7j. What session 12 built (2026-12-17, branch `claude/amazing-hamilton-bs3a8j`)

KK's asks, in order. Everything on the fake robot only; **nothing of session 12 confirmed on the real robot**.

* **Start:** merged `claude/install-main-1796918624` (11b) into the session branch; KK merged the same branch into
  `main` as PR #12 during the session, so `main` was merged in too before the push.
* **USB mini mic "working but not responding"** (`brightly_ears.py`): likely causes found: (1) the console never got the
  mic started from Settings (`_PORTAL.ears` was not set in `apply_robot_mic`, so Settings always said off), (2) the fixed
  speech level 900 was above a quiet mini mic (synthetic test: speech RMS 450 → 0 clips at 900, 1 clip with auto),
  (3) the wake word was required. Now: device **auto** (`capture_cards()` reads `/proc/asound`, first USB capture card →
  `plughw:CARD=<id>,DEV=0`), threshold **0 = automatic** (`Meter`: noise floor = 25th percentile of quiet chunks × 3.5,
  180-4000), **answer everything it hears** on by default (`robot_mic_answer_all`), phantom whisper phrases skipped.
  Settings → Robot's own microphone shows live state, a loudness bar, the last heard line and **why** it was ignored.
  CLI: `python3 ~/brightly_ears.py mics` / `level [device]`. Settings validation accepts `plughw:CARD=…` (the old regex
  refused `=`). Not tried with KK's mic: get the `mics` / `level` output if it still doesn't answer.
* **School chatbot only when Brightly doesn't know** (KK: double tokens): `chatbot.when` = `unknown` (default) | `school`.
  `unknown`: Brightly's cloud AI answers first; the prompt gets `SCHOOL_RULE` (`ask_rule()`): a school fact it can't know →
  it answers only `[SCHOOL]` → then (only then) the chatbot is asked; chatbot fails → "the school office will know".
  Commands (`_COMMAND`) never go to the chatbot. Without the cloud AI (no key / all providers down, `_cloud_ai_up()`) the
  chatbot is asked first as before (the small offline brain can't say [SCHOOL]). Dashboard card → "Ask the school
  chatbot": only when Brightly doesn't know / first for every school question. Fake cloud (`harness.py`) answers
  [SCHOOL] for library / fee / admission / timetable / uniform when the rule is in the prompt.
* **No emojis spoken** (`brightly_lang.speakable()`, `drop_title()`): every spoken line drops emoji (Unicode So / Sk / Co,
  variation selectors, ZWJ, keycaps, flags, skin tones), `:shortcodes:`, markdown, links ("see the website"), °C →
  "degrees Celsius"; chatbot answers also lose their title line ("📚 **Library Hours**"). Indian scripts kept.
  `speak()` runs it on everything.
* **Face watching 15 s + only real faces** (`brightly_life.py`): `life.interest_s` default 15 (one-time migration 5 → 15,
  flag `interest_15`; Settings → Behaviour "Keeps looking at a person after the hello (s)"). `life.face_only` (default on,
  KK chose "Only real faces"): idle / greet / offer only start on tracks whose face was seen at least twice
  (`Track.has_face`); a person it is helping or following stays its person from behind. Crisis search ignores it (people
  lying down).
* **Track mode** ("track faces or balls", "track the red ball", "stop tracking"; console Gallery → Tracking):
  `Life.track_start(specs)`: the head sweeps (±95 % of the pan limit, 3 heights) until one of the specs is seen, then
  locks onto that kind only (KK: "if it found one it must only track faces"), sticks to the same person, holds 10 s
  when lost, then sweeps again; gives up after 10 min. Works with Alive off; power off / crisis / "stop" end it. State
  `track` in the life status.
* **Watch rules** ("report me if u see blue thing", "tell me when you see a ball", "let me know if Raj comes", "what are
  you watching for?", "stop reporting [the blue thing]"): `brightly_watch.Watcher`. Seen in 2 pictures in a row →
  report once; gone 6 s = next sighting is a new report; never closer than 20 s per rule. Each report: a console alert
  (kind `watch`, banner with a Gallery button, "!" on the Gallery tab) + a photo with a yellow box in the Gallery; asked
  by voice (KK chose "same way I asked") → also said out loud. Rules survive restarts until "stop reporting". Keeps the
  camera + perception running while rules exist (2 pictures/s with Alive off). Colours: the worker finds HSV patches
  (`color_patches`, ≥ 1.2 % of the picture; red / orange / pink need strong colour and never count inside a face box =
  skin is not "a red thing"); objects (ball, bag, bottle, cup, phone, chair, dog…) need the **Coral** (COCO labels),
  each object gets its main colour ("the red ball"). "track a unicorn" → says what it can see.
* **Take a photo** ("take a photo", "take a photo of me", "take a photo of that"; console "Take a photo now"): holds the
  head still (8 s), "Say cheese!", waits for a fresh frame, saves it with a caption of what it sees → console
  **Gallery** tab (new, between Look around and Data): photos (filter: asked / watch reports), open, download, caption,
  delete; Watching for (list, add, Stop reporting, recent reports); Tracking (start / stop). API: GET `/api/gallery`,
  POST `/api/gallery` {action: take | delete | caption | watch_add | watch_remove | track | track_stop}, images at
  `/photos/<file>.jpg` (only files in the index). "can students take photos in the library?" is not a command.
* **Sketch v4.4:** D26 reads a DHT22 **or** a DHT11 (KK has both): short start first, after a failed read the 18 ms
  start (DHT11); bytes decoded by type (b0 > 3 = DHT11); `?` lists `dht11,` / `dht22,`. firmware_test 89/89.
* **Parts:** PARTS_GUIDE §13 for every part in KK's photo (GPS + antenna + header soldering, BMP280 3.3 V on the Pi I2C
  with the OLED, MPU-6050, DHT22 vs DHT11, microSD not needed); §3 USB mic rewritten; GPS VCC now pin 4 (5 V).
* **Tests:** `tools/dev/session12.py` (35 checks, needs `FAKE_CLOUD=1`) + `session12.js` (17, after it); smoke.js,
  scenarios.js (81), session11.js (33), test_scan.py, firmware_test (89), 23 LLM unit tests all pass. Console v6.0.
  **life_scenarios.py:** the first run showed a real bug (following / "stop following" broke: "only real faces" also
  filtered the person it was following → fixed: engaged / follow use everyone). After the fix: 56/56 in one run; other
  runs missed timing checks ("back at its spot within 0.5 m" twice, 0.6-0.7 m off after a body turn; head card once).
  The session-11b code missed 2 other checks in 1 of 2 runs, so the suite is timing-flaky; nothing of session 12 is on
  the go-back path, but watch "back at its spot" if it keeps failing.

## 7k. Session 13 (2026-12-17, branch `claude/amazing-hamilton-bs3a8j` restarted from `main` after PR #13)

KK on the real robot (session 12 installed, head speed 20): "tracking is very failure … if it finds a person it goes for
like 10 secs and then comes back … then it turns left too much then adjust … sometimes it makes it sometimes it loses
it". Also: "mic not working" (no details yet: §9 step 0-mic).

Measured first on the fake robot (`tools/dev/head_track.py`, closed loop): with the old code a person at +60° and head
speed 20 got **21.6° overshoot** and a turn back; twice in 25 s the person was never found. Causes and fixes:
* **The 10 s wander:** while nobody counts yet, only 2-3 pictures a second are analysed; a person needs 3 pictures (and
  with "only real faces" 2 with their face) before anything reacts, and the calm look-around kept turning the head (at
  20 °/s nearly all the time), so they slid out of the picture first. Now: something that MAY be a person (fewer than 3
  pictures, or no face yet) → `_maybe_person`: the look-around stops at once (`_stop_looking_around`), the head holds on
  them with more pictures (rate 6) and face search in every picture (`set_faces_always(True, 'check')`; the perception
  now keeps reasons, so watch rules / track mode don't switch it off) for up to `CHECK_S` 4 s; no face by then = that
  direction is left alone for 20 s (`CHECK_SKIP_S`; a poster, a coat). Console: "is that someone? having a closer look".
* **A look-around turn is cut short** when someone appears (it used to finish the turn away from them, then come back).
  The calm look-around's pause now counts from when the head STOPS (2-4.5 s), so slow heads also get still pictures.
* **Overshoot:** (1) the picture file is written ~0.12 s after the camera took it (`CAM_LAG_S`, env
  `PERCEPTION_CAM_LAG`): the head angle of THEN is used; (2) a picture taken while the head turned (or just stopped,
  `MOVING_WIN_S` 0.3 s) moves a person's direction only a little (0.3 instead of 0.65) and never counts as them walking
  (fake "walking" speed made the prediction run ahead up to 27°); (3) `_look_at`'s 1 s fallback steers only once the
  servo stopped (a 20 °/s turn takes longer than 1 s).
* After, at KK's head speed 20 (6 runs × 3 places): on them within 1-2 s of appearing, 0-4° past them, at most one
  turn back. At 90 °/s a fast look-around (up to 70 °/s) still stops 0-12° past someone who came in from the side and
  now and then turns back twice (printed by the test, not checked). Tried and dropped: turning straight to the
  direction seen in a picture taken during the turn (28-33° overshoot).
* A test-only `forget_where` life action exposed that engaged / follow / offer waited forever when the last sighting
  was missing (`lost_for` counted from "now"): they now count from when the state began.
* **Tests (fakes):** life_scenarios from a fresh start 56, 55, 56 (the miss = the known flaky head-card jog), after
  moving its greet person from 2.0 to 2.3 m: the fake camera reads that face at 1.54 m, on the 1.5 m "came close"
  line, and with faces centred better "no interest" failed 3 of 5 runs (old code 0 of 2; old code itself had 51/56 and
  56/56 in 2 clean runs). session12.py 36/36, session12.js, smoke.js, scenarios.js 81/81, session11.js all pass;
  test_scan ALL OK.

## 7l. Session 14 (2026-12-17, same branch): hearing and understanding

KK: "it doesn't understand voice clearly even through being online … even though it might take 3 s to answer and not
more than that … i may talk in german it should detect first of all … u find every mistake that could occur in every
scenario and fix em". KK's mic: `mics` → USB PnP Sound Device (`plughw:CARD=Device,DEV=0`); `level` → loudest talking
**9075** (RMS of 32 ms: very loud, the peaks almost certainly clip); whisper = `ggml-tiny.en.bin` only (English only).

What was wrong (found in the code; none of it measured on the robot):
* **Online hearing was silently skipped** whenever Gemini had failed ONE chat question (429 / 503 / slow): `hear()` used
  the chat's provider order, which leaves out a resting Gemini, so every sentence then went to the Pi's tiny English-only
  whisper. Now hearing has its **own** rest (`_Slot.hear_*`, client `_hear_failed`): only a rejected key or hearing's own
  failures (10 → 20 → 40 → 60 s; 429: Retry-After) skip it, and while it rests whisper starts at once. Console Health
  "Speech-to-text" shows the online hearing state (`hear_status()`).
* **The language was guessed from the words only** (`brightly_lang.detect` word lists: "Kannst du mir helfen?" = English).
  Now Gemini answers `LANG: de` + `TEXT: …` (`CLOUD_HEAR_PROMPT`, `parse_heard`, tolerant of markdown / code fences /
  plain text); `LAST_STT.lang_sure`; `_language_of` trusts it for that sentence (`detect(…, sure=True)`: Hindi / Tamil in
  English letters stay hi-en / ta-en, plainly English words stay English, another script follows its script). The word
  lists know more German (du, mir, kannst, ß, umlauts…) for typed text and whisper. 15 more languages have names / eSpeak
  voices (sv, da, no, fi, cs, ro, hu, he, sk, bg, hr, sr, tl, si, as). A short German answer ("Gern geschehen!") is spoken
  with the German voice (speak() uses the turn's language as the hint for 60 s).
* **Hindi / Tamil from the mics were dropped as "noise"**: the phantom check kept only a-z, so a Devanagari / Tamil
  sentence became '' (= noise), on the robot mic AND the tablet. `is_phantom()` works for every script; with the online
  AI only real noise words count ("Thank you" is answered); whisper's German TV lines ("Untertitel im Auftrag des ZDF")
  are noise.
* **Slow:** HEAR_TIMEOUT 6 s, then whisper from zero. Now `transcribe()` races: online first; whisper also starts after
  `EARS_WHISPER_AFTER_S` 2 s; online is preferred until `EARS_ONLINE_WAIT_S` 4 s; an online failure starts whisper at
  once; `HEAR_TIMEOUT_S` 5. Gemini hears with the least thinking the model takes (`minimal`, then `low`, then off: a
  400 about thinking moves to the next and it is remembered), maxOutputTokens 1024, optional `GEMINI_HEAR_MODEL` /
  `GEMINI_HEAR_THINKING` (a wrong hear model falls back to the main one).
* **USB mic overloaded:** clipping (samples ≥ 32000) is measured per sentence; `MicGain` finds the card's capture control
  with `amixer -c CARD scontents` (`parse_mixer`; the USB PnP mic = 'Mic' 0-16 + 'Auto Gain Control') and turns it down
  12 % of its range (24 % when ≥ 2 % clipped) after a sentence with ≥ 0.5 % clipped (or two with ≥ 0.05 %), never below
  30 %; up one step after 3 very quiet sentences. `EARS_AUTO_VOLUME=0` = never. Quiet sentences are made louder (≤ 6x)
  before hearing. The mic card shows the volume, its auto gain and the last change.
* **Stale sound / hearing itself:** the listener read the mic only between sentences, so while the brain thought (2-6 s)
  sound piled up and "is the robot talking?" was asked when it was READ. Now a reader thread reads all the time and tags
  each piece with "robot talking" when it was recorded; sentences are cut by sound time (not the clock); the end pause is
  cut to 0.35 s; 0.5 s is kept before the start (soft "R" of Rover).
* **A lone "Rover"** (then a pause, then the question) was answered as "Rover" (answer-all) or the question was ignored
  (wake-word mode). Now: name only (also "Hey Rover", "Okay Rover") → it says "Yes?" (in the heard language; `_ears_wake`)
  and the next sentence within 8 s needs no name (robot mic + tablet in wake-word mode). Wake words also match the usual
  misspellings (grover, rova, brightley…) and Hindi / Tamil / Telugu / Kannada / Malayalam / Bengali script; Gemini is
  told to write the name as "Rover"; "Okay Rover, stop!" → "stop!".
* **The tablet and the robot mic both heard one sentence** → two answers. `_same_sentence_twice` (60 % same words within
  6 s from the other microphone) answers once.
* **Understanding:** a spoken message adds `HEARD_RULES` to the AI's instructions (not the small offline model): words can
  be misheard ("principle" = principal, "rower" = Rover…), guess the meaning, ask again only if it makes no sense.
* Start line: `Hearing: online AI first (Gemini: any language, it says which), whisper as the backup (ok (…))`. A USB mic
  plugged in while Settings → Robot's own microphone is Off now prints a hint (KK's "mic not working" may be that).
* New for KK (robot program stopped): `python3 ~/brightly_ears.py test` (one sentence: loudness, clipping, what the
  online AI and whisper heard, language, times), `… volume` / `… volume 60%`, `level` now says CLIPPING.
* **Tests (fakes only):** `tools/dev/hearing.py` 73/73 (parsing, wake word, noise in every script, cutting by sound time,
  robot-voice drop, clipping, fake amixer, the online/whisper race with a fake whisper program, the listener end to
  end, languages); `tools/dev/session14.py` 21/21 on the fake robot with `FAKE_CLOUD=1` (German heard + German answer
  rule, Hindi answered, chat busy → hearing still online, Gemini down → whisper in 2.4 s then 0.3 s, lone "Rover",
  two mics once, console); brightly_llm unit tests 29/29; session12.py, session12.js, smoke.js, scenarios.js 81/81,
  session11.js pass; life_scenarios: see §10. The fake Gemini now answers hearing requests (`$W/say.txt`,
  `$W/say_lang.txt`) and has `gemini=chatbusy`; the last AI instructions are in `$W/cloud_prompt.txt`.

## 7m. Session 16 (2026-12-18, same branch): control, Alive with a face, real voices, a head that learns

KK: "could u make alive function only work when it sees no one by face .. if it sees a face it will talk and wait until
they leave or another voice is asking em .. this guy finds the another voice and also the usb [mic] needs to have a
threshold as it is thinking that my keyboard tap is actually a voice ... the tracking aint working properly .. make the
robot learn … self improving on turns … i asked it to look at the front .. it is not looking front .. instead of in the
gallery report .. i asked it in the chat it aint doing .. i want it to have some control .. some intelligence".

* **The head obeys** (`brightly_control.py`, `rover_brain._head_command`): there was no head command at all ("look at
  the front" went to the AI, which said "Sure!" and nothing moved). Now quick words in English / German / Hindi / Tamil
  (`parse_head`, checked before the AI) point the head and **hold** it there `HEAD_HOLD_S` 180 s (`MegaRig.hold(s, why)`,
  `asked_hold()`, `release_hold()`; status `held_why`): Alive, face contact and tracking leave it alone
  (`Life.head_asked()`, `_asked_hold()`); "look around again" / `[LOOK:FREE]` / follow / track / "look at me" free it.
  Console: "head held (asked to look to the front): say "look around again" to free it".
* **Anything else, in any words → the AI's action tags** (`ACTION_RULES` appended by `build_system_prompt`; the LLM path
  sends tag replies to `_run_action_tags` → `_do_action`): `[LOOK:FRONT|LEFT|RIGHT|UP|DOWN|ME|STILL|FREE]`, `[PHOTO]`,
  `[PHOTO:me]`, `[WATCH:x]`, `[UNWATCH:x|ALL]`, `[TRACK:x]`, `[UNTRACK]`, `[FOLLOW]`, `[STOPFOLLOW]`, `[STAY]`, `[SCAN]`,
  `[GOBACK]`. Tags are never said or shown (`dispatch` strips them); an action that can't be done says why instead of
  the AI's "Sure!"; a LOOK never moves the wheels even when the AI adds a CMD tag.
* **In the chat** (KK: "instead of in the gallery report"): a photo taken for a message is attached to that turn
  (`_turn_photo` → `turn['photo']`), watch reports are chat turns `kind: 'report'` with their photo (`_note_report`);
  app.js shows them (`pic()`, `.chatpic`), and they still go to the Gallery.
* **Alive only when it sees no one by face** (`brightly_life.py`): the "a minute of watching, then 8 s of looking
  around" break is gone (`WATCH_S` / `WATCH_BREAK_S` removed): with a face in view the head stays with them until they
  leave (`WATCH_LOST_S` 30 s on the spot after). **Another voice:** `on_speech` turns to a face that looks at it when the
  current person doesn't; a voice with no face in view starts `_find_voice` ("someone is talking but I see no face:
  looking for them": `VOICE_SWEEP` 0, −35, +35, −70, +70, −15, +15° around where it looked, `VOICE_SEARCH_S` 9 s); the
  first face found is taken.
* **Keyboard taps heard as a voice** (`brightly_ears.py`): loudness alone can't tell. `voice_facts()` (the sound at
  4 kHz compared with itself 2-15 ms later = pitch, plus how steady it is over 4 quarters); a sentence needs 2 voiced
  pieces in a row (`VOICE_RUN`), one ≥ `VOICE_PEAK` 0.85 and steady ≥ `VOICE_STEADY_PEAK` 0.4; else
  "[ears] ignored a sound with no voice in it" (once per 30 s). Setting `robot_mic_voice_only` (default on; Settings →
  Robot's own microphone → Only real voices; the card shows the last reject), `EARS_VOICE_CHECK=0`. Numbers set on
  recordings: keyboard typing 0 of 23 written down, sentences 12/12 kept, single words 18/21, mouse clicks 2/13, knocks
  8/19, laughing 0, a crying baby 6. Whispering has no pitch: ignored.
* **A head that learns** (`brightly_learn.HeadNotes`, used by `_look_at`): every turn toward a standing person's face
  between two still pictures measures the picture size in servo degrees (turn / face shift), only in the states
  idle / greet / offer / engaged with the wheels still and no track mode (the test-picture pause lost a walking person
  while following: life_scenarios caught it); median of the last 25;
  after 6 it replaces Settings (`Life._fov()` → `perception.hfov/vfov`, `_look_at`, `_hold_gaze`) and the gain goes
  0.6 → 0.8. Every 3rd turn it waits for one more still picture (`wait_more`): the face still drifting > 1° in 2 of 8 →
  `settle_s` +0.05 (0.15-0.8 s, start 0.25); calm 7 of 8 → −0.03. Wrong-way moves 5 times → a "mirrored: run Camera
  check" note (no change by itself). People's directions (15° steps) → 35 % of calm looks go there once 8 were seen.
  Saved in `~/brightly_data/head_notes.json` every 60 s; Settings → Behaviour "What it learned about its head" + "Forget"
  (life action `forget_head_notes`); `/api/life` → `head_notes`; start line `[life] head notes: …`. A real lens: for a
  62° camera it measures ~69° (the middle of the picture, where it steers): correct, not a fault.
  `MegaRig._past` keeps the last 10 moves per servo so `angle(axis, t)` is right for a picture taken during an earlier move.
* Console status text no longer sticks on "holding still: taking a photo" / "head held" after that is over.
* Chat pictures get their size before they load (`.chatpic img` 4:3), so the chat stays on the newest message (without
  it, a loaded photo pushed the last message half out of view and the chat stopped following new ones). Console
  v6.1 · session 16 (bottom left: KK can see that the new console loaded).
* **Tests (fakes only):** `tools/dev/control_words.py` 13/13 (67 head commands, 20 that are not); `head_learn.py` 18/18
  (simulated servo + camera, wrong Settings 62° vs 28°, slow servo, save/load, mirrored, walker); `hearing.py` 88/88
  (section 9: synthetic typing / taps / clicks / hiss ignored, vowels / words kept); `session16.py` on the fake robot
  (head commands + AI tags + no wheels, photos and a report in the chat, 75 s with a face, voice search, head notes,
  learning with `FAKE_SERVO_SCALE=1.6`: measured 42.7 vs 43.0 servo degrees). Regressions on the fake robot:
  session15.py, session14.py, session12.py (36), session12.js (16), scenarios.js (81, on a robot without
  `FAKE_CLOUD=1`), session11.js, smoke.js, `head_track.py 20 90` (6 cases, overshoot 0), test_scan and the 29 LLM unit
  tests all pass; the session-16 console screenshot shows the photo + report in the chat. `life_scenarios.py` 54 and 52
  of 56: the committed session-15 code in the same container also gives 52 of 56 with the same misses (§8).

---

## 8. Known problems / honest limits

* **Session 16, fakes only.** Nothing of §7m ran on the real robot. The voice check was set on public recordings (a
  speech sample + ESC-50 clips), not KK's mic, keyboard or room: a soft voice far from the mic, or a ringing knock, can
  still be judged wrong (Settings → Only real voices off = the old behaviour). Whispering is never heard. The real AI's
  use of the action tags is untested (a fake AI wrote them); if it answers without a tag, nothing moves, but the usual
  phrasings are quick words that don't need the AI. "Another voice" with two people in view is not tested (the fake
  world has one person). The head notes need still pictures of a standing person and turns of 4° or more: about 6 turns
  toward people before it uses its own number; with a slow servo the numbers are only as good as the face boxes.

* **Session 14, fakes only.** Gemini's real answer to the new two-line prompt (LANG / TEXT), the "minimal" thinking level
  for the real model, the real time per sentence and `amixer sset Mic capture N` on KK's mic were never run here (no
  keys, no mic). If the Gemini answer comes without the two lines, the words are still used (language from the words).
  The auto volume only reacts AFTER a clipped sentence (the first one or two may still be distorted): KK can set it once
  with `volume 60%`. Whisper is still tiny.en on KK's Pi: without internet German is not understood (§9 0-mic).

* **Session 13, fakes only.** The head fixes were measured in the fake world (perfect servo, no motion blur, a pasted
  face). The real SG90 lags more; if it still overshoots a little, `PERCEPTION_CAM_LAG=0.2` in ~/.bashrc is the first
  knob. A person standing still with their back turned is looked at for 4 s, then ignored there for 20 s.

* **Session 12, all on fakes only.** The USB mic fix is a diagnosis from the code + a synthetic test, not KK's mic. The
  Coral object classes (ball, cup…) were never tested (no Coral here): with the Coral off only faces, people and colours
  work. Colour detection was tested on drawn pictures + two photos only: real rooms (posters, clothes, a blue wall) will
  give false reports; a wall-sized colour (> 60 % of the picture) is ignored. Watch reports while Alive is off use 2
  pictures/s (CPU). Tracking a ball needs the Coral.

* **Session 11, all on fakes only.** Not tried on the real robot: hold for photos, face contact while talking, separate
  tracks, the chatbot routing, languages, the crisis plan, social sense, sketch v4.2 and the Data tab.
* **The real school chatbot** was not reachable from the cloud test box (its proxy refused the host), so the routing was
  only tested against `fake_chatbot.py` (same API as KK's `api.py`). First check on the Pi: Dashboard → School chatbot →
  **Test it**. Which questions count as "about the robot" (`_ROBOT_TOPIC`) is a word list: tune it with KK's real questions.
* **Piper voice names** for other languages (`PIPER_SUGGEST`) come from memory of the rhasspy list and could not be checked
  (huggingface blocked here): the download block checks first and says VOICE NOT FOUND. eSpeak always works as fallback.
* **Multilingual hearing is slower:** `ggml-base.bin` (multilingual) is bigger than tiny.en; KK's Pi took 6.5 s with base.en
  vs 4.5 s with tiny.en on the 11 s sample, expect about that. "Hears: English" in Settings → Languages keeps the fast English model.
* **Smart greetings / calm lines / room picture need the cloud AI** (Gemini / NVIDIA). Offline it uses fixed lines.
  Special days are fixed dates only (no Diwali, Holi, Eid… which move each year). The room photo to the vision AI is off
  (0 min) until KK and the school agree.
* **Heated-argument detection** = words + shouting + "!" + loudness compared with the room's usual; it can miss quiet
  arguments and may react to loud play. It only hears lines the ears / tablet transcribe (no wake word needed). Cooldown
  90 s; the operator gets an alert each time. Switch: Settings → Smart behaviour.
* **Crisis guiding** drives only with "Moves by itself" ON and needs an exit place on the map (dead reckoning drifts);
  without driving it tells people the way. The person matching (same person within 25°) can mix up two people standing
  close together.
* **Sensors (v4.2):** MQ-135 values are relative (no ppm) and drift with temperature; set the alarm after watching a normal
  day. The battery % is for a resting 12 V lead-acid (12.7 V full, 11.8 V empty); it reads low while the motors pull.
  Encoders count pulses only (no direction). DHT22 read with interrupts on (the encoders keep counting); a failed read is
  skipped, 3 in a row = "not plugged in" (re-tried every 10 s).

* **Natural voice on the real Pi failed (session 7): cause found** (newer voice files, old Piper; see
  §7c.1), fix pushed, **not yet confirmed on the Pi**. If it still fails: doctor output again.
* The Pi reached its soft temperature limit (`0x80000`): heatsink / fan.
* Touch driving failure on KK's device was not reproduced (works in emulation); retest with "Tap to go".
* The supervisor call only reaches someone with the console open (no phone push yet).
* **Tablet mic still failing for KK (session 4), cause unknown.** Check with Drive & talk → Mic
  check on the tablet: flag value exactly `http://192.168.68.109:8000`, Relaunch, Chrome (not
  Samsung Internet), permission not blocked. The new ears page shows the exact error.
* **Pi power supply too weak** → shutdowns, slow voice. Official 5.1 V 3 A supply needed.
* Face recognition needs: `bash ~/robotics-Brightly-/tools/pi/get_face_models.sh` once, and
  OpenCV ≥ 4.8 in `~/Coral/bin/python3` (script prints the pip command:
  `~/Coral/bin/pip install 'opencv-python-headless>=4.8,<4.11'`). The YuNet 2022mar fallback URL
  is dead (404), so only 2023mar is used. Greeting uses the camera every 4 s (CPU cost; switch
  off in Settings → People).
* First "[people] the camera gave no picture" line at start-up is harmless (camera still
  starting); later errors of the same loop are not printed again (only the first one is shown).
* Servos are timed (no position feedback): calibrate `turn_s`; drift is possible; nudge buttons
  reset the front. Software PWM jitter is avoided by detaching after every move. gpiozero on the
  Pi: `sudo apt install -y python3-gpiozero python3-lgpio` if missing.
* `vision_worker.py --images` batch mode not tested with a real Coral.
* Map position is dead reckoning: drifts; calibrate and drag to correct. Guiding not tried on
  the real floor. GPS module not bought; GPS needs open sky.
* OLED: **KK: "the face of the OLED is not working"** (2026-12-01, no details yet). Added
  `python3 ~/brightly_oled.py doctor` (Pillow, smbus, I2C on, permission, bus scan, then 6 s test pictures as
  SSD1306 and SH1106). Waiting for KK's doctor output + the start line `OLED face: …`. Before that: not tried on a real screen. SH1106 boards need `OLED=sh1106`. The I2C bus at 100 kHz gives
  about 8–10 frames a second (fine for the face). `brightly_oled.py demo` can't run while the robot holds the screen.
* **OLED dropouts (KK: "[oled] the screen stopped answering ([Errno 5]/[Errno 121])" many times, again in session 10 with
  the session-9 driver):** Errno 5 on the Pi's I2C = clock-stretch timeout / SCL held low (a loose GND/VCC/SCL, the OLED
  browning out, noise), Errno 121 = no answer (NACK). Session 10 rewrote the driver (fewer, longer transfers, retry,
  self-healing redraw) and added the doctor wire test + the Pi's state in each message. Software can hide single
  glitches; if the wire test shows failures the cause is wiring/power. Waiting for KK's `doctor 30` output.
* **Two copies running (KK's log, end of session 9):** "Address already in use" (port 8000), "failed to acquire
  camera", Arduino "multiple access on port" (link drops every few s), "vision worker timed out" (Coral held) =
  an old brain was still running. rover_brain now takes a lock (`~/.brightly/brain.lock`, `_only_one_copy()`)
  and a second copy exits with the stop commands. STARTUP_PROCEDURE §1 "Stop EVERYTHING".
* **Heat (session 10):** thresholds now 75 / 79 / 72 °C (KK: 73-76 °C is acceptable, the Pi slows down from 80);
  Health shows what uses the processor. Still no heatsink/fan on KK's Pi as far as known.
* **Heat (KK, end of session 9: "pi is very over heating"):** caused mainly by the always-on camera + picture
  analysis of the life engine on a Pi without cooling (it had already hit 0x80000 before). Fixed in software:
  heat guard in brightly_life (`_heat_check`: < 70 °C ok; 70-78 warm = half the pictures, fewer head moves;
  >= 78 hot = stops watching + releases the camera until < 70; console alert), fewer pictures (watching 2-3/s,
  talking 6/s, following 8/s), face search only when the Coral saw a person (every 2nd picture unless close),
  camera 10 fps (was 15, `PORTAL_CAMERA_FPS`), OLED 6 fps. Behaviour card shows the temperature. Hardware fix
  still needed: heatsinks + a fan (or a fan case) and the official 5.1 V 3 A supply. Not measured on the Pi yet.
* **Driving stops (session 10):** fixed the "held arrow never restarts after an obstacle" bug. Remaining stops with
  "no 'still holding' signal … for X s" = the console's repeats arrive > 1 s late: weak Wi-Fi, Wi-Fi power saving on
  the Pi (`iw wlan0 get power_save`), or a busy / hot Pi. Not tried on the real robot yet.
* **Hearing speed (session 10):** whisper options sized to the clip; the real time on KK's Pi is not measured yet
  (STARTUP_PROCEDURE §4 "Speech-to-text speed test"). If still slow: tiny.en (`WHISPER_MODEL`), or the AI part is slow
  (the brain prints `[LLM: gemini 1.2 s]`).
* **life_scenarios timing:** greet / follow checks are timing-dependent in the closed-loop simulation: misses happened in
  some runs with both the old and the new code (old 33, 34, 34 of 34; new fresh runs 37, 40, 39, 40 of 40). The follow
  path has no session-10 change; rerun 2-3 times before trusting a FAIL there.
  Session 16: in this container (restarted that day) 4 checks miss with the session-15 code AND the session-16 code:
  "person goes behind -> the body turns toward them" (it says "I seem to have lost you" instead), so then "stop
  following -> reply + engaged", and the first crisis: "asks if they are all right" / "alert with the direction" (the
  person at +20° is not found in 15 s). The day before, session 14's code passed 56 of 56 in another container, and
  brightly_life.py had no change in sessions 14-15, so it looks like timing in the simulation; on its own (a person in
  front, then crisis mode) it asks "Are you all right?" within 2 s. See §9 step 0-life.
* Life engine (session 9): all tuning numbers (head gain 0.7, follow speed 60 %/m, turning 0.6 %/°, pivot 12 %)
  come from the simulation; expect to tune on the floor. Following someone needs the Coral (faces vanish when they
  turn round). The camera + perception run all the time while "Alive" is on: more CPU and heat (the Pi already hit
  its soft temperature limit once): switch "Alive" off to save it. Wheel M speeds: 1 % = the motors' start PWM
  (90), so small turns are not gentle. Dead reckoning drifts, so "back to its spot" is approximate.
* Echo: the tablet may hear the robot's own voice; mitigated by pausing while talking + 0.8 s.
* Console v5: the chat panel polls `/api/busy` every 0.5 s while it is open (2.5 s when closed and not
  on the Dashboard). The CPU temperature line only covers the time the Dashboard is open. On old
  browsers without CSS container queries (Chrome < 105) the page grids stay in two columns.

---

## 9. Next session: to-do list (in this order)

0. **Merged yet?** Sessions 12-14 and the wiring cards are in `main` (PRs #13, #14). Sessions 15 + 16 (§10, §7m) are on
   branch `claude/amazing-hamilton-bs3a8j` (no PR yet; KK decides). Until it is merged, the update block must use the branch, not `main`:
   `curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/refs/heads/claude/amazing-hamilton-bs3a8j | tar xz …`
   (STARTUP_PROCEDURE §2 has the full block).
0-s16. **Session 16 on the real robot** (§7m): (a) chat AND voice: "look at the front" → the head goes to the front and
   stays even with someone in view; "look around again" frees it; an unusual wording ("point your eyes straight ahead")
   → the AI's tag does it (Logs: `[actions] LOOK:FRONT`). (b) Type on a keyboard next to the USB mic: Settings → Robot's
   own microphone shows "Ignored … no voice in it", nothing is answered; normal talking still works (a quiet voice
   from 2 m?). (c) Stand in front for 2 minutes: the head stays on you (no look-around); step out, say something:
   "looking for them", the head sweeps. (d) After some people came by: Settings → Behaviour → "What it learned about its
   head": measured numbers, "off by N° after a turn", is it better than before? (e) "report me if you see a face" →
   the report with its photo in the chat.
0-life. **life_scenarios misses (§8, session 16):** on a fresh container run `life_scenarios.py` 2-3 times. If "person goes
   behind" (following) or the first crisis "asks if they are all right" still miss, find out why (follow: is the person
   at 150° lost before the body turns? crisis: does `_tick_crisis` get `people` after the "lost them, look at their spot"
   step, or is the life loop stuck in another branch, e.g. `body_busy`?). Try "follow me" on the real robot too.
0-head. **Session 13 head on the real robot:** stand at the side (out of view), step in: does the head stop and turn to
   you within ~2 s, without going past you? Console line "is that someone? having a closer look". If it still turns
   a bit too far: `PERCEPTION_CAM_LAG=0.2` in ~/.bashrc.
0-mic. **Session 14 hearing on the real robot** (KK: "doesn't understand voice clearly", German): Settings → Robot's own
   microphone = USB (the start lines say if a USB mic is plugged in but Off). With the robot stopped:
   `python3 ~/brightly_ears.py test` → is it "OVERLOADED"? (then `… volume 60%`, test again, and
   `sudo alsactl store` keeps it after a reboot); what did the online AI hear, which language, how many seconds? Then
   with the robot running: German "Rover, kannst du mir helfen?" → German answer + voice? A lone "Rover" → "Yes?".
   Health → Speech-to-text: "online AI hears (…, X s)". Without internet German needs a multilingual whisper model
   (`ggml-base.bin`, §4) and a German voice (`de_DE-thorsten-medium`, Settings → Languages).
0-s12. **Session 12 on the real robot:** "take a photo" (Gallery), "report me if you see a blue thing" (hold up something
   blue; false reports from clothes / posters?), "stop reporting", "track faces" (Alive off), the 15 s face watching
   (does it look away too late now?), a school question on the tablet (Logs: `[SCHOOL]` → chatbot; small talk without
   the chatbot), a chatbot answer with an emoji is spoken without it.
0-parts. **KK's new parts** (PARTS_GUIDE §13): GPS soldered + outside test; DHT22 on D26 (upload v4.4); MPU-6050 D20/D21.
   Ask whether to write the BMP280 reader (floor / weather) and whether the microSD should become a black box.
0a. **Obstacle sensors (open problem, KK's last report):** with the first v4.3 KK said: left fine, right "sometimes
   right sometimes wrong", front always CLEAR. Fixed in code (missed echo ≠ clear, busy-ECHO wait, 45 ms gap) but
   **not yet uploaded / confirmed**. Ask KK to upload v4.3 (STARTUP_PROCEDURE §3, port `/dev/ttyUSB0`), then Drive →
   What the Arduino says → **Test the obstacle sensors** with a book at 50 cm, and send the lines. All `none` on the
   front = hardware (front TRIG D3 / ECHO D4 swapped or loose, 5 V / GND). The first real AVR compile is KK's: ask for
   any `Error` line.
0b. **Camera check:** Settings → Camera servos → Head position → *Camera check* (camera facing a room with detail);
   get the message text (mirrored? how far did the picture move?), then the tracking test (left, right, crouch).
   KK's complaint: after finding a face it fails to adjust up/down / "disconnect between camera left/right and servos".
0c. **Online hearing:** start line `Hearing: online AI first (Gemini)…`; Settings → Languages status "by online AI in
   X s". The Gemini audio request was never tried for real: if it fails, the status shows the error (whisper is used).
   Then "Rover, where is the principal's office?" and the same in Tamil; Tanglish "library enga irukku".
1. **KK updates the robot** (STARTUP_PROCEDURE §2, from `main`) and checks the start lines:
   `Sensors: ready for sketch v4.2 (Data tab)`, `Smart: on (Today is …)`. Ask for the output if anything is red.
2. **School chatbot:** Dashboard → School chatbot → **Test it** (`✓ working`)? Then on the tablet: a school question
   (goes to the chatbot), "which direction are you looking?" (stays with Brightly), switch off/on (address stays).
   Tune `_ROBOT_TOPIC` / `_NO_ANSWER` with KK's real questions and the service's real "don't know" wording.
3. **Photos + face contact:** "remember my face" with Alive on: does the head stay still and keep the face in the picture?
   Talk to it from the tablet while standing in front of it: does it keep face contact (no new hello)?
4. **Two tracks:** operator types something in the console, then a customer asks on the tablet "what did I ask last?" →
   their own question (or "you haven't asked yet").
5. **Languages:** download `ggml-base.bin` (§4 block), say something in Hindi / Tamil / Telugu at the tablet: Settings →
   Languages "Last heard"; the answer language; eSpeak / a Piper voice speaking it; the hearing time (Health).
6. **Crisis test day** (wheels lifted first, then on the floor with Moves by itself ON and an Entrance place on the map):
   switch to Crisis → the console asks → answer / let it time out → stand in front, answer "yes" (guided), "no need, I
   know the way" (left alone), "I'm hurt" (HURT alert, stays). Adjust the wait time and the words.
7. **Smart behaviour:** greetings on the real AI (do they fit the day? not too long?), "The room now" card with 2-3 people,
   an acted argument near the tablet (does it step in, too early / too late?), two people chatting in front of it (quiet?).
8. **Sensors, one at a time** (PARTS_GUIDE "Where to fit"): upload **v4.2** (STARTUP_PROCEDURE §3), `?` in the serial
   monitor lists what it found; Data tab tiles fill in. Battery: compare with a multimeter, adjust Divider. MQ-135: watch a
   normal day, then set the alarm. MPU6050: tilt the robot by hand (Tilt chart).
9. Still open from session 10 (if not done): sketch v4.1/v4.2 Turn range + Head position, OLED test picture answer,
   whisper times, Health → AI cards, heatsink + fan, official 5.1 V 3 A supply, Coral people detection, floor tests of
   follow / go back / guiding, GPS, USB mic, supervisor call to a phone.

---

## 10. History (short)

* Session 16 (2026-12-18, same branch): §7m: the head obeys (quick head words EN/DE/HI/TA + the AI's action tags,
  held 3 min), photos and watch reports in the chat, Alive only when no face (stays with a person, looks for a voice it
  can't see), only real voices on the USB mic (keyboard taps ignored), head notes (`brightly_learn.py`: picture size,
  wait after a turn, people's directions). Fakes only.
* Session 15 (2026-12-18, branch `claude/amazing-hamilton-bs3a8j` after PR #14 merged): wiring cards (`docs/WIRING_CARDS.md`); the school chatbot is asked when the AI says "I don't know" to a school fact (KK: fees question not sent to the service URL), the rule wins over "say you don't know", reasons printed, `brightly_chatbot.py <question>` CLI. Fakes only (the real service answer to "what is the fees" not seen: the session's network can't reach it).
* Session 14 (2026-12-17, same branch): hearing (§7l): language from the voice (Gemini LANG/TEXT), online hearing with its
  own rest (no silent whisper), online/whisper race, Hindi/Tamil not "noise", clipping + auto mic volume, reader thread
  (no stale sound), lone "Rover" → "Yes?", one answer for two mics, misheard-words rule, `ears test` / `volume`.
  Fakes only.

* Session 13 (2026-12-17, branch `claude/amazing-hamilton-bs3a8j` from main): head tracking (closer look at a maybe-person,
  look-around stops for people, camera lag + moving pictures, no 1 s re-steer mid-turn), engaged / follow never stuck
  without a last sighting, `tools/dev/head_track.py`. Fakes only. KK's USB mic still silent (diagnosis asked).

* Session 12 (2026-12-17, branch `claude/amazing-hamilton-bs3a8j`, merged as PR #13; 11b went into main as PR #12): USB mic auto device + automatic
  loudness + answer everything + live mic card; school chatbot only on [SCHOOL]; no emojis spoken; 15 s face watching,
  only real faces; track mode; watch rules with reports + photos; "take a photo" + Gallery tab; sketch v4.4 (DHT11);
  parts guide §13. Fakes only.

* Session 11b (2026-12-10 … 12-17, after PR #10, branch `claude/install-main-1796918624`, merged as PR #12): KK's real-robot complaints
  fixed one by one (details §7i last bullet): idle watching + hold a lost person 30 s, no repeat "good evening", head
  steers only from settled pictures (per servo), steady up/down aim (`face_frac`), Dashboard object boxes (Coral; no
  "fan" class), Tanglish, online hearing (Gemini, whisper backup), Camera check (mirror / short servos / upside down),
  sketch v4.3 (front every 90 ms, slow-down zone, speed-based stop distance, filtered readings, V raw test + console
  button). Fake robot + firmware tests only; nothing of 11b confirmed on the real robot yet.

* Session 1–2: brain v6 (quick commands, cloud LLM failover, local llama, Piper), vision worker,
  support portal (camera, drive, say, look), voice streaming, tablet ears, logs, offline switch.
* Session 3: motor pin fix (KK's real wiring), controller reconnect, Gemini 503 diagnosis
  (gemini_diag.py), "uno is detected 100%" (port auto-detect reverted), portal stream fix.
* Session 4: power/modes/personalities/memory/map/GPS (v7), console v2 → v3 (home tiles, simple
  pages, drive tap/hold fix, mic check, checks list), sonar sketch v3, SerialLink, session vs
  long-term memory, examples, test sheet, parts guide, installer.
* Session 5: everything in §7.
* Session 6: console v5 (left page tabs, dashboard with the camera as the big screen, chat with the
  Brightly logo on the right, navy / night looks), servo + face docs, 59 checks, camera-start fixes.
* Session 8: sensors working, sketch v3.1 (10 cm range), docs index + startup procedure, supervisor
  handover (AI quiet during a call), "Type as a visitor".
* Session 9: new logo + animated logo face on the tablet, customers ([Customer] + front-desk rules),
  OLED face (on the Pi, 15 emotions), Mega (v3.2/v3.3, collision distance from the console), then sketch v4.0 +
  the life engine (head on the Mega, sees people, greets, follows, goes back, crisis calming, liveliness),
  HOW_IT_WORKS.md, 93 checks (session 10: 101).
* Session 10: heat 75/79 °C + what uses the processor, OLED driver rewrite + wire test, hearing ~3x faster (whisper
  options) + words first, customer suggestions on the tablet, AI health (Gemini DOWN, watcher, Test the AI), driving
  after an obstacle / Wi-Fi hiccups, fast radar.
* Session 11: Alive steady for photos + face contact while talking, separate customer / operator conversations, the
  school chatbot service (Dashboard switch), many languages, crisis plan (ask the operator → search, ask, guide, leave
  those who know the way, report the hurt), social sense (day-aware greetings, room picture, step into arguments, quiet
  side talk, someone waiting, advice like a person), sketch v4.2 sensors + Data tab, Checks & help removed.
* Session 7: everything in §7c (voice recovery + doctor, mic tap/tap, touch driving, Speak exactly,
  conversation notes, who-said-what context, moves only when asked, supervisor call, 74 checks).

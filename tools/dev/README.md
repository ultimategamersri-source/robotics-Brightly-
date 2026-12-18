# Fake robot test rig (for development, not for the Pi)

Runs the **real** `rover_brain.py --portal` on a PC or cloud box with fakes for every part, so the
whole console can be tested in a browser:

| Fake | File | Notes |
|---|---|---|
| Arduino Mega with sketch v4.2 | `fake_arduino.py` | pty; replies, `D f l r rear` distances from `$W/dist.txt` ("front left right [rear]", -1 = clear; rear guard), `E` sensor line every second (normal classroom values, or `$W/sensors.json`, e.g. `{"gas": 650, "temp": null}`: null = unplugged), guard, watchdog, Z/M commands, camera servos (Y/P/U/X, same limits) written to `$W/servos.json`; commands logged to `$W/ard.log` |
| Camera (rpicam-vid MJPEG) | `fake_camera.py` | moving test picture; streams a photo when `$W/camsrc` holds a JPEG path (use a face photo to test people) |
| Piper / aplay / eSpeak | `bin/piper`, `bin/aplay`, `bin/espeak-ng` | write/play short WAVs; plays logged to `$W/aplay.log`; `FAKE_MODE=broken` makes Piper fail |
| whisper.cpp | `bin/whisper-cli` | "hears" the text in `$W/say.txt`; with `-l auto` reports the language in `$W/say_lang.txt` (e.g. `hi`; default `en`); `$W/ggml-base.bin` = a fake multilingual model |
| School chatbot (KK's msss-backend) | `fake_chatbot.py` | port 8840 (the rig saves it as the chatbot address), `/ask` with per-session memory, a few school facts, "I'm not sure…" otherwise; log `$W/chatbot.log`; `touch $W/chatbot.log.down` = it fails |
| llama-server (offline brain) | `fake_llama.py` | port 8080, also used as the "internet" check host |
| Gemini vision | in `harness.py` | fixed description with a `SAY:` line |
| Servos | the fake Arduino (driver 'mega'); old Pi driver: gpiozero `MockFactory` | |
| Seeing people | the real `perception_worker.py` (YuNet faces, no Coral) on the fake camera; `PERCEPTION_FAKE=file.json` reports fixed detections instead | needs OpenCV + face models in `VENV` / `MODELS` |
| The world | `fake_world.py` (started by `life_scenarios.py`) | a person (face photo) drawn into the camera picture from where the head and body point: closed loop |

## Run

```bash
python3 -m venv /tmp/cvenv && /tmp/cvenv/bin/pip install "opencv-python-headless>=4.8" numpy gpiozero
```
```bash
BRIGHTLY_MODELS=/tmp/models bash tools/pi/get_face_models.sh
```
```bash
VENV=/tmp/cvenv MODELS=/tmp/models BRIGHTLY_VOICE_RETRY_S=8 tools/dev/run_fake_robot.sh
```
(`BRIGHTLY_VOICE_RETRY_S=8`: the natural voice retries every 8 s instead of 2 minutes, for scenario 11.
Careful: the script runs `pkill -f fake_...`, which also kills a shell whose command line contains those
names, so start it from a command of its own.)
Python needs `pyserial` and `pillow`. Without `VENV` the faces and servos are simply off.

Portal: http://localhost:8830 (any user name, password `pw`). Work folder `W=/tmp/brightly_fake`
(`brain.log`, `data/`, `logs/`). Stop everything: `pkill -f harness.py; pkill -f fake_; pkill -f perception_worker; pkill -f faces_worker`
(the script only stops a harness started from **its own** folder: a copy of the repo elsewhere leaves a second
brain running, which fights over the fake Arduino exactly like two brains on the Pi).

Session 10 extras:
* `FAKE_CLOUD=1 … run_fake_robot.sh`: a fake Gemini + NVIDIA instead of "no keys"; `$W/cloud.txt` sets them, e.g.
  `echo "gemini=busy nvidia=ok" > $W/cloud.txt` (busy = 503 high demand, down = times out, 404 = model not found,
  chatbusy = 503 for chat but hearing works); the fake Gemini also hears (`$W/say.txt`, language `$W/say_lang.txt`);
  calls go to `$W/cloud_calls.txt`. Health shows the AI cards. Leave it off for scenarios.js (it reads the local
  fake llama's prompt).
* `echo 77000 > $W/temp.txt`: the Pi temperature in millidegrees (heat guard + Health).
* The fake whisper answers `--help` like a current whisper.cpp; the options of the last run are in `$W/whisper_args.txt`.
* GET `/api/sensors` is what the Drive radar polls 4x a second.

## Browser check

```bash
cd /tmp/brightly_fake && cp ~/robotics-Brightly-/tools/dev/smoke.js . && node smoke.js
```
`smoke.js` (Playwright, preinstalled Chromium) opens every page, talks, wiggles the servos, runs a
look-around, opens `/ears` with Chromium's fake microphone, checks the phone layout (375 px: chat and page
drawers) and prints `ERRORS: none` when the pages have no script errors. Screenshots: `s_home.png`,
`s_settings.png`, `s_scan.png`, `s_ears.png`, `s_phone.png`.

`scenarios.js` checks whole stories (81 checks incl. 17 from session 10: driving on after an obstacle, range
check, tablet hears fast, suggestions on the tablet, Health cards; prints `FAILED: none`; screenshots `c_*.png`):
crisis colours in both looks, adding a person in the browser (needs a photo with one face), "who am
I?", forget, tablet ears Stop ↔ Settings ↔ reload, power OFF on the chat + ears page, the offline
banner (it stops and restarts `fake_llama.py`), the supervisor call (banner, Answer, Done), the
Conversations page and the labelled AI prompt (`fake_llama.py` saves the last prompt in
`$W/last_prompt.txt`), chat mic tap/tap, Drive → Speak exactly, touch driving (tap to go / hold),
natural voice failing and coming back (`$W/fake_mode` = `broken` makes the fake Piper fail), and
"moves only when asked" (stories don't move it). Start the fake robot **without** `FAKE_CLOUD=1` for it: with the fake
Gemini answering, the local fake AI and the fake whisper are not used, so `$W/last_prompt.txt` / `whisper_args.txt` are
stale or missing: the 3 "AI context" checks fail and the run stops with `ENOENT … whisper_args.txt` (seen in session 16;
a plain fake robot passes):
```bash
cd /tmp/brightly_fake && cp ~/robotics-Brightly-/tools/dev/scenarios.js . && FACE_JPG=/path/face.jpg REPO=~/robotics-Brightly- node scenarios.js
```

Handy: `echo '18 80 -1' > /tmp/brightly_fake/dist.txt` (obstacle in front),
`echo /path/face.jpg > /tmp/brightly_fake/camsrc` (a face in view),
`curl -s -u a:pw -H X-Brightly:1 -H Content-Type:application/json -d '{"text":"who am I?"}' localhost:8830/api/instruct`.

### Session 11 console checks

```bash
cd /tmp/brightly_fake && node ~/robotics-Brightly-/tools/dev/session11.js
```
33 checks (not at the same time as life_scenarios.py): no Checks & help tab, the School chatbot card (off / on keeps the
address, Test it), The room now, the crisis card + banner choices (a click decides), the Data tab (tiles, one chart per
measure, a gas alarm from `sensors.json`, an unplugged sensor, ranges, alarm levels, the Parts guide link), Settings
crisis plan / languages / smart behaviour. `FAILED: none`; screenshots `d_*.png`.

### Session 12 checks (photos, watching, tracking, chatbot routing)

```bash
FAKE_CLOUD=1 VENV=/tmp/cvenv MODELS=/tmp/models tools/dev/run_fake_robot.sh
```
```bash
python3 ~/robotics-Brightly-/tools/dev/session12.py FACE.jpg BLUE.jpg PLAIN.jpg
```
```bash
cd /tmp/brightly_fake && node ~/robotics-Brightly-/tools/dev/session12.js
```
`session15.py` (9 checks, needs `FAKE_CLOUD=1`; `touch $W/ai_unsure` makes the fake AI answer "I'm afraid I don't know" to school facts instead of `[SCHOOL]`, like the real one did): the chatbot is asked all the same (English and German), small talk / commands / the operator's question / chatbot off → not asked, `[SCHOOL]` → exactly one call, the prompt's rule wins over "say you don't know".

`session12.py` (35 checks, needs `FAKE_CLOUD=1`: the fake Gemini answers `[SCHOOL]` for library / fee / admission
questions when the prompt has the school rule): "take a photo" → Gallery, /photos/ serves only gallery files, a question
about photos is no command, caption / delete, "report me if u see blue thing" → a report + photo once, again after it
was gone, "stop reporting" → never again, voice ask → said out loud, console add / remove, "track faces or balls" with
Alive off → locks on the face, "stop tracking", 15 s / only real faces defaults, small talk without the chatbot, a
school fact → `[SCHOOL]` → one chatbot call, no emoji / title spoken, commands never to the chatbot. BLUE.jpg = a plain
picture with a blue box (e.g. 640×480 beige, a 90×100 blue square), PLAIN.jpg = the same without it. `session12.js`
(17, run after it): the Gallery tab (take, open, delete), watch list add / Stop reporting, Track / Stop tracking, the
robot mic card, the chatbot "when" choice, phone width. Screenshots `s12_*.png`. `fake_chatbot.py` now starts its
answers with an emoji title line like the real one.

## Life engine (head, greeting, following): whole stories in the fake world

```bash
cd /tmp/brightly_fake && python3 ~/robotics-Brightly-/tools/dev/life_scenarios.py /path/face.jpg
```
56 checks (incl. the Head position card and, since session 11, the crisis plan: asks the operator, countdown, decides,
"no need, I know the way" → left, timeout → search, "I'm hurt" → alert), prints `FAILED: none`. **The photo must be laid out like Lena's**: `fake_world.py` cuts x 35-74 %, y 31-80 %
of it as "the face". Session 10 used scikit-image's astronaut photo with the face moved there (any face photo: find the
face with YuNet, paste it at that spot on a grey canvas). The greet / follow checks depend on timing: run 2-3 times
before trusting a FAIL (old and new code both missed one now and then). Checks: servo set-up wizard + limits, greets a person at +20°, the head turns to them,
5 s without interest → watching again, the head follows them, talking = interest, "follow me" (refused while
moving by itself is off), catches up to ~1 m, turns the body when they go behind, "stop following",
"go back to your spot" (back within 0.5 m), crisis plan, power off/on, heat guard (75 / 79 / 72 °C).
`fake_world.py` writes `$W/world_state.json` (robot pose, person, where the camera points) for debugging.
The greet / "no interest" person stands at 2.3 m (session 13): the fake camera's faces read ~20 % too close after the
Camera check (2.0 m → 1.54 m), right on the 1.5 m "came close" line. Start the fake robot fresh for each run (the
suite leaves Brightly talking to the person), and stop a fake robot started from another checkout first
(`pkill -f <that checkout>/tools/dev/harness.py`): two hold the same port.

## Head turning to a person (session 13): no overshoot, no 10 s wander

```bash
cd /tmp/brightly_fake && python3 ~/robotics-Brightly-/tools/dev/head_track.py /path/face.jpg 20 90
```
Same fake world as `life_scenarios.py` (not at the same time). For each head speed (here 20 and 90 °/s, KK uses 20) a
person appears at +35°, -28° and +60°; it measures, from the first picture with them well inside it: how long until the
head is on them, how far it turned past them, and how often it turned back. Prints `FAILED: none`. Finding someone who
is outside the picture depends on where the look-around happens to point (random), so that time is printed, not checked.
Before session 13 a person at +60° with head speed 20 got 21.6° of overshoot; after it 0-4° in every run. At 90 °/s
the overshoot / turning back is printed but not checked: a fast look-around stops 0-12° past someone who came in from
the side. The test uses the `forget_where` life action (forget where it last saw someone; also ends a conversation)
between runs. Best on a freshly started fake robot (after `life_scenarios.py` it works since session 13, but a fresh
start gives clean numbers). Since session 16 someone first seen near the end of the 25 s still gets 10 s to be measured.

## Hearing (session 14)

```bash
python3 ~/robotics-Brightly-/tools/dev/hearing.py
```
No robot needed (fake mic, fake online AI, a fake whisper program, a fake `amixer`): the online AI's `LANG:` / `TEXT:`
answer, wake word + a lone "Rover", noise in every script, cutting sentences by sound time, the robot's own voice
dropped, clipping + mic volume, the online / whisper race, the listener end to end, languages, and (section 9, session
16) the voice check: made-up typing, desk taps, clicks, ringing taps and hiss are ignored, made-up vowels and words are
kept, "Only real voices" off lets them through. Prints `FAILED: none` (88 checks). The voice check's numbers were set on
real recordings (a speech sample and 154 ESC-50 clips: keyboard typing 0 of 23 written down, sentences 12 of 12 kept,
single words 18 of 21, mouse clicks 2 of 13, knocks 8 of 19); those recordings are not in the repository.

```bash
FAKE_CLOUD=1 VENV=/tmp/cvenv MODELS=/tmp/models BRIGHTLY_VOICE_RETRY_S=8 tools/dev/run_fake_robot.sh
```
```bash
python3 ~/robotics-Brightly-/tools/dev/session14.py
```
21 checks on the fake robot through the tablet's `/api/hear`: German heard by the fake online AI (`$W/say.txt` +
`$W/say_lang.txt`) and the German answer rule in the AI's instructions (`$W/cloud_prompt.txt`, written by the fake for
every chat question), Hindi answered, `gemini=chatbusy` (503 for chat, hearing works) → hearing stays online, Gemini down
→ whisper, a lone "Rover" in wake-word mode, the same sentence from two microphones answered once, the console's online
hearing card. Prints `FAILED: none`. Run it on a fresh fake robot (it switches `tablet_answer_all` off and on again).

## Session 16: control, Alive with a face, learning head

```bash
python3 ~/robotics-Brightly-/tools/dev/control_words.py
python3 ~/robotics-Brightly-/tools/dev/head_learn.py
```
No robot needed. `control_words.py` (13 checks, 67 head commands + 20 sentences that are not): which short sentences are
quick head commands in English / German / Hindi / Tamil ("look at the front", "schau nach links", "saamne dekho",
"munnadi paaru"), which go to the AI instead, the AI's action tags (`[LOOK:FRONT]`, `[PHOTO:me]` …) and that they are
never said. `head_learn.py` (18 checks): a simulated servo + camera where Settings are wrong (62° set, 28° real): the
head notes measure the real size, turns get better (no overshoot), a slow servo makes it wait longer after a turn, a
servo as fast as its estimate changes nothing, notes are saved and loaded, a Settings change starts again, a mirrored
camera only gives a warning, a walking person gives no measurement.

```bash
FAKE_CLOUD=1 VENV=/tmp/cvenv MODELS=/tmp/models tools/dev/run_fake_robot.sh
```
```bash
cd /tmp/brightly_fake && python3 ~/robotics-Brightly-/tools/dev/session16.py /path/face.jpg
```
About 6 minutes in the fake world (`FAKE_CLOUD=1`: the fake AI answers head / photo / watch requests in unusual words
with action tags, and once wrongly adds a wheel tag). 1: "turn your head to the right" / "look at the front" (held
there even with a face in the picture) / "look around again" / the AI path ("point your gaze at what's ahead of you",
"do your own thing with your head", "tip your noggin back" + a wheel tag: no wheel moves). 2: "take a selfie of me" and
"capture this moment with me" → a photo in the Gallery AND in the chat turn; "give me a shout whenever a cat walks in"
→ a watch rule; "call off all the lookouts"; a watch report as a chat turn with its photo. 3: 75 s with a face in view:
the head stays on them. 4: a voice from the tablet with no face in view → it sweeps and finds them at -55°. 5: head
notes in `/api/life`, "Forget" works. 6: fake_world restarted with `FAKE_SERVO_SCALE=1.6`: the head notes measure the
picture size by themselves (about 43 servo degrees, see HOW_IT_WORKS "The head learns"). Prints `FAILED: none`.

Fake world knobs (session 16, set in the environment of the script that starts `fake_world.py`): `FAKE_CAM_HFOV=50`
(the camera's real view; the robot's Settings may say otherwise), `FAKE_SERVO_SCALE=1.8` (the head turns 1.8x what
the servo says: wrong servo degrees). For the fake Arduino (`run_fake_robot.sh`'s environment): `FAKE_SERVO_SLOW=0.25`
(the servos move at a quarter of the speed the brain expects).

## Look-around without a robot

```bash
python3 ~/robotics-Brightly-/tools/dev/test_scan.py
```
Photo plan (no blind strip, no side photographed twice) and people merged by direction (someone in two photos counts
once). Prints `ALL OK`.

## Arduino sketch on the PC

```bash
bash ~/robotics-Brightly-/tools/dev/firmware_test/run.sh
```
Compiles the real `firmware/rover_motor/rover_motor.ino` with a fake Arduino layer (`Arduino.h`, `Servo.h`) and
and `Wire.h` (a fake MPU6050), with a fake DHT22 waveform, and checks 72 rules (servo limits, no jump on attach, a lost `;`
can't swallow `S`, watchdog, M, new pins, W travel, v4.2: rear guard, E line, DHT22 / MQ-135 / battery / MPU6050 /
encoders present or unplugged; v4.4: a DHT11 on D26). 89 checks, `ALL OK`.

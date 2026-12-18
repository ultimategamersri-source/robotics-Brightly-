# robotics-Brightly-

Brightly is a service and rescue rover (a talking guide in the spirit of a protocol droid, a helper in a crisis)
with three modes: institutional (web chatbot), standby (talks to and guides people, follows instructors)
and crisis (assists people, with a human support portal).

* Plan, hardware inventory and build order: [docs/PLAN.md](docs/PLAN.md)
* LLM layer with Gemini/NVIDIA key swap: [software/llm](software/llm)

## Install or update on the Pi (one block, keeps backups)

```bash
cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/main | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh
```
**Until session 12 is merged into `main`**, update from its branch instead (it has everything in `main` too):
```bash
cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/refs/heads/claude/amazing-hamilton-bs3a8j | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh
```

All commands (start, update, upload the Arduino code, checks): [docs/STARTUP_PROCEDURE.md](docs/STARTUP_PROCEDURE.md).

Then start the robot with `~/start_rover.sh` (it runs `rover_brain.py --vision --portal`) and open
`http://<pi-ip>:8000` on a phone or laptop on the same Wi-Fi. Status and what was tested: [docs/HANDOFF.md](docs/HANDOFF.md).

One-time extras (face recognition, camera servos, instant robot voice):

```bash
bash ~/robotics-Brightly-/tools/pi/get_face_models.sh
```
```bash
sudo apt install -y python3-gpiozero python3-lgpio espeak-ng
```

## What's new (session 12)

* **USB microphone:** finds the mic by itself, learns the room's noise (a quiet mini mic works), answers everything it
  hears; Settings → Robot's own microphone shows the loudness and why something was ignored.
* **School chatbot only when Brightly doesn't know** (fewer calls, KK's tokens); no emojis or titles are spoken.
* **Watching people:** 15 s after the hello, and only real faces (not a body or a poster).
* **"Report me if you see a blue thing"** until "stop reporting"; **"track faces or balls"**; **"take a photo"** →
  the new **Gallery** tab (photos, what it watches for, tracking).
* **Sketch v4.4:** the DHT11 also works on D26. Parts guide §13: where every new part goes.

## What's new (session 11)

* **Steady for photos:** "remember my face", the people photos and "what do you see" keep the head still on the person
  (no glances, no hello). While a customer talks it keeps face contact.
* **Separate conversations:** a customer only sees their own conversation ("what did I ask last?" = their question);
  the operator sees everything.
* **School chatbot:** Dashboard → School chatbot: the school's own chatbot service answers customers' school questions;
  switch it off / on any time (the address stays saved), **Test it**. Robot / room questions stay with Brightly.
* **Languages:** hears any language with the multilingual whisper model, answers in the same language
  (Settings → Languages; download blocks in STARTUP_PROCEDURE §4).
* **Crisis plan:** asks the operator how to proceed (Dashboard card + banner buttons, countdown); no answer → it searches,
  asks each person "are you all right?", guides them to the exit, leaves those who say "no need, I know the way", and
  reports anyone hurt with where they are.
* **Smart behaviour:** greetings that fit the day and the person, a picture of who is in the room (Dashboard "The room
  now"), steps into a heated argument like a calm adult, stays quiet when people talk to each other, offers help to
  someone waiting, gives advice like a person (Settings → Smart behaviour).
* **Sketch v4.2 + Data tab:** rear distance (no reversing into things), temperature / humidity, smoke / gas, battery
  V + %, tilt + bumps, wheel encoders. Where to fit them: PARTS_GUIDE "Where to fit the new sensors".
* The Checks & help tab is gone: guides are in Settings → **Guides** (the test sheet too).

## What's new (session 10, later): the head

* **Sketch v4.1** (upload once more, STARTUP_PROCEDURE §3): **Turn range** per servo, for SG90s that turn only ~60°
  each way. The front and the lowest point stay where they are.
* **Settings → Camera servos → Head position:** move the head with arrows, then "This is the FRONT / STRAIGHT AHEAD /
  LOWEST point"; sliders for how far, **head speed** (slower, normal 90°/s) and turn range; Full left / right / up tests.
  Brightly's own head moves pause while you adjust it.
* **Alive:** looks over the whole range and up / down (the upper servo moves much more), keeps a face a little above
  the middle of the picture, smoother.
* **Look around:** photos one picture-width apart and no side photographed twice; someone seen in two photos is
  counted once (and the vision AI is told so).

## What's new (session 10): cooler, faster hearing, honest health

* **Heat:** Brightly watches less from 75 °C and rests the camera from 79 °C (the Pi slows itself down at 80 °C).
  Health → **What uses the processor** shows which program makes the heat; the temperature line keeps the last hour.
* **Hearing ~3x faster:** whisper no longer works through a 30-second window with 5 guesses for a 2-second sentence.
  The tablet shows what it heard as soon as it's ready, the answer follows. Health → Speech-to-text shows the time.
* **Tablet ears:** customers get "Tap to ask" questions there (the operator chat keeps only operator commands).
* **AI health:** a card per AI (Gemini / NVIDIA / offline): **DOWN** with the reason (e.g. "server error 503, busy:
  high demand"), and nobody waits for a dead Gemini any more (skipped and re-checked in the background).
  **Test the AI now** button on Health.
* **Driving:** holding an arrow goes on by itself when the obstacle is gone (it used to stay stopped), Wi-Fi hiccups
  under 1 s no longer stop it, the Drive radar updates 4 times a second, and a sensor range shorter than the stop
  distance is refused.
* **OLED:** new driver (one transfer per screen area, retries, heals itself every 10 s), Health → OLED face, and
  `python3 ~/brightly_oled.py doctor` has a wire test.

## What's new (session 9, later): Brightly comes alive

* **Arduino sketch v4.0 (Mega):** new ultrasonic pins (front D3/D4, left D22/D23, right D11/D12), the two
  **SG90 camera servos on the Mega** (D30 lower = left/right, D31 upper = up/down) with limits the Arduino
  enforces (±90°, never below the mark: the camera cable is safe), smooth wheel speeds for following.
  Upload: [docs/STARTUP_PROCEDURE.md §3](docs/STARTUP_PROCEDURE.md) (needs `arduino-cli lib install Servo` once).
* **Servo set-up wizard:** Settings → Camera servos (horns off, centre, check directions, horns on at the front
  and the mark, straight ahead).
* **It sees people** (Coral: whole people; faces with "is looking at me") many times a second, and the head keeps
  **face contact**. The Dashboard draws a box around everyone it sees.
* **Behaviour** (Settings → Behaviour): says "Hi, hello there! Do you require any help?", waits 5 s for interest,
  helps / follows / goes back to its spot and watches for the next person; **"follow me"**, "stop following",
  "go back to your spot", "this is your spot", "stay here"; crisis mode: looks around and calms people down.
  Driving by itself is **off** until you switch it on (test with the wheels lifted).
* Lively: glances, curious looks, nods, OLED moods (curious, sleepy, focused, caring) and eyes that follow you.
* Learn how it all works: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## What's new (session 9)

* **New Brightly logo** everywhere (chat picture, tab icon) and a **new animated tablet face** drawn from
  it: headset robot with orbit ring and sparkles; eyes, mic, ring and mouth follow listening / hearing /
  thinking / talking / off / crisis.
* **People at the robot are customers:** what the tablet or the robot's microphone hears is labelled
  [Customer] for the AI, with front-desk rules (short answers, one question back if unclear, offer to
  guide or call a person, never invent facts). The console says "Customer".
* **OLED face** (`brightly_oled.py`): 11 emotions on a 128×64 I2C OLED, following the robot. Wiring and
  setup: [docs/PARTS_GUIDE.md §12](docs/PARTS_GUIDE.md). One-time: `sudo raspi-config nonint do_i2c 0`
  and `sudo apt install -y i2c-tools python3-pil`.

## What's new (session 7)

* **Chat mic: tap to talk, tap again to stop** (no more holding). Same on Drive → Speak exactly.
* **Driving on touch screens:** "Tap to go" (tap = go, tap again or STOP = stop, auto-stop after 15 s)
  or "Hold"; real touch events, a little buzz on each press.
* **Drive → Speak exactly:** type or say words (or tap a phrase) and the robot says them exactly.
* **Every conversation is noted** (Conversations page, kept 90 days): visitor / operator / Brightly lines.
  The AI now knows who said what (visitor at the robot or operator at the console) and uses the whole
  conversation; it **moves only when asked** (stories like "I saw a dog turn left" no longer move it).
* **"I want to see the supervisor"**: the robot answers politely and the console rings with a banner;
  press Answer and type: the robot says your words. Done closes it.
* **Voice:** a failed natural voice now says why and what to do, and comes back by itself (tries
  every 2 minutes). Voice doctor in PuTTY: `python3 ~/brightly_voice_test.py --play`.
* Test list rebuilt for a fresh run: 74 checks in 13 groups (now 93 in 15 groups) ([docs/TEST_SHEET.md](docs/TEST_SHEET.md)).

## What's new (console v5, session 6)

* **New look:** page tabs on the left (navy), a **Dashboard** with four number tiles, the **live
  camera as the big screen**, robot status, CPU temperature, activity-today chart, recent activity and
  the people it knows. **Night look** button at the bottom of the tabs (remembered per device).
* **Chat with Brightly** on the right, with the Brightly picture: typed or spoken (hold the mic),
  Ask / Say exactly, suggestions, and everything said to the tablet shows up live. On phones and
  small tablets it opens from the round Brightly button (bottom right).
* Session 5 features (voice test, tablet ears 24 h, face recognition, servo look-around) are in the
  [handoff](docs/HANDOFF.md) and the [parts guide](docs/PARTS_GUIDE.md) (sections 10 and 10b).

## The console (portal)

Page tabs on the left (☰ on a phone), chat on the right, Power ON/OFF and Standby/Crisis always at the top:

* **Dashboard:** numbers (people, talks today, facts, places), the live camera, robot status, CPU temperature,
  activity today, recent activity, people it knows.
* **Drive:** camera, arrows (tap = small step, hold = keep moving), obstacle sensor view, what the Arduino says, 🎤 Mic check.
* **Map & guide:** floor plan (2D/3D, editable), "take someone to…", robot position, calibration, GPS.
* **Teach:** what it knows (short-term conversation, long-term facts), how it talks (personalities), people (faces).
* **Look around:** the camera servos scan the room; photos per direction, AI description, history.
* **Conversations:** every conversation noted on the robot (who said what), search, supervisor calls.
* **Data:** the sensors (sketch v4.2): tiles, one chart per measure, where each sensor plugs in, alerts, alarm levels.
* **Health**, **Logs**, **Settings** (voice + Test the voice, tablet ears, people, camera servos, robot microphone,
  crisis plan, languages, smart behaviour, **Guides**: startup procedure, parts guide, test sheet).

Guides: [docs/WIRING_CARDS.md](docs/WIRING_CARDS.md) (one card per part: which wire to which pin) ·
[docs/PARTS_GUIDE.md](docs/PARTS_GUIDE.md) (where to plug every part, pin maps) ·
[docs/TEST_SHEET.md](docs/TEST_SHEET.md) (printable test list) · [docs/VOICE_INTEGRATION.md](docs/VOICE_INTEGRATION.md) (voice, microphones).

## First-time hardware setup

**Arduino:** flash `firmware/rover_motor/rover_motor.ino` (v3: motors + 3 ultrasonic sensors; pin map in
docs/PARTS_GUIDE.md). Wheels off the ground, Serial Monitor 9600 "No line ending": `?`, `T` (wheel test), `F` (stops by
itself after ~1 s), `D` lines = distances. **Drive from the Pi:** `python3 ~/rover_controller.py` (`D` shows distances).
**AI keys:** export `GEMINI_API_KEY` / `NVIDIA_API_KEY` (and model names) in `~/.bashrc` or put them in
`software/llm/.env`; check with `cd software/llm && python3 -m brightly_llm --both "hi"`.
**GPS (optional):** see `brightly_gps.py` for the wiring (Pi pins 1, 6, 8, 10) and the raspi-config step.

## Quick start (LLM layer)

```bash
cd software/llm
cp .env.example .env        # put your keys in .env; it is git-ignored
python3 -m unittest -v      # offline tests, no keys needed
python3 -m brightly_llm --both "Say hello"   # checks each key on its own
python3 -m brightly_llm "Where is the library?"
python3 -m brightly_llm --status
```

In code:

```python
from brightly_llm import from_env, load_dotenv, AllProvidersFailed
load_dotenv()
llm = from_env()
try:
    r = llm.ask("Where is room 12?", system="You are Brightly, a helpful robot.")
    print(r.text, r.provider)
except AllProvidersFailed:
    print("No internet: use offline script")
```

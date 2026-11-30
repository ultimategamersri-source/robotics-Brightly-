# robotics-Brightly-

Brightly is a service and rescue rover (a talking guide in the spirit of a protocol droid, a helper in a crisis)
with three modes: institutional (web chatbot), standby (talks to and guides people, follows instructors)
and crisis (assists people, with a human support portal).

* Plan, hardware inventory and build order: [docs/PLAN.md](docs/PLAN.md)
* LLM layer with Gemini/NVIDIA key swap: [software/llm](software/llm)

## Install or update on the Pi (one block, keeps backups)

```bash
cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/claude/gallant-knuth-l20x3a | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh
```

Then start the robot with `~/start_rover.sh` (it runs `rover_brain.py --vision --portal`) and open
`http://<pi-ip>:8000` on a phone or laptop on the same Wi-Fi. Status and what was tested: [docs/HANDOFF.md](docs/HANDOFF.md).

One-time extras (face recognition, camera servos, instant robot voice):

```bash
bash ~/robotics-Brightly-/tools/pi/get_face_models.sh
```
```bash
sudo apt install -y python3-gpiozero python3-lgpio espeak-ng
```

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
* **Health**, **Logs**, **Settings** (voice + Test the voice, tablet ears, people, camera servos, robot microphone,
  crisis options), **Checks & help** (59-step test list saved on the robot, and the guides).

Guides: [docs/PARTS_GUIDE.md](docs/PARTS_GUIDE.md) (where to plug every part, pin maps) ·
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

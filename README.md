# robotics-Brightly-

Brightly is a service and rescue rover (a talking guide in the spirit of a protocol droid, a helper in a crisis)
with three modes: institutional (web chatbot), standby (talks to and guides people, follows instructors)
and crisis (assists people, with a human support portal).

* Plan, hardware inventory and build order: [docs/PLAN.md](docs/PLAN.md)
* LLM layer with Gemini/NVIDIA key swap: [software/llm](software/llm)

## Install or update on the Pi (one block, keeps backups)

```bash
cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/claude/practical-wozniak-pm2xy4 | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh
```

Then start the robot with `~/start_rover.sh` (it runs `rover_brain.py --vision --portal`) and open
`http://<pi-ip>:8000` on a phone or laptop on the same Wi-Fi. Status and what was tested: [docs/HANDOFF.md](docs/HANDOFF.md).

## The console (portal)

* **Top bar:** power ON/OFF (off = no moving, talking or obeying), mode **Standby** (answers & guides) or
  **Crisis** (rescue operations: calm personality, looks for people, red theme), internet and GPS status.
* **Control:** camera, hold-to-drive (stops 0.6 s after release), instruct by voice or text, say exact words, telemetry.
* **Map & guide:** 2D floor plan you can edit (walls, places, home spot) and a 3D view; "Guide to" buttons;
  the robot's position from its motor commands; GPS panel; calibration. "Take me to the office room" by voice
  or text plans a route and drives it, on the map and on the real robot.
* **Brain:** edit the personality prompt for each mode; see exactly what is sent to the AI; natural or instant voice.
* **Memory:** facts the robot uses when answering; also "Rover, remember that ..." / "forget ...".
* **Logs:** everything heard, said, seen and done, saved on the Pi; after a disconnect it shows what you missed.
* **Tablet ears** (`/ears`): a tablet on the robot listens hands-free for "Rover, ...".

## First-time hardware setup

**Arduino:** flash `firmware/rover_motor/rover_motor.ino` (pins at the top must match the wiring; remove the
ENA/ENB jumpers). Wheels off the ground, Serial Monitor 9600 "No line ending": `?`, `T` (wheel test), `F` (stops by
itself after ~1 s). **Drive from the Pi:** `python3 ~/rover_controller.py`.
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

# robotics-Brightly-

Brightly is a service and rescue rover (a talking guide in the spirit of a protocol droid, a helper in a crisis)
with three modes: institutional (web chatbot), standby (talks to and guides people, follows instructors)
and crisis (assists people, with a human support portal).

* Plan, hardware inventory and build order: [docs/PLAN.md](docs/PLAN.md)
* LLM layer with Gemini/NVIDIA key swap: [software/llm](software/llm)

## Get it running (in this order)

**1. Flash the Arduino** (Uno or Mega). Open `firmware/rover_motor/rover_motor.ino` in the Arduino IDE, pick your board and port, and upload.
Check the pin numbers at the top match your wiring, and that the ENA/ENB jumpers on the L298N are removed.
With the **wheels off the ground**, open the Serial Monitor at 9600 baud with "No line ending" and type:
`?` (status), `F` (forward: it should stop by itself after about 1 s, which is the auto-stop), `3F`, `L`, `R`, `B`, `S`.
If one side spins backwards, set `INVERT_LEFT` or `INVERT_RIGHT` to `true`.

**2. Drive from the Pi.** `git pull`, then run `python3 rover_controller.py`. Now `F` keeps going (the Pi sends keep-alives) until you type `S`.
Press Ctrl+C while it moves: it should stop within 1 s. If the port isn't found, check `ls /dev/ttyACM* /dev/ttyUSB*`
(clone boards show up as `ttyUSB0`) and change `SERIAL_PORT`.

**3. Add your keys.** `cp software/llm/.env.example software/llm/.env`, put your NVIDIA and Gemini keys in it, then:
`cd software/llm && python3 -m brightly_llm --both "hi"`. Both should print a reply.

**4. Run the brain.** Start llama-server as you do now, then run `python3 rover_brain.py --vision` from the repo folder.
Each reply shows which LLM answered (`[LLM: gemini]`). Turn off Wi-Fi and ask again: it should fall back to the local model.

**5. Support portal (phase 4).** Run the brain with `--portal` (or `python3 brightly_portal.py` on its own),
then open `http://<pi-ip>:8000` on a phone or laptop on the same Wi-Fi (`hostname -I` shows the IP).
Log in with any user name and the password in `PORTAL_PASSWORD` (a random one is printed if unset).
You get the live camera, hold-to-drive buttons (W A S D / arrows; releasing or closing the tab stops the rover),
a "say this" box, "what do you see", and telemetry. LAN only for now; no internet exposure yet.
The **Instruct** box and 🎤 mic send commands to the robot's brain; the mic needs `https://<pi-ip>:8443`.
Voice, the ESP32 microphone and where Sriram's parts go: [docs/VOICE_INTEGRATION.md](docs/VOICE_INTEGRATION.md).
The **Logs** tab shows everything the robot heard, said, saw and did (saved in `~/brightly_logs`), and a red
banner appears within ~5 s if the internet drops; the brain then answers with the local model at once.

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

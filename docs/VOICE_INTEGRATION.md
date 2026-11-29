# Voice and Sriram's parts: where each one plugs in

Written 2026-11-28. What is **ready** has been tested on a PC with fake hardware. Nothing in this
file has run on the real Pi or ESP32 yet.

## The idea in one picture

```
 OPERATOR (phone / laptop)                      ROBOT
 ─────────────────────────                      ─────────────────────────────────────────────
 portal  http://<pi>:8000                        ESP32-S3 + INMP441 mic  ──UDP 5005──┐
   🎤 Hold  ──WAV──►  /api/listen ─┐              (or a USB mic on the Pi)           │
   [type]   ─────►   /api/instruct │                                                  ▼
                                   ▼                                         brightly_ears.py
                         brightly_ears.transcribe()  ◄── whisper.cpp ──►  loudness detector
                                   │                     (offline)         + wake word "rover"
                                   ▼                                                  │
                    rover_brain.handle_instruction(text)  ◄──────────────────────────┘
                     quick command  ─or─  LLM (Gemini → NVIDIA → local Qwen)
                                   │
                      motors (Uno) · voice (Piper) · vision (Coral)
```

Every instruction, typed in PuTTY, typed in the portal, spoken into the portal, or heard by
the robot's own mic, goes through **one function**: `handle_instruction()` in `rover_brain.py`.

## Part 1: operator voice in the portal (ready now)

| Piece | File | Status |
|---|---|---|
| "Instruct the robot" box + 🎤 Hold button | `brightly_portal.py` | tested with a fake mic |
| Speech to text on the Pi (whisper.cpp, offline) | `brightly_ears.py` → `transcribe()` | tested with a fake whisper |
| Brain hook | `tools/pi/patch_instruct.py` adds `handle_instruction()` | tested |

* Browsers only allow a microphone on "secure" pages. The portal is plain `http://<pi-ip>:8000`, so on
  each device that should use its mic (phone, laptop, tablet) set Chrome's flag once:
  `chrome://flags/#unsafely-treat-insecure-origin-as-secure` → Enabled → `http://<pi-ip>:8000` → Relaunch.
  The portal's **Talk → 🎤 Mic check** says exactly what is wrong (flag, permission, no mic, speech-to-text)
  and records a 3-second test. (The old self-signed https on :8443 is now off by default: it only
  showed a warning / blank page on the tablet.)
  everything except the mic.
* The operator does **not** need to say the wake word; the portal mic always means "instruction".
* Needs a whisper model on the Pi. Check with `python3 ~/brightly_ears.py file /dev/null`
  (first line says `whisper: ok (...)` or what is missing). Get one with:
  `cd ~/whisper.cpp && sh ./models/download-ggml-model.sh base.en`
  (`tiny.en` is faster but makes more mistakes).

## Part 1b: tablet ears (KK's choice, no extra hardware)

A tablet mounted on the robot opens **`http://<pi-ip>:8000/ears`** in **Chrome** and taps **Start listening**.
Its microphone becomes the robot's ears, hands-free: the page finds speech by loudness (sensitivity
slider), sends each sentence to the Pi (`/api/hear`), whisper.cpp turns it into text, and only
sentences with the wake word ("Rover, ..." / "Brightly, ...") go to the brain. While the robot is
talking (and 0.7 s after) it doesn't listen; when the robot is switched OFF it ignores everything.

**One-time Chrome setting (instead of a certificate):** browsers only allow microphones on "secure"
pages. The self-made certificate on :8443 showed a security screen on the tablet, so instead:
`chrome://flags/#unsafely-treat-insecure-origin-as-secure` -> Enabled -> type `http://<pi-ip>:8000`
-> Relaunch. The ears page shows these steps itself. Samsung Internet doesn't have this setting.
If the Pi's IP changes, update the flag (or reserve the IP in the router).

Tested with Chromium's fake microphone; not yet on the real tablet.

## Part 2: the robot's own ears (Sriram's ESP32-S3 + INMP441, optional now)

| Sriram's part | What it does for Brightly | Connects to | Code |
|---|---|---|---|
| **INMP441 mic** | the robot hears people | ESP32-S3: WS→GPIO 4, SCK→GPIO 5, SD→GPIO 6, L/R→GND, VDD→3.3 V (same pins as `jarvissriramcode.ino`) | `firmware/esp32_ears/esp32_ears.ino` (written, untested) |
| **ESP32-S3** | sends the mic audio to the Pi over Wi-Fi (UDP port 5005) | home Wi-Fi | same sketch: fill in Wi-Fi name, password, Pi IP |
| — | Pi side: finds speech, wake word, whisper, sends the command to the brain | Pi | `brightly_ears.py`, switched on in Portal → Settings → Robot's own microphone → ESP32 |
| MAX98357A amp | not needed now (the Pi's speaker talks) | — | could give the ESP32 its own voice later |

Steps when you have the parts:
1. Wire the INMP441 to the ESP32-S3 as above.
2. Open `firmware/esp32_ears/esp32_ears.ino`, put in your Wi-Fi name, password and the Pi's IP
   (`hostname -I`). Board "ESP32S3 Dev Module", upload. Serial Monitor at 115200 should show
   `connected` and `mic peak …` every 2 s (bigger numbers when you talk).
3. On the Pi: `python3 ~/brightly_ears.py udp` — say "Rover, turn left". It prints what whisper
   heard and `>>> would send to the brain: 'turn left'`. Nothing moves in this test.
   * Nothing detected? Lower the threshold: `EARS_THRESHOLD=400 python3 ~/brightly_ears.py udp`
     (or raise `GAIN` in the sketch). Triggers on noise? Raise it to 1500.
4. Then Portal → Settings → Robot's own microphone → **ESP32 + INMP441** (no restart needed).

Rules built in: only sentences containing **"rover"** or **"brightly"** are obeyed (change with
`EARS_WAKE`); the ears ignore sound while the robot is talking and for 0.7 s after, so it doesn't
obey its own voice; clips with less than 0.25 s of loud sound (bumps, clicks) are dropped.

**No ESP32 yet?** Any cheap USB microphone works the same way: plug it into the Pi, find it with
`arecord -l`, then `EARS_USB_DEVICE=plughw:<card>,0 python3 ~/brightly_ears.py usb`, and use
Portal → Settings → Robot's own microphone → **USB microphone** with that device name (see docs/PARTS_GUIDE.md part 3).

## Part 3: Sriram's other parts (not started, suggested places)

| Part | Use in the robot | Best place | Why there |
|---|---|---|---|
| **HC-SR04** ultrasonic | refuse to drive forward into something closer than ~25 cm | **Uno** (Trig → D12, Echo → D11, 5 V, GND) | the stop happens in the motor board itself, even if the Pi, Wi-Fi or the operator is slow |
| **MPU6050** tilt sensor | "I have tipped over / been hit" alarm in crisis mode | ESP32-S3 (I2C SDA/SCL) or Uno A4/A5 | report to the portal telemetry |
| **DHT22** temp/humidity | heat in the room (fire) on the portal | ESP32-S3 | slow sensor, telemetry only |
| **MQ-135** gas | smoke/air quality **trend** (not real ppm: it is not calibrated) | ESP32-S3 analog pin | telemetry only, show as "relative" |
| (not Sriram's) battery voltage divider | real battery % on the portal | Uno A0 via 100 kΩ / 33 kΩ divider | portal says "not measured" today |

## Tomorrow (2026-11-29): what to build, in order

1. **Install today's update** (the paste block in the chat: `brightly_ears.py`, new portal,
   `patch_instruct.py`), get a whisper model, restart with `~/start_rover.sh`.
2. **Test the operator mic**: set the Chrome flag on your phone (above), open `http://<pi-ip>:8000` → Talk → Mic check,
   hold 🎤, say "move forward". Check how long whisper takes (shown after the reply).
3. **Coral + vision**: Coral in a blue USB 3 port, press "What do you see?". If it still sees
   nothing, the page now says why.
4. **Power**: official 5.1 V 3 A supply for the Pi (or a 5 A buck converter from the battery).
   The portal shows "Pi power" in red while it is too low.
5. **Tablet ears**: Chrome flag on the tablet, open `http://<pi-ip>:8000/ears`, Start, say
   "Rover, move forward". Adjust the sensitivity slider so the bar crosses the orange line only
   when someone talks. (ESP32 + INMP441 is optional now.)
6. **Next code I can write once you say go**: HC-SR04 front stop on the Uno, battery voltage on
   the portal, extra quick commands (`forward`, `backward`, `left`, `right`), then the mode state
   machine (institutional / standby / crisis).

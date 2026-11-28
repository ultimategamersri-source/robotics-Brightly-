# Brightly rover: inventory and build plan

## 1. What is in the repo today

As of 2026-11-28 the repo had one commit with only a two-line `README.md`.
The two code files from Sriram (ESP32 + sensors) are **not in the repo yet**, so they
could not be reviewed. Once they are pushed, this section should list:

| File | Owner | Runs on | Needs hardware | Testable now? |
|------|-------|---------|----------------|---------------|
| _(Sriram file 1)_ | Sriram | ESP32 | his sensors | No, until his parts are back |
| _(Sriram file 2)_ | Sriram | ESP32 | his sensors | No, until his parts are back |
| `software/llm/` | KK | Pi 4B or any PC | internet only | **Yes** |

## 2. Hardware

**KK has:** Raspberry Pi 4B, 4x4 chassis with 4 motors, Arduino Uno, Arduino Mega, L298N motor driver.

**Sriram has (unavailable for now):** ESP32 and sensors.

**Not on either list yet, but the modes need them:**

| Part | Needed for |
|------|-----------|
| Camera (Pi Camera Module or USB webcam) | support portal video |
| USB microphone + small speaker | talking in standby and crisis mode |
| Battery for the motors (e.g. 2S/3S Li-ion, 7.4 to 11.1 V) and a separate 5 V 3 A supply for the Pi | running untethered |
| GPS module (e.g. NEO-6M/NEO-M8N) | sharing location in crisis mode |
| Distance sensors (ultrasonic HC-SR04 or ToF) | stopping before obstacles; may be in Sriram's kit |

Wiring rules that save boards:
* One L298N has two channels, so wire the two left motors together on channel A and the two
  right motors on channel B (skid steering). It drops about 2 V, so a 7.4 V pack gives roughly 5 V at the motors.
* Never power motors from the Pi or the Arduino's 5 V pin. Join all grounds (battery, L298N, Arduino).
* Connect Pi to Arduino over USB serial. This avoids the 3.3 V (Pi) vs 5 V (Arduino) level mismatch on GPIO.

## 3. Build order (each phase uses only KK's hardware unless marked)

**Phase 0: LLM brain (done in this PR, no hardware).**
`software/llm` talks to Gemini and NVIDIA and swaps keys automatically. Test on a laptop, then on the Pi.

**Phase 1: Pi bring-up.**
Raspberry Pi OS 64-bit, SSH, Wi-Fi, Python venv, clone repo, run `python -m brightly_llm --both`.
Add mic + speaker when available: speech-to-text and text-to-speech around the LLM, giving a talking robot on a desk.

**Phase 2: Drive base (Mega + L298N + motors).**
Arduino Mega sketch that accepts simple serial commands from the Pi (for example `D,<left>,<right>` with -255..255)
and stops the motors on its own if no command arrives for 500 ms. That watchdog matters most:
if the Pi or the network hangs, the rover stops. Test with the wheels off the ground first.

**Phase 3: Local support portal (on the Pi, LAN only).**
A small web server on the Pi: drive buttons/joystick, telemetry (mode, motor commands, LLM provider status
from `FailoverLLM.status()`, Wi-Fi strength, CPU temperature), and a talk box that makes the robot speak what the operator types.
Video added once a camera is attached. This is the core of the human support portal.

**Phase 4: Modes.**
A mode state machine on the Pi:
* *Institutional:* the robot's LLM backs the chatbot on the two school sites. Needs a small HTTP API on the Pi or a cloud host.
* *Standby:* voice conversation, giving directions, and following instructor commands.
* *Crisis:* calm scripted guidance that works with no internet, LLM when available, and a human operator through the portal.

**Phase 5: Portal over the internet and handover.**
Expose the portal securely from outside the LAN (Tailscale or Cloudflare Tunnel, with login).
Implement the handover between human and robot control (see open questions).

**Phase 6 (needs Sriram's parts): sensors and autonomy.**
ESP32 sensor readings into telemetry, obstacle stop, GPS location sharing, then waypoint driving.

## 4. LLM key-swap client (`software/llm`)

* Keys come only from `NVIDIA_API_KEY` and `GEMINI_API_KEY` (env or a git-ignored `.env`). They are never logged or shown in `status()`.
* Providers are tried in `LLM_PROVIDER_ORDER` (default `gemini,nvidia`).
* On failure a provider "rests": 429 for Retry-After or 60 s, bad key for 1 hour, server/network errors for 15 s. Calls go to the next provider meanwhile.
* Optional daily caps (`GEMINI_DAILY_LIMIT`, `NVIDIA_DAILY_LIMIT`) swap before a free tier is used up; counts can persist across restarts (`BRIGHTLY_LLM_STATE`).
* If everything fails (no internet), it raises `AllProvidersFailed` so crisis mode can fall back to scripted offline speech.
  An optional local model (`LOCAL_LLM_BASE_URL`, e.g. Ollama) can be the last provider; that path is untested.
* Standard library only; no pip install needed.

Verified: 14 offline tests pass. A live call to Gemini with a fake key confirmed it reports bad keys as
HTTP 400 `API_KEY_INVALID`, which the client treats as a bad key. The NVIDIA endpoint could not be reached
from the build machine, so NVIDIA has only been tested against its documented OpenAI-compatible format.
Default model names (`gemini-2.5-flash`, `meta/llama-3.1-8b-instruct`) are configurable in case they get retired.

## 5. Open questions for KK

1. Can you push Sriram's two files so they can be reviewed?
2. Do you have a camera, mic/speaker, GPS module and motor battery, or should they go on a shopping list?
3. Handover: which way does control pass? Reading A: a human drives via the portal while the robot has no GPS fix,
   and once GPS is shared the robot takes over autonomously. Reading B: the robot works alone until signal returns,
   then a human can take over. The plan assumes A.

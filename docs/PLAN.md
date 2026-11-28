# Brightly rover: inventory and build plan

## 0. Urgent: secrets exposed in a public repo

`jarvissriramcode.ino` (lines 43 to 46) has a real **Gemini API key**, a **home Wi-Fi name and password**,
and a **Google Apps Script URL** hard-coded, and this repo is **public**. Anyone can copy them.

1. Revoke that Gemini key in Google AI Studio and make a new one (deleting the file is not enough, because git history keeps it).
2. Change that Wi-Fi password if it is a real network.
3. Treat the Apps Script URL as public: anyone with it can read and write that Google Sheet's memory tabs.
4. From now on keep secrets in a git-ignored file. For the ESP32, use a `secrets.h` listed in `.gitignore`.

`Interplanetary_Rover_Steering_Fixed (1)sriramcode.ino` also has the ESP32's own hotspot password (`password123`). That one is low risk but should be changed.

## 1. What is in the repo

| File | Owner | Runs on | What it does | Testable now? |
|------|-------|---------|--------------|---------------|
| `rover_brain.py` (875 lines) | KK | Pi 4B | ROVER-1 v6.0. Typed commands go through instant "quick commands" first (stop, turn left, volume...), and anything else goes to a **local llama.cpp server** (`localhost:8080`). The reply carries a tag like `[CMD:NORMAL:F:1.5]` that drives the Arduino. Speaks with **Piper TTS** and runs Coral vision on "what do you see". | **Yes** |
| `rover_controller.py` | KK | Pi 4B | Manual serial driver: sends `F B L R S` and speed `1`..`9` to the Arduino on `/dev/ttyACM0` at 9600 baud. | **Yes** |
| `vision_worker.py` | KK | Pi (Coral env) | Takes one photo with `rpicam-still`, runs SSD MobileNet v2 (COCO) on the **Coral Edge TPU**, prints JSON labels. | **Yes** |
| `vision_live.py` | KK | Pi with a display | Live `rpicam-vid` stream with detection boxes drawn. | **Yes** |
| `test_vision.py` | KK | Pi | Camera + Coral smoke test (picamera2 + tflite-runtime). | **Yes** |
| `Interplanetary_Rover_Steering_Fixed (1)sriramcode.ino` | Sriram | ESP32-S3 | Its own Wi-Fi hotspot with a 3D dashboard. It drives an L298N directly and streams IMU, temperature/humidity, gas and sonar telemetry (server-sent events). It has a 600 ms stop-if-silent failsafe. | **No**, needs his board and sensors |
| `jarvissriramcode.ino` | Sriram | ESP32-S3 | "Jarvis" voice assistant using the Gemini Live API over WebSocket, with an INMP441 mic and MAX98357A speaker. Tools: appliances, Google-Sheet memory, web search, news, weather, gold rate and music. | **No**, needs his board, mic and amp |
| `software/llm/` | new | Pi or any PC | Gemini/NVIDIA client with automatic key swap (section 4). | **Yes** |

**Missing:** the Arduino sketch that `rover_brain.py` and `rover_controller.py` talk to. Please push it, so the
serial protocol and motor pins can be checked and a stop-if-silent failsafe added.

## 2. Hardware

**KK has, judging by the code:** Raspberry Pi 4B, Pi camera (CSI, uses `rpicam-*`), Google Coral USB Edge TPU,
a speaker on a USB/sound card (ALSA card 2), an Arduino (Uno or Mega) on USB, the L298N, and the 4x4 chassis with motors.
**No microphone yet**, so for now commands are typed.

**Sriram's (not available):** ESP32-S3, DHT22 temperature/humidity, MQ-135 gas sensor, MPU6050 IMU,
HC-SR04 ultrasonic, INMP441 I2S mic, MAX98357A I2S amp.

**Still unknown:** GPS module (none of the files use one) and the motor battery.

Things in the code worth knowing:
* There are two drive paths: Pi to Arduino to L298N (KK's), and the ESP32 driving an L298N directly (Sriram's). Use KK's for now.
  Later the ESP32 can be the sensor board only and report to the Pi.
* In `rover_brain.py`, a move with `SECS=0` ("keep going") runs until another command arrives. If the Pi script crashes, the motors keep going,
  unless the Arduino sketch stops them on its own. Sriram's ESP32 sketch already does this with a 600 ms timeout; the Arduino sketch should too.
* The MQ-135 values (`co2_ppm`, `nh3_ratio`, `voc_ratio`, `smoke_ratio`) are straight-line scalings of one raw reading, not calibrated measurements.
  They are fine as "air got worse" signals, but should not be shown as real ppm in crisis mode.
* `jarvissriramcode.ino` uses model `models/gemini-3.8-live`. It is Gemini-only and has no key swap.

## 3. Build order (everything before phase 6 uses only KK's parts)

**Phase 1: Cloud brain with offline fallback (this PR + one small change).**
`software/llm` tries Gemini, then NVIDIA, and then KK's existing local llama.cpp server as the offline fallback
(`LOCAL_LLM_BASE_URL=http://localhost:8080/v1`; llama-server provides an OpenAI-style `/v1/chat/completions`).
Next step: change `ask_llm()` in `rover_brain.py` to call this client, so ROVER-1 uses the cloud when it is online and the Pi's own model when it isn't.

**Phase 2: Safe driving.**
Push the Arduino sketch and add a stop-if-no-command-for-~600 ms failsafe. The Pi then repeats the command while moving.
Test with the wheels off the ground.

**Phase 3: Support portal on the Pi (local network).**
Live camera stream (`rpicam-vid` MJPEG), drive buttons, a "say this" box that speaks with Piper,
and telemetry: mode, last command, LLM provider health (`FailoverLLM.status()`), Wi-Fi strength, CPU temperature and Coral detections.
Sriram's dashboard is a good reference for the layout and the 600 ms failsafe idea.

**Phase 4: Modes.**
* *Institutional:* a small HTTP chat API on the Pi (or a cloud host) behind the two school sites' chatbots.
* *Standby:* talking and guiding people, and following instructor commands. Typed for now; voice once a USB mic is added.
* *Crisis:* calm, pre-cached spoken guidance (Piper cache works offline), person detection with Coral, and a human operator through the portal.

**Phase 5: Portal over the internet and handover** (Tailscale or Cloudflare Tunnel, with a login).

**Phase 6 (needs Sriram's parts):** ESP32 as a sensor board (sonar obstacle stop, IMU tilt and tip-over alarm, temperature and air quality) feeding the portal;
I2S mic for voice; GPS for location sharing.

## 4. LLM key-swap client (`software/llm`)

* Keys come only from `NVIDIA_API_KEY` and `GEMINI_API_KEY` (env or a git-ignored `.env`). They are never logged or shown in `status()`.
* Providers are tried in `LLM_PROVIDER_ORDER` (default `gemini,nvidia,local`).
* When a provider fails, it is put on pause and calls go to the next one meanwhile:
  * rate-limited (429): for the server's Retry-After time, or 60 s
  * bad key: 1 hour
  * server or network error: 15 s
* Optional daily caps (`GEMINI_DAILY_LIMIT`, `NVIDIA_DAILY_LIMIT`) swap before a free tier runs out; counts persist across restarts (`BRIGHTLY_LLM_STATE`).
* If everything fails, it raises `AllProvidersFailed`, so the robot can fall back to cached phrases.
* Standard library only.

Verified: 14 offline tests pass. A live call to Gemini with a fake key showed it reports bad keys as HTTP 400 `API_KEY_INVALID`,
which the client treats as a bad key. NVIDIA was not reachable from the build machine, so it has only been checked against its
documented OpenAI-compatible format. The local llama-server path is untested. Default model names are set by env vars in case they change.

## 5. Open questions for KK

1. Can you push the Arduino sketch (and say whether it runs on the Uno or the Mega)?
2. Do you have a GPS module and a motor battery?
3. Handover: is this right? A human drives through the portal until GPS is shared, and then the robot takes over.

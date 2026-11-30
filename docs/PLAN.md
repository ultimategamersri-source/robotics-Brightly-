# Brightly rover: inventory and build plan

> **Old document (2026-11-28, before most of the build).** Kept for the history and the security
> note in section 0. For what is true **now** read [HANDOFF.md](HANDOFF.md) (status) and
> [PARTS_GUIDE.md](PARTS_GUIDE.md) (wiring). Notes marked **Now:** were added 2026-11-30.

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

**Added in this PR:** `firmware/rover_motor/rover_motor.ino`, the Arduino sketch these Python scripts talk to (it was not in the repo).
**Now:** the Uno runs `firmware/rover_motor/rover_motor.ino` **v3** (motors + 3 HC-SR04, working on the robot).
The two `*sriramcode.ino` files are Sriram's **ESP32-S3** sketches: their pin numbers are ESP32 pins, **not** Uno pins.
Don't flash them to the Uno.

## 2. Hardware

**KK has, judging by the code:** Raspberry Pi 4B, Pi camera (CSI, uses `rpicam-*`), Google Coral USB Edge TPU,
a speaker on a USB/sound card (ALSA card 2), an Arduino (Uno or Mega) on USB, the L298N, and the 4x4 chassis with motors.
**No microphone yet**, so for now commands are typed.

**Sriram's (not available):** ESP32-S3, DHT22 temperature/humidity, MQ-135 gas sensor, MPU6050 IMU,
HC-SR04 ultrasonic, INMP441 I2S mic, MAX98357A I2S amp.
**Now:** KK has 3 HC-SR04 on the Uno (front D2/D3, left D4/D11, right D12/D13), two Tower Pro micro servos
(SG90 180° tilt, 360° pan) on the Pi, a Samsung tablet as the robot's ears, a 12 V lead-acid motor battery.

**Still unknown:** GPS module (none of the files use one) and the motor battery.

Things in the code worth knowing:
* There are two drive paths: Pi to Arduino to L298N (KK's), and the ESP32 driving an L298N directly (Sriram's). Use KK's for now.
  Later the ESP32 can be the sensor board only and report to the Pi.
* Before this PR, a "keep going" move ran until another command arrived, so a crash left the motors running. The new sketch's 0.8 s auto-stop fixes that.
* The MQ-135 values (`co2_ppm`, `nh3_ratio`, `voc_ratio`, `smoke_ratio`) are straight-line scalings of one raw reading, not calibrated measurements.
  They are fine as "air got worse" signals, but should not be shown as real ppm in crisis mode.
* `jarvissriramcode.ino` uses model `models/gemini-3.8-live`. It is Gemini-only and has no key swap.

## 3. Build order (everything before phase 6 uses only KK's parts)

**Phase 1: Cloud brain with offline backup (done, needs a test on the Pi).**
`rover_brain.py` now asks Gemini first, then NVIDIA (`software/llm`), and falls back to the Pi's local llama-server
when both fail or there is no internet. With no keys in `.env`, it behaves exactly as before (local only).

**Phase 2: Safe driving (done, needs flashing).**
`firmware/rover_motor/rover_motor.ino` is one sketch for the Uno or the Mega, with the same `F B L R S 1-9` commands as before.
It stops the motors by itself after 0.8 s with no message from the Pi. `rover_brain.py` and `rover_controller.py` send a
keep-alive `K` every 0.25 s while moving, so timed and "keep going" moves still work, but a crash or a pulled cable stops the rover.

**Phase 3: Support portal on the Pi (local network), next.**
Live camera stream (`rpicam-vid` MJPEG), drive buttons, a "say this" box that speaks with Piper,
and telemetry: mode, last command, LLM provider health (`FailoverLLM.status()`), Wi-Fi strength, CPU temperature and Coral detections.

**Phase 4: Modes.**
* *Institutional:* a small HTTP chat API on the Pi (or a cloud host) behind the two school sites' chatbots.
* *Standby:* talking and guiding people, and following instructor commands. Typed for now; voice once a USB mic is added.
* *Crisis:* calm, pre-cached spoken guidance (Piper cache works offline), person detection with Coral, and a human operator through the portal.

**Phase 5: Portal over the internet and handover** (Tailscale or Cloudflare Tunnel, with a login).

**Phase 6 (needs Sriram's parts or new ones):** ESP32 as a sensor board (sonar obstacle stop, IMU tilt and tip-over alarm, temperature and air quality),
I2S mic for voice, GPS for location sharing, then autonomous driving.

### ROS 2: not yet
Stay with plain Python + serial until the three modes work end to end. Revisit at phase 6.
* ROS 2's big win is navigation (Nav2, SLAM). That needs wheel encoders or odometry plus lidar or depth sensing, and the rover has none yet,
  so ROS 2 would add work now without making it drive any smarter.
* Current ROS 2 releases (Jazzy) officially target Ubuntu 24.04, not Raspberry Pi OS. Moving means reinstalling the Pi or using Docker,
  and redoing Piper, the camera stack and the Coral setup (pycoral already needs its own older Python).
* What you have now (serial protocol, LLM client, portal, modes) is split into clear pieces. Each piece can become a ROS 2 node later without being rewritten.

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

## 6. Future features (noted 2026-11-28)

**Now:** face recognition and the servo look-around were **built in session 5** (see HANDOFF.md). The
servos are driven by the **Pi** (GPIO12 / GPIO13), not the Uno, so the timer-1 problem below no longer applies.

**Remembering everyday people by face.** The robot should recognise regular people (staff,
students) and greet them by name, and in a crisis tell the operator who it has found.
* How it could work: Coral face *detection* (a face model in `~/coral_models`), then a face
  *embedding* model on each face crop; store one small vector per person (not photos) on the Pi;
  match new faces against the stored vectors. All on the Pi, offline.
* Must have **consent**: people choose to be enrolled, can ask to be deleted, data never leaves
  the Pi. Faces are personal data (India's DPDP Act 2023 needs clear consent; a school needs
  parents' consent for students). Unknown faces: detect only, never store.
* Hardware: nothing new (Pi camera + Coral). Better with the pan/tilt below.

**360° view with servo motors (pan/tilt camera).**
* Two servos (pan + tilt) holding the Pi camera; "look around" sweeps 0-360 (or 0-180 + body turn)
  and the portal shows a stitched strip / one frame per angle; vision runs on each.
* **Uno gotcha:** the Arduino `Servo` library takes over timer 1, which **stops PWM on pins 9 and
  10**, and ENB (right motor speed) is on pin 10. Options: a **PCA9685** 16-channel servo board
  on I2C (A4/A5) (recommended), or move to the **Mega**, or move ENB to pin 3 or 11.
* Servos need their own 5-6 V supply (not the Uno's 5 V pin, not the Pi), grounds joined.
* Until then: "look around" can turn the whole robot in steps and grab a frame at each step.

**Crisis connectivity idea:** if the building Wi-Fi itself dies, the Pi could start its own
Wi-Fi hotspot so operators nearby can still open the portal (it needs no internet).

## 5. Open questions for KK

1. ~~Arduino pins~~ **Now:** confirmed, see PARTS_GUIDE.md pin map.
2. Do you have a GPS module and a motor battery?
3. Handover: is this right? A human drives through the portal until GPS is shared, and then the robot takes over.

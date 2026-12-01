# Brightly docs: which file to read

| File | What it is | Up to date? |
|---|---|---|
| [STARTUP_PROCEDURE.md](STARTUP_PROCEDURE.md) | **Every command**: start/stop, update, upload the Arduino code, checks, troubleshooting | yes |
| [HANDOFF.md](HANDOFF.md) | **The project status**: what works, what was tested where, known problems, next steps, every program file | yes, updated every session |
| [PARTS_GUIDE.md](PARTS_GUIDE.md) | **Wiring**: every pin on the Arduino and the Pi, how to connect and test each part | yes: if another file shows different pins, this one is right |
| [TEST_SHEET.md](TEST_SHEET.md) | printable test list (same as the console's Checks & help), made from `brightly_static/checks.json` | yes (generated) |
| [VOICE_INTEGRATION.md](VOICE_INTEGRATION.md) | how hearing and speaking work; the ESP32 + INMP441 mic option | yes |
| [PLAN.md](PLAN.md) | the first plan (2026-11-28) + the secrets warning | old, kept for history |

## Which sketch goes on which board

| File | Board | Use it? |
|---|---|---|
| `firmware/rover_motor/rover_motor.ino` (v3.3) | **Arduino Mega 2560** (the robot's motor board; also works on the old Uno) | **yes**: motors + 3 obstacle sensors |
| `firmware/esp32_ears/esp32_ears.ino` | ESP32-S3 + INMP441 mic | **no** (KK: no ESP32; use a USB mic) |
| `Interplanetary_Rover_Steering_Fixed (1)sriramcode.ino`, `jarvissriramcode.ino` (repo root) | Sriram's ESP32-S3 projects | **no**, never on the Mega / Uno (their pin numbers are ESP32 pins) |

## The robot's pins (short version; full table in PARTS_GUIDE.md)

* **Mega (same pin numbers as the old Uno), motors (L298N):** ENA D5, IN1 D6, IN2 D7, IN3 D8, IN4 D9, ENB D10
* **Mega, obstacle sensors (HC-SR04, 5 V):** front TRIG D2 / ECHO D3, left D4 / D11, right D12 / D13
* **Pi, camera servos (Tower Pro, own 5–6 V supply):** 360° pan signal GPIO12 (pin 32), SG90 180° tilt GPIO13 (pin 33), supply minus to pin 34
* **Pi, OLED face (I2C):** VCC pin 17 (3.3 V), GND pin 9, SDA pin 3 (GPIO2), SCL pin 5 (GPIO3)
* **Pi, GPS (later):** pins 1, 6, 8, 10

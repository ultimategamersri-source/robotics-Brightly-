# Brightly docs: which file to read

| File | What it is | Up to date? |
|---|---|---|
| [STARTUP_PROCEDURE.md](STARTUP_PROCEDURE.md) | **Every command**: start/stop, update, upload the Arduino code, checks, troubleshooting | yes |
| [HANDOFF.md](HANDOFF.md) | **The project status**: what works, what was tested where, known problems, next steps, every program file | yes, updated every session |
| [WIRING_CARDS.md](WIRING_CARDS.md) | **One card per part**: which wire goes to which pin (short; links into PARTS_GUIDE) | yes, same pins as PARTS_GUIDE |
| [PARTS_GUIDE.md](PARTS_GUIDE.md) | **Wiring**: every pin on the Arduino and the Pi, how to connect and test each part | yes: if another file shows different pins, this one is right |
| [TEST_SHEET.md](TEST_SHEET.md) | printable test list (also in the console: Settings → Guides), made from `brightly_static/checks.json` | yes (generated) |
| [HOW_IT_WORKS.md](HOW_IT_WORKS.md) | **Learn how Brightly works**: the layers, the Arduino commands, the head, seeing people, the behaviour (with the maths) | yes (session 9) |
| [VOICE_INTEGRATION.md](VOICE_INTEGRATION.md) | how hearing and speaking work; the ESP32 + INMP441 mic option | yes |
| [PLAN.md](PLAN.md) | the first plan (2026-11-28) + the secrets warning | old, kept for history |

## Which sketch goes on which board

| File | Board | Use it? |
|---|---|---|
| `firmware/rover_motor/rover_motor.ino` (v4.1) | **Arduino Mega 2560** (motors, obstacle sensors, camera servos; Mega only) | **yes**: motors + 3 obstacle sensors |
| `firmware/esp32_ears/esp32_ears.ino` | ESP32-S3 + INMP441 mic | **no** (KK: no ESP32; use a USB mic) |
| `Interplanetary_Rover_Steering_Fixed (1)sriramcode.ino`, `jarvissriramcode.ino` (repo root) | Sriram's ESP32-S3 projects | **no**, never on the Mega / Uno (their pin numbers are ESP32 pins) |

## The robot's pins (short version; full table in PARTS_GUIDE.md)

* **Mega, motors (L298N):** ENA D5, IN1 D6, IN2 D7, IN3 D8, IN4 D9, ENB D10
* **Mega, obstacle sensors (HC-SR04, 5 V):** front (middle) TRIG D3 / ECHO D4, left D22 / D23, right D11 / D12
* **Mega, camera servos (2x SG90, own 5 V supply):** lower / pan signal D30, upper / tilt signal D31, supply minus to a Mega GND
* **Pi, OLED face (I2C):** VCC pin 17 (3.3 V), GND pin 9, SDA pin 3 (GPIO2), SCL pin 5 (GPIO3)
* **Pi, GPS:** VCC pin 4 (5 V), GND pin 6, GPS TX → pin 10, GPS RX → pin 8

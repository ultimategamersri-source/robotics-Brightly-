# Parts guide: where to plug what, when it arrives

Updated 2026-11-29. For each part: what it does, where it connects, how to switch it on in the
software, and how to test it. **Have** = KK has it now. **Software ready** = the code already
exists and was tested with fake hardware; **not yet** = needs code later.

## Pin maps (keep these free/used exactly like this)

### Arduino Uno (sketch `firmware/rover_motor` v3)

| Pin | Used for |
|---|---|
| D0, D1 | USB serial to the Pi (never use) |
| D2 | Front ultrasonic TRIG |
| D3 | Front ultrasonic ECHO |
| D4 | Left ultrasonic TRIG |
| D5 | L298N ENA (left speed, PWM) |
| D6 | L298N IN1 |
| D7 | L298N IN2 |
| D8 | L298N IN3 |
| D9 | L298N IN4 |
| D10 | L298N ENB (right speed, PWM) |
| D11 | Left ultrasonic ECHO |
| D12 | Right ultrasonic TRIG |
| D13 | Right ultrasonic ECHO |
| A0 | free, planned: battery voltage divider |
| A1, A2, A3 | free |
| A4 (SDA), A5 (SCL) | free, planned: I2C (MPU6050 tilt sensor, PCA9685 servo board) |
| 5V, GND | the three ultrasonic sensors |

### Raspberry Pi 4

| Where | Used for |
|---|---|
| USB (any) | Arduino Uno |
| USB 3 (blue) | Coral TPU |
| USB (any free) | USB microphone (when it arrives) |
| CSI camera slot | Pi camera |
| Header pin 1 (3.3 V) | GPS VCC |
| Header pin 6 (GND) | GPS GND |
| Header pin 8 (GPIO14 TXD) | GPS RX (optional) |
| Header pin 10 (GPIO15 RXD) | GPS TX |
| USB-C power | **official 5.1 V 3 A supply** (the tablet charger is too weak) |

Never connect a 5 V signal (like an ultrasonic ECHO) to a Pi header pin: Pi pins are 3.3 V only.
That's why the ultrasonic sensors go on the Arduino.

---

## 1. Three HC-SR04 ultrasonic sensors (Have, software ready)
**What it does:** the Arduino stops driving forward when something is closer than 25 cm in front
(15 cm on the corners), refuses to drive into it, and sends distances to the Pi 4 times a second.
Guiding waits ("Excuse me, please let me pass") and continues when the way is clear.

**Connect** (each sensor: VCC → Arduino 5V, GND → GND):
* FRONT, in the middle, facing straight ahead: TRIG → D2, ECHO → D3
* LEFT, on the front-left corner, turned about 30° outward: TRIG → D4, ECHO → D11
* RIGHT, on the front-right corner, turned about 30° outward: TRIG → D12, ECHO → D13
* Mount them about 10-20 cm above the floor, not pointing at the floor or the robot's own wheels.

**Switch on:** flash `firmware/rover_motor/rover_motor.ino` (v3) with the Arduino IDE (Board: Uno).

**Test:**
1. Serial Monitor (9600, "No line ending"): you see `D -1 -1 -1` lines (-1 = nothing within 4 m).
   Put a hand 10 cm in front of each sensor: its number changes. Type `?` for the full status.
2. Portal → Drive: the three beams turn yellow/red when close. Tap ▲ with a box 15 cm in front:
   "Won't go forward, something is close". ▼ still works (there is no rear sensor).
3. `+` / `-` in the Serial Monitor turn the guard on/off (it is on after every restart).

If one sensor always shows -1: swap its TRIG/ECHO wires, check 5V/GND.

## 2. Official Raspberry Pi power supply (Needed)
**Why:** the Samsung tablet charger gives about 5 V 2 A; the Pi 4 + Coral + camera + Arduino need
5.1 V 3 A. Too little power = sudden shutdowns, the Arduino dropping off USB, a slow voice.
**Connect:** the official Raspberry Pi 15.3 W USB-C supply. For the robot running on its own
battery later: a 12 V → 5 V **5 A** buck converter with a USB-C output (never the L298N's 5V pin).
**Test:** Portal → Health → "Pi power: OK" while driving and talking; `vcgencmd get_throttled`
prints `throttled=0x0`.

## 3. USB microphone (maybe arriving, software ready)
**What it does:** the robot hears people directly ("Rover, take me to the library").
**Connect:** any free USB port on the Pi.
**Find it:** `arecord -l` → e.g. `card 3: Device [USB PnP Sound Device]` → its name is `plughw:3,0`.
**Quick test:** `arecord -D plughw:3,0 -f S16_LE -r 16000 -c 1 -d 3 /tmp/t.wav && aplay /tmp/t.wav`
**Switch on:** Portal → Settings → Robot's own microphone → **USB microphone**, type `plughw:3,0`
in USB device, Save. Logs show `[ears] recording from USB mic`.
**Use:** start with the wake word: "Rover, …" or "Brightly, …". It ignores sound while the robot
itself talks. Keep the mic away from the speaker.

## 4. GPS module, NEO-6M type (not yet bought, software ready)
**What it does:** shows the robot's coordinates (crisis: share the location), and warns
"wheels driven but GPS not moving" (stuck wheels, flat battery). Outdoors only.
**Connect:** VCC → Pi pin 1 (3.3 V) (pin 2 = 5 V only if the board says so), GND → pin 6,
GPS TX → pin 10 (GPIO15), GPS RX → pin 8 (GPIO14, optional).
**Switch on (once):** `sudo raspi-config` → Interface Options → Serial Port → login shell over
serial: **No** → serial port hardware: **Yes** → reboot.
**Test:** `python3 ~/brightly_gps.py` (outside, wait a few minutes for satellites), then Portal →
Map → GPS. Unplugged = "not connected", the map keeps working, no warnings.

## 5. ESP32-S3 + INMP441 microphone (Sriram's, software ready)
The robot's ears over Wi-Fi instead of USB. Wiring and steps: `docs/VOICE_INTEGRATION.md`
part 2 (sketch `firmware/esp32_ears`). Switch on: Settings → Robot's own microphone → ESP32.

## 6. Battery voltage sensor (not yet bought, software not yet)
**What it does:** real battery % on the portal, warning before the lead-acid battery is flat.
**Connect:** two resistors as a divider: battery + → 100 kΩ → A0 → 33 kΩ → GND (battery − and
Arduino GND joined). 13 V on the battery gives about 3.2 V on A0 (safe).
**Software:** ask Claude to add it (Arduino sends `V 12.6`, portal shows the battery).

## 7. MPU6050 tilt / crash sensor (Sriram's, software not yet)
**What it does:** "I have tipped over / been hit" alerts in crisis mode.
**Connect:** VCC → 5V (most boards have a regulator) or 3.3V, GND → GND, SDA → A4, SCL → A5.

## 8. DHT22 temperature/humidity, MQ-135 smoke/gas (Sriram's, software not yet)
Telemetry for crisis mode (a hot room, smoke). DHT22 data → A1 (10 kΩ pull-up to 5V if it's a bare
sensor). MQ-135 analog out → A2, VCC 5V (it needs 1-2 days of first power-on to settle and gives
only relative values, not real ppm). Better on the ESP32 later if the Uno runs out of pins.

## 9. Wheel encoders (future)
They need the Uno's interrupt pins D2/D3, which the front ultrasonic uses now. When encoders come:
move the front sensor to A1 (TRIG) / A2 (ECHO), put the encoders on D2/D3, and update the sketch.
Or move everything to the Mega (more pins and interrupts).

## 10. Servos for a 360° camera view (future)
Use a **PCA9685** servo board on A4/A5 (I2C) with its own 5-6 V supply. Do **not** use the Arduino
`Servo` library on the Uno: it disables PWM on pins 9 and 10, and ENB (right wheels) is on pin 10.

## 11. MAX98357A amplifier (Sriram's)
Not needed: the Pi's speaker already talks. Only for giving the ESP32 its own voice later.

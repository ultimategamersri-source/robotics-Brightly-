# Parts guide: where to plug what, when it arrives

Updated 2026-12-01: **moving to an Arduino Mega 2560** (same pin numbers, Mega pin map below), no ESP32; OLED face (§12) added; servo order explained (§10). 2026-11-30: obstacle sensors working on the robot; camera servos (Tower Pro) and face recognition added.
**This is the one place for wiring.** If another file shows different pins, this file is right. For each part: what it does, where it connects, how to switch it on in the
software, and how to test it. **Have** = KK has it now. **Software ready** = the code already
exists and was tested with fake hardware; **not yet** = needs code later.

## Pin maps (keep these free/used exactly like this)

### Arduino Mega 2560 (KK's board since 2026-12-01, on `/dev/ttyUSB0`, sketch `firmware/rover_motor` v3.3)

**Moving from the Uno:** move every wire to the **same pin number** on the Mega (D2 → D2, D5 → D5, …,
5V → 5V, GND → GND), upload sketch v3.3 (STARTUP_PROCEDURE §3, board **Mega 2560**). Nothing else
changes. The extra pins are for new parts:

| Pin | Used for |
|---|---|
| D0, D1 | USB serial to the Pi (never use) |
| D2–D13 | **exactly as on the Uno** (motors + 3 ultrasonic sensors, table below) |
| A0 | planned: battery voltage divider (§6) |
| A1 | planned: MQ-135 smoke/gas analog out (§8) |
| D18, D19 | planned: left / right wheel encoders (interrupt pins, §9) |
| D20 (SDA), D21 (SCL) | planned: MPU6050 tilt / crash sensor (§7). **Not A4/A5 on the Mega.** |
| D22 | planned: DHT22 temperature / humidity data (§8) |
| D24 (TRIG), D25 (ECHO) | planned: rear ultrasonic (protects reversing) |
| D30, D31 | possible later: the camera servos on the Mega instead of the Pi (no jitter); now they stay on the Pi (§10) |
| 5V, GND | the ultrasonic sensors (and the 5 V sensors above) |

### Arduino Uno (old board, sketch `firmware/rover_motor` v3; pins also used on the Mega)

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
| Header pin 32 (GPIO12) | 360° pan servo signal (camera servos) |
| Header pin 33 (GPIO13) | 180° tilt servo signal (camera servos) |
| Header pin 34 (GND) | servo supply minus (common ground) |
| Header pin 3 (GPIO2 SDA) | OLED face SDA (I2C) |
| Header pin 5 (GPIO3 SCL) | OLED face SCL (I2C) |
| Header pin 17 (3.3 V) | OLED face VCC |
| Header pin 9 (GND) | OLED face GND |
| USB-C power | **official 5.1 V 3 A supply** (the tablet charger is too weak) |

Never connect a 5 V signal (like an ultrasonic ECHO) to a Pi header pin: Pi pins are 3.3 V only.
That's why the ultrasonic sensors go on the Arduino.

---

## 1. Three HC-SR04 ultrasonic sensors (Have, **working** since 2026-11-30)
> **Collision distance is set in the console** (sketch v3.3): Drive → Collision distance, 1 cm to 4 m for
> the front and the corners, no upload. Normal: front 25 cm, corners 15 cm, range 400 cm.
**What it does:** the Arduino stops driving forward when something is closer than the collision distance
(normal 25 cm in front, 15 cm on the corners; change it on Drive), refuses to drive into it, and sends distances to the Pi 4 times a second.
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

## 5. ESP32-S3 + INMP441 microphone (not planned: KK decided no ESP32, 2026-12-01)
Use a USB microphone (§3) for the robot's own ears. Kept only for reference: the robot's ears over Wi-Fi instead of USB. Wiring and steps: `docs/VOICE_INTEGRATION.md`
part 2 (sketch `firmware/esp32_ears`). Switch on: Settings → Robot's own microphone → ESP32.

## 6. Battery voltage sensor (not yet bought, software not yet)
**What it does:** real battery % on the portal, warning before the lead-acid battery is flat.
**Connect:** two resistors as a divider: battery + → 100 kΩ → A0 → 33 kΩ → GND (battery − and
Arduino GND joined). 13 V on the battery gives about 3.2 V on A0 (safe).
**Software:** ask Claude to add it (Arduino sends `V 12.6`, portal shows the battery).

## 7. MPU6050 tilt / crash sensor (Sriram's, software not yet)
**What it does:** "I have tipped over / been hit" alerts in crisis mode.
**Connect:** VCC → 5V (most boards have a regulator) or 3.3V, GND → GND. **Mega: SDA → D20, SCL → D21** (Uno: A4 / A5).

## 8. DHT22 temperature/humidity, MQ-135 smoke/gas (Sriram's, software not yet)
Telemetry for crisis mode (a hot room, smoke). **Mega:** DHT22 data → **D22** (10 kΩ pull-up to 5V if
it's a bare sensor), MQ-135 analog out → **A1**, VCC 5V (it needs 1-2 days of first power-on to settle and
gives only relative values, not real ppm).

## 9. Wheel encoders (future)
**Mega:** left encoder → **D18**, right encoder → **D19** (interrupt pins; the front sensor stays on D2/D3).
Needs a sketch update when they arrive.

## 10. Camera servos: look around (Have: Tower Pro SG90 + Tower Pro 360°, software ready, not wired yet)
**What it does:** a **360° continuous** servo turns the camera round (pan), a **180°** servo tilts
it (straight ahead / floor). "Look around" takes 8 photos round the robot + one of the floor,
finds things and people in them, and the vision AI describes the place out loud.

**KK's servos:** Tower Pro micro servos: **SG90 (180°)** for the camera angle (tilt) and the **Tower Pro
360° micro servo** (SG90-360 / MG90S-360) for turning. The software is set up for them (180°: 0.5–2.4 ms;
360°: 1.5 ms = stop). Micro servos are light: keep the camera + mount small, about 20–30 g at most.
Each pulls up to ~0.7 A when it starts or is blocked, so 4×AA (or a 5 V 2 A buck) is enough for both.

**How they sit:** the **360° servo is at the bottom** (fixed to the robot, turns everything above it round);
the **180° servo is on top of it** and the **camera is on the 180° servo** (it tips the camera up/down:
straight ahead or the floor).

**Connect** (Tower Pro wires: **brown** = minus, **red** = +5 V, **orange** = signal):
* 360° servo signal → Pi **header pin 32 (GPIO12)**
* 180° servo signal → Pi **header pin 33 (GPIO13)**
* Both servos' red + black → their **own 5–6 V supply**: 4×AA batteries, or a 5 V buck converter
  from the 12 V battery. **Never** from the Pi's 5 V pins (a servo pulls up to 1 A when it starts:
  the Pi would reset).
* Join the supply's **minus** to a Pi GND, **header pin 34** (common ground, or the signal doesn't work).
* Not on the Uno: its Servo library breaks PWM on pin 10, which is ENB (right wheels). The **Mega** doesn't
  have that problem (pins D30/D31 are kept free for it), but the software drives them from the Pi for now.

**Switch on (once, on the Pi):** `sudo apt install -y python3-gpiozero python3-lgpio`, restart the
robot. Settings → Camera servos: types 360° / 180°, pins GPIO12 / GPIO13 (the defaults), Save.

**Calibrate (once):**
1. Settings → Camera servos → **Wiggle both**: both move a little, then stop.
2. **Turn once (calibrate)**: the camera should turn exactly one full turn. Stops short → make
   "Seconds for one full turn" bigger; goes past → smaller. Save, try again until it ends at the front.
3. **◀ Nudge left / Nudge right ▶** until the camera looks straight ahead: that is now the front.
4. **Tilt: ahead / Tilt: floor**: change the two tilt angles until "ahead" is level and "floor"
   sees the floor in front of the wheels. Turns the wrong way → tick "Turns the wrong way".

**Test:** Look around page → **Look around now** (or say "Rover, look around"). On the Pi without
the console: `python3 ~/brightly_scan.py wiggle` (also `turn`, `left`, `right`, `front`, `down`, `level`).
The 360° servo is timed (it has no position sensor), so it can drift a little: nudge it back.

**Later, more servos:** a PCA9685 servo board on the Pi's I2C pins (3 = SDA, 5 = SCL) with its own
5–6 V supply drives up to 16 servos without jitter.

## 10b. Face recognition (software ready, needs two downloads once)
**What it does:** remembers people who agree, greets them by name ("Ah, Raj! How good to see you
again."), answers "who am I?". Only a small 96×96 face picture and numbers are kept on the robot
(`~/brightly_data/people/`), never full photos, never sent anywhere.

**Switch on (once, on the Pi):**
1. Face models (about 40 MB): `bash ~/robotics-Brightly-/tools/pi/get_face_models.sh`
2. OpenCV 4.8 or newer in the Coral Python (the script checks it and prints this if needed):
   `~/Coral/bin/pip install 'opencv-python-headless>=4.8,<4.11'`
3. Restart the robot (`~/start_rover.sh`). Teach → People shows no warning when it's ready.

**Add someone (only with their OK):** Teach → People: type the name, tick the consent box, press
**Look at the camera · take 3 photos**, the person looks at the camera. Or they say: "Rover,
remember my face, my name is Raj". More photos (different light) = better recognition.

**Test:** "Rover, who am I?" → their name. "Who do you know?" → the list. "Forget my face" → deleted.
Settings → People: greet people it knows (once per 10 min each), say hello to new faces (standby
only). Greeting uses the camera every 4 s: switch it off if the Pi is too busy.

## 12. OLED face: eyes with emotions (Have, software ready)
**What it does:** a small 128×64 OLED shows Brightly's eyes, following the robot: happy (looks around,
blinks, now and then a ^^ smile), talking (^^ eyes + moving mouth), listening, hearing (sound bars),
thinking (eyes up + dots), sleeping (OFF, "z Z"), sad (no internet), alert (crisis), love (heart eyes
when it recognises someone), surprised (obstacle stop), waiting (calling a person).

**Which OLED:** 0.96" **SSD1306** (most common) or 1.3" **SH1106**, I2C, 4 pins (GND VCC SCL SDA).

**Connect to the Pi** (not the Arduino: its memory is too small and the brain is on the Pi):
* VCC → **pin 17** (3.3 V)   * GND → **pin 9**   * SDA → **pin 3** (GPIO2)   * SCL → **pin 5** (GPIO3)
* Check the order printed on your OLED: some boards start with VCC, some with GND.

**Switch on (once, on the Pi):** `sudo raspi-config nonint do_i2c 0`, then
`sudo apt install -y python3-smbus i2c-tools python3-pil`, reboot. The robot finds the OLED by itself
(address 0x3C or 0x3D) and prints `OLED face: on (ssd1306 at 0x3c)` at the start.
* 1.3" SH1106 (picture shifted / a noisy stripe): add `export OLED=sh1106` to `~/.bashrc`.
* Mounted upside down: `export OLED_FLIP=1`. Switch it off: `export OLED=off`.

**Test:** `i2cdetect -y 1` shows `3c`. With the robot program stopped: `python3 ~/brightly_oled.py demo`
shows every emotion for 3 s (`python3 ~/brightly_oled.py show love` = one of them).
**Not working?** `python3 ~/brightly_oled.py doctor` checks every step and shows two test pictures.

## 11. MAX98357A amplifier (Sriram's)
Not needed: the Pi's speaker already talks. Only for giving the ESP32 its own voice later.

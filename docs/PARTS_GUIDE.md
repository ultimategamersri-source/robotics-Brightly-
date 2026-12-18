# Parts guide: where to plug what, when it arrives

**Just want the pins? → [WIRING_CARDS.md](WIRING_CARDS.md): one short card per part, which wire goes to which pin.**

**Session 12 (2026-12-17): KK's new parts (DHT22, DHT11, NEO-6M GPS + antenna, MPU-6050, BMP280, microSD module,
header strip): see "§13 The parts in KK's photo" at the end. The USB microphone (§3) now finds itself.**

Updated 2026-12-01 (later): **sketch v4.0**: new ultrasonic pins (front D3/D4, left D22/D23, right D11/D12), the camera servos on the Mega (D30 / D31) with a set-up wizard (§10). Earlier: **moving to an Arduino Mega 2560** (same pin numbers, Mega pin map below), no ESP32; OLED face (§12) added; servo order explained (§10). 2026-11-30: obstacle sensors working on the robot; camera servos (Tower Pro) and face recognition added.
**This is the one place for wiring.** If another file shows different pins, this file is right. For each part: what it does, where it connects, how to switch it on in the
software, and how to test it. **Have** = KK has it now. **Software ready** = the code already
exists and was tested with fake hardware; **not yet** = needs code later.

## Pin maps (keep these free/used exactly like this)

### Arduino Mega 2560 (KK's board, on `/dev/ttyUSB0`, sketch `firmware/rover_motor` **v4.4**)

Sketch v4.x is for the Mega only (new sensor pins for tidier wiring, the camera servos, smooth wheel speeds).
**v4.2 (session 11)** reads the new sensors on A0, A1, D18–D21, D24–D26; each one is optional (not plugged in = left out,
nothing made up). Their values: console → **Data** tab.

| Pin | Used for |
|---|---|
| D0, D1 | USB serial to the Pi (never use) |
| D3 | Front (middle) ultrasonic TRIG |
| D4 | Front (middle) ultrasonic ECHO |
| D5 | L298N ENA (left speed, PWM) |
| D6 | L298N IN1 |
| D7 | L298N IN2 |
| D8 | L298N IN3 |
| D9 | L298N IN4 |
| D10 | L298N ENB (right speed, PWM) |
| D11 | Right ultrasonic TRIG |
| D12 | Right ultrasonic ECHO |
| D22 | Left ultrasonic TRIG |
| D23 | Left ultrasonic ECHO |
| **D30** | **Lower camera servo (pan, left/right)** signal (orange wire) |
| **D31** | **Upper camera servo (tilt, up/down, the camera)** signal (orange wire) |
| 5V, GND | the three ultrasonic sensors (VCC / GND). A GND also for the servo supply's minus |
| D2, D13 | free |
| A0 | battery voltage divider (§6), v4.2 |
| A1 | MQ-135 smoke/gas analog out (§8), v4.2 |
| D18, D19 | left / right wheel encoders (interrupt pins, §9), v4.2 |
| D20 (SDA), D21 (SCL) | MPU6050 tilt / bump sensor (§7), v4.2. **Not A4/A5 on the Mega.** (The OLED is on the Pi.) |
| D24 (TRIG), D25 (ECHO) | rear ultrasonic (§9b, protects reversing), v4.2 |
| D26 | DHT22 temperature / humidity data (§8), v4.2. **v4.4: a DHT11 also works here** (found by itself; only one sensor on D26) |
| D50–D53 | kept free for the microSD module (§13, not used by the software) |

Tip: the Mega's double header (D22–D53) has two **5V** pins at the D22 end and two **GND** pins at the D52 end.

**Old board (Uno, sketch v3.3):** sensors were on D2/D3 (front), D4/D11 (left), D12/D13 (right); the
camera servos can't go on an Uno (its Servo library breaks PWM on D10 = ENB).

### Raspberry Pi 4

| Where | Used for |
|---|---|
| USB (any) | Arduino Mega |
| USB 3 (blue) | Coral TPU |
| USB (any free) | USB microphone (§3: found by itself since session 12) |
| CSI camera slot | Pi camera |
| Header pin 4 (5 V) | GPS VCC (the GY-GPS6MV2 board has its own 3.3 V regulator; pin 1 = 3.3 V also works) |
| Header pin 6 (GND) | GPS GND |
| Header pin 8 (GPIO14 TXD) | GPS RX (optional) |
| Header pin 10 (GPIO15 RXD) | GPS TX |
| Header pin 1 (3.3 V) | BMP280 VCC (§13, **3.3 V only**; software not written yet) |
| Header pins 3 / 5 + pin 14 (GND) | BMP280 SDA / SCL / GND: shares the I2C pins with the OLED (different address) |
| Header pins 32 / 33 (GPIO12/13) | free (the camera servos used to go here; now they are on the Mega D30/D31) |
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

**Connect** (each sensor: VCC → Arduino 5V, GND → GND; Mega, sketch v4.0):
* FRONT, in the middle, facing straight ahead: TRIG → **D3**, ECHO → **D4**
* LEFT, on the front-left corner, turned about 30° outward: TRIG → **D22**, ECHO → **D23**
* RIGHT, on the front-right corner, turned about 30° outward: TRIG → **D11**, ECHO → **D12**
* Mount them about 10-20 cm above the floor, not pointing at the floor or the robot's own wheels.

**Switch on:** upload `firmware/rover_motor/rover_motor.ino` (v4.2) to the Mega (STARTUP_PROCEDURE §3).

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

## 2b. Cooling the Pi (Needed with "Alive" on)
**Why:** watching people all day (camera + picture analysis) keeps the Pi 4 busy; without cooling it reaches
80 °C and slows itself down (`vcgencmd get_throttled` shows `0x80000` / `0x20000`). A Pi 4 is fine up to about
75 °C. Brightly's heat guard watches less from 75 °C and stops watching from 79 °C until it is under 72 °C.
Console → Health → **What uses the processor** shows which program makes the heat.
**Fit:** aluminium heatsinks on the processor (+ RAM / USB chips) and a small 5 V fan (on header pins 4 = 5 V and
6 = GND, or a fan case like the "Argon"/armour cases). Leave air space round the Pi inside the robot.
**Test:** Health → CPU temperature after Brightly watched for 10 minutes: under 65 °C is good, up to 75 °C is OK.

## 3. USB microphone (Have since 2026-12-17, software ready)
**What it does:** the robot hears people directly ("take me to the library"), without the tablet.
**Connect:** any free USB port on the Pi (not next to the Coral if it gets hot).
**Switch on:** Console → Settings → Robot's own microphone → **USB microphone**. USB device: leave **auto** (it finds the
USB mic by itself; a name like `plughw:CARD=Device,DEV=0` or `plughw:3,0` also works). **Answer everything it hears** is
on by default (like the tablet: no "Rover, …" needed; off = only sentences that start with "Rover" / "Brightly").
**Speech starts at loudness: 0 = automatic** (it learns the room's background noise; a quiet mini mic used to be
ignored by the old fixed level 900, KK's "it's working but not responding").
The card shows live: the mic it uses, a loudness bar with the speech level, the last thing heard, and **why** something
was ignored.
**PuTTY checks:** `arecord -l` (is it there?), `python3 ~/brightly_ears.py mics` (what the robot sees),
`python3 ~/brightly_ears.py level` (15 s loudness bar: talk at 1 m; under 600 = too quiet → `alsamixer`, F6 = pick the
USB card, F4 = capture, raise it).
**Use:** it ignores sound while the robot itself talks. Keep the mic away from the speaker (the back of the robot, facing
forward, a hand's width from the speaker).

## 4. GPS module, NEO-6M type (Have since 2026-12-17: GY-GPS6MV2, software ready; how to fit it: §13)
**What it does:** shows the robot's coordinates (crisis: share the location), and warns
"wheels driven but GPS not moving" (stuck wheels, flat battery). Outdoors only.
**Connect:** VCC → Pi pin 4 (5 V; KK's GY-GPS6MV2 has a regulator. Pin 1 = 3.3 V also works), GND → pin 6,
GPS TX → pin 10 (GPIO15), GPS RX → pin 8 (GPIO14, optional).
**Switch on (once):** `sudo raspi-config` → Interface Options → Serial Port → login shell over
serial: **No** → serial port hardware: **Yes** → reboot.
**Test:** `python3 ~/brightly_gps.py` (outside, wait a few minutes for satellites), then Portal →
Map → GPS. Unplugged = "not connected", the map keeps working, no warnings.

## 5. ESP32-S3 + INMP441 microphone (not planned: KK decided no ESP32, 2026-12-01)
Use a USB microphone (§3) for the robot's own ears. Kept only for reference: the robot's ears over Wi-Fi instead of USB. Wiring and steps: `docs/VOICE_INTEGRATION.md`
part 2 (sketch `firmware/esp32_ears`). Switch on: Settings → Robot's own microphone → ESP32.

## Where to fit the new sensors on the robot (session 11, KK: "tell me where to fit them")

```
                 FRONT
        [sonar L] [sonar F] [sonar R]
        +---------------------------+
        |  MQ-135 (top, front, in   |      DHT22: on the SIDE, out in the open air,
        |  the air flow, not under  |      at least 10 cm from the Pi, the motors,
        |  a cover)                 |      the L298N heat sink and the MQ-135 (it is warm)
        |                           |
        |   [ MPU6050 flat in the   |      MPU6050: flat, screwed (not taped) to the chassis
        |     MIDDLE of the chassis]|      plate near the middle, arrow (Y) pointing forward
        |                           |
        |  [Mega]  divider on a     |      Battery divider: 2 resistors right next to the Mega
        |          small board      |      (short wire to A0), thick wire from battery +
        +---------------------------+
             [ rear sonar, middle ]        Rear HC-SR04: middle of the back, facing straight back,
                 BACK                      10-20 cm above the floor, not tilted down
   wheel encoders: on the motor / wheel shafts (left on the left side, right on the right side)
```

| Sensor | Where on the robot | Why there |
|---|---|---|
| **DHT22** (temp + humidity) | side of the robot, open air, ≥ 10 cm from the Pi, motors, L298N, MQ-135 | otherwise it measures the robot's own heat, not the room |
| **MQ-135** (smoke / gas) | top, towards the front, not covered | smoke rises and the robot drives into fresh air; its heater makes it warm (keep it away from the DHT22) |
| **MPU6050** (tilt + bumps) | flat, near the middle of the chassis, screwed down | taped or tilted = false "tipped over" alarms; the middle = fewer motor shakes |
| **Rear HC-SR04** | middle of the back, 10-20 cm up, facing straight back | sees legs, chairs and walls when reversing; pointing at the floor = always "blocked" |
| **Battery divider** | on a tiny board next to the Mega | short wire to A0 = steady readings |
| **Wheel encoders** | on each motor's shaft / wheel (slotted disc or magnet type) | counts wheel turns (speed, distance; later: better position on the map) |

Every sensor's **minus (GND) goes to a Mega GND**; VCC 5 V from the Mega's 5V pins (the double header has two at the
D22 end). The MQ-135 heater uses about 150 mA: fine while the Mega is on the Pi's USB, but if the Pi warns about power,
give the sensors their own 5 V (a buck converter from the 12 V battery, minus joined to the Mega GND).

## 6. Battery voltage sensor (software ready, sketch v4.2)
**What it does:** battery voltage + % on the Data tab, an alert at 15 %, warning before the lead-acid battery is flat.
**Connect:** two resistors as a divider: battery + → **100 kΩ** → **A0** → **33 kΩ** → GND (battery − and Arduino GND
joined). 13 V on the battery gives about 3.2 V on A0 (safe; the Mega reads up to 5 V). Other resistors: change
"Divider" on the Data tab ((R1 + R2) / R2). Measure the battery once with a multimeter and compare.
**Note:** the voltage drops while the motors pull; the % is right when the robot stands still.

## 7. MPU6050 tilt / bump sensor (software ready, sketch v4.2)
**What it does:** tilt in degrees, bumps (sudden jolts); alerts "The robot is tilted 35°: has it tipped over or is it on a slope?" (from 30°, Data tab) and "The robot was bumped hard (1.8 g)".
**Connect:** VCC → 5V (the usual GY-521 board has a regulator) or 3.3V, GND → GND. **Mega: SDA → D20, SCL → D21** (Uno: A4 / A5).
The sketch looks for it at address 0x68 (AD0 pin unconnected or to GND).

## 8. DHT22 temperature/humidity, MQ-135 smoke/gas (software ready, sketch v4.2)
Telemetry for every day and for crisis mode (a hot room, smoke). **Mega:** DHT22 data → **D26** (10 kΩ pull-up to 5V if
it's a bare 4-pin sensor; the 3-pin boards have it), MQ-135 analog out (AO) → **A1**, VCC 5V. The MQ-135 needs a few
minutes to warm up every time (no alarms in the first 3 minutes) and 1-2 days of first power-on to settle; it gives only
relative values (0-1023), not real ppm. Watch the Data tab for a normal day, then set "Smoke / gas alarm from" a good
step above it (start: 400).

## 9. Wheel encoders (software ready, sketch v4.2)
**Mega:** left encoder → **D18**, right encoder → **D19** (interrupt pins), VCC 5 V, GND. The Data tab shows pulses per
second left / right (they count while the wheels turn; the direction comes from the motor command).

## 9b. Rear ultrasonic HC-SR04 (software ready, sketch v4.2)
**Mega:** TRIG → **D24**, ECHO → **D25**, VCC 5 V, GND. The Arduino refuses to reverse into something closer than the
corner distance (`BLOCKED backward: rear 12cm`) and stops when something appears behind while reversing. Not plugged in =
reads as clear (no guard, nothing breaks).

## 10. Camera servos: the head (Have: 2x Tower Pro SG90 180°, software ready)
**What it does:** the **lower** servo turns the camera left/right (pan), the **upper** servo tips it
up/down (tilt). The camera sits on the upper one. Brightly uses them to look around, to look at people
(face contact) and to follow them with its eyes; "look around" takes photos left → right (and behind, by
turning on the spot) and describes the place.

**Limits (to protect the camera cable), checked by the Arduino itself:**
* pan: at most **90° left or right** of the front (the front = where the camera looked when you fitted the horn)
* tilt: **never below the mark** (the lowest safe point you chose), at most **90° up** from it
* A person beyond 90° to the side: the whole robot turns (only when "Moves by itself" is on).

**Connect** (Tower Pro wires: **brown** = minus, **red** = +5 V, **orange** = signal):
* lower servo (pan) orange → Mega **D30**
* upper servo (tilt) orange → Mega **D31**
* both red + brown → their **own 5–6 V supply**: a 5 V buck converter from the 12 V battery (e.g. LM2596 /
  XL4015 set to 5.0–5.5 V) or a 4×AA box. **Never** from the Mega's or the Pi's 5V pin (an SG90 pulls up to
  ~0.7 A when it starts: the board would reset).
* that supply's **minus** also → a Mega **GND** (common ground, or the signal doesn't work)
* Keep the camera + bracket light (20–30 g): SG90s are small.

**Software:** upload sketch v4.2 (needs the Servo library once: STARTUP_PROCEDURE §3). The servos stay
**off** after every start until the set-up is done, so nothing moves by surprise.

**Set up once** (console → Settings → Camera servos):
1. **Horns off**: unscrew the plastic arm of both servos and pull it off the shaft (the camera is loose, its
   cable can't be pulled).
2. **Centre both**: both shafts go to their middle (90°).
3. Tape a little pointer on each shaft. **Show RIGHT**: the lower shaft turns 30° and back. Is that the way the
   camera should turn right (seen from behind the robot)? If not, **Other way**. **Show UP** for the upper one
   (the way that lifts the camera), **Other way** if not.
4. **Centre again**, push the horns back on: the lower one with the camera looking straight to the **front**,
   the upper one with the camera at its **lowest safe point** (the mark). Screw them in. **Done: save front + mark**.
5. Then use **Head position** (below).

**Head position (session 10, the easy way; any time after the set-up):** Settings → Camera servos.
* Move the head with ◀ ▶ ▲ ▼ (5°) or the 1° buttons, then press **This is the FRONT**, **This is STRAIGHT AHEAD**
  or **This is the LOWEST point** (it can never go lower than that; "Lowest point 2° down" only if the cable has room).
  While you press these buttons, Brightly's own head movements pause for 60 s (or press **Done adjusting**).
* Sliders (saved when you let go): how far left / right, how far up, **Head speed** (slower = calmer, normal 90°/s),
  **Turn range** of each servo.
* **Turn range:** press **Full left** / **Full right** / **Full up**. If the camera turns less than the limit (e.g. 60°
  instead of 90°: many SG90s need wider pulses), raise that servo's turn range a step (105, 110 … %) and try again.
  If it **buzzes** at the end, lower it. The front and the lowest point stay where they are (needs sketch v4.1).
* A bigger left/right or up range is safe for the cable: the Arduino never lets the head past the limits, and never
  below the lowest point.

**Test:** Look around page → **Look around now** (or say "Rover, look around"): photos about one picture-width apart
(4 in front for ±90°, 2 more behind if it may turn), and someone seen in two photos is counted once. Dashboard: the
camera picture shows a box around each person it sees (yellow = the one it pays attention to).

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
`sudo apt install -y i2c-tools python3-pil`, reboot. (Since session 10 the robot writes to `/dev/i2c-1` itself;
`python3-smbus` is no longer needed.) The robot finds the OLED by itself
(address 0x3C or 0x3D) and prints `OLED face: on (ssd1306 at 0x3c)` at the start.
* 1.3" SH1106 (picture shifted / a noisy stripe): add `export OLED=sh1106` to `~/.bashrc`.
* Mounted upside down: `export OLED_FLIP=1`. Switch it off: `export OLED=off`.

**Test:** `i2cdetect -y 1` shows `3c`. With the robot program stopped: `python3 ~/brightly_oled.py demo`
shows every emotion for 3 s (`python3 ~/brightly_oled.py show love` = one of them).
**Not working?** `python3 ~/brightly_oled.py doctor` checks every step, shows two test pictures and runs a 20 s
**wire test** (`doctor 60` = 60 s): the face moves as fast as it can and it counts bad transfers. Touch each of the 4
wires in turn while it runs: if the numbers jump, that wire is loose. Console → Health → **OLED face** shows dropouts
while the robot runs.
**"[oled] the screen stopped answering ([Errno 5] / [Errno 121])"** = the Pi lost the OLED for a moment (it
comes back by itself). In this order: only ONE Brightly running (two programs drawing at once corrupt each
other); the 4 jumper wires firm and short, not running along the motor / servo wires; power the OLED from
**pin 1 or 17 (3.3 V)**, or from **pin 2 / 4 (5 V)** if the board has a regulator (most 4-pin boards do: a small
3-leg chip marked 662K); slower I2C: add `dtparam=i2c_arm_baudrate=50000` to `/boot/firmware/config.txt`, reboot.

## 11. MAX98357A amplifier (Sriram's)
Not needed: the Pi's speaker already talks. Only for giving the ESP32 its own voice later.

## 13. The parts in KK's photo (session 12, 2026-12-17: "I don't know where to fit those")

| Part (photo) | What it is | Where it goes | Software |
|---|---|---|---|
| White housed sensor, 3 pins (+ out −) | **DHT22 / AM2302** temperature + humidity (the good one: ±0.5 °C) | **Mega D26**, side of the robot in open air (§8) | ready (sketch v4.2+) |
| Blue open sensor, 3 pins | **DHT11** temperature + humidity (cheaper: whole degrees, ±2 °C) | **spare**: only if the DHT22 breaks, on the same D26 | ready (sketch v4.4 reads either) |
| Blue board + beige square on a thin cable, 4 holes VCC RX TX GND | **NEO-6M GPS** (GY-GPS6MV2) + ceramic patch antenna | Pi pins 4 / 6 / 8 / 10, antenna on top (below) | ready (§4) |
| Loose 4-pin male header | belongs to the GPS board | solder into the GPS board's 4 holes (below) | – |
| Blue board, 8 pins, chip in the middle | **MPU-6050** (GY-521) tilt + bump | **Mega D20 (SDA) / D21 (SCL)**, flat in the middle (§7) | ready (sketch v4.2+) |
| Purple board, 6 pins (VCC GND SCL SDA CSB SDO) | **BMP280** air pressure + temperature, **3.3 V only** | Pi I2C next to the OLED (below) | **not yet** (needs new code: ask) |
| Board with a card slot, 6 pins (CS SCK MOSI MISO VCC GND) | **microSD card module** (SPI) | not needed: keep it in the box (below) | none |

### GPS (NEO-6M) step by step
1. **Header:** the 4 header pins must be **soldered** into the board's VCC RX TX GND holes (short ends through the
   board from the side with the parts, solder on the other side, long ends free for the jumper wires). Pushed in
   without solder they lose contact when the robot drives. No soldering iron? The school lab, or buy the same board
   with the pins already soldered.
2. **Antenna:** the small gold plug on the antenna cable presses **straight down** onto the round socket on the board
   until it clicks (don't twist, don't pull on the cable later: tape the cable down).
3. **Wires to the Pi** (Pi off): VCC → **pin 4** (5 V), GND → **pin 6**, GPS **TX → pin 10**, GPS **RX → pin 8**
   (TX goes to RX: crossed). The GPS board's TX is 3.3 V, safe for the Pi.
4. **Where:** the **highest point of the robot**, antenna **flat, beige side up**, nothing metal above it, at least
   10 cm from the Pi, the camera cable and the motors (they hiss in the GPS's ear). Under a plastic lid is fine.
5. **Switch on once:** `sudo raspi-config` → Interface Options → Serial Port → login shell: **No** → serial hardware:
   **Yes** → reboot.
6. **Test outside** (GPS doesn't work indoors): `python3 ~/brightly_gps.py`. The first fix takes **1-15 minutes** under
   open sky; the board's little LED **blinks once a second** when it has a fix. Then Console → Map → GPS.

### BMP280 (purple, 6 pins): 3.3 V only
Measures air pressure very finely: the weather trend, and **which floor the robot is on** (one floor ≈ 0.4 hPa). The
6-pin purple board has **no regulator: 5 V kills it**.
* VCC → Pi **pin 1** (3.3 V), GND → **pin 14**, SDA → **pin 3**, SCL → **pin 5** (the same two pins as the OLED:
  two wires on one pin with a small splitter / a 2-into-1 jumper, or a tiny I2C hub), **CSB → 3.3 V** (I2C mode),
  **SDO → GND** (address 0x76; the OLED is 0x3C, no clash).
* Check: `i2cdetect -y 1` shows `3c` (OLED) and `76`.
* Software: **not written yet**. It's a small job (a reader + a Data tab tile + "which floor"); ask for it when it's
  wired. Not on the Mega: its I2C is 5 V (D20/D21) and the board is 3.3 V.

### MPU-6050 (GY-521)
Only 4 of its 8 pins: **VCC → Mega 5V, GND → GND, SCL → D21, SDA → D20**. Leave XDA, XCL, AD0, INT empty. Solder its
header strip too. Flat, screwed down near the middle, the arrow (Y) pointing forward (§7). Data tab → Tilt.

### DHT22 and DHT11
Fit the **white DHT22**: **+ → Mega 5V, out → D26, − → GND**, on the side of the robot in open air, ≥ 10 cm from the
Pi, motors, L298N and MQ-135 (§8). The blue DHT11 is the less accurate twin: keep it as a spare. Sketch **v4.4** reads
either one on D26 by itself (never both at once). Data tab → Temperature / Humidity.

### microSD card module
Not needed: the Pi already keeps every log, photo and sensor reading on its own card. It could become a "black box" on
the Mega (driving + sensors even when the Pi is off: Mega D50 MISO, D51 MOSI, D52 SCK, D53 CS, 5V, GND; D50-D53 are kept
free), but there is no software for it. Keep it in the box unless you want that.


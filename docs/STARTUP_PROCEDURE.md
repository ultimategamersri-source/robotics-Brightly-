# Startup procedure: every command you need

For KK, using PuTTY on the Pi (user `pixel`, Pi `MrSanDisk`, address was `192.168.68.109`).
Paste **one block at a time**. Lines starting with `#` are notes, not commands.
Wiring of every part: [PARTS_GUIDE.md](PARTS_GUIDE.md). Test list: [TEST_SHEET.md](TEST_SHEET.md).

---

## 1. Every day: switch on and start

1. Charge / connect the **12 V motor battery** (motors need about 12 V; below ~10 V they stop working).
2. Power the Pi (best: the official **5.1 V 3 A** supply), wait about 1 minute.
3. Open PuTTY, log in as `pixel`.
4. Start the robot:
   ```bash
   ~/start_rover.sh
   ```
   Good start: it ends with `ROVER-1 ready` and `[portal] open http://...:8000`. No red `Traceback`.
5. On a phone or laptop on the same Wi-Fi open **http://192.168.68.109:8000** (any user name, the portal password).
   At the bottom of the page tabs you should see the console version (e.g. `console v5.3`).
6. On the robot's tablet (Chrome) open **http://192.168.68.109:8000/ears**, tap **Start listening** once.

**Stop the robot:** press `Ctrl + C` in the PuTTY window where it runs. Or from any PuTTY window:
```bash
pkill -f rover_brain.py
```

**Switch the Pi off safely** (never just pull the power):
```bash
sudo shutdown -h now
```

---

### Stop EVERYTHING (if things fight: "Address already in use", "failed to acquire camera", "multiple access on port")
Those errors mean an old copy of Brightly is still running. Since session 9 a second copy refuses to start and
says so. Stop all parts, wait, start once:
```bash
pkill -f rover_brain.py; pkill -f perception_worker; pkill -f rpicam; pkill -f llama-server; sleep 3
```
Check nothing is left (no output = all stopped):
```bash
pgrep -af "rover_brain|perception_worker|rpicam|llama-server"
```

## 2. Update the robot's programs (after Claude changes something)

Makes a backup first; your data (memory, map, people, settings, logs) is never touched.
```bash
cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/main | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh
```
**Until sessions 15 + 16 are merged into `main`**, update from their branch instead (it has everything in `main` too):
```bash
cd /tmp && rm -rf bn && mkdir bn && curl -fsSL https://codeload.github.com/ultimategamersri-source/robotics-Brightly-/tar.gz/refs/heads/claude/amazing-hamilton-bs3a8j | tar xz -C bn --strip-components=1 && bash bn/tools/pi/install.sh
```
Then restart the robot (`Ctrl + C`, then `~/start_rover.sh`) and **reload the console page** in the browser.
If the console still looks old: Chrome → ⋮ → Settings → Privacy → Clear browsing data → *Cached images and files*.

The update also copies the Arduino sketch to `~/robotics-Brightly-/firmware/rover_motor/rover_motor.ino`.
**It does not put it on the Arduino**: that is section 3.

**Once only** (already done? skip):
```bash
bash ~/robotics-Brightly-/tools/pi/get_face_models.sh
```
```bash
sudo apt install -y python3-gpiozero python3-lgpio espeak-ng
```

---

## 3. Upload the Arduino code (the motor + obstacle-sensor sketch)

The board is an **Arduino Mega 2560** (KK's is on `/dev/ttyUSB0`). The sketch is
`firmware/rover_motor/rover_motor.ino` (**v4.4**, Mega only: motors, 3 obstacle sensors, the 2 camera servos + their turn range,
and since session 11 the **new sensors**: rear distance, temperature + humidity, smoke / gas, battery voltage, tilt + bumps,
wheel encoders. Each one is optional: not plugged in = simply left out). No extra library needed for the new sensors.
Do this only when the sketch changed (Claude will say so).

### Way A: from the Pi (PuTTY)

**A1. Install the Arduino tool (once only):**
```bash
cd ~ && curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | sh
```
```bash
~/bin/arduino-cli core update-index && ~/bin/arduino-cli core install arduino:avr
```
Sketch v4 also needs the **Servo** library (once only; the Arduino IDE on a PC already has it):
```bash
~/bin/arduino-cli lib install Servo
```

**A2. Get the newest sketch** (the update block in section 2).

**A3. Free the USB port.** The robot program keeps the Arduino's port open, and an upload fails while
anything uses it ("unable to open port", "not in sync", "sync byte"):
```bash
pkill -f rover_brain.py; pkill -f rover_controller.py; pkill -f brightly_portal.py; sleep 2; sudo fuser -k /dev/ttyACM0; sleep 1
```
Check nothing holds it any more (no output = free):
```bash
sudo fuser -v /dev/ttyACM0
```

**A4. Find the Arduino's port name:**
```bash
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
```
Usually `/dev/ttyACM0` (sometimes `/dev/ttyACM1` after a USB drop). A **Mega clone with a CH340 chip**
shows as `/dev/ttyUSB0`: use that name in A3 and A5, and tell the robot program once:
```bash
echo 'export ROVER_SERIAL=/dev/ttyUSB0' >> ~/.bashrc && source ~/.bashrc
```
(Only if it really is `/dev/ttyUSB0`. Genuine Megas are `/dev/ttyACM0`, then do nothing.)
**KK's Mega is `/dev/ttyUSB0`** (set 2026-12-01): in A3 and A5 use `/dev/ttyUSB0` instead of `/dev/ttyACM0`.

**A5. Compile and upload (Mega 2560):**
```bash
~/bin/arduino-cli compile --fqbn arduino:avr:mega:cpu=atmega2560 ~/robotics-Brightly-/firmware/rover_motor && ~/bin/arduino-cli upload -p /dev/ttyACM0 --fqbn arduino:avr:mega:cpu=atmega2560 ~/robotics-Brightly-/firmware/rover_motor
```
(Still on the Uno: use `arduino:avr:uno` in both places.)
Good: `Sketch uses … bytes` and then no `Error` lines.

**A6. Start the robot again:**
```bash
~/start_rover.sh
```
Check: console → **Drive → What the Arduino says** shows `READY rover_motor v4.4 mega range=400cm …`.
Then console → **Data**: the tiles fill in for every sensor that is plugged in (the others say *not plugged in* and where it goes).

### Way B: from the PC (Arduino IDE)

1. Download the newest files: https://github.com/ultimategamersri-source/robotics-Brightly-/archive/refs/heads/main.zip
   and unzip.
2. Plug the Arduino into the PC (unplug it from the Pi first).
3. Arduino IDE → File → Open → `firmware/rover_motor/rover_motor.ino`.
4. Tools → Board → **Arduino Mega or Mega 2560** (Processor: ATmega2560). Tools → Port → the Arduino's COM port.
5. Press **Upload** (→). Wait for "Done uploading".
6. Tools → Serial Monitor, **9600 baud**, **No line ending**: you see `READY rover_motor v4.4 mega …`;
   type `?` for the status, pins and which sensors it found, `T` for a wheel test (wheels lifted!).
   Every second it also prints an `E …` line with the sensor values (e.g. `E temp=24.4 hum=55.1 gas=210 batmv=3080`).
7. Plug the Arduino back into the Pi, start the robot (`~/start_rover.sh`).

### If the upload fails

| Message | What it means | Fix |
|---|---|---|
| `unable to open port`, `not in sync`, `sync byte 0x14 but got 0x00` | the port is busy (robot still running) or the wrong port | A3 and A4 again, then A5 |
| `No such file or directory: /dev/ttyACM0` | the Arduino has another port name, or the cable is loose | A4; try another USB cable / port |
| `Permission denied` | your user may not use the port | `sudo usermod -aG dialout pixel`, then log out and in |
| still failing | — | Way B (PC), or send the output to Claude |

### Changing the collision distance (no upload needed, sketch v3.3)

Console → **Drive → Collision distance**: type the front / corners distance in cm (1 to 400 = 4 m) or tap
a quick choice (5 cm … 4 m), **Save**. The line under it says `✓ The Arduino uses: front …` when the
Arduino has it. It's kept on the robot and sent again every time the Arduino starts.
"Sensor range" (normal 400): anything farther counts as clear. The old way (editing `RANGE_CM` in the
sketch) is no longer needed; the numbers in the sketch are only the start values.

By hand in the Arduino IDE Serial Monitor (9600, No line ending): `Z25,15,400;` = front 25 cm, corners
15 cm, range 400 cm; the Arduino answers `OK limits front=25 side=15 range=400`. `?` shows them too.

### The Arduino pins (must match the sketch)

| Part | Pins |
|---|---|
| L298N motors | ENA D5, IN1 D6, IN2 D7, IN3 D8, IN4 D9, ENB D10 (ENA/ENB jumpers off) |
| HC-SR04 front (middle) / left / right | TRIG D3 / ECHO D4, TRIG D22 / ECHO D23, TRIG D11 / ECHO D12 (VCC 5 V, GND) |
| Camera servos (SG90) | lower (pan) signal D30, upper (tilt) signal D31; power from their own 5 V supply, its minus to a Mega GND |
| **New (v4.2):** HC-SR04 rear | TRIG D24 / ECHO D25 (VCC 5 V, GND): the robot refuses to back into something closer than the corner distance |
| DHT22 temperature + humidity (v4.4: or a DHT11) | DATA D26 (VCC 5 V, GND; a bare 4-pin DHT22 needs a 10 kΩ resistor DATA→5 V, the 3-pin boards have it) |
| MQ-135 smoke / gas | AO → A1 (VCC 5 V, GND); needs a few minutes to warm up, the first day reads high |
| Battery voltage | 100 kΩ from battery + to A0, 33 kΩ from A0 to GND (the 12 V battery's minus joined to the Mega GND) |
| MPU6050 tilt + bumps | SDA D20, SCL D21, VCC 5 V (the usual GY-521 board has a regulator), GND |
| Wheel encoders (optional) | left D18, right D19 (VCC 5 V, GND) |

The two `*sriramcode.ino` files in the main folder are **ESP32** sketches: never upload them to the Mega or the Uno.

---

## 4. Checking things (PuTTY)

**Is the Arduino talking? (robot running)**
```bash
curl -s -u a:$PORTAL_PASSWORD localhost:8000/api/status | python3 -c "import json,sys;a=json.load(sys.stdin)['arduino'];print('firmware:',a.get('firmware'));print('distances:',a.get('distances'));print(*(a.get('replies') or [])[-5:],sep='\n')"
```

**The new sensors (robot running):** the same as the console's Data tab, in the terminal:
```bash
curl -s -u a:$PORTAL_PASSWORD localhost:8000/api/data | python3 -c "import json,sys;d=json.load(sys.stdin);print('firmware:',d.get('firmware'));print('now:',d.get('now'));print('found:',[k for k,v in (d.get('present') or {}).items() if v])"
```

**School chatbot reachable from the Pi?** (`200` = yes; the console's Dashboard → School chatbot → *Test it* does the same):
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://msss-backend-961983851669.asia-south1.run.app/health
```

**Other languages: hearing** (once, about 140 MB; the `.en` models only understand English). The robot finds it by itself
after a restart; Settings → Languages then says *Hears other languages*:
```bash
cd ~/whisper.cpp && sh ./models/download-ggml-model.sh base && cd ~
```
**Other languages: speaking.** Without a voice file the robot voice (eSpeak) speaks the language:
```bash
sudo apt install -y espeak-ng
```
A natural Hindi voice (checks first that the file exists; `VOICE NOT FOUND` = try another name from Settings → Languages):
```bash
V=hi_IN-pratham-medium; B=https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/pratham/medium/$V; cd ~/piper/piper && curl -fsI $B.onnx >/dev/null && curl -fLO $B.onnx && curl -fLO $B.onnx.json && echo VOICE OK || echo "VOICE NOT FOUND"; cd ~
```

**Drive by keyboard without the console (robot program stopped):**
```bash
python3 ~/rover_controller.py
```

**Voice doctor** (natural voice silent or "FAILED"):
```bash
python3 ~/brightly_voice_test.py --play
```

**Pi power and temperature** (`throttled=0x0` = fine; `0x50000` = weak charger; `0x80000` = got too hot).
Up to ~75 °C is OK; from 80 °C the Pi slows itself down. Easier: console → Health → CPU temperature + What uses the processor.
```bash
vcgencmd get_throttled; vcgencmd measure_temp
```

**Something starts Brightly by itself?** (a second copy: "ALREADY RUNNING … started by …"). No output = nothing starts it:
```bash
systemctl list-units --type=service --all | grep -i -E "rover|brightly"; crontab -l 2>/dev/null | grep -i -E "start_rover|rover_brain"; grep -i -E "start_rover|rover_brain" /etc/rc.local ~/.profile ~/.config/autostart/* 2>/dev/null
```

**Driving stops by itself** ("no 'still holding' signal … for 1.3 s"): the console's signal came late. Wi-Fi power saving
on the Pi is a common cause. Check (`on` = saving):
```bash
iw wlan0 get power_save
```
Switch it off now (until the next reboot):
```bash
sudo iw wlan0 set power_save off
```
Keep it off after reboots (changes the saved Wi-Fi connection; takes effect at the next connect):
```bash
sudo nmcli connection modify "$(nmcli -t -f NAME,DEVICE connection show --active | grep ':wlan0$' | cut -d: -f1)" 802-11-wireless.powersave 2
```

**Speech-to-text speed test** (how long whisper takes for the 11 s sample, the old way and the new way):
```bash
cd ~/whisper.cpp && B=build/bin/whisper-cli; [ -x $B ] || B=build/bin/main; M=$(ls models/ggml-base.en.bin models/ggml-tiny.en.bin 2>/dev/null | head -1); echo "$B $M"; for o in "" "--audio-ctx 640 --beam-size 1 --best-of 1 --no-fallback"; do echo "== options: [$o]"; time $B -m $M -f samples/jfk.wav -l en -nt -np -t 4 $o 2>/dev/null; done; cd ~
```

**OLED check + wire test** (robot stopped; touch each of the 4 OLED wires in turn during the wire test):
```bash
pkill -f rover_brain.py; sleep 2; python3 ~/brightly_oled.py doctor 30
```

**Camera servos test** (robot program stopped; servos wired, see PARTS_GUIDE section 10):
```bash
python3 ~/brightly_scan.py wiggle
```

**Today's conversations, in the terminal:**
```bash
python3 ~/brightly_talks.py
```

**Today's log, last 40 lines:**
```bash
tail -n 40 ~/brightly_logs/$(date +%F).jsonl
```

**Which programs are running:**
```bash
pgrep -af "rover_brain|llama-server|brightly"
```

**Wi-Fi address of the Pi** (if the console address stops working):
```bash
hostname -I
```

---

## 5. Good to know

* **Safety:** lift the wheels for driving tests. STOP on the Drive page always works; the Arduino also
  stops the motors by itself 0.8 s after the Pi goes quiet (crash, Wi-Fi gone, cable pulled).
* **Servos** get their own 5–6 V supply (4×AA), never the Pi's 5 V pin; join its minus to Pi pin 34.
* **Never** connect a 5 V signal (like an HC-SR04 ECHO) to a Pi pin: the Pi is 3.3 V only.
  That's why the sensors are on the Arduino.
* **Keys** (Gemini / NVIDIA) live in `~/.bashrc` or `software/llm/.env`: never paste them in chats or GitHub.
* **Backups** of every update: `~/brightly_backup/<date-time>/`. Your data: `~/brightly_data/`.
* Something odd? Console → **Logs** shows everything the robot heard, said, saw and did, with times.

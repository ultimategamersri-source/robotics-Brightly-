# How Brightly works (a guide to learn from)

Written in session 9 (2026-12-01) for KK. It explains **how** the robot does what it does, so you can change
it yourself. Every part says which file to open. Read it top to bottom once; later use it as a map.

---

## 1. Two brains: reflexes and thinking

```
                         Raspberry Pi 4 (the brain: Python)                     Arduino Mega (the reflexes: C++)
 camera ──► portal camera ──► perception_worker.py ──► brightly_perception.py      firmware/rover_motor/rover_motor.ino
            (frames)          (Coral: people,          (tracks: who is where)
                              YuNet: faces)                     │
 tablet / mic ──► rover_brain.py (understands words) ──► brightly_life.py ──USB──► motors (L298N)
                  brightly_*.py (memory, map, people)    (decides: look, greet,     servos (D30 pan, D31 tilt)
                                                          follow, go back)    ◄──── ultrasonic sensors (D, OBSTACLE)
 OLED (I2C) ◄── brightly_oled.py (face from the robot's mood)
```

* The **Arduino** does the things that must be fast and must never fail: PWM for the motors, measuring the
  ultrasonic echoes, the pulses for the servos, **stopping** when something is in front, **stopping** when the
  Pi goes quiet (watchdog), and **keeping the camera inside its limits**. It doesn't think.
* The **Pi** does the slow, clever things: seeing people, understanding speech, the AI, the map, deciding
  what to do. It never drives the motors directly: it sends short commands over USB.

Why split it like this? If the Pi crashes or is busy, the Arduino still keeps the robot safe. That is the
most important design rule in the whole robot: **the lowest layer protects itself.**

---

## 2. The USB link: one letter = one command

The Pi and the Arduino talk over USB serial at 9600 baud (about 960 letters per second).

| From the Pi | Meaning |
|---|---|
| `F` `B` `L` `R` `S` | forward, back, pivot left, pivot right, stop |
| `1`…`9` | speed level |
| `K` | keep-alive ("I'm still here, keep going") |
| `Z25,15,400;` | collision distances (front, corners, range) in cm |
| `M40,25;` | wheel speeds in %: left 40, right 25 (a gentle curve to the right) |
| `Y…;` `P-30;` `U20;` `X` | camera servo set-up, pan, tilt, relax |

| From the Arduino | Meaning |
|---|---|
| `D 87 -1 140` | distances: front 87 cm, left nothing, right 140 cm (4 times a second) |
| `OBSTACLE stopped: front 20cm` | it stopped by itself |
| `SV pan=-30 tilt=20 on=1` | the camera servos got where they were sent |
| `READY rover_motor v4.1 mega …` | it (re)started |

**Two safety tricks in the sketch** (`handleChar()` in `rover_motor.ino`):
1. **Watchdog:** every received letter resets a timer. If nothing arrives for 0.8 s while moving, it stops.
   So the Pi must keep talking (`K` or `M` many times a second) for the robot to keep moving.
2. **Commands with numbers end with `;`, and may only contain digits, `,` and `-`.** Any letter cancels a
   half-received number command and is then handled normally. Why? If the `;` got lost on the cable, the
   next `S` (stop!) would otherwise be swallowed as part of the numbers. With this rule, `S` always stops.

Try it yourself: Arduino IDE → Serial Monitor (9600, "No line ending"): type `?` (status), `Z30,20,400;`,
`M30,30;` then quickly `S`.

---

## 3. The head: two SG90 servos

### How a servo knows its angle
An SG90 has a motor, gears and a small potentiometer (a knob that measures the angle) inside. You send a pulse
50 times a second; **the length of the pulse is the angle**: 0.5 ms = 0°, 1.45 ms = 90°, 2.4 ms = 180°. The
servo's own electronics turn the motor until the knob matches. That's why we can't "read" its angle: it only
listens.

```
pulse (µs) = 1450 + (angle − 90) × travel / 180          servoUs() in rover_motor.ino (travel normally 1900)
```
Not every SG90 is the same: some turn only ~120° for 0.5–2.4 ms. **Turn range** in Settings changes `travel`
(sketch v4.1, command `W<pan>,<tilt>;`): the middle (1.45 ms = 90°) never moves, so the front and the mark stay put,
only the far ends get wider. Pulses are always kept between 0.4 and 2.7 ms.

### The front, the mark and the limits
After the set-up wizard:
* **pan**: servo angle 90 = the camera looks to the front. "Pan +30" means 30° right of the front. The Arduino
  clamps every pan to −90…+90 (`clampPan()`).
* **tilt**: servo angle 90 = the **mark** (the lowest safe point, where you fitted the camera). "Tilt 20" means
  20° above the mark. The Arduino clamps every tilt to 0…90 (`clampTilt()`), so it can **never go below the
  mark**, whatever the Pi asks. That is what protects the camera cable.
* `pan dir` / `tilt dir` (1 or −1): which way the servo turns for "right" / "up". The wizard finds them.

### Smooth moves
The Pi says where to go (`P-30,120;` = go to −30° at 120°/s). Every 10 ms the Arduino moves the pulse a little
closer (`servoTick()` and `stepTo()`), so the head turns smoothly instead of jumping. When it arrives it
reports `SV …`. The Pi knows the speed, so it can work out where the head is at any moment
(`MegaRig.angle()` in `brightly_scan.py`) without asking.

### No jump when switching on
A servo jumps to the first pulse it gets. The sketch therefore writes the position **before** attaching the
pin (`attachOne()`), and the Pi sends "where you are now" with the set-up command (`Y…,start pan,start tilt;`),
remembered in `~/brightly_data/head.json`.

---

## 4. Seeing people

### Pictures
The camera (`rpicam-vid`) streams JPEG pictures. The portal's `Camera` keeps the newest one and writes it to
`/dev/shm/brightly_frame.jpg` (in memory, not the SD card) about 10 times a second while the life engine
watches.

### Two detectors (`perception_worker.py`)
* **Coral Edge TPU** with *SSD MobileNet v2* (trained on the COCO pictures): finds whole **people** (and 90
  other things) with a box around each, in about 20 ms. Works from behind too, which is what following needs.
* **YuNet** (OpenCV, on the Pi's processor): finds **faces** with 5 points: both eyes, the nose, the mouth
  corners.

**"Is this person looking at me?"** If the nose is halfway between the eyes, the face points at the camera:
```
yaw = (nose_x − middle_of_eyes_x) / eye_distance        |yaw| < 0.28  → looking at the robot
```
**"Did something move?"** The picture is shrunk to 64×48 grey dots and compared with the previous one; if
2–60 % of the dots changed, the middle of the changed dots is where something moved (the head glances there).

### From a box in the picture to a direction in the room (`brightly_perception.py`)
The camera sees 62° across (Pi camera v2). A person at x (0 = left edge, 1 = right edge) is
`(x − 0.5) × 62°` right of where the camera points. The camera points `pan` degrees right of the robot's
front, and the robot's front points `heading` degrees in the room (the map's dead reckoning, §6). So:
```
room direction = heading + pan + (x − 0.5) × 62°
seen from the robot now:  bearing = room direction − heading_now      (+ = right)
```
Keeping **room** directions is important: when the robot turns, the people don't seem to move. (The first
version used robot directions and the robot overshot its turns by 40°: the fake-world test caught it.)

**How far away?** Things look smaller when they're farther: `distance = real size × focal ÷ size in the
picture`, with `focal = 0.5 ÷ tan(62°/2) ≈ 0.83`. A face is ~16 cm wide, an adult ~1.6 m tall. Example: a
face 13 % of the picture wide → 0.16 × 0.83 ÷ 0.13 ≈ 1.0 m. Straight ahead, the front ultrasonic sensor is
more exact, so following uses that.

**Tracks:** each new detection is matched to the person with the closest direction (and a similar distance).
A track only counts after **3 sightings** (one odd picture isn't a person) and is forgotten 3 s after it was
last seen. Names come from face recognition (`brightly_people.py`), asked in the background.

---

## 5. Looking at people and following them (control)

### Face contact: "proportional control"
Every 0.1 s: `new pan = current pan + 0.6 × (where the person is − current pan)` (`_look_at()` in
`brightly_life.py`; 0.8 once the head has measured its picture, see below). Moving 60 % of the way each time is smooth
and doesn't overshoot, even though the picture is ~0.15 s old. Tiny differences (< 2°) are ignored so the head doesn't twitch. Tilt the same way, with the
face a little above the middle of the picture (`FACE_HIGH`, like a portrait photo), so the whole head stays in it.
No move is ever faster than **Head speed** (Settings, normal 90°/s).

### The head learns (session 16, `brightly_learn.py`)
KK: "make the robot learn … so that it tracks perfectly human faces and not that clumsy". Every turn toward a face is a
small experiment: the head turned X servo degrees, and in the next still picture the face moved Y of the picture's
width, so the whole picture is X / Y servo degrees wide. That is the one number that decides how far to turn for a face
at the picture's edge, and it is wrong whenever Settings → Camera field of view or the servo's degrees are not exact.
* Only good measurements count: still pictures (the head was not moving), the same person, standing (not walking, not
  coming closer), a turn of 4° or more, and only while it watches, greets or talks to someone (not while it follows
  someone, in a crisis, in track mode or while the wheels move). The middle value of the last 25 counts (a wrong one
  can't pull it away).
* After 6 measurements it **uses its own number** instead of Settings, and turns 80 % of the way (60 % while it is not
  sure). A real lens shows the middle of the picture a little larger than the edges, so for a camera of 62° it measures
  about 69° in the middle: that is right, it steers with the middle.
* **How long to wait after a turn** before trusting a picture (0.25 s at first): every third turn it waits for one more
  picture. If the face still moved after the head stopped (2 of 8 times), it waits 0.05 s longer; if it never moves, a
  little less (0.15-0.8 s).
* If the face moves the wrong way 5 times, it notes "the picture looks mirrored: run Camera check" (it changes nothing
  by itself). It also counts where people usually appear (a door) and looks there more often when nobody is around.
* Notes are kept in `~/brightly_data/head_notes.json` (saved every minute) and shown in Settings → Behaviour → **What
  it learned about its head**, with a button to forget them (after moving the camera or changing servos). The robot's log
  shows lines like `[life] head notes: picture across 69° (measured, 8 turns)`.

### Following (`_follow()`)
```
distance error = distance − follow distance (1.0 m)
speed v  = 60 × error   (between 15 % and the top speed; 0 if they are close enough or not in front)
turn  w  = 0.6 × bearing   (degrees → %, at most 0.6 × v)
left wheel = v + w ,  right wheel = v − w        →  "M left,right;"
```
Standing still and the person is more than 15° to the side: turn on the spot until within 6° ("hysteresis":
start and stop at different values so it doesn't wobble). A person beyond the head's reach (±90°): the body
turns (the head and body work together like an animal's). Lost them: it guesses where they went from how
fast they were moving sideways and turns that way.

**Safety layers** (each one alone would stop it): the Arduino's obstacle guard and watchdog; "Moves by
itself" off by default; top speed (1–9); never more than 5 m from its spot; any driving by a person pauses it
for 20 s; it never reverses by itself (no rear sensor).

---

## 6. Knowing where it is (dead reckoning) and going back

There are no wheel sensors yet, so `brightly_nav.py` **adds up the motor commands**: "forward at speed 5 for
2 s" = 2 × 0.35 m/s = 0.7 m along the heading; "pivot right for 1 s" = 90°. With the wheel-speed command M:
```
v (m/s) = mps × (left + right) / 2        turn (°/s) = dps / 0.85 × (left − right) / 2
```
(each side as a fraction of the calibration speed's PWM). Calibrate `mps` and `dps` once on the Map page. It
drifts (wheels slip), so "go back to my spot" ends near the spot, not exactly on it. `go_pose()` turns toward
the spot, drives the straight distance (waiting politely if something is in the way), then turns back to the
heading it had.

---

## 7. The behaviour: a state machine (`brightly_life.py`)

```
            power on
               │
   ┌────────► idle ── sees someone new, close (< 4 m) ──► greet: turns to them, "Hi, hello there!
   │       (watching)                                            Do you require any help?"
   │           ▲                                                   │ (after it finished talking)
   │           │ back                                              ▼
   │        return ◄── no interest after 5 s ───────────────── offer: looks at them, comes closer
   │       (go_pose)    (or they left)                       (if allowed), waits for interest
   │           ▲                                                   │ they talk / say yes /
   │           │ bye, "go back", they left, 1 min quiet            ▼ come close looking at it
   │           └────────────────────────────────────────────── engaged: face contact, follows
   │                                                            them if they walk off
   │                               "follow me" (any time) ───► follow: until "stop following"
   └── crisis mode: crisis (look around, calm people, tell the operator; no driving)
```
* One `tick()` 10 times a second looks at the state and does one small step. Nothing waits or blocks, so
  it can always react (a person speaks, the operator drives, the power goes off).
* **Interest** = they speak to it (tablet / robot mic), say "yes", or stand within 1.5 m looking at it for
  1.5 s. "No thanks" = not interested.
* **Not pestering:** people it talked to are remembered by their room direction for 3 minutes (and by name
  for 10 minutes), plus a 20 s pause after each conversation.
* **Voice commands** (`parse_command()`): follow me · stop following · go back to your spot · this is your
  spot · stay here · look at me · bye · yes · no thanks. They are checked **before** the AI, so they're
  instant.

### Alive only when nobody is there (session 16)
KK: "make alive function only work when it sees no one by face … if it sees a face it will talk and wait until they
leave or another voice is asking". With a face in view the head stays with that person, however long they stay (before:
a short look around after every minute); it looks around by itself only when it sees no face. When the person it looks
at isn't looking at it but someone else in view is, and a voice speaks, it turns to the one looking at it. A voice with
no face in view ("someone is talking but I see no face: looking for them"): the head sweeps around where it looked
(0, −35, +35, −70, +70 … degrees) for up to 9 s and takes the first face it finds.

### The head obeys, in any words (session 16, `brightly_control.py`)
KK: "i asked it to look at the front … it is not looking front … i want it to have some control". Two ways in:
* **Quick words** (`parse_head()`, English / German / Hindi / Tamil): "look at the front", "eyes front", "look left",
  "look a little up", "turn your head 30 degrees right", "look down at the floor", "keep your head still", "nod",
  "look around again". The head goes there at once and **stays there for 3 minutes** (Alive, face contact and tracking
  leave it alone; the console shows "head held …") or until "look around again".
* **Anything else goes to the AI with a list of action tags** (`ACTION_RULES`): `[LOOK:FRONT]` (LEFT, RIGHT, UP, DOWN,
  ME, STILL, FREE), `[PHOTO]`, `[PHOTO:me]`, `[WATCH:a dog]`, `[UNWATCH:ALL]`, `[TRACK:faces]`, `[FOLLOW]`, `[STAY]`,
  `[SCAN]`, `[GOBACK]`. So "could you point your gaze at what's ahead of you" → `[LOOK:FRONT]`, "give me a shout
  whenever a cat walks in" → `[WATCH:a cat]`. The robot does the tags, never says them, and if one can't be done
  (camera off, servos not set up) it says why instead of the AI's "Sure!". A head request never moves the wheels, even
  if the AI also wrote a wheel tag.
* Photos taken for a message and watch reports ("I can see a face, straight in front of me") now appear **in the chat**
  with the picture (KK: "instead of in the gallery report … in the chat"), and still go to the Gallery.

### Crisis (session 11: a plan, KK's idea)
1. **Ask the operator.** It stops, says "This is an emergency. I am asking my operator how to proceed. Please stay calm."
   and the console shows a **Crisis card** (Dashboard, plus buttons in the red banner on every page): *Search for people
   and guide them to the exit* · *Stay here, calm people and report them* · *I will drive it myself*. A countdown runs
   (Settings → Crisis plan, 45 s).
2. **No answer in time:** it decides by itself to **search** (`crisis_decide('search', by='timeout')`).
3. **For every person** it sees (one record per person: same track, same name, or within 25° in the room): it turns to
   them, asks "Are you all right? Are you hurt?" (again after 15 s, then "may be hurt or unconscious" to the operator),
   and listens (`crisis_reply_kind()`, English + Hindi/Hinglish words):
   * **"yes / I'm fine / show me"** → it guides them to the exit place on the map (drives only with *Moves by itself* on
     and not when the operator drives), or tells them the way;
   * **"no need, I already know the way / I'm going"** → "Understood. Please go to the exit calmly. I will look for
     others." and **leaves them** (they are never asked again);
   * **"I'm hurt / I can't walk / help"** (or "no") → stays with them, calm lines every 25 s, tells the operator exactly
     where (HURT alert);
   * **"my friend is still inside"** → tells the operator, asks if they themselves are all right.
4. Nobody new: faster head sweeps, "Hello? Is anyone there?" every minute, and with *search* it turns to look behind.
The console card lists every person (seen / asked / OK / guided / knows the way / hurt) and the plan's log. Code:
`_tick_crisis()`, `crisis_hear()`, `_offer_guide()` in `brightly_life.py`; the exit place: Settings → Crisis plan (or a
map place called entrance / exit / gate).

### "Sense of living"
Small, cheap things make a machine feel alive: the head never freezes (calm looks left and right, slightly
up because people's faces are above a small robot), quick curious glances, a look toward movement, nods
while talking, a happy wiggle when thanked, sleepy eyes after 10 quiet minutes, a rare remark when bored,
heart eyes for people it knows, surprised eyes when the sensors stop it. The OLED's eyes look toward the
person the head is following (`gaze`). All of it is switchable (Settings → Behaviour → Lively / Small talk).

### Heat
Watching costs processor time: the camera makes ~10 JPEG pictures a second, each picture must be unpacked, and
the face search (YuNet) is the heaviest part. So: few pictures while just watching (2–3 a second), more while
talking (6) and following (8); the face search only runs when the Coral saw a person. A **heat guard** reads
the Pi's temperature every 5 s (`_heat_check()`): a Pi 4 is fine up to about 75 °C and slows itself down
("throttles") from 80 °C. So from **75 °C** it looks half as often; from **79 °C** it stops watching (camera off)
until it is back under **72 °C** (two different numbers = hysteresis again, so it doesn't flip on and off). The
numbers are `HEAT_WARM, HEAT_HOT, HEAT_COOL` at the top of `brightly_life.py`. Console → Health → **What uses the
processor** shows which program makes the heat (read from `/proc`, like `top`). Software can only reduce the heat;
a Pi 4 doing this all day needs a **heatsink and a fan**.

### Hearing fast (speech to text)
whisper.cpp normally works on a **30-second window** and tries **5 guesses at once** (beam search), even for a 2-second
sentence: about 4-5 s on a Pi 4. `brightly_ears.whisper_args()` tells it the clip is short (`--audio-ctx`: 50 steps per
second of sound, at least 10 s), to take one guess (`--beam-size 1 --best-of 1`) and not to retry noise
(`--no-fallback`): about 3x less work. The tablet gets the words back as soon as they are ready; the robot's answer
follows (the tablet asks `/api/busy` for it).

### Steady for photos (session 11)
"Remember my face", "what do you see" and the people photos call `Life.hold(why, seconds)`: the head eases onto the
person and stays still (small slow corrections only), no hello, no glances, no nods, no driving, fewer pictures (the face
worker needs the processor). `release(name)` ends it; the person it just learned is marked as greeted. Talking keeps
face contact: while a customer speaks, the camera's person is taken to be them (no "Hi, hello there!" in the middle of a
conversation), and a face that vanishes for a moment keeps the head where they were (`still_there()` counts pictures,
not seconds, so a slow, hot Pi doesn't lose people).

### Two conversation tracks (session 11)
`rover_brain.history_for(who)`: a **customer** sees only their own conversation (plus words the operator made the robot
say to them); the **operator** sees everything, labelled. A new customer (goodbye, they walked away, someone new) starts
fresh (`new_customer()`), so "what did I ask last?" is always their own question.

### The school chatbot (`brightly_chatbot.py`)
KK's own chatbot service (the msss-backend on Cloud Run, not changed by Brightly) answers customers' **school** questions:
`POST /ask {question, session_id}`. The address is saved once (Dashboard → School chatbot); the switch only turns it on
or off. Questions about the robot, the room, moving, people or emergencies stay with Brightly's AI (`_ROBOT_TOPIC`), and
so does everything when the chatbot is slow (10 s), down, switched off in its own dashboard, or says it doesn't know.
**Session 12 (KK: "it uses the chatbot for every command, double tokens"):** Brightly's own AI answers first. Its prompt
says: a school fact you can't know (fees, timetable, library hours…) → answer only `[SCHOOL]`. Only then the chatbot is
asked. Commands ("turn left", "take a photo") never go to it. Without the cloud AI the chatbot goes first (the small
offline brain can't say `[SCHOOL]`). Settings card: "only when Brightly doesn't know" (default) or "first, for every
school question". Its answers lose their emoji title line before they are spoken (`brightly_lang.speakable`: no
emoji, markdown or links are ever spoken).
**Session 15 (KK: "I asked what is the fees, it says it doesn't know"):** the real AI sometimes said "I don't know" itself instead of `[SCHOOL]` (its customer rule "if you don't know, say so" won). Now the school rule says it wins, and the code checks too: a school-fact question (`school_question`: fees, admissions, timings, … in English, German, Hindi, Tamil) + a "don't know" answer (`says_unknown`) → the chatbot is asked all the same (once; not when it was already asked first). PuTTY shows why it wasn't asked (`[chatbot] not asked: switched off …` / `no internet` / `it had no answer (…)`). Ask the service directly: `python3 ~/brightly_chatbot.py what is the fees`.

### Watching for things, tracking, photos (session 12, `brightly_watch.py`)
* **"Report me if you see a blue thing"** = a *watch rule* (kept in `~/brightly_data/watch.json` until "stop
  reporting"). After every camera picture the rules are checked: seen in 2 pictures in a row → one report (a console
  alert + a photo with a yellow box in the Gallery; asked by voice → also said out loud). It must be gone 6 s before the
  next sighting counts, and one rule reports at most every 20 s. Colours come from the picture's HSV colours (biggest
  patch of that colour, at least 1.2 % of the picture; skin-like reds never inside a face); things (ball, cup, bag…)
  from the Coral's object classes, each with its main colour.
* **"Track faces or balls"**: the head sweeps left-right at 3 heights until it sees one of them, then follows only that
  kind of thing (the proportional head control of §5, faster), holds 10 s when it is lost, sweeps again. Also with
  Alive off. "Stop tracking" / "stop" ends it.
* **"Take a photo (of me / of that)"**: the head holds still, "Say cheese!", the next fresh camera picture goes into the
  Gallery with a caption of what it sees. Console → **Gallery**.
* **Only real faces** (Settings → Behaviour, on): it starts looking at / greeting someone only after their face was
  found in 2 pictures (not a body, a poster or movement); then it stays with them also from behind. It keeps looking at
  a person for **15 s** after the hello (was 5 s).
* **A closer look** (session 13): when something that may be a person comes into the picture (not yet in 3 pictures,
  or no face yet), the look-around stops at once and the head holds on it for up to 4 s with more pictures and the face
  search in every picture ("is that someone? having a closer look"). A face → it watches / greets them; none → that
  spot is left alone for 20 s. The head steers only from pictures taken after it stopped (counting the camera's ~0.12 s
  delay), so it doesn't turn past people.

### The robot's own USB microphone (session 12, `brightly_ears.py`)
It finds the USB mic itself (`/proc/asound`: the first USB card that can record) and learns the room's background
noise: speech starts at 3.5 × the quiet level (180-4000), so a quiet mini mic works. By default it answers everything it
hears (like the tablet). Settings → Robot's own microphone shows the live loudness and why a sentence was ignored.

### Only real voices (session 16)
KK: "it is thinking that my keyboard tap is actually a voice". Loudness alone can't tell: a tap next to the mic is as
loud as a word. A voice has a **pitch**: the sound repeats itself 80-500 times a second, steadily, for a while. Each
64 ms of loud sound is checked (`voice_facts()`: the sound is compared with itself shifted by 2-15 ms; a voice matches
itself ≥ 0.85, a tap or click doesn't, or only for a moment). A sentence is only written down when two pieces in a
row sound like a voice. Measured on recordings: keyboard typing 0 of 23 written down, sentences 12 of 12 kept, single
short words 18 of 21 kept, mouse clicks 2 of 13, knocks 8 of 19 (a knock can ring like a note). Whispering has no
pitch and is ignored. Settings → Robot's own microphone → **Only real voices** (on by default; the card shows "Ignored
N s ago: … no voice in it"); `EARS_VOICE_CHECK=0` switches it off for testing.

### Hearing clearly (session 14)
* **Online first, whisper as the race partner:** each sentence goes to Gemini, which writes it down AND says which
  language it heard (`LANG: de` / `TEXT: …`). If Gemini has not answered after 2 s, whisper on the Pi starts too; Gemini
  is still preferred until 4 s; if Gemini fails, whisper's answer is used at once. Hearing keeps working when Gemini is
  busy for chat questions (it has its own short rest), and a dead connection is skipped for 10-60 s instead of waited on.
* **The language comes from the voice:** the answer and the voice follow it (German question → German answer, German
  voice). Hindi / Tamil written in English letters stay Hinglish / Tanglish.
* **The mic itself:** sound is read all the time and marked when the robot was talking (it never answers itself, even
  after a long think); a sentence that overloads the USB mic (clipping) turns its volume down a step (never below 30 %),
  very quiet ones turn it up; quiet sentences are made louder before hearing.
* **"Rover." then a pause:** it says "Yes?" and takes the next sentence without the name. The tablet and the robot mic
  hearing the same sentence → one answer. Spoken messages tell the AI that words can be misheard.
* Test from PuTTY (robot stopped): `python3 ~/brightly_ears.py test`.

### Languages (`brightly_lang.py`)
Hearing: the online AI says the language it heard (session 14); offline, a multilingual whisper model (`ggml-base.bin`)
finds the language itself (`-l auto`). Answering: the AI is told to answer in the language of the message (script +
common words also count). Speaking: a Piper voice for that language if one is in `~/piper/piper`, otherwise eSpeak.
Stop words work in any language ("ruko", "रुको").

### Social sense (`brightly_social.py`)
* **Greetings that fit the moment:** the date line (`today_text()`: day, part of day, special days in India and the
  world) goes into the AI prompt; a pool of 6 AI-made hellos is refreshed in the background, so the hello is instant.
  Someone it knows gets a personal one ("did you find the library?") from their last visit and last question.
* **A picture of the room:** every second it turns the tracks into "who is here, where, how long, together or alone,
  talking to me or waiting" (`room_text()`), which the AI gets with every question. Optional (off by default): a photo
  to the vision AI every N minutes (only with the school's agreement).
* **Heated arguments:** lines it hears but that weren't for it are scored (angry words in several languages, shouting:
  loudness vs the usual, `!`, CAPITALS). Tense twice / heated once → it steps in like a calm adult ("Hey, let's take a
  breath for a second…"), not like a machine, at most every 90 s, and tells the operator. The second time it calls a
  teacher.
* **Side talk:** with two or more people in front of it, the AI may answer `[QUIET]` when they are talking to each
  other; then the robot says nothing.
* **Someone waiting:** in view for over a minute, looking at it, nobody helping → "Excuse me, you've been waiting a little
  while. Can I help…?" (once per person).
* **Advice like a person** (`ADVICE_RULES` in rover_brain): acknowledge the feeling, one concrete suggestion, offer a
  staff member; never "as a robot…".

### The new sensors (sketch v4.2, `brightly_sensors.py`; v4.4: DHT11 or DHT22)
The Mega sends `E temp=… hum=… gas=… batmv=… ax= ay= az= bump=… encl= encr=` once a second (only the sensors it found),
and the `D` line has a 4th distance (rear). The Pi turns that into battery V and %, tilt in degrees, wheel speed, keeps
15 minutes at 1 s and 24 hours at 10 s in memory, and a CSV per day in `~/brightly_data/sensors` (30 days). Alerts
need the value several times in a row (no false alarm from one bad reading). Console → **Data**.

---

## 8. Testing without the robot (how I tested all of this)

* **Firmware on the PC:** `tools/dev/firmware_test/run.sh` compiles the real `rover_motor.ino` with a fake
  Arduino (fake clock, serial, servos, echoes) and checks 89 rules (session 12): tilt never below the mark, a lost `;` can't
  swallow `S`, the watchdog stops `M`, the new sensor pins…
* **The fake robot** (`tools/dev/run_fake_robot.sh`): the real `rover_brain.py` with a fake Arduino, camera,
  voice, whisper and AI. `smoke.js` and `scenarios.js` click through the console in a real browser.
* **The fake world** (`tools/dev/fake_world.py` + `life_scenarios.py`): a person (a face photo) stands
  somewhere around the robot; each camera picture is drawn from where the head and body point. The real face
  detector, life engine and wheel commands run in a loop with it, like on the robot: 50+ checks (greets,
  looks at them, waits, follows, turns its body, stops, goes back, crisis, power off).
* Everything above ran with fakes. **On the real robot, things will need tuning** (camera angle, speeds,
  distances): the settings are in the console so you don't have to edit code.

## 9. Things to change yourself (where)

| I want to change… | Where |
|---|---|
| what it says when it greets / in crisis | `GREET_STRANGER`, `GREET_KNOWN`, `CRISIS_LINES` at the top of `brightly_life.py` |
| how long it waits for interest, follow distance, speed | console → Settings → Behaviour (no code) |
| which colours it knows, how big a colour patch must be | `HUES`, `COLOR_MIN_SHARE`, `SAT_MIN` in `perception_worker.py` |
| which things it can watch for (names → Coral labels) | `OBJECTS` in `brightly_watch.py` |
| how often a watch rule may report | `REPORT_GAP_S`, `GONE_S` in `brightly_watch.py` |
| how far the head may turn / the mark | console → Settings → Camera servos (the Arduino keeps the limits) |
| how smooth the head follows | `SLOW_GAIN` 0.6 / `FAST_GAIN` 0.8 in `brightly_learn.py` (smaller = smoother, slower) |
| how the head learns (samples needed, wait after a turn) | `NEED`, `KEEP`, `SETTLE`, `PROBE_EVERY` in `brightly_learn.py` |
| how long "look at the front" holds the head | `HEAD_HOLD_S` (180 s) in `rover_brain.py` |
| how sure the mic must be that it is a voice | `VOICE_PEAK`, `VOICE_STEADY_PEAK`, `VOICE_RUN` in `brightly_ears.py` |
| how eagerly it drives toward someone | `60.0` (speed) and `0.6` (turning) in `_follow()` |
| the OLED faces | `brightly_oled.py`, one `_name()` function per emotion; `python3 ~/brightly_oled.py sheet out.png` draws them all |
| a new voice command | add a line to `_CMDS` in `brightly_life.py` and a branch in `Life.command()` |
| crisis words and answers | `CRISIS_ASK`, `CRISIS_KNOWS`, `CRISIS_HURT`, `_C_KNOWS`, `_C_HURT` in `brightly_life.py`; wait time: Settings → Crisis plan |
| special days, fallback hellos, calming lines | `SPECIAL_DAYS`, `FALLBACK_GREET`, `CALM_LINES` at the top of `brightly_social.py` |
| which questions stay with Brightly (not the school chatbot) | `_ROBOT_TOPIC` in `brightly_chatbot.py` |
| sensor alarm levels, battery divider | console → Data → Alarm levels (no code) |

Glossary: **PWM** = switching power on/off very fast to set a speed; **servo pulse** = the on-time that sets
the angle; **dead reckoning** = position from "how fast × how long"; **proportional control** = correct by an
amount proportional to the error; **hysteresis** = different start/stop thresholds; **state machine** = the
robot is always in exactly one named state, and rules say when to switch.

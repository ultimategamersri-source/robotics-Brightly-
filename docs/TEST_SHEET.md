# Brightly test sheet

Go through these on the real robot and tick what works (print it, or open it in the console:
Settings → Guides → Test sheet).

Before you start: robot started with `~/start_rover.sh`, console open at `http://<pi-ip>:8000`,
**wheels lifted** for the driving tests unless a test says "on the floor".

Testing everything from fresh: go through the groups in order. Session 11's new things are group 16.
"Tablet:" = say it to the tablet ears (or the robot's microphone).


## 1. Fresh install and start

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 1 | **Install the update** | In PuTTY paste the install block (from Claude / README), then the two one-time blocks (face models; gpiozero + espeak-ng) | "INSTALLED OK" and the backup folder name. No red errors. | ☐ yes ☐ no | |
| 2 | **The robot starts** | In PuTTY run ~/start_rover.sh | It ends with "ROVER-1 ready" and a line "[portal] open http://...:8000". No red Python errors (Traceback). | ☐ yes ☐ no | |
| 3 | **The console opens** | On a phone or laptop on the same Wi-Fi open http://<pi-ip>:8000 and type the password | The Dashboard opens: four number tiles, the live camera, Robot status, and the chat with Brightly on the right (on a phone: the round Brightly button at the bottom right). The top shows "robot online". | ☐ yes ☐ no | |
| 4 | **Dashboard and looks** | Open the Dashboard. Press "Night look" at the bottom of the page tabs, then "Navy look" | Navy look: navy page tabs on the left, light page, navy number tiles. Night look: everything dark. The choice is remembered on that device. | ☐ yes ☐ no | |
| 5 | **Console on a phone** | Open the console on a phone. Tap ☰ (top left), pick a page. Tap the round Brightly picture (bottom right) | The page list slides in and closes after a tap. The chat slides in from the right; ✕ closes it. Nothing is cut off sideways. | ☐ yes ☐ no | |

## 2. Power and modes

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 6 | **Switch OFF** | Press the green ON button at the top, confirm | It turns grey OFF, the robot says "Going to sleep", the chat picture turns grey ("Switched off"). Sending "take me to the library" in the chat is refused. | ☐ yes ☐ no | |
| 7 | **Switch ON** | Press the OFF button | It turns green ON and the robot says "I'm awake". | ☐ yes ☐ no | |
| 8 | **Crisis mode** | Press Crisis at the top | The accents and the page tabs turn red, a CRISIS banner appears, the robot says "Crisis mode. I am here to help". | ☐ yes ☐ no | |
| 9 | **Change mode by talking** | In the chat send "standby mode" | The console turns back to the normal colours and the robot says "Back to standby mode". | ☐ yes ☐ no | |

## 3. Voice

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 10 | **Voice doctor** | In PuTTY:  python3 ~/brightly_voice_test.py --play | It ends with RESULT. "The natural voice works here" = good. Otherwise do what it says (or send it to Claude). | ☐ yes ☐ no | |
| 11 | **Test the voice** | Settings → Voice → press "Test the voice" | You hear the natural voice and the box says "Natural voice ready, kept loaded (fast)". If it says FAILED, write the grey error text in the note. | ☐ yes ☐ no | |
| 12 | **Voice problems explain themselves** | If the Voice box says FAILED: read the yellow "What to do" line | A plain reason (e.g. out of memory, file broken) and the fix. The grey text below is the exact error for Claude. | ☐ yes ☐ no | |
| 13 | **Natural voice comes back by itself** | After fixing the cause (or if the Pi was just busy), wait 2 minutes, then ask something | The natural voice is used again without restarting; the box says "ready". | ☐ yes ☐ no | |
| 14 | **Voice settings are saved** | Settings → Voice: pick another natural voice model, wait 10 s, press Test the voice. Restart the robot, open Settings again | The new voice is used, and after the restart the same model is still selected. | ☐ yes ☐ no | |
| 15 | **How long until it speaks** | After a few answers open Logs and search "first sound" | "[voice] first sound after X s". Write X in the note. Under 1 s is good; slower: try the medium/low voice or the instant voice (Settings). | ☐ yes ☐ no | |
| 16 | **Thinking beep** | Ask a question that needs the AI (e.g. "tell me a fun fact") | A short beep right away, then the answer. | ☐ yes ☐ no | |
| 17 | **Instant robot voice** | On the Pi: sudo apt install -y espeak-ng. Settings: choose Instant robot voice | Answers start almost immediately in a robotic voice. | ☐ yes ☐ no | |

## 4. Talking and the chat

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 18 | **Typed instruction** | Chat (right side): type "hello, who are you?" and press Send | Your message and Brightly's answer appear in the chat (three dots while it thinks), and the robot says it out loud. | ☐ yes ☐ no | |
| 19 | **Talk with the console mic (tap, tap)** | Drive → Mic check first. Then in the chat tap 🎤 Talk once, speak, tap Stop | While listening the button is red and says Stop. After Stop your words appear in the chat and the robot answers. It also stops by itself after 20 s. | ☐ yes ☐ no | |
| 20 | **Say exactly in the chat** | Chat: switch to "Say exactly", type "Welcome to our school", Send | The robot says exactly those words (no AI); the chat shows them as "said for you". | ☐ yes ☐ no | |
| 21 | **Quick commands** | Send "move forward", "turn left", "stop", "volume up" | Each works instantly (no beep, no waiting for the AI). | ☐ yes ☐ no | |
| 22 | **Chat shows everything said** | Say something to the tablet ears (or the robot mic) while the console's chat is open | What was heard and Brightly's answer appear in the chat within a few seconds. The chat picture shows Listening / Thinking / Talking. | ☐ yes ☐ no | |
| 23 | **Understands the conversation** | Tablet: "Rover, I am looking for the library". Then in the chat (operator) type "take her there" | It understands "her/there" from the visitor's words and guides to the Library. | ☐ yes ☐ no | |
| 24 | **Moves only when asked** | Tablet: "I went to the library yesterday and spun around" | It just chats: no driving, no guiding, no spinning. | ☐ yes ☐ no | |
| 25 | **Visitor asks for the supervisor** | Tablet: "Rover, I want to talk to your supervisor" (also try: "can I speak to a real person?") | The robot says it has called its supervisor. On the console: an orange banner with the words, a ring sound every few seconds, ! on Conversations, the tab title "Someone asks for you". | ☐ yes ☐ no | |
| 26 | **Call a person from the tablet** | On the tablet ears page tap the orange "🙋 Call a person" button (also try saying "I need assistance") | The robot says it is calling its supervisor, the tablet button pulses "Calling a person…", and the console rings with the orange banner. | ☐ yes ☐ no | |
| 27 | **Answer as the supervisor** | Press Answer on the banner. Tap 🎤 Speak, say "Hello, I am the supervisor, how can I help?", tap again (or type it in the chat). Then press Done | On Answer the robot says "My supervisor is listening now" and the tablet shows "A person is listening". Your words are spoken by the robot exactly; the visitor's answers appear in the chat. Done closes the banner and stops the sound. | ☐ yes ☐ no | |
| 28 | **The robot keeps quiet while the supervisor is called** | Tablet: ask for the supervisor, then (before and after you press Answer) ask a question, e.g. "my order is late, what do I do?" | Before Answer the robot only says "I have passed that to my supervisor"; after Answer it says nothing itself. Your console chat shows the visitor's words with a "for you" tag. After Done, the robot answers by itself again. If nobody answers for 3 minutes it apologises and helps by itself. | ☐ yes ☐ no | |
| 29 | **No false calls** | Tablet: "where is the manager's office?" | It gives directions (or says it doesn't know): no supervisor banner. | ☐ yes ☐ no | |
| 30 | **Every conversation is noted** | Open Conversations. Search for a word you said; tick "only asked for the supervisor" | Each conversation with times: Visitor / Operator / Brightly lines, exact words, and a red "supervisor" tag where someone asked. Earlier days in the day list. | ☐ yes ☐ no | |
| 31 | **Short-term memory** | In the chat send "my name is Raj", then "what is my name?". Then press the ⟳ button at the top of the chat (new conversation), ask again | First it says Raj; after forgetting it doesn't know. | ☐ yes ☐ no | |
| 32 | **Which AI answers (Health)** | Health → Test the AI now. Look at the cards AI: Gemini, AI: NVIDIA, AI: Offline brain | Each AI shows OK or NOT working with the reason (e.g. 'server error 503 (busy: high demand)'). A failing Gemini shows DOWN, since when, and 'answers come from NVIDIA'; questions still get answered without a long wait. | ☐ yes ☐ no | |

## 5. Tablet ears

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 33 | **Tablet ears** | On the tablet open http://<pi-ip>:8000/ears in Chrome, Start, say "Rover, what do you see" | The robot answers. Speech without "Rover" or "Brightly" is ignored. | ☐ yes ☐ no | |
| 34 | **Tablet ears listen all the time** | Open /ears on the tablet, tap Start once. Leave it for an hour; reload the page once | It keeps listening (also after the reload) until you press Stop. It pauses while the robot talks or thinks, then listens again. | ☐ yes ☐ no | |
| 35 | **Ears on/off from Settings** | Press Stop on the tablet. On the console open Settings → Tablet ears. Tick "Listen all the time" | After Stop the box is unticked; ticking it starts the tablet listening again within a few seconds. | ☐ yes ☐ no | |
| 36 | **New Brightly face on the tablet** | Open http://<pi-ip>:8000/ears on the tablet. Talk to it, then press OFF at the top of the console, then ON | The face is the Brightly logo robot (white head, headset, orbit ring, sparkles). Listening = round eyes, hearing = mic glows + sound waves, thinking = dots + faster ring, talking = ^^ eyes + moving mouth, OFF = grey with flat eyes and "z". Crisis = red eyes and ring. The console chat picture and the tab icon are the new logo too. | ☐ yes ☐ no | |
| 37 | **People at the robot are customers** | Tablet: "Hi, I am looking for the office, can you help?" Then open Conversations | A short, polite front-desk answer (one or two sentences) that offers the next step (guide or call a person). Conversations and the chat show the person as "Customer". | ☐ yes ☐ no | |
| 38 | **Customer questions on the tablet** | Tablet /ears page: tap 'Where is the washroom?', then 'Take me to …'. On the console chat look at the chips | The tablet shows You: … and the robot answers (and says it). The console chat only has operator commands (look around, stop, crisis mode…), no customer questions. | ☐ yes ☐ no | |
| 39 | **Hearing is quick** | Tablet: say 'what is your name?' and count until the words appear on the tablet. Then Health → Speech-to-text | The words appear about 1-2 s after you stop talking (it was ~7 s), then the answer. Speech-to-text says fast mode and a time under ~2 s. | ☐ yes ☐ no | |

## 6. Driving and safety

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 40 | **Tap to go (touch screens)** | Wheels lifted. Phone or tablet: Drive → "Tap to go". Tap ▲ once, wait, tap ▲ again | The phone buzzes, the wheels turn until you tap ▲ again (or STOP). It stops by itself after 15 s. | ☐ yes ☐ no | |
| 41 | **Hold mode: tap to step** | Drive → "Hold". Tap ▲ once | The wheels turn forward for about half a second, then stop. | ☐ yes ☐ no | |
| 42 | **Hold mode: hold to drive** | Drive → "Hold". Hold ▲ for 2 seconds (finger or mouse), then let go | The wheels keep turning while you hold and stop within 1 second of letting go. | ☐ yes ☐ no | |
| 43 | **All four directions** | Hold ▲, ▼, ◀, ▶ one after another | Forward, backward, turn left (left wheels back, right wheels forward), turn right. | ☐ yes ☐ no | |
| 44 | **Keyboard** | Laptop: Drive page, hold W / A / S / D (or arrows), Space = stop | Moves while the key is held, stops when you let go. | ☐ yes ☐ no | |
| 45 | **STOP button** | Hold ▲ with one finger, press STOP with another | Stops immediately. | ☐ yes ☐ no | |
| 46 | **Lost connection stops the robot** | Hold ▲ and close the browser tab (or turn off the phone's Wi-Fi) | The robot stops within about 1 second. | ☐ yes ☐ no | |
| 47 | **Speak exactly while driving** | Drive → Speak exactly: type "Excuse me, coming through" → Speak. Tap a phrase button. Tap 🎤 Talk, speak, tap Stop | The robot says each of them exactly; they appear in the chat and in Conversations. | ☐ yes ☐ no | |
| 48 | **Sketch v4.1 on the Mega (sensor pins + servo turn range)** | Sensors on the new pins (front D3/D4, left D22/D23, right D11/D12), sketch v4.1 uploaded (STARTUP_PROCEDURE §3, incl. "lib install Servo"), robot started. Drive → What the Arduino says; then ▲ ▼ ◀ ▶ with the wheels lifted | READY rover_motor v4.1 mega range=400cm and a PINS line with "US front=3/4 left=22/23 right=11/12 SERVO pan=30 tilt=31". All four directions drive. | ☐ yes ☐ no | |
| 49 | **Obstacle sensors show distances** | Drive page: put your hand in front of each sensor (front = middle one, then left, then right) | The front / left / right numbers change and turn orange/red when close. If left and right are swapped: swap the D22/D23 and D11/D12 wires. | ☐ yes ☐ no | |
| 50 | **Stops before hitting things** | Wheels on the floor, drive slowly towards a wall or box | It stops by itself about 25 cm before it (15 cm on the corners) and the console says "Stopped for an obstacle". | ☐ yes ☐ no | |
| 51 | **Won't drive into something** | With a box 15 cm in front, tap ▲, then tap ▼ | ▲ does nothing (the Arduino says BLOCKED), ▼ backs away normally. | ☐ yes ☐ no | |
| 52 | **Change the collision distance** | Drive → Collision distance → tap 1 m, wheels lifted, hold a box 80 cm in front, tap ▲. Then type Front 10, Save, box 15 cm in front, tap ▲. Then tap 25 cm (normal) | Each time the line says ✓ The Arduino uses: … with the new numbers. 1 m: ▲ is refused (BLOCKED) at 80 cm. 10 cm: the wheels turn with the box at 15 cm. Restarting the robot keeps the last setting. | ☐ yes ☐ no | |
| 53 | **Drives on when the way is clear** | Wheels lifted. Drive: hold ▲ (or Tap to go) with a box 15 cm in front, keep holding, take the box away | With the box: 'Won't go forward, something is close… It goes on by itself when the way is clear.' Box away: the wheels turn again within about half a second, without letting go. The radar follows the box smoothly (4 updates a second). | ☐ yes ☐ no | |
| 54 | **No stopping on Wi-Fi hiccups** | Drive for a minute with Tap to go from a phone across the room. Then Logs → search 'still holding' | It keeps driving. If it stops by itself, the log says how late the signal was; then switch off Wi-Fi power saving (Startup procedure §4). | ☐ yes ☐ no | |

## 7. Memory and personality

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 55 | **Remember by voice** | Send "remember that the canteen opens at 1 pm" | "Okay, I'll remember that." It appears in Teach → long-term facts. | ☐ yes ☐ no | |
| 56 | **Uses what it remembers** | Ask "when does the canteen open?" | It says 1 pm. In Teach that fact shows "used in the last answer". | ☐ yes ☐ no | |
| 57 | **Forget** | Send "forget the canteen" | "Okay, I've forgotten that." and it disappears from the list. | ☐ yes ☐ no | |
| 58 | **Examples** | Teach: switch ON the example about the principal, ask "who is the principal?" | It answers with the example name. Edit it to the real name, or switch it off again. | ☐ yes ☐ no | |
| 59 | **Change how it talks** | Teach → How it talks → Standby: choose an example (e.g. Fun robot for kids), Save, ask something | The next answer uses the new style. | ☐ yes ☐ no | |
| 60 | **See what goes to the AI** | Teach → How it talks → open "What the robot sends to the AI" | Your text, then the facts, then the places, then the rules about who is talking (Visitor / Operator), then the fixed command rules. | ☐ yes ☐ no | |

## 8. People

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 61 | **Add a person** | Teach → People: type your name, tick the consent box, press "Look at the camera · take 3 photos" and look at the camera | "Remembered <name>" and your face appears in the list and on the Dashboard (People it knows). | ☐ yes ☐ no | |
| 62 | **Who am I?** | Stand in front of the camera and say or type "Rover, who am I?" | It answers with your name, politely. | ☐ yes ☐ no | |
| 63 | **Greets people it knows** | Walk out of view for a minute, then come back in front of the camera (standby, Settings → Behaviour → Say hello ON, People → Greet people it knows ON) | It turns its head to you and says "Oh, <name>! Hello there. Do you require any help today?" (at most once every 10 minutes per person). | ☐ yes ☐ no | |
| 64 | **Forget my face** | Say "Rover, forget my face" (or Teach → People → Forget) | It confirms, and you are gone from the list. "Who am I?" no longer knows you. | ☐ yes ☐ no | |

## 9. Camera and look around

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 65 | **Camera** | Dashboard (big camera) and the Drive page | Live picture within a few seconds, with a red LIVE badge. "Pause" on the Dashboard stops it on that screen. | ☐ yes ☐ no | |
| 66 | **What do you see** | Coral plugged into a blue USB port. Press "What do you see?" pointing at a chair or a person | It names what's there. With nobody in view it must not say "person". | ☐ yes ☐ no | |
| 67 | **Camera servos set up (wizard)** | Wire the servos (Parts guide §10: D30 lower, D31 upper, own 5 V supply). Settings → Camera servos → follow steps 1-5 (horns off, Centre both, Show RIGHT / Show UP, Centre again, horns on at front + mark, Done, Straight ahead) | Show RIGHT turns the lower shaft the right way (else Other way fixes it), Show UP lifts. After Done the status says "set up" and the camera looks to the front at the mark. | ☐ yes ☐ no | |
| 68 | **The limits protect the cable** | Settings → Camera servos → Look left, Look right, Look up, Straight ahead, Wiggle | Left/right stop at 90° from the front, up at most 90° above the mark, and it NEVER goes below the mark. Buzzing at an end: make that limit 5-10° smaller (Limits and options). | ☐ yes ☐ no | |
| 69 | **Fine-tune the front and the mark** | Settings → Camera servos → Front a bit left / right, Mark 2° up (and Mark 2° down only if the cable has room) | Each press moves the front / the mark by 2°. The camera looks exactly straight ahead at "Front". | ☐ yes ☐ no | |
| 70 | **Look around** | Look around page → Look around now (or say "Rover, look around") | Photos from left to right (and behind: it turns on the spot and back, if "turn the robot to see behind" is on), what it found per direction, an AI description (when online) and a short spoken summary. The head ends at the front. | ☐ yes ☐ no | |
| 71 | **Finds people in crisis mode** | Crisis mode, stand in front of the camera for 30 s | "I can see you. Stay calm…" and a person alert. A red board or a poster alone must not trigger it. | ☐ yes ☐ no | |
| 72 | **Head position: set the front easily** | Settings → Camera servos → Head position: ◀ ▶ until the camera looks to the front, press This is the FRONT. ▲ ▼ until it looks straight ahead, This is STRAIGHT AHEAD. Then Front and Straight ahead | The head goes back exactly there. While you press the buttons Brightly doesn't move its head by itself (60 s, or Done adjusting). After a restart it is still right. | ☐ yes ☐ no | |
| 73 | **Full 90° each way (turn range)** | Head position: Full left, Full right, Full up. Look at the camera from above | About 90° left and right of the front (with the limit at 90). If it is less, raise Turn range for that servo a step and press Full left again; it reaches 90° without buzzing. Needs sketch v4.1 (Drive → What the Arduino says: READY rover_motor v4.1). | ☐ yes ☐ no | |
| 74 | **Calmer head** | Head position: Head speed 60, then watch Alive for a minute | The head turns slowly and smoothly; it still follows a person. 200 = quick again. | ☐ yes ☐ no | |
| 75 | **Look around counts each person once** | One person stands about 30° to the side of the robot (between two photos). Look around page → Look around now | The robot says it sees one person (not two), and the AI text says one person. | ☐ yes ☐ no | |

## 10. Map and guiding

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 76 | **Map shows** | Open Map & guide; try 2D and 3D | The floor plan with named places and the robot; 3D can be rotated. | ☐ yes ☐ no | |
| 77 | **Guide on the map** | Wheels lifted. Send "take me to the library" | "Follow me to the Library", a dashed route appears and the robot moves along it on the map; the wheels turn. | ☐ yes ☐ no | |
| 78 | **Where is …** | Send "where is the washroom?" | Distance and direction, e.g. "about 5 metres away, to my left". | ☐ yes ☐ no | |
| 79 | **Calibrate** | Map → Calibrate: drive forward 2 s, measure cm, Save; turn right 2 s, estimate degrees, Save | Status changes to "calibrated". | ☐ yes ☐ no | |
| 80 | **Real short trip** | Robot at its home spot on the floor, someone watching. Guide to the Corridor | It drives roughly the route on the map. Small errors are normal (no wheel sensors yet): drag the robot on the map to correct. | ☐ yes ☐ no | |
| 81 | **Waits for people** | While it guides, step in front of it | It stops, says "Excuse me, please let me pass", and continues 1 s after you move away. | ☐ yes ☐ no | |
| 82 | **Edit the map** | Map → Edit map → Place, click, name it "Canteen", Save | "Canteen" appears in the Guide buttons and "take me to the canteen" works. | ☐ yes ☐ no | |

## 11. Internet and logs

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 83 | **Works without internet** | Unplug the router's internet (keep the Wi-Fi on). Ask a question | A red "NO INTERNET" banner within ~10 s, the robot says it's offline, answers still come (local model). | ☐ yes ☐ no | |
| 84 | **Logs** | Open Logs, filter Heard / Said / Did | Everything you did in this test is listed with times. | ☐ yes ☐ no | |

## 12. GPS (when the module arrives)

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 85 | **GPS position** | Wire it (see Parts guide), go outside | The GPS chip shows satellites and the Map page shows the coordinates. | ☐ yes ☐ no | |
| 86 | **Stuck warning** | Outside with a fix: lift the robot so the wheels spin in the air, drive forward 20 s | A warning: wheels driven but GPS not moving. | ☐ yes ☐ no | |
| 87 | **Unplugged GPS** | Unplug the GPS, drive around | "GPS not connected", the map keeps working, no warnings. | ☐ yes ☐ no | |

## 13. Power

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 88 | **Pi power is OK** | Health page while driving and talking | "Pi power: ok". If it says under-voltage, the charger is too weak (use the official 5.1 V 3 A supply). | ☐ yes ☐ no | |

## 14. OLED face (when it is wired)

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 89 | **The Pi sees the OLED** | PuTTY: i2cdetect -y 1 | A grid with 3c (sometimes 3d) in it. Empty grid: check the 4 wires (PARTS_GUIDE §12). | ☐ yes ☐ no | |
| 90 | **Every emotion** | Stop the robot program (Ctrl+C), then: python3 ~/brightly_oled.py demo | 15 faces, 3 s each: happy, talking, listening, hearing, thinking, sleeping, sad, alert, love, surprised, waiting, curious, sleepy, focused, caring. Upside down: add OLED_FLIP=1. Shifted / noisy picture: it is an SH1106, use OLED=sh1106. | ☐ yes ☐ no | |
| 91 | **The OLED follows the robot** | Start the robot (~/start_rover.sh). Ask it something in the chat, switch OFF and ON, press Crisis, put a hand 10 cm in front while driving | Start line "OLED face: on (ssd1306 at 0x3c)". Thinking face while it thinks, mouth moves while it talks, sleeping when OFF, determined eyes in crisis, surprised at the obstacle, heart eyes when it recognises someone. | ☐ yes ☐ no | |
| 92 | **OLED wire test** | PuTTY: pkill -f rover_brain.py; sleep 2; python3 ~/brightly_oled.py doctor 30 (touch each OLED wire in turn during the wire test), then start the robot and open Health → OLED face | The wire test says 0 failures (a few glitches fixed by the second try are fine). Health → OLED face says Working; dropouts stay at 0 or very few. | ☐ yes ☐ no | |

## 15. Head and behaviour (alive)

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 93 | **Watches the room** | Robot started, nobody in front, Dashboard open. Settings → Behaviour: Alive ON, Lively ON | The head looks calmly left and right (a little up), now and then a quick glance; it glances toward movement. Dashboard tag: "Watching for people". | ☐ yes ☐ no | |
| 94 | **Face contact** | Stand 1.5 m in front, then walk slowly to its left and right side | The head turns (and tilts up) to keep you in the middle of the picture; the Dashboard shows a yellow box around you; the OLED eyes look your way. | ☐ yes ☐ no | |
| 95 | **Hello + offer of help** | Someone it doesn't know walks in front of it (2 m) | It turns to them and says "Hi, hello there! I am Brightly. Do you require any help?" Banner: "Said hello to someone (front …)". | ☐ yes ☐ no | |
| 96 | **No interest: back to watching** | After the hello, say nothing and walk away (Moves by itself OFF) | About 5 s after the hello it stops paying attention and watches again. It doesn't greet the same person again for a few minutes. | ☐ yes ☐ no | |
| 97 | **Interest: it helps** | After the hello say "yes" (or ask something, or stand close looking at it) | "Wonderful. How may I help you?" (or an answer); tag "Helping someone"; the head keeps looking at you. | ☐ yes ☐ no | |
| 98 | **Moves by itself (wheels lifted first!)** | Settings → Behaviour → Moves by itself ON (confirm). Lift the wheels, stand in front, walk 2 m back | After a hello the wheels turn toward you for up to 5 s; with nobody interested it drives back to its spot. Any arrow press in the console pauses it for 20 s. | ☐ yes ☐ no | |
| 99 | **"Follow me" (on the floor)** | Moves by itself ON, robot on the floor. Say "follow me" and walk slowly away, then turn a corner | "I shall follow you." It keeps about 1 m behind you, turns its body when you go to the side, stops for obstacles. "Stop following" stops it. | ☐ yes ☐ no | |
| 100 | **Its spot** | Settings → Behaviour → This is its spot. Drive it 1-2 m away, then say "go back to your spot" | It turns, drives back near the spot (within ~30 cm: dead reckoning drifts) and faces the way it faced. | ☐ yes ☐ no | |
| 101 | **Crisis: calms people** | Press Crisis. Stand in front of it | It turns to you, says "I can see you. I am Brightly, a rescue robot. Please stay calm…", the console gets "Person seen … about … m", and every ~20 s a new safety line. It does not drive to you by itself. | ☐ yes ☐ no | |
| 102 | **Switched off = head down and still** | Press the ON button (OFF), then ON again | OFF: the head goes to the front and down to the mark, then relaxes; no watching. ON: it looks up, a small stretch, watching again. | ☐ yes ☐ no | |
| 103 | **The Pi stays cool while watching** | Settings → Behaviour on (Alive), leave it 10 minutes. Then Health → CPU temperature and What uses the processor | The temperature card is green under 75 °C, amber 75-79 °C (Brightly watches less), red from 80 °C (the Pi slows itself down; then it rests the camera until under 72 °C). It shows the last hour's highest value. What uses the processor lists the programs (brain, camera, watching people…). | ☐ yes ☐ no | |
| 104 | **What makes the heat** | Health → What uses the processor, while the tablet ears listen and someone talks | The list changes: speech to text (whisper) shows up while it turns speech into text, the camera / watching people while Alive is on. Nothing stays near 100 % when the robot is idle. | ☐ yes ☐ no | |

## 16. Session 11: chatbot, languages, crisis plan, smart, sensors

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 105 | **School chatbot reachable** | Dashboard → School chatbot → Test it | ✓ working and the chatbot's hello. ✗ = the Pi can't reach the service: Brightly answers everything itself meanwhile. | ☐ yes ☐ no | |
| 106 | **School questions go to the chatbot** | Tablet: ask a school question (fees, library time), then "which direction are you looking?" | The school question gets the chatbot's answer (Dashboard card: Last: …). The robot question gets Brightly's own answer. | ☐ yes ☐ no | |
| 107 | **Chatbot off and on keeps the address** | Dashboard → School chatbot: switch off, ask a school question, switch on | Off: Brightly answers itself. On again: the same address, nothing to type. | ☐ yes ☐ no | |
| 108 | **Customer and operator on separate tracks** | Console chat: type something as operator. Then on the tablet: "what did I ask last?" | It answers with the customer's own question (never the operator's). | ☐ yes ☐ no | |
| 109 | **Steady head for photos** | With Alive on: "remember my face, I am <name>" in front of the camera | The head stays still on you (no glances, no hello) until the photos are done; then "who am I?" works. | ☐ yes ☐ no | |
| 110 | **Face contact while talking** | Stand in front of the robot and talk to it from the tablet; move a little | The head keeps your face in the picture; no new "Hi, hello there!" in the middle of the talk. | ☐ yes ☐ no | |
| 111 | **Hears another language** | Settings → Languages: "Hears other languages" (needs ggml-base.bin). Say a sentence in Hindi / Tamil / Telugu | Last heard: that language. It answers in it (eSpeak or a Piper voice). | ☐ yes ☐ no | |
| 112 | **Crisis: asks the operator** | Switch to Crisis | It says it is asking its operator; the Dashboard Crisis card and the red banner show 3 choices and a countdown. | ☐ yes ☐ no | |
| 113 | **Crisis: no answer → searches** | Crisis, don't press anything for the wait time (Settings → Crisis plan) | Card: decided by itself, "Search for people…"; it looks around and calls out. | ☐ yes ☐ no | |
| 114 | **Crisis: asks people, leaves those who know** | Stand in front: answer "yes", then (second try) "no need, I already know the way", then "I'm hurt" | yes → guided / told the way to the exit; no need → "I will look for others" and leaves you; hurt → stays, HURT alert with where you are. | ☐ yes ☐ no | |
| 115 | **Greeting fits the day** | Walk up to the robot (Alive on, online) | A short hello that fits the time of day (and a special day if there is one); someone it knows gets a personal hello. | ☐ yes ☐ no | |
| 116 | **The room now** | Dashboard → The room now, with 2-3 people in view | Lists each person, where, how long, talking / waiting / together. | ☐ yes ☐ no | |
| 117 | **Steps into a heated argument** | Two people act a loud argument near the tablet (no wake word) | It says one calm, human line (not "I am Brightly…"); the operator gets an alert. Not again for 90 s. | ☐ yes ☐ no | |
| 118 | **Quiet during side talk** | Two people in front of it talk to each other through the tablet | It stays quiet (log: people are talking to each other). | ☐ yes ☐ no | |
| 119 | **Sketch v4.2 and its sensors** | Upload v4.2; Serial Monitor `?`, or Drive → What the Arduino says | READY rover_motor v4.2 mega; the status lists the sensors it found. | ☐ yes ☐ no | |
| 120 | **Data tab** | Console → Data with one sensor plugged in | Its tile shows a value, its chart fills in every second; unplugged sensors say "not plugged in · where". | ☐ yes ☐ no | |
| 121 | **Rear guard** | Rear sonar fitted: hand 10 cm behind it, press Back (wheels lifted) | It refuses (BLOCKED backward: rear …cm); without the hand it reverses. | ☐ yes ☐ no | |
| 122 | **Battery voltage** | Data → Battery vs a multimeter on the battery (robot standing still) | Within 0.2 V (else change Divider under Alarm levels). | ☐ yes ☐ no | |

## 17. Session 12: microphone, photos, watching, tracking, chatbot

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 123 | **USB mic answers** | Settings → Robot's own microphone → USB microphone (device auto). Stand 1 m away and say "what is your name?" (no "Rover" needed) | The card shows the mic's name, the loudness bar moves when you talk, Last heard shows your words and Brightly answers. If not: the card says why (copy that line), and in PuTTY: python3 ~/brightly_ears.py mics, then python3 ~/brightly_ears.py level | ☐ yes ☐ no | |
| 124 | **Take a photo** | Say or type "take a photo of me", stand in front of the camera | "Say cheese!", then "Done! I have saved the photo in my gallery." Console → Gallery shows it; open, download, delete work | ☐ yes ☐ no | |
| 125 | **Report a blue thing** | Say "report me if you see a blue thing", then hold a blue book in front of the camera, take it away for 10 s, show it again | Each time it appears: a message at the top of the console (with a photo in the Gallery); asked by voice it also says "I can see something blue…". Not again and again while it stays in view. Note any false reports (clothes, posters) | ☐ yes ☐ no | |
| 126 | **Stop reporting** | Say "stop reporting", show the blue thing again | "I shall not report something blue any more"; no more reports, also after a restart | ☐ yes ☐ no | |
| 127 | **Track faces** | Switch Alive off, say "track faces or balls", walk slowly left and right in front of it, then "stop tracking" | The head searches, finds your face, follows it (only faces from then on); "stop tracking" ends it | ☐ yes ☐ no | |
| 128 | **15 s face watching, only real faces** | Alive on. Walk up, get the hello, then stand still without talking | It keeps looking at you about 15 s, then watches the room. A poster or someone's back does not get a hello | ☐ yes ☐ no | |
| 129 | **Chatbot only when needed** | On the tablet ask "hello, how are you?", then a school question it can't know ("what are the library hours?") | Logs: the hello answered by Brightly alone; the school question shows [SCHOOL] → school chatbot. No emoji or title words spoken | ☐ yes ☐ no | |
| 130 | **DHT22 (or DHT11) on D26** | Upload sketch v4.4, plug the DHT22 into D26, type ? in the Serial Monitor | READY … v4.4; the sensors list has dht22, (a DHT11 shows dht11,); Data tab shows temperature + humidity | ☐ yes ☐ no | |

130 tests. Generated from `brightly_static/checks.json` by `tools/make_test_sheet.py`.

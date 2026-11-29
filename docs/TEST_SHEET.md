# Brightly test sheet

Go through these on the real robot and tick what works. The same list is in the portal
(Home → Checks & help), where the results are saved on the robot.

Before you start: robot started with `~/start_rover.sh`, console open at `http://<pi-ip>:8000`,
**wheels lifted** for the driving tests unless a test says "on the floor".


## 1. Start-up

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 1 | **The robot starts** | In PuTTY run ~/start_rover.sh | It ends with "ROVER-1 ready" and a line "[portal] open http://...:8000". No red Python errors (Traceback). | ☐ yes ☐ no | |
| 2 | **The console opens** | On a phone or laptop on the same Wi-Fi open http://<pi-ip>:8000 and type the password | The Home page says "Brightly is ON" and the top shows "robot online". | ☐ yes ☐ no | |

## 2. Power and modes

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 3 | **Switch OFF** | Press the green ON button at the top, confirm | It turns grey OFF, the robot says "Going to sleep". On the Talk page, sending "take me to the library" is refused. | ☐ yes ☐ no | |
| 4 | **Switch ON** | Press the OFF button | It turns green ON and the robot says "I'm awake". | ☐ yes ☐ no | |
| 5 | **Crisis mode** | Press Crisis at the top | The console turns red, a CRISIS banner appears, the robot says "Crisis mode. I am here to help". | ☐ yes ☐ no | |
| 6 | **Change mode by talking** | On the Talk page send "standby mode" | The console turns teal again and the robot says "Back to standby mode". | ☐ yes ☐ no | |

## 3. Driving and safety

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 7 | **Tap to step** | Lift the wheels. Drive page: tap the ▲ button once | The wheels turn forward for about half a second, then stop. | ☐ yes ☐ no | |
| 8 | **Hold to drive** | Hold ▲ for 2 seconds, then let go | The wheels keep turning while you hold and stop within 1 second of letting go. | ☐ yes ☐ no | |
| 9 | **All four directions** | Hold ▲, ▼, ◀, ▶ one after another | Forward, backward, turn left (left wheels back, right wheels forward), turn right. | ☐ yes ☐ no | |
| 10 | **STOP button** | Hold ▲ with one finger, press STOP with another | Stops immediately. | ☐ yes ☐ no | |
| 11 | **Lost connection stops the robot** | Hold ▲ and close the browser tab (or turn off the phone's Wi-Fi) | The robot stops within about 1 second. | ☐ yes ☐ no | |
| 12 | **Obstacle sensors show distances** | Needs Arduino sketch v3 + the 3 sensors. Drive page: put your hand in front of each sensor | The front / left / right numbers change and turn orange/red when close. | ☐ yes ☐ no | |
| 13 | **Stops before hitting things** | Wheels on the floor, drive slowly towards a wall or box | It stops by itself about 25 cm before it (15 cm on the corners) and the console says "Stopped for an obstacle". | ☐ yes ☐ no | |
| 14 | **Won't drive into something** | With a box 15 cm in front, tap ▲, then tap ▼ | ▲ does nothing (the Arduino says BLOCKED), ▼ backs away normally. | ☐ yes ☐ no | |

## 4. Talking and voice

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 15 | **Typed instruction** | Talk page: type "hello, who are you?" and press Send | The answer appears in the conversation and the robot says it out loud. | ☐ yes ☐ no | |
| 16 | **Thinking beep** | Ask a question that needs the AI (e.g. "tell me a fun fact") | A short beep right away, then the answer. | ☐ yes ☐ no | |
| 17 | **How long until it speaks** | After a few answers open Logs and search "first sound" | "[voice] first sound after X s". Write X in the note. Under 1 s is good; slower: try the medium/low voice or the instant voice (Settings). | ☐ yes ☐ no | |
| 18 | **Instant robot voice** | On the Pi: sudo apt install -y espeak-ng. Settings: choose Instant robot voice | Answers start almost immediately in a robotic voice. | ☐ yes ☐ no | |
| 19 | **Quick commands** | Send "move forward", "turn left", "stop", "volume up" | Each works instantly (no beep, no waiting for the AI). | ☐ yes ☐ no | |
| 20 | **Talk with the console's mic** | Talk page → Mic check first. Then hold the 🎤 button, speak, let go | Your words appear as text and the robot acts on them. | ☐ yes ☐ no | |
| 21 | **Tablet ears** | On the tablet open http://<pi-ip>:8000/ears in Chrome, Start, say "Rover, what do you see" | The robot answers. Speech without "Rover" or "Brightly" is ignored. | ☐ yes ☐ no | |

## 5. Memory

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 22 | **Remember by voice** | Send "remember that the canteen opens at 1 pm" | "Okay, I'll remember that." It appears in Teach → long-term facts. | ☐ yes ☐ no | |
| 23 | **Uses what it remembers** | Ask "when does the canteen open?" | It says 1 pm. In Teach that fact shows "used in the last answer". | ☐ yes ☐ no | |
| 24 | **Forget** | Send "forget the canteen" | "Okay, I've forgotten that." and it disappears from the list. | ☐ yes ☐ no | |
| 25 | **Examples** | Teach: switch ON the example about the principal, ask "who is the principal?" | It answers with the example name. Edit it to the real name, or switch it off again. | ☐ yes ☐ no | |
| 26 | **Short-term memory** | Send "my name is Raj", then "what is my name?". Then Teach → Forget this conversation, ask again | First it says Raj; after forgetting it doesn't know. | ☐ yes ☐ no | |

## 6. Personality

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 27 | **Change how it talks** | Personality → Standby: choose an example (e.g. Fun robot for kids), Save, ask something | The next answer uses the new style. | ☐ yes ☐ no | |
| 28 | **See what goes to the AI** | Personality → open "What the robot sends to the AI" | Your text, then the facts, then the places, then the fixed command rules. | ☐ yes ☐ no | |

## 7. Map and guiding

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 29 | **Map shows** | Open Map & guide; try 2D and 3D | The floor plan with named places and the robot; 3D can be rotated. | ☐ yes ☐ no | |
| 30 | **Guide on the map** | Wheels lifted. Send "take me to the library" | "Follow me to the Library", a dashed route appears and the robot moves along it on the map; the wheels turn. | ☐ yes ☐ no | |
| 31 | **Where is …** | Send "where is the washroom?" | Distance and direction, e.g. "about 5 metres away, to my left". | ☐ yes ☐ no | |
| 32 | **Calibrate** | Map → Calibrate: drive forward 2 s, measure cm, Save; turn right 2 s, estimate degrees, Save | Status changes to "calibrated". | ☐ yes ☐ no | |
| 33 | **Real short trip** | Robot at its home spot on the floor, someone watching. Guide to the Corridor | It drives roughly the route on the map. Small errors are normal (no wheel sensors yet): drag the robot on the map to correct. | ☐ yes ☐ no | |
| 34 | **Waits for people** | While it guides, step in front of it | It stops, says "Excuse me, please let me pass", and continues 1 s after you move away. | ☐ yes ☐ no | |
| 35 | **Edit the map** | Map → Edit map → Place, click, name it "Canteen", Save | "Canteen" appears in the Guide buttons and "take me to the canteen" works. | ☐ yes ☐ no | |

## 8. Camera and vision

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 36 | **Camera** | Drive page | Live picture within a few seconds. | ☐ yes ☐ no | |
| 37 | **What do you see** | Coral plugged into a blue USB port. Press "What do you see?" pointing at a chair or a person | It names what's there. With nobody in view it must not say "person". | ☐ yes ☐ no | |
| 38 | **Finds people in crisis mode** | Crisis mode, stand in front of the camera for 30 s | "I can see you. Stay calm…" and a person alert. A red board or a poster alone must not trigger it. | ☐ yes ☐ no | |

## 9. Internet and logs

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 39 | **Works without internet** | Unplug the router's internet (keep the Wi-Fi on). Ask a question | A red "NO INTERNET" banner within ~10 s, the robot says it's offline, answers still come (local model). | ☐ yes ☐ no | |
| 40 | **Logs** | Open Logs, filter Heard / Said / Did | Everything you did in this test is listed with times. | ☐ yes ☐ no | |

## 10. GPS (when the module arrives)

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 41 | **GPS position** | Wire it (see Parts guide), go outside | The GPS chip shows satellites and the Map page shows the coordinates. | ☐ yes ☐ no | |
| 42 | **Stuck warning** | Outside with a fix: lift the robot so the wheels spin in the air, drive forward 20 s | A warning: wheels driven but GPS not moving. | ☐ yes ☐ no | |
| 43 | **Unplugged GPS** | Unplug the GPS, drive around | "GPS not connected", the map keeps working, no warnings. | ☐ yes ☐ no | |

## 11. Power

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 44 | **Pi power is OK** | Health page while driving and talking | "Pi power: ok". If it says under-voltage, the charger is too weak (use the official 5.1 V 3 A supply). | ☐ yes ☐ no | |

44 tests. Generated from `brightly_static/checks.json` by `tools/make_test_sheet.py`.

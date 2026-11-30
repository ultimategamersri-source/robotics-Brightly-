# Brightly test sheet

Go through these on the real robot and tick what works. The same list is in the portal
(page tabs → Checks & help), where the results are saved on the robot.

Before you start: robot started with `~/start_rover.sh`, console open at `http://<pi-ip>:8000`,
**wheels lifted** for the driving tests unless a test says "on the floor".


## 1. Start-up

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 1 | **The robot starts** | In PuTTY run ~/start_rover.sh | It ends with "ROVER-1 ready" and a line "[portal] open http://...:8000". No red Python errors (Traceback). | ☐ yes ☐ no | |
| 2 | **The console opens** | On a phone or laptop on the same Wi-Fi open http://<pi-ip>:8000 and type the password | The Dashboard opens: four number tiles, the live camera, Robot status, and the chat with Brightly on the right (on a phone: the round Brightly button at the bottom right). The top shows "robot online". | ☐ yes ☐ no | |
| 3 | **Dashboard and looks** | Open the Dashboard. Press "Night look" at the bottom of the page tabs, then "Navy look" | Navy look: navy page tabs on the left, light page, navy number tiles. Night look: everything dark. The choice is remembered on that device. | ☐ yes ☐ no | |
| 4 | **Console on a phone** | Open the console on a phone. Tap ☰ (top left), pick a page. Tap the round Brightly picture (bottom right) | The page list slides in and closes after a tap. The chat slides in from the right; ✕ closes it. Nothing is cut off sideways. | ☐ yes ☐ no | |

## 2. Power and modes

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 5 | **Switch OFF** | Press the green ON button at the top, confirm | It turns grey OFF, the robot says "Going to sleep", the chat picture turns grey ("Switched off"). Sending "take me to the library" in the chat is refused. | ☐ yes ☐ no | |
| 6 | **Switch ON** | Press the OFF button | It turns green ON and the robot says "I'm awake". | ☐ yes ☐ no | |
| 7 | **Crisis mode** | Press Crisis at the top | The accents and the page tabs turn red, a CRISIS banner appears, the robot says "Crisis mode. I am here to help". | ☐ yes ☐ no | |
| 8 | **Change mode by talking** | In the chat send "standby mode" | The console turns back to the normal colours and the robot says "Back to standby mode". | ☐ yes ☐ no | |

## 3. Driving and safety

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 9 | **Tap to step** | Lift the wheels. Drive page: tap the ▲ button once | The wheels turn forward for about half a second, then stop. | ☐ yes ☐ no | |
| 10 | **Hold to drive** | Hold ▲ for 2 seconds, then let go | The wheels keep turning while you hold and stop within 1 second of letting go. | ☐ yes ☐ no | |
| 11 | **All four directions** | Hold ▲, ▼, ◀, ▶ one after another | Forward, backward, turn left (left wheels back, right wheels forward), turn right. | ☐ yes ☐ no | |
| 12 | **STOP button** | Hold ▲ with one finger, press STOP with another | Stops immediately. | ☐ yes ☐ no | |
| 13 | **Lost connection stops the robot** | Hold ▲ and close the browser tab (or turn off the phone's Wi-Fi) | The robot stops within about 1 second. | ☐ yes ☐ no | |
| 14 | **Obstacle sensors show distances** | Needs Arduino sketch v3 + the 3 sensors. Drive page: put your hand in front of each sensor | The front / left / right numbers change and turn orange/red when close. | ☐ yes ☐ no | |
| 15 | **Stops before hitting things** | Wheels on the floor, drive slowly towards a wall or box | It stops by itself about 25 cm before it (15 cm on the corners) and the console says "Stopped for an obstacle". | ☐ yes ☐ no | |
| 16 | **Won't drive into something** | With a box 15 cm in front, tap ▲, then tap ▼ | ▲ does nothing (the Arduino says BLOCKED), ▼ backs away normally. | ☐ yes ☐ no | |

## 4. Talking and voice

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 17 | **Typed instruction** | Chat (right side): type "hello, who are you?" and press Send | Your message and Brightly's answer appear in the chat (three dots while it thinks), and the robot says it out loud. | ☐ yes ☐ no | |
| 18 | **Chat shows everything said** | Say something to the tablet ears (or the robot mic) while the console's chat is open | What was heard and Brightly's answer appear in the chat within a few seconds. The chat picture shows Listening / Thinking / Talking. | ☐ yes ☐ no | |
| 19 | **Test the voice** | Settings → Voice → press "Test the voice" | You hear the natural voice and the box says "Natural voice ready, kept loaded (fast)". If it says FAILED, write the grey error text in the note. | ☐ yes ☐ no | |
| 20 | **Voice settings are saved** | Settings → Voice: pick another natural voice model, wait 10 s, press Test the voice. Restart the robot, open Settings again | The new voice is used, and after the restart the same model is still selected. | ☐ yes ☐ no | |
| 21 | **Thinking beep** | Ask a question that needs the AI (e.g. "tell me a fun fact") | A short beep right away, then the answer. | ☐ yes ☐ no | |
| 22 | **How long until it speaks** | After a few answers open Logs and search "first sound" | "[voice] first sound after X s". Write X in the note. Under 1 s is good; slower: try the medium/low voice or the instant voice (Settings). | ☐ yes ☐ no | |
| 23 | **Instant robot voice** | On the Pi: sudo apt install -y espeak-ng. Settings: choose Instant robot voice | Answers start almost immediately in a robotic voice. | ☐ yes ☐ no | |
| 24 | **Quick commands** | Send "move forward", "turn left", "stop", "volume up" | Each works instantly (no beep, no waiting for the AI). | ☐ yes ☐ no | |
| 25 | **Talk with the console's mic** | Drive → Mic check first. Then in the chat hold the 🎤 button, speak, let go | Your words appear in the chat and the robot acts on them. | ☐ yes ☐ no | |
| 26 | **Tablet ears** | On the tablet open http://<pi-ip>:8000/ears in Chrome, Start, say "Rover, what do you see" | The robot answers. Speech without "Rover" or "Brightly" is ignored. | ☐ yes ☐ no | |
| 27 | **Tablet ears listen all the time** | Open /ears on the tablet, tap Start once. Leave it for an hour; reload the page once | It keeps listening (also after the reload) until you press Stop. It pauses while the robot talks or thinks, then listens again. | ☐ yes ☐ no | |
| 28 | **Ears on/off from Settings** | Press Stop on the tablet. On the console open Settings → Tablet ears. Tick "Listen all the time" | After Stop the box is unticked; ticking it starts the tablet listening again within a few seconds. | ☐ yes ☐ no | |

## 5. Memory

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 29 | **Remember by voice** | Send "remember that the canteen opens at 1 pm" | "Okay, I'll remember that." It appears in Teach → long-term facts. | ☐ yes ☐ no | |
| 30 | **Uses what it remembers** | Ask "when does the canteen open?" | It says 1 pm. In Teach that fact shows "used in the last answer". | ☐ yes ☐ no | |
| 31 | **Forget** | Send "forget the canteen" | "Okay, I've forgotten that." and it disappears from the list. | ☐ yes ☐ no | |
| 32 | **Examples** | Teach: switch ON the example about the principal, ask "who is the principal?" | It answers with the example name. Edit it to the real name, or switch it off again. | ☐ yes ☐ no | |
| 33 | **Short-term memory** | In the chat send "my name is Raj", then "what is my name?". Then press the ⟳ button at the top of the chat (new conversation), ask again | First it says Raj; after forgetting it doesn't know. | ☐ yes ☐ no | |

## 6. Personality

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 34 | **Change how it talks** | Teach → How it talks → Standby: choose an example (e.g. Fun robot for kids), Save, ask something | The next answer uses the new style. | ☐ yes ☐ no | |
| 35 | **See what goes to the AI** | Teach → How it talks → open "What the robot sends to the AI" | Your text, then the facts, then the places, then the fixed command rules. | ☐ yes ☐ no | |

## 7. Map and guiding

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 36 | **Map shows** | Open Map & guide; try 2D and 3D | The floor plan with named places and the robot; 3D can be rotated. | ☐ yes ☐ no | |
| 37 | **Guide on the map** | Wheels lifted. Send "take me to the library" | "Follow me to the Library", a dashed route appears and the robot moves along it on the map; the wheels turn. | ☐ yes ☐ no | |
| 38 | **Where is …** | Send "where is the washroom?" | Distance and direction, e.g. "about 5 metres away, to my left". | ☐ yes ☐ no | |
| 39 | **Calibrate** | Map → Calibrate: drive forward 2 s, measure cm, Save; turn right 2 s, estimate degrees, Save | Status changes to "calibrated". | ☐ yes ☐ no | |
| 40 | **Real short trip** | Robot at its home spot on the floor, someone watching. Guide to the Corridor | It drives roughly the route on the map. Small errors are normal (no wheel sensors yet): drag the robot on the map to correct. | ☐ yes ☐ no | |
| 41 | **Waits for people** | While it guides, step in front of it | It stops, says "Excuse me, please let me pass", and continues 1 s after you move away. | ☐ yes ☐ no | |
| 42 | **Edit the map** | Map → Edit map → Place, click, name it "Canteen", Save | "Canteen" appears in the Guide buttons and "take me to the canteen" works. | ☐ yes ☐ no | |

## 8. Camera and vision

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 43 | **Camera** | Dashboard (big camera) and the Drive page | Live picture within a few seconds, with a red LIVE badge. "Pause" on the Dashboard stops it on that screen. | ☐ yes ☐ no | |
| 44 | **What do you see** | Coral plugged into a blue USB port. Press "What do you see?" pointing at a chair or a person | It names what's there. With nobody in view it must not say "person". | ☐ yes ☐ no | |
| 45 | **Add a person** | Teach → People: type your name, tick the consent box, press "Look at the camera · take 3 photos" and look at the camera | "Remembered <name>" and your face appears in the list and on the Dashboard (People it knows). | ☐ yes ☐ no | |
| 46 | **Who am I?** | Stand in front of the camera and say or type "Rover, who am I?" | It answers with your name, politely. | ☐ yes ☐ no | |
| 47 | **Greets people it knows** | Walk out of view for a minute, then come back in front of the camera (standby mode, Settings → People → Greet people it knows ON) | It greets you by name (at most once every 10 minutes). | ☐ yes ☐ no | |
| 48 | **Forget my face** | Say "Rover, forget my face" (or Teach → People → Forget) | It confirms, and you are gone from the list. "Who am I?" no longer knows you. | ☐ yes ☐ no | |
| 49 | **Camera servos move** | Wire the servos (Parts guide, Camera servos). Settings → Camera servos → Wiggle both | The pan servo turns a little left and right, the tilt servo nods, then both stop (no buzzing). | ☐ yes ☐ no | |
| 50 | **Calibrate one full turn** | Settings → Camera servos → Turn once (calibrate). Watch where the camera stops | It turns once round and stops facing the front. Too short: bigger "Seconds for one full turn"; too far: smaller. Save, try again. | ☐ yes ☐ no | |
| 51 | **Nudge to the front** | Settings → Camera servos → ◀ Nudge left / Nudge right ▶ until the camera looks straight ahead | Small steps each press. Later scans start and end facing this front. | ☐ yes ☐ no | |
| 52 | **Look around** | Look around page → Look around now (or say "Rover, look around") | 8 photos round the robot + one of the floor, what it found per direction, an AI description (when online) and it speaks a short summary. The cable never winds up (it turns back). | ☐ yes ☐ no | |
| 53 | **Finds people in crisis mode** | Crisis mode, stand in front of the camera for 30 s | "I can see you. Stay calm…" and a person alert. A red board or a poster alone must not trigger it. | ☐ yes ☐ no | |

## 9. Internet and logs

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 54 | **Works without internet** | Unplug the router's internet (keep the Wi-Fi on). Ask a question | A red "NO INTERNET" banner within ~10 s, the robot says it's offline, answers still come (local model). | ☐ yes ☐ no | |
| 55 | **Logs** | Open Logs, filter Heard / Said / Did | Everything you did in this test is listed with times. | ☐ yes ☐ no | |

## 10. GPS (when the module arrives)

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 56 | **GPS position** | Wire it (see Parts guide), go outside | The GPS chip shows satellites and the Map page shows the coordinates. | ☐ yes ☐ no | |
| 57 | **Stuck warning** | Outside with a fix: lift the robot so the wheels spin in the air, drive forward 20 s | A warning: wheels driven but GPS not moving. | ☐ yes ☐ no | |
| 58 | **Unplugged GPS** | Unplug the GPS, drive around | "GPS not connected", the map keeps working, no warnings. | ☐ yes ☐ no | |

## 11. Power

| # | Test | How | Expected | Works? | Notes |
|---|---|---|---|---|---|
| 59 | **Pi power is OK** | Health page while driving and talking | "Pi power: ok". If it says under-voltage, the charger is too weak (use the official 5.1 V 3 A supply). | ☐ yes ☐ no | |

59 tests. Generated from `brightly_static/checks.json` by `tools/make_test_sheet.py`.

# Runs the real rover_brain.py --portal against the fakes (started by run_fake_robot.sh).
# FAKE_CLOUD=1: $W/cloud.txt "gemini=ok|busy|chatbusy|down|404 nvidia=ok|down" (chatbusy: 503 for chat, hearing works)
import sys, os, importlib.util
REPO = os.environ['REPO']; W = os.environ['W']
sys.path.insert(0, REPO)
spec = importlib.util.spec_from_file_location('rb', os.path.join(REPO, 'rover_brain.py'))
rb = importlib.util.module_from_spec(spec); spec.loader.exec_module(rb)
rb.SERIAL_PORT = open(os.path.join(W, 'pty.txt')).read().strip()
def fake_vision(prompt, jpegs):            # stands in for Gemini vision in the look-around scan
    open(os.path.join(W, 'vision_prompt.txt'), 'w').write(f'{len(jpegs)} images\n' + prompt)
    return ("Front: a person looking at the camera.\nLeft: an open doorway.\nNo hazards seen. Most open: left.\n"
            "SAY: How delightful, I can see someone in front of me. The doorway to the left is clear.", 'gemini (fake)')
rb._vision_ai = fake_vision
if os.environ.get('FAKE_CLOUD'):           # a fake Gemini + NVIDIA; $W/cloud.txt: "gemini=ok|busy|down|404 nvidia=ok|down"
    def fake_cloud():
        sys.path.insert(0, os.path.join(REPO, 'software', 'llm'))
        from brightly_llm import FailoverLLM, providers as P
        import time as _t
        def transport(url, headers, body, timeout):
            try:
                mode = dict(x.split('=') for x in open(os.path.join(W, 'cloud.txt')).read().split())
            except Exception:
                mode = {}
            who = 'gemini' if 'googleapis' in url else 'nvidia'
            m = mode.get(who, 'ok')
            with open(os.path.join(W, 'cloud_calls.txt'), 'a') as f:
                f.write(f"{who} {m}\n")
            hearing = who == 'gemini' and 'audio/wav' in str(body)[:4000]
            if m == 'chatbusy':                           # busy for chat questions, hearing still works
                m = 'ok' if hearing else 'busy'
            if m == 'busy':
                return P.HttpResponse(503, {}, {"error": {"code": 503, "message": "This model is currently experiencing high demand.", "status": "UNAVAILABLE"}})
            if m == '404':
                return P.HttpResponse(404, {}, {"error": {"message": "models/x is not found"}})
            if m == 'down':
                _t.sleep(min(timeout, 2))
                raise P.ProviderError(P.NETWORK, 'network error: timed out')
            if hearing:                                   # hearing: what $W/say.txt says, in $W/say_lang.txt
                try:
                    said = open(os.environ.get('FAKE_SAY_FILE') or os.path.join(W, 'say.txt')).read().strip()
                except Exception:
                    said = 'what is your name'
                try:
                    lang = open(os.path.join(W, 'say_lang.txt')).read().strip() or 'en'
                except Exception:
                    lang = 'en'
                with open(os.path.join(W, 'cloud_calls.txt'), 'a') as f:
                    f.write(f"  heard: {said!r} ({lang})\n")
                return P.HttpResponse(200, {}, {"candidates": [{"content": {"parts": [
                    {"text": f"LANG: {lang}\nTEXT: {said}"}]}}]})
            text = f"Certainly, this is {who} speaking. [CMD:NORMAL:S:0]"
            import json as _j, re as _re                  # session 12: a school fact it can't know -> [SCHOOL]
            last = ''
            try:
                last = body['contents'][-1]['parts'][0]['text'] if who == 'gemini' else body['messages'][-1]['content']
            except Exception:
                pass
            if '[SCHOOL]' in _j.dumps(body) and _re.search(r'library|fees?\b|admission|timetable|uniform|geb', last, _re.I):
                text = "[SCHOOL]"
                if os.path.exists(os.path.join(W, 'ai_unsure')):  # session 15: like the real AI did for KK
                    text = "I'm afraid I don't know about that. I can call a person for you. [CMD:NORMAL:S:0]"
            # session 16: head / photo / watch requests in words the quick commands don't know -> action tags,
            # like the real AI does with the ACTION_RULES (the last one wrongly adds a wheel tag: it must not drive)
            if '[LOOK:' in _j.dumps(body):
                for rx, reply in [(r"gaze .*ahead|what'?s ahead of you", "Looking to the front. [LOOK:FRONT]"),
                                  (r"glance (?:to (?:your|the) )?left", "Glancing to the left. [LOOK:LEFT]"),
                                  (r"selfie|snap me|capture this moment", "Of course, smile! [PHOTO:me]"),
                                  (r"(?:let me know|give me a shout) (?:whenever|when|if) (?:a |an )?(\w+)",
                                   "I shall tell you whenever I see a {0}. [WATCH:{0}]"),
                                  (r"call off (?:the|all the) lookouts?", "Very well, I will stop. [UNWATCH:ALL]"),
                                  (r"do your own thing with your head", "Back to looking around. [LOOK:FREE]"),
                                  (r"chin up|noggin", "Looking up. [LOOK:UP] [CMD:FAST:F:3]")]:
                    m_ = _re.search(rx, last, _re.I)
                    if m_:
                        text = reply.format(*m_.groups())
                        break
            with open(os.path.join(W, 'cloud_calls.txt'), 'a') as f:
                f.write(f"  asked: {last[-80:]!r} -> {text[:30]!r}\n")
            try:                                          # the last instructions it got (session 14 checks)
                system = (body['systemInstruction']['parts'][0]['text'] if who == 'gemini'
                          else body['messages'][0]['content'])
                open(os.path.join(W, 'cloud_prompt.txt'), 'w').write(system)
            except Exception:
                pass
            if who == 'gemini':
                return P.HttpResponse(200, {}, {"candidates": [{"content": {"parts": [{"text": text}]}}]})
            return P.HttpResponse(200, {}, {"choices": [{"message": {"content": text}}]})
        rb.CLOUD_LLM = FailoverLLM([P.GeminiProvider('fake', 'gemini-fake'), P.nvidia_provider('fake', 'nvidia-fake')],
                                   transport=transport, timeout_s=3)
        print("  Cloud LLM: FAKE gemini + nvidia ($W/cloud.txt)")
        rb.CLOUD_LLM.start_watch(every_s=2)
        rb.threading.Thread(target=rb._first_ai_check, daemon=True).start()
    rb.init_cloud_llm = fake_cloud
sys.argv = ['rover_brain.py', '--portal']
rb.main()

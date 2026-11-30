"""Voice + portal instructions for ~/rover_brain.py (run once; safe to run again).

Adds:
  * handle_instruction(ser, text, source): ONE place that runs a command (quick command,
    else LLM), used by the console, the portal's Instruct box / mic, and the robot's ears.
  * a "robot is talking" flag so the ears don't hear the robot's own voice.
  * --portal now passes handle_instruction to the portal (enables Instruct + mic).
  * --ears udp|usb starts brightly_ears.py (ESP32-S3 + INMP441 mic, or a USB mic).

Needs patch_voice.py and patch_phase4.py applied first. Backup: ~/rover_brain.py.bak_instruct
"""
import os
import shutil
import sys

p = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/rover_brain.py')
s = open(p).read()
MARK = '# INSTRUCT-HOOK v1'
if MARK in s:
    sys.exit('already patched')


def need(cond, what):
    if not cond:
        sys.exit(f'NOT patched: {what}. Send ~/rover_brain.py to Claude.')


# 1. "robot is talking" flag in the streaming voice loop
need('# STREAMING-VOICE v1' in s, 'run patch_voice.py first')
old = "_speech_started = False\n"
need(s.count(old) == 1, 'speech queue not found')
s = s.replace(old, """_speech_started = False
_speaking = threading.Event()
_speech_ended_at = 0.0


def _robot_is_talking():
    \"\"\"True while speaking, and for 0.7 s after (room echo), so the ears ignore it.\"\"\"
    return _speaking.is_set() or not _speech_q.empty() or time.time() - _speech_ended_at < 0.7
""")
old = """        clean, cached, ticket = _speech_q.get()
        try:"""
need(s.count(old) == 1, 'speech loop not found')
s = s.replace(old, """        clean, cached, ticket = _speech_q.get()
        _speaking.set()
        try:""")
old = """        finally:
            ticket.done.set()"""
need(s.count(old) == 1, 'speech loop end not found')
s = s.replace(old, """        finally:
            ticket.done.set()
            if _speech_q.empty():
                global _speech_ended_at
                _speech_ended_at = time.time()
                _speaking.clear()""")

# 2. handle_instruction() before main(), and the main loop uses it
old = "def main():\n"
need(s.count(old) == 1, 'main() not found')
s = s.replace(old, MARK + '''
_brain_lock = threading.Lock()
_history = []


def handle_instruction(ser, user_input, source='console'):
    """Run one instruction (typed, from the portal, or heard). Returns what the robot said."""
    global _history
    with _brain_lock:
        if source != 'console':
            print(f"\\nYou ({source}): {user_input}")
        words = re.sub(r'[^\\w ]', '', user_input).strip().upper()
        if words in EMERGENCY_STOP:
            execute_movement(ser, 'NORMAL', 'S', 0)
            speak("Stopped!"); print("Emergency stop.")
            reply = "Stopped!"
        else:
            t0 = time.time()
            quick = match_quick(user_input)
            if quick:
                reply, action = quick
                dispatch(ser, user_input, reply, [(action, "quick command")])
                print(f"  ({time.time()-t0:.3f}s)  <- instant")
            else:
                print("ROVER-1: ...", end='\\r', flush=True)
                llm_reply = ask_llm(user_input, _history)
                action_source_pairs = resolve_actions(user_input, llm_reply)
                clean = dispatch(ser, user_input, llm_reply, action_source_pairs)
                print(f"  ({time.time()-t0:.1f}s)")
                reply = clean or llm_reply
        _history.append({'user': user_input, 'bot': reply})
        _history = _history[-8:]
        if source != 'console':
            print("You: ", end='', flush=True)
        return reply


def main():
''')
start = s.find("\n        t0 = time.time()\n", s.find("\ndef main():", s.find(MARK))) + 1
end = s.find("\n    if ser:\n        ser.close()", start)
need(start > 1 and end > start, 'main loop not found')
block = s[start:end]
need('match_quick(user_input)' in block and 'ask_llm(user_input, history)' in block
     and block.count('dispatch(') == 2, 'main loop looks different')
s = s[:start] + "        handle_instruction(ser, user_input)\n" + s[end:]

# 3. portal gets the instruction hook; 4. --ears
old = """    if '--portal' in sys.argv:
        try:
            import brightly_portal
            brightly_portal.start_embedded(ser, _ser_lock, speak, CLOUD_LLM)
        except Exception as e:
            print(f"  Portal failed to start: {e}")
"""
need(s.count(old) == 1, 'run patch_phase4.py first (portal hook not found)')
s = s.replace(old, """    _portal = None
    if '--portal' in sys.argv:
        try:
            import brightly_portal
            _portal = brightly_portal.start_embedded(
                ser, _ser_lock, speak, CLOUD_LLM,
                instruct=lambda text: handle_instruction(ser, text, 'portal'))
        except Exception as e:
            print(f"  Portal failed to start: {e}")
    if '--ears' in sys.argv:
        i = sys.argv.index('--ears')
        src = sys.argv[i + 1] if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith('-') else 'udp'
        try:
            import brightly_ears
            _ears = brightly_ears.start(src, lambda text: handle_instruction(ser, text, 'ears'),
                                        is_busy=_robot_is_talking)
            if _portal is not None:
                _portal.ears = _ears
        except Exception as e:
            print(f"  Ears failed to start: {e}")
""")

bak = p + '.bak_instruct'
if not os.path.exists(bak):
    shutil.copy(p, bak)
open(p, 'w').write(s)
print('patched', p, '(backup:', bak + ')')

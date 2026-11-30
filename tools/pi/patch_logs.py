"""Crisis logging + offline switch for ~/rover_brain.py (run once; safe to rerun).

Adds:
  * brightly_log.install(): every line the brain prints (and errors) is saved to
    ~/brightly_logs/<day>.jsonl and shown in the portal's Logs tab; typed console commands too.
  * brightly_net watchdog: internet gone -> skip the cloud models at once and use the local model,
    say "I've lost the internet...", and the portal shows a red OFFLINE banner. Back -> cloud again.
  * clearer local-model messages: "[LLM: local]" when it answers, an honest reply when it's down.

Needs patch_voice.py, patch_phase4.py, patch_instruct.py first. Backup: ~/rover_brain.py.bak_logs
"""
import os
import shutil
import sys

p = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/rover_brain.py')
s = open(p).read()
MARK = '# LOGS-NET v1'
if MARK in s:
    sys.exit('already patched')


def swap(old, new, what):
    global s
    if s.count(old) != 1:
        sys.exit(f'NOT patched ({what} not found). Run the earlier patches, or send ~/rover_brain.py to Claude.')
    s = s.replace(old, new)


swap("def _ask_cloud(user_message, history):\n", MARK + '''
_net = None


def _log_only(kind, text):
    """Put something in the logs without printing it."""
    try:
        import brightly_log
        brightly_log.event(kind, text, src='brain')
    except Exception:
        pass


def _net_changed(online):
    if online:
        speak("I'm back online.")
    else:
        speak("I've lost the internet connection. Switching to my offline brain.")


def _ask_cloud(user_message, history):
''', '_ask_cloud')

swap('''def ask_llm(user_message, history):
    if CLOUD_LLM is not None:
        text = _ask_cloud(user_message, history)
        if text:
            return text
''', '''def ask_llm(user_message, history):
    offline = _net is not None and not _net.online
    if CLOUD_LLM is not None and offline:
        print("  [LLM: no internet -> local model straight away]")
    if CLOUD_LLM is not None and not offline:
        text = _ask_cloud(user_message, history)
        if text:
            return text
        if _net is not None:
            _net.check_now()            # cloud failed: is the internet gone?
''', 'ask_llm start')

swap('''        with urllib.request.urlopen(req, timeout=180) as resp:
            return json.loads(resp.read().decode()).get('content', '').strip()
''', '''        with urllib.request.urlopen(req, timeout=180) as resp:
            text = json.loads(resp.read().decode()).get('content', '').strip()
        print("  [LLM: local]")
        return text
''', 'local model call')

swap('''    except Exception as e:
        print(f"  [LLM err: {e}]")
        return "Got it. [CMD:NORMAL:S:0]"
''', '''    except Exception as e:
        print(f"  [LLM err: local model not answering: {e}]")
        return "Sorry, I can't think right now: my offline brain is not running. [CMD:NORMAL:S:0]"
''', 'local model error')

swap('''        if source != 'console':
            print(f"\\nYou ({source}): {user_input}")
''', '''        if source != 'console':
            print(f"\\nYou ({source}): {user_input}")
        else:
            _log_only('heard', f"You (console): {user_input}")
''', 'handle_instruction (run patch_instruct.py first)')

swap('''            print("You: ", end='', flush=True)
''', '''            sys.__stdout__.write("You: "); sys.__stdout__.flush()   # prompt only, not logged
''', 'prompt reprint')

swap('''def main():
    global SPEAK_ENABLED
''', '''def main():
    global SPEAK_ENABLED, _net
    try:
        import brightly_log
        brightly_log.install('brain')
    except Exception as e:
        print(f"  Logs: not saved ({e})")
''', 'main()')

swap('''    init_cloud_llm()
    local_ok = check_server()
''', '''    init_cloud_llm()
    try:
        import brightly_net
        _net = brightly_net.start(on_change=_net_changed)
        print("  Internet watch: on (offline -> local model at once)")
    except Exception as e:
        print(f"  Internet watch: off ({e})")
    local_ok = check_server()
''', 'init_cloud_llm call')

bak = p + '.bak_logs'
if not os.path.exists(bak):
    shutil.copy(p, bak)
open(p, 'w').write(s)
print('patched', p, '(backup:', bak + ')')

"""Phase 4 hooks for ~/rover_brain.py: --portal flag, and say WHY vision saw nothing."""
import os, shutil, sys
p = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/rover_brain.py')
s = open(p).read()
done = []

old_detect = """        if result.returncode == 0:
            data = json.loads(result.stdout.strip())
            return [(d['label'], d['score']) for d in data]
    except Exception as e:"""
new_detect = """        reason = ' '.join(l[7:].strip() for l in result.stderr.splitlines()
                          if l.startswith('VISION:'))
        if result.returncode == 0:
            data = json.loads(result.stdout.strip())
            if not data and reason:
                print(f"  [vision: {reason}]")
            return [(d['label'], d['score']) for d in data]
        print(f"  [vision worker failed: {reason or result.stderr.strip()[-200:]}]")
    except Exception as e:"""

old_init = """            VISION_ENABLED = True
            print(f" ready! (worker test ok)")"""
new_init = """            VISION_ENABLED = True
            warn = [l[7:].strip() for l in result.stderr.splitlines()
                    if l.startswith('VISION:') and 'nothing recognised' not in l]
            print(" ready! (worker test ok)" if not warn else f" started, but: {warn[0]}")"""

old_portal = """    start_keepalive(ser)
"""
new_portal = """    start_keepalive(ser)
    if '--portal' in sys.argv:
        try:
            import brightly_portal
            brightly_portal.start_embedded(ser, _ser_lock, speak, CLOUD_LLM)
        except Exception as e:
            print(f"  Portal failed to start: {e}")
"""

for name, old, new in (('vision reasons', old_detect, new_detect),
                       ('vision startup warning', old_init, new_init),
                       ('--portal', old_portal, new_portal)):
    if new in s:
        done.append(f'{name}: already there')
    elif s.count(old) == 1:
        s = s.replace(old, new)
        done.append(f'{name}: added')
    else:
        sys.exit(f'NOT patched ({name}: code looks different) - send rover_brain.py to Claude')

bak = p + '.bak_phase4'
if not os.path.exists(bak):
    shutil.copy(p, bak)
open(p, 'w').write(s)
print('\n'.join(done))

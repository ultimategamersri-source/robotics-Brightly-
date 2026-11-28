"""Tablet ears for ~/rover_brain.py: tell the portal when the robot is talking (run once; safe to rerun).
Needs patch_instruct.py first. Backup: ~/rover_brain.py.bak_tablet"""
import os, shutil, sys
p = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/rover_brain.py')
s = open(p).read()
new = """                instruct=lambda text: handle_instruction(ser, text, 'portal'),
                is_busy=_robot_is_talking)"""
if new in s:
    sys.exit('already patched')
old = """                instruct=lambda text: handle_instruction(ser, text, 'portal'))"""
if s.count(old) != 1:
    sys.exit('NOT patched: run patch_instruct.py first, or send ~/rover_brain.py to Claude')
bak = p + '.bak_tablet'
if not os.path.exists(bak):
    shutil.copy(p, bak)
open(p, 'w').write(s.replace(old, new))
print('patched', p, '(backup:', bak + ')')

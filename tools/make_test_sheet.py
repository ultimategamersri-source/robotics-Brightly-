#!/usr/bin/env python3
"""Writes docs/TEST_SHEET.md from brightly_static/checks.json (the Checks & help page was removed in session 11;
the sheet is in the console under Settings > Guides). Run after editing checks.json:  python3 tools/make_test_sheet.py"""
import json, os
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
checks = json.load(open(os.path.join(root, 'brightly_static', 'checks.json'), encoding='utf-8'))
out = ['# Brightly test sheet', '',
       'Go through these on the real robot and tick what works (print it, or open it in the console:',
       'Settings → Guides → Test sheet).', '',
       'Before you start: robot started with `~/start_rover.sh`, console open at `http://<pi-ip>:8000`,',
       '**wheels lifted** for the driving tests unless a test says "on the floor".', '',
       'Testing everything from fresh: go through the groups in order. Session 11\'s new things are group 16.',
       '"Tablet:" = say it to the tablet ears (or the robot\'s microphone).', '']
group, n = None, 0
for c in checks:
    if c['group'] != group:
        group = c['group']
        out += ['', f'## {group}', '', '| # | Test | How | Expected | Works? | Notes |', '|---|---|---|---|---|---|']
    n += 1
    cell = lambda s: s.replace('|', '/').replace('\n', ' ')
    out.append(f"| {n} | **{cell(c['title'])}** | {cell(c['how'])} | {cell(c['expect'])} | ☐ yes ☐ no | |")
out += ['', f'{n} tests. Generated from `brightly_static/checks.json` by `tools/make_test_sheet.py`.', '']
open(os.path.join(root, 'docs', 'TEST_SHEET.md'), 'w', encoding='utf-8').write('\n'.join(out))
print(f'wrote docs/TEST_SHEET.md ({n} tests)')

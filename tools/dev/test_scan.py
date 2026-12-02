#!/usr/bin/env python3
"""Look-around checks without a robot (session 10b: KK saw the same person counted twice).
Run: python3 tools/dev/test_scan.py   -> prints ALL OK"""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import brightly_scan as b

fails = 0


def check(name, ok, info=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' | {info}' if info else ''))
    fails += not ok


FOV = 62
# photo plan: no blind strips, as few photos as possible (they were 45° apart at ±90°: 17° overlap each)
for pl in (90, 60, 45, 30):
    plan = b.spread(pl, FOV)
    gaps = [plan[i + 1] - plan[i] for i in range(len(plan) - 1)]
    check(f'±{pl}°: no blind strip between photos, and as few photos as possible',
          all(g <= FOV for g in gaps) and len(plan) == -(-2 * pl // FOV) + 1, str(plan))
    back = b.behind_plan(pl, FOV)
    check(f'±{pl}°: behind photos inside the head\'s reach', all(abs(x) <= pl for x in back), str(back))
    seen_front = {(d + 180) % 360 - 180 for d in plan}
    seen_back = {((180 + d) + 180) % 360 - 180 for d in back}
    twice = [d for d in seen_back if any(abs(((d - f) + 180) % 360 - 180) < FOV - 4 for f in seen_front)]
    check(f'±{pl}°: no side photographed twice (front pass and behind pass)', not twice, f'{plan} / behind {back}')
check('±90°: 4 photos in front (was 5), 2 behind', len(b.spread(90, FOV)) == 4 and len(b.behind_plan(90, FOV)) == 2)


def view(i, deg, faces=(), bodies=(), names=None, strangers=None, objects=None):
    return {'i': i, 'deg': deg, 'dir': b.direction_name(deg), 'face_x': [list(f) for f in faces],
            'person_x': list(bodies), 'people': names if names is not None else sorted({n for n, _ in faces if n}),
            'strangers': strangers if strangers is not None else sum(1 for n, _ in faces if not n),
            'objects': objects if objects is not None else ([['person', 0.8]] if faces or bodies else [])}


# one stranger standing at 0°, on the edge of the photos at -30° and +30°
vs = [view(0, -30, faces=[(None, 0.97)], bodies=[0.97]), view(1, 30, bodies=[0.02])]
ps = b.merge_people(vs, FOV)
check('a person on the edge of two photos counts once', len(ps) == 1, str(ps))
check('... and is said once', b.local_summary(vs, None, ps)['spoken'] == 'I can see a person.', b.local_summary(vs, None, ps)['spoken'])
# Raj in two photos (right, and the behind photo that reaches round to the right)
vs = [view(0, 90, faces=[('Raj', 0.5)]), view(1, 152, faces=[('Raj', 0.02)])]
check('a known person in two photos counts once', len(b.merge_people(vs, FOV)) == 1)
# two different people close together stay two
vs = [view(0, 0, faces=[('Raj', 0.45), ('Lena', 0.55)])]
check('two people side by side stay two', len(b.merge_people(vs, FOV)) == 2)
# two strangers 40° apart stay two
vs = [view(0, -30, bodies=[0.5]), view(1, 30, bodies=[0.4])]
check('two strangers far apart stay two', len(b.merge_people(vs, FOV)) == 2)
# old Coral helper: "person" without a position still counts (once per photo)
vs = [{'i': 0, 'deg': 0, 'dir': 'front', 'objects': [['person', 0.8]], 'people': [], 'strangers': 0}]
check('a person without a position still counts', len(b.merge_people(vs, FOV)) == 1)
prompt = b.vision_prompt(view_list := [view(0, 0, bodies=[0.5])], None, None, 'standby', b.merge_people(view_list, FOV))
check('the vision AI is told not to count anyone twice', 'never count the same person' in prompt and 'each counted once: 1' in prompt)
print('ALL OK' if not fails else f'FAILED {fails}')
sys.exit(1 if fails else 0)

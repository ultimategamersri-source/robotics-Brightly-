#!/usr/bin/env python3
"""Fake world for the fake robot: one person (a face photo) standing somewhere around the robot.
Every camera picture is drawn from where the robot's HEAD (pan/tilt, from fake_arduino.py's servos.json)
and BODY (turning/driving from the wheel commands) point, so head tracking and following run in a
closed loop with the real face detector (YuNet) - like on the real robot, just simpler.

    python3 tools/dev/fake_world.py W FACE.jpg
Control file $W/person.json (the test changes it):
    {"angle": 30, "dist": 2.0, "visible": true}   where the person is, relative to where the robot
                                                  started (+ = right), metres; moved there at walking pace
Writes: $W/world.jpg (the camera picture; $W/camsrc points to it), $W/dist.txt (front ultrasonic sees
the person when they are straight ahead), $W/world_state.json (robot pose, person, what the camera sees).
Session 16 knobs: FAKE_CAM_HFOV=50 (the camera's real view), FAKE_SERVO_SCALE=1.8 (the head turns 1.8x what the
servo is told): the robot must learn them (brightly_learn.py).
"""
import json
import math
import os
import random
import sys
import time

from PIL import Image, ImageDraw

W = sys.argv[1]
FACE = Image.open(sys.argv[2]).convert('RGB')
fw, fh = FACE.size
FACE = FACE.crop((int(fw * 0.35), int(fh * 0.31), int(fw * 0.74), int(fh * 0.80)))   # around Lena's face
# FAKE_CAM_HFOV: the fake camera's real view (the robot's Settings may say otherwise); FAKE_SERVO_SCALE: the head
# really turns this many degrees per servo degree (a cheap servo: KK's head turned too far, then came back)
HFOV = float(os.environ.get('FAKE_CAM_HFOV', '62'))
VFOV, CAM_H, FACE_H = HFOV * 48.0 / 62.0, 0.3, 1.5
SCALE = float(os.environ.get('FAKE_SERVO_SCALE', '1'))
FOCAL = 320 / math.tan(math.radians(HFOV / 2))
MPS5, DPS5, MIN_PWM, MAX_PWM = 0.35, 90.0, 90, 255


def pwm_level(level):
    return MIN_PWM + (MAX_PWM - MIN_PWM) * (max(1, min(9, level)) - 1) / 8


def pwm_pct(p):
    if p == 0:
        return 0.0
    v = MIN_PWM + (MAX_PWM - MIN_PWM) * (min(100, abs(p)) - 1) / 99
    return v if p > 0 else -v


def read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_atomic(path, data, binary=False):
    tmp = path + '.tmp'
    with open(tmp, 'wb' if binary else 'w') as f:
        f.write(data)
    os.replace(tmp, path)


rx = ry = rh = 0.0                    # robot: metres, heading degrees (0 = where it started, + = right)
px, py = 0.0, 2.0                     # person (world): starts 2 m in front
# the room all around: a 360° strip (x = degrees right of the start, y = degrees up), so the picture moves when
# the head or the body turns, like a real room (the Camera check measures that)
PXD = FOCAL * math.radians(1)          # picture pixels per degree near the middle
PANO_W, PANO_UP = int(360 * PXD), 70   # degrees of room above / below straight ahead in the strip
pano = Image.new('RGB', (PANO_W + 700, int(2 * PANO_UP * PXD)), (70, 80, 95))
d = ImageDraw.Draw(pano)
random.seed(3)
for _ in range(700):                  # furniture-ish shapes so the picture isn't flat
    x, y = random.randint(0, PANO_W), random.randint(0, pano.size[1])
    d.rectangle([x, y, x + random.randint(20, 90), y + random.randint(10, 40)], fill=(90 + random.randint(0, 60),) * 3)
pano.paste(pano.crop((0, 0, 700, pano.size[1])), (PANO_W, 0))     # wrap around
MIRROR = os.environ.get('FAKE_CAM_MIRROR', '')                       # 'x' / 'xy': a mirrored / upside-down camera
open(os.path.join(W, 'camsrc'), 'w').write(os.path.join(W, 'world.jpg'))
last = time.time()
while True:
    now = time.time()
    dt, last = min(0.2, now - last), now
    sv = read_json(os.path.join(W, 'servos.json'), {})
    want = read_json(os.path.join(W, 'person.json'), {'angle': 0, 'dist': 2.0, 'visible': True})
    # the robot moves as the wheel commands say (same model as brightly_nav)
    dr, lvl = sv.get('dir', 'S'), int(sv.get('speed', 5) or 5)
    v = w = 0.0
    if dr in ('F', 'B'):
        v = MPS5 * pwm_level(lvl) / pwm_level(5) * (1 if dr == 'F' else -1)
    elif dr in ('L', 'R'):
        w = DPS5 * pwm_level(lvl) / pwm_level(5) * (1 if dr == 'R' else -1)
    elif dr == 'M':
        ul, ur = [pwm_pct(p) / pwm_level(5) for p in sv.get('wheels', (0, 0))]
        v, w = MPS5 * (ul + ur) / 2, DPS5 / 0.85 * (ul - ur) / 2
    rh += w * dt
    rx += v * dt * math.sin(math.radians(rh))
    ry += v * dt * math.cos(math.radians(rh))
    # the person walks (1 m/s at most) toward where the test wants them (relative to the robot's start)
    tx = want.get('dist', 2) * math.sin(math.radians(want.get('angle', 0)))
    ty = want.get('dist', 2) * math.cos(math.radians(want.get('angle', 0)))
    step = math.hypot(tx - px, ty - py)
    if step > 1e-3:
        k = min(1.0, 1.0 * dt / step)
        px, py = px + (tx - px) * k, py + (ty - py) * k
    # where the person is seen from the robot
    dist = max(0.3, math.hypot(px - rx, py - ry))
    bearing = (math.degrees(math.atan2(px - rx, py - ry)) - rh + 180) % 360 - 180
    pan = float(sv.get('pan', 0)) * SCALE if sv.get('cfg') else 0.0          # where the head REALLY points
    tilt = float(sv.get('tilt', 0)) * SCALE if sv.get('cfg') else 0.0
    off = bearing - pan                                      # degrees right of where the camera points
    elev = math.degrees(math.atan2(FACE_H - CAM_H, dist)) - tilt
    look = (rh + pan) % 360
    x0 = int(look * PXD - 320) % PANO_W
    y0 = int((PANO_UP - tilt) * PXD - 240)
    img = pano.crop((x0, y0, x0 + 640, y0 + 480))
    seen = False
    if want.get('visible', True) and abs(off) < HFOV / 2 + 5 and abs(elev) < VFOV / 2 + 5:
        face_w = max(12, int(0.16 * FOCAL / dist * 1.5))     # the crop is ~1.5x the face width
        face_h = int(face_w * FACE.size[1] / FACE.size[0])
        cx = 320 + math.tan(math.radians(off)) * FOCAL
        cy = 240 - math.tan(math.radians(elev)) * FOCAL
        img.paste(FACE.resize((face_w, face_h)), (int(cx - face_w / 2), int(cy - face_h / 2)))
        seen = True
    if 'x' in MIRROR:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    if 'y' in MIRROR:
        img = img.transpose(Image.FLIP_TOP_BOTTOM)
    import io
    b = io.BytesIO()
    img.save(b, 'JPEG', quality=80)
    write_atomic(os.path.join(W, 'world.jpg'), b.getvalue(), binary=True)
    front = int(dist * 100) if abs(bearing) < 15 and want.get('visible', True) else -1
    write_atomic(os.path.join(W, 'dist.txt'), f'{front} -1 -1')
    write_atomic(os.path.join(W, 'world_state.json'), json.dumps(
        {'robot': [round(rx, 2), round(ry, 2), round(rh, 1)], 'person': [round(px, 2), round(py, 2)],
         'dist': round(dist, 2), 'bearing': round(bearing, 1), 'pan': pan, 'tilt': tilt, 'seen': seen,
         'off': round(off, 1)}))
    time.sleep(0.06)

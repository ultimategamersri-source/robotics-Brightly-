#!/usr/bin/env python3
"""Brightly's OLED face: a small 128x64 I2C OLED (SSD1306 0.96" or SH1106 1.3") on the Pi shows eyes
with emotions that follow the robot: happy, talking, listening, hearing, thinking, sleeping, sad
(offline), alert (crisis), love (it recognised someone), surprised (obstacle), waiting (calling a person).

Wiring (Pi header): VCC -> pin 17 (3.3 V), GND -> pin 9, SDA -> pin 3 (GPIO2), SCL -> pin 5 (GPIO3).
Once on the Pi:  sudo raspi-config nonint do_i2c 0 ; sudo apt install -y i2c-tools python3-pil
(It talks to /dev/i2c-1 directly: one transfer per screen row. python3-smbus is only a fallback.)
Check:           i2cdetect -y 1      (shows 3c, sometimes 3d)

Environment (optional): OLED = auto (default: use it when one answers on I2C) | ssd1306 | sh1106 | off |
file:/path.png (no hardware: writes the picture to a file, for testing); OLED_ADDR (0x3C), OLED_BUS (1),
OLED_FLIP=1 (screen mounted upside down).

Try it without the robot program running (it would hold the screen):
  python3 brightly_oled.py demo            every emotion for 3 s on the OLED
  python3 brightly_oled.py show love       one emotion
  python3 brightly_oled.py sheet out.png   all emotions in one picture (no OLED needed)
  python3 brightly_oled.py doctor          step-by-step check with test pictures + a 20 s wire test
  python3 brightly_oled.py doctor 60       ... with a 60 s wire test (touch each wire while it runs)
"""
import math
import os
import random
import sys
import threading
import time

W, H = 128, 64
EMOTIONS = ('happy', 'talking', 'listening', 'hearing', 'thinking', 'sleeping', 'sad', 'alert',
            'love', 'surprised', 'waiting', 'curious', 'sleepy', 'focused', 'caring')

try:
    from PIL import Image, ImageDraw
except ImportError:          # the brain still runs without the face
    Image = ImageDraw = None


# ───────────────────────── drawing ─────────────────────────
class Face:
    """Keeps the eye movement between frames (looking around, blinking)."""

    def __init__(self):
        self.look = [0.0, 0.0]
        self.target = [0.0, 0.0]
        self.next_look = 0
        self.next_blink = time.time() + 2
        self.blink_t = -1
        self.smile_until = 0
        self.next_smile = time.time() + 6
        self.gaze = None                 # (x, y) -1..1: where the person is (the life engine), eyes look there

    def _blink(self, now):
        """Eye openness 0..1."""
        if self.blink_t < 0 and now > self.next_blink:
            self.blink_t = now
        if self.blink_t >= 0:
            k = (now - self.blink_t) / 0.18
            if k >= 1:
                self.blink_t = -1
                self.next_blink = now + 2.5 + random.random() * 3.5
                return 1.0
            return max(0.08, abs(1 - 2 * k))
        return 1.0

    def _move(self, now, wander=True, tx=0.0, ty=0.0):
        if wander and self.gaze:
            self.target = [float(self.gaze[0]), -float(self.gaze[1]) * 0.6]
        elif wander:
            if now > self.next_look:
                self.target = [random.uniform(-1, 1), random.uniform(-0.6, 0.6)]
                if random.random() < 0.35:
                    self.target = [0.0, 0.0]
                self.next_look = now + 1.5 + random.random() * 2.5
        else:
            self.target = [tx, ty]
        for i in (0, 1):
            self.look[i] += (self.target[i] - self.look[i]) * 0.35

    def draw(self, emotion, now=None):
        now = time.time() if now is None else now
        img = Image.new('1', (W, H), 0)
        d = ImageDraw.Draw(img)
        e = emotion if emotion in EMOTIONS else 'happy'
        getattr(self, '_' + e)(d, now)
        return img

    # basic shapes ---------------------------------------------------------
    @staticmethod
    def _eye(d, cx, cy, w, h, open_=1.0, r=9):
        h2 = max(2, int(h * open_))
        d.rounded_rectangle((cx - w // 2, cy - h2 // 2, cx + w // 2, cy + h2 // 2), radius=min(r, h2 // 2), fill=1)

    @staticmethod
    def _arc_eye(d, cx, cy, w=30, thick=6):
        """Happy ^ eye (like the Brightly logo)."""
        box = (cx - w // 2, cy - w // 2 + 4, cx + w // 2, cy + w // 2 + 4)
        d.arc(box, 190, 350, fill=1, width=thick)

    def _eyes(self, d, now, w=30, h=32, dy=0, wander=True, tx=0.0, ty=0.0, blink=True):
        self._move(now, wander, tx, ty)
        o = self._blink(now) if blink else 1.0
        lx, ly = int(self.look[0] * 10), int(self.look[1] * 7)
        for cx in (40, 88):
            self._eye(d, cx + lx, 28 + dy + ly, w, h, o)
        return lx, ly

    # emotions -------------------------------------------------------------
    def _happy(self, d, now):
        if now > self.next_smile:                       # now and then a big ^^ smile
            self.smile_until = now + 1.6
            self.next_smile = now + 7 + random.random() * 6
        if now < self.smile_until:
            for cx in (40, 88):
                self._arc_eye(d, cx, 26)
            d.arc((52, 40, 76, 56), 20, 160, fill=1, width=3)
        else:
            self._eyes(d, now)

    def _talking(self, d, now):
        for cx in (40, 88):
            self._arc_eye(d, cx, 20)
        h = 3 + int(9 * abs(math.sin(now * 11) * math.cos(now * 6.3)))
        d.rounded_rectangle((52, 50 - h // 2, 76, 50 + h // 2 + 1), radius=min(4, h // 2 + 1), fill=1)

    def _listening(self, d, now):
        self._eyes(d, now, w=30, h=34, wander=False)
        k = 0.5 + 0.5 * math.sin(now * 3)                # little "listening" waves at the sides
        for i in range(1 + int(k * 2.5)):
            d.arc((2 - i * 5, 18 - i * 3, 14 + i * 5, 40 + i * 3), 120, 240, fill=1, width=2)
            d.arc((114 - i * 5, 18 - i * 3, 126 + i * 5, 40 + i * 3), 300, 60, fill=1, width=2)

    def _hearing(self, d, now):
        self._eyes(d, now, w=34, h=36, dy=-4, wander=False, blink=False)
        for i in range(9):                               # sound bars
            h = 2 + int(8 * abs(math.sin(now * 9 + i * 0.9)))
            x = 37 + i * 6
            d.rectangle((x, 58 - h, x + 3, 58 + 1), fill=1)

    def _thinking(self, d, now):
        lx, ly = self._eyes(d, now, w=28, h=30, wander=False, tx=0.9, ty=-0.9)
        d.rectangle((0, 34 + ly, W, H), fill=0)          # half-closed, looking up
        d.rectangle((44, 50, 84, 52), fill=1)            # flat mouth
        n = int(now * 2.5) % 4                           # . .. ...
        for i in range(n):
            d.ellipse((104 + i * 7 - 2, 54 - 2, 104 + i * 7 + 2, 54 + 2), fill=1)

    def _sleeping(self, d, now):
        for cx in (40, 88):
            d.rounded_rectangle((cx - 14, 32, cx + 14, 35), radius=1, fill=1)
        for i in range(3):                               # z Z Z floating up
            t = (now * 0.5 + i / 3) % 1
            s = 3 + i * 2
            x, y = 100 + i * 8, int(30 - t * 26)
            d.line((x, y, x + s, y), fill=1)
            d.line((x + s, y, x, y + s), fill=1)
            d.line((x, y + s, x + s, y + s), fill=1)

    def _sad(self, d, now):
        self._eyes(d, now, w=28, h=28, dy=4, wander=False, tx=0, ty=0.5)
        for cx, s in ((40, 1), (88, -1)):                # lids droop to the outside
            d.polygon([(cx - 20, 0), (cx + 20, 0), (cx + 20, 25 - 9 * s), (cx - 20, 25 + 9 * s)], fill=0)
        d.arc((50, 50, 78, 66), 200, 340, fill=1, width=3)

    def _alert(self, d, now):
        self._eyes(d, now, w=30, h=30, dy=2)
        for cx, s in ((40, 1), (88, -1)):                # determined: inner corners down
            d.polygon([(cx - 20, 0), (cx + 20, 0), (cx + 20, 20 + 9 * s), (cx - 20, 20 - 9 * s)], fill=0)
        if int(now * 2) % 2:                             # blinking "!"
            d.rectangle((62, 46, 65, 56), fill=1)
            d.rectangle((62, 59, 65, 62), fill=1)

    def _love(self, d, now):
        s = 1 + 0.12 * math.sin(now * 8)                 # beating hearts
        for cx in (40, 88):
            r = 8 * s
            cy = 26
            d.ellipse((cx - 2 * r, cy - r, cx, cy + r), fill=1)
            d.ellipse((cx, cy - r, cx + 2 * r, cy + r), fill=1)
            d.polygon([(cx - 2 * r + 1, cy + 3), (cx + 2 * r - 1, cy + 3), (cx, cy + 2.4 * r)], fill=1)
        d.arc((50, 44, 78, 58), 20, 160, fill=1, width=3)

    def _surprised(self, d, now):
        for cx in (40, 88):
            d.ellipse((cx - 15, 10, cx + 15, 40), fill=1)
            d.ellipse((cx - 5, 20, cx + 5, 30), fill=0)
        d.ellipse((58, 46, 70, 60), outline=1, width=3)

    def _curious(self, d, now):
        """One eye bigger, looking at what caught its attention."""
        self._move(now, True)
        o = self._blink(now)
        lx, ly = int(self.look[0] * 10), int(self.look[1] * 7)
        self._eye(d, 40 + lx, 30 + ly, 26, 26, o)
        self._eye(d, 88 + lx, 27 + ly, 32, 38, o)
        d.ellipse((60, 50, 68, 58), outline=1, width=2)

    def _sleepy(self, d, now):
        """Heavy eyelids, slow blinks."""
        lx, ly = self._eyes(d, now, w=30, h=30, dy=4, wander=False, tx=0, ty=0.3, blink=False)
        k = 0.55 + 0.25 * abs(math.sin(now * 0.8))      # the lids sink and lift
        d.rectangle((0, 0, W, int(13 + 30 * k) + ly), fill=0)
        d.rectangle((50, 52, 78, 54), fill=1)

    def _focused(self, d, now):
        """Narrow eyes and straight brows, looking at the person it follows."""
        lx, ly = self._eyes(d, now, w=30, h=16, dy=4, wander=True)
        for cx in (40, 88):
            d.rectangle((cx - 15 + lx, 14 + ly, cx + 15 + lx, 16 + ly), fill=1)

    def _caring(self, d, now):
        """Soft, kind eyes and a small smile (crisis: talking to someone who needs help)."""
        self._eyes(d, now, w=28, h=30, dy=2, wander=True)
        for cx, s in ((40, 1), (88, -1)):                # lids a little lower at the outside
            d.polygon([(cx - 20, 0), (cx + 20, 0), (cx + 20, 16 - 4 * s), (cx - 20, 16 + 4 * s)], fill=0)
        d.arc((52, 46, 76, 58), 20, 160, fill=1, width=2)

    def _waiting(self, d, now):
        tx = math.sin(now * 1.4)                         # looks left and right for a person
        self._eyes(d, now, w=26, h=30, wander=False, tx=tx, ty=0)
        d.text((22, 52), 'calling a person', fill=1)


# ───────────────────────── screens ─────────────────────────
class _RawBus:
    """The Pi's I2C bus through /dev/i2c-N: one write() = one I2C transaction of any length (up to 8 KB),
    so a whole row of the screen goes in ONE transaction (smbus needs 5 for it, 2 bytes of overhead each).
    Fewer transactions = fewer chances for a glitch on the wires."""

    I2C_SLAVE = 0x0703

    def __init__(self, bus):
        import fcntl
        self._fcntl = fcntl
        self.fd = os.open(f'/dev/i2c-{bus}', os.O_RDWR)
        self._addr = None

    def write(self, addr, data):
        if addr != self._addr:
            self._fcntl.ioctl(self.fd, self.I2C_SLAVE, addr)
            self._addr = addr
        os.write(self.fd, bytes(data))

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass


class _SmbusBus:
    """Fallback: python3-smbus / smbus2, at most 32 bytes per transaction."""

    def __init__(self, bus):
        try:
            from smbus2 import SMBus
        except ImportError:
            from smbus import SMBus
        self.b = SMBus(bus)

    def write(self, addr, data):
        data = bytes(data)
        ctrl, rest = data[0], data[1:]
        for i in range(0, len(rest), 31):
            self.b.write_i2c_block_data(addr, ctrl, list(rest[i:i + 31]))

    def close(self):
        pass


def _open_bus(bus):
    try:
        return _RawBus(bus)
    except (OSError, ImportError):
        return _SmbusBus(bus)


def _now_heat():
    """A few words on the Pi at this moment (for the dropout message): temperature, power, throttling."""
    out = []
    try:
        with open('/sys/class/thermal/thermal_zone0/temp') as f:
            out.append(f"{int(f.read()) / 1000:.0f} °C")
    except (OSError, ValueError):
        pass
    try:
        import subprocess
        r = subprocess.run(['vcgencmd', 'get_throttled'], capture_output=True, text=True, timeout=2).stdout
        bits = int(r.strip().split('=')[1], 16)
        if bits & 0x1:
            out.append('power too LOW right now')
        elif bits & 0x10000:
            out.append('power dipped since start')
        if bits & 0xC:
            out.append('Pi slowing down (heat)')
    except Exception:
        pass
    return ', '.join(out)


class I2CScreen:
    """SSD1306 / SH1106 128x64 over I2C (no extra libraries). Sends only the rows that changed, a whole
    row per transaction, retries a failed transaction once, and every 10 s redraws everything + repeats
    the set-up (a screen that reset itself after a power dip, or a row spoiled by a glitch, heals itself)."""

    REFRESH_S = 10.0

    def __init__(self, kind='ssd1306', addr=0x3C, bus=1):
        self.addr, self.kind = addr, kind
        self.bus = _open_bus(bus)
        self.transport = 'i2c-dev' if isinstance(self.bus, _RawBus) else 'smbus'
        init = [0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40, 0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8,
                0xDA, 0x12, 0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF]
        if kind == 'sh1106':
            init = [0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40, 0xAD, 0x8B, 0xA1, 0xC8, 0xDA, 0x12,
                    0x81, 0xCF, 0xD9, 0x1F, 0xDB, 0x40, 0x32, 0xA4, 0xA6, 0xAF]
        self._init = init
        self._last = [None] * 8          # what each of the 8 rows ("pages") shows now: send only changes
        self._full_t = 0.0
        self.writes = self.retried = 0   # transactions sent / glitches fixed by sending again
        try:
            self._cmd(init)
        except OSError:
            self.bus.close()
            raise
        self._full_t = time.time()

    def reinit(self):
        """After a dropout (loose wire, power dip) the screen may have reset: set it up again, redraw all."""
        self._last = [None] * 8
        self._cmd(self._init)
        self._full_t = time.time()

    def _write(self, data):
        self.writes += 1
        try:
            self.bus.write(self.addr, data)
        except OSError:
            time.sleep(0.004)            # one quick second try: most glitches are a single bad transfer
            self.bus.write(self.addr, data)
            self.retried += 1

    def _cmd(self, cmds):
        self._write([0x00] + list(cmds))         # 0x00 = "commands follow": all of them in one go

    def _data(self, data):
        self._write(b'\x40' + bytes(data))       # 0x40 = "picture bytes follow"

    @staticmethod
    def pages_of(img):
        """Mode '1' 128x64 picture -> 8 rows of 128 bytes (each byte = 8 pixels down, bit 0 on top)."""
        px = img.tobytes()            # mode '1': 16 bytes per row, MSB = left pixel
        pages = []
        for p in range(8):
            row = bytearray(W)
            for bit in range(8):
                line = px[(p * 8 + bit) * 16:(p * 8 + bit + 1) * 16]
                for xb in range(16):
                    v = line[xb]
                    if v:
                        for k in range(8):
                            if v & (0x80 >> k):
                                row[xb * 8 + k] |= 1 << bit
            pages.append(bytes(row))
        return pages

    def show(self, img):
        if time.time() - self._full_t > self.REFRESH_S:   # self-healing: set-up again + redraw everything
            self._full_t = time.time()
            self._cmd(self._init[1:])                    # without "display off": no flicker
            self._last = [None] * 8
        pages = self.pages_of(img)
        changed = [p for p in range(8) if self._last[p] != pages[p]]
        if not changed:
            return
        if self.kind == 'sh1106':     # page mode, 132 columns with the picture at column 2
            for p in changed:
                self._cmd([0xB0 + p, 0x02, 0x10])
                self._data(pages[p])
                self._last[p] = pages[p]
            return
        p0, p1 = changed[0], changed[-1]  # SSD1306: the changed rows (and those between) in one transaction
        self._cmd([0x21, 0, W - 1, 0x22, p0, p1])
        self._data(b''.join(pages[p0:p1 + 1]))
        for p in range(p0, p1 + 1):
            self._last[p] = pages[p]

    def off(self):
        try:
            self._cmd([0xAE])
        except Exception:
            pass


class FileScreen:
    """No hardware: writes the face as a PNG (4x bigger, light blue on black) for tests/preview."""

    def __init__(self, path):
        self.path = path

    def show(self, img):
        big = img.convert('L').resize((W * 4, H * 4), Image.NEAREST)
        col = Image.merge('RGB', (big.point(lambda v: v * 0.55), big.point(lambda v: v * 0.85), big))
        tmp = self.path + '.tmp.png'
        col.save(tmp)
        os.replace(tmp, self.path)

    def off(self):
        pass


def find_screen(setting=None):
    """The screen to use, or (None, reason)."""
    s = (setting or os.environ.get('OLED', 'auto')).strip().lower()
    if Image is None:
        return None, 'Pillow missing (sudo apt install -y python3-pil)'
    if s in ('off', 'none', '0', 'no'):
        return None, 'switched off (OLED=off)'
    if s.startswith('file:'):
        return FileScreen(setting[5:] if setting else os.environ['OLED'][5:]), 'picture file'
    addr = int(os.environ.get('OLED_ADDR', '0x3C'), 0)
    bus = int(os.environ.get('OLED_BUS', '1'))
    if not os.path.exists(f'/dev/i2c-{bus}'):
        return None, f'I2C is off (no /dev/i2c-{bus}: sudo raspi-config nonint do_i2c 0, then reboot)'
    kind = s if s in ('ssd1306', 'sh1106') else 'ssd1306'
    addrs = [addr] if 'OLED_ADDR' in os.environ else [0x3C, 0x3D]
    last = ''
    for a in addrs:
        try:
            scr = I2CScreen(kind, a, bus)
            return scr, f'{kind} at {hex(a)}'
        except ImportError:
            return None, 'no access to the I2C bus (sudo apt install -y python3-smbus)'
        except OSError as e:
            last = str(e)
    return None, f'no OLED answered on I2C bus {bus} at {", ".join(hex(a) for a in addrs)} ({last})'


# ───────────────────────── follows the robot ─────────────────────────
class OledFace:
    """Picks the emotion from the robot's state ~10 times a second and draws it."""

    def __init__(self, screen, status=None, fps=6):
        self.screen, self.status, self.fps = screen, status or (lambda: {}), fps
        self.face = Face()
        self.emotion = 'happy'
        self.event = None             # (emotion, until): short reactions (love, surprised)
        self._alert_t = time.time()   # alerts newer than this are new (the list keeps only the last 20)
        self._started = time.time()
        self.running = True
        self.errors = 0
        self.dropouts = self.recovered = self.frames = 0
        self._said_t = self._gone_t = self.gone_s = 0.0
        self.last_error = None

    def react(self, emotion, seconds=3.0):
        """Show an emotion for a few seconds (e.g. react('love') when it recognises someone)."""
        self.event = (emotion, time.time() + seconds)

    def pick(self, st):
        now = time.time()
        for a in (st.get('alerts') or []):                     # new alerts -> short reactions
            if a.get('t', 0) > self._alert_t:
                self._alert_t = a['t']
                if a.get('kind') == 'person':
                    self.react('love', 3.5)
                elif a.get('kind') == 'obstacle':
                    self.react('surprised', 2.5)
        self.face.gaze = st.get('gaze')
        if st.get('power') is False:
            return 'sleeping'
        if self.event and now < self.event[1]:
            return self.event[0]
        if st.get('talking'):
            return 'talking'
        if st.get('thinking'):
            return 'thinking'
        if st.get('ears') == 'hearing':
            return 'hearing'
        if st.get('help') == 'calling':
            return 'waiting'
        if st.get('online') is False:
            return 'sad'
        if st.get('mood') in EMOTIONS:                         # the life engine: curious, focused, caring...
            return st['mood']
        if st.get('mode') == 'crisis':
            return 'alert'
        if st.get('ears') == 'listening':
            return 'listening'
        return 'happy'

    def run(self):
        flip = os.environ.get('OLED_FLIP', '') in ('1', 'true', 'yes')
        while self.running:
            t0 = time.time()
            try:
                st = self.status() or {}
            except Exception:
                st = {}
            self.emotion = self.pick(st)
            try:
                img = self.face.draw(self.emotion, t0)
                if self.errors and hasattr(self.screen, 'reinit'):
                    self.screen.reinit()             # it was gone: set it up again before drawing
                self.screen.show(img.rotate(180) if flip else img)
                self.frames += 1
                if self.errors:
                    self.recovered += 1
                    self.gone_s += time.time() - self._gone_t
                self.errors = 0
            except Exception as e:       # loose wire / power dip: keep trying, but don't flood the screen
                if not self.errors:
                    self._gone_t = time.time()
                self.errors += 1
                self.dropouts += 1
                self.last_error = (time.time(), str(e), _now_heat())
                if time.time() - self._said_t > 60:
                    self._said_t = time.time()
                    when = self.last_error[2]
                    print(f"  [oled] the screen stopped answering ({e}){' at ' + when if when else ''}; "
                          f"{self.dropouts} dropout(s) in {max(1, round((time.time() - self._started) / 60))} min. "
                          f"Check its 4 wires (firm, short, away from the motors) and that only ONE Brightly runs.")
                time.sleep(min(10, self.errors))     # wait longer while it stays gone
            time.sleep(max(0.0, 1 / self.fps - (time.time() - t0)))

    def summary(self):
        """For the console's Health page: is it working, how often it drops out, the last problem."""
        scr = self.screen
        le = self.last_error
        return {'on': True, 'screen': getattr(self, 'name', ''), 'transport': getattr(scr, 'transport', 'file'),
                'emotion': self.emotion, 'frames': self.frames, 'answering': self.errors == 0,
                'dropouts': self.dropouts, 'recovered': self.recovered,
                'glitches_fixed': getattr(scr, 'retried', 0), 'transactions': getattr(scr, 'writes', 0),
                'minutes': round((time.time() - self._started) / 60, 1), 'gone_s': round(self.gone_s, 1),
                'last_error': {'t': le[0], 'error': le[1], 'pi': le[2]} if le else None}

    def stop(self):
        self.running = False
        self.screen.off()


_FACE = None
WHY = 'not started'            # why there is no face (for the console)


def start(status=None):
    """Start the face (when a screen is there). Returns the OledFace or None."""
    global _FACE, WHY
    scr, why = find_screen()
    WHY = why
    if scr is None:
        print(f"  OLED face: off ({why})")
        return None
    _FACE = OledFace(scr, status)
    _FACE.name = why
    threading.Thread(target=_FACE.run, daemon=True, name='oled').start()
    print(f"  OLED face: on ({why})")
    return _FACE


def summary():
    return _FACE.summary() if _FACE is not None else {'on': False, 'why': WHY}


def get():
    return _FACE


def _sheet(path):
    f = Face()
    tiles = []
    for i, e in enumerate(EMOTIONS):
        f.next_smile = 1e18 if e == 'happy' else f.next_smile
        f.look = [0, 0]
        tiles.append((e, f.draw(e, 1000.37 + i)))
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    out = Image.new('RGB', (cols * (W * 2 + 12) + 12, rows * (H * 2 + 30) + 12), (20, 24, 36))
    d = ImageDraw.Draw(out)
    for i, (e, img) in enumerate(tiles):
        x, y = 12 + (i % cols) * (W * 2 + 12), 12 + (i // cols) * (H * 2 + 30)
        big = img.convert('L').resize((W * 2, H * 2), Image.NEAREST)
        out.paste(Image.merge('RGB', (big.point(lambda v: v * 0.55), big.point(lambda v: v * 0.85), big)), (x, y))
        d.text((x, y + H * 2 + 4), e, fill=(220, 230, 255))
    out.save(path)
    print('saved', path)


def _bus_speed(bus):
    """The I2C clock in Hz the Pi set (from the device tree), or None."""
    for path in (f'/sys/class/i2c-adapter/i2c-{bus}/of_node/clock-frequency',
                 '/proc/device-tree/soc/i2c@7e804000/clock-frequency'):
        try:
            with open(path, 'rb') as f:
                b = f.read()
            if len(b) >= 4:
                return int.from_bytes(b[:4], 'big')
        except OSError:
            continue
    return None


def stress(scr, seconds=20, flip=False):
    """Draw as fast as possible, every row every time (much more traffic than the robot makes), and count
    problems. Returns (frames, glitches fixed by a retry, failures)."""
    face, frames, fails = Face(), 0, 0
    r0 = getattr(scr, 'retried', 0)
    end = time.time() + seconds
    emos = ('happy', 'talking', 'hearing', 'love')
    while time.time() < end:
        img = face.draw(emos[int(time.time() / 2.5) % len(emos)])
        try:
            if hasattr(scr, '_last'):
                scr._last = [None] * 8               # send everything, every frame
            scr.show(img.rotate(180) if flip else img)
            frames += 1
        except OSError:
            fails += 1
            time.sleep(0.2)
            try:
                scr.reinit()
            except OSError:
                pass
    return frames, getattr(scr, 'retried', 0) - r0, fails


def doctor(stress_s=20):
    """Step-by-step check: prints OK / PROBLEM for each step and what to do. Shows test pictures, then a
    wire test (draws as fast as it can and counts I2C problems)."""
    import glob
    import subprocess
    ok = lambda t: print(f"  OK       {t}")
    bad = lambda t, fix: print(f"  PROBLEM  {t}\n           -> {fix}")
    print("OLED doctor\n")
    if Image is None:
        return bad("Pillow (python3-pil) is missing", "sudo apt install -y python3-pil")
    import PIL
    ok(f"Pillow {PIL.__version__}")
    if not hasattr(ImageDraw.ImageDraw, 'rounded_rectangle'):
        return bad("Pillow is too old (needs 8.2+)", "sudo apt install -y --only-upgrade python3-pil")
    bus = int(os.environ.get('OLED_BUS', '1'))
    if not os.path.exists(f'/dev/i2c-{bus}'):
        return bad(f"I2C is off (no /dev/i2c-{bus}; found: {glob.glob('/dev/i2c-*') or 'none'})",
                   "sudo raspi-config nonint do_i2c 0   then   sudo reboot")
    ok(f"I2C is on (/dev/i2c-{bus})")
    if not os.access(f'/dev/i2c-{bus}', os.R_OK | os.W_OK):
        return bad(f"no permission for /dev/i2c-{bus}", "sudo usermod -aG i2c $USER   then log out and in (or reboot)")
    hz = _bus_speed(bus)
    if hz:
        print(f"  ...      I2C speed: {hz // 1000} kHz" + ("  (slower = more robust: add dtparam=i2c_arm_baudrate=50000 "
                                                         "to /boot/firmware/config.txt, reboot)" if hz > 60000 else "  (slow and robust)"))
    heat = _now_heat()
    if heat:
        print(f"  ...      Pi now: {heat}")
    try:
        running = subprocess.run(['pgrep', '-f', 'rover_brain.py'], capture_output=True, text=True).stdout.split()
    except Exception:
        running = []
    if running:
        print("  NOTE     the robot program is running and also draws on the OLED: the tests below would fight with"
              "\n           it. Stop it first:  pkill -f rover_brain.py")
    found = []
    try:
        try:
            from smbus2 import SMBus
        except ImportError:
            from smbus import SMBus
        b = SMBus(bus)
        for a in range(0x03, 0x78):
            try:
                b.write_quick(a)             # like i2cdetect (an OLED doesn't answer reads)
                found.append(a)
            except OSError:
                pass
        print(f"  ...      devices on I2C bus {bus}: {', '.join(hex(a) for a in found) or 'NONE'}")
    except ImportError:
        pass                                     # no smbus: only try the OLED addresses below
    except Exception as e:
        return bad(f"could not open the I2C bus: {e}", "reboot; check that I2C is on")
    rb = _RawBus(bus)
    oled = []
    for a in (0x3C, 0x3D):
        try:
            rb.write(a, [0x00, 0xE3])            # a "do nothing" command: only checks that it answers
            oled.append(a)
        except OSError:
            pass
    rb.close()
    if not oled:
        return bad("no OLED answers at 0x3C / 0x3D",
                   "check the 4 wires: OLED VCC -> pin 17 (3.3 V), GND -> pin 9, SDA -> pin 3, SCL -> pin 5. "
                   "Read the labels on YOUR board (some are GND VCC SCL SDA, some VCC GND SCL SDA). "
                   "SDA and SCL swapped is the most common mistake. A board with 6-7 pins (D0 D1 RES DC CS) "
                   "is an SPI OLED: tell Claude.")
    addr = oled[0]
    ok(f"an OLED answers at {hex(addr)}")
    print("\n  Now watch the OLED: two tests, 6 seconds each (a frame + the chip name + a face).")
    for kind in ('ssd1306', 'sh1106'):
        try:
            scr = I2CScreen(kind, addr, bus)
            img = Image.new('1', (W, H), 0)
            d = ImageDraw.Draw(img)
            d.rectangle((0, 0, W - 1, H - 1), outline=1)
            d.text((6, 4), f"TEST {kind.upper()}", fill=1)
            d.text((6, 16), f"address {hex(addr)}", fill=1)
            for cx in (44, 84):
                d.rounded_rectangle((cx - 9, 34, cx + 9, 56), radius=6, fill=1)
            print(f"  ...      showing test {kind.upper()} …")
            end = time.time() + 6
            while time.time() < end:
                scr.show(img)
                time.sleep(0.5)
            scr.off()
        except Exception as e:
            bad(f"test {kind} failed: {e}", "a loose wire or a weak supply; check the wires")
    kind = os.environ.get('OLED', 'ssd1306').lower()
    kind = kind if kind in ('ssd1306', 'sh1106') else 'ssd1306'
    if stress_s:
        print(f"\n  WIRE TEST ({stress_s} s, {kind}): the face moves very fast. Gently touch each of the 4 OLED wires one")
        print("  after the other while it runs: a loose wire makes the numbers below jump.")
        try:
            scr = I2CScreen(kind, addr, bus)
            frames, fixed, fails = stress(scr, stress_s, os.environ.get('OLED_FLIP', '') in ('1', 'true', 'yes'))
            scr.off()
            n = scr.writes or 1
            print(f"  ...      {frames} pictures, {scr.writes} transfers: {fixed} glitch(es) fixed by sending again, "
                  f"{fails} failure(s)  ({100.0 * (fixed + fails) / n:.2f} % bad)")
            if fails == 0 and fixed == 0:
                ok("wires and power look solid at this moment")
            elif fails == 0:
                ok(f"a few glitches, all fixed by the second try (the robot does the same): fine")
            else:
                bad(f"{fails} transfer(s) failed twice in a row",
                    "loose / long wires or noise: push the 4 jumpers in firmly (or solder), keep them away from motor "
                    "and servo wires, power the OLED from pin 1/17 (3.3 V) or pin 2/4 (5 V if the board has a "
                    "regulator), slower I2C (dtparam=i2c_arm_baudrate=50000 in /boot/firmware/config.txt, reboot)")
        except Exception as e:
            bad(f"wire test could not run: {e}", "a loose wire or a weak supply; check the wires")
    print("""
  RESULT: tell Claude which test looked right, and the WIRE TEST line:
    TEST SSD1306 sharp with a full frame  -> nothing to set (the robot uses ssd1306)
    only TEST SH1106 looked right          -> echo 'export OLED=sh1106' >> ~/.bashrc && source ~/.bashrc
    upside down                            -> echo 'export OLED_FLIP=1' >> ~/.bashrc && source ~/.bashrc
    half the screen / stretched            -> it is a 128x32 OLED: tell Claude
    nothing at all in both tests           -> wires / power (VCC 3.3 V pin 17, GND pin 9); tell Claude""")


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'demo'
    if cmd == 'sheet':
        _sheet(sys.argv[2] if len(sys.argv) > 2 else 'oled_faces.png')
        sys.exit(0)
    if cmd == 'doctor':
        doctor(int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 20)
        sys.exit(0)
    scr, why = find_screen()
    if scr is None:
        sys.exit(f"No OLED: {why}")
    print(f"OLED: {why}")
    face = Face()
    flip = os.environ.get('OLED_FLIP', '') in ('1', 'true', 'yes')
    todo = [sys.argv[2]] if cmd == 'show' and len(sys.argv) > 2 else list(EMOTIONS)
    try:
        for e in todo:
            print(' ', e)
            end = time.time() + (10 if cmd == 'show' else 3)
            while time.time() < end:
                img = face.draw(e)
                scr.show(img.rotate(180) if flip else img)
                time.sleep(0.08)
    except KeyboardInterrupt:
        pass
    scr.off()

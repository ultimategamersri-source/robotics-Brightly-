#!/usr/bin/env python3
"""Session 16: the head learns its own numbers (brightly_learn.HeadNotes), offline, in simulated time.

    python3 tools/dev/head_learn.py

A made-up servo, camera and person: the robot thinks the picture is 62° across, but in its servo's degrees it is
40° (a servo that turns 1.55x what it is told), so every turn overshoots ("turns too far, then adjusts", KK). The
servo can also be slower than its estimate, so the picture after a turn still moves. Checks: it measures the real size,
it waits longer after a turn, its turns get better (less error, no more turning past the face), the notes are saved
and read back, a changed setting starts the measuring again, a mirrored picture gives a warning (and nothing else),
someone walking does not spoil it, where people appear is counted.
"""
import os
import random
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, REPO)
import brightly_learn as L          # noqa: E402

FAILED, N = [], [0]


def check(name, ok, detail=''):
    N[0] += 1
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"   ({detail})" if detail and not ok else ''))
    if not ok:
        FAILED.append(name)


class Servo:
    """The estimate (what the brain thinks: est_speed) and the real head (slower: real_speed)."""
    def __init__(self, est_speed=60.0, real_speed=60.0):
        self.moves = [(0.0, 0.0, 0.0)]          # (t0, from, to) as the brain sees them
        self.est, self.real_speed = est_speed, real_speed

    def _at(self, t, speed):
        pos = 0.0
        for i, (t0, a0, a1) in enumerate(self.moves):
            if t < t0:
                break
            nxt = self.moves[i + 1][0] if i + 1 < len(self.moves) else None
            start = pos if speed != self.est else a0        # the real servo starts from where it really was
            end_t = t if nxt is None or t < nxt else nxt
            dur = abs(a1 - start) / speed if speed else 0
            k = 1.0 if dur <= 0 else min(1.0, (end_t - t0) / dur)
            pos = start + (a1 - start) * k
        return pos

    def head_at(self, t):                    # the brain's estimate
        return {'pan': self._at(t, self.est), 'tilt': 10.0}

    def real(self, t):
        return self._at(t, self.real_speed)

    def look(self, t, goal):
        self.moves.append((t, self._at(t, self.est), goal))


class Track:
    def __init__(self):
        self.id, self.last, self.face, self.aim, self.dist, self.speed = 7, 0.0, (0.4, 0.3, 0.1, 0.1), [0.5, 0.4], 2.0, 0.0


def run(true_fov=28.0, setting=62.0, real_speed=60.0, seconds=240, mirrored=False, walker=False, notes=None, seed=1):
    """Look at a person who moves to a new spot every 6 s; steer like the life engine does."""
    rng = random.Random(seed)
    notes = notes or L.HeadNotes(os.path.join(tempfile.mkdtemp(prefix='hn_'), 'head_notes.json'))
    sv, tr = Servo(60.0, real_speed), Track()
    person, t, next_pic, next_move, steer_t = 20.0, 0.0, 0.0, 6.0, -9.0
    errs, overs = [], 0
    while t < seconds:
        t = round(t + 0.1, 2)
        if t >= next_move:                                   # they step somewhere else (still in the picture)
            person = sv.real(t) + rng.uniform(-0.42, 0.42) * true_fov
            next_move = t + 6.0
        if walker:
            person += rng.uniform(-3, 3)                      # never still: measurements must not trust it
            tr.speed = 8.0
        if t >= next_pic:                                     # a picture: from where the head REALLY is
            next_pic = t + 0.4
            off = (person - sv.real(t)) / true_fov
            if abs(off) < 0.5:
                tr.last = t
                tr.aim = [0.5 - off if mirrored else 0.5 + off, 0.4 + rng.gauss(0, 0.003)]
                tr.aim[0] += rng.gauss(0, 0.004)
        notes.observe(tr, sv.head_at, None, (setting, 48.0), now=t)
        if notes.wait_more(tr.id, now=t):
            continue                                          # it wants a second still picture after this turn
        # steer like brightly_life._look_at: only from a picture taken after the head (estimate) stopped + settle
        move_end = sv.moves[-1][0] + abs(sv.moves[-1][2] - sv.moves[-1][1]) / sv.est
        if tr.last >= move_end + notes.settle_s() and t - steer_t > 0.15 and tr.last > steer_t:
            fov = notes.fov('pan', setting)
            cur = sv.head_at(t)['pan']
            e = (tr.aim[0] - 0.5) * fov                       # how far right the face is (what the robot thinks)
            if abs(e) > 2.0:
                notes.steered(tr.id, e, 0.0, now=t)
                sv.look(t, cur + notes.gain() * e)
                steer_t = t
                real_err = person - (cur + notes.gain() * e)  # where the turn really ends vs the person
                if abs(person - cur) > 4:
                    errs.append(abs(real_err) / abs(person - cur))   # the part of the way still left (or past it)
                if real_err * (person - cur) < 0 and abs(real_err) > 2:
                    overs += 1
    return notes, errs, overs


print("1. a servo that turns 2.2x what it is told (picture 28 servo degrees across, Settings say 62)")
notes, errs, overs = run()
s = notes.summary((62.0, 48.0))
check("it measured the picture's real size across (28° ± 3)", abs(s['pan']['fov'] - 28) <= 3 and s['pan']['learned'],
      f"{s['pan']}")
check("and uses it: the perception gets the learned size", abs(notes.fov('pan', 62.0) - 28) <= 3)
check("it turns more of the way once it knows (0.8)", notes.gain() == L.FAST_GAIN)
first, last = errs[:6], errs[-20:]
check("its turns got better: less of the way left (or past) after a turn", sum(last) / len(last) < 0.75 * sum(first) / len(first),
      f"first {sum(first) / len(first):.2f}, now {sum(last) / len(last):.2f}")
check("no more turning past the face once it learned", s['overshoot_pct'] is not None and s['overshoot_pct'] <= 10,
      f"{s['overshoot_pct']} %")
check("the console shows it: error after a turn now vs at first", s['err_now'] is not None and s['err_first'] is not None
      and s['err_now'] < s['err_first'], f"{s['err_first']} -> {s['err_now']}")
check("it wrote notes about it", any('measured the picture across' in x['text'] for x in s['log']), f"{s['log']}")

print("2. a servo slower than its estimate (the picture still moves after the estimated end of a turn)")
notes2, errs2, _ = run(true_fov=62.0, real_speed=15.0, seconds=300)
check("a servo 4x slower than its estimate: it waits longer after a turn (more than 0.25 s)", notes2.settle_s() > 0.25,
      f"{notes2.settle_s()}")
check("  ...and wrote why", any('waits' in x['text'] for x in notes2.summary()['log']), f"{notes2.summary()['log']}")
notes3, _, _ = run(true_fov=62.0, real_speed=60.0, seconds=300)
check("a servo as fast as its estimate: it does not wait longer", notes3.settle_s() <= 0.25, f"{notes3.settle_s()}")
check("  ...and the right picture size stays (62° ± 5)", abs(notes3.fov('pan', 62.0) - 62) <= 5, f"{notes3.fov('pan', 62.0)}")

print("3. notes are kept")
notes.save(force=True)
again = L.HeadNotes(notes.path)
check("read back after a restart: the same size", abs(again.fov('pan', 62.0) - notes.fov('pan', 62.0)) < 0.01)
check("a changed setting (Camera check) starts measuring again", again.fov('pan', 54.0) == 54.0 and
      not again.learned('pan'))
again.forget()
check("forget: back to the setting", again.fov('pan', 62.0) == 62.0 and L.HeadNotes(notes.path).fov('pan', 62.0) == 62.0)

print("4. what must not teach it wrong things")
nm, _, _ = run(true_fov=40.0, mirrored=True, seconds=240)
sm = nm.summary((62.0, 48.0))
check("a mirrored picture: a warning, the size is not 'learned' from it", sm['pan']['mirrored'] and not sm['pan']['learned'],
      f"{sm['pan']}")
nw, _, _ = run(true_fov=40.0, walker=True, seconds=120)
check("someone who keeps walking: no measurements from them", nw.summary()['pan']['samples'] == 0,
      f"{nw.summary()['pan']}")

print("5. where people appear")
n5 = L.HeadNotes(os.path.join(tempfile.mkdtemp(prefix='hn_'), 'head_notes.json'))
for b in [-42, -38, -45, -40, -41, 10, -39, -44, 60, -37]:
    n5.person_seen(b)
fav = n5.favourite_dirs()
check("it counts where people appear: mostly left (-45°..-30°)", fav and fav[0][0] in (-45, -30) and fav[0][1] >= 0.3,
      f"{fav}")
check("and says so in its line", 'left' in n5.line(), n5.line())

print(f"\n{N[0] - len(FAILED)} of {N[0]} ok" + (f"; FAILED: {', '.join(FAILED)}" if FAILED else "; FAILED: none"))
sys.exit(1 if FAILED else 0)

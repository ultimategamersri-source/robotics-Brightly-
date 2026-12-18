#!/usr/bin/env python3
"""Offline checks of brightly_control.py (session 16, KK: "i asked it to look at the front .. it is not looking front"):
which short sentences are quick head commands (English / German / Hindi / Tamil), which are NOT (they go to the AI,
which answers with action tags), and the tag parsing.

    python3 tools/dev/control_words.py
Prints "FAILED: none" when every check passed. No robot, no fakes needed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import brightly_control as c   # noqa: E402

fails = []


def check(name, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + name + (f' | {extra}' if extra else ''), flush=True)
    if not ok:
        fails.append(name)


HEAD = {
    # front
    'look at the front': 'front', 'Look at the front.': 'front', 'look front': 'front', 'look forward': 'front',
    'please look straight ahead': 'front', 'can you look to the front please': 'front', 'face forward': 'front',
    'could you face forward please': 'front', 'face the front': 'front', 'look straight': 'front',
    'centre your head': 'front', 'reset your head': 'front', 'eyes front': 'front', 'look in front of you': 'front',
    'turn your head to the front': 'front', 'schau nach vorne': 'front', 'schau mal geradeaus': 'front',
    'saamne dekho': 'front', 'aage dekho': 'front', 'सामने देखो': 'front', 'munnadi paaru': 'front',
    'நேரா பாரு': 'front',
    # left / right
    'look left': 'left', 'look to the left': 'left', 'look a little left': 'left', 'look a bit to the right': 'right',
    'look left a bit': 'left', 'look 30 degrees right': 'right', 'turn your head 30 degrees to the left': 'left',
    'turn your head to the right': 'right', 'turn your head left': 'left', 'schau nach links': 'left',
    'guck mal ein bisschen nach rechts': 'right', 'baayen dekho': 'left', 'daayen taraf dekho': 'right',
    'दाएं देखो': 'right', 'valadhu pakkam paaru': 'right', 'இடது பக்கம் பாரு': 'left',
    # up / down / floor
    'look up': 'up', 'look up a little': 'up', 'raise your head': 'up', 'tilt your head up': 'up', 'chin up': 'up',
    'look at the ceiling': 'up', 'schau nach oben': 'up', 'upar dekho': 'up', 'mela paaru': 'up',
    'look down': 'down', 'look down a bit': 'down', 'lower your head': 'down', 'schau nach unten': 'down',
    'neeche dekho': 'down', 'keezha paaru': 'down',
    'look at the floor': 'floor', 'look at the ground': 'floor', 'look down at the floor': 'floor',
    'look down at the ground please': 'floor',
    # still / free / gestures
    'keep your head still': 'still', 'stop moving your head': 'still', "don't move your head": 'still',
    'stop looking around': 'still', 'you can look around again': 'free', 'look around again': 'free',
    'release your head': 'free', 'back to normal': 'free', 'nod': 'nod', 'shake your head': 'shake',
}
NOT_HEAD = [
    # other commands / questions that only sound like it
    'look around', 'turn left', 'go forward', 'move forward', 'look up the fees', 'look at me', 'what do you see',
    'turn your head', 'move your head', 'look at the front door and tell me who is there', 'go straight ahead',
    'face the music', 'i will look forward to it', 'look left and right before crossing the road, ok?',
    # longer or unusual words: the AI answers these with a tag ([LOOK:FRONT], [PHOTO:me], [WATCH:dog] ...)
    "could you point your gaze at what's ahead of you", 'glance to your left real quick', 'take a selfie of me',
    'let me know whenever a dog comes', 'do your own thing with your head', 'tip your noggin back',
]


def main():
    bad = [(t, want, c.parse_head(t)) for t, want in HEAD.items()
           if (c.parse_head(t) or {}).get('kind') != want]
    check(f'{len(HEAD)} head commands understood', not bad, '; '.join(f'{t!r} -> {g} (want {w})' for t, w, g in bad))
    bad = [(t, c.parse_head(t)) for t in NOT_HEAD if c.parse_head(t) is not None]
    check(f'{len(NOT_HEAD)} other sentences are NOT quick head commands', not bad,
          '; '.join(f'{t!r} -> {g}' for t, g in bad))
    check('"a little" = a small step', c.parse_head('look a little left') == {'kind': 'left', 'deg': None, 'small': True},
          str(c.parse_head('look a little left')))
    check('degrees: "look 30 degrees right"', c.parse_head('look 30 degrees right') == {'kind': 'right', 'deg': 30,
                                                                                      'small': False})
    check('degrees in the middle: "turn your head 30 degrees to the left"',
          c.parse_head('turn your head 30 degrees to the left') == {'kind': 'left', 'deg': 30, 'small': False})
    check('a very long sentence is left to the AI', c.parse_head('look at the front ' + 'please ' * 12) is None)
    # the AI's tags
    check('tags: "Sure! [LOOK:FRONT]"', c.parse_tags('Sure! [LOOK:FRONT]') == [('LOOK', 'FRONT')],
          str(c.parse_tags('Sure! [LOOK:FRONT]')))
    check('tags: a photo next to the usual wheel tag', c.parse_tags('Smile! [PHOTO:me] [CMD:NORMAL:S:0]') == [('PHOTO', 'me')],
          str(c.parse_tags('Smile! [PHOTO:me] [CMD:NORMAL:S:0]')))
    check('tags: several, in order', [k for k, _ in c.parse_tags('[WATCH:a dog] ok [UNWATCH:ALL] [SCAN]')] ==
          ['WATCH', 'UNWATCH', 'SCAN'], str(c.parse_tags('[WATCH:a dog] ok [UNWATCH:ALL] [SCAN]')))
    check('tags: none in a normal answer', c.parse_tags('The library is on the first floor. [CMD:NORMAL:S:0]') == [])
    check('the tag is never said', c.strip_tags('Ich schaue nach links. [LOOK: left]') == 'Ich schaue nach links.',
          repr(c.strip_tags('Ich schaue nach links. [LOOK: left]')))
    check('LOOK words: left / Front / centre / nonsense',
          [c.look_kind(' left '), c.look_kind('Front'), c.look_kind('CENTRE'), c.look_kind('xyz')] ==
          ['left', 'front', 'front', None])
    check('the AI is told the tags and that looking is the head, not the wheels',
          '[LOOK:FRONT]' in c.ACTION_RULES and 'never use a\nCMD tag for "look"' in c.ACTION_RULES)
    print('FAILED: ' + (', '.join(fails) if fails else 'none'))
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""
BRIGHTLY CONTROL: what people ask the robot's head, camera and body to do, in any wording.

KK (session 16): "the bot seems to have no control really ... I asked it to look at the front, it is not looking
front ... I asked it in the chat, it ain't doing ... I want it to have some control, some intelligence."

Two ways in:
  1. Short, common commands are understood here at once, without the AI (fast, works offline):
     "look at the front", "look left", "look a little up", "look 30 degrees right", "keep your head still",
     "you can look around again", "nod" ... also in German, Hindi and Tamil.
  2. Everything else goes to the AI, which may now answer with an ACTION TAG that the brain carries out:
     [LOOK:FRONT] [PHOTO:me] [WATCH:a red ball] [TRACK:faces] [FOLLOW] [SCAN] ... (ACTION_RULES below), so
     "could you face forward so I can see you" or "mach mal ein Foto von mir" works too.

The brain (rover_brain.py) does the actual moving: _head_command() and _do_action_tags().
"""
import re

# ---------- 1. short head commands (whole sentence, so "look up the fees" is no head command) ----------
_PRE = (r"^(?:(?:please|pls|plz|hey|hi|ok(?:ay)?|now|so|and|then|just|kindly|rover|brightly|robot|"
        r"can you|could you|would you|will you|can u|could u|go ahead and|bitte|mal|jetzt|kannst du|"
        r"zara|jara|abhi|konjam)[,!. ]+)*")
_POST = (r"(?:[,!. ]+(?:please|pls|now|again|there|then|for me|too|quickly|slowly|ok(?:ay)?|thanks?|thank you|"
         r"bitte|mal|jetzt|ji|na|pls|da|nga))*[.!? ]*$")
_SMALL = r"(?:a (?:little|tiny)(?: bit)?|a bit|slightly|a touch|little|bit|ein (?:bisschen|wenig|bisserl)|etwas|thoda|konjam)"
_HEADW = r"(?:your |the |ur )?(?:head|camera|eyes|eye|face|cam)"
_A = r"(?:(?:" + _SMALL + r"|(?:by\s+)?\d{1,3}\s*(?:degrees?|deg|°|grad))\s+)?(?:more\s+)?"
_TO = r"(?:to |towards |toward |at |into |in |on )?(?:the |your |ur )?"

_HEAD = [
    # --- the front / straight ahead ---
    ('front', r"(?:look|see|stare|gaze)\s+" + _TO + r"(?:front|forwards?|ahead|straight(?: ahead| forward| on)?|middle|centre|center)"
              r"(?: of you)?"),
    ('front', r"(?:look|see)\s+(?:in|at the)\s+front(?: of you)?"),
    ('front', r"(?:face|turn|point|move|bring|put)\s+" + _HEADW + r"\s+" + _TO +
              r"(?:front|forwards?|ahead|straight(?: ahead)?|middle|centre|center)"),
    ('front', r"(?:face)\s+(?:the )?(?:front|forwards?|ahead)"),
    ('front', r"(?:centre|center|reset|straighten|re-?cent(?:er|re))\s+" + _HEADW),
    ('front', r"(?:head|eyes|camera)\s+(?:to the )?(?:front|forwards?|straight|centre|center|middle)"),
    ('front', r"eyes front"),
    ('front', r"(?:schau|schaue|schauen sie|guck|gucke|sieh|blick|blicke)\s+(?:mal\s+)?(?:nach\s+)?(?:vorne?|geradeaus)"),
    ('front', r"kopf\s+(?:nach\s+)?(?:vorne?|geradeaus|gerade)"),
    ('front', r"(?:aage|aagey|aagay|samne|saamne|saamney|seedha|sidha|seedhe)\s+(?:dekho|dekhiye|dekh|dekhna|dekhiyega)"),
    ('front', r"(?:सामने|आगे|सीधा|सीधे)\s+(?:देखो|देखिए|देखें)"),
    ('front', r"(?:munnadi|munnaadi|munnala|munnal|nera|neraa|neraga|neeraa)\s+(?:paaru|paar|paarunga|paarungal|paru)"),
    ('front', r"(?:முன்னாடி|முன்னால்|நேரா|நேராக)\s+(?:பாரு|பாருங்க|பாருங்கள்)"),
    # --- left ---
    ('left', r"(?:look|see|stare|gaze)\s+" + _A + _TO + r"left(?: side)?"),
    ('left', r"(?:turn|move|point|swing)\s+" + _HEADW + r"\s+" + _A + _TO + r"left"),
    ('left', r"(?:head|eyes|camera)\s+(?:to the )?left"),
    ('left', r"(?:schau|schaue|guck|gucke|sieh|blick|blicke)\s+(?:mal\s+)?" + _A + r"(?:nach\s+)?links"),
    ('left', r"(?:baayen|baayein|bayen|baaye|baen|baayi|left)\s+(?:taraf\s+|or\s+|side\s+)?(?:dekho|dekhiye|dekh)"),
    ('left', r"(?:बाएं|बाईं|बायें)\s+(?:तरफ\s+|ओर\s+)?(?:देखो|देखिए)"),
    ('left', r"(?:idadhu|idathu|idadu|left)\s+(?:pakkam|bakkam|side|puram)\s+(?:paaru|paar|paarunga|paru)"),
    ('left', r"இடது\s+(?:பக்கம்\s+|புறம்\s+)?(?:பாரு|பாருங்க)"),
    # --- right ---
    ('right', r"(?:look|see|stare|gaze)\s+" + _A + _TO + r"right(?: side)?"),
    ('right', r"(?:turn|move|point|swing)\s+" + _HEADW + r"\s+" + _A + _TO + r"right"),
    ('right', r"(?:head|eyes|camera)\s+(?:to the )?right"),
    ('right', r"(?:schau|schaue|guck|gucke|sieh|blick|blicke)\s+(?:mal\s+)?" + _A + r"(?:nach\s+)?rechts"),
    ('right', r"(?:daayen|daayein|dayen|daaye|daen|daayi|right)\s+(?:taraf\s+|or\s+|side\s+)?(?:dekho|dekhiye|dekh)"),
    ('right', r"(?:दाएं|दाईं|दायें)\s+(?:तरफ\s+|ओर\s+)?(?:देखो|देखिए)"),
    ('right', r"(?:valadhu|valathu|valadu|right)\s+(?:pakkam|bakkam|side|puram)\s+(?:paaru|paar|paarunga|paru)"),
    ('right', r"வலது\s+(?:பக்கம்\s+|புறம்\s+)?(?:பாரு|பாருங்க)"),
    # --- up ---
    ('up', r"(?:look|see|gaze)\s+" + _A + r"up(?:wards?)?"),
    ('up', r"(?:look|see)\s+(?:at |to )?(?:the )?(?:ceiling|sky|roof)"),
    ('up', r"(?:raise|lift)\s+" + _HEADW + r"(?:\s+" + _A + r"up(?:wards?)?)?"),
    ('up', r"(?:tilt|move|turn|point)\s+" + _HEADW + r"\s+" + _A + r"up(?:wards?)?"),
    ('up', r"(?:head|eyes|camera|chin)\s+up"),
    ('up', r"(?:schau|schaue|guck|gucke|sieh|blick|blicke)\s+(?:mal\s+)?" + _A + r"(?:nach\s+)?oben"),
    ('up', r"(?:upar|oopar|upper)\s+(?:dekho|dekhiye|dekh)"),
    ('up', r"ऊपर\s+(?:देखो|देखिए)"),
    ('up', r"(?:mela|mele|meala|maela)\s+(?:paaru|paar|paarunga|paru)"),
    ('up', r"மேலே\s+(?:பாரு|பாருங்க)"),
    # --- down / the floor ---
    ('floor', r"(?:look|see)\s+(?:down\s+)?(?:at |to |on )?(?:the )?(?:floor|ground)"),
    ('down', r"(?:look|see|gaze)\s+" + _A + r"down(?:wards?)?"),
    ('down', r"(?:lower|drop|tilt|move|turn|point)\s+" + _HEADW + r"\s+" + _A + r"down(?:wards?)?"),
    ('down', r"(?:lower|drop)\s+" + _HEADW),
    ('down', r"(?:head|eyes|camera|chin)\s+down"),
    ('down', r"(?:schau|schaue|guck|gucke|sieh|blick|blicke)\s+(?:mal\s+)?" + _A + r"(?:nach\s+)?unten"),
    ('down', r"(?:neeche|niche|neechay|nichey)\s+(?:dekho|dekhiye|dekh)"),
    ('down', r"नीचे\s+(?:देखो|देखिए)"),
    ('down', r"(?:keezha|keela|kizhe|keezhe|keeze)\s+(?:paaru|paar|paarunga|paru)"),
    ('down', r"கீழே\s+(?:பாரு|பாருங்க)"),
    # --- keep still / free again ---
    ('still', r"(?:keep|hold)\s+(?:" + _HEADW + r"\s+)?still"),
    ('still', r"(?:stop|quit)\s+(?:moving|turning|shaking|swinging)\s+" + _HEADW),
    ('still', r"(?:don'?t|do not|dont)\s+(?:move|turn)\s+" + _HEADW),
    ('still', r"(?:stop|quit)\s+looking around"),
    ('still', r"(?:halt mal\s+)?(?:den\s+)?kopf\s+still(?:\s+halten)?|halte?\s+(?:den\s+)?kopf\s+still"),
    ('free', r"(?:you (?:can|may) )?(?:look around|move " + _HEADW + r"|use " + _HEADW + r")\s+"
             r"(?:again|freely|by yourself|yourself|as you like|on your own|normally)"),
    ('free', r"(?:stop holding|release|free|unlock)\s+" + _HEADW),
    ('free', r"(?:go )?back to (?:normal|watching|looking around)(?: again)?"),
    ('free', r"(?:keep )?(?:watching|looking) (?:around )?(?:again|by yourself|on your own)"),
    ('free', r"(?:du kannst|kannst du)?\s*(?:dich\s+)?wieder\s+(?:umschauen|umsehen|frei schauen)"),
    # --- gestures ---
    ('nod', r"nod(?: your head)?(?: yes)?|nick(?:e|en)?(?: mal)?"),
    ('shake', r"shake your head(?: no)?|(?:den\s+)?kopf\s+sch(?:ü|ue)tteln"),
]
_HEAD_RX = [(k, re.compile(_PRE + r"(?:" + _SMALL + r"\s+)?(?:" + rx + r")(?:\s+" + _SMALL + r")?" +
                           r"(?:\s+(?:by\s+)?\d{1,3}\s*(?:degrees?|deg|°|grad))?" + _POST, re.I))
            for k, rx in _HEAD]
_DEG_RX = re.compile(r"\b(\d{1,3})\s*(?:degrees?|deg|°|grad)\b", re.I)
_SMALL_RX = re.compile(r"\b" + _SMALL + r"\b|\bmore\b", re.I)
# "turn your head 30 degrees to the left" (the number in the middle)
_DEG_SENT = re.compile(_PRE + r"(?:turn|move|look|point|swing)\s+(?:" + _HEADW + r"\s+)?(?:by\s+)?(\d{1,3})\s*"
                       r"(?:degrees?|deg|°)\s+" + _TO + r"(left|right|up|down)" + _POST, re.I)


def _clean(text):
    t = str(text or '').strip().lower()
    t = t.replace('’', "'").replace('`', "'")
    return ' '.join(t.split())


def parse_head(text):
    """A short head command -> {'kind': front|left|right|up|down|floor|still|free|nod|shake, 'deg': None|int,
    'small': bool}, or None. Only whole short sentences (the AI understands longer ones: ACTION_RULES)."""
    t = _clean(text)
    if not t or len(t) > 90:
        return None
    m = _DEG_SENT.match(t)
    if m:
        return {'kind': m.group(2).lower(), 'deg': max(0, min(180, int(m.group(1)))), 'small': False}
    for kind, rx in _HEAD_RX:
        if rx.match(t):
            d = _DEG_RX.search(t)
            return {'kind': kind, 'deg': max(0, min(180, int(d.group(1)))) if d else None,
                    'small': bool(_SMALL_RX.search(t)) and not d}
    return None


# ---------- 2. the AI's action tags ----------
ACTION_RULES = """You can also move your HEAD (camera), take photos and watch for things. When the LATEST message asks
for one of these, answer in one short sentence and put the action tag at the end INSTEAD of [CMD:NORMAL:S:0]
(only a tag for what was really asked; your wheels stay still):
  [LOOK:FRONT] [LOOK:LEFT] [LOOK:RIGHT] [LOOK:UP] [LOOK:DOWN]   turn your head that way and keep it there
  [LOOK:ME]       look at the person talking to you      [LOOK:STILL]  keep your head still where it is
  [LOOK:FREE]     look around by yourself again (after you were told where to look)
  [PHOTO] or [PHOTO:me] or [PHOTO:what]   take a photo now (it is saved and shown in the chat)
  [WATCH:what]    from now on tell them whenever you see it (a person, a face, a name you know, a colour, a ball,
                  a bag, a bottle, a cup, a phone, a chair, a dog ...)      [UNWATCH:what] or [UNWATCH:ALL]
  [TRACK:what]    keep your eyes on faces, a ball or a colour (track mode)   [UNTRACK]  stop tracking
  [FOLLOW] [STOPFOLLOW] [STAY]   follow the person / stop following / stay where you are
  [SCAN]          look all around the room and describe it
Never claim you did one of these without its tag. Looking somewhere is your HEAD, not your wheels: never use a
CMD tag for "look". Examples:
Human: could you face forward please
ROVER-1: Looking to the front. [LOOK:FRONT]
Human: schau mal nach links
ROVER-1: Ich schaue nach links. [LOOK:LEFT]
Human: can you get a picture of me
ROVER-1: Of course, smile! [PHOTO:me]
Human: let me know whenever a dog shows up
ROVER-1: I shall tell you whenever I see a dog. [WATCH:dog]
Human: keep an eye on the red ball
ROVER-1: Tracking the red ball. [TRACK:red ball]"""

# the small offline model: a short version
ACTION_RULES_SHORT = """Head, photo, watching: [LOOK:FRONT|LEFT|RIGHT|UP|DOWN|ME|FREE] turns your head (never the wheels),
[PHOTO] takes a photo, [WATCH:thing] reports a thing when seen, [TRACK:thing] keeps your eyes on it, [FOLLOW], [STAY]."""

ACTION_KINDS = ('LOOK', 'PHOTO', 'WATCH', 'UNWATCH', 'TRACK', 'UNTRACK', 'FOLLOW', 'STOPFOLLOW', 'STAY', 'SCAN',
                'GOBACK')
_TAG_RX = re.compile(r"\[\s*(" + '|'.join(ACTION_KINDS) + r")\s*(?::\s*([^\]]*))?\]", re.I)
LOOK_ARGS = {'FRONT': 'front', 'FORWARD': 'front', 'AHEAD': 'front', 'STRAIGHT': 'front', 'CENTER': 'front',
             'CENTRE': 'front', 'LEFT': 'left', 'RIGHT': 'right', 'UP': 'up', 'DOWN': 'down', 'FLOOR': 'floor',
             'STILL': 'still', 'FREE': 'free', 'AROUND': 'free', 'ME': 'me', 'YOU': 'me', 'NOD': 'nod', 'SHAKE': 'shake'}


def parse_tags(reply):
    """The action tags in the AI's reply, in order: [(KIND, 'argument'), ...]."""
    return [(m.group(1).upper(), (m.group(2) or '').strip()) for m in _TAG_RX.finditer(str(reply or ''))]


def strip_tags(reply):
    """The reply without action tags (what is said / shown)."""
    return re.sub(r'[ \t]{2,}', ' ', _TAG_RX.sub(' ', str(reply or ''))).strip()


def look_kind(arg):
    """[LOOK:x] -> the head command kind (front / left / ... / me / free), or None."""
    a = re.sub(r'[^A-Z]', '', str(arg or '').upper())
    return LOOK_ARGS.get(a)


if __name__ == '__main__':
    import sys
    for line in (sys.argv[1:] or ['look at the front']):
        print(f"{line!r}: {parse_head(line)}")

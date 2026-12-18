#!/usr/bin/env python3
"""
BRIGHTLY LANG: many languages (KK, session 11: "multilingual coverage needed").

  hearing   whisper.cpp with a MULTILINGUAL model (ggml-base.bin / ggml-tiny.bin, not the .en ones) and
            "-l auto" understands ~100 languages and says which one it heard (brightly_ears).
  answering the AI is told the language of the latest message and answers in it (also mixed Hindi-English
            "Hinglish": it answers the same way). Settings > Language: reply = 'same' or one fixed language.
  speaking  a Piper voice for that language if one is in ~/piper/piper (e.g. hi_IN-pratham-medium.onnx),
            otherwise the eSpeak voice for it (robotic, but it pronounces the language), otherwise English.

detect(text) works on the text itself: the script (Devanagari, Tamil, Telugu, Arabic, ...) gives the language
at once; for Latin letters a few very common words decide (Spanish, French, German, Hinglish...); else English.
Run it to test:  python3 brightly_lang.py "आप कैसे हैं?"
"""
import glob
import os
import re
import unicodedata

NAMES = {   # code: (English name, own name, eSpeak voice)
    'en': ('English', 'English', 'en-us'), 'hi': ('Hindi', 'हिन्दी', 'hi'), 'ta': ('Tamil', 'தமிழ்', 'ta'),
    'te': ('Telugu', 'తెలుగు', 'te'), 'kn': ('Kannada', 'ಕನ್ನಡ', 'kn'), 'ml': ('Malayalam', 'മലയാളം', 'ml'),
    'bn': ('Bengali', 'বাংলা', 'bn'), 'mr': ('Marathi', 'मराठी', 'mr'), 'gu': ('Gujarati', 'ગુજરાતી', 'gu'),
    'pa': ('Punjabi', 'ਪੰਜਾਬੀ', 'pa'), 'or': ('Odia', 'ଓଡ଼ିଆ', 'or'), 'ur': ('Urdu', 'اردو', 'ur'),
    'ne': ('Nepali', 'नेपाली', 'ne'), 'ar': ('Arabic', 'العربية', 'ar'), 'fa': ('Persian', 'فارسی', 'fa'),
    'es': ('Spanish', 'Español', 'es'), 'fr': ('French', 'Français', 'fr'), 'de': ('German', 'Deutsch', 'de'),
    'it': ('Italian', 'Italiano', 'it'), 'pt': ('Portuguese', 'Português', 'pt'), 'nl': ('Dutch', 'Nederlands', 'nl'),
    'ru': ('Russian', 'Русский', 'ru'), 'uk': ('Ukrainian', 'Українська', 'uk'), 'el': ('Greek', 'Ελληνικά', 'el'),
    'tr': ('Turkish', 'Türkçe', 'tr'), 'zh': ('Chinese', '中文', 'cmn'), 'ja': ('Japanese', '日本語', 'ja'),
    'ko': ('Korean', '한국어', 'ko'), 'th': ('Thai', 'ไทย', 'th'), 'vi': ('Vietnamese', 'Tiếng Việt', 'vi'),
    'id': ('Indonesian', 'Bahasa Indonesia', 'id'), 'ms': ('Malay', 'Bahasa Melayu', 'ms'),
    'sw': ('Swahili', 'Kiswahili', 'sw'), 'pl': ('Polish', 'Polski', 'pl'),
    'sv': ('Swedish', 'Svenska', 'sv'), 'da': ('Danish', 'Dansk', 'da'), 'no': ('Norwegian', 'Norsk', 'nb'),
    'fi': ('Finnish', 'Suomi', 'fi'), 'cs': ('Czech', 'Čeština', 'cs'), 'ro': ('Romanian', 'Română', 'ro'),
    'hu': ('Hungarian', 'Magyar', 'hu'), 'he': ('Hebrew', 'עברית', 'he'), 'sk': ('Slovak', 'Slovenčina', 'sk'),
    'bg': ('Bulgarian', 'Български', 'bg'), 'hr': ('Croatian', 'Hrvatski', 'hr'), 'sr': ('Serbian', 'Српски', 'sr'),
    'tl': ('Filipino', 'Filipino', 'fil'), 'si': ('Sinhala', 'සිංහල', 'si'), 'as': ('Assamese', 'অসমীয়া', 'as'),
}
# 'hi-en' = Hindi written in English letters ("Hinglish"): answered the same way, spoken with the English voice
NAMES['hi-en'] = ('Hinglish (Hindi in English letters)', 'Hinglish', 'en-us')
# 'ta-en' = Tamil written in English letters ("Tanglish", KK): the same way
NAMES['ta-en'] = ('Tanglish (Tamil in English letters)', 'Tanglish', 'en-us')
MIXED = {'hi-en': ('Hindi', 'Hinglish'), 'ta-en': ('Tamil', 'Tanglish')}

# Piper voices that exist for Indian languages (rhasspy/piper-voices; download both .onnx and .onnx.json)
PIPER_SUGGEST = {'hi': 'hi_IN-pratham-medium', 'te': 'te_IN-maya-medium', 'ml': 'ml_IN-meera-medium',
                 'ne': 'ne_NP-google-medium', 'es': 'es_ES-davefx-medium', 'fr': 'fr_FR-siwis-medium',
                 'de': 'de_DE-thorsten-medium', 'ar': 'ar_JO-kareem-medium', 'ru': 'ru_RU-irina-medium',
                 'zh': 'zh_CN-huayan-medium'}

_SCRIPTS = [   # (first, last codepoint, language)
    (0x0900, 0x097F, 'hi'), (0x0980, 0x09FF, 'bn'), (0x0A00, 0x0A7F, 'pa'), (0x0A80, 0x0AFF, 'gu'),
    (0x0B00, 0x0B7F, 'or'), (0x0B80, 0x0BFF, 'ta'), (0x0C00, 0x0C7F, 'te'), (0x0C80, 0x0CFF, 'kn'),
    (0x0D00, 0x0D7F, 'ml'), (0x0600, 0x06FF, 'ar'), (0x0E00, 0x0E7F, 'th'), (0x0370, 0x03FF, 'el'),
    (0x0400, 0x04FF, 'ru'), (0xAC00, 0xD7AF, 'ko'), (0x3040, 0x30FF, 'ja'), (0x4E00, 0x9FFF, 'zh'),
]
_WORDS = {   # very common words written in Latin letters
    'hi-en': {'kya', 'hai', 'hain', 'aap', 'mujhe', 'mera', 'meri', 'kaise', 'kaisa', 'nahi', 'nahin', 'kahan', 'kaha',
              'kyun', 'kyu', 'bhai', 'acha', 'accha', 'theek', 'thik', 'haan', 'batao', 'bataiye', 'chahiye', 'hoon',
              'hum', 'tum', 'tumhara', 'kitna', 'kaun', 'jao', 'chalo', 'raha', 'rahi', 'karo', 'kariye', 'dijiye',
              'namaste', 'shukriya', 'dhanyavaad', 'ji', 'yahan', 'wahan', 'abhi', 'kab', 'kuch', 'bahut'},
    'ta-en': {'enna', 'ennaa', 'epdi', 'eppadi', 'enga', 'enge', 'engey', 'irukku', 'iruku', 'irukeenga', 'irukinga',
              'irukkinga', 'vanakkam', 'vanakam', 'nandri', 'sollunga', 'sollu', 'yaar', 'yaaru', 'venum', 'vendum',
              'illa', 'illai', 'aama', 'aamaa', 'seri', 'romba', 'konjam', 'theriyuma', 'theriyum', 'theriyadhu',
              'pannunga', 'pannu', 'ponga', 'vaanga', 'naan', 'neenga', 'nee', 'unga', 'ungal', 'enakku', 'ungalukku',
              'eppo', 'epo', 'ippo', 'inga', 'anga', 'evlo', 'evvalavu', 'yen', 'yenna', 'dhaan', 'thaan', 'kaatunga',
              'poganum', 'pogalaam', 'vazhi'},
    'es': {'el', 'la', 'los', 'las', 'que', 'por', 'para', 'donde', 'dónde', 'cómo', 'como', 'hola', 'gracias',
           'quiero', 'necesito', 'está', 'esta', 'usted', 'qué', 'baño', 'es', 'una', 'un', 'yo', 'mi'},
    'fr': {'le', 'les', 'des', 'est', 'je', 'vous', 'nous', 'où', 'bonjour', 'merci', 'comment', 'pourquoi',
           'suis', 'avez', 'êtes', 'une', 'un', 'pas', 'cest', "c'est", 'oui', 'toilettes', 'moi'},
    'de': {'der', 'die', 'das', 'und', 'ist', 'ich', 'sie', 'wo', 'wie', 'hallo', 'danke', 'bitte', 'nicht', 'ein',
           'eine', 'ja', 'nein', 'mein', 'haben', 'bin', 'toilette', 'du', 'dich', 'dir', 'mir', 'mich', 'kannst',
           'kann', 'können', 'konnen', 'möchte', 'mochte', 'gibt', 'es', 'wir', 'ihr', 'sind', 'auf', 'zu', 'zum',
           'zur', 'mit', 'für', 'fur', 'von', 'nach', 'auch', 'noch', 'schon', 'heute', 'morgen', 'gut', 'guten',
           'tag', 'tschüss', 'tschuss', 'entschuldigung', 'warum', 'wann', 'wer', 'welche', 'helfen', 'hilfe',
           'bibliothek', 'schule', 'lehrer', 'zimmer', 'geht', 'gehen', 'zeig', 'zeigen', 'sehr', 'aber', 'oder',
           'jetzt', 'hier', 'dort', 'dem', 'den', 'des', 'einen', 'einem', 'kein', 'keine', 'viel', 'vielen'},
    'it': {'il', 'gli', 'che', 'dove', 'come', 'ciao', 'grazie', 'sono', 'voglio', 'perché', 'questo', 'bagno'},
    'pt': {'onde', 'obrigado', 'obrigada', 'você', 'não', 'olá', 'quero', 'estou', 'banheiro', 'uma', 'um'},
    'id': {'apa', 'saya', 'anda', 'dimana', 'terima', 'kasih', 'tidak', 'ini', 'itu', 'mau', 'bisa', 'selamat'},
    'tr': {'nerede', 'merhaba', 'teşekkür', 'ederim', 'evet', 'hayır', 'ben', 'bir', 'bu', 'nasıl'},
    'sw': {'habari', 'asante', 'wapi', 'ndiyo', 'hapana', 'mimi', 'wewe', 'jambo', 'karibu'},
}
_EN = {'the', 'is', 'are', 'you', 'what', 'where', 'how', 'can', 'please', 'thank', 'thanks', 'hello', 'i', 'my',
       'me', 'to', 'of', 'and', 'a', 'it', 'do', 'want', 'need', 'help', 'go', 'here', 'there', 'this', 'that'}
_URDU_HINT = re.compile('[ٹڈڑںھےۓ]')


# letters that only some Latin-letter languages use: a strong sign even in a short sentence
_LETTERS = [('ß', 'de'), ('ñ', 'es'), ('¿', 'es'), ('¡', 'es'), ('ã', 'pt'), ('õ', 'pt'), ('ç', None), ('œ', 'fr'),
            ('ş', 'tr'), ('ğ', 'tr'), ('ı', 'tr'), ('ł', 'pl'), ('ą', 'pl'), ('ę', 'pl'), ('ő', 'hu'), ('ű', 'hu'),
            ('ř', 'cs'), ('ů', 'cs'), ('å', None), ('ø', None), ('ä', None), ('ö', None), ('ü', None)]
_SCRIPT_OF = {'hi': 'hi', 'mr': 'hi', 'ne': 'hi', 'ta': 'ta', 'te': 'te', 'kn': 'kn', 'ml': 'ml', 'bn': 'bn',
              'as': 'bn', 'pa': 'pa', 'gu': 'gu', 'or': 'or', 'ar': 'ar', 'ur': 'ar', 'fa': 'ar', 'ru': 'ru',
              'uk': 'ru', 'bg': 'ru', 'sr': 'ru', 'el': 'el', 'th': 'th', 'ko': 'ko', 'ja': 'ja', 'zh': 'zh',
              'he': 'he', 'si': 'si'}


def detect(text, hint=None, sure=False):
    """Language code of a sentence. hint = what the ears heard it as (whisper, or the online AI). sure=True: the
    online AI heard the language from the voice itself and this is that sentence: it is trusted, except that
    Hindi / Tamil written in English letters stays 'hi-en' / 'ta-en' (answered the same way), and a sentence
    clearly in another script follows its script."""
    t = str(text or '')
    if sure and hint and re.fullmatch(r'[a-z]{2,3}(?:-en)?', str(hint)):
        script = detect(t)                         # what the letters alone say
        latin = not any(ord(ch) > 0x24F and ch.isalpha() for ch in t)
        if hint in MIXED or (hint in ('hi', 'ta') and latin and script in MIXED):
            return script if script in MIXED else hint
        en_words = sum(1 for w in re.findall(r"[a-z']+", t.lower()) if w in _EN)
        if latin and hint != 'en' and script == 'en' and en_words >= 2:
            return 'en'                            # plainly English words (an accent made the AI guess another)
        if hint in ('hi', 'ta') and latin:
            return hint + '-en'                    # Hindi / Tamil heard, written in English letters
        if not latin and script != 'en' and _SCRIPT_OF.get(hint) != _SCRIPT_OF.get(script, script):
            return script                          # the letters are clearly another language's script
        return hint
    return _detect(t, hint)


def _detect(t, hint=None):
    counts = {}
    for ch in t:
        o = ord(ch)
        for lo, hi, code in _SCRIPTS:
            if lo <= o <= hi:
                counts[code] = counts.get(code, 0) + 1
                break
    letters = sum(1 for ch in t if ch.isalpha())
    if counts:
        code, n = max(counts.items(), key=lambda kv: kv[1])
        if n >= max(2, 0.3 * letters):
            if code == 'ar' and _URDU_HINT.search(t):
                return 'ur'
            if code == 'hi' and hint in ('mr', 'ne'):
                return hint
            if code == 'ja' or (code == 'zh' and counts.get('ja')):
                return 'ja'
            return code
    words = re.findall(r"[a-zà-ÿ'ıışğçłąęőűřůœ]+", t.lower())
    if not words:
        return hint if hint in NAMES else 'en'
    score = {code: sum(1 for w in words if w in vocab) for code, vocab in _WORDS.items()}
    low = t.lower()
    for ch, code in _LETTERS:                      # ß, ñ, ł...: worth a word each
        if ch in low and code:
            score[code] = score.get(code, 0) + 1
    if re.search('[äöü]', low):                    # umlauts: German more likely than the others
        score['de'] = score.get('de', 0) + 1
    en = sum(1 for w in words if w in _EN)
    best, n = max(score.items(), key=lambda kv: kv[1])
    if n >= 2 and n > en:
        return best
    if n >= 1 and len(words) <= 3 and en == 0:
        return best
    if hint and hint in NAMES and hint != 'en' and en == 0 and hint not in ('hi', 'ta', 'te', 'kn', 'ml', 'bn', 'ar'):
        return hint                                # Latin-letter languages whisper recognised (e.g. 'nl', 'pl')
    return 'en'


def name(code):
    return NAMES.get(code, (code, code, code))[0]


def settings():
    try:
        import brightly_state
        return dict({'hear': 'auto', 'reply': 'same', 'voices': {}},
                    **(brightly_state.get_state().s.get('language') or {}))
    except Exception:
        return {'hear': 'auto', 'reply': 'same', 'voices': {}}


def reply_language(heard_code):
    """Which language the answer should be in."""
    c = settings()
    fixed = c.get('reply', 'same')
    if fixed and fixed != 'same':
        return fixed
    return heard_code or 'en'


def prompt_rule(code):
    """One line for the AI about the language of its answer."""
    if code in (None, '', 'en'):
        return ("Language: answer in English. If the customer speaks another language, answer in that language "
                "instead.")
    if code in MIXED:
        lang, mix = MIXED[code]
        return (f"Language: the customer writes {lang} in English letters ({mix}). Answer the same way: simple "
                f"{mix} in English letters, as people in India speak.")
    nm = name(code)
    return (f"Language: the latest message is in {nm}. Answer ONLY in {nm}, in its own script, in short, "
            f"natural, spoken sentences (no English unless it is a name or a word they used).")


# ---------- voices ----------
PIPER_DIR = os.path.expanduser('~/piper/piper')


def piper_voices():
    """{language code: [voice file names]} found in ~/piper/piper."""
    out = {}
    for p in sorted(glob.glob(os.path.join(PIPER_DIR, '*.onnx'))):
        b = os.path.basename(p)
        if os.path.getsize(p) < 1_000_000 or not os.path.isfile(p + '.json'):
            continue
        code = b.split('_', 1)[0].split('-', 1)[0].lower()
        out.setdefault(code, []).append(b)
    return out


def voice_for(code):
    """('piper', path) | ('espeak', voice) | (None, None) for speaking this language. English: (None, None) =
    the normal voice."""
    if code in (None, '', 'en') or code in MIXED:
        return None, None
    c = settings()
    want = (c.get('voices') or {}).get(code)
    if want and os.path.isfile(os.path.join(PIPER_DIR, want)):
        return 'piper', os.path.join(PIPER_DIR, want)
    found = piper_voices().get(code)
    if found:
        medium = [v for v in found if 'medium' in v] or found
        return 'piper', os.path.join(PIPER_DIR, medium[0])
    return 'espeak', NAMES.get(code, (None, None, code))[2]


def status():
    """For the console: languages with a natural voice here, and what to download."""
    pv = piper_voices()
    return {'piper': pv, 'suggest': PIPER_SUGGEST,
            'names': {k: [v[0], v[1]] for k, v in NAMES.items()}, 'settings': settings()}


# ---------- "stop" in other languages (works before the AI, even switched off) ----------
STOP_WORDS = {'RUKO', 'RUKIYE', 'RUK', 'RUK JAO', 'BAS', 'THAMBO', 'NILLU', 'NILLUNGA', 'NIRUTHU', 'AAGU', 'AAPU',
              'NILLISU', 'PARA', 'ALTO', 'ARRETE', 'ARRÊTE', 'HALT STOP', 'STOPP', 'FERMA',
              'रुको', 'रुकिए', 'बस', 'நில்லு', 'நிறுத்து', 'ఆగు', 'ఆపు', 'നിൽക്കൂ', 'ನಿಲ್ಲಿಸು', 'থামো'}



# ---------- text that a voice can say (KK: "it speaks the chatbot's title emoji") ----------
_SKIP_CHARS = set(range(0xFE00, 0xFE10)) | set(range(0x1F3FB, 0x1F400)) | set(range(0xE0020, 0xE0080)) | {0x200D, 0x20E3}


def speakable(text):
    """Remove what a voice must not read out: emojis and other pictures (any language's letters stay), markdown
    marks (** # ` _ ~ >), bullet points, :emoji_names: and web links. '25°C' -> '25 degrees Celsius'."""
    t = str(text or '')
    t = re.sub(r'\[([^\]]+)\]\((?:https?://)?[^)]+\)', r'\1', t)            # [label](link) -> label
    t = re.sub(r'https?://\S+|www\.\S+', 'the website', t)
    t = re.sub(r'(?<!\w):[a-z0-9_+-]{2,30}:(?!\w)', ' ', t)                     # :books: shortcodes
    t = re.sub(r'(\d)\s*°\s*C\b', r'\1 degrees Celsius', t)
    t = re.sub(r'(\d)\s*°\s*F\b', r'\1 degrees Fahrenheit', t)
    t = re.sub(r'(\d)\s*°', r'\1 degrees', t)
    out = []
    for ch in t:
        cp = ord(ch)
        if cp in _SKIP_CHARS:
            continue
        cat = unicodedata.category(ch)
        if cat in ('So', 'Co', 'Cs') or (cat == 'Sk' and cp > 0x2000):
            out.append(' ')
            continue
        out.append(ch)
    t = ''.join(out)
    t = re.sub(r'(?m)^\s*(?:[-•▪●◦‣*+]|\d+[.)])\s+', '', t)                      # bullet / numbered lines
    t = re.sub(r'[*_`#~|>]+', ' ', t)                                             # **bold**, # headings, tables
    t = re.sub(r'[ \t]{2,}', ' ', t)
    t = re.sub(r' +([,.!?;:])', r'\1', t)
    return t.strip()


def drop_title(text):
    """The chatbot starts many answers with a title line ('📚 **Library Hours**'): not something to say aloud.
    Dropped only when it looks like a title (a heading, all bold, starts with an emoji, or ends with ':') and more
    text follows."""
    lines = [ln for ln in str(text or '').splitlines() if ln.strip()]
    if len(lines) < 2:
        return str(text or '')
    first = lines[0].strip()
    words = len(re.findall(r'\w+', first))
    emoji_first = bool(first) and unicodedata.category(first[0]) in ('So', 'Sk')
    if words <= 8 and (first.startswith('#') or re.fullmatch(r'\W*\*\*[^*]+\*\*\W*', first) or emoji_first
                       or first.endswith(':')):
        return '\n'.join(lines[1:])
    return str(text or '')

if __name__ == '__main__':
    import sys
    for s in sys.argv[1:] or ['where is the library', 'आप कैसे हैं?', 'mujhe library jana hai', 'library enga irukku', 'vanakkam', 'dónde está el baño',
                              'நூலகம் எங்கே?', 'లైబ్రరీ ఎక్కడ ఉంది?']:
        c = detect(s)
        print(f"{c:6} {name(c):12} {voice_for(c)}  {s}")

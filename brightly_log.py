#!/usr/bin/env python3
"""
BRIGHTLY LOGS: everything the robot heard, said, saw and did, saved on the Pi.

install() copies every line the brain/portal prints (and every error) into a log, sorts it into
a kind, and appends it to  ~/brightly_logs/YYYY-MM-DD.jsonl  (one JSON object per line).
The file is flushed to the SD card every second, so a sudden power cut loses at most ~1 s.
Nothing leaves the Pi. The portal's Logs tab reads it (/api/logs), so an operator who was
disconnected (crisis: no internet, Wi-Fi gone) sees everything that happened meanwhile.

Kinds:  heard (what people said / typed)   said (what the robot said)   saw (camera / Coral)
        did (motors, volume, stops)          llm (which model answered, failures)
        net (internet lost / back)           error                        system (everything else)

Read a day on the Pi without the portal:
    python3 ~/brightly_log.py                 # today
    python3 ~/brightly_log.py 2026-11-28 heard
"""
import json
import os
import re
import sys
import threading
import time

LOG_DIR = os.path.expanduser(os.environ.get('BRIGHTLY_LOG_DIR', '~/brightly_logs'))
MAX_MEMORY = 20000          # events kept in memory for the portal (the file keeps everything)
KINDS = ('heard', 'said', 'saw', 'did', 'llm', 'net', 'error', 'system')

_lock = threading.RLock()
_events = []
_day = None
_file = None
_dirty = False
_installed = False


def _today():
    return time.strftime('%Y-%m-%d')


def _path(day):
    return os.path.join(LOG_DIR, f'{day}.jsonl')


def read_day(day):
    """All events of one day, each with 'seq' = its position (stable across restarts)."""
    out = []
    try:
        with open(_path(day), encoding='utf-8') as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue            # half-written line after a power cut
                e['seq'] = len(out)
                out.append(e)
    except FileNotFoundError:
        pass
    return out


def _open_day():
    global _day, _file, _events
    day = _today()
    if day == _day and _file:
        return
    if _file:
        _file.close()
    os.makedirs(LOG_DIR, exist_ok=True)
    _events = read_day(day)[-MAX_MEMORY:]
    _file = open(_path(day), 'a', encoding='utf-8')
    _day = day


def event(kind, text, src=None):
    """Add one entry. Never prints (so it can't loop through the stdout copy)."""
    global _dirty
    text = str(text).rstrip()
    if not text:
        return
    if kind not in KINDS:
        kind = 'system'
    with _lock:
        try:
            _open_day()
            e = {'t': round(time.time(), 2), 'kind': kind, 'text': text[:2000]}
            if src:
                e['src'] = src
            _file.write(json.dumps(e, ensure_ascii=False) + '\n')
            e['seq'] = _events[-1]['seq'] + 1 if _events else 0
            _events.append(e)
            if len(_events) > MAX_MEMORY:
                del _events[:len(_events) - MAX_MEMORY]
            _dirty = True
        except OSError:
            pass                        # disk full / read-only: keep the robot running


def get(day=None, since=-1, limit=5000):
    """Events of `day` (default today) with seq > since, at most `limit` (the newest)."""
    day = day or _today()
    with _lock:
        if day == _day:
            evs = [e for e in _events if e['seq'] > since]
        else:
            evs = [e for e in read_day(day) if e['seq'] > since]
    return evs[-limit:]


def days():
    try:
        return sorted((f[:-6] for f in os.listdir(LOG_DIR) if f.endswith('.jsonl')), reverse=True)
    except FileNotFoundError:
        return []


def _flusher():
    global _dirty
    while True:
        time.sleep(1)
        if _dirty:
            with _lock:
                try:
                    _file.flush()
                    os.fsync(_file.fileno())
                except (OSError, ValueError, AttributeError):
                    pass
                _dirty = False


# ───────────────────────── sorting console lines into kinds ─────────────────────────
_RULES = [
    ('saw', re.compile(r'\[life\] (?:greet: saw|crisis: person)')),
    ('did', re.compile(r'\[life\]')),
    ('net', re.compile(r'\[net\]')),
    ('heard', re.compile(r'\[help\]')),
    ('error', re.compile(r'\[gps\] PROBLEM|\[nav\] problem')),
    ('saw', re.compile(r'\[crisis\] person|\[people\]|\[scan\] (?:done|saw)')),
    ('did', re.compile(r'\[motor:|\[volume:|Emergency stop|portal drive|\[nav\]|guide to')),
    ('llm', re.compile(r'\bLLM\b|llama-server|/health')),
    ('heard', re.compile(r'^You( \([^)]*\))?:|\[ears\] heard|heard operator|\[tablet\] heard|tablet heard')),
    ('saw', re.compile(r"^ROVER-1: (I can see|I don't see|Sorry, my camera)|\[vision|look:")),
    ('said', re.compile(r'^ROVER-1:|\[portal\] say:')),
    ('error', re.compile(r'Traceback|^\s*File "|\berr(or)?\b|failed|exception|not found', re.I)),
    ('did', re.compile(r'Arduino|keep-alive')),
]


def classify(line, default='system'):
    for kind, rx in _RULES:
        if rx.search(line):
            return kind
    return default


class _Tee:
    """Passes everything to the real terminal and logs each finished line."""

    def __init__(self, stream, default_kind):
        self._s = stream
        self._kind = default_kind
        self._buf = ''
        self._tlock = threading.Lock()

    def write(self, s):
        n = self._s.write(s)
        with self._tlock:
            self._buf += s
            while '\n' in self._buf:
                line, self._buf = self._buf.split('\n', 1)
                # "ROVER-1: ...\rROVER-1: the answer" -> keep what ended up on screen
                parts = [p for p in line.split('\r') if p.strip()]
                line = parts[-1].strip() if parts else ''
                if line:
                    event(classify(line, self._kind), line)
        return n

    def flush(self):
        self._s.flush()

    # input() keeps using the real terminal (line editing, prompt not logged)
    def fileno(self):
        return self._s.fileno()

    def isatty(self):
        return self._s.isatty()

    def __getattr__(self, name):
        return getattr(self._s, name)


def install(name='brain'):
    """Start logging this process's output. Safe to call twice."""
    global _installed
    if _installed:
        return
    _installed = True
    event('system', f'=== {name} started (pid {os.getpid()}) ===')
    sys.stdout = _Tee(sys.stdout, 'system')
    sys.stderr = _Tee(sys.stderr, 'error')
    threading.Thread(target=_flusher, daemon=True).start()


if __name__ == '__main__':
    day = sys.argv[1] if len(sys.argv) > 1 else _today()
    only = sys.argv[2] if len(sys.argv) > 2 else None
    for e in read_day(day):
        if not only or e['kind'] == only:
            print(f"{time.strftime('%H:%M:%S', time.localtime(e['t']))} {e['kind']:6} {e['text']}")

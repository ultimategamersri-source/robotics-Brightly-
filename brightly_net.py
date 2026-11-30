#!/usr/bin/env python3
"""
BRIGHTLY NET WATCH (crisis mode): notices within ~5 s when the internet is gone.

Every 3 s it tries a quick connection to a few well-known internet addresses. Two failures in a
row = OFFLINE: it prints a [net] line (which lands in the logs and the portal turns red at once),
calls the brain, and the brain stops trying the cloud models and answers with the local model
straight away (no waiting for cloud timeouts). Two successes = ONLINE again.
The brain also calls check_now() whenever a cloud model fails, so a drop is noticed sooner.

The portal itself never needs the internet: it is served from the Pi over the local Wi-Fi.

Test on its own:  python3 ~/brightly_net.py      (then turn Wi-Fi/router internet off and on)
"""
import os
import socket
import threading
import time

CHECK_S = 3.0
FAILS_TO_OFFLINE = 2
OKS_TO_ONLINE = 2
# IP addresses first (no DNS needed, so a dead DNS server can't slow the check down).
TARGETS = [(h.split(':')[0], int(h.split(':')[1])) for h in os.environ.get(
    'NET_CHECK_HOSTS', '1.1.1.1:443,8.8.8.8:443,9.9.9.9:443').split(',') if ':' in h]

MONITOR = None


def _fmt(seconds):
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m}m" if h else (f"{m}m {s}s" if m else f"{s}s")


class NetMonitor:
    def __init__(self):
        self.online = True              # assume online until proven otherwise
        self.since = time.time()
        self.last_check = None
        self.offline_count = 0
        self._fails = 0
        self._oks = 0
        self._callbacks = []
        self._wake = threading.Event()

    def add_callback(self, fn):
        if fn and fn not in self._callbacks:
            self._callbacks.append(fn)

    def check_now(self):
        """Ask for an immediate check (e.g. right after a cloud model failed)."""
        self._wake.set()

    def status(self):
        return {'online': self.online, 'since': self.since,
                'for_s': int(time.time() - self.since), 'last_check': self.last_check,
                'offline_count': self.offline_count}

    @staticmethod
    def probe():
        for host, port in TARGETS:
            try:
                socket.create_connection((host, port), timeout=1.5).close()
                return True
            except OSError:
                continue
        return False

    def _run(self):
        while True:
            ok = self.probe()
            self.last_check = time.time()
            if ok:
                self._oks, self._fails = self._oks + 1, 0
            else:
                self._fails, self._oks = self._fails + 1, 0
            if self.online and self._fails >= FAILS_TO_OFFLINE:
                self._change(False)
            elif not self.online and self._oks >= OKS_TO_ONLINE:
                self._change(True)
            self._wake.wait(CHECK_S)
            self._wake.clear()

    def _change(self, online):
        was_for = time.time() - self.since
        self.online = online
        self.since = time.time()
        if online:
            print(f"\n  [net] INTERNET BACK after {_fmt(was_for)} offline. Cloud models in use again. "
                  f"Everything that happened offline is in the portal's Logs tab.", flush=True)
        else:
            self.offline_count += 1
            print(f"\n  [net] INTERNET LOST at {time.strftime('%H:%M:%S')}. Robot switched to its "
                  f"offline brain (local model). The portal still works on this Wi-Fi.", flush=True)
        for fn in list(self._callbacks):
            try:
                fn(online)
            except Exception as e:
                print(f"  [net] callback error: {e}", flush=True)


def start(on_change=None):
    """Start the watcher once (shared by the brain and the portal) and return it."""
    global MONITOR
    if MONITOR is None:
        MONITOR = NetMonitor()
        threading.Thread(target=MONITOR._run, daemon=True).start()
    MONITOR.add_callback(on_change)
    return MONITOR


if __name__ == '__main__':
    m = start()
    print(f"watching {TARGETS}; Ctrl+C to stop")
    try:
        while True:
            time.sleep(5)
            print(f"  {'ONLINE ' if m.online else 'OFFLINE'} for {_fmt(time.time() - m.since)}")
    except KeyboardInterrupt:
        pass

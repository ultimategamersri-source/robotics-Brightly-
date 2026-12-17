#!/usr/bin/env python3
"""Fake school chatbot service (same API as the real one: POST /ask, GET /health, POST /session/end).
It remembers each session's questions, so "what did I ask before?" shows whether the robot keeps the
customer's and the operator's conversations apart. Port: argv[1] (default 8840). Every call goes to argv[2]
(a JSON lines log) if given. Make it fail with: touch <log>.down"""
import json, os, sys, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8840
LOG = sys.argv[2] if len(sys.argv) > 2 else None
SESS = {}
FACTS = {'library': 'The library is open from 9 am to 4 pm, on the first floor.',
         'fee': 'Fees can be paid at the accounts office, ground floor, from 10 am to 1 pm.',
         'principal': "The principal's office is next to the main staircase on the ground floor.",
         'admission': 'Admissions for next year open in January. The office has the forms.',
         'canteen': 'The canteen is open from 11 am to 2 pm. Try the dosa!'}


def answer(q, sid):
    ql = q.lower()
    hist = SESS.setdefault(sid, [])
    if 'what did i ask' in ql or 'last thing i asked' in ql or 'what was my question' in ql:
        a = f'You asked: "{hist[-1]}"' if hist else "You haven't asked me anything yet."
    elif ql.strip() in ('hello', 'hi', 'hey'):
        a = 'Hello! 👋 How can I help you with the school today?'
    else:
        a = next((v for k, v in FACTS.items() if k in ql), None) or \
            "I'm not sure about that. Please check with the school office: https://example.org/contact"
        a = '📚 **School information**\n\n**Sure!** ' + a + ' ✅'     # like the real one: a title line with an emoji
    hist.append(q)
    return a


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _note(self, what, body=None):
        if LOG:
            with open(LOG, 'a') as f:
                f.write(json.dumps({'t': round(time.time(), 2), 'path': what, 'body': body}) + '\n')

    def _down(self):
        return LOG and os.path.exists(LOG + '.down')

    def do_GET(self):
        self._note(self.path)
        if self._down():
            return self._json(503, {'detail': 'down'})
        if self.path.rstrip('/') == '/health':
            return self._json(200, {'status': 'ok'})
        self._json(404, {'detail': 'Not Found'})

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        try:
            body = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            body = {}
        self._note(self.path, body)
        if self._down():
            return self._json(503, {'detail': 'down'})
        if self.path == '/ask':
            q = str(body.get('question', ''))
            if not q.strip():
                return self._json(422, {'detail': 'question missing'})
            sid = body.get('session_id') or uuid.uuid4().hex[:12]
            if q.lower().strip() in ('bye', 'goodbye', 'thank you bye'):
                SESS.pop(sid, None)
                return self._json(200, {'answer': 'Goodbye! Have a nice day.', 'session_id': None})
            return self._json(200, {'answer': answer(q, sid), 'session_id': sid})
        if self.path == '/session/end':
            SESS.pop(body.get('session_id'), None)
            return self._json(200, {'ok': True})
        self._json(404, {'detail': 'Not Found'})


if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()

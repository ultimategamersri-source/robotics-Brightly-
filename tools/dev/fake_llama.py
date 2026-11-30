from http.server import BaseHTTPRequestHandler, HTTPServer
import json, os
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(b'{}')
    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        try:                       # keep the last prompt, so tests can see what the robot sent
            with open(os.environ.get('FAKE_PROMPT_FILE', '/tmp/brightly_fake/last_prompt.txt'), 'w') as f:
                f.write(json.loads(body).get('prompt', ''))
        except Exception:
            pass
        b = json.dumps({'content': 'Offline brain here, I can still help. [CMD:NORMAL:S:0]'}).encode()
        self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
HTTPServer(('127.0.0.1', 8080), H).serve_forever()

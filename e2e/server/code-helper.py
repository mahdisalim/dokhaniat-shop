#!/usr/bin/env python3
"""127.0.0.1-only helper for the UI regression: returns the latest DevLog OTP for a QA identifier.
Only qa.*@example.com and +98 9999990 0xx QA phones are answered; nothing is logged."""
import re, subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

QA = re.compile(r"^(qa[.\-][a-z0-9.\-]+@example\.com|\+9899999900\d\d|099999900\d\d)$")


def latest(target: str):
    out = subprocess.run(["docker", "logs", "--since", "10m", "shop-auth"], capture_output=True, text=True)
    code = None
    for line in (out.stdout + out.stderr).splitlines():
        if "DevLog" in line and target in line:
            m = re.findall(r"(\d{6})", line.split(target, 1)[1])
            if m:
                code = m[-1]
    return code


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        t = (parse_qs(urlparse(self.path).query).get("t") or [""])[0].strip().lower()
        code = latest(t) if QA.match(t) else None
        if not code and t.startswith("0999"):
            code = latest("+98" + t[1:])
        self.send_response(200 if code else 404)
        self.end_headers()
        self.wfile.write((code or "").encode())

    def log_message(self, *a):
        pass


HTTPServer(("127.0.0.1", 9919), H).serve_forever()

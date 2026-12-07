#!/usr/bin/env python3
"""
Imago photo relay: the small public web app behind the QR code.

A phone opens /snap, takes a photo and sends it here. The photo waits in memory until the computer running the show
collects it (GET /pull with the shared key), then it is gone. Nothing is written to disk and nothing else is served.

  Heroku:  see README.txt in this folder.     Locally:  RELAY_KEY=secret PORT=8090 python relay.py
"""
import base64, json, os, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ.get("RELAY_KEY", "")
QUEUE, LOCK, LAST = [], threading.Lock(), {}
MAX_BYTES, MAX_WAITING = 8 * 1024 * 1024, 30


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)): body = json.dumps(body).encode()
        self.send_response(code); self.send_header("content-type", ctype); self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store"); self.end_headers(); self.wfile.write(body)

    def who(self):
        return (self.headers.get("x-forwarded-for") or self.client_address[0]).split(",")[0].strip()

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/snap"):
            with open(os.path.join(HERE, "snap.html"), "rb") as f: return self.send(200, f.read(), "text/html; charset=utf-8")
        if p == "/health": return self.send(200, {"ok": True, "waiting": len(QUEUE), "key_set": bool(KEY)})
        if p == "/pull":
            if not KEY or self.headers.get("x-relay-key") != KEY: return self.send(403, {"error": "wrong key"})
            with LOCK:
                out = [{"name": n, "data": base64.b64encode(d).decode()} for n, d in QUEUE]; QUEUE.clear()
            return self.send(200, {"photos": out})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.split("?")[0] != "/api/snap": return self.send(404, {"error": "not found"})
        n = int(self.headers.get("content-length") or 0)
        if n <= 0 or n > MAX_BYTES: return self.send(400, {"error": "That photo is too large."})
        who, now = self.who(), time.time()
        if now - LAST.get(who, 0) < 3: return self.send(429, {"error": "One at a time: wait a moment."})
        LAST[who] = now
        data = self.rfile.read(n)
        if data[:3] != b"\xff\xd8\xff" and data[:8] != b"\x89PNG\r\n\x1a\n" and data[8:12] != b"WEBP" and data[4:8] != b"ftyp":
            return self.send(400, {"error": "That did not look like a photo."})
        with LOCK:
            QUEUE.append((self.headers.get("x-name", ""), data))
            del QUEUE[:-MAX_WAITING]
            for k in [k for k, t in LAST.items() if now - t > 600]: del LAST[k]
        self.send(200, {"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8090))
    if not KEY: print("RELAY_KEY is not set: photos can arrive but nobody can collect them.")
    print(f"Imago relay on port {port}")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()

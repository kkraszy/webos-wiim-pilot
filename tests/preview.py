#!/usr/bin/env python3
"""Podglad panelu w przegladarce na komputerze: python3 tests/preview.py

Prawdziwy panel, skrypt i daemon, ale udawany pilot i udawany WiiM. Nic nie trafia
do telewizora ani wzmacniacza. Klawisze: +/- glosnosc, m wyciszenie, r/g czerwony i zielony.
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_wiim import FakeWiim

BRIDGE = """<script>
window.PalmServiceBridge = function () {};
PalmServiceBridge.prototype.call = function (uri, body) {
    var self = this;
    fetch('/exec', {method: 'POST', headers: {'X-Preview': '1'}, body: body})
        .then(function (r) { return r.text(); }).then(function (t) { self.onservicecallback(t); });
};
addEventListener('keypress', function (e) {
    var code = {'+': 115, '-': 114, m: 113, r: 398, g: 399}[e.key];
    if (code) { fetch('/key/' + code, {method: 'POST', headers: {'X-Preview': '1'}}); }
});
</script>"""
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".png": "image/png"}


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    tmp = tempfile.mkdtemp(prefix="wiim-pilot-")
    wiim = FakeWiim()
    fifo = os.path.join(tmp, "remote")
    old = os.path.join(tmp, "old")
    os.makedirs(os.path.join(tmp, "initd"))
    os.makedirs(old)
    with open(os.path.join(old, "config"), "w") as f:
        f.write("WIIM_IP=127.0.0.1\nWIIM_SOURCE=HDMI\n")
    open(os.path.join(tmp, "initd", "wiim-hdmi"), "w").close()
    os.chmod(os.path.join(tmp, "initd", "wiim-hdmi"), 0o755)
    env = dict(os.environ, WP_DIR=tmp + "/app", WP_RUN=tmp + "/run", WP_INITD=tmp + "/initd",
               WP_OLD_CONFIG=old + "/config", WP_PYTHON=sys.executable,
               WP_DAEMON=os.path.join(ROOT, "tests", "fake_daemon.py"),
               FAKE_REMOTE=fifo, FAKE_WIIM_PORT=str(wiim.port))

    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self, body, kind="text/plain", code=200):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            name = "index.html" if self.path == "/" else os.path.basename(self.path)
            path = os.path.join(ROOT, "app", name)
            if not os.path.isfile(path):
                return self.reply(b"", code=404)
            with open(path, "rb") as f:
                body = f.read()
            if name == "index.html":
                body = body.replace(b"<script", BRIDGE.encode() + b"<script", 1)
            self.reply(body, TYPES.get(os.path.splitext(name)[1], "text/plain"))

        def do_POST(self):
            # Naglowek wymusza CORS preflight, wiec obca strona tu nie trafi.
            if self.headers.get("X-Preview") != "1":
                return self.reply(b"", code=403)
            if self.path.startswith("/key/"):
                with open(fifo + ".keys", "a") as f:
                    f.write(self.path[5:] + "\n")
                return self.reply(b"ok")
            body = self.rfile.read(int(self.headers["Content-Length"]))
            command = json.loads(body.decode())["command"].replace(
                "'/scripts/", "'%s/daemon/" % ROOT)
            done = subprocess.run(["sh", "-c", command], env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE)
            self.reply(json.dumps({"returnValue": done.returncode == 0,
                                   "stdoutString": done.stdout.decode(),
                                   "stderrString": done.stderr.decode()}).encode())

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("http://127.0.0.1:%d  (pliki: %s)" % (port, tmp), flush=True)
    try:
        server.serve_forever()
    finally:
        subprocess.run(["sh", ROOT + "/daemon/wiim-pilot", "stop"], env=env)


if __name__ == "__main__":
    main()

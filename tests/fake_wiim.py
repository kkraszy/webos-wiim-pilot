"""Udawany WiiM (HTTPS, self-signed). Prawdziwego wzmacniacza testy nie dotykaja."""
import http.server
import json
import os
import ssl
import subprocess
import tempfile
import threading
import urllib.parse


class FakeWiim(object):
    def __init__(self, volume=21):
        self.vol, self.mute, self.mode, self.commands = volume, 0, "49", []
        self.preset_works = True
        self.drop_next = False
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                if fake.drop_next:      # zerwane bezczynne polaczenie
                    fake.drop_next = False
                    self.close_connection = True
                    return
                body = fake.handle(urllib.parse.unquote(self.path.split("command=")[1])).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.dir = tempfile.TemporaryDirectory()
        cert, key = (os.path.join(self.dir.name, n) for n in ("cert", "key"))
        subprocess.check_call(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                               "-subj", "/CN=wiim", "-days", "2", "-keyout", key, "-out", cert],
                              stderr=subprocess.DEVNULL)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def handle(self, command):
        if command == "getPlayerStatus":
            return json.dumps({"vol": str(self.vol), "mute": str(self.mute),
                               "mode": self.mode, "status": "play"})
        if command == "getStatusEx":
            return json.dumps({"DeviceName": "WiiM Test", "project": "WiiM_Amp_4layer"})
        if command == "getPresetInfo":
            return json.dumps({"preset_num": 1, "preset_list": [{"number": 1, "name": "Radio Test"}]})
        self.commands.append(command)
        name, _, value = command.replace("setPlayerCmd:", "").partition(":")
        if name == "vol":
            self.vol = int(value)
        elif name == "mute":
            self.mute = int(value)
        elif name == "switchmode":
            self.mode = {"optical": "43", "HDMI": "49", "line-in": "40",
                         "bluetooth": "41", "wifi": "10"}.get(value, "0")
        elif name == "MCUKeyShortClick":
            if self.preset_works:
                self.mode = "10"
        else:
            return "unknown command"
        return "OK"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.dir.cleanup()

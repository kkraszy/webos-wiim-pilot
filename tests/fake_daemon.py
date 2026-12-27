"""Daemon z udawanym pilotem i WiiM; uruchamia go tests/preview.py."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "daemon"))
import wiim_pilot as wp

base = os.environ["FAKE_REMOTE"]
paths = [base + ".in", base + ".out"]
for path in paths:
    if not os.path.exists(path):
        os.mkfifo(path)
keep = [os.open(p, os.O_RDWR | os.O_NONBLOCK) for p in paths]
open(base + ".keys", "a").close()


def feed():
    with open(base + ".keys") as keys:
        keys.seek(0, 2)
        while True:
            line = keys.readline()
            if not line:
                time.sleep(0.05)
                continue
            for value in (1, 0):
                os.write(keep[0], wp.EVENT.pack(0, 0, 1, int(line), value) + wp.EVENT.pack(0, 0, 0, 0, 0))
                time.sleep(0.05)


wp.Remote.ioctl = staticmethod(lambda fd, request, arg: b"\0")
wp.Remote.list_devices = staticmethod(lambda: [
    {"name": "LGE M-RCU - Builtin [%d]" % i, "path": p, "caps": {}} for i, p in ((0, paths[0]), (2, paths[1]))])
wp.luna = lambda uri, payload, timeout=8: {"settings": {"soundOutput": "external_arc"}, "state": "Active",
                                          "returnValue": True}
connect = wp.WiimClient.set_host
wp.WiimClient.set_host = lambda self, host: connect(self, "127.0.0.1:" + os.environ["FAKE_WIIM_PORT"])
wp.ssdp_hosts = lambda: ["127.0.0.1"]
if "--find" not in sys.argv:
    threading.Thread(target=feed, daemon=True).start()
wp.main()

"""python3 -m unittest discover tests   (bez telewizora i bez prawdziwego WiiM)"""
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", "daemon"), os.path.dirname(__file__)]
import wiim_pilot as wp
from fake_wiim import FakeWiim

wp.set_lang({"lang": "pl"})
VOL_UP, VOL_DOWN, MUTE, RED, OK_KEY, NETFLIX = 115, 114, 113, 398, 28, 1037


def key(code, value):
    return [(4, 4, 0xC0000 + code), (1, code, value), (0, 0, 0)]


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.actions, self.learned, self.grabs = [], [], []
        self.key_down = False
        self.remote = wp.Remote(lambda a, s: self.actions.append((a, s)), self.learned.append)
        self.remote.keys = {VOL_UP: "vol_up", RED: "source:optical"}
        self.inp, self.out = (os.path.join(self.dir.name, n) for n in ("in", "out"))
        os.mkfifo(self.inp)
        os.mkfifo(self.out)
        self.out_fd = os.open(self.out, os.O_RDONLY | os.O_NONBLOCK)
        self.remote.list_devices = lambda: [
            {"name": "LGE M-RCU - Builtin [%d]" % i, "path": p, "caps": {}}
            for i, p in ((0, self.inp), (2, self.out))]

        def ioctl(fd, request, arg):
            if request == wp.EVIOCGRAB:
                self.grabs.append(arg)
                return 0
            return b"\1" if self.key_down else b"\0"
        self.remote.ioctl = ioctl

    def tearDown(self):
        self.remote.release()
        os.close(self.out_fd)
        self.dir.cleanup()

    def grab(self):
        self.assertTrue(self.remote.grab(dict(wp.DEFAULTS)), self.remote.error)
        self.in_fd = os.open(self.inp, os.O_WRONLY)
        self.addCleanup(os.close, self.in_fd)

    def feed(self, events, now=0.0):
        os.write(self.in_fd, b"".join(wp.EVENT.pack(1, 1, *e) for e in events))
        self.remote.read(next(iter(self.remote.fds)), now)

    def system(self):
        """Zdarzenia, ktore zobaczyl telewizor."""
        try:
            data = os.read(self.out_fd, 65536)
        except BlockingIOError:
            return []
        return [wp.EVENT.unpack_from(data, i)[2:] for i in range(0, len(data), wp.EVENT.size)]

    def test_mapped_key_is_hidden_from_tv(self):
        self.grab()
        self.feed(key(VOL_UP, 1) + key(VOL_UP, 2) + key(VOL_UP, 0))
        self.assertEqual(self.actions, [("vol_up", None)])
        self.assertEqual(self.system(), [])

    def test_everything_else_passes_unchanged(self):
        self.grab()
        events = key(OK_KEY, 1) + key(OK_KEY, 0) + [(2, 0, 5), (2, 1, -3), (0, 0, 0)]
        self.feed(events)
        self.assertEqual(self.system(), events)
        self.assertEqual(self.actions, [])

    def test_mixed_frame(self):
        self.grab()
        self.feed([(1, VOL_UP, 1), (2, 0, 5), (0, 0, 0)])
        self.assertEqual(self.system(), [(2, 0, 5), (0, 0, 0)])

    def test_volume_repeats_and_stops(self):
        self.grab()
        self.feed(key(VOL_UP, 1), 0.0)
        self.assertAlmostEqual(self.remote.timers(0.1), 0.2)
        self.remote.timers(0.31)
        self.remote.timers(0.42)
        self.assertEqual(self.actions, [("vol_up", None), ("vol_up", 1), ("vol_up", 1)])
        self.feed(key(VOL_UP, 0), 0.7)
        self.assertIsNone(self.remote.timers(5))

    def test_lost_key_up_cannot_run_away(self):
        self.grab()
        self.feed(key(VOL_UP, 1), 0.0)
        self.assertIsNone(self.remote.timers(10.5))

    def test_source_fires_once(self):
        self.grab()
        self.feed(key(RED, 1), 0.0)
        self.assertIsNone(self.remote.timers(3))
        self.assertEqual(self.actions, [("source:optical", None)])

    def test_mapping_changed_while_pressed(self):
        self.grab()
        self.feed(key(NETFLIX, 1))
        self.system()
        self.remote.keys = {NETFLIX: "mute"}
        self.feed(key(NETFLIX, 0))
        self.assertIn((1, NETFLIX, 0), self.system())
        self.feed(key(NETFLIX, 1))
        self.remote.keys = {}
        self.feed(key(NETFLIX, 0))
        self.assertEqual(self.system(), [])

    def test_release_lets_go_of_forwarded_keys(self):
        self.grab()
        self.feed(key(OK_KEY, 1))
        self.system()
        self.remote.release()
        self.assertEqual(self.system(), [(1, OK_KEY, 0), (0, 0, 0)])

    def test_learning(self):
        self.grab()
        self.remote.learning = True
        self.feed(key(OK_KEY, 1) + key(OK_KEY, 0))
        self.assertEqual(self.learned, [])      # chroniony: dziala normalnie
        self.assertEqual(len(self.system()), 6)
        self.feed(key(VOL_UP, 1) + key(VOL_UP, 0))
        self.assertEqual((self.learned, self.actions, self.system()), ([VOL_UP], [], []))

    def test_no_grab_while_key_is_down(self):
        self.key_down = True
        self.assertFalse(self.remote.grab(dict(wp.DEFAULTS)))
        self.assertEqual(self.grabs, [])

    def test_dropped_events(self):
        self.grab()
        self.feed(key(OK_KEY, 1) + key(VOL_UP, 1))
        self.system()
        self.feed([(0, wp.SYN_DROPPED, 0)])
        self.assertEqual(self.system(), [(1, OK_KEY, 0), (0, 0, 0)])
        self.assertIsNone(self.remote.timers(1))

    def test_no_remote(self):
        self.remote.list_devices = lambda: []
        self.assertFalse(self.remote.grab(dict(wp.DEFAULTS)))
        self.assertIn("Nie znaleziono pilota", self.remote.error)


class ControllerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wiim = FakeWiim()

    @classmethod
    def tearDownClass(cls):
        cls.wiim.close()

    def setUp(self):
        self.wiim.vol, self.wiim.mute, self.wiim.mode = 21, 0, "49"
        self.wiim.commands[:] = []
        self.toasts, self.states = [], []
        self.client = wp.WiimClient(timeout=1)
        self.ctl = wp.Controller(self.client, lambda m, e: self.toasts.append((m, e)),
                                 self.states.append)
        self.ctl.config = dict(wp.DEFAULTS, wiim_ip="127.0.0.1:%d" % self.wiim.port)
        self.addCleanup(self.client.close)

    def drain(self):
        if not self.ctl.is_alive():
            self.ctl.start()
        end = time.time() + 3
        seen = -1
        while time.time() < end and (self.ctl.queue or seen != len(self.states)):
            seen = len(self.states)
            time.sleep(0.2)

    def test_fast_presses_become_one_request(self):
        for _ in range(5):
            self.ctl.submit("vol_up")
        self.drain()
        self.assertEqual(self.wiim.commands, ["setPlayerCmd:vol:31"])
        self.assertEqual(self.toasts, [("Głośność: 31", False)])

    def test_limit(self):
        self.wiim.vol = 59
        self.ctl.submit("vol_up")
        self.drain()
        self.assertEqual(self.wiim.vol, 60)
        self.wiim.vol = 75              # podniesione w aplikacji WiiM
        self.ctl.status = None
        self.ctl.submit("vol_up")
        self.drain()
        self.assertEqual(self.wiim.vol, 75)
        self.ctl.submit("vol_down")
        self.drain()
        self.assertEqual(self.wiim.vol, 73)

    def test_volume_bar(self):
        bars = []
        self.ctl.show_bar = lambda bar, message: bars.append((bar, message))
        self.wiim.vol = 57
        for action in ("vol_up", "vol_up", "mute"):
            self.ctl.submit(action)
            self.drain()
        self.assertEqual(bars, [
            ({"vol": 59, "mute": False, "limit": False}, "Głośność: 59"),
            ({"vol": 60, "mute": False, "limit": True}, "Głośność: 60 (ustawione maksimum)"),
            ({"vol": 60, "mute": True, "limit": False}, "Dźwięk wyciszony")])
        self.assertEqual(self.toasts, [])

    def test_toast_when_bar_app_is_missing(self):
        for reply, toasts in (({"returnValue": True}, []), ({}, [("Głośność: 5", False)])):
            shown = []
            bar = wp.VolumeBar(lambda m, e: shown.append((m, e)), lambda state: reply)
            bar.start()
            bar.show({"vol": 5}, "Głośność: 5")
            time.sleep(0.2)
            self.assertEqual(shown, toasts)

    def test_floor(self):
        self.wiim.vol = 1
        self.ctl.submit("vol_down")
        self.drain()
        self.assertEqual(self.wiim.vol, 0)

    def test_mute_and_volume_up_unmutes(self):
        self.ctl.submit("mute")
        self.drain()
        self.assertEqual(self.wiim.mute, 1)
        self.ctl.submit("vol_up")
        self.drain()
        self.assertEqual((self.wiim.mute, self.wiim.vol), (0, 23))

    def test_source(self):
        self.ctl.submit("source:optical")
        self.drain()
        self.assertEqual(self.wiim.commands, ["setPlayerCmd:switchmode:optical"])
        self.assertEqual(self.toasts, [("Źródło dźwięku: optyczne", False)])

    def radio(self, turned_off=True):
        calls = []
        self.ctl.RADIO_WAIT = 0.6
        self.ctl.turn_off_tv = lambda: calls.append(self.wiim.mode) or turned_off
        self.ctl.submit("radio_off:1")
        self.ctl.start()
        time.sleep(2)
        return calls

    def test_radio_plays_before_tv_goes_off(self):
        self.wiim.mute = 1
        self.assertEqual(self.radio(), ["10"])
        self.assertEqual(self.wiim.commands, ["MCUKeyShortClick:1", "setPlayerCmd:mute:0"])

    def test_tv_stays_on_when_radio_does_not_start(self):
        self.wiim.preset_works = False
        self.addCleanup(setattr, self.wiim, "preset_works", True)
        self.assertEqual(self.radio(), [])
        self.assertIn("telewizor zostaje", self.toasts[-1][0])

    def test_tv_refuses_to_turn_off(self):
        self.radio(turned_off=False)
        self.assertIn("nie dał się wyłączyć", self.toasts[-1][0])

    def test_stale_connection_is_reopened(self):
        self.ctl.submit("refresh")
        self.drain()
        self.wiim.drop_next = True
        self.ctl.submit("vol_up")
        self.drain()
        self.assertEqual(self.wiim.vol, 23)

    def test_old_commands_expire(self):
        self.ctl.queue.append(["delta", 10, time.monotonic() - 10])
        self.ctl.submit("refresh")
        self.drain()
        self.assertEqual(self.wiim.commands, [])

    def test_unreachable(self):
        self.ctl.config["wiim_ip"] = "127.0.0.1:1"
        self.ctl.submit("vol_up")
        self.drain()
        self.assertFalse(self.states[-1]["ok"])
        self.assertTrue(self.toasts[0][1])


class FindTest(unittest.TestCase):
    def test_only_devices_with_wiim_api(self):
        wiim = FakeWiim()
        self.addCleanup(wiim.close)
        host = "127.0.0.1:%d" % wiim.port
        self.assertEqual(wp.find_wiim(["127.0.0.1:1", host]), [{"ip": host, "name": "WiiM Test"}])
        self.assertEqual(wp.find_wiim([]), [])


class PowerTest(unittest.TestCase):
    def setUp(self):
        self.watch = wp.PowerWatch(None, None)
        self.watch.uptime = lambda: 9999

    def sequence(self, *states):
        return [self.watch.turned_on(s, g) for s, g in states]

    def test_standby_to_on(self):
        self.assertEqual(self.sequence(("Active", 3), ("Active Standby", 3), (None, 3),
                                       ("Active", 3), ("Active", 3)),
                         [False, False, False, True, False])

    def test_screen_saver_is_not_a_wake_up(self):
        self.assertEqual(self.sequence(("Active", 3), ("Screen Saver", 3), ("Active", 3)),
                         [False] * 3)

    def test_deep_sleep(self):
        self.assertEqual(self.sequence(("Active", 3), ("Active", 7200)), [False, True])

    def test_boot_but_not_daemon_restart(self):
        self.assertEqual(self.sequence(("Active", 0)), [False])
        self.watch.was_on = None
        self.watch.uptime = lambda: 40
        self.assertEqual(self.sequence(("Active", 0)), [True])

    def test_turn_off_tv(self):
        def run(reply, states):
            presses, states = [], list(states)
            luna = wp.luna
            wp.luna = lambda uri, payload: reply if "powerOff" in uri else {"state": states.pop(0)}
            try:
                return wp.turn_off_tv(lambda: presses.append(1), lambda s: None), len(presses)
            finally:
                wp.luna = luna
        self.assertEqual(run({"returnValue": True}, []), (True, 0))
        self.assertEqual(run({}, ["Active Standby"]), (True, 0))
        self.assertEqual(run({}, ["Active", "Active Standby"]), (True, 1))
        self.assertEqual(run({}, ["Active", "Active"]), (False, 1))

    def test_manual_choice_cancels_auto_switch(self):
        watch = wp.PowerWatch(None, None)
        watch.config = dict(wp.DEFAULTS, auto_source="optical")
        watch.SETTLE = 0.3
        threading.Timer(0.1, setattr, (watch, "cancelled", True)).start()
        self.assertFalse(watch.switch())

    def test_switch_retries_until_wiim_answers(self):
        wiim = FakeWiim()
        self.addCleanup(wiim.close)
        toasts = []
        watch = wp.PowerWatch(wp.WiimClient(timeout=1), lambda m, e: toasts.append(m))
        watch.SETTLE = watch.RETRY = 0.01
        self.addCleanup(watch.client.close)
        watch.config = dict(wp.DEFAULTS, auto_source="optical",
                            wiim_ip="127.0.0.1:%d" % wiim.port)
        wiim.drop_next = True
        self.assertTrue(watch.switch())
        self.assertEqual(wiim.commands, ["setPlayerCmd:switchmode:optical"])
        self.assertEqual(toasts, ["Źródło dźwięku: optyczne"])


class ConfigTest(unittest.TestCase):
    def test_bad_values(self):
        config, notes = wp.parse_config({
            "wiim_ip": "1.2.3.4", "step": 99, "max_volume": "x", "when": "?",
            "keys": {"115": "vol_up", "773": "mute", "abc": "mute", "5": "reboot", "6": []}})
        self.assertEqual(config["keys"], {115: "vol_up"})
        self.assertEqual((config["step"], config["max_volume"], config["when"]), (10, 60, "always"))
        self.assertEqual(len(notes), 4)
        with self.assertRaises(ValueError):
            wp.parse_config([])

    def test_devices(self):
        with tempfile.NamedTemporaryFile("w") as f:
            f.write('I: Bus=0000\nN: Name="LGE M-RCU - Builtin [0]"\nH: Handlers=kbd mouse0 event3 \n'
                    'B: EV=7\nB: KEY=1 0 f\n\nI: Bus=0000\nN: Name="LGE M-RCU - Builtin [2]"\n'
                    'H: Handlers=event5\nB: KEY=1 0 7\n')
            f.flush()
            a, b = wp.read_input_devices(f.name)
        self.assertEqual((a["path"], b["path"]), ("/dev/input/event3", "/dev/input/event5"))
        self.assertEqual((wp.missing_keys(a, b), wp.missing_keys(b, a)), ([3], []))

    def test_optical(self):
        self.assertTrue(wp.is_optical("external_optical"))
        self.assertFalse(wp.is_optical("external_arc"))
        self.assertFalse(wp.is_optical(""))


if __name__ == "__main__":
    unittest.main()

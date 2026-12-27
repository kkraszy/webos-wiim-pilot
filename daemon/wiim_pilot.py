#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wiim-pilot: przyciski pilota LG steruja glosnoscia i zrodlem WiiM (HTTP API).

Blokuje urzadzenie wejsciowe pilota (EVIOCGRAB), obsluguje przypisane przyciski,
a cala reszte (lacznie z kursorem) oddaje systemowi przez drugie urzadzenie pilota.
Gdy proces zginie, jadro samo zdejmuje blokade i pilot wraca do normalnej pracy.

Mechanizm grab + resend pochodzi z magic_mapper (MIT, Andy Fraley).
Tylko biblioteka standardowa; na telewizorze dziala jako root.
Python 3 albo 2.7 - webOS 6.5.3 ma tylko 2.7.
"""
import errno
import fcntl
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

try:
    try:
        import http.client as httplib
    except ImportError:
        import httplib
    import ssl
except ImportError:  # okrojony Python na TV - zostaje curl
    ssl = None

if sys.version_info[0] == 2:
    import ctypes

    # JSON daje unicode, a teksty w kodzie to bajty UTF-8; bez tego nie daloby sie ich laczyc.
    reload(sys)  # noqa: F821
    sys.setdefaultencoding("utf-8")
    TEXT = basestring  # noqa: F821

    class _Timespec(ctypes.Structure):
        _fields_ = [("sec", ctypes.c_long), ("nsec", ctypes.c_long)]

    _librt = ctypes.CDLL("librt.so.1", use_errno=True)

    def monotonic():
        now = _Timespec()
        if _librt.clock_gettime(1, ctypes.byref(now)):      # 1 = CLOCK_MONOTONIC
            raise OSError(ctypes.get_errno(), "clock_gettime")
        return now.sec + now.nsec / 1e9
else:
    TEXT = str
    monotonic = time.monotonic

VERSION = "1.2.1"
APP_DIR = os.environ.get("WP_DIR", "/var/lib/wiim-pilot")
RUN_DIR = os.environ.get("WP_RUN", "/var/run/wiim-pilot")

OSD_APP = "org.webosbrew.wiimpilot.osd"

EVENT = struct.Struct("llHHi")
EV_SYN, EV_KEY, EV_MSC = 0, 1, 4
SYN_DROPPED = 3
EVIOCGRAB = 0x40044590
KEY_BYTES = 256
EVIOCGKEY = 0x80000000 | (KEY_BYTES << 16) | (0x45 << 8) | 0x18

# Bez nich nie da sie obslugiwac telewizora ani cofnac zlego przypisania:
# OK, strzalki, power, klik kolka, back, home.
PROTECTED = frozenset([28, 103, 105, 106, 108, 116, 272, 412, 773])

REPEAT_AFTER = 0.3
REPEAT_EVERY = 0.1
REPEAT_LIMIT = 10.0     # zgubione "puszczenie" nie moze podglasniac bez konca
ACTION_TTL = 3.0        # stare polecenia przepadaja, zamiast odpalic po powrocie WiiM
LEARN_SECONDS = 15
UI_SECONDS = 6
TICK = 0.5
WATCHDOG = 10           # zawieszona petla = proces ginie = pilot odblokowany

SOURCE_NAMES = {"optical": "optyczne", "HDMI": "HDMI", "line-in": "Line-in",
                "bluetooth": "Bluetooth", "wifi": "Wi-Fi", "udisk": "USB"}
ACTIONS = frozenset(["vol_up", "vol_down", "mute"] + ["source:" + s for s in SOURCE_NAMES] +
                    ["radio_off:%d" % n for n in range(1, 13)])
INPUT_MODES = ("0", "40", "41", "43", "49")     # wejscia, czyli nie radio
MODES = {"10": "Wi-Fi", "31": "Spotify", "32": "TIDAL", "40": "Line-in",
         "41": "Bluetooth", "43": "optyczne", "49": "HDMI", "1": "AirPlay"}

DEFAULTS = {
    "wiim_ip": "", "when": "always", "step": 2, "max_volume": 60,
    "toast": True, "ir": False,
    "lang": "en", "auto_source": "",      # zrodlo po wlaczeniu TV; puste = nie przelaczaj
    "input_device": "LGE M-RCU - Builtin [0]",
    "output_device": "LGE M-RCU - Builtin [2]",
    "ir_device": "LGE RCU",
    "keys": {},
}


# Teksty, ktore widzi uzytkownik (powiadomienia i stan w panelu). Log zostaje po polsku.
EN = {
    "optyczne": "optical",
    "tryb %s": "mode %s",
    "brak poprawnego adresu WiiM": "no valid WiiM address",
    "pominięto przycisk %s: %s": "skipped button %s: %s",
    "przycisk %s jest chroniony": "button %s is protected",
    "ustawienia nie są obiektem JSON": "the settings are not a JSON object",
    "WiiM odpowiedział HTTP %s": "WiiM answered HTTP %s",
    "WiiM nie odpowiada (%s)": "WiiM is not responding (%s)",
    "Nie ustawiono adresu WiiM": "The WiiM address is not set",
    "WiiM odrzucił komendę %s": "WiiM rejected the command %s",
    "Nieczytelna odpowiedź WiiM": "Unreadable response from WiiM",
    "Głośność: %s": "Volume: %s",
    "Głośność: %s (ustawione maksimum)": "Volume: %s (set maximum)",
    "Dźwięk wyciszony": "Sound muted",
    "Źródło dźwięku: %s": "Sound source: %s",
    "Włączam radio i wyłączam telewizor": "Starting radio and turning off the TV",
    "Radio nie ruszyło (preset %s), telewizor zostaje włączony":
        "Radio did not start (preset %s), the TV stays on",
    "Radio gra, ale telewizor nie dał się wyłączyć": "Radio is playing, but the TV did not turn off",
    "Nie udało się przełączyć źródła WiiM": "Could not switch the WiiM source",
    "Nie znaleziono pilota „%s”": "Remote “%s” not found",
    "Brak urządzenia, przez które można oddać przyciski systemowi":
        "No device available to pass buttons back to the system",
    "Czekam na puszczenie przycisku": "Waiting for the button to be released",
    "Nie mogę przejąć pilota: %s": "Cannot take over the remote: %s",
    "Utracono połączenie z pilotem": "Lost connection to the remote",
    "Nie mogę wczytać ustawień: %s": "Cannot load the settings: %s",
}
LANG = "en"     # polski tylko na wyrazne zyczenie; panel zapisuje jezyk telewizora


def set_lang(raw):
    global LANG
    LANG = "pl" if isinstance(raw, dict) and raw.get("lang") == "pl" else "en"


def tr(text, *args):
    if LANG == "en":
        text = EN.get(text, text)
    return text % args if args else text


def log(message):
    sys.stdout.write("%s %s\n" % (time.strftime("%m-%d %H:%M:%S"), message))
    sys.stdout.flush()


def output_of(command, timeout):
    """Wyjscie polecenia; po czasie zabite. Python 2.7 nie zna timeout w subprocess."""
    with open(os.devnull, "w") as null:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=null)
    timer = threading.Timer(timeout, process.kill)
    timer.daemon = True
    timer.start()
    try:
        out = process.communicate()[0]
    finally:
        timer.cancel()
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command[0])
    return out.decode("utf-8", "replace")


def write_atomic(path, text):
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.current_thread().ident)
    with open(tmp, "w") as handle:
        handle.write(text)
    os.rename(tmp, path)


def file_age(path):
    """Wiek pliku w sekundach albo None. abs(): zegar TV potrafi skoczyc."""
    try:
        return abs(time.time() - os.stat(path).st_mtime)
    except OSError:
        return None


# ---------------------------------------------------------------- konfiguracja

def parse_config(raw):
    """Sprawdza surowy JSON; bledne pola wracaja do domyslnych. -> (config, uwagi)"""
    if not isinstance(raw, dict):
        raise ValueError(tr("ustawienia nie są obiektem JSON"))
    config, notes = dict(DEFAULTS), []

    ip = raw.get("wiim_ip", "")
    if isinstance(ip, TEXT) and re.match(r"^[A-Za-z0-9.-]{1,253}$", ip):
        config["wiim_ip"] = ip
    else:
        notes.append(tr("brak poprawnego adresu WiiM"))
    if raw.get("when") in ("always", "optical"):
        config["when"] = raw["when"]
    if raw.get("auto_source") in SOURCE_NAMES:
        config["auto_source"] = raw["auto_source"]
    for name, low, high in (("step", 1, 10), ("max_volume", 1, 100)):
        value = raw.get(name, config[name])
        if isinstance(value, int) and not isinstance(value, bool):
            config[name] = min(high, max(low, value))
    if raw.get("lang") in ("pl", "en"):
        config["lang"] = raw["lang"]
    for name in ("toast", "ir"):
        if isinstance(raw.get(name), bool):
            config[name] = raw[name]
    for name in ("input_device", "output_device", "ir_device"):
        if isinstance(raw.get(name), TEXT) and raw[name]:
            config[name] = raw[name]

    keys = {}
    raw_keys = raw.get("keys")
    for code, action in (raw_keys.items() if isinstance(raw_keys, dict) else ()):
        if not str(code).isdigit() or not isinstance(action, TEXT) or action not in ACTIONS:
            notes.append(tr("pominięto przycisk %s: %s", code, action))
        elif int(code) in PROTECTED:
            notes.append(tr("przycisk %s jest chroniony", code))
        else:
            keys[int(code)] = action
    config["keys"] = keys
    return config, notes


# ------------------------------------------------------------------------ WiiM

class WiimError(Exception):
    pass


class WiimClient(object):
    """Komendy httpapi.asp po jednym, utrzymywanym polaczeniu HTTPS."""

    def __init__(self, timeout=3):
        self.timeout = timeout
        self.host = ""
        self.conn = None
        self.context = None
        if ssl:
            # WiiM ma certyfikat self-signed, nie ma czego weryfikowac.
            self.context = ssl.create_default_context()
            self.context.check_hostname = False
            self.context.verify_mode = ssl.CERT_NONE

    def set_host(self, host):
        if host != self.host:
            self.close()
            self.host = host

    def close(self):
        if self.conn:
            self.conn.close()
            self.conn = None

    def _connect(self):
        host, _, port = self.host.partition(":")
        return httplib.HTTPSConnection(host, int(port or 443),
                                       timeout=self.timeout, context=self.context)

    def _request(self, path):
        # Po przerwie WiiM mogl zamknac polaczenie, wtedy probujemy raz na swiezym.
        # Powtorka jest bezpieczna: wysylamy tylko wartosci bezwzgledne.
        while True:
            reused = self.conn is not None
            if not reused:
                self.conn = self._connect()
            try:
                self.conn.request("GET", path)
                response = self.conn.getresponse()
                body = response.read().decode("utf-8", "replace")
                if response.status != 200:
                    raise WiimError(tr("WiiM odpowiedział HTTP %s", response.status))
                return body
            except (IOError, OSError, httplib.HTTPException) as error:
                self.close()
                if not reused:
                    raise WiimError(tr("WiiM nie odpowiada (%s)", error or type(error).__name__))

    def _curl(self, path):
        try:
            return output_of(["curl", "-k", "-s", "-f", "-m", str(self.timeout),
                              "https://%s%s" % (self.host, path)], self.timeout + 2)
        except (OSError, subprocess.CalledProcessError) as error:
            raise WiimError(tr("WiiM nie odpowiada (%s)", error))

    def command(self, command):
        if not self.host:
            raise WiimError(tr("Nie ustawiono adresu WiiM"))
        path = "/httpapi.asp?command=" + command
        body = self._request(path) if self.context else self._curl(path)
        if "fail" in body[:80].lower() or "unknown command" in body.lower():
            raise WiimError(tr("WiiM odrzucił komendę %s", command))
        return body

    def status(self):
        try:
            data = json.loads(self.command("getPlayerStatus"))
            return {"vol": int(data["vol"]), "mute": str(data["mute"]) == "1",
                    "mode": str(data.get("mode", "")),
                    "playing": data.get("status") == "play"}
        except (ValueError, KeyError, TypeError):
            raise WiimError(tr("Nieczytelna odpowiedź WiiM"))


def ssdp_hosts(seconds=3):
    """Adresy odtwarzaczy UPnP w sieci lokalnej."""
    query = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
             "MX: 1\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n").encode("ascii")
    hosts = []
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.5)
        end, sent = monotonic() + seconds, 0
        while monotonic() < end:
            if sent < 3:        # UDP potrafi zginac
                sock.sendto(query, ("239.255.255.250", 1900))
                sent += 1
            try:
                host = sock.recvfrom(4096)[1][0]
            except socket.timeout:
                continue
            if host not in hosts:
                hosts.append(host)
    except (IOError, OSError) as error:
        sys.stderr.write("SSDP: %s\n" % error)
    finally:
        sock.close()
    return hosts


def find_wiim(hosts):
    """Zostawia tylko urzadzenia z API WiiM (telewizor tez jest odtwarzaczem UPnP)."""
    found = []

    def check(host):
        client = WiimClient(timeout=2)
        client.set_host(host)
        try:
            data = json.loads(client.command("getStatusEx"))
            if data.get("project"):
                found.append({"ip": host, "name": data.get("DeviceName") or "WiiM"})
        except (WiimError, ValueError, AttributeError):
            pass
        finally:
            client.close()

    threads = [threading.Thread(target=check, args=(host,)) for host in hosts]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return sorted(found, key=lambda device: device["ip"])


class Controller(threading.Thread):
    """Wykonuje akcje w osobnym watku; petla pilota nigdy nie czeka na siec."""

    RADIO_WAIT = 12     # tyle ma radio na start, zanim uznamy, ze nie gra

    def __init__(self, client, notify, on_state, turn_off_tv=None, show_bar=None):
        threading.Thread.__init__(self)
        self.daemon = True
        self.client = client
        self.notify = notify
        self.on_state = on_state
        self.turn_off_tv = turn_off_tv
        self.show_bar = show_bar
        self.bar = None         # stan dla paska glosnosci po ostatniej akcji
        self.presets = {}
        self.presets_at = -1000
        self.config = dict(DEFAULTS)
        self.cond = threading.Condition()
        self.queue = []         # [akcja, krok, czas]
        self.status = None
        self.status_at = 0

    def submit(self, action, step=None):
        now = monotonic()
        with self.cond:
            if action in ("vol_up", "vol_down"):
                delta = step or self.config["step"]
                delta = delta if action == "vol_up" else -delta
                last = self.queue[-1] if self.queue else None
                if last and last[0] == "delta":
                    last[1] += delta
                    last[2] = now
                else:
                    self.queue.append(["delta", delta, now])
            elif action != "refresh" or not self.queue:
                self.queue.append([action, 0, now])
            self.cond.notify()

    def run(self):
        while True:
            with self.cond:
                while not self.queue:
                    self.cond.wait()
                action, delta, at = self.queue.pop(0)
                config = self.config
            if monotonic() - at > ACTION_TTL:
                continue
            self.client.set_host(config["wiim_ip"])
            try:
                self.bar = None
                message = self.perform(action, delta, config)
            except WiimError as error:
                self.status = None
                self.on_state({"ok": False, "error": str(error)})
                if action != "refresh":
                    log("%s: %s" % (action, error))
                    self.notify(str(error), True)
                continue
            except Exception as error:  # watek musi przezyc wszystko
                log("blad akcji %s: %r" % (action, error))
                continue
            if self.status:
                self.on_state({"ok": True, "vol": self.status["vol"],
                               "mute": self.status["mute"],
                               "source": tr(MODES[self.status["mode"]])
                               if self.status["mode"] in MODES
                               else tr("tryb %s", self.status["mode"])})
            if message and config["toast"]:
                if self.bar and self.show_bar:
                    self.show_bar(self.bar, message)
                else:
                    self.notify(message, False)

    def volume_message(self, limit=False):
        status = self.status
        self.bar = {"vol": status["vol"], "mute": status["mute"], "limit": limit}
        if status["mute"]:
            return tr("Dźwięk wyciszony")
        return tr("Głośność: %s (ustawione maksimum)" if limit else "Głośność: %s", status["vol"])

    def fresh_status(self, max_age=5):
        # Glosnosc mogla sie zmienic w aplikacji WiiM, wiec pamietamy ja tylko chwile.
        if not self.status or monotonic() - self.status_at > max_age:
            self.status = self.client.status()
            self.status_at = monotonic()
        return self.status

    def set_volume(self, volume):
        self.client.command("setPlayerCmd:vol:%d" % volume)
        self.status["vol"] = volume
        self.status_at = monotonic()

    def set_mute(self, mute):
        self.client.command("setPlayerCmd:mute:%d" % (1 if mute else 0))
        self.status["mute"] = mute
        self.status_at = monotonic()

    def perform(self, action, delta, config):
        """Wykonuje akcje, zwraca tekst powiadomienia albo None."""
        if action == "refresh":
            self.fresh_status(0)
            self.load_presets()
            return None
        if action == "delta":
            status = self.fresh_status()
            current, limit = status["vol"], config["max_volume"]
            if delta > 0:
                # Limit nie moze sciszyc, gdy glosnosc podniesiono gdzie indziej.
                volume = max(current, min(current + delta, limit))
                if status["mute"]:
                    self.set_mute(False)
            else:
                volume = max(0, current + delta)
            if volume != current:
                self.set_volume(volume)
            return self.volume_message(limit=delta > 0 and volume >= limit)
        if action == "mute":
            status = self.fresh_status(0)
            self.set_mute(not status["mute"])
            return self.volume_message()
        if action.startswith("radio_off:"):
            return self.radio_off(action.partition(":")[2])
        source = action.partition(":")[2]
        self.client.command("setPlayerCmd:switchmode:" + source)
        self.status = None
        return tr("Źródło dźwięku: %s", tr(SOURCE_NAMES[source]))

    def load_presets(self):
        """Nazwy presetow dla panelu; ich brak niczego nie psuje."""
        if monotonic() - self.presets_at < 60:
            return
        self.presets_at = monotonic()
        try:
            data = json.loads(self.client.command("getPresetInfo"))
            self.presets = dict((str(p["number"]), str(p["name"])) for p in data["preset_list"])
        except (WiimError, ValueError, KeyError, TypeError):
            pass

    def radio_off(self, preset):
        """Wlacza preset, a telewizor gasi dopiero, gdy WiiM naprawde gra."""
        self.notify(tr("Włączam radio i wyłączam telewizor"), False)
        self.client.command("MCUKeyShortClick:" + preset)
        end = monotonic() + self.RADIO_WAIT
        while True:
            time.sleep(0.5)
            status = self.fresh_status(0)
            if status["playing"] and status["mode"] not in INPUT_MODES:
                break
            if monotonic() > end:
                raise WiimError(tr("Radio nie ruszyło (preset %s), telewizor zostaje włączony", preset))
        if status["mute"]:
            self.set_mute(False)
        log("gra preset %s, wylaczam telewizor" % preset)
        if not self.turn_off_tv():
            raise WiimError(tr("Radio gra, ale telewizor nie dał się wyłączyć"))
        return None


# ------------------------------------------------------------------------ webOS

def luna(uri, payload, timeout=8):
    try:
        return json.loads(output_of(["luna-send", "-n", "1", uri, json.dumps(payload)], timeout))
    except (OSError, ValueError, subprocess.CalledProcessError):
        return {}


def turn_off_tv(press_power, pause=time.sleep):
    """Wylacza telewizor. Gdy system odrzuci polecenie, udaje przycisk zasilania."""
    if luna("luna://com.webos.service.tvpower/power/powerOff",
            {"reason": "remoteKey"}).get("returnValue") is True:
        return True
    pause(1)
    # Zasilanie to przelacznik, wiec tylko gdy TV na pewno jest nadal wlaczony.
    if PowerWatch.read_state() not in PowerWatch.ON_STATES:
        return True
    log("powerOff odrzucone, wysylam przycisk zasilania")
    press_power()
    pause(5)
    return PowerWatch.read_state() not in PowerWatch.ON_STATES


class Notifier(threading.Thread):
    """Powiadomienia na ekranie; z serii zmian glosnosci pokazuje tylko ostatnia."""

    SETTLE = 0.5

    def __init__(self, send=None):
        threading.Thread.__init__(self)
        self.daemon = True
        self.cond = threading.Condition()
        self.message = None
        self.error_at = -100
        self.send = send or (lambda text: luna(
            "luna://com.webos.notification/createToast", {"message": text}))

    def notify(self, message, is_error):
        now = monotonic()
        with self.cond:
            if is_error:
                if now - self.error_at < 10:
                    return
                self.error_at = now
            self.message = message
            self.cond.notify()

    def run(self):
        while True:
            with self.cond:
                while self.message is None:
                    self.cond.wait()
                message = None
                while message is not self.message:      # czekamy, az seria ucichnie
                    message = self.message
                    self.cond.wait(self.SETTLE)
                self.message = None
            self.send(message)


class VolumeBar(threading.Thread):
    """Pasek glosnosci (aplikacja osd/). Pokazuje tylko najnowszy stan; gdy aplikacji
    nie ma, zostaje zwykle powiadomienie."""

    def __init__(self, notify, launch=None):
        threading.Thread.__init__(self)
        self.daemon = True
        self.cond = threading.Condition()
        self.pending = None
        self.notify = notify
        self.launch = launch or (lambda bar: luna(
            "luna://com.webos.applicationManager/launch", {"id": OSD_APP, "params": bar}))

    def show(self, bar, message):
        with self.cond:
            self.pending = (bar, message)
            self.cond.notify()

    def run(self):
        while True:
            with self.cond:
                while self.pending is None:
                    self.cond.wait()
                (bar, message), self.pending = self.pending, None
            if self.launch(bar).get("returnValue") is not True:
                self.notify(message, False)


def is_optical(output):
    # external_speaker / tv_external_speaker to nazwy wyjscia optycznego
    # ze starszych webOS i z trybu "glosnik TV + optyczne".
    return "optical" in output or output in ("external_speaker", "tv_external_speaker")


class SoundOutput(threading.Thread):
    """Co kilka sekund sprawdza, dokad TV wysyla dzwiek (tylko gdy to potrzebne)."""

    def __init__(self):
        threading.Thread.__init__(self)
        self.daemon = True
        self.wanted = threading.Event()
        self.value = ""

    def run(self):
        while True:
            self.wanted.wait()
            reply = luna("luna://com.webos.settingsservice/getSystemSettings",
                         {"category": "sound", "keys": ["soundOutput"]})
            settings = reply.get("settings")
            value = settings.get("soundOutput") if isinstance(settings, dict) else None
            if value and value != self.value:  # pusty odczyt = zostaje poprzedni
                log("wyjscie dzwieku TV: %s" % value)
                self.value = str(value)
            time.sleep(5)


class PowerWatch(threading.Thread):
    """Po wlaczeniu telewizora przelacza WiiM na wybrane zrodlo, raz na wlaczenie."""

    POLL = 3
    SETTLE = 4          # siec i wejscie audio potrzebuja chwili po wybudzeniu
    TRIES, RETRY = 10, 6
    SLEEP_GAP = 60      # dluzsza dziura w petli = TV spal razem z tym procesem
    BOOT_WINDOW = 300
    # Wygaszacz i wylaczony ekran to nadal wlaczony telewizor.
    ON_STATES = ("Active", "Screen Saver", "Screen Off")

    def __init__(self, client, notify):
        threading.Thread.__init__(self)
        self.daemon = True
        self.client = client
        self.notify = notify
        self.config = dict(DEFAULTS)
        self.enabled = threading.Event()
        self.was_on = None      # None = jeszcze nie wiadomo
        self.cancelled = False

    @staticmethod
    def read_state():
        return luna("luna://com.webos.service.tvpower/power/getPowerState", {}).get("state")

    @staticmethod
    def uptime():
        try:
            with open("/proc/uptime") as handle:
                return float(handle.read().split()[0])
        except (IOError, OSError, ValueError):
            return float("inf")

    def turned_on(self, state, gap):
        """Czy ten odczyt oznacza wlaczenie telewizora."""
        if not state:           # usluga tvpower miewa przerwy - czekamy dalej
            return False
        is_on, before = state in self.ON_STATES, self.was_on
        self.was_on = is_on
        if not is_on:
            return False
        if before is None:      # start TV, a nie restart samego daemona
            return self.uptime() < self.BOOT_WINDOW
        return not before or gap > self.SLEEP_GAP

    def switch(self):
        source = self.config["auto_source"]
        self.cancelled = False
        for attempt in range(self.TRIES):
            time.sleep(self.RETRY if attempt else self.SETTLE)
            # Zrodlo wybrane pilotem w miedzyczasie ma pierwszenstwo.
            if self.cancelled or not source or source != self.config["auto_source"]:
                return False
            self.client.set_host(self.config["wiim_ip"])
            try:
                self.client.command("setPlayerCmd:switchmode:" + source)
            except WiimError as error:
                log("zrodlo po wlaczeniu TV, proba %d: %s" % (attempt + 1, error))
                continue
            log("TV wlaczony, WiiM na zrodle %s" % source)
            if self.config["toast"]:
                self.notify(tr("Źródło dźwięku: %s", tr(SOURCE_NAMES[source])), False)
            return True
        self.notify(tr("Nie udało się przełączyć źródła WiiM"), True)
        return False

    def run(self):
        last = time.time()
        pending_gap = 0
        while True:
            if not self.enabled.is_set():
                self.was_on = None
                self.enabled.wait()
                last, pending_gap = time.time(), 0
            state = self.read_state()
            now = time.time()
            # Dziura nie moze przepasc, gdy pierwszy odczyt po wybudzeniu jest pusty.
            pending_gap = max(pending_gap, now - last)
            last = now
            if self.turned_on(state, pending_gap):
                self.switch()
                last = time.time()
            if state:
                pending_gap = 0
            time.sleep(self.POLL)


# ----------------------------------------------------------------------- pilot

def read_input_devices(path="/proc/bus/input/devices"):
    """-> [{name, path, caps: {KEY: int, REL: int, ...}}]"""
    try:
        with open(path) as handle:
            blocks = handle.read().strip().split("\n\n")
    except (IOError, OSError):
        return []
    devices = []
    for block in blocks:
        name = re.search(r'^N: Name="(.*)"$', block, re.M)
        event = re.search(r"^H: Handlers=.*?\b(event\d+)\b", block, re.M)
        if not name or not event:
            continue
        caps = {}
        for kind, words in re.findall(r"^B: (\w+)=([0-9a-f ]+)$", block, re.M):
            caps[kind] = words.split()
        devices.append({"name": name.group(1), "path": "/dev/input/" + event.group(1),
                        "caps": caps})
    return devices


def missing_keys(source, target):
    """Kody przyciskow, ktorych urzadzenie wyjsciowe nie przepusci."""
    word_bits = struct.calcsize("l") * 8

    def bits(device):
        value = 0
        for word in device["caps"].get("KEY", []):
            value = (value << word_bits) | int(word, 16)
        return value

    left, codes, code = bits(source) & ~bits(target), [], 0
    while left:
        if left & 1:
            codes.append(code)
        left >>= 1
        code += 1
    return codes


class Remote(object):
    """Blokada pilota i rozdzielanie zdarzen. Wolane tylko z petli glownej."""

    ioctl = staticmethod(fcntl.ioctl)
    list_devices = staticmethod(read_input_devices)

    def __init__(self, on_action, on_learn):
        self.on_action = on_action
        self.on_learn = on_learn
        self.keys = {}
        self.learning = False
        self.fds = {}           # fd -> niedokonczona ramka zdarzen
        self.out = None
        self.presses = {}       # kod -> stan nacisniecia przypisanego przycisku
        self.forwarded = set()  # przyciski wcisniete po stronie systemu
        self.error = ""
        self.info = {}

    @property
    def grabbed(self):
        return bool(self.fds)

    def grab(self, config):
        """Przejmuje pilota. False = nie teraz (powod w self.error)."""
        devices = self.list_devices()
        by_name = dict((d["name"], d) for d in devices)
        source = by_name.get(config["input_device"])
        if not source:
            self.error = tr("Nie znaleziono pilota „%s”", config["input_device"])
            return False
        target = by_name.get(config["output_device"])
        if not target or target is source:
            prefix = config["input_device"].split("[")[0]
            others = [d for d in devices
                      if d["name"].startswith(prefix) and d is not source]
            target = others[-1] if others else None
        if not target:
            self.error = tr("Brak urządzenia, przez które można oddać przyciski systemowi")
            return False

        wanted = [source]
        if config["ir"] and config["ir_device"] in by_name:
            wanted.append(by_name[config["ir_device"]])
        opened = []
        try:
            self.out = os.open(target["path"], os.O_WRONLY | os.O_NONBLOCK)
            for device in wanted:
                fd = os.open(device["path"], os.O_RDONLY | os.O_NONBLOCK)
                opened.append(fd)
                if self._any_key_down(fd):
                    # Inaczej system nie zobaczylby puszczenia tego przycisku.
                    self._close(opened)
                    self.error = tr("Czekam na puszczenie przycisku")
                    return False
            for fd in opened:
                self.ioctl(fd, EVIOCGRAB, 1)
        except (IOError, OSError) as error:
            self._close(opened)
            self.error = tr("Nie mogę przejąć pilota: %s", error)
            return False
        self.fds = dict((fd, []) for fd in opened)
        self.error = ""
        self.info = {"input": source["name"], "output": target["name"],
                     "output_path": target["path"],
                     "missing": missing_keys(source, target)}
        log("pilot przejety: %s -> %s" % (source["path"], target["path"]))
        if self.info["missing"]:
            log("UWAGA: %s nie przepusci kodow %s"
                % (target["name"], self.info["missing"][:40]))
        return True

    def _any_key_down(self, fd):
        try:
            state = self.ioctl(fd, EVIOCGKEY, b"\0" * KEY_BYTES)
            return any(bytearray(state))
        except (IOError, OSError):
            return False

    def _close(self, fds):
        for fd in fds:
            os.close(fd)
        if self.out is not None:
            os.close(self.out)
            self.out = None

    def release(self):
        if not self.fds:
            return
        self._release_forwarded()
        self._close(list(self.fds))     # zamkniecie zdejmuje blokade
        self.fds = {}
        self.presses.clear()
        log("pilot oddany systemowi")

    def _release_forwarded(self):
        # Bez tego system widzialby przycisk wcisniety na zawsze.
        for code in sorted(self.forwarded):
            self._send([(EV_KEY, code, 0), (EV_SYN, 0, 0)])
        self.forwarded.clear()

    def _send(self, frame):
        data = b"".join(EVENT.pack(0, 0, *event) for event in frame)
        try:
            os.write(self.out, data)
        except (IOError, OSError) as error:
            log("nie moge oddac przycisku systemowi: %s" % error)
            raise

    def read(self, fd, now):
        """Wczytuje zdarzenia. Rzuca OSError, gdy urzadzenie zniklo."""
        data = os.read(fd, EVENT.size * 64)
        if not data:
            raise OSError("urzadzenie zamkniete")
        for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
            _, _, kind, code, value = EVENT.unpack_from(data, offset)
            frame = self.fds[fd]
            if kind == EV_SYN and code == SYN_DROPPED:
                self.fds[fd] = []
                self._release_forwarded()
                for press in self.presses.values():
                    press["done"] = True
                continue
            frame.append((kind, code, value))
            if kind == EV_SYN:
                self.fds[fd] = []
                self._frame(frame, now)

    def _frame(self, frame, now):
        kept, swallowed = [], False
        for event in frame:
            if event[0] == EV_KEY and self._key(event[1], event[2], now):
                swallowed = True
            else:
                kept.append(event)
        if swallowed:   # EV_MSC to kod skanu polknietego przycisku
            kept = [event for event in kept if event[0] != EV_MSC]
        if any(event[0] != EV_SYN for event in kept):
            self._send(kept)

    def _key(self, code, value, now):
        """True = zdarzenie nasze, system go nie zobaczy."""
        if value == 1:
            if code not in PROTECTED:
                if self.learning:
                    self.learning = False
                    self.presses[code] = {"done": True}
                    self.on_learn(code)
                    return True
                if code in self.keys:
                    self._press(code, self.keys[code], now)
                    return True
            self.forwarded.add(code)
            return False
        # O puszczeniu decyduje to, co stalo sie z nacisnieciem, a nie biezace
        # przypisania - te mogly sie w miedzyczasie zmienic.
        if code in self.presses:
            if value == 0:
                del self.presses[code]
            return True
        if value == 0:
            self.forwarded.discard(code)
        return False

    def _press(self, code, action, now):
        # Powtarza sie tylko glosnosc; zrodlo i wyciszenie dzialaja raz.
        self.presses[code] = {"done": action not in ("vol_up", "vol_down"),
                              "action": action, "since": now, "due": now + REPEAT_AFTER}
        self.on_action(action, None)

    def timers(self, now):
        """Powtarza trzymana glosnosc; zwraca sekundy do nastepnego terminu albo None."""
        waits = []
        for state in self.presses.values():
            if state["done"]:
                continue
            if now - state["since"] > REPEAT_LIMIT:
                state["done"] = True
                continue
            if now >= state["due"]:
                self.on_action(state["action"], 1)
                state["due"] = now + REPEAT_EVERY
            waits.append(max(0.0, state["due"] - now))
        return min(waits) if waits else None


# ------------------------------------------------------------------------ calosc

class App(object):
    def __init__(self, duration=None):
        self.deadline = monotonic() + duration if duration else None
        self.config_path = os.path.join(APP_DIR, "config.json")
        self.config_stamp = None
        self.config = dict(DEFAULTS)
        self.config_error = ""
        self.lock = threading.Lock()
        self.wiim = {}
        self.written = None
        self.learned_until = 0
        self.ui_refresh_at = 0
        self.retry_at = 0
        self.stopping = False

        self.notifier = Notifier()
        self.bar = VolumeBar(self.notifier.notify)
        self.controller = Controller(WiimClient(), self.notifier.notify, self.set_wiim,
                                     lambda: turn_off_tv(self.press_power), self.bar.show)
        self.sound = SoundOutput()
        self.power = PowerWatch(WiimClient(), self.notifier.notify)
        self.remote = Remote(self.on_action, self.on_learn)

    def run_path(self, name):
        return os.path.join(RUN_DIR, name)

    def set_wiim(self, state):
        with self.lock:
            self.wiim = state

    def on_action(self, action, step):
        if action.startswith(("source:", "radio_off:")):
            self.power.cancelled = True
        self.controller.submit(action, step)

    def press_power(self):
        path = self.remote.info.get("output_path")
        if not path:
            return
        try:
            fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        except (IOError, OSError) as error:
            log("przycisk zasilania: %s" % error)
            return
        try:
            for value in (1, 0):
                os.write(fd, EVENT.pack(0, 0, EV_KEY, 116, value) + EVENT.pack(0, 0, EV_SYN, 0, 0))
                time.sleep(0.1)
        except (IOError, OSError) as error:
            log("przycisk zasilania: %s" % error)
        finally:
            os.close(fd)

    def on_learn(self, code):
        write_atomic(self.run_path("learned.json"), json.dumps({"code": code}))
        self._remove("learn")
        log("rozpoznano przycisk %d" % code)

    def _remove(self, name):
        try:
            os.unlink(self.run_path(name))
        except OSError:
            pass

    def load_config(self):
        try:
            info = os.stat(self.config_path)
            stamp = (info.st_mtime, info.st_size, info.st_ino)
        except OSError:
            stamp = ()
        if stamp == self.config_stamp:
            return
        self.config_stamp = stamp
        try:
            with open(self.config_path) as handle:
                raw = json.load(handle)
            set_lang(raw)
            config, notes = parse_config(raw)
        except (IOError, OSError, ValueError) as error:
            self.config_error = tr("Nie mogę wczytać ustawień: %s", error)
            log(self.config_error)
            return
        self.config_error = "; ".join(notes)
        log("ustawienia wczytane, przyciskow: %d %s" % (len(config["keys"]), self.config_error))
        devices = ("ir", "input_device", "output_device", "ir_device")
        if any(config[k] != self.config[k] for k in devices):
            self.remote.release()
        if config["lang"] != self.config["lang"]:
            self.remote.error = ""      # wroci w nowym jezyku przy najblizszej probie
            self.retry_at = 0
        self.config = config
        self.controller.config = config
        self.remote.keys = config["keys"]
        self.power.config = config
        if config["auto_source"]:
            self.power.enabled.set()
        else:
            self.power.enabled.clear()
        if config["when"] == "optical":
            self.sound.wanted.set()
        else:
            self.sound.wanted.clear()

    def poll_ui(self, now):
        """Panel na TV rozmawia z daemonem przez pliki w RUN_DIR."""
        age = file_age(self.run_path("learn"))
        self.remote.learning = age is not None and age < LEARN_SECONDS
        if age is not None and age >= LEARN_SECONDS:
            self._remove("learn")
        age = file_age(self.run_path("ui"))
        if age is not None and age < UI_SECONDS and now >= self.ui_refresh_at:
            self.ui_refresh_at = now + 2
            self.controller.submit("refresh")

    def should_grab(self):
        if self.remote.learning:
            return True
        if not self.config["keys"]:
            return False
        return self.config["when"] == "always" or is_optical(self.sound.value)

    def write_state(self):
        with self.lock:
            wiim = self.wiim
        state = {"version": VERSION, "pid": os.getpid(), "grabbed": self.remote.grabbed,
                 "learning": self.remote.learning,
                 "sound_output": self.sound.value, "error": self.remote.error,
                 "config_error": self.config_error, "wiim": wiim,
                 "presets": self.controller.presets,
                 "devices": self.remote.info}
        text = json.dumps(state, sort_keys=True)
        if text != self.written:
            write_atomic(self.run_path("state.json"), text)
            self.written = text

    def step(self):
        now = monotonic()
        self.load_config()
        self.poll_ui(now)
        if self.should_grab():
            if not self.remote.grabbed and now >= self.retry_at:
                before = self.remote.error
                if not self.remote.grab(self.config):
                    self.retry_at = now + 1
                    if self.remote.error != before:
                        log(self.remote.error)
        else:
            self.remote.error = ""
            # Nie w trakcie nacisniecia - system dostalby samo puszczenie.
            if self.remote.grabbed and not self.remote.presses:
                self.remote.release()
        self.write_state()

    def loop(self):
        next_step = 0
        while not self.stopping:
            signal.alarm(WATCHDOG)
            now = monotonic()
            if self.deadline and now >= self.deadline:
                log("koniec proby")
                return
            if now >= next_step:
                self.step()
                next_step = now + TICK
            wait = self.remote.timers(monotonic())
            timeout = max(0.0, next_step - monotonic())
            if wait is not None:
                timeout = min(timeout, wait)
            try:
                ready = select.select(list(self.remote.fds), [], [], timeout)[0]
            except (OSError, select.error) as error:
                if error.args[0] != errno.EINTR:    # 2.7: przerwane sygnalem
                    raise
                continue
            for fd in ready:
                try:
                    self.remote.read(fd, monotonic())
                except (IOError, OSError) as error:
                    if error.errno == errno.EAGAIN:
                        continue
                    log("utracono pilota: %s" % error)
                    self.remote.error = tr("Utracono połączenie z pilotem")
                    try:
                        self.remote.release()
                    except (IOError, OSError):
                        # Nie da sie posprzatac: wyjscie z procesu zdejmie blokade.
                        return
                    self.retry_at = monotonic() + 1
                    break

    def stop(self, *_):
        self.stopping = True

    def run(self):
        if not os.path.isdir(RUN_DIR):
            os.makedirs(RUN_DIR)
        for name in ("learn", "learned.json"):
            self._remove(name)
        write_atomic(self.run_path("daemon.pid"), str(os.getpid()))
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        log("wiim-pilot %s, HTTP przez %s" % (VERSION, "ssl" if ssl else "curl"))
        for thread in (self.notifier, self.bar, self.controller, self.sound, self.power):
            thread.start()
        try:
            self.loop()
        finally:
            try:
                self.remote.release()
            finally:
                self._remove("state.json")
                self._remove("daemon.pid")


def probe():
    """Diagnostyka tylko do odczytu: niczego nie blokuje i nie przelacza."""
    print("wiim-pilot %s, Python %s, HTTP przez %s"
          % (VERSION, sys.version.split()[0], "ssl" if ssl else "curl"))
    try:
        with open(os.path.join(APP_DIR, "config.json")) as handle:
            config, notes = parse_config(json.load(handle))
        print("ustawienia: %s %s" % (json.dumps(config, sort_keys=True), notes or ""))
    except (IOError, OSError, ValueError) as error:
        print("ustawienia: brak (%s)" % error)
        config = dict(DEFAULTS)
    if len(sys.argv) > 2:
        config["wiim_ip"] = sys.argv[2]
    devices = read_input_devices()
    print("urzadzenia wejsciowe:")
    for device in devices:
        print("  %-18s %s" % (device["path"], device["name"]))
    by_name = dict((d["name"], d) for d in devices)
    source, target = by_name.get(config["input_device"]), by_name.get(config["output_device"])
    print("pilot: %s, wyjscie: %s" % ("jest" if source else "BRAK", "jest" if target else "BRAK"))
    if source and target:
        for kind in ("EV", "KEY", "REL", "ABS"):
            print("  %-3s pilot   %s" % (kind, " ".join(source["caps"].get(kind, ["-"]))))
            print("  %-3s wyjscie %s" % (kind, " ".join(target["caps"].get(kind, ["-"]))))
        print("  kody, ktorych wyjscie nie przepusci: %s" % (missing_keys(source, target) or "zadne"))
    print("wyjscie dzwieku: %s" % json.dumps(luna(
        "luna://com.webos.settingsservice/getSystemSettings",
        {"category": "sound", "keys": ["soundOutput"]})))
    print("stan TV: %s" % PowerWatch.read_state())
    client = WiimClient()
    client.set_host(config["wiim_ip"])
    try:
        print("WiiM: %s" % client.status())
    except WiimError as error:
        print("WiiM: %s" % error)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--probe":
        probe()
    elif len(sys.argv) > 1 and sys.argv[1] == "--find":
        print(json.dumps(find_wiim(ssdp_hosts())))
    elif len(sys.argv) > 2 and sys.argv[1] == "--for":
        App(float(sys.argv[2])).run()
    else:
        App().run()


if __name__ == "__main__":
    main()

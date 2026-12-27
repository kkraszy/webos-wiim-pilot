"""Kazdy tekst widoczny dla uzytkownika ma angielski odpowiednik."""
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "daemon"))
import wiim_pilot as wp


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


class TranslationTest(unittest.TestCase):
    def test_panel(self):
        strings = r"'((?:[^'\\]|\\.)*)'"
        pairs = dict(re.findall(strings + r":\s*" + strings, read("app/i18n.js")))
        js, html = read("app/app.js"), read("app/index.html")
        used = set(re.findall(r"\bt\(" + strings, js)) | set(re.findall(r"data-t>([^<]+)<", html))
        tables = js[js.index("var SOURCES"):js.index("var PLAIN")]
        used |= set(s for s in re.findall(strings, tables) if re.search(r"[A-Za-z]{2}|[+−]$", s)
                    and not re.match(r"^(#.*|[a-z_-]+)$", s))
        used |= {"Nie zmieniaj", "Mniej", "Więcej"}
        self.assertGreater(len(used), 90)
        self.assertEqual(sorted(used - set(pairs) - {"HDMI"}), [])
        self.assertEqual(sorted(set(pairs) - used - {"HDMI", "Pilot"}), [], "nieuzywane")
        for polish, english in pairs.items():
            self.assertEqual(sorted(re.findall(r"\{\d\}", polish)), sorted(re.findall(r"\{\d\}", english)))
        # Polskie litery poza t() oznaczaja tekst, ktory ominal tlumaczenie.
        rest = js[js.index("var PLAIN"):]
        for text in re.findall(r"(?<!t\()" + strings, rest):
            if re.search("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", text):
                self.assertIn(text, ("Więcej",))

    def test_daemon(self):
        source = read("daemon/wiim_pilot.py")
        used = set(re.findall(r'\btr\("([^"]+)"', source)) | {"Głośność: %s"} | {"optyczne"}
        self.assertEqual(used, set(wp.EN))
        for polish, english in wp.EN.items():
            self.assertEqual(polish.count("%s"), english.count("%s"))

    def test_switch(self):
        self.addCleanup(wp.set_lang, {"lang": "pl"})
        for raw in ({"lang": "en"}, {"lang": "de"}, {}, None):
            wp.set_lang(raw)
            self.assertEqual(wp.tr("Dźwięk wyciszony"), "Sound muted")
        self.assertEqual(wp.tr("Źródło dźwięku: %s", wp.tr("optyczne")), "Sound source: optical")
        wp.set_lang({"lang": "pl"})
        self.assertEqual(wp.tr("Dźwięk wyciszony"), "Dźwięk wyciszony")


if __name__ == "__main__":
    unittest.main()

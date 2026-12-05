"""timer_parser.parse — Vorlagen (data/timer/de_saetze.jsonl) plus die
Bruchstellen, die erst die eingesprochenen Sätze vom 2026-10-10 gezeigt haben
(Messung: tools/timer_parser_test.py). Die Transkripte unten sind wörtlich
aus diesen Aufnahmen (Qwen bzw. Speaches/medium)."""

import json
import os
import unittest

from voice_assistant.services.timer_parser import (
    ABFRAGEN, ALLE, KLINGELN, LOESCHEN, NOCH, STELLEN, VERLAENGERN, parse, schluessel,
    timer_hinweis,
)

_VORLAGEN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "data", "timer", "de_saetze.jsonl")


class VorlagenTest(unittest.TestCase):
    def test_alle_vorlagen(self):
        with open(_VORLAGEN, encoding="utf-8") as f:
            for zeile in f:
                v = json.loads(zeile)
                e, b = v["erwartet"], parse(v["satz"])
                if e["aktion"] is None:
                    self.assertIsNone(b, v["satz"])
                    continue
                self.assertIsNotNone(b, v["satz"])
                self.assertEqual((b.aktion, schluessel(b.name), b.dauer_s, b.klingeln),
                                 (e["aktion"], schluessel(e["name"]), e["dauer_s"], e["klingeln"]),
                                 v["satz"])


class TranskriptTest(unittest.TestCase):
    def _gleich(self, text, aktion, name=None, dauer=None, klingeln=None):
        b = parse(text)
        self.assertIsNotNone(b, text)
        self.assertEqual((b.aktion, schluessel(b.name), b.dauer_s, b.klingeln),
                         (aktion, schluessel(name), dauer, klingeln), text)

    def test_anrede_verschmilzt_wird_kein_name(self):
        self._gleich("Das Duschstellentimer auf dreißig Sekunden.", STELLEN, None, 30)
        self._gleich("Gastrostellen Timer auf fünfundvierzig Minuten.", STELLEN, None, 2700)
        self._gleich("Gastrostimer auf fünf Minuten.", STELLEN, None, 300)
        self._gleich("Gasthausstelle, aber im Timer auch sieben Minuten.", STELLEN, None, 420)

    def test_namen(self):
        self._gleich("Gastrost stellt einen Nudeltimer auf acht Minuten.", STELLEN, "nudel", 480)
        self._gleich("Gaston, Timer für Nudeln auf acht Minuten.", STELLEN, "nudel", 480)
        self._gleich("Gaston Eier Timer sechs Minuten.", STELLEN, "ei", 360)
        self._gleich("Gaston, alle Timer löschen.", LOESCHEN, ALLE)

    def test_zeitangaben_qwen_und_medium(self):
        self._gleich("Gastau Timer vierte Stunde.", STELLEN, None, 900)
        self._gleich("Gasthaus stellt einen Timer für drei Viertelstunde.", STELLEN, None, 2700)
        self._gleich("Gaston stellt Timer auf eineinhalb Stunden.", STELLEN, None, 5400)
        self._gleich("Gaston stellt den Timer auf 1,5 Stunden.", STELLEN, None, 5400)
        self._gleich("Gaston Timer, 3 Minuten 20 Sekunden.", STELLEN, None, 200)
        self._gleich("Gaston, Timer zwei Minuten dreißig.", STELLEN, None, 150)

    def test_klingen_statt_klingeln(self):
        self._gleich("Gaston, der Timer soll zehn Mal klingen.", KLINGELN, None, None, 10)
        self._gleich("Gaston, stelle den Timer auf fünf Minuten und lass ihn zehnmal klingen.",
                     STELLEN, None, 300, 10)

    def test_zahl_vor_klingeln_ist_anzahl_keine_sekunde(self):
        # Live 2026-10-10 16:37 (Qwen): wurde 61 s ohne Klingelanzahl
        self._gleich("Gaston, stell den Timer mit einer Minute und einem Klingen.",
                     STELLEN, None, 60, 1)
        self._gleich("Gaston, Timer fünf Minuten mit drei Klingeln.", STELLEN, None, 300, 3)
        self._gleich("Gaston, der Timer soll nur ein Klingeln haben.", KLINGELN, None, None, 1)
        # die nackte Zahl hinter der Einheit bleibt Sekunden
        self._gleich("Gaston, Timer zwei Minuten dreißig und lass ihn zehnmal klingeln.",
                     STELLEN, None, 150, 10)

    def test_aktionen(self):
        self._gleich("Gaston, verlängert den Timer um zwei Minuten.", VERLAENGERN, None, 120)
        self._gleich("Gaston, Nudeltimer noch drei Minuten.", NOCH, "nudel", 180)
        self._gleich("Gastor, welche Timer laufen?", ABFRAGEN)

    def test_nicht_eindeutig_geht_an_den_brain(self):
        for t in ("Gaston, Timer für die Stunde.",              # Viertelstunde verhört
                  "Gaste aufstellen, timer für 3-5 Stunden.",    # medium
                  "Gastraumstellentimer für drei für eine Stunde.",  # Dreiviertelstunde verstümmelt
                  "Gastrostellen Timer auf acht Uhr.",           # Uhrzeit
                  "Gastrop stellt einen Timer.",                 # keine Dauer
                  "Gaston, kannst du eigentlich auch ein Timer stellen?",
                  "Gaston, erinnere mich in fünf Minuten an die Wäsche.",
                  "Gaston, in zehn Minuten ist Küchenlicht aus.",
                  "Gaston, der Timer gestern hat nicht geklingelt.",
                  "Gaston Thalma zwei Minuten dreißig."):        # "Timer" verhört
            self.assertIsNone(parse(t), t)


class LiveTest(unittest.TestCase):
    """Wörtlich aus dem Journal, 2026-12-04 (Petras Nudel-Nachmittag)."""

    def _gleich(self, text, aktion, name=None, dauer=None):
        b = parse(text)
        self.assertIsNotNone(b, text)
        self.assertEqual((b.aktion, schluessel(b.name), b.dauer_s),
                         (aktion, schluessel(name), dauer), text)

    def test_fragezeichen_hinter_der_anrede_zaehlt_nicht(self):
        # 16:12 ging das an den Brain, der den Timer nur behauptete
        self._gleich("Gaston? Ja. Setz noch mal einen Timer mit zehn Minuten.",
                     STELLEN, None, 600)
        # im Satz mit "Timer" bleibt es eine Frage
        self.assertIsNone(parse("Gaston, Timer zehn Minuten?"))
        self.assertIsNone(parse("Kannst du einen Timer stellen? Zehn Minuten."))

    def test_noch_mal_heisst_neu_stellen(self):
        self._gleich("Gaston, setze noch mal einen Timer mit zehn Minuten.", STELLEN, None, 600)
        self._gleich("Setz noch mal einen Timer mit zehn Minuten.", STELLEN, None, 600)
        self._gleich("Gaston, nochmal einen Timer mit zehn Minuten.", STELLEN, None, 600)
        self._gleich("Gaston, der Timer noch zehn Minuten.", NOCH, None, 600)

    def test_noch_einen_timer_ohne_namen_geht_an_den_brain(self):
        # stellen würde einen laufenden Timer ohne Namen ersetzen
        self.assertIsNone(parse("Gaston, setz noch einen Timer mit fünf Minuten."))
        self._gleich("Gaston, stell noch einen Timer Kartoffel mit drei Minuten.",
                     NOCH, "kartoffel", 180)

    def test_lange_erzaehlung_ist_kein_befehl(self):
        self.assertIsNone(parse(
            "Gaston? Du musst den Timer glaube ich nochmal etwas korrigieren, weil sich "
            "Sendungen immer verschieben sollten, die auf jeden Fall 10 Minuten danach "
            "auch noch aufnehmen."))



class ZweiterTimerTest(unittest.TestCase):
    def test_zwei_timer_in_einem_satz_geht_an_den_brain(self):
        # vorher: ein Nudel-Timer mit 13 Minuten (beide Dauern addiert)
        self.assertIsNone(parse("Gaston, ein Timer für die Nudeln mit acht Minuten "
                                "und einer für die Soße mit fünf Minuten."))

    def test_und_eine_halbe_bleibt_eine_dauer(self):
        b = parse("Gaston, stell einen Timer auf eine Stunde und eine halbe Minute.")
        self.assertIsNotNone(b)
        self.assertEqual(b.dauer_s, 3630)


class TimerHinweisTest(unittest.TestCase):
    """Wann der Brain den Küchentimer-Hinweis bekommt (locale.timer_hinweis)."""

    def test_springt_an(self):
        for t in ("Gaston, kannst du mir einen Timer auf zehn Minuten stellen?",
                  "Gaston, die Pizza muss zwölf Minuten in den Ofen, sag mir dann Bescheid.",
                  "Gaston, stell mir bitte die Uhr auf neun Minuten.",
                  "Mit neun Minuten.",
                  "Gaston, was ist mit dem Timer?"):
            self.assertTrue(timer_hinweis(t), t)

    def test_springt_nicht_an(self):
        for t in ("Gaston, wie spät ist es?",
                  "Gaston, weck mich um 7 Uhr.",
                  "Gaston, mach das Licht an.",
                  "Gaston, wie lange dauert die Fahrt nach Nürnberg?"):
            self.assertFalse(timer_hinweis(t), t)

if __name__ == "__main__":
    unittest.main()

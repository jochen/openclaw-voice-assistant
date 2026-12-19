"""musik_parser.parse — Vorlagen (data/musik/de_saetze.jsonl) plus echte
Transkripte, wörtlich aus dem OpenClaw-Verlauf (Messung:
tools/musik_parser_test.py)."""

import json
import os
import unittest

from voice_assistant.services.musik_parser import (
    DISLIKE, LIKE, NEXT, PAUSE, RESUME, STOP, parse,
)

_VORLAGEN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "data", "musik", "de_saetze.jsonl")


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
                self.assertEqual((b.aktion, (b.raum or "").lower()),
                                 (e["aktion"], (e["raum"] or "").lower()), v["satz"])


class TranskriptTest(unittest.TestCase):
    def test_echte_befehle(self):
        for text, aktion, raum in (
            ("Kastor, stopp die Musik bitte in der Küche.", STOP, "Küche"),
            ("Was da stoppt die Musik?", STOP, None),     # Anrede als "Was da" verhört
            ("Stop, bitte die Musik.", STOP, None),
            ("Gaston, spielt die Musik weiter.", RESUME, None),
            ("Nächster. Nächstes Lied.", NEXT, None),
            # 2026-12-19 nachgezogen: zusammengeschrieben, „fort“, Genitiv
            ("Gaston, Musikstop.", STOP, None),
            ("Musikpause.", PAUSE, None),
            ("Gaston, setz die Musik fort.", RESUME, None),
            ("Überspringen des Lieds.", NEXT, None),
            ("Das Lied gefällt mir.", LIKE, None),
            ("Volltreffer. Das Lied gefällt mir. Das müssen wir uns merken.", LIKE, None),
            ("Das Lied gefällt mir nicht.", DISLIKE, None),
        ):
            b = parse(text)
            self.assertIsNotNone(b, text)
            self.assertEqual((b.aktion, b.raum), (aktion, raum), text)

    def test_echte_gegenbeispiele(self):
        for text in (
            "Stopp alle Rollos!",
            "Stop. Nächstes Licht.",
            "Das nächste Licht bitte.",        # Lied verhört: verpassen, nie schalten
            "Du tust doch sowieso, wenn du die Musik nicht ausmachst. Okay.",
            "Kannst du bitte die Musik in der Küche weiterspielen?",
            "Gastor, spielt mal Musik im ganzen Wohnzimmer.",
            "Gaston, spiel nach dem Lied bitte die gleichen die die Lieder von der gleichen CD ab.",
            "Okay. Machen wir weiter. Gross. Stopp.",
            "Gaston, konntest du das Lied schon herunterladen?",
            "Gaston, Musikprobe.",             # nur die festen Zusammensetzungen
            "Mach bitte etwas lauter.",
            "Das gefällt mir.",                # ohne Anker: kann der Fernseher sein
            "Gefällt dir das Lied?",
            "Das Lied gefällt mir nicht, nächstes Lied.",   # zwei Aktionen → Brain
            "Das Lied gefällt mir nicht so, kein schönes Lied.",
            "Das Lied müssen wir uns für später zum Austauschen merken.",        # ohne Anker
        ):
            self.assertIsNone(parse(text), text)

    def test_pause_allein(self):
        self.assertEqual(parse("Kastor, Pause.").aktion, PAUSE)
        self.assertIsNone(parse("Wir machen jetzt mal eine Pause."))


if __name__ == "__main__":
    unittest.main()

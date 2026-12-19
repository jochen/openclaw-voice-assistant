"""Kommando-Deckel: weiter, solange noch laut gesprochen wird (2026-12-13)."""

import unittest

from voice_assistant.assistant import _DECKEL_NOCH_LAUT_SEC, _deckel_verlaengern


_DIKTAT = (6.5, 8.1)          # laute Sprache, Aufnahme (2026-12-13 15:22)


class DeckelVerlaengernTest(unittest.TestCase):
    def test_spricht_noch(self):
        self.assertTrue(_deckel_verlaengern("kommando", False, 0, 0.04, *_DIKTAT))

    def test_grenze(self):
        self.assertTrue(_deckel_verlaengern("kommando", False, 0, _DECKEL_NOCH_LAUT_SEC, *_DIKTAT))
        self.assertFalse(_deckel_verlaengern("kommando", False, 0,
                                             _DECKEL_NOCH_LAUT_SEC + 0.04, *_DIKTAT))

    def test_nur_einmal(self):
        self.assertFalse(_deckel_verlaengern("kommando", True, 0, 0.0, *_DIKTAT))

    def test_dialog_unberuehrt(self):
        self.assertFalse(_deckel_verlaengern("dialog", False, 0, 0.0, *_DIKTAT))

    def test_bargein_nie(self):
        self.assertFalse(_deckel_verlaengern("kommando", False, 1, 0.0, *_DIKTAT))

    def test_kurzer_befehl_dann_geraeusch(self):
        # 2026-12-19 17:39: laut 0,84 s von 8, Geräusch am Deckel
        self.assertFalse(_deckel_verlaengern("kommando", False, 0, 0.04, 0.84, 8.1))

    def test_gespraech_unter_der_haelfte(self):
        # 2026-12-19 15:49, Fehltrigger am Tisch: ~0,4
        self.assertFalse(_deckel_verlaengern("kommando", False, 0, 0.04, 3.36, 8.4))


if __name__ == "__main__":
    unittest.main()

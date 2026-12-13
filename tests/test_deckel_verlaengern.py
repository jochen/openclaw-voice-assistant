"""Kommando-Deckel: weiter, solange noch laut gesprochen wird (2026-12-13)."""

import unittest

from voice_assistant.assistant import _DECKEL_NOCH_LAUT_SEC, _deckel_verlaengern


class DeckelVerlaengernTest(unittest.TestCase):
    def test_spricht_noch(self):
        self.assertTrue(_deckel_verlaengern("kommando", False, 0, 0.04))

    def test_grenze(self):
        self.assertTrue(_deckel_verlaengern("kommando", False, 0, _DECKEL_NOCH_LAUT_SEC))
        self.assertFalse(_deckel_verlaengern("kommando", False, 0, _DECKEL_NOCH_LAUT_SEC + 0.04))

    def test_nur_einmal(self):
        self.assertFalse(_deckel_verlaengern("kommando", True, 0, 0.0))

    def test_dialog_unberuehrt(self):
        self.assertFalse(_deckel_verlaengern("dialog", False, 0, 0.0))

    def test_bargein_nie(self):
        self.assertFalse(_deckel_verlaengern("kommando", False, 1, 0.0))


if __name__ == "__main__":
    unittest.main()

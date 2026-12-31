"""Filter der STT-Trainingssaetze (tools/tor_stt_varianten.py), ohne Netz/TTS."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import tor_stt_varianten as tsv  # noqa: E402

DIGEST = {"fernsehelektronik": {"namen": ["Fernsehelektronik"]},
          "fernseher": {"namen": ["Fernseher", "TV"]}}


def zeile(satz, ziel="fernsehelektronik", herkunft="synth:befehl"):
    return {"satz": satz, "schalten": True, "ziel": ziel, "aktion": "ein",
            "wert": None, "herkunft": herkunft}


class NameTest(unittest.TestCase):
    def test_getrennt_ist_derselbe_name(self):
        self.assertEqual(tsv.name_aehnlichkeit("Fernsehelektronik", "Schalte die Fernseh elektronik ein"), 1.0)
        self.assertEqual(tsv.name_aehnlichkeit("Fernsehelektronik", "die FernsehElektronik"), 1.0)

    def test_verhoert_reicht_noch(self):
        self.assertGreaterEqual(tsv.name_aehnlichkeit("Wohnzimmerrollo", "das Wohnzimmerrolle auf"), tsv.NAME_MIN)

    def test_fehlender_name_traegt_nicht(self):
        self.assertFalse(tsv.traegt_label(zeile("x"), "Schalte die Elektronik ein", DIGEST))
        self.assertFalse(tsv.traegt_label(zeile("x"), "Schalte den Fernseher ein", DIGEST))

    def test_ohne_ziel_traegt_immer(self):
        self.assertTrue(tsv.traegt_label(zeile("x", ziel=None), "irgendwas", DIGEST))


class VariantenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False).name
        os.remove(self.tmp)

    def tearDown(self):
        if os.path.exists(self.tmp):
            os.remove(self.tmp)

    def lauf(self, antworten, zeilen):
        gesprochen = []
        def erkennen(wav):
            gesprochen.append(wav)
            return antworten[wav.decode()]
        neu, z = tsv.varianten(zeilen, DIGEST, erkennen, tsv.Cache(self.tmp),
                               sprechen=lambda s, st: s.encode(), melden=lambda *_: None)
        return neu, z, gesprochen

    def test_nur_neue_und_tragende(self):
        zeilen = [zeile("Schalte die Fernsehelektronik ein."),
                  zeile("Mach die Fernsehelektronik aus."),
                  zeile("Fernsehelektronik an!"),
                  zeile("Mach das Licht an.", ziel=None, herkunft="massive:x")]
        antw = {"Schalte die Fernsehelektronik ein.": "Schalte die Fernseh elektronik ein.",
                "Mach die Fernsehelektronik aus.": "Mach die Fernsehelektronik aus",   # nur Satzzeichen
                "Fernsehelektronik an!": "Fernseher an."}                             # Label kippt
        neu, z, gesprochen = self.lauf(antw, zeilen)
        self.assertEqual([n["satz"] for n in neu], ["Schalte die Fernseh elektronik ein.", "Fernseher an."])
        self.assertTrue(neu[0]["herkunft"].startswith("stt:synth:befehl:"))
        self.assertEqual(neu[0]["ziel"], "fernsehelektronik")
        # Name zerstoert -> Ziel offen, nicht verworfen und nicht das alte Ziel
        self.assertIsNone(neu[1]["ziel"])
        self.assertTrue(neu[1]["schalten"])
        self.assertTrue(neu[1]["herkunft"].startswith("stt:synth:befehl_name_weg:"))
        self.assertEqual((z["gleich"], z["ohne_label"], z["neu"]), (1, 1, 1))
        self.assertEqual(len(gesprochen), 3)         # MASSIVE nicht gesprochen

    def test_cache_spart_den_zweiten_lauf(self):
        zeilen = [zeile("Schalte die Fernsehelektronik ein.")]
        antw = {"Schalte die Fernsehelektronik ein.": "Schalte die FernsehElektronik ein."}
        self.lauf(antw, zeilen)
        neu, z, gesprochen = self.lauf(antw, zeilen)
        self.assertEqual(gesprochen, [])
        self.assertEqual((z["aus_cache"], z["neu"]), (1, 1))

    def test_fehler_kippt_den_lauf_nicht(self):
        def erkennen(wav):
            raise OSError("weg")
        neu, z = tsv.varianten([zeile("a Fernsehelektronik")] * 3, DIGEST, erkennen, tsv.Cache(self.tmp),
                               sprechen=lambda s, st: b"", melden=lambda *_: None)
        self.assertEqual((neu, z["fehler"]), ([], 3))

    def test_stimme_fest_je_satz(self):
        self.assertEqual(tsv.stimme_fuer("abc"), tsv.stimme_fuer("abc"))


if __name__ == "__main__":
    unittest.main()

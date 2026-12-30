"""Prüfung nach dem Trigger (Schatten): Fläche, Text-Regel, Log, nie ein Abbruch."""

import json
import os
import tempfile
import time
import unittest

import numpy as np

from voice_assistant.anrede import anrede_im_text
from voice_assistant.wake_pruefung import (
    ANFANG_MAX_STELLEN, AUSFALL, DURCH, FRIST, VERWORFEN, WARTEN,
    Urteil, WakePruefung, anfang_aus_manifest, anfang_fuer_bundle, anfang_mass,
    entscheid, flaeche,
)


class _Stt:
    def __init__(self, text=None, fehler=None, sprache=None, anfang=None):
        self.text, self.fehler, self.aufrufe = text, fehler, 0
        self.sprache = sprache
        self.anfang = anfang or {}   # Präfix -> log P
        self.praefixe = []

    def anfang_logprob(self, wav, praefix, anfang):
        self.praefixe.append(praefix)
        if "fehler" in self.anfang:
            raise self.anfang["fehler"]
        return self.anfang.get(praefix, -20.0)

    def _anfrage(self, wav, kontext):
        self.aufrufe += 1
        if self.fehler:
            raise self.fehler
        return self.text


def _lauf(stt, scores, grenze=2.7, anfang="", schranke=False, urteil_ablegen=None,
          bundle="gaston", flaeche_durch=0.0):
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "p.jsonl")
        p = WakePruefung(stt, log, grenze, anfang=anfang, anfang_grenze=-4.0, schranke=schranke,
                         flaeche_durch=flaeche_durch)
        u = p.start({"audio": "x_gaston_wake.wav", "bundle": bundle, "hits": 3, "peak": 0.9,
                 "threshold": 0.35, "scores": scores}, [np.zeros(1280, np.int16)])
        if urteil_ablegen is not None:
            urteil_ablegen.append(u)
        for _ in range(100):
            if os.path.exists(log):
                break
            time.sleep(0.02)
        return json.loads(open(log).read().splitlines()[0])


class FlaecheTest(unittest.TestCase):
    def test_nur_ueber_schwelle(self):
        self.assertEqual(flaeche([0.1, 0.35, 0.5, 0.9], 0.35), 1.4)


class WortImWakeClipTest(unittest.TestCase):
    def test_wort_am_ende_zaehlt_nur_mit_ganzem_text(self):
        text = "und dann haben wir noch gesagt Gaston"
        self.assertFalse(anrede_im_text(text, "gaston"))
        self.assertTrue(anrede_im_text(text, "gaston", woerter=None))


class SchattenTest(unittest.TestCase):
    def test_hohe_flaeche_geht_durch(self):
        z = _lauf(_Stt("Ich habe keine Ahnung."), [0.98] * 6)
        self.assertTrue(z["flaeche_ok"])
        self.assertFalse(z["haette_verworfen"])

    def test_niedrige_flaeche_ohne_wort_haette_verworfen(self):
        z = _lauf(_Stt("Ich habe keine Ahnung."), [0.9, 0.8])
        self.assertTrue(z["haette_verworfen"])
        self.assertEqual(z["text"], "Ich habe keine Ahnung.")
        self.assertEqual(z["status"], "schatten")

    def test_niedrige_flaeche_mit_wort_geht_durch(self):
        z = _lauf(_Stt("Gaston."), [0.9, 0.8])
        self.assertFalse(z["haette_verworfen"])

    def test_stt_fehler_wird_zeile_ohne_urteil(self):
        z = _lauf(_Stt(fehler=TimeoutError("weg")), [0.9, 0.8])
        self.assertIn("weg", z["fehler"])
        self.assertNotIn("haette_verworfen", z)

    def test_ohne_stt_nur_flaeche(self):
        z = _lauf(None, [0.9, 0.8])
        self.assertEqual(z["fehler"], "keine STT")
        self.assertFalse(z["flaeche_ok"])


class AnfangTest(unittest.TestCase):
    def test_bestes_maximum_ueber_wortgrenzen(self):
        stt = _Stt(anfang={"": -9.0, "spiel ein bisschen": -0.5})
        self.assertEqual(anfang_mass(stt, b"", "spiel ein bisschen Gastor.", "Gast"), (-0.5, 3))
        self.assertEqual(stt.praefixe, ["", "spiel", "spiel ein", "spiel ein bisschen",
                                        "spiel ein bisschen Gastor."])

    def test_leerer_text_eine_stelle(self):
        self.assertEqual(anfang_mass(_Stt(anfang={"": -1.0}), b"", "", "Gast"), (-1.0, 0))

    def test_stellen_begrenzt(self):
        stt = _Stt()
        anfang_mass(stt, b"", " ".join(["wort"] * 40), "Gast")
        self.assertEqual(len(stt.praefixe), ANFANG_MAX_STELLEN)

    def test_ganz_toll_geht_durch_alte_regel_nicht(self):
        z = _lauf(_Stt("Ganz toll. Also.", sprache="German", anfang={"": -2.45}),
                  [0.9, 0.8], anfang="Gast")
        self.assertTrue(z["haette_verworfen"])
        self.assertFalse(z["haette_verworfen_anfang"])
        self.assertEqual((z["anfang"], z["anfang_lp"], z["anfang_nach"]), ("Gast", -2.45, 0))

    def test_unter_grenze_haette_verworfen(self):
        z = _lauf(_Stt("Oh.", sprache="German"), [0.98] * 6, anfang="Gast")
        self.assertFalse(z["haette_verworfen"])
        self.assertTrue(z["haette_verworfen_anfang"])

    def test_aus_ohne_anfang_oder_sprache(self):
        for stt, anfang in ((_Stt("Oh.", sprache="German"), ""), (_Stt("Oh."), "Gast")):
            z = _lauf(stt, [0.9, 0.8], anfang=anfang)
            self.assertNotIn("anfang_lp", z)
            self.assertEqual(stt.praefixe, [])

    def test_fehler_laesst_altes_urteil_stehen(self):
        z = _lauf(_Stt("Oh.", sprache="German", anfang={"fehler": TimeoutError("weg")}),
                  [0.9, 0.8], anfang="Gast")
        self.assertIn("weg", z["anfang_fehler"])
        self.assertTrue(z["haette_verworfen"])
        self.assertNotIn("fehler", z)


class SchrankeTest(unittest.TestCase):
    """Nur das Anfangs-Maß entscheidet; Ausfall und Frist lassen durch."""

    def _urteil(self, stt, scores=(0.98,) * 6):
        ab = []
        z = _lauf(stt, list(scores), anfang="Gast", schranke=True, urteil_ablegen=ab)
        self.assertTrue(ab[0].fertig.wait(2))
        return z, ab[0]

    def test_unter_grenze_verworfen_trotz_hoher_flaeche(self):
        z, u = self._urteil(_Stt("Oh.", sprache="German"))
        self.assertEqual(z["status"], "schranke")
        self.assertEqual(entscheid(u, False), VERWORFEN)

    def test_ueber_grenze_durch_trotz_alter_regel(self):
        z, u = self._urteil(_Stt("Ganz toll.", sprache="German", anfang={"": -2.0}), (0.9, 0.8))
        self.assertTrue(z["haette_verworfen"])
        self.assertEqual(entscheid(u, False), DURCH)

    def test_ausfall_laesst_durch(self):
        _, u = self._urteil(_Stt(fehler=TimeoutError("weg"), sprache="German"))
        self.assertEqual(entscheid(u, False), AUSFALL)
        _, u = self._urteil(_Stt("Oh.", sprache="German", anfang={"fehler": TimeoutError("weg")}))
        self.assertEqual(entscheid(u, False), AUSFALL)

    def test_warten_bis_frist(self):
        u = Urteil({})
        self.assertEqual(entscheid(u, False), WARTEN)
        self.assertEqual(entscheid(u, True), FRIST)

    def test_schranke_ohne_anfang_ist_aus(self):
        p = WakePruefung(None, os.devnull, 2.7, anfang="", schranke=True)
        self.assertFalse(p.schranke)


class FlaecheRettetTest(unittest.TestCase):
    """30.12. 14:49: „Kastor spielt.“, Fläche 8,9 — echter Ruf, knapp verworfen."""

    def _urteil(self, scores, flaeche_durch=8.5):
        ab = []
        z = _lauf(_Stt("Kastor spielt.", sprache="German"), list(scores), anfang="Gast",
                  schranke=True, urteil_ablegen=ab, flaeche_durch=flaeche_durch)
        self.assertTrue(ab[0].fertig.wait(2))
        return z, ab[0]

    def test_hohe_flaeche_rettet(self):
        z, u = self._urteil((0.99,) * 9)         # Fläche 8,91
        self.assertTrue(z["haette_verworfen_anfang"])    # das Maß bleibt im Log
        self.assertTrue(z["flaeche_rettet"])
        self.assertEqual(entscheid(u, False), DURCH)

    def test_mittlere_flaeche_bleibt_verworfen(self):
        z, u = self._urteil((0.98,) * 8)         # Fläche 7,84
        self.assertNotIn("flaeche_rettet", z)
        self.assertEqual(entscheid(u, False), VERWORFEN)

    def test_aus_ist_default(self):
        _, u = self._urteil((0.99,) * 9, flaeche_durch=0.0)
        self.assertEqual(entscheid(u, False), VERWORFEN)


class AnfangAutoTest(unittest.TestCase):
    """anfang: auto — der Anfang je Wakewort aus dem Manifest (seit 2026-12-09)."""

    def test_aus_dem_namen(self):
        self.assertEqual(anfang_aus_manifest({"display": "Gaston"}), "Gast")
        self.assertEqual(anfang_aus_manifest({"display": "Mister Handy"}), "Mist")
        self.assertEqual(anfang_aus_manifest({"name": "hey_jarvis"}), "Jarv")
        self.assertEqual(anfang_aus_manifest({"display": "Öl"}), "Öl")

    def test_manifest_gewinnt(self):
        m = {"display": "Mister Handy", "text_erkennung": {"anfang": "Hand"}}
        self.assertEqual(anfang_aus_manifest(m), "Hand")

    def test_nichts_abzuleiten(self):
        self.assertEqual(anfang_aus_manifest({}), "")
        self.assertEqual(anfang_aus_manifest({"display": "123"}), "")

    def test_bundle_ohne_manifest_kein_anfang(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "misterhandy"))
            with open(os.path.join(d, "misterhandy", "manifest.yaml"), "w") as f:
                f.write('name: misterhandy\ndisplay: "Mister Handy"\n')
            self.assertEqual(anfang_fuer_bundle("misterhandy", d), "Mist")
            self.assertEqual(anfang_fuer_bundle("hey_jarvis", d), "")
            self.assertEqual(anfang_fuer_bundle(None, d), "")

    def test_echtes_gaston_bundle(self):
        self.assertEqual(anfang_fuer_bundle("gaston"), "Gast")

    def test_auto_nimmt_anfang_des_bundles(self):
        stt = _Stt("Oh.", sprache="German", anfang={"": -1.0})
        ab = []
        z = _lauf(stt, [0.9], anfang="auto", schranke=True, urteil_ablegen=ab)
        self.assertTrue(ab[0].fertig.wait(2))
        self.assertEqual(z["anfang"], "Gast")
        self.assertEqual(entscheid(ab[0], False), DURCH)

    def test_auto_ohne_anfang_laesst_durch_ohne_frage(self):
        stt = _Stt("Oh.", sprache="German", anfang={"": -30.0})
        ab = []
        z = _lauf(stt, [0.9], anfang="auto", schranke=True, urteil_ablegen=ab,
                  bundle="hey_jarvis")
        self.assertTrue(ab[0].fertig.wait(2))
        self.assertEqual(z["anfang"], "")
        self.assertEqual(stt.praefixe, [])
        self.assertEqual(entscheid(ab[0], False), DURCH)


class FristProfilTest(unittest.TestCase):
    """wake_pruefung.frist_s je Profil (Fablab 3 s seit 2026-12-19)."""

    def test_default_und_profil(self):
        from voice_assistant.config import _parse_profile
        self.assertEqual(_parse_profile("x", {"mode": "local"}).wake_pruefung.frist_s, 2.0)
        p = _parse_profile("x", {"mode": "local", "wake_pruefung": {"frist_s": 3}})
        self.assertEqual(p.wake_pruefung.frist_s, 3.0)


if __name__ == "__main__":
    unittest.main()

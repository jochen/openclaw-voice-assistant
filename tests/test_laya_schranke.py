"""Schranke je Ziel im Laya-Nachtraining (tools/laya_nachtraining.py)."""

import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from tools import laya_nachtraining
from tools.laya_nachtraining import Lauf, bester, falsch_je_ziel, ziele_schlechter
from tools.laya_schaden import laden, punkte, schaden, unbekannte_ziele


def _z(soll, laya, klasse):
    return {"satz": "x", "soll": soll, "laya": laya, "laya_klasse": klasse}


class FalschJeZielTest(unittest.TestCase):
    def test_gemeintes_ziel_zaehlt(self):
        zeilen = [_z("fernsehelektronik/ein", "fernseher/ein", "FALSCH"),
                  _z("fernsehelektronik/ein", "fernsehelektronik/ein", "richtig")]
        self.assertEqual(falsch_je_ziel(zeilen), {"fernsehelektronik": 1})

    def test_ohne_ziel_im_label_zaehlt_das_ausgefuehrte(self):
        zeilen = [_z("nichts schalten", "fernseher/aus", "FALSCH"),
                  _z("schalten, Ziel offen", "alle_rollos/auf", "FALSCH")]
        self.assertEqual(falsch_je_ziel(zeilen), {"fernseher": 1, "alle_rollos": 1})

    def test_verpasst_ist_kein_falsch(self):
        self.assertEqual(falsch_je_ziel([_z("tischlicht/ein", "Brain", "verpasst")]), {})


class SchrankeTest(unittest.TestCase):
    def _m(self, falsch, richtig, je_ziel):
        return {"richtig": richtig, "verpasst": 0, "FALSCH": falsch, "Ausfall": 0,
                "falsch_je_ziel": je_ziel}

    def test_rueckschritt_bei_einem_ziel_trotz_gleicher_summe(self):
        # Der Fall v13b: insgesamt nicht schlechter, aber ein Ziel kippt.
        alt = self._m(2, 300, {"tuerrollo": 2})
        neu = self._m(2, 301, {"fernsehelektronik": 2})
        self.assertEqual(ziele_schlechter(alt, neu), [("fernsehelektronik", 0, 2)])

    def test_eins_mehr_ist_streuung(self):
        # v10a gegen v13b am 2026-12-31: 8 Ziele mit je 1 Unterschied.
        alt = self._m(18, 412, {"fernsehelektronik": 7, "alle_rollos": 1})
        neu = self._m(18, 408, {"fernsehelektronik": 8, "christbaum": 1})
        self.assertEqual(ziele_schlechter(alt, neu), [])

    def test_besser_oder_gleich_ist_kein_rueckschritt(self):
        alt = self._m(3, 300, {"tuerrollo": 2, "abendlicht": 1})
        neu = self._m(1, 300, {"tuerrollo": 1})
        self.assertEqual(ziele_schlechter(alt, neu), [])

    def test_alte_messung_ohne_je_ziel(self):
        # Messungen von vor 2026-12-31 tragen das Feld nicht: dann zaehlt jedes FALSCH.
        alt = {"richtig": 300, "verpasst": 0, "FALSCH": 1, "Ausfall": 0}
        neu = self._m(2, 300, {"x": 2})
        self.assertEqual(ziele_schlechter(alt, neu), [("x", 0, 2)])

    def test_bester_zieht_kandidat_ohne_rueckschritt_vor(self):
        alt = self._m(2, 300, {"tuerrollo": 2})
        gueltig = {"v14a": self._m(2, 310, {"fernsehelektronik": 2}),
                   "v14b": self._m(2, 305, {"tuerrollo": 2})}
        self.assertEqual(bester(gueltig, alt), "v14b")

    def test_bester_sonst_wenigste_falsch(self):
        alt = self._m(2, 300, {"tuerrollo": 2})
        gueltig = {"v14a": self._m(1, 300, {"tuerrollo": 1}),
                   "v14b": self._m(2, 310, {"tuerrollo": 2})}
        self.assertEqual(bester(gueltig, alt), "v14a")


_DIGEST = {"tv": {"typ": "schalter"}, "lampe": {"typ": "licht"},
           "rollo_a": {"typ": "rollo"}, "rollo_kind": {"typ": "rollo"}}
_TAB = {"standard": 1, "typ": {"rollo": 3},
        "ziel": {"tv": {"ein": 3, "aus": 10}, "rollo_kind": {"auf": 5, "setzen": 5, "setzen=0": 3}}}


class SchadenTest(unittest.TestCase):
    def test_genauestes_zuerst(self):
        for was, p in (("tv/aus", 10), ("tv/ein", 3), ("lampe/aus", 1), ("neu/ein", 1),
                       ("rollo_a/setzen=50", 3), ("rollo_kind/auf", 5), ("rollo_kind/setzen=70", 5),
                       ("rollo_kind/setzen=0", 3), ("rollo_kind/zu", 3)):
            self.assertEqual(punkte(was, _DIGEST, _TAB), p, was)

    def test_nur_falsch_und_das_ausgefuehrte(self):
        zeilen = [_z("lampe/aus", "tv/aus", "FALSCH"), _z("tv/aus", "lampe/aus", "FALSCH"),
                  _z("tv/aus", "tv/aus", "richtig"), _z("tv/aus", "Brain", "verpasst")]
        self.assertEqual(schaden(zeilen, _DIGEST, _TAB), 11)

    def test_ohne_tabelle_ist_schaden_die_anzahl(self):
        self.assertEqual(laden(datei="/gibt/es/nicht.json"), {})
        zeilen = [_z("x", "tv/aus", "FALSCH"), _z("x", "lampe/ein", "FALSCH")]
        self.assertEqual(schaden(zeilen, _DIGEST, {}), 2)

    def test_kaputte_tabelle_meldet_sich(self):
        for t in ({"ziele": {}}, {"ziel": {"tv": {"aus": "10"}}}, {"standard": -1}, {"typ": 3}, []):
            with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
                json.dump(t, f)
                f.flush()
                with self.assertRaises(ValueError, msg=str(t)):
                    laden(datei=f.name)

    def test_punkte_der_gegenstelle_gewinnen(self):
        ziele = [{"id": "tv", "schaden": {"ein": 3, "aus": 10}}, {"id": "lampe", "schaden": 1}, {"id": "alt"}]
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump({"standard": 7}, f)
            f.flush()
            t = laden(ziele, f.name)
            self.assertEqual([punkte(w, _DIGEST, t) for w in ("tv/aus", "tv/ein", "lampe/ein", "alt/ein")],
                             [10, 3, 1, 1])
            # kein Ziel traegt das Feld -> Datei
            self.assertEqual(punkte("lampe/ein", _DIGEST, laden([{"id": "tv"}], f.name)), 7)
        with self.assertRaises(ValueError):
            laden([{"id": "tv", "schaden": {"aus": "viel"}}])

    def test_umbenanntes_ziel_faellt_auf(self):
        self.assertEqual(unbekannte_ziele({"ziel": {"tv": 1, "weg": 2}}, _DIGEST), ["weg"])


class EntscheidenTest(unittest.TestCase):
    """Die Umschalt-Entscheidung selbst, mit Attrappen statt Container."""

    def _m(self, falsch, punkte_, richtig=300):
        return {"richtig": richtig, "verpasst": 0, "FALSCH": falsch, "Ausfall": 0,
                "falsch_je_ziel": {}, "schaden": punkte_}

    def _lauf(self, alt, neu, fehler=None):
        l = Lauf.__new__(Lauf)
        l.a = SimpleNamespace(modelle="/x", ohne_umschalten=True)
        l.akt = SimpleNamespace(refresh=lambda: True, version="c1", digest=_DIGEST)
        l.bericht, l.schaden_tab, l.schaden_fehler = {}, {}, fehler
        l.melden = lambda text: None
        with mock.patch.object(laya_nachtraining, "ckpt_caps", lambda p: "c1"):
            l.entscheiden({"name": "alt", "capabilities": "c0"}, "c1", [("neu", 1)],
                          {"alt": alt, "neu": neu})
        return l.bericht["ergebnis"]

    def test_weniger_fehler_aber_mehr_schaden_bleibt_draussen(self):
        self.assertIn("mehr Schaden", self._lauf(self._m(5, 5), self._m(3, 12)))

    def test_mehr_fehler_aber_weniger_schaden_darf(self):
        self.assertIn("--ohne-umschalten", self._lauf(self._m(2, 20), self._m(4, 4)))

    def test_kaputte_punkte_sperren(self):
        self.assertIn("unbrauchbar", self._lauf(self._m(2, 2), self._m(1, 1), fehler="x"))

    def test_bester_nach_schaden(self):
        alt = self._m(9, 90)
        self.assertEqual(bester({"a": self._m(3, 12), "b": self._m(5, 5)}, alt), "b")


if __name__ == "__main__":
    unittest.main()

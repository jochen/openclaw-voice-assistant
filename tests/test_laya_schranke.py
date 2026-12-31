"""Schranke je Ziel im Laya-Nachtraining (tools/laya_nachtraining.py)."""

import unittest

from tools.laya_nachtraining import bester, falsch_je_ziel, ziele_schlechter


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


if __name__ == "__main__":
    unittest.main()

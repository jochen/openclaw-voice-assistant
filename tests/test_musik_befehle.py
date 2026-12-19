"""musik_befehle.MusikBefehle — ohne Netz: was erledigt der Schnellweg selbst,
und was geht an den Brain (None)."""

import unittest

from voice_assistant.services.musik_befehle import MusikBefehle
from voice_assistant.services.musik_parser import (
    DISLIKE, LAUTER, LIKE, NEXT, PAUSE, RESUME, STOP, MusikBefehl,
)

_RAEUME = [{"room": "wohnzimmer", "name": "Wohnzimmer"}, {"room": "kueche", "name": "Küche"},
           {"room": "kachelofen", "name": "Kachelofen"}]


def _bauen(antwort):
    aufrufe = []

    def post(url, body):
        aufrufe.append((url.rsplit("/rooms/", 1)[1], body))
        if isinstance(antwort, Exception):
            raise antwort
        return antwort
    m = MusikBefehle("http://bridge", "t", "wohnzimmer", post=post, get=lambda url: _RAEUME)
    return m, aufrufe


class MusikBefehleTest(unittest.TestCase):
    def test_stop_ohne_raum_geht_an_das_haupt_mikrofon(self):
        m, aufrufe = _bauen({"ok": True, "state": "stop"})
        e = m.ausfuehren(MusikBefehl(STOP))
        self.assertEqual(e.text, "Musik ist aus.")
        self.assertEqual(aufrufe, [("wohnzimmer/control", {"action": "stop", "source": "gaston"})])

    def test_handy_turn_ohne_raum_geht_an_den_raum_des_handys(self):
        # 2026-11-15: "mach bitte etwas lauter" am Handy wurde eine Rueckfrage
        # des Schalt-Klassifikators statt lauter.
        m, aufrufe = _bauen({"ok": True, "volume": 90})
        m.ausfuehren(MusikBefehl(LAUTER), "handy_jochen")
        self.assertEqual(aufrufe[0][0], "handy_jochen/control")

    def test_handy_turn_mit_gesagtem_raum_geht_dorthin(self):
        m, aufrufe = _bauen({"ok": True})
        m.ausfuehren(MusikBefehl(STOP, "Küche"), "handy_jochen")
        self.assertEqual(aufrufe[0][0], "kueche/control")

    def test_gesprochener_raum_ueber_den_namen(self):
        m, aufrufe = _bauen({"ok": True})
        m.ausfuehren(MusikBefehl(STOP, "Küche"))
        self.assertEqual(aufrufe[0][0], "kueche/control")

    def test_unbekannter_raum_an_den_brain(self):
        m, aufrufe = _bauen({"ok": True})
        self.assertIsNone(m.ausfuehren(MusikBefehl(STOP, "Garage")))
        self.assertEqual(aufrufe, [])

    def test_ablehnung_an_den_brain(self):
        for grund in ("several_rooms_playing", "nothing_to_resume", "not_playing",
                      "music_is_in_another_room", "room_unavailable"):
            m, _ = _bauen({"ok": False, "reason": grund})
            self.assertIsNone(m.ausfuehren(MusikBefehl(NEXT)), grund)

    def _zwei_antworten(self, erste, zweite):
        aufrufe = []

        def post(url, body):
            aufrufe.append(url.rsplit("/rooms/", 1)[1])
            return erste if len(aufrufe) == 1 else zweite
        return MusikBefehle("http://bridge", "t", "wohnzimmer", post=post,
                            get=lambda url: _RAEUME), aufrufe

    def test_stopp_wirkt_im_einen_anderen_raum(self):
        m, aufrufe = self._zwei_antworten(
            {"ok": False, "reason": "not_playing",
             "playing_in": [{"room": "kueche", "state": "play"}]},
            {"ok": True, "state": "stop"})
        e = m.ausfuehren(MusikBefehl(STOP))
        self.assertEqual((e.raum, e.text), ("kueche", "Musik ist aus."))
        self.assertEqual(aufrufe, ["wohnzimmer/control", "kueche/control"])

    def test_pause_nur_wo_es_spielt(self):
        m, aufrufe = self._zwei_antworten(
            {"ok": False, "reason": "not_playing",
             "playing_in": [{"room": "kueche", "state": "pause"}]}, {"ok": True})
        self.assertIsNone(m.ausfuehren(MusikBefehl(PAUSE)))
        self.assertEqual(aufrufe, ["wohnzimmer/control"])

    def test_zwei_andere_raeume_an_den_brain(self):
        m, aufrufe = self._zwei_antworten(
            {"ok": False, "reason": "not_playing",
             "playing_in": [{"room": "kueche", "state": "play"},
                            {"room": "bad", "state": "play"}]}, {"ok": True})
        self.assertIsNone(m.ausfuehren(MusikBefehl(STOP)))
        self.assertEqual(len(aufrufe), 1)

    def test_naechstes_nicht_im_anderen_raum(self):
        m, aufrufe = self._zwei_antworten(
            {"ok": False, "reason": "not_playing",
             "playing_in": [{"room": "kueche", "state": "play"}]}, {"ok": True})
        self.assertIsNone(m.ausfuehren(MusikBefehl(NEXT)))
        self.assertIsNone(m.ausfuehren(MusikBefehl(STOP, "Bad")))   # Raum gesagt: nicht umleiten

    def test_bridge_weg_an_den_brain(self):
        m, _ = _bauen(TimeoutError("timed out"))
        self.assertIsNone(m.ausfuehren(MusikBefehl(RESUME)))

    def test_lauter_am_anschlag_sagt_es(self):
        m, _ = _bauen({"ok": False, "reason": "volume_at_max"})
        self.assertEqual(m.ausfuehren(MusikBefehl(LAUTER)).text, "Lauter geht nur am Echo selbst.")

    def test_letztes_lied(self):
        m, _ = _bauen({"ok": True, "queue_ended": True, "state": "stop"})
        self.assertIn("letzte Lied", m.ausfuehren(MusikBefehl(NEXT)).text)


class BewertungTest(unittest.TestCase):
    """like/dislike (Bridge 6ee0ba8, MemPalace music-control 40cb98e4…)."""

    _LIED = {"title": "Morning Has Broken", "artist": "Cat Stevens"}

    def test_like_mit_sprecher_und_titel(self):
        m, aufrufe = _bauen({"ok": True, "recorded": "like", "song": self._LIED})
        e = m.ausfuehren(MusikBefehl(LIKE), requested_by="jochen")
        self.assertEqual(e.text, "Gemerkt: Morning Has Broken von Cat Stevens.")
        self.assertEqual(aufrufe, [("wohnzimmer/control", {
            "action": "like", "source": "gaston", "requested_by": "jochen"})])

    def test_dislike_ohne_sprecher(self):
        m, aufrufe = _bauen({"ok": True, "recorded": "dislike", "song": self._LIED})
        e = m.ausfuehren(MusikBefehl(DISLIKE))
        self.assertEqual(e.text, "Notiert: Morning Has Broken von Cat Stevens gefällt dir nicht.")
        self.assertNotIn("requested_by", aufrufe[0][1])

    def test_steuerung_schickt_keinen_sprecher(self):
        m, aufrufe = _bauen({"ok": True})
        m.ausfuehren(MusikBefehl(STOP), requested_by="jochen")
        self.assertNotIn("requested_by", aufrufe[0][1])

    def test_ohne_titel_kurz(self):
        m, _ = _bauen({"ok": True, "recorded": "like"})
        self.assertEqual(m.ausfuehren(MusikBefehl(LIKE)).text, "Gemerkt.")

    def test_mehrere_raeume_an_den_brain(self):
        m, _ = _bauen({"ok": False, "reason": "several_rooms_playing", "rooms": ["a", "b"]})
        self.assertIsNone(m.ausfuehren(MusikBefehl(LIKE)))

    def test_pausiert_im_einen_anderen_raum(self):
        antworten = iter([
            {"ok": False, "reason": "not_playing",
             "playing_in": [{"room": "kachelofen", "state": "pause"}]},
            {"ok": True, "song": self._LIED},
        ])
        aufrufe = []

        def post(url, body):
            aufrufe.append(url.rsplit("/rooms/", 1)[1])
            return next(antworten)
        m = MusikBefehle("http://bridge", "t", "wohnzimmer", post=post, get=lambda url: _RAEUME)
        self.assertIsNotNone(m.ausfuehren(MusikBefehl(LIKE)))
        self.assertEqual(aufrufe, ["wohnzimmer/control", "kachelofen/control"])


if __name__ == "__main__":
    unittest.main()

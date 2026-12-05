"""LlamaCppAsrStt: Antwortformat, Kontext-Leck mit Wiederholung, Ausfall."""

import http.server
import json
import queue
import threading
import unittest

import numpy as np

from voice_assistant.services.speaches import SpeachesState
from voice_assistant.services.stt import LlamaCppAsrStt, SttPipeline, ist_kontext_leck

KONTEXT = "Gaston, Küchenlicht, Wohnzimmerrollo, Heizung oben, alle Rollos, Flurlicht."


class _Server(http.server.BaseHTTPRequestHandler):
    antworten: list = []
    anfragen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).anfragen.append(body)
        text = type(self).antworten.pop(0)
        out = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class LlamaCppAsrTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), _Server)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        _Server.anfragen.clear()

    def test_praefix_wird_abgeschnitten_kontext_geht_mit(self):
        _Server.antworten[:] = ["language German<asr_text>Gaston, mach das Flurlicht an."]
        stt = LlamaCppAsrStt(self.url, kontext=lambda: KONTEXT)
        self.assertEqual(stt.transcribe(b"RIFF"), "Gaston, mach das Flurlicht an.")
        self.assertEqual(_Server.anfragen[0]["messages"][0], {"role": "system", "content": KONTEXT})

    def test_leck_wird_ohne_kontext_wiederholt(self):
        _Server.antworten[:] = ["language German<asr_text>" + KONTEXT,
                                "language German<asr_text>Gaston, Tischlicht an."]
        stt = LlamaCppAsrStt(self.url, kontext=lambda: KONTEXT)
        self.assertEqual(stt.transcribe(b"RIFF"), "Gaston, Tischlicht an.")
        self.assertEqual(len(_Server.anfragen), 2)
        self.assertEqual(_Server.anfragen[1]["messages"][0]["role"], "user")   # ohne System

    def test_feste_sprache_belegt_die_antwort_vor(self):
        # llama-server setzt die vorbelegte Antwort fort; ob er den Anfang
        # mitliefert oder nicht, das Ergebnis ist derselbe Text.
        for antwort in ("language German<asr_text>Alle Rollos auf.", "Alle Rollos auf."):
            _Server.anfragen.clear()
            _Server.antworten[:] = [antwort]
            stt = LlamaCppAsrStt(self.url, kontext=lambda: KONTEXT, sprache="German")
            self.assertEqual(stt.transcribe(b"RIFF"), "Alle Rollos auf.")
            self.assertEqual(_Server.anfragen[0]["messages"][-1],
                             {"role": "assistant", "content": "language German<asr_text>"})

    def test_ohne_sprache_keine_vorbelegung(self):
        _Server.antworten[:] = ["language Dutch<asr_text>Klaas."]
        LlamaCppAsrStt(self.url).transcribe(b"RIFF")
        self.assertEqual(_Server.anfragen[0]["messages"][-1]["role"], "user")

    def test_leer_ist_keine_sprache_kein_fehler(self):
        _Server.antworten[:] = ["language None<asr_text>"]
        stt = LlamaCppAsrStt(self.url)
        self.assertIsNone(stt.transcribe(b"RIFF"))
        self.assertTrue(stt.state.stt_ok())

    def test_ausfall_faellt_auf_naechste_stufe(self):
        stt = LlamaCppAsrStt("http://127.0.0.1:9", timeout=1)   # niemand hört zu

        class _Naechste:
            state = SpeachesState()

            def transcribe(self, wav):
                return "parakeet"
        q = queue.Queue()
        SttPipeline(None, None, _Naechste(), stt).run([np.zeros(1600, dtype=np.int16)], q)
        self.assertEqual(q.get_nowait(), "parakeet")
        self.assertFalse(stt.state.stt_ok())


class KontextLeckTest(unittest.TestCase):
    def test_echter_satz_mit_wakewort_ist_kein_leck(self):
        self.assertFalse(ist_kontext_leck("Gaston, Küchenlicht an.", KONTEXT))

    def test_abgeschriebener_kontext_ist_leck(self):
        self.assertTrue(ist_kontext_leck(KONTEXT, KONTEXT))

    def test_ohne_kontext_nie(self):
        self.assertFalse(ist_kontext_leck("Gaston, Küchenlicht an.", None))



def _wav(sek: float) -> bytes:
    import io
    import wave
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * int(16000 * sek))
    return b.getvalue()


class WartezeitTest(unittest.TestCase):
    """Fablab 2026-11-27: fest 15 s, Aufnahmen über ~17 s liefen in den Timeout."""

    def test_kurz_bleibt_bei_der_untergrenze(self):
        self.assertEqual(LlamaCppAsrStt("http://x").wartezeit(_wav(4)), 15.0)

    def test_lang_waechst(self):
        # 18,4 s Audio brauchte 15,5 s und lief live in den Timeout
        self.assertAlmostEqual(LlamaCppAsrStt("http://x").wartezeit(_wav(18.4)), 32.6, places=1)

    def test_deckel(self):
        self.assertEqual(LlamaCppAsrStt("http://x").wartezeit(_wav(31.6)), 40.0)

    def test_kaputtes_wav_untergrenze(self):
        self.assertEqual(LlamaCppAsrStt("http://x", timeout=30).wartezeit(b"RIFF"), 30)


if __name__ == "__main__":
    unittest.main()

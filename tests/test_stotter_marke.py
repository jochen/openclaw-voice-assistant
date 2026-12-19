"""stotter_marke: Erkenner und Sicherung (ohne Assistent)."""

import json
import os
import tempfile
import time
import unittest
from datetime import datetime

from voice_assistant.services.stotter_marke import erkannt, festhalten


class ErkennerTest(unittest.TestCase):
    def test_marken(self):
        for s in ("Gaston, halte fest, da war ein Stotterer.",
                  "Gaston, halt, da war ein Stotterer.",
                  "Halt kurz fest, das hat gestottert.",
                  "Da war ein Aussetzer.",
                  "Gaston, merk dir, da hat es gerade gehakt."):
            self.assertTrue(erkannt(s), s)

    def test_keine_marken(self):
        for s in ("Warum stotterst du?",
                  "Gaston, was ist ein Stotterer?",
                  "Gaston, Stopp.",
                  "Gaston, mach das Licht an.",
                  ""):
            self.assertFalse(erkannt(s), s)


class FesthaltenTest(unittest.TestCase):
    def test_sichert_antwort_und_planer_zeilen(self):
        with tempfile.TemporaryDirectory() as ws:
            wav, txt, log = (os.path.join(ws, n) for n in ("last_reply.wav", "last_reply.txt", "p.jsonl"))
            open(wav, "wb").write(b"RIFF")
            open(txt, "w").write("Meinst du All You Zombies?")
            jetzt = time.time()
            alt = datetime.fromtimestamp(jetzt - 900).isoformat(timespec="seconds")
            neu = datetime.fromtimestamp(jetzt - 20).isoformat(timespec="seconds")
            with open(log, "w") as f:
                f.write(json.dumps({"zeit": alt, "text": "alt"}) + "\n")
                f.write(json.dumps({"zeit": neu, "text": "neu", "aussetzer": []}) + "\n")
            z = festhalten("da war ein Stotterer", workspace=ws, antwort_wav=wav,
                           antwort_txt=txt, planer_log=log, jetzt=jetzt)
            self.assertEqual([s["text"] for s in z["saetze"]], ["neu"])
            self.assertEqual(z["antwort_text"], "Meinst du All You Zombies?")
            ziel = os.path.join(ws, "voice", "stotterer")
            self.assertTrue(os.path.exists(os.path.join(ziel, z["antwort_wav"])))
            self.assertEqual(len(open(os.path.join(ziel, "stotterer.jsonl")).readlines()), 1)

    def test_ohne_antwort_trotzdem_protokoll(self):
        with tempfile.TemporaryDirectory() as ws:
            z = festhalten("Aussetzer", workspace=ws, antwort_wav=os.path.join(ws, "x.wav"),
                           antwort_txt=os.path.join(ws, "x.txt"), planer_log=os.path.join(ws, "p"))
            self.assertNotIn("antwort_wav", z)
            self.assertEqual(z["saetze"], [])


class RunImportTest(unittest.TestCase):
    """2026-12-19: ein ``from config import SATZ_PLANER_PROTOKOLL`` im Zweig
    machte den Namen in ganz run() lokal → UnboundLocalError beim Start."""

    def test_run_ueberdeckt_keine_config_namen(self):
        import symtable

        from voice_assistant import assistant, config
        tab = symtable.symtable(open(assistant.__file__).read(), assistant.__file__, "exec")
        run = next(t for t in tab.get_children() if t.get_name() == "run")
        modul = {n for n in dir(config) if n.isupper()}
        lokal = {s.get_name() for s in run.get_symbols() if s.is_local() and s.is_imported()}
        self.assertEqual(lokal & modul, set())


if __name__ == "__main__":
    unittest.main()

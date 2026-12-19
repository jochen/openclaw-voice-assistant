"""„Gaston, halte fest, da war ein Stotterer“ — eine Marke ohne Brain.

Jochens Idee (2026-12-19): die Sprachausgabe läuft so gut, dass einzelne
Stotterer auffallen, sich aber später keinem Satz mehr zuordnen lassen. Am
19.12. fiel einer wohl in der Rückfrage um 17:51; das Satz-Planer-Protokoll
zeigte dort keine Auffüllung, und die Aufnahme der Antwort war schon
überschrieben.

Die Marke sichert sofort, was man zum Zuordnen braucht, in
``<workspace>/voice/stotterer/`` (privat, Stimme und Alltag des Haushalts):

- ``<zeit>_antwort.wav`` / ``.txt``: die zuletzt synthetisierte Antwort
  (``last_reply.wav``), so wie der Dienst sie geliefert hat. Hört man den
  Stotterer darin, steckt er in der Synthese (CosyVoice), sonst in der
  Wiedergabe (Strom, WLAN, ESP-Puffer).
- ``stotterer.jsonl``: Zeitpunkt, Transkript, Alter der Antwort-Aufnahme und
  die Zeilen aus ``satz_planer.jsonl`` der letzten ``_FENSTER_S`` (mit
  ``spielbeginn`` und gemessenen ``aussetzer``).

Erkannt wird fest am Transkript (wie mikro_parser): ein Wort für den Haken
(„Stotterer“, „gestottert“, „Aussetzer“, „gehakt“, „geruckelt“), kurz, keine
Frage („Warum stotterst du?“ geht an den Brain). Die Bestätigung von Gaston
(„Ich habe verstanden: …“) wird nie aufgezeichnet, nur Brain-Antworten.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import datetime

_MAX_WOERTER = 14
_FENSTER_S = 300
_TOKEN = re.compile(r"[a-zäöüß]+")
_HAKEN = re.compile(r"^(stotter\w*|gestotter\w*|aussetzer\w*|gehakt|geruckelt|ruckler)$")
_FRAGE = {"warum", "wieso", "weshalb", "wie", "wann", "was", "ob", "woher", "welche", "welcher"}


def erkannt(text: str) -> bool:
    woerter = _TOKEN.findall((text or "").lower())
    if not woerter or len(woerter) > _MAX_WOERTER or "?" in (text or ""):
        return False
    if set(woerter) & _FRAGE:
        return False
    return any(_HAKEN.match(w) for w in woerter)


def festhalten(transcript: str, *, workspace: str, antwort_wav: str, antwort_txt: str,
               planer_log: str, jetzt: float | None = None, **extra) -> dict:
    """Sichert Antwort-Audio und Planer-Zeilen; liefert die Protokollzeile."""
    jetzt = time.time() if jetzt is None else jetzt
    ziel = os.path.join(workspace, "voice", "stotterer")
    os.makedirs(ziel, exist_ok=True)
    stempel = datetime.fromtimestamp(jetzt).strftime("%Y%m%d_%H%M%S")
    zeile: dict = {"ts": datetime.fromtimestamp(jetzt).isoformat(timespec="seconds"),
                   "transcript": transcript, **extra}
    if os.path.exists(antwort_wav):
        zeile["antwort_alter_s"] = round(jetzt - os.path.getmtime(antwort_wav), 1)
        wav = f"{stempel}_antwort.wav"
        shutil.copy2(antwort_wav, os.path.join(ziel, wav))
        zeile["antwort_wav"] = wav
        if os.path.exists(antwort_txt):
            shutil.copy2(antwort_txt, os.path.join(ziel, f"{stempel}_antwort.txt"))
            with open(antwort_txt, encoding="utf-8", errors="replace") as f:
                zeile["antwort_text"] = f.read().strip()[:500]
    zeile["saetze"] = _planer_zeilen(planer_log, jetzt)
    with open(os.path.join(ziel, "stotterer.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(zeile, ensure_ascii=False) + "\n")
    return zeile


def _planer_zeilen(pfad: str, jetzt: float) -> list[dict]:
    ab = datetime.fromtimestamp(jetzt - _FENSTER_S).isoformat(timespec="seconds")
    raus = []
    try:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                try:
                    d = json.loads(z)
                except ValueError:
                    continue
                if str(d.get("zeit", "")) >= ab:
                    raus.append({k: d.get(k) for k in (
                        "zeit", "spielbeginn", "text", "audio_s", "tempo",
                        "luecke_ms", "aussetzer", "dienst")})
    except OSError:
        pass
    return raus

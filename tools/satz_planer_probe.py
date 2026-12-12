#!/usr/bin/env python3
"""Satz-Planer gegen den echten Antwort-Dienst, ohne Lautsprecher.

Spielt Antworten (Folgen von Sätzen) durch die echte ``ReplyStreamSession``
mit Satz-Planer und echtem ``WiedergabeStrom``; statt des ReSpeakers liest
ein Ausgang ohne Ton den Strom. Der Strom rechnet den Spielkopf selbst nach
der Uhr und füllt Stille ein, wenn der Dienst nicht nachkommt — die
gemessenen Aussetzer (``aussetzer`` im Protokoll) sind also dieselben wie im
Betrieb, nur ohne WLAN und ESP dahinter.

Das Audio selbst zu speichern und auf Stille zu prüfen hilft nicht: die WAV
des Dienstes hat keine Lücken, sie entstehen erst durch das Timing beim
Abspielen.

Der Dienst ist geteilt (beide Assistenten): vor jeder Antwort wird gewartet,
bis ``/health`` ``laufend: 0`` meldet. Ein echter Turn während der Probe
stört trotzdem beide Seiten — ruhige Zeit wählen.

Texte: die Sätze aus ``satz_planer.jsonl`` (privat), zu Antworten gruppiert
(≤ 30 s Abstand). Der gelernte Planer-Zustand wird als Kopie genommen, der
Betrieb bleibt unberührt.

Aufruf:
    python -m tools.satz_planer_probe --url http://<dienst>:8010 \
        --stimme gastonllm/edgar_3-9ddee24c --texte satz_planer.jsonl \
        --zustand satz_planer_zustand.json --aus probe.jsonl [--antworten 20]

Auswerten: ``--aus`` ist ein Planer-Protokoll (dieselben Felder wie im
Betrieb).

Messreihe:
2026-12-12 11:08–11:34, Dienst Fablab (2× M60), 15 Antworten / 59 Sätze aus
beiden Betriebs-Protokollen (seed 7), gleicher Startzustand, keine echten
Turns währenddessen. Sätze mit Aussetzer / Tempo median / Stimmprobe:
  edgar_3      7/59, Aussetzer 50–1600 ms (einer 5150), Tempo 0,65, Probe 6,5 s
  herrrossi    7/59, Aussetzer 50–1750 ms,             Tempo 0,78, Probe 3,9 s
  misterhandy 12/59, Aussetzer 500–8200 ms (Median ~2,2 s), Tempo 0,34, Probe 8,0 s
Aussetzer an denselben Stellen wie im Betrieb (vor den großen Schüben, bei
3,4/7,2/11,2 s). Härter als der Betrieb (edgar_3 dort 5 %): hier liegen alle
Sätze einer Antwort sofort vor, der Folgesatz rechnet also immer parallel;
im Betrieb kommen sie nach und nach vom Brain.

2026-12-12 11:45–13:02, gleiche 15 Antworten, drei Stimmen × drei Varianten
(basis; ``--ohne-voraus``: Folgesatz erst nach fertigem Satz; ``--bremse
0.15``). Keine echten Turns an beiden Orten. Sätze mit Aussetzer (Summe der
Aussetzer) · Stille je Satzgrenze, Median (aus ``spielbeginn``, ±1 s):
                basis              ohne Voraus        Bremse 0,15
  edgar_3       7/59 ( 5,8 s) 0,5  2/59 (0,9 s) 2,4   5/59 ( 4,8 s) 3,6
  herrrossi     8/59 ( 5,9 s) 1,0  4/59 (1,3 s) 1,8   4/59 ( 2,2 s) 0,8
  vader_2      10/59 (14,4 s) 5,1  2/59 (1,9 s) 3,2   8/59 (10,2 s) 3,5
  gesamt       25/177 (26,2 s)     8/177 (4,2 s)      17/177 (17,3 s)
Ohne Voraus bei jeder Stimme weniger Aussetzer, Preis längere Pausen an
den Satzgrenzen (edgar_3 +1,9 s, herrrossi +0,8 s; vader_2 war mit Voraus
schon so langsam, dass es nichts kostet). Die Bremse wartet länger, ohne
die Aussetzer verlässlich zu senken. Das Tempo streut zwischen Läufen
derselben Stimme stark (edgar_3 Median 0,41–0,82), einzelne Zellen also
mit Vorsicht lesen; der Abstand basis ↔ ohne Voraus hält bei allen drei.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice_assistant.audio.strom import WiedergabeStrom  # noqa: E402
from voice_assistant.services import tts  # noqa: E402
from voice_assistant.services.speaches import SpeachesState  # noqa: E402


class _Ausgang(io.RawIOBase):
    def write(self, b) -> int:
        return len(b)

    def flush(self) -> None:
        pass


class _Senke:
    """Nimmt Ströme an und liest sie wie der Player, ohne Ton."""

    def strom_oeffnen(self, bei_ende):
        s = WiedergabeStrom(leerlauf_s=1.5)

        def lauf():
            s.ausliefern(_Ausgang())
            bei_ende()

        threading.Thread(target=lauf, daemon=True).start()
        return s

    def play_wav(self, path):
        pass


class _Leds:
    def set_phase(self, *_):
        pass


def antworten_aus(pfade: list[str], abstand_s: float = 30.0) -> list[list[str]]:
    zeilen = []
    for pfad in pfade:
        for z in open(pfad, encoding="utf-8"):
            try:
                r = json.loads(z)
            except ValueError:
                continue
            if r.get("text") and r.get("zeit"):
                zeilen.append(r)
    zeilen.sort(key=lambda r: r["zeit"])
    gruppen: list[list[str]] = []
    vorher = None
    for r in zeilen:
        t = datetime.fromisoformat(r["zeit"])
        if vorher is None or (t - vorher).total_seconds() > abstand_s or r["text"].startswith("Ich habe verstanden"):
            gruppen.append([])
        gruppen[-1].append(r["text"])
        vorher = t
    return [g for g in gruppen if g]


def dienst_frei(url: str, warten_max_s: float = 300) -> bool:
    ende = time.monotonic() + warten_max_s
    while time.monotonic() < ende:
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=5) as r:
                if json.load(r).get("laufend", 0) == 0:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", required=True)
    ap.add_argument("--modell", default="cosyvoice3")
    ap.add_argument("--stimme", required=True, help="Kennung beim Dienst")
    ap.add_argument("--texte", nargs="+", required=True, help="satz_planer.jsonl als Textquelle")
    ap.add_argument("--zustand", help="gelernter Planer-Zustand (wird kopiert)")
    ap.add_argument("--aus", required=True)
    ap.add_argument("--antworten", type=int, default=20)
    ap.add_argument("--min-saetze", type=int, default=2, help="nur Antworten mit so vielen Sätzen")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--pause", type=float, default=0.35)
    ap.add_argument("--tempo", type=float, default=0.8)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--ohne-voraus", action="store_true",
                    help="satz_planer_voraus: false — Folgesatz erst nach fertigem Satz")
    ap.add_argument("--bremse", type=float, default=0.0, help="satz_planer_bremse")
    args = ap.parse_args()

    gruppen = [g for g in antworten_aus(args.texte) if len(g) >= args.min_saetze]
    random.Random(args.seed).shuffle(gruppen)
    gruppen = gruppen[:args.antworten]
    print(f"{len(gruppen)} Antworten, {sum(len(g) for g in gruppen)} Sätze, Stimme {args.stimme}, "
          f"voraus {not args.ohne_voraus}, bremse {args.bremse}")

    tmp = tempfile.mkdtemp(prefix="planer_probe_")
    # der Antwort-Rekorder schreibt sonst die echte last_reply.wav des Betriebs
    tts.LAST_REPLY_WAV = os.path.join(tmp, "last_reply.wav")
    tts.LAST_REPLY_TXT = os.path.join(tmp, "last_reply.txt")
    zustand = os.path.join(tmp, "zustand.json")
    if args.zustand and os.path.exists(args.zustand):
        shutil.copy(args.zustand, zustand)
    dienst = tts.SpeachesTts(SpeachesState(), args.url, args.modell, args.stimme,
                             fest=True, timeout=args.timeout)
    senke = _Senke()
    sp = tts.ReplySpeaker(dienst, senke.play_wav, _Leds(), strom_oeffnen=senke.strom_oeffnen,
                          satz_planer=True, satz_pause_s=args.pause, antwort_tempo=args.tempo,
                          satz_planer_voraus=not args.ohne_voraus, satz_planer_bremse=args.bremse,
                          planer_zustand=zustand, planer_protokoll=args.aus)
    try:
        for n, saetze in enumerate(gruppen, 1):
            if not dienst_frei(args.url):
                print("Dienst seit 5 min belegt — Abbruch")
                break
            vorher = sum(1 for _ in open(args.aus)) if os.path.exists(args.aus) else 0
            sitz = sp.stream_session(restore_leds=False, turn=None)
            for s in saetze:
                sitz.feed(s, bereinigt=True)
            sitz.end()
            zeilen = [json.loads(z) for z in open(args.aus)][vorher:] if os.path.exists(args.aus) else []
            luecken = [z.get("aussetzer") for z in zeilen if z.get("aussetzer")]
            print(f"[{n}/{len(gruppen)}] {len(saetze)} Sätze, "
                  f"{sum(z.get('audio_s', 0) for z in zeilen):.1f} s Audio, Aussetzer: {luecken or '–'}")
            time.sleep(2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Satz-Planer nachrechnen: hätte eine andere Längenschätzung Aussetzer verhindert?

Spielt die echte Freigabe-Regel (``satz_planer.freigeben``) über die
aufgezeichneten Schübe jedes Satzes aus ``satz_planer.jsonl`` und simuliert,
wo der Strom hätte auffüllen müssen. Verglichen werden Längenschätzungen:

- ``alt``: die im Betrieb geschätzte Länge (``dauer_geschaetzt_s``, eine
  gelernte Zahl s/Zeichen für alle Stimmen).
- ``stimme``: je Stimme Sockel + Faktor × Zeichen (lineare Anpassung), mal
  einem Ausreißer-Zuschlag (Quantil q des Verhältnisses echt/angepasst).
  Angepasst wird **ohne den Satz selbst** (leave-one-out), sonst sähe die
  Schätzung die Antwort.

Dazu optional eine feste Wartezeit nach der Freigabe (``--extra-ms``, Jochens
„ein paar ms dazu“).

Annahmen, die man kennen muss:
- Kein Vorsprung: der Satz beginnt in dem Moment, in dem er freigegeben
  wird (der Rest des vorigen Satzes ist nicht protokolliert). Das ist der
  strengste Fall; im Betrieb hilft ein noch spielender Vorgänger. Die Zahlen
  sind darum ein Vergleich der Schätzungen untereinander, keine Vorhersage
  der Aussetzer im Betrieb.
- Zeit 0 = Ankunft des ersten Schubs; jeder Schub gilt zu seinem Ende als da.
- Tempo wie im Betrieb: gemessen ab dem zweiten Schub, vorher ``--tempo``.
- Reserve je Schub: der protokollierte Wert des Satzes.
- Der Strom füllt Stille ein, sobald weniger als 0,15 s vor dem Spielkopf liegt.

Aufruf:
    python -m tools.satz_planer_replay PROTOKOLL.jsonl [...] [--q 0.9] [--extra-ms 0,100,200]

Messreihe:
2026-12-12, 494 Sätze daheim + Fablab (22.11.–11.12.), q 0,9:
  strengster Fall, Sätze mit Aussetzer: alt 44, alt +300 ms 26, Stimme 24,
  Stimme +300 ms 15. **Aber das Replay trifft den Betrieb nicht:** von 20
  echten Lücken (Sätze mit ≥ 2 s Wartezeit) sagt es mit der alten Schätzung
  nur 4 voraus, dazu 13 falsche. Ihm fehlt, wann der Satz im Betrieb
  freigegeben wurde und was davor noch spielte (nicht protokolliert). Die
  Zahlen oben sind darum nicht belastbar.
  Ohne Simulator gezählt: die Lückenquote hängt NICHT am Schätzfehler der
  Länge (echt/geschätzt < 0,8: 5 %, 1,2–1,5: 6 %, > 1,5: 3 %), sondern an der
  Satzlänge (Audio < 5 s: 1 %, 5–10 s: 8 %, ≥ 10 s: 29 %). Grund: die
  Rechenzeit eines Schubs wächst mit dem schon Erzeugten (Anpassung
  dt ≈ 0,56·Größe + 0,18·bisher + 0,55 s); der letzte Rest-Schub (~1,2 s)
  kommt nach 0–4 s Audio nach 1,6 s, nach 8–13 s erst nach 3,6 s. Die Regel
  rechnet nur Größe/Tempo und läuft davor leer. Eigenschaft des Dienstes,
  nicht der Stimme — die Stimme wirkt nur über die Länge in Sekunden.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice_assistant.services.satz_planer import (  # noqa: E402
    STANDARD_SCHUB_MAX_S, STANDARD_WACHSTUM, freigeben)

_VORSPRUNG_FUELLEN_S = 0.15   # audio/strom.py _VORSPRUNG_S
_SCHRITT_S = 0.05             # Takt der Freigabe-Schleife in tts.py


def laden(pfade: list[str]) -> list[dict]:
    zeilen = []
    for pfad in pfade:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                try:
                    r = json.loads(z)
                except ValueError:
                    continue
                if r.get("schuebe") and r.get("zeichen") and r.get("audio_s"):
                    r["_quelle"] = os.path.basename(pfad)
                    zeilen.append(r)
    return zeilen


def _anpassen(paare: list[tuple[int, float]]) -> tuple[float, float]:
    """Kleinste Quadrate audio = a + b·zeichen; a ≥ 0."""
    n = len(paare)
    mz = sum(z for z, _ in paare) / n
    ma = sum(a for _, a in paare) / n
    vz = sum((z - mz) ** 2 for z, _ in paare)
    b = sum((z - mz) * (a - ma) for z, a in paare) / vz if vz > 0 else ma / max(mz, 1)
    a = ma - b * mz
    if a < 0:
        b = sum(a_ for _, a_ in paare) / max(sum(z for z, _ in paare), 1)
        a = 0.0
    return a, b


def _quantil(werte: list[float], q: float) -> float:
    w = sorted(werte)
    if not w:
        return 1.0
    i = min(len(w) - 1, max(0, int(round(q * (len(w) - 1)))))
    return w[i]


def schaetzung_stimme(zeilen: list[dict], q: float, min_n: int = 8) -> dict[int, float]:
    """Länge je Satz (Index) aus den übrigen Sätzen derselben Stimme."""
    je_stimme = collections.defaultdict(list)
    for i, r in enumerate(zeilen):
        je_stimme[r.get("dienst")].append(i)
    aus = {}
    for idx in je_stimme.values():
        for i in idx:
            andere = [j for j in idx if j != i]
            if len(andere) < min_n:
                continue
            a, b = _anpassen([(zeilen[j]["zeichen"], zeilen[j]["audio_s"]) for j in andere])
            verh = [zeilen[j]["audio_s"] / max(a + b * zeilen[j]["zeichen"], 0.1) for j in andere]
            aus[i] = (a + b * zeilen[i]["zeichen"]) * max(1.0, _quantil(verh, q))
    return aus


def simulieren(r: dict, dauer_s: float, tempo_start: float, extra_s: float) -> tuple[float, float, list[float]]:
    """(gewartet nach dem ersten Schub, Summe aufgefüllt, einzelne Aussetzer)."""
    schuebe = [(t, s) for t, s in r["schuebe"]]
    ende = schuebe[-1][0]
    reserve = r.get("reserve_je_schub") or 0.15
    t = 0.0
    while True:
        da = [(ts, s) for ts, s in schuebe if ts <= t + 1e-9]
        if t >= ende - 1e-9:
            break                                   # Satz fertig → frei
        gepuffert = sum(s for _, s in da)
        t_schub, s_schub = da[-1]
        if len(da) >= 2 and da[-1][0] > da[0][0]:
            tempo = sum(s for _, s in da[1:]) / (da[-1][0] - da[0][0])
        else:
            tempo = tempo_start
        dauer = max(dauer_s, gepuffert + min(s_schub * STANDARD_WACHSTUM, STANDARD_SCHUB_MAX_S))
        if freigeben(t, 0.0, gepuffert, t_schub, s_schub, dauer, tempo,
                     STANDARD_WACHSTUM, STANDARD_SCHUB_MAX_S, reserve_je_schub=reserve):
            break
        t += _SCHRITT_S
    start = t + extra_s
    # Wiedergabe: Ende des bisher Geschriebenen; vor jedem späten Schub füllt der Strom auf
    gespielt_bis = start
    aussetzer = []
    for ts, s in schuebe:
        if ts <= start:
            gespielt_bis += s
            continue
        trocken_ab = gespielt_bis - _VORSPRUNG_FUELLEN_S
        if ts > trocken_ab:
            luecke = ts - trocken_ab
            aussetzer.append(luecke)
            gespielt_bis += luecke
        gespielt_bis += s
    return start, sum(aussetzer), aussetzer


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("protokolle", nargs="+")
    ap.add_argument("--q", type=float, default=0.9, help="Quantil für den Ausreißer-Zuschlag")
    ap.add_argument("--tempo", type=float, default=0.9, help="Tempo vor dem zweiten Schub")
    ap.add_argument("--extra-ms", default="0", help="feste Wartezeit nach der Freigabe, Liste")
    ap.add_argument("--min-luecke-ms", type=float, default=50, help="ab hier zählt ein Aussetzer")
    ap.add_argument("--faelle", action="store_true", help="Sätze mit Aussetzern einzeln zeigen")
    args = ap.parse_args()

    zeilen = laden(args.protokolle)
    neu = schaetzung_stimme(zeilen, args.q)
    grenze = args.min_luecke_ms / 1000
    extras = [float(x) / 1000 for x in args.extra_ms.split(",")]

    print(f"{len(zeilen)} Sätze, mit Stimm-Schätzung: {len(neu)} (q={args.q}, Tempo-Start {args.tempo})")
    print(f"Strengster Fall (kein Vorsprung). Aussetzer ab {args.min_luecke_ms:.0f} ms.\n")
    kopf = f"{'Schätzung':22s} {'Sätze mit Aussetzer':>20s} {'Summe s':>8s} {'Wartezeit median/p90 s':>24s}"
    print(kopf)
    ergebnisse = {}
    for name in ["alt", "stimme"]:
        for extra in extras:
            mit, summe, wart = 0, 0.0, []
            faelle = []
            for i, r in enumerate(zeilen):
                if i not in neu:
                    continue
                dauer = r["dauer_geschaetzt_s"] if name == "alt" else neu[i]
                start, luecke, einzeln = simulieren(r, dauer, args.tempo, extra)
                einzeln = [x for x in einzeln if x >= grenze]
                wart.append(start)
                if einzeln:
                    mit += 1
                    summe += sum(einzeln)
                    faelle.append((r, dauer, start, einzeln))
            wart.sort()
            ergebnisse[(name, extra)] = faelle
            print(f"{name + f' +{extra * 1000:.0f} ms':22s} {mit:>20d} {summe:>8.1f} "
                  f"{wart[len(wart) // 2]:>12.2f} / {wart[int(0.9 * (len(wart) - 1))]:.2f}")
    # je Stimme
    print("\nje Stimme (ohne Extra):")
    for name in ["alt", "stimme"]:
        zaehler = collections.Counter()
        gesamt = collections.Counter()
        for i, r in enumerate(zeilen):
            if i in neu:
                gesamt[r.get("dienst")] += 1
        for r, *_ in ergebnisse[(name, extras[0])]:
            zaehler[r.get("dienst")] += 1
        print(f"  {name:7s} " + ", ".join(f"{k.split('/')[-1]} {zaehler[k]}/{n}" for k, n in gesamt.most_common()))
    if args.faelle:
        for name in ["alt", "stimme"]:
            print(f"\n--- {name} +{extras[0] * 1000:.0f} ms: Sätze mit Aussetzer")
            for r, dauer, start, einzeln in ergebnisse[(name, extras[0])]:
                print(f"  {r['zeit'][:16]} {r.get('dienst', '?').split('/')[-1]:12s} echt {r['audio_s']:5.1f} s, "
                      f"geschätzt {dauer:5.1f}, frei nach {start:4.1f} s, Aussetzer "
                      f"{[round(x * 1000) for x in einzeln]} ms (Betrieb: {r.get('luecke_ms')} ms) "
                      f"„{r['text'][:40]}“")


if __name__ == "__main__":
    main()

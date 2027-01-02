#!/usr/bin/env python3
"""Wie schlimm sind die Fehlschaltungen eines Laya-Checkpoints? Punkte statt Anzahl.

    python -m tools.laya_schaden a.json b.json     # Ergebnisse von aktuator_vergleich --json

Ein faelschlich ausgeschalteter Fernseher stoert mehr als ein falsches Licht
(Jochen, 2026-12-31). Das beeinflusst die WAHL des Modells
(tools/laya_nachtraining.py), nie das Schalten: der Betrieb kennt die Punkte
nicht und braucht kein zweites Modell dafuer.

Bewertet wird, was faelschlich AUSGEFUEHRT wurde, nicht was gemeint war.
Verpasste Saetze und Rueckfragen kosten keine Punkte.

Die Punkte stehen je Installation in testsets/schaden.json (privat, dort
stehen Ziel-ids). Bewusst nicht in /capabilities: jede Aenderung dort gibt
eine neue Version und loest ein Nachtraining aus. Ohne Datei zaehlt jede
Fehlschaltung 1, der Schaden ist dann die Anzahl FALSCH. Aufbau:

    {"standard": 1,
     "typ":  {"rollo": 3, "heizung": 5},
     "ziel": {"fernseher": {"ein": 3, "aus": 10},
              "kinderrollo": {"auf": 5, "setzen": 5, "setzen=0": 3},
              "alle_rollos": 10}}

Ein Eintrag ist eine Zahl oder Punkte je Aktion, genauestes zuerst:
"aktion=wert", "aktion", "*". Passt beim Ziel nichts, gilt der Typ aus den
capabilities, dann "standard".
"""

from __future__ import annotations

import json
import os
import sys

_TESTSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "testsets")
DATEI = os.path.join(_TESTSETS, "schaden.json")


def _zahl(x, wo: str) -> None:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x < float("inf"):
        raise ValueError(f"schaden: {wo} ist keine Punktzahl: {x!r}")


def laden(datei: str = DATEI) -> dict:
    """Tabelle lesen; fehlt die Datei, {} (jede Fehlschaltung zaehlt 1).
    Kaputt -> ValueError, damit ein Tippfehler nicht still alles gleich macht."""
    try:
        with open(datei, encoding="utf-8") as f:
            t = json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(t, dict) or set(t) - {"standard", "typ", "ziel"}:
        raise ValueError("schaden: erlaubt sind nur standard, typ, ziel")
    _zahl(t.get("standard", 1), "standard")
    for art in ("typ", "ziel"):
        if not isinstance(t.get(art, {}), dict):
            raise ValueError(f"schaden: {art} ist keine Tabelle")
        for name, e in t.get(art, {}).items():
            for aktion, p in (e.items() if isinstance(e, dict) else [("", e)]):
                _zahl(p, f"{art}/{name}/{aktion}".rstrip("/"))
    return t


def unbekannte_ziele(tabelle: dict, digest: dict) -> list[str]:
    """Ziele der Tabelle, die es nicht (mehr) gibt: Tippfehler oder umbenannt."""
    return sorted(set(tabelle.get("ziel", {})) - set(digest))


def punkte(ausgefuehrt: str, digest: dict, tabelle: dict) -> float:
    """„ziel/aktion[=wert]“ (aktuator_vergleich.ausgang) -> Punkte."""
    ziel, _, voll = ausgefuehrt.partition("/")
    typ = (digest.get(ziel) or {}).get("typ")
    for eintrag in (tabelle.get("ziel", {}).get(ziel), tabelle.get("typ", {}).get(typ)):
        if isinstance(eintrag, dict):
            for k in (voll, voll.split("=")[0], "*"):
                if k in eintrag:
                    return eintrag[k]
        elif eintrag is not None:
            return eintrag
    return tabelle.get("standard", 1)


def schaden(zeilen: list[dict], digest: dict, tabelle: dict) -> float:
    return sum(punkte(z.get("laya") or "", digest, tabelle)
               for z in zeilen if z.get("laya_klasse") == "FALSCH")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    tabelle = laden()
    with open(os.path.join(_TESTSETS, "tor_train.capabilities.json"), encoding="utf-8") as f:
        caps = json.load(f)
    digest = caps["digest"]
    if unbekannte_ziele(tabelle, digest):
        print("⚠️  unbekannte Ziele in schaden.json:", ", ".join(unbekannte_ziele(tabelle, digest)))
    for pfad in sys.argv[1:]:
        with open(pfad, encoding="utf-8") as f:
            d = json.load(f)
        falsch = [z for z in d["faelle"] if z["laya_klasse"] == "FALSCH"]
        print(f"\n{os.path.basename(pfad)}: {len(falsch)} FALSCH, Schaden {schaden(falsch, digest, tabelle):g}"
              + ("" if d.get("capabilities") == caps["version"] else
                 f"  (gemessen mit {d.get('capabilities')}, Typen aus {caps['version']})"))
        for z in sorted(falsch, key=lambda z: -punkte(z["laya"], digest, tabelle)):
            print(f"  {punkte(z['laya'], digest, tabelle):4g}  {z['laya']:34s} statt {z['soll']:34s} {z['satz'][:60]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

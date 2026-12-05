#!/usr/bin/env python3
"""Nimmt der Brain für einen Küchentimer das richtige Werkzeug?

    ow-venv/bin/python -m tools.timer_werkzeug_test [--runden 3] [--satz id] [--out x.jsonl]
                                                     [--ohne-hinweis] [--chat]

Eingabe wie im Betrieb (services/openclaw.query): "🎤 [Sprecher: …] Satz",
dahinter locale.timer_hinweis, wenn timer_parser.timer_hinweis anspringt.
--ohne-hinweis lässt ihn weg (alter Stand), --chat schickt den Satz nackt,
ohne 🎤, Direktive und Hinweis — so, wie eine Telegram-Nachricht ankommt
(nur gezählt, nicht bewertet).

Anlass 2026-12-04 16:12: "Gaston? Ja. Setz noch mal einen Timer mit zehn
Minuten." ging an den Brain. Der stellte keinen Küchentimer
(``gaston-aktuator__kuechentimer``), sondern einen OpenClaw-Cron-Job
(``automations`` add, ``at`` +10 min), dessen Ablauf nur in Telegram stand —
kein Klingeln in der Küche. Der Brain sieht direkt nur 11 Werkzeuge, alles
andere über ``tool_search``; ``automations`` kennt er aus dem Systemprompt
von OpenClaw, den Küchentimer musste er suchen. Seit Oktober (Sitzungs-DB)
nahm er mal das eine, mal das andere.

Jeder Satz läuft in einer frischen Session ``agent:main:probe:<id>``, die
danach gelöscht wird (``openclaw sessions delete``, ``memory forget``, Archiv
weg). Nicht Incognito wie tools/voice_instruction_test.py: am 2026-12-04
hingen Incognito-Sessions still (kein Modellaufruf, später keine Log-Zeile),
normale Sessions antworteten in 3 s.
Ausgewertet ohne Modell:
- kuechentimer: Zeilen "[speak-server] Timer …" im Journal des Assistenten
  während des Aufrufs (jeder /timer-Aufruf schreibt eine)
- automations:  neue Jobs in ``openclaw cron list --json`` gegenüber vorher

**Die Werkzeuge sind echt.** Ein gestellter Küchentimer erscheint für einen
Augenblick auf den Senken (Tablet, Wohnzimmer-Monitor) und wird sofort mit
``loeschen *`` wieder abgeräumt; neue Cron-Jobs werden entfernt. Läuft vorher
ein echter Timer, bricht das Werkzeug ab, statt ihn zu löschen.

Sätze: wie sie beim Brain ankommen, also solche, die der feste Erkenner
(services/timer_parser.py) nicht nimmt — Frage, kein "Timer", zwei Timer,
"erinner". "erinnern" ist mehrdeutig (Erinnerung ≠ Küchentimer) und wird
nur gezählt, nicht bewertet.

"anruf" ist die Gegenprobe: eine Erinnerung ohne Kochen gehört weiter zu
``automations``, eine Regel für den Küchentimer darf sie nicht mitnehmen.

Messreihe (deepseek-v41-flash-1017, Sprecher petra, je Satz 3 Läufe)
--------------------------------------------------------------------
    2026-12-05  ohne Regel (Nulllinie)          6/12 richtig
                frage 0/3 und pizza 0/3 -> automations (jedes Mal mit
                "der Timer läuft"), ohne_wort 3/3, zwei 3/3; erinnern 3x
                automations. 5-16 s je Satz.
    2026-12-05  AGENTS.md, Voice-Abschnitt "### Küchentimer" (immer
                kuechentimer, nie automations; Erinnerung an anderes
                bleibt automations)
                                                12/12 richtig, erinnern 3x
                kuechentimer, anruf 3/3 automations (erst mit der Regel
                gemessen). 4-7 s je Timer-Satz.
                Verworfen: die Regel galt dem Wortlaut nach auch im Chat, wo
                man unterwegs sein kann (Jochen). Wieder entfernt.
    2026-12-05  locale.timer_hinweis am Brain-Weg (nur Sprache, auch
                Follow-up und Handy), kuechentimer-Beschreibung grenzt sich
                in beide Richtungen von automations ab, keine AGENTS.md-Regel
                Sprache   18/18 richtig: Timer-Sätze 12/12 kuechentimer,
                          erinnern 3x kuechentimer, anruf und truhe je 3/3
                          automations. taub (verhörtes "stell dich taub",
                          nur gezählt) 3x kuechentimer: der Hinweis macht aus
                          einer mehrdeutigen Dauer einen Küchentimer.
                Chat      (nur gezählt) frage, pizza, erinnern, anruf, truhe
                          fast nur automations (pizza 1x beide); ohne_wort
                          3x und zwei 2x kuechentimer; taub 2x automations,
                          1x Rückfrage.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voice_assistant.config import (  # noqa: E402
    _DEFAULT_TIMER_HINWEIS,
    _DEFAULT_VOICE_ERINNERUNG,
    _DEFAULT_VOICE_INSTRUCTION,
    load_profile,
)
from voice_assistant.services.timer_parser import timer_hinweis  # noqa: E402
from voice_assistant.services import openclaw  # noqa: E402
from tools.voice_instruction_test import URL, journal  # noqa: E402

TIMER_JSON = Path.home() / ".openclaw" / "workspace" / "timer.json"
MIKRO_JSON = Path.home() / ".openclaw" / "workspace" / "mikro.json"
SPRECH_SERVER = "http://127.0.0.1:18792/timer"
MIKRO_SERVER = "http://127.0.0.1:18792/mikro"

# (id, Satz, erwartet: "kuechentimer" | "automations" | None = nur zählen)
SAETZE = [
    ("frage", "Gaston, kannst du mir einen Timer auf zehn Minuten stellen?", "kuechentimer"),
    ("ohne_wort", "Gaston, stell mir bitte die Uhr auf neun Minuten.", "kuechentimer"),
    ("pizza", "Gaston, die Pizza muss zwölf Minuten in den Ofen, sag mir dann Bescheid.",
     "kuechentimer"),
    ("zwei", "Gaston, ein Timer für die Nudeln mit acht Minuten und einer für die Soße "
             "mit fünf Minuten.", "kuechentimer"),
    ("erinnern", "Gaston, erinner mich in zehn Minuten an die Nudeln.", None),
    ("anruf", "Gaston, erinner mich in zehn Minuten daran, Oma anzurufen.", "automations"),
    # aus dem Journal: der Hinweis springt an, gemeint ist kein Küchentimer
    ("truhe", "Gaston, erinnere mich bitte in einer halben Stunde an Super Frost.",
     "automations"),
    ("taub", "Gaston, stelle ich für zehn Minuten auf.", None),   # verhörtes "stell dich taub"
]


SESSIONS = Path.home() / ".openclaw" / "agents" / "main" / "sessions"


def senden(token: str, text: str, sprecher: str, hinweis: bool,
           chat: bool) -> tuple[str, str | None, dict, float]:
    """Ein Satz in einer frischen Probe-Session; Rückgabe (Session-Key, …)."""
    session = f"agent:main:probe:timer-{uuid.uuid4().hex[:8]}"
    if chat:
        body = openclaw._payload(text, session, "", True)
    else:
        eingabe = f"🎤 [Sprecher: {sprecher}] {text}"
        if hinweis and timer_hinweis(text):
            eingabe += f"\n\n{_DEFAULT_TIMER_HINWEIS}"
        body = openclaw._payload(eingabe, session, _DEFAULT_VOICE_INSTRUCTION, True,
                                 _DEFAULT_VOICE_ERINNERUNG)
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}",
                 "x-openclaw-session-key": session})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        return session, None, {"fehler": f"HTTP {e.code}"}, time.time() - t0
    except Exception as e:  # noqa: BLE001  Timeout, Verbindung
        return session, None, {"fehler": str(e)}, time.time() - t0
    teile = [c.get("text", "") for o in d.get("output", []) if o.get("type") == "message"
             for c in o.get("content", [])]
    return (session, "\n".join(t for t in teile if t).strip() or None,
            d.get("usage") or {}, time.time() - t0)


def session_loeschen(session: str) -> None:
    """Session, ihre Gedächtnisspuren und das Lösch-Archiv entfernen."""
    out = subprocess.run(["openclaw", "sessions", "delete", session, "--agent", "main", "--yes"],
                         capture_output=True, text=True, timeout=120).stdout
    subprocess.run(["openclaw", "memory", "forget", "--agent", "main", "--session", session],
                   capture_output=True, timeout=180)
    for z in out.splitlines():
        if z.startswith("Archived transcript: "):
            pfad = z.split(": ", 1)[1].strip()
            if pfad.startswith(str(SESSIONS)) and ".deleted." in pfad:
                for f in glob.glob(pfad):
                    os.remove(f)


def timer_laufen() -> list:
    try:
        return json.loads(TIMER_JSON.read_text()).get("timer") or []
    except (OSError, ValueError):
        return []


def cron_ids() -> dict[str, str]:
    out = subprocess.run(["openclaw", "cron", "list", "--json", "--all"],
                         capture_output=True, text=True, timeout=60).stdout
    d = json.loads(out[out.find("{"):])
    return {j["id"]: j.get("name", "") for j in d.get("jobs", [])}


def mikro_stumm() -> bool:
    try:
        return bool(json.loads(MIKRO_JSON.read_text()).get("stumm_von_uns"))
    except (OSError, ValueError):
        return False


def mikro_an() -> None:
    req = urllib.request.Request(
        MIKRO_SERVER, data=json.dumps({"stumm": False}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠️ Mikro wieder an: {e}")


def timer_abraeumen() -> None:
    req = urllib.request.Request(
        SPRECH_SERVER, data=json.dumps({"aktion": "loeschen", "name": "*"}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠️ Timer abräumen: {e}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runden", type=int, default=3)
    ap.add_argument("--satz", action="append")
    ap.add_argument("--sprecher", default="petra")
    ap.add_argument("--out")
    ap.add_argument("--ohne-hinweis", action="store_true")
    ap.add_argument("--chat", action="store_true")
    args = ap.parse_args()

    token = load_profile().openclaw_token
    saetze = [s for s in SAETZE if not args.satz or s[0] in args.satz]
    out = open(args.out, "a") if args.out else None
    zeilen = []
    for runde in range(args.runden):
        for sid, text, erwartet in saetze:
            if timer_laufen():
                sys.exit("Es läuft ein echter Timer — abgebrochen, nichts gelöscht.")
            if mikro_stumm():
                sys.exit("Das Mikro ist stumm — abgebrochen, nichts geändert.")
            vorher = cron_ids()
            seit = datetime.now()
            session, antwort, usage, dauer = senden(token, text, args.sprecher,
                                                    not args.ohne_hinweis, args.chat)
            time.sleep(2)
            jl = journal(seit, datetime.now())
            kt = [z.split("[speak-server] ", 1)[1] for z in jl if "[speak-server] Timer " in z]
            neu = {i: n for i, n in cron_ids().items() if i not in vorher}
            for i in neu:
                subprocess.run(["openclaw", "cron", "rm", i], capture_output=True, timeout=60)
            if kt:
                timer_abraeumen()
            stumm = mikro_stumm()
            if stumm:
                mikro_an()
            session_loeschen(session)
            weg = ("beide" if kt and neu else "kuechentimer" if kt
                   else "automations" if neu else "mikro" if stumm else "keins")
            ok = None if erwartet is None or args.chat else (weg == erwartet)
            z = {"zeit": seit.isoformat(timespec="seconds"), "runde": runde, "satz": sid,
                 "weg": weg, "ok": ok, "modus": "chat" if args.chat else
                 "ohne_hinweis" if args.ohne_hinweis else "hinweis",
                 "hinweis": not args.chat and not args.ohne_hinweis and timer_hinweis(text), "kuechentimer": kt, "automations": list(neu.values()),
                 "dauer_s": round(dauer, 1), "antwort": antwort, "usage": usage}
            zeilen.append(z)
            if out:
                out.write(json.dumps(z, ensure_ascii=False) + "\n")
                out.flush()
            print(f"{runde} {sid:10} {weg:12} {'' if ok is None else 'OK' if ok else 'FALSCH':6} "
                  f"{dauer:5.1f}s {(antwort or '')[:80]!r}", flush=True)

    print("\nSatz        kuechentimer  automations  beide  mikro  keins")
    for sid, *_ in saetze:
        w = [x["weg"] for x in zeilen if x["satz"] == sid]
        print(f"{sid:10} {w.count('kuechentimer'):13} {w.count('automations'):12} "
              f"{w.count('beide'):6} {w.count('mikro'):6} {w.count('keins'):6}")
    bew = [x for x in zeilen if x["ok"] is not None]
    print(f"\nbewertet: {sum(x['ok'] for x in bew)}/{len(bew)} richtig")


if __name__ == "__main__":
    main()

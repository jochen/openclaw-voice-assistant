#!/usr/bin/env python3
"""Trainingssaetze so schreiben, wie die STT sie schreibt: TTS -> Qwen.

Wird von tools/tor_trainset.py mit --stt aufgerufen (und damit vom
Nachtraining). Allein aufrufbar zum Ansehen:

    ow-venv/bin/python -m tools.tor_stt_varianten --probe "Schalte die Fernsehelektronik ein."

Warum
-----
Laya lernt aus Kunstsaetzen, sauber geschrieben ("Fernsehelektronik"). Im
Betrieb kommt der Text aber von Qwen, und Qwen schreibt anders: "Fernseh
elektronik", "FernsehElektronik", "Gaston schaltet ...". Am 2026-12-31 waehlte
Laya fuer genau diese Formen den Fernseher (8 von 8 im Test-Set, v10a 7 von
8). Die Antwort bis dahin waren Listen (`_schreibvarianten` mit fester
Endungsliste, `_VERHOERER`) — jede Luecke darin ist ein Fehler, den erst ein
Nutzer findet ("Elektronik" stand nicht auf der Liste). Jochen: Abhilfen zur
Laufzeit sind fuer ein Entscheidungsmodell Gebastel, es gehoert ins Training.

Der Weg ist in der Literatur als Back-Transcription bzw. ASR-Fehler-
Augmentierung beschrieben: Trainingssaetze sprechen lassen und durch den
eigenen Erkenner schicken. Dann lernt das Modell die Eigenheiten genau dieses
Erkenners, auch solche, die noch niemand bemerkt hat — ohne Liste.

Machbarkeit, gemessen 2026-12-31 (7 Piper-Stimmen, Live-Kontext):
"…Fernsehelektronik ein/aus" kam in 10 von 14 Faellen getrennt zurueck,
wie am Mikrofon; Wohnzimmerrollo und Abendlicht blieben bis auf
"schaltet"/"Dass du nach" gleich.

Was hineinkommt
---------------
Je Satz eine Stimme (fester Zufall aus dem Satz), Qwen mit demselben Kontext
wie im Betrieb (`stt.stt_kontext`). Aufgenommen wird das Transkript nur,
wenn es
  - sich vom Original unterscheidet (Satzzeichen zaehlen nicht, Gross-/
    Kleinschreibung schon: "FernsehElektronik" ist fuer das Modell ein
    anderer Text), und
  - das Label noch traegt: ist ein Ziel gelabelt, muss einer seiner Namen
    ohne Leerzeichen/Bindestrich mit Aehnlichkeit >= NAME_MIN (0,85) im Text stehen.
    Sonst kommt der Satz mit Ziel offen (ziel None) hinein, Herkunft
    "..._name_weg": das ist der Fall, in dem der Betrieb zurueckfragen soll.
Herkunft: "stt:<alte herkunft>:<stimme>".

Gemessen 2026-12-31 (capabilities 08c292b8, Test-Set 472, je zwei Seeds,
richtig/verpasst/FALSCH):
  ohne STT-Saetze (v14a/b)                   403/52/17   420/42/10
  mit, zerstoerte Namen verworfen (v15a/b)   409/39/24   427/30/15
  mit, zerstoerte Namen als Ziel offen (v16) 414/48/10   426/30/16
Je Seed gut 10 weniger verpasst, aber 5-7 mehr FALSCH, fast alle mit
verstuemmeltem Rollo-Wort ("Lohnsimmerrolle"), wo v14b zurueckfragte: Laya
sah nur Faelle mit erhaltenem Namen und lernte "es gibt immer ein Ziel".
Deshalb seither "Ziel offen" statt verwerfen. Danach kein klares Bild mehr:
Seed a besser als ohne (FALSCH 17 -> 10), Seed b schlechter (10 -> 16). Die
Streuung zwischen zwei Seeds (bis 7 FALSCH) ist groesser als die Wirkung;
deshalb im Nachtraining aus (LAYA_STT), bis die Streuung kleiner ist
(mehr Seeds, Mittel ueber Checkpoints) oder das Test-Set groesser. Nebenbefund: die getrennte
"Fernseh elektronik" traf v14b schon 12/13 (v13b 0/8) ohne jede Daten-
aenderung, nur weil das neue Ziel vdr die Zufallsfolge des Generators
verschob — es hing am Zufall, nicht an den Daten.

Zwischenspeicher
----------------
testsets/tor_stt_cache.jsonl (privat, die Saetze tragen Hausnamen):
je (Satz, Stimme) das Transkript. Ein Nachtraining rechnet nur neue Saetze.
Der Kontext aendert sich mit den capabilities nur am Rand (ein Name mehr);
deshalb nicht im Schluessel, aber mitgeschrieben.

Grenze: saubere Synthese, kein Raum, kein Fernseher im Hintergrund. Was
Qwen nur bei schlechtem Signal anders schreibt, fehlt hier noch.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import io
import json
import os
import re
import sys
import time
import wave

import numpy as np

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CACHE = os.path.join(_REPO, "testsets", "tor_stt_cache.jsonl")
_MODELLE = os.path.join(_REPO, "models", "piper")

# Lokale Piper-Stimmen: thorsten-low und sechs Sprecher von thorsten_emotional
# (2 = disgusted und 3 = drunk weggelassen: zu verzerrt fuer Befehle).
STIMMEN = [("low", "de_DE-thorsten-low.onnx", None)] + [
    (f"emo{i}", "de_DE-thorsten_emotional-medium.onnx", i) for i in (0, 1, 4, 5, 6, 7)]

NAME_MIN = 0.85      # Aehnlichkeit eines Zielnamens im Transkript (0..1); "Elektronik"
                     # fuer Fernsehelektronik ergibt 0,75, "Kuechenlich" 0,95

# Welche Herkuenfte gesprochen werden: die mit Hausnamen. MASSIVE und
# Vorlagen-Auftraege haben keine Geraetenamen, dort gaebe es nichts zu lernen.
HERKUENFTE = ("synth:befehl", "synth:ziel_ohne_schalten")


def _kurz(s: str) -> str:
    return re.sub(r"[\s\-]+", "", s.lower())


def ohne_satzzeichen(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s\-äöüÄÖÜß]", " ", s)).strip()


def name_aehnlichkeit(name: str, text: str) -> float:
    """Beste Aehnlichkeit von `name` zu einem gleich langen Stueck von `text`,
    beides ohne Leerzeichen/Bindestriche, klein. "Fernsehelektronik" in
    "schalte die Fernseh elektronik ein" -> 1,0."""
    n, t = _kurz(name), _kurz(text)
    if not n or not t:
        return 0.0
    if n in t:
        return 1.0
    best = 0.0
    for laenge in (len(n) - 2, len(n) - 1, len(n), len(n) + 1, len(n) + 2):
        if laenge <= 0 or laenge > len(t):
            continue
        for i in range(0, len(t) - laenge + 1):
            r = difflib.SequenceMatcher(None, n, t[i:i + laenge]).ratio()
            if r > best:
                best = r
    return best


def traegt_label(zeile: dict, text: str, digest: dict) -> bool:
    ziel = zeile.get("ziel")
    if not ziel:
        return True
    namen = (digest.get(ziel) or {}).get("namen") or [ziel]
    return max(name_aehnlichkeit(n, text) for n in namen) >= NAME_MIN


def stimme_fuer(satz: str, stimmen=STIMMEN) -> tuple:
    h = int(hashlib.sha1(satz.encode()).hexdigest(), 16)
    return stimmen[h % len(stimmen)]


_GELADEN: dict = {}


def synth(text: str, stimme: tuple) -> bytes:
    """Piper -> WAV 16 kHz mono 16 bit, wie das Mikrofon liefert. Das Modell
    bleibt geladen: ueber das Kommandozeilen-piper kostete jeder Satz ~1 s
    nur fuer das Laden (3300 Saetze > 1 h)."""
    from piper import PiperVoice, SynthesisConfig
    _, modell, sprecher = stimme
    if modell not in _GELADEN:
        _GELADEN[modell] = PiperVoice.load(os.path.join(_MODELLE, modell))
    stimme_ = _GELADEN[modell]
    teile = list(stimme_.synthesize(text, SynthesisConfig(speaker_id=sprecher)))
    sr = teile[0].sample_rate
    x = np.concatenate([c.audio_int16_array for c in teile]).astype(np.float32)
    n = int(len(x) * 16000 / sr)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.int16)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(y.tobytes())
    return b.getvalue()


class Cache:
    def __init__(self, pfad: str = _CACHE) -> None:
        self.pfad = pfad
        self.d: dict[tuple[str, str], str] = {}
        if os.path.exists(pfad):
            for l in open(pfad, encoding="utf-8"):
                if l.strip():
                    z = json.loads(l)
                    self.d[(z["satz"], z["stimme"])] = z["text"]

    def get(self, satz: str, stimme: str) -> str | None:
        return self.d.get((satz, stimme))

    def put(self, satz: str, stimme: str, text: str, kontext_version: str | None) -> None:
        self.d[(satz, stimme)] = text
        with open(self.pfad, "a", encoding="utf-8") as o:
            o.write(json.dumps({"satz": satz, "stimme": stimme, "text": text,
                                "capabilities": kontext_version,
                                "ts": time.strftime("%Y-%m-%dT%H:%M:%S")},
                               ensure_ascii=False) + "\n")


def varianten(zeilen: list[dict], digest: dict, erkennen, cache: Cache,
              kontext_version: str | None = None, sprechen=synth,
              stimmen=STIMMEN, melden=print) -> tuple[list[dict], dict]:
    """Zu jeder passenden Zeile die STT-Fassung. `erkennen(wav) -> str|None`.
    Gibt (neue Zeilen, Zaehler) zurueck; die alten bleiben unberuehrt."""
    neu, z = [], {"gesprochen": 0, "aus_cache": 0, "gleich": 0, "ohne_label": 0,
                  "leer": 0, "neu": 0, "fehler": 0}
    kandidaten = [x for x in zeilen if x.get("herkunft", "").startswith(HERKUENFTE)]
    t0 = time.time()
    for i, x in enumerate(kandidaten):
        st = stimme_fuer(x["satz"], stimmen)
        text = cache.get(x["satz"], st[0])
        if text is None:
            try:
                text = erkennen(sprechen(x["satz"], st)) or ""
            except Exception as exc:          # ein Satz darf den Lauf nicht kippen
                z["fehler"] += 1
                if z["fehler"] <= 3:
                    melden(f"  STT-Variante fehlgeschlagen ({x['satz']!r}): {exc}")
                if z["fehler"] >= 20 and z["gesprochen"] == 0:
                    melden("  zu viele Fehler, STT-Varianten abgebrochen")
                    break
                continue
            cache.put(x["satz"], st[0], text, kontext_version)
            z["gesprochen"] += 1
        else:
            z["aus_cache"] += 1
        if (i + 1) % 500 == 0:
            melden(f"  STT-Varianten {i + 1}/{len(kandidaten)} ({time.time() - t0:.0f} s)")
        if not text.strip():
            z["leer"] += 1
            continue
        if ohne_satzzeichen(text) == ohne_satzzeichen(x["satz"]):
            z["gleich"] += 1
            continue
        if not traegt_label(x, text, digest):
            # Name zerstoert: genau der Fall, in dem der Betrieb zurueckfragen
            # soll. Als "Ziel offen" lernen statt wegwerfen (v15, 2026-12-31).
            z["ohne_label"] += 1
            neu.append({**x, "satz": text, "ziel": None,
                        "herkunft": f"stt:{x['herkunft']}_name_weg:{st[0]}"})
            continue
        neu.append({**x, "satz": text, "herkunft": f"stt:{x['herkunft']}:{st[0]}"})
        z["neu"] += 1
    return neu, z


def qwen_erkenner(profil, akt):
    """Erkenner wie im Betrieb: Qwen mit Live-Kontext und fester Sprache."""
    from voice_assistant.services.stt import LlamaCppAsrStt, stt_kontext, ist_kontext_leck
    kontext = stt_kontext(akt.ziele, profil.wakewords[0].bundle) if profil.stt_llamacpp_kontext else None
    stt = LlamaCppAsrStt(profil.stt_llamacpp_url, sprache=profil.stt_llamacpp_sprache or None,
                         timeout=30)

    def erkennen(wav: bytes) -> str:
        text = stt._anfrage(wav, kontext, 30)
        if ist_kontext_leck(text, kontext):
            text = stt._anfrage(wav, None, 30)
        return text
    return erkennen


def main() -> int:
    if os.path.realpath(sys.executable) != os.path.realpath(os.path.join(_REPO, "ow-venv", "bin", "python")):
        os.execv(os.path.join(_REPO, "ow-venv", "bin", "python"),
                 [sys.executable, "-m", "tools.tor_stt_varianten", *sys.argv[1:]])
    sys.path.insert(0, _REPO)
    from voice_assistant.config import load_profile
    from voice_assistant.services.actuator import Actuator
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--probe", nargs="+", required=True, help="Saetze, jede Stimme einmal")
    args = ap.parse_args()
    profil = load_profile()
    akt = Actuator(profil.actuator)
    if not akt.refresh():
        print("capabilities-refresh fehlgeschlagen")
        return 2
    erkennen = qwen_erkenner(profil, akt)
    for s in args.probe:
        for st in STIMMEN:
            print(f"{st[0]:6s} {s} -> {erkennen(synth(s, st))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Mehrere Laya-Checkpoints zu einem mitteln („Model Soup“, Wortsman et al. 2022).

    ~/laya-test/venv/bin/python tools/laya_suppe.py --aus ~/laya-modelle/aktuator-v17s \\
        ~/laya-modelle/aktuator-v17a ~/laya-modelle/aktuator-v17b ~/laya-modelle/aktuator-v17c

Warum: zwei Seeds mit denselben Daten liegen bis zu 7 Fehlschaltungen
auseinander, und die Fehlschaltungen wandern (LAYA_TRAINING.md, Abschnitt 10).
Gemittelte Gewichte kosten im Betrieb nichts extra, anders als ein Ensemble,
für das die 8-GB-Karte keinen Platz hat (der Encoder wird mittrainiert, jedes
Modell braucht 1,8 GB).

Das geht nur, weil alle Läufe vom selben Startpunkt kommen: Encoder UND Kopf
werden aus der Basis geladen (load_state_dict strict), der Seed ändert nur
Reihenfolge, Optionen-Mischung und den zurückgehaltenen Teil. Checkpoints
verschiedener capabilities-Versionen oder Basis-Revisionen werden abgelehnt.

Die Temperaturen sind das Mittel der Zutaten (kein neuer Fit: jede Zutat hat
einen anderen zurückgehaltenen Teil, und ein gemeinsamer fehlt hier).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--aus", required=True)
    ap.add_argument("zutaten", nargs="+")
    a = ap.parse_args()
    if len(a.zutaten) < 2:
        sys.exit("mindestens zwei Checkpoints")
    import torch
    from safetensors.torch import load_file, save_file

    cfgs = [json.load(open(os.path.join(z, "rl_agent_config.json"))) for z in a.zutaten]
    for schluessel in ("capabilities", "fragen_variante"):
        werte = {c.get(schluessel) for c in cfgs}
        if len(werte) > 1:
            sys.exit(f"{schluessel} unterschiedlich: {werte}")
    rev = {c.get("training", {}).get("basis_revision") for c in cfgs}
    if len(rev) > 1:
        sys.exit(f"basis_revision unterschiedlich: {rev}")

    summe: dict[str, torch.Tensor] = {}
    for z in a.zutaten:
        for k, v in load_file(os.path.join(z, "model.safetensors")).items():
            summe[k] = summe[k] + v.float() if k in summe else v.float()
    n = len(a.zutaten)
    os.makedirs(a.aus, exist_ok=True)
    save_file({k: (v / n).half().contiguous() for k, v in summe.items()},
              os.path.join(a.aus, "model.safetensors"))
    for d in ("encoder", "tokenizer"):
        shutil.copytree(os.path.join(a.zutaten[0], d), os.path.join(a.aus, d), dirs_exist_ok=True)
    cfg = cfgs[0]
    cfg["temperature"] = [sum(c["temperature"][i] for c in cfgs) / n
                          for i in range(len(cfg["temperature"]))]
    cfg["training"] = dict(cfg["training"], suppe=[os.path.basename(z.rstrip("/"))
                                                   for z in a.zutaten],
                           seed=[c["training"].get("seed") for c in cfgs])
    json.dump(cfg, open(os.path.join(a.aus, "rl_agent_config.json"), "w"), indent=2,
              ensure_ascii=False)
    print(f"gespeichert: {a.aus} ({n} Zutaten, Temperaturen {cfg['temperature']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Dieses Repo ist öffentlich — die READMEs sind die Vorlage für Fremde

`origin` ist ein öffentliches GitHub-Repo. `README.md` (englisch) und
`README.de.md` (deutsch) sind **inhaltlich parallel** und richten sich an
Leute mit anderer Hardware, anderen Geräten und anderer Sprache. Wer eine der
beiden ändert, ändert die andere mit — sonst driften sie auseinander und eine
von beiden wird still falsch.

**Verhaltensregeln aus der ausgerollten `~/.openclaw/workspace/AGENTS.md` sind
in der Voice-Sektion der READMEs gespiegelt** (dort neutral formuliert, ohne
Haus-Spezifika). Diese Spiegelung wird regelmäßig vergessen. Am 2026-08-01
kostete das konkret: die AGENTS.md wurde repariert, die READMEs trugen die
kaputte Regel als öffentliche Vorlage weiter — ausgerechnet die Fassung, die
Fremde übernehmen. Wer am Prompt-Verhalten etwas ändert, prüft beide Seiten.

Was hier **nie** hineingehört: Tokens, Ziel-ids dieser Installation
(`kuechenrollo_links` &c. — die sind je Haus andere), Hostnamen/IPs des
eigenen Netzes, Familien-Stimmproben (`models/wakewords/*/samples/`, eigenes
privates Repo).

## Private Daten: ein eigenes Repo neben diesem

Alles, was Stimmen, Namen oder den Alltag dieses Haushalts enthält, liegt seit
2026-10-10 in **einem** privaten Git-Repo, `~/gaston-privat` (Remote auf dem
eigenen GitLab, nie GitHub). Die gewohnten Pfade sind Symlinks dorthin, der
Code merkt nichts davon:

| Pfad | im Daten-Repo |
|---|---|
| `testsets/` | `testsets/` (gelabelte Sätze, Timer-Aufnahmen, Trainingsdaten) |
| `models/wakewords/gaston/samples/` | `wakeword/gaston/` |
| `~/.openclaw/workspace/voice/corpus/` | `voice/corpus/` (gesicherte Wake-Clips) |
| `~/.openclaw/workspace/voice/corpus_sprecher/` | `voice/corpus_sprecher/` |
| `~/.openclaw/workspace/voice/speakers/` | `voice/speakers/` (Referenzstimmen) |
| `~/.openclaw/workspace/wake_review.jsonl` | `wakeword/wake_review.jsonl` (Ohr-Urteile, seit 2026-10-31) |

In `.gitignore` stehen diese Pfade deshalb **ohne** Schrägstrich am Ende: ein
Muster `testsets/` passt nur auf echte Verzeichnisse, ein Symlink stünde sonst
als neue Datei im öffentlichen Repo. Neues privates Material kommt dorthin und
nicht in dieses Repo. Commits macht dort, wer etwas ändert
(`tools/laya_nachtraining.py` committet `testsets/` selbst). Neu
Aufgenommenes in `voice/` bleibt untracked, bis jemand es committet.

## Running the Assistant

```bash
ow-venv/bin/python -m voice_assistant
```

The entry point (`voice_assistant/__main__.py`) self-reinvokes with the project venv
Python (`<repo>/ow-venv/bin/python`, aus dem Dateipfad abgeleitet) on startup if not
already running inside it. Der frühere separate venv `~/ow-venv` wurde aufgelöst — alle Pakete
liegen jetzt im Projekt-venv (`pip install` immer via `ow-venv/bin/python -m pip`).

Override the profile: `GASTON_PROFILE=openclaw python -m voice_assistant`

Im Regelbetrieb läuft er als User-Unit, nicht von Hand:

```bash
systemctl --user restart openclaw-voice-assist.service
journalctl --user -fu openclaw-voice-assist.service
```

Der Mic-Stream ist exklusiv — wer den Assistenten von Hand startet oder
Aufnahmen macht (`wakeword_studio record`), stoppt vorher die Unit.

Das kleine Klassifikations-LLM des Aktuators und die Speaches-Container
liegen in einem eigenen Repo (`openclaw-voice-stack`, compose je Host,
`restart: unless-stopped`) — nicht hier.

**`unless-stopped` allein startet bei rootless Podman nach einem Reboot
nichts.** Das macht nur `podman-restart.service`, und der startet von Haus
aus nur `restart=always`. Bis 2026-10-06 war er aus: nach dem Boot am
2026-07-24 liefen die Container erst ab 07-30, von Hand aus tmux-Fenstern
gestartet — und ihre Port-Weiterleitungen hingen seither an diesen Fenstern
(siehe „Dienst-Wächter"). Seit 2026-10-06 auf dem Assistenz-Rechner:
`podman-restart.service` aktiv, mit Drop-in
`~/.config/systemd/user/podman-restart.service.d/unless-stopped.conf`, das
`~/.local/bin/podman-start-unless-stopped` aufruft. Das startet jeden
`unless-stopped`-Container im eigenen Scope — **außer** absichtlich
gestoppten (`StoppedByUser=true`, z. B. die alte `llamacpp-gemma` auf der
3060 Ti, die sonst den Grafikspeicher von Qwen/Laya/Speaches belegte).
`ExecStop` bewusst nicht erweitert: ein `podman stop` beim Herunterfahren
setzte `StoppedByUser=true`, und beim nächsten Boot bliebe alles aus. Einen
Container von Hand starten: über `services/container.py` oder
`systemd-run --user --scope podman start …`, nie direkt. Einen Container
dauerhaft aus haben: `podman stop` (setzt `StoppedByUser`), nicht `kill`.
Nicht dabei, weil `restart: no`: `paperless-https`, `speaches-warmup`,
`mood-warmup` — die laufen nach einem Reboot nicht von selbst.
Geprüft mit einem Wegwerf-Container (erzeugt, nie gestartet → gestartet,
Port im eigenen Scope). **Erster echter Reboot 2026-11-08 08:50:** alles kam
hoch, aber auch die alte `llamacpp-gemma` (3060 Ti, Port 8090): sie stand auf
`StoppedByUser=false`, war also nie per `podman stop` aus. Sie nahm 2,9 GB,
Laya fiel per CUDA-OOM auf die CPU und lief in jedem Turn in den Timeout
(Gemma entschied, still bis auf `Laya fiel aus` im Journal). Jetzt per
`podman stop` aus (`StoppedByUser=true`). Nach einem Reboot prüfen:
`/health` von Laya muss `"device":"cuda"` sagen.

Der alte Monolith `voice_assistant.py` wurde in ein Package refaktoriert und
liegt übergangsweise als `voice_assistant_legacy.py` weiter im Repo (zum
Nachschlagen bei Regressions). Nicht starten.

## Architecture

Python-Package `voice_assistant/` — Pipeline bleibt inhaltlich identisch zum
alten Skript:

```
AudioSource (ALSA | ReSpeaker via ESPHome) → WakewordEngine
  → WebRTC VAD + recording
  → STT (Speaches, fallback: faster-whisper local)
  → Voice-Aktuator: Schaltbefehl? → lokal ausführen (~0,5 s), Rest der Kette entfällt
  → Confirmation TTS in parallel thread ("Ich habe verstanden: ...")
  → POST /v1/responses to OpenClaw (vollständiger Agentic Loop, SSE-Streaming;
    non-streaming Fallback)
  → Antwort satzweise via TTS (Speaches, fallback: Piper) über AudioSink
  → Telegram notification

  Quer dazu: Barge-in ("Stopp Gaston") bricht den laufenden Turn ab —
  Wiedergabe, Denk-Phrasen, OpenClaw-Run, Spiegel, Follow-up (optional).
```

### Package-Struktur

```
voice_assistant/
  __main__.py            entry: python -m voice_assistant (venv-Re-Exec)
  assistant.py           run() — Hauptloop + State-Machine
  state.py               STATE_*, tts_lock, reply_done_event, TurnControl
  bargein.py             Abbruch mitten im Turn ("Stopp Gaston")
  wake_gate.py           Score-Gate, geteilt von Wakeword und Barge-in
  umgebung.py            Umgebungspegel: im Lärm strenger (Experiment)
  config.py              Profile-Dataclass + YAML-Loader (alt + neu)
  workers.py             Workers: start_stt, start_confirmation, start_openclaw_turn
  mcp_actuator.py        stdio-MCP-Server: haus_ziele/haus_schalten für den Brain
  audio/
    base.py              AudioSource/AudioSink Protocols
    alsa.py              PyAudio + aplay
    respeaker.py         ESPHome Native API (ReSpeaker; mit satellit=True auch Ava)
    satellit.py          Handy-Satelliten: Turn gehört dem Gerät, das ihn auslöst
    satellit_musik.py    Musik am Handy: Raum-Stream auf Avas Medien-Player
  wakeword/
    base.py              WakewordEngine Protocol
    openwakeword_engine.py
    respeaker.py         micro_wakeword vom ESP (Stub — Schritt 2)
  services/
    actuator.py          Voice-Aktuator: Schaltbefehle lokal statt via Brain
    laya_intent.py       Laya-Fragen (Tor/Ziel/Aktion), Wert-Leser, -> Intent (nur stdlib)
    aktuator_schatten.py Schattenbetrieb: zweiter Klassifikator urteilt mit, schaltet nie
    aktuator_und.py      Doppelbefehle mit „und“ zerlegen, jeder Teil einzeln
    leds.py              WledLeds + RespeakerRing + LedDirector
    telegram.py
    speaches.py          SpeachesState + Start-Check
    speaker_state.py     current_speaker.json — Grundlage der Sprecher-Schranke
    stt.py               SpeachesStt + LocalWhisperStt + SttPipeline
    tts.py               SpeachesTts + Piper + ReplySpeaker + ThinkingWorker
    openclaw.py          /v1/responses Client
    dienstwaechter.py    Ausfall der Dienste melden, lokale Container neu starten
    musik_ducking.py     Musik leiser während eines Turns (lms-voice-bridge)
    container.py         Podman-Container im eigenen Scope starten (rootlessport-Falle)
    timer_parser.py      Timer-Befehle fest aus dem Transkript (ohne Modell)
    kuechentimer.py      Küchentimer: Zustand, Ablauf, Senken (TIMER_INTERFACE.md)
    mikro_parser.py      „stell dich taub“ fest aus dem Transkript (ohne Modell)
    mikro_stumm.py       Mute des XVF3800 mit Zeitgrenze (Sprache, MQTT, Brain)
```

### Wakeword-Studio-CLI (`wakeword_studio/`)

Eigenes Package neben `voice_assistant/`, gleicher venv-Re-Exec:

```bash
python -m wakeword_studio record --speaker <name>   # Phase A: geführte echte Aufnahmen
python -m wakeword_studio score [--bundle gaston]   # Test-Set gegen Modell scoren
```

`record` stoppt die User-Unit `openclaw-voice-assist.service` (Mic-Stream ist
exklusiv), nimmt geführt Takes über den Profil-Mic-Pfad auf, scored jeden Take
sofort mit Live-Trigger-Semantik (Streak ≥ 3 über Threshold, 1-Frame-Gap) und
startet den Service danach wieder. Ablage in
`models/wakewords/<bundle>/samples/<sprecher>/` — ein Symlink ins private
Daten-Repo (Familienstimmen, nie auf GitHub; siehe „Private Daten“ unten).

Training: **`WAKEWORD_TRAINING.md`** (englisch, deutsch `.de.md`, parallel halten wie die READMEs;
erstes Modell und Kreislauf, Befehle, Fallen), dazu der Skill
`.claude/skills/wakeword-training/` für Fremde mit eigenem Agenten. Skripte:
`gpu_einrichten.sh`, `clips_erzeugen.py` und
`wakeword_studio/train_runde.py`, das auf dem GPU-Rechner im venv von
openWakeWord läuft (nicht im `ow-venv`). Rezepte und Läufe dort parallel,
je Lauf ein eigener `output_dir`. `WAKEWORD_PROCESS.md` ist das Messtagebuch
dazu, aktueller Stand oben.

## Voice-Aktuator (optional, pro Profil)

Schaltbefehle („Mach das Küchenlicht an") werden direkt nach der STT von einem
kleinen lokalen LLM zu einem JSON-Intent geformt und über zwei HTTP-Endpunkte
ausgeführt — der Brain wird dabei übersprungen (~0,5 s statt mehrerer Sekunden).
Ist der Satz kein Schaltbefehl, läuft alles unverändert weiter zum Brain.

**Nur bei direkter Erstansprache** (Wakewort) oder als Antwort auf die eigene
Klärungs-Rückfrage (`unklar_round`) — **nie in einer Follow-up-Runde** nach
einer Brain-Antwort (`followup_round > 0`) und **nie per Barge-in**
(`war_bargein`; ein Barge-in ist zum Abbrechen da, nicht zum Schalten). Seit
2026-09-23: in einer Follow-up-Runde wurde „…den gesamten Kalender bitte
komplett sperren" (STT: „Callsender") als `rollostop/starten` ausgeführt.

**Eine Rückfrage, dann der Brain (seit 2026-10-10).** Ist die Antwort auf
die Rückfrage wieder unklar oder gar kein Befehl, geht sie an den Brain, mit
erstem Satz und Grund als Hinweis (`locale.unklar_hinweis`). Vorher endete es
mit „wieder nicht verstanden“. Achtung im Code: der Unklar-Zweig darf den
Sprecher dann NICHT per `_sprecher_nachtragen` abholen, die Queue gibt ihn nur
einmal her, und der Brain-Weg wartet selbst darauf. Regel A vergleicht nach
Kürzen von Buchstaben-Dreiern („Küchenrolllos“ aus der STT). Tests:
`tests/test_unklar_brain.py`, `tests/test_actuator_verdict.py`.

**Torfrage davor (`tor_enabled`, seit 2026-09-23 im Live-Test).** Dasselbe
Gemma beantwortet zuerst nur „will der Sprecher etwas schalten? ja/nein"
(`Actuator.tor()`, Prompt `config._DEFAULT_ACTUATOR_TOR_PROMPT`). Nein oder
Ausfall → Brain. Gemessen auf 182 Sätzen (Testset + echte Turns): ohne Tor 3
Falsch-Schaltungen, mit Tor 0 — Preis: 16 von 86 Kommandos übersehen, die
dann langsam über den Brain gehen. **P(ja) wird geloggt, entscheidet aber
nicht:** bei Gemma ist sie nicht kalibriert (die übersehenen Kommandos haben
fast alle P(ja) < 0,01). Jede Tor-Entscheidung steht in
`~/.openclaw/workspace/actuator_tor.log` — bewusst nicht in
`actuator_turns.log`, der Überwacher meldet dort jede Zeile, die nicht
„ausgefuehrt" ist. Der Tor-Platz ist für ein kalibriertes Entscheidungsmodell
gedacht (Laya o. ä., siehe MemPalace), Gemma hält ihn warm.
Messen gegen `tools/actuator_tor_test.py` — Set (334 echte Sätze, von Hand
gelabelt) in `testsets/` (Symlink ins private Daten-Repo). Nulllinie
Gemma 2026-09-28: 305 richtig / 24 übersehen (8 mit Ziel) / 1 FALSCH, 21 der
24 übersehenen mit P(ja) < 0,01. Das ist die Zahl, die ein Kandidat schlagen
muss.

**Zwei Klassifikator-Ketten: Gemma und Laya (`laya_url`, `klassifikator`).**
Laya (Encoder + Entscheidungskopf, kein Text) beantwortet Tor, Ziel und
Aktion; den Wert liest `laya_intent.lese_wert` aus dem Satz. Beide Ketten
enden in denselben `_mehrzahl_gruppe()` und `verdict()`
(`services/aktuator_schatten.py`). `klassifikator` (Default `gemma`) sagt, wer
entscheidet; die andere läuft im Schatten nach der echten Entscheidung im
eigenen Thread, **schaltet nie** und schreibt nach `actuator_schatten.log`.
Entscheidet Laya und fällt aus, entscheidet Gemma im selben Turn — damit ist
ein gestoppter Laya-Container (jedes Training) harmlos. Laya-Regeln, die
Gemma nicht hat: Tor ja + kein Gerät → Rückfrage (`laya_rueckfrage`,
Jochen 2026-10-01), `setzen` ohne Zahl → Rückfrage. Tests
`tests/test_aktuator_schatten.py`. Kette: `tools/tor_trainset.py` →
`tools/laya_aktuator_train.py` (eigener venv mit torch, nicht `ow-venv`;
Checkpoint nach `~/laya-modelle/`, gehört zu genau einer capabilities-Version)
→ Container `laya` in `openclaw-voice-stack` (`LAYA_CKPT`). Messen:
`tools/aktuator_vergleich.py` (Test-Set oder `--schatten`). Stand und Zahlen:
`LAYA_TRAINING.md`, Abschnitt „Stand". **Checkpoint-Version gegen
Live-Version (seit 2026-10-06):** `/health` des Containers trägt
`checkpoint.capabilities`, `aktuator_schatten.pruefe_checkpoint` meldet eine
Abweichung (Journal + Argus-Gruppe), `tools/laya_nachtraining.py`
(`laya-nachtraining.timer`, 3:00) trainiert dann neu und schaltet nur hinter
Schranken um. **Seit 2026-10-10 zuerst auf einem
Fern-Rechner** (`LAYA_FERN`, `tools/laya_fern.py`,
`laya-nachtraining-fern.timer` alle 5 min, startet erst nach 10 min Ruhe der
capabilities): daheim fällt dabei nichts aus, die Basis-Revision von daheim
wird mitgegeben, die Karten werden beim Torwart dort reserviert
(`LAYA_FERN_TORWART`, seit 2026-12-07; vorher wurde der LLM-Container
gestoppt, seit dem Umbau dort der falsche), und die Daten
dort werden nach dem Lauf gelöscht. Der 3:00-Lauf daheim bleibt der
Rückfall. Gut zu wissen: neue `namen` wirken bei Laya sofort, auch ohne
Nachtraining, weil sie bei jeder Anfrage als Optionen mitgehen
(`laya_intent.ziel_frage`). `schatten_url` (der Name vom
2026-09-29) wird als alter Name von `laya_url` weiter gelesen.
**Wer das Training anfasst oder automatisiert, liest `LAYA_TRAINING.md`** —
Ablauf, die Fallen der ersten Läufe (OOM, Training verdrängt Speaches, torch-CPU-Fassung, HTTP 500
ohne gcc, Ausfälle als Ergebnis gezählt, …) und was eine Automatisierung
davon abfangen muss. Dort auch der Stand des Schattenvergleichs.

**Die Klassifikation antwortet in kompaktem JSON** (GBNF-Grammatik,
`_intent_grammatik`) statt über `response_format`: das ließ Gemma Leerraum
frei, und sie rückte das JSON ein — 52 statt 29 Token, doppelte Latenz, kein
Informationsgewinn. Reine Zeilenformate (6 Token) wurden gemessen und
verworfen: ohne das Feld `ist_kommando` schaltet das Modell Gerede („Ja,
ja." → Rollo auf). Und: die Grammatik schränkt Aktionen bewusst NICHT pro
Ziel ein — bei Kauderwelsch wählt das Modell oft eine ungültige Kombination,
die `verdict()` abfängt; eine strengere Grammatik nähme dieses Netz weg.

**Gemma läuft auf der Vega-iGPU** (`llamacpp-gemma-vega`, Port 8091, in
`openclaw-voice-stack`), damit die 3060 Ti frei wird. Etwa 5× langsamer pro
Token als die 3060 Ti; im Wechsel Tor → Klassifikation gemessen: Tor ~0,4 s,
Kommando gesamt ~1,8 s. Der Kaltstart je Prompt kostet 8–12 s — deshalb wärmt
`Actuator.aufwaermen()` nach jedem refresh aus start/MQTT/Poll vor (nicht aus
`refresh()` selbst, sonst messen die Werkzeuge gegen einen Aufwärm-Aufruf).
Offline-Tests: `tests/test_actuator_tor.py`.

Aktiviert wird er per Profil-Block `actuator:` (Default `enabled: false` — ohne
den Block verhält sich ein Profil wie vor dem Einbau). In dieser Installation
liegt die ausführende Seite auf Node-RED (noderedpi4), **das ist aber keine
Voraussetzung**.

Der System-Prompt des Klassifikations-LLM steht als `actuator.system_prompt`
in der Profil-Config (Default: `config.py:_DEFAULT_ACTUATOR_PROMPT`, deutsch).
Er ist die einzige sprachabhängige Stelle des Projekts — für Englisch wird er
dort ersetzt, der Code selbst enthält keine einzige feste Ziel-id. Ziel-Liste,
Kontrast-Beispiele und die Regel für Geräte-Mehrzahl ohne Raumangabe werden bei
jedem `refresh()` aus `/capabilities` erzeugt und über die Platzhalter
`{ziel_liste}`, `{kontrast}`, `{gruppen_regel}` eingesetzt.

**Prompt-Änderungen nur gegen `tools/actuator_grammar_test.py`.** Das Test-Set
liegt im Repo, weil eine frühere Messung ("20/20") nur in einem Scratchpad
stand und einen Tag später weder reproduzierbar noch gültig war. Wiederholen
nach jeder Änderung an den capabilities — die Zahl gilt immer nur für eine
capabilities-Version. Stand: **31/32 bei capabilities `70866bd6`** (2026-10-04; der Durchfaller ist der bekannte Kipper „Rollo auf 70%“), Messreihe
im Docstring des Werkzeugs.

**Ein Gruppen-Ziel braucht seinen Beleg im Satz (Regel A, 2026-08-02).** Wählt
das Klassifikations-Modell eine Gruppe, muss das Gruppenwort auch gesagt
worden sein — sonst Rückfrage statt Schalten. Die Belege entstehen bei jedem
`refresh()` aus den `namen` der Gruppe, im Code steht keine id.

Daraus folgt eine Pflicht bei der Datenpflege: **eine Gruppe braucht alle
Formen, in denen Menschen sie aussprechen** (`["Küchenrollos", "die Rollos in
der Küche", "alle Rollos in der Küche"]`), nicht nur ihr Kompositum. Mit
einem einzigen Namen lehnt Regel A völlig legitime Sätze ab — gemessen, siehe
die Messreihe. Zweites Werkzeug dafür: `tools/gruppenbeleg_replay.py` spielt
die Regel über die echten Turns in `actuator_turns.log`.

**Doppelbefehle mit „und“ (`services/aktuator_und.py`, seit 2026-10-19).**
Der Aktuator bildet einen Intent je Satz und mischte bei „…Küchenlicht aus und
das Flurlicht an“ Ziel und Aktion der Hälften (Flurlicht aus). Jetzt zerlegt
`zerlegen()` fest (an „und“, Komma, Satzende; Aktion vom Ende des nächsten
Teils geliehen: „Tischlicht und Sofalicht aus“), jeder Teil geht durch
`aktuator_schatten.entscheiden`. Geschaltet wird nur, wenn alle Teile
ausführbar sind und kein Ziel doppelt ist, sonst der ganze Satz an den Brain
(nie als ein Satz an den Klassifikator). „wenn“, „nicht“, Zeitangaben → Brain.
Gesperrt wie der Aktuator (kein Follow-up, kein Barge-in). Kein Schatten für
zerlegte Sätze. Jeder Teil steht als eigene Zeile in `actuator_turns.log`
(`teil`, `satz`), jede Zerlegung in `actuator_und.log`. Will die Gegenstelle
bei einem Teil eine Bestätigung, kommt die Rückfrage nach den anderen.
**Regeländerungen nur gegen `tools/aktuator_und_test.py`** (Set privat in
`testsets/aktuator_und/`: aus dem Tor-Set geklebt plus handgeschrieben;
`--einzel` prüft, dass das Tor-Set nicht schlechter wird). Zahlen im
Docstring. Tests: `tests/test_aktuator_und.py`.

**Gewohnheiten statt Rückfrage (`gewohnheiten:`, seit 2026-10-31, Experiment,
auf main seit 2026-11-01).** Anlass 2026-10-30 07:19: „Gaston, mach die
Rollos auf“ — Laya: `auf`, kein Ziel, Rückfrage des Aktuators, danach noch eine
des Brains; morgens war an 30 von 30 Tagen „alle Rollos“ gemeint.
`services/gewohnheiten.py` liest eine Nachschlag-Tabelle, die ein anderer
Agent (Hauswacht) aus der Schaltgeschichte rechnet (`datei`, Schema-Version
geprüft, höchstens `max_alter_tage` alt). Der enge Fall: unklar, kein Ziel
oder eine unbelegte Gruppe, ein Wort beginnt mit dem Gerätewort („Rollos“,
nicht „Küchenrollos“), Aktion und Uhrzeitfenster passen, Konfidenz ≥ 0,8
(geschätzt, nicht gemessen; Jochen hätte 0,7 gesagt), ≥ 10 Tage, nur
Erst-Turn. Dann keine Rückfrage, der Satz geht mit
`locale.gewohnheit_hinweis` an den Brain, der die Gruppe mit
`ziel_erschlossen=true` schaltet und ansagt (Jochen: „Rückfrage weg, direkt
schalten mit Ansage, erst der enge Fall“). Das Feld sorgt dafür, dass solche
Schaltungen die Gewohnheit nicht selbst bestätigen (ACTUATOR_INTERFACE.md).
Ein Brain-Test (fester Session-Key, Incognito hing an diesem Tag) schaltete
die Gruppe mit dem Feld in 12 s; mit dem Satz zum zweiten Mal in derselben
Session schob er ein Rollo außerhalb der Gruppe einzeln nach, daher der letzte Satz des
Hinweises. Log: `📅 Gewohnheit` im Journal, `gewohnheit` in
`actuator_turns.log` und `wake_events.log`. Tests: `tests/test_gewohnheiten.py`.

**Wer den Aktuator in einer anderen Umgebung betreibt oder die Gegenstelle neu
implementiert, liest `ACTUATOR_INTERFACE.md`** — dort steht der vollständige
Vertrag beider Endpunkte samt Begründung jeder Design-Entscheidung, eine
Mindest-Implementierung und eine Abnahme-Prüfung. Entstehungsgeschichte und
Messungen: `ACTUATOR_V1_PLAN.md`.

Turns, die der Aktuator selbst erledigt, sieht der Brain nicht — sie landen
deshalb in `~/.openclaw/workspace/actuator_turns.log` (Rohmaterial für den
Überwacher). Bewusst nicht in Telegram und nicht in der Haus-Session.

### Überwacher Stufe 1 (nur LESEN + MELDEN)

`tools/actuator_watch.py` — CLI-Tool, liest `actuator_turns.log` und erkennt
Diskrepanzen (EXEC_DIFFERS, STATUS_PROBLEM). Dedupliziert via
`actuator_watch.jsonl`. Siehe `tools/wake_triage.py` für den Stil.

`voice_assistant/services/watcher.py` — Daemon-Threads im
Voice-Assistant. Semantische Prüfung via LLM (OpenAI-kompatibles API): passt
das Transkript zum Intent? LLM_MISMATCH und EXEC_DIFFERS gehen in eine
separate Telegram-Gruppe (nicht den Voice-Spiegel). STATUS_PROBLEM bleibt im
JSONL-Archiv, nicht in Telegram (zu laut). Timeout 30s + 1 Retry.

**Taktung (seit 2026-11-01, Jochen; vorher jeder Turn sofort).** Anlass:
Laya schaltete am 2026-11-01 13:12 automatisch auf v9a um, und Argus war
seit der Abschaltung von glm-5-2 beim Anbieter tot (HTTP 400 je Turn). Jochen
wollte Argus erst ganz entfernen, weil kaum noch Meldungen kamen; gehalten
hat ihn das automatische Nachtraining. Drei Wege (`Overseer`):
- **sofort bei Uneinigkeit** Laya↔Gemma-Schatten
  (`aktuator_schatten.schatten_uneinig`, wartet ≤ 15 s auf den Schatten).
  Oktober nachgerechnet: 5 von 7 Meldungen lagen dort, ~17 Turns/Monat.
  **Deshalb bleibt Gemma als Schatten**; ohne Schatten (auch zerlegte
  „und“-Sätze, Laya-Ausfall) geht der Turn in den Tageslauf.
- **sofort nach Wechsel von Checkpoint oder capabilities** (Kennung
  `name@capabilities` aus Layas `/health`), bis `fenster` (20) ausgeführte
  Turns geprüft sind. Zustand in `argus_zustand.json`, überlebt Neustarts.
- **Tageslauf um `tageszeit` (22 Uhr)**: alles Übrige aus
  `actuator_turns.log` ab dem Wasserstand. Geprüftes steht in
  `argus_geprueft.jsonl` (Grund `uneinig`/`checkpoint`/`tag`). Ein
  LLM-Ausfall meldet sich einmal je Lauf, der Turn bleibt offen, der
  Wasserstand rückt nur bis davor. Meldung nur bei Befund. Sonntags dazu ein
  Lebenszeichen (Jochen: wöchentlich ja).
Stille Zeit 01:00–07:00: nichts sofort, der Tageslauf holt es. Erst der
Tageslauf fängt Fehler, die beide Klassifikatoren teilen (Fernsehton am
2026-10-27: eine nicht trainierte Sprechweise). Tests:
`tests/test_argus_taktung.py`.

Aktiviert per Profil-Block `watcher:` (Default `enabled: false`).
LLM-Felder: `llm_url`, `llm_model`, `llm_api_key`, `llm_timeout`.

**Argus mit Weltmodell (seit 2026-10-04, `haus_mcp_url`/`haus_mcp_token`).**
Argus ist dieser Überwacher (so heißt seine Telegram-Gruppe). Er kannte das
Haus nicht und erfand es („Mansardenzimmer“). Jetzt holt der Code vor jeder
Prüfung die Version des Weltmodells vom Haus-MCP der Gegenstelle
(`services/haus_mcp.py`, Werkzeug `haus_weltmodell`) und lädt bei Änderung
das ganze Modell in den Prompt V2 — der Code, nicht das Modell, weil ein
Modell nicht merkt, dass ihm Wissen fehlt. V2 begründet vor dem Urteil
(`gedanke` vor `ok`, gegen den Selbstwiderspruch vom 2026-08-01) und meldet,
wenn ein Ziel nur geraten war. Ohne `haus_mcp_url` läuft V1 wie bisher.
Argus hat einen **eigenen Token** (Jochen: damit Node-RED unterscheiden kann);
einen nur-lesenden gibt es dort technisch nicht. Ist das Weltmodell nicht
abrufbar, urteilt er mit dem letzten bekannten und vermerkt es im Befund.
**Prompt-Änderungen nur gegen `tools/argus_replay.py`** — Messreihe im
Docstring, Labels in `testsets/argus_befunde_labels.jsonl`. Hintergrund und
Entscheidungen: MemPalace `noderedpi4-home-pi/weltmodell`.

### Aussprache-Liste (`aussprache:`, seit 2026-10-06)

`services/aussprache.py` ersetzt in `SpeachesTts.synth`/`piper_synth` (nach
`clean_for_tts`, das Klammern entfernt) Problemwörter durch `[[Phoneme]]`.
Nur bei Piper-Modellen. Schichten, spätere gewinnen: Repo
`data/aussprache/de_wiktionary.tsv` + `de_ergaenzt.tsv` → Workspace
`voice/aussprache/de_ergaenzt.tsv` (LLM, privat) → `de_eigen.tsv` (Brain-
Werkzeug `voice_aussprache_setzen`, Endpunkt `POST /aussprache` am
Sprech-Server). Fälle: `de_faelle.jsonl` (nicht aus der Bestätigung, siehe
`ohne_sammeln`); Timer `aussprache-ergaenzen.timer` 05:15 läuft erst ab 50.
Übernahme ohne Anhören, Prüfung per STT-Rückprobe (Jochen).
**Speaches braucht den piper-Patch** (`openclaw-voice-stack`
`patches/piper_voice.py`, seit 2026-10-07 auf beiden Hosts): piper 1.3.0
machte aus dem Rest hinter einem Block am Satzende einen leeren Satz → lautes
„zischd" (im Fablab gehört, Ursache im Container gelesen). Die Lehren beim
Bau, alle gemessen: Homographen über Groß/klein, Funktionswörter, und die
Abbildung auf espeaks Zeichenvorrat (Docstrings von
`tools/aussprache_grundstock.py` und `piper_phoneme`). Jochens Hinweis dazu:
„nicht verrennen, am Anfang muss es nicht perfekt sein" — erst Betrieb
beobachten, dann nachbessern. Offen: ASCII-Umlaute aus Brain-Antworten
(„fuenf") gehören eigentlich in die Textaufbereitung. Tests:
`tests/test_aussprache.py`.

**Englische Stellen (`aussprache.englisch`, seit 2026-10-15).** Musiktitel
und Interpreten sind meist englisch, einzeln eintragen geht nicht (Jochen).
`services/englisch.py` findet englische Stellen Wort für Wort über die
Debian-Wortlisten (`/usr/share/dict`, kein Modell), `Aussprache._englisch`
schickt sie durch espeak `en-us` und `piper_phoneme` — „ein Deutscher, der
Englisch spricht“ (Jochen: „genau richtig“). `eigen`/`ergaenzt` gewinnen auch
dort, der Wiktionary-Grundstock nicht. **Regeländerungen nur gegen
`tools/musik_sprache_test.py`** (Stichprobe der eigenen Sammlung,
Labels privat in `testsets/musik_sprache/`). Die STT-Rückprobe taugt hier
nicht als Richter: Whisper auf Deutsch hört englische Aussprache schlecht, und
Piper ist nicht deterministisch. Entschieden hat das Ohr. Tests:
`tests/test_englisch.py`.

### Küchentimer (`timer:`, seit 2026-10-10, Branch `feature/kuechentimer`)

Ablösung des Alexa-Timers. Der Zustand liegt im Assistenten
(`services/kuechentimer.py`, `~/.openclaw/workspace/timer.json`, überlebt
Neustarts). Anzeige und Klingeln übernehmen generische **Senken** über HTTP
(hier der Küchen-Tablet-Viewer). Vertrag, Mindest-Senke und Abnahme stehen in
**`TIMER_INTERFACE.md`**. Bestätigt keine Senke das Klingeln, klingelt der
Lautsprecher. Ein Timer klingelt `klingeln`-mal und hört von selbst auf
(Jochen: Alexas Abstellzwang ist „quatsch“). Danach zählt er sichtbar ins
Negative, je Timer `nachlauf_s` = doppelte Laufzeit, begrenzt auf 5–30 min
(Jochen). Eingänge: der feste Parser
`services/timer_parser.py`, gemessen mit `tools/timer_parser_test.py`
(FALSCH muss 0 bleiben, Aufnahmen privat in `testsets/timer/`), und
das MCP-Werkzeug `kuechentimer` (`mcp_actuator.py` → `POST :18792/timer`).
In `assistant.py` stehen drei Zweige in STATE_PROCESSING:
- Ein kurzes „Stopp“, während ein Timer klingelt oder bis 15 s danach
  (`ist_stopp`, `klingeln_aus`), beendet nur das Klingeln. Der Zweig steht
  **vor** dem allgemeinen Stopp-Muster, weil das im Erst-Turn zwei Wörter
  verlangt.
- Die Antwort auf „Welchen Timer?“ (`pending_timer`) wird wie
  `pending_confirm` zurückgesetzt.
- Der Parser-Schnellweg steht vor dem Aktuator, mit dessen Sperren.

Die Turns stehen in `timer_turns.log`, nicht in `actuator_turns.log`, wo
Argus jede Zeile melden würde. Senken in dieser Installation: tabletviewer
(Küche, klingelt über WebAudio) und monitor-ctrl auf dem Wohnzimmer-Pi
(CDP-Overlay, ohne Ton, Schirm an, solange ein Timer läuft). Tests:
`tests/test_kuechentimer.py`, `tests/test_timer_parser.py`.

**Timer-Hinweis an den Brain (`locale.timer_hinweis`, seit 2026-12-05).**
Anlass 2026-12-04: „Gaston? Ja. Setz noch mal einen Timer …“ ging an den
Brain, der stellte einen Cron-Job (`automations`), dessen Ablauf nur in
Telegram stand. Sätze, die nach Timer klingen
(`timer_parser.timer_hinweis`: „Timer“/„Eieruhr“ oder Dauer, keine Uhrzeit),
bekommen am Brain-Weg einen Hinweis mit dem Werkzeugnamen, auch im Follow-up
und am Handy (Jochen). Bewusst nicht in der AGENTS.md: dort gälte es auch im
Chat, und wer schreibt, kann unterwegs sein. **Änderungen nur gegen
`tools/timer_werkzeug_test.py`** (echte Werkzeuge, räumt ab, Probe-Sessions
statt Incognito; Messreihe im Docstring): ohne 6/12, mit Hinweis 18/18.

### Handy als Satellit (`satelliten:`, seit 2026-10-13, Branch `feature/ava-satellit`)

Jochens Idee: in der Badewanne kein Mikro, das Handy ist aber dabei. Die App
**Ava** (github.com/brownard/Ava) gibt sich als ESPHome-Sprachsatellit aus;
unter jedem Satelliten steckt ein `RespeakerClient` mit `satellit=True`.
`audio/satellit.py` legt `SatellitQuelle`/`SatellitSenke` über Haupt-Quelle
und -Senke. **Im selben Prozess, nicht als zweiter**: ein zweiter Prozess
hätte sich um die Ports 18791/18792/18800 gestritten und Timer, Argus und
Dienst-Wächter doppelt geführt. Satellit `jochen` ist ortsungebunden (Jochen:
„wo ich bin, muss ich dann ggf. sagen“).

Gemessen 2026-10-13, steht ausführlich im Modul-Docstring:
- Kein Dauerstrom, kein Start-Knopf. Ava erkennt ihr Wakewort selbst („Okay
  Nabu“, „Hey Jarvis“; Jochen: „dann gibts schon keine Verhörer“) und öffnet
  dann eine Session. Die Session ersetzt den Trigger (`satellit_trigger()`,
  Zweig in STATE_LISTENING vor `wakeword.feed`). Kein Wake-Clip, kein
  `_log_outcome`, wake_events.log bekommt `result: "satellit"` (die
  Wake-Werkzeuge zählen nur trigger/nearmiss).
- Die Session endet erst, wenn wir `STT_VAD_END` + `RUN_END` schicken.
  `zustand(state)` läuft einmal je Schleifendurchlauf vor `read_chunk()` und
  schließt sie beim Verlassen von RECORDING/FOLLOWUP, und auch jede Session, die
  gerade niemand brauchen kann.
- Ansagen über die Announce-API, nicht den Media-Player: Ava meldet dort das
  Ende (0,2–0,5 s Überhang). Mit `start_conversation` hört sie danach von
  selbst zu. Deshalb öffnet **der Follow-up-Beep am Handy das Mikro**
  (`SatellitSenke`, nur im eigenen Turn); alle Rückfragen (Timer, Handshake,
  unklar) laufen darüber.
- Handy-Turns immer im Dialog-Modus (kein Ein-Satz, kein „Ja?“): Das Wakewort
  steckt nicht in der Aufnahme, also sah jede „durchgesprochen“ aus. Wer Avas
  Ton abwartete, wurde nach 1 s abgeschnitten (07:21:52, „Ich sage.“).
- Kein Anrede-Hinweis und kein `_ist_nur_wakewort` für Handy-Turns
  (`_satelliten_turn()`).
- Handy-Turns bekommen `locale.satellit_hinweis` an den Brain mit („kam über
  das Handy …“), damit `requested_by` der Musik den Besitzer trifft (Jochen
  2026-10-14: das Handy ist personenbezogen). Der `[Sprecher: …]` bleibt die
  Messung, die Sprecher-Schranke hängt nicht daran.
- Der ReSpeaker-Ring läuft während eines Handy-Turns mit — gewollt (Jochen:
  „gar nicht so verkehrt“).
- Ansagen gehen an das Gerät des letzten Turns (`ziel`), auch spätere von außen,
  bis das Haupt-Mikrofon (ReSpeaker, Wohnbereich) triggert oder das Handy weg ist.
- **Ton „Mikro zu“ (`mikro_zu_ton`, seit 2026-11-15):** Ava hat keinen Ring,
  man hörte nur das Öffnen (Jochen nach dem Bad). Beim Schließen der Session
  im eigenen Turn (Aufnahme-Ende, Follow-up ohne Sprache) spielt ein eigener
  Faden unter `tts_lock` einen „umgekehrten Plop“ aufs Handy (70 ms, 1400 → 300 Hz). Noch nicht im Bad
  gehört; ob der Follow-up-Beep dort ankommt, ist ebenfalls ungeprüft.
  Erster Test (Handy per Bluetooth am Echo): Plop und Beep gespielt, aber
  nicht zu hören, Sätze schon. Seither geht alles unter 1 s mit 0,5 s Stille
  davor ans Handy (`_VORLAUF_S`). Vermutung: die BT-Strecke verschluckt beim
  Aufwachen den Anfang.
- **Sätze als Dateien, vorausgerechnet (seit 2026-11-15).** Ava spielt keinen
  Strom: eine WAV mit Platzhalter-Länge meldet nie ihr Ende (auch nicht nach
  STOP), MP3/FLAC ohne Länge starten erst nach 5–7 s, nur eine WAV mit
  richtiger Länge spielt beim Laden (~2 s Überhang). Deshalb bleibt es bei
  Dateien, aber `ReplyStreamSession` rechnet auf dem Datei-Weg den nächsten
  Satz, während der vorige spielt (Rechen- und Spiel-Faden). Die Bestätigung
  (`speak()`, `ganz=True`) hält `tts_lock` vom ersten Satz bis `end()`;
  satzweise freigegeben lief sie im Wechsel mit der Antwort und ließ den Ring
  auf „Denken“ stehen.
- **Musik aufs Handy (`satelliten[].musik_raum`, seit 2026-11-15):** „spiel die
  Playlist Baden“ vom Handy lief auf dem Kachelofen. Mit `musik_raum` hängt
  `hinweis_fuer` den `locale.satellit_musik_hinweis` an (Raum der Bridge, deren
  Player auf dem Handy spielt). Den Raum legt die Bridge auf dem Musik-Rechner an.
- **Musik über Avas Medien-Player (`satelliten[].musik_stream`, seit
  2026-11-15):** Squeezelite auf dem Handy schaltete beim Pausieren die
  Medienlautstärke stumm und Avas Sprache gleich mit (per adb belegt). Jetzt
  spielt auf dem Musik-Rechner ein Player ohne Ton für `musik_raum`, sein Ton kommt als
  Dauer-Stream, der bei Pause Stille liefert. `audio/satellit_musik.py` fragt
  alle 2 s den Raumzustand der Bridge ab und gibt Ava die Stream-URL, wenn
  der Raum spielt; STOP erst 30 s nach Stopp bzw. 10 min nach Pause (die
  Pause ist auch das Dämpfen). Ob Ava zuhört, zählt der Stream-Server
  (`<musik_stream>/clients`): Ava meldet den Zustand ihres Medien-Players
  nicht, die erste Fassung schickte deshalb alle 16 s die URL neu (Aussetzer). **Drei Regler** (Jochen, nach einem
  Missverständnis): Echo/BT für alles, Avas volume fest auf voll (ein Wert für
  Sprache UND Musik, nie anfassen), Musikserver nur für die Musik — das
  Verhältnis Musik:Sprache ist allein dessen Lautstärke. Ein Barge-in schickt
  dem Satelliten deshalb kein Media-STOP (`RespeakerSink.stop`). Tests:
  `tests/test_satellit_musik.py`.
- **Unklar am Handy → Brain ohne Rückfrage (seit 2026-11-15):** „Mach bitte
  etwas lauter“ (Musik am Handy) wurde zur Aktuator-Rückfrage „was ich
  schalten soll“. Jetzt geht ein unklarer Schaltbefehl dort mit
  `locale.satellit_unklar_hinweis` gleich an den Brain.

Offen: Sprecher-Verifikation mit Handy-Mikro messen (Schwelle nur gegen den
ReSpeaker gemessen; der erste Live-Turn erkannte jochen). Kein Barge-in,
solange das Handy spricht. Tests: `tests/test_satellit.py`.

### Musik-Ducking (`musik_ducking:`, seit 2026-10-13)

`services/musik_ducking.py` dämpft die Musik im Raum des Haupt-Mikrofons vom
Wakewort bis zum Leerlauf, über die REST-Schnittstelle der
lms-voice-bridge (eigener Rechner; Spezifikation und Stand im MemPalace,
`gaston-voice-assistant/music-control`). Die Hauptschleife setzt nur den
Wunsch (`zustand()` nach `read_chunk`, erst dann steht fest, ob ein Satellit
den Turn eröffnet hat), die Aufrufe macht ein eigener Thread. Gedämpft wird
schon bei „Wakeword detected“ (`vorab()`): der Turn beginnt erst, wenn die
Treffer-Serie abreißt, gemessen 0,62–0,78 s später. Verwirft das Pegel-Gate
den Ruf, gibt `verworfen()` sofort frei, sonst nach 3 s `_VORAB_FRIST`. Satelliten-Turns
dämpfen nur ihren `musik_raum` (seit 2026-11-15: Avas Audiofokus erreichte
Squeezelite nicht, Aufnahmen liefen bis zum 30-s-Deckel), ohne ihn nichts. **Während der Brain denkt, ist die Musik laut** (Jochen
2026-10-18): in STATE_WAITING ohne Ausgabe (`tts_lock` frei) nach `_HALTEN`
4 s unduck, zum nächsten Satz neu duck (Lebenszeichen nicht,
`state.lebenszeichen`) — aber nur, wenn das
erste duck des Turns gedämpft hatte. Erneuert wird mit der eigenen
`lease_id`, freigegeben mit `unduck {"source": "gaston"}`. Anlass 22:06: die
Bridge wurde mitten im Ducking neu gestartet, vergaß die alte Lautstärke und
„stellte“ am Ende 2 % „wieder her“ (Bridge-Log); sie rettet ihren Zustand
seither über Neustarts. Freigeben und eine Erneuerung, die die Bridge als
erstes duck nimmt, stehen im Log. Erneuert wird (Lease 30 s, alle 15 s) nur, wenn das erste duck
wirklich gedämpft hat, sonst würde Musik leise, die Gaston im selben Turn
gestartet hat. Bestellt der Brain im Turn neue Musik,
antwortet die Bridge auf die Erneuerung mit `started_in_turn` (pausiert
nicht, Lease weg; seit 2026-11-15): Gaston dämpft im Turn nicht mehr und
schickt kein unduck, die Musik läuft ohne Stille durch. Ältere Bridges nehmen
die Erneuerung als neues duck, dann gibt Gaston sofort frei. **Erstes duck ohne Antwort wird nachgeholt** (`_NACHHOLEN_S` 3 s, und beim nächsten Satz nach einer Denkpause, seit 2026-12-19): ein Timeout beim Ruf ließ sonst den ganzen Turn laut, auch die Rückfrage (17:51, einziger Timeout in 7 Tagen). Nachgeholt mit `seit` (Zeit des Rufs), damit die Bridge keine Musik dämpft, die erst im Turn bestellt wurde (Feld bei der Bridge angefragt, MemPalace `music-control`). Alle erhaltenen `lease_id`s werden am Ende freigegeben: ob
ein zweites duck eine neue Lease anlegt, war beim Bau nicht messbar (es lief
keine Musik). Das Token liegt in einer Datei (`token_file`), nie in der
config.yaml oder in Logs. Erster Test mit Musik (2026-10-13, Echo
Studio, „Wind of Change“): 3 von 4 Rufen erkannt (der verfehlte: Spitze 0,73
in einem Frame), Bridge antwortet in 12–16 ms, ein 106-s-Turn blieb dank
Erneuerung durchgehend gedämpft. Ansagen von außen
(`voice_speak_text`, Aussprache-Probe) dämpfen, solange sie laufen
(`ansage()`, über `start_announce_worker(daempfen=…)`), nur nicht, wenn sie
ans Handy gehen. **Der Timer dämpft nicht** (Jochen 2026-10-13), weder
Klingeln noch Ablauf-Ansage: die steht als `(text, False, False)` in der
`announce_queue`. **Hat der Turn Musik gestartet, entfällt der Follow-up** (`musik_gestartet()`, Jochen 2026-10-15): Vergleich der spielenden Räume beim Ruf und vor dem Follow-up (GET /api/v1/rooms), weil die Bridge keine Raum-Hierarchie liefert und Gaston in Unterräumen spielt. Vorher stand nach „spiel Queen“ das Follow-up-Fenster ungedämpft in der Musik. Tests:
`tests/test_musik_ducking.py`.

### Musik-Befehle ohne Brain (`musik_ducking.befehle`, seit 2026-10-18)

„Gaston, stopp die Musik“ dauerte über den Brain 13–29 s. Jochen: nicht über
den Aktuator, nicht über Node-RED, sondern ein fester Erkenner wie beim Timer
(`services/musik_parser.py`), der an den control-Endpunkt der Bridge geht
(`services/musik_befehle.py`, Vertrag im MemPalace `music-control`). Zweig in
STATE_PROCESSING **vor** dem Stopp-Muster („Gaston, stopp, stopp die Musik
bitte wieder.“ war dort ein Abbruch), nur Erst-Turn, am Satelliten nur mit
`musik_raum` (dann ist das der Standard-Raum, seit 2026-11-15),
nicht bei offener Timer-Rückfrage. Die Bedingung führt den Befehl schon aus;
lehnt die Bridge ab, geht der Satz an den Brain. Ausnahme: spielt im
Haupt-Raum nichts, aber in genau einem anderen, wirken stopp/Pause ohne
gesagten Raum dort (Vorschlag der Bridge-Seite, Jochen). Log: `musik_turns.log`.
**Regeländerungen nur gegen `tools/musik_parser_test.py`** (Vorlagen
`data/musik/de_saetze.jsonl`, echte Sätze privat in
`testsets/musik_steuerung/`), FALSCH muss 0 bleiben. Echte Befehle gibt es
bisher für stop/next/resume/pause (2026-12-19 nachgezogen: „Musikstop“, „Musikpause“, „setz … fort“, „des Lieds“). Seit 2026-12-19 auch „Das Lied gefällt mir (nicht)“ → `like`/`dislike` (Bridge: Historie + Jellyfin-Favorit, ändert nie die Wiedergabe); dabei geht der erkannte Sprecher, sonst der Handy-Besitzer, als `requested_by` mit (`_musik_bewerter`). Tests: `tests/test_musik_parser.py`,
`tests/test_musik_befehle.py`.

### Mikro stumm (`mikro:`, seit 2026-10-19)

Jochens Anlass: Besuch, und beim Anhören von Aufnahmen am Rechner lösten die
abgespielten Sätze Trigger aus. `services/mikro_stumm.py` schaltet den
Mute-Schalter des XVF3800 (`RespeakerClient.mute_setzen`, Entity „Microphone
Mute“, die Firmware liest ihn jede Sekunde). Der Audiostrom läuft weiter, aus
Nullen (umgebung.py lernt daraus keine Ruhe, Mic-Watchdog bleibt still).
**Zeitgrenze als Standard** (`standard_minuten` 120, Jochen): ein vergessener
Mute macht Gaston still tot. Ohne Grenze nur auf ausdrücklichen Wunsch
(„bis ich dich wieder anmache“). Zustand in `mikro.json` über Neustarts, weil
der Mute im Gerät sitzt. Der Knopf am Gerät wird respektiert (beendet eine
Zeitgrenze, bekommt selbst keine), nur geloggt. Eingänge, alle in diese eine
Klasse:
- Sprache: `services/mikro_parser.py`, Zweig in STATE_PROCESSING vor der
  Musik, **auch am Satelliten** (nur von dort geht „hör wieder
  zu“). Uhrzeiten („bis 22 Uhr“) → Brain. Gegen 758 Log-Transkripte und
  60 131 Testset-Sätze: kein einziger Treffer. **Seit 2026-11-22 auch im
  Follow-up und nach der Rückfrage** (nicht per Barge-in), satzweise geprüft,
  dazu „stell/schalt dich stumm“ (nur mit „dich“), „hör (…) nicht zu“
  (Imperativ), „Ohren zu“. Anlass: „stell dich taub“ als „stelle ich für
  zehn Minuten auf“ verhört, die Klarstellung im Follow-up ging an den
  Brain („das machst du selbst“), der dritte Versuch hatte eine
  Feststellung davor („Dein Mikrofon ist noch an. Du sollst …“). Erneut
  gegen 668 Journal-Transkripte + 59 322 Sätze: neu nur Jochens Versuche.
- MQTT (`mqtt_topic`, hier `gaston/mikro`): `{"action": …}` schaltet um
  (Zigbee-Knopf über Node-RED, oder das zigbee2mqtt-Topic direkt),
  `{"stumm", "minuten", "ansage"}` gezielt. Retained zählt nicht.
- `POST /mikro` am Sprech-Server (nur 127.0.0.1), darüber das MCP-Werkzeug
  `mikro`. Spricht nur mit `ansage: true`, der Brain antwortet selbst.
Log: `mikro.log` (Quelle sprache/mqtt/brain/zeit/geraet). Live geprüft
2026-10-19 (1 min per `POST /mikro`): Gerät meldet stumm, die rote Mute-LED
in der Mitte des Rings leuchtet (keine eigene Ring-Phase nötig), nach Ablauf
„Ich höre wieder zu.“. MQTT noch nicht mit echter Nachricht. Tests:
`tests/test_mikro_stumm.py`, `tests/test_mikro_parser.py`.

### Dienst-Wächter (`dienstwaechter:`, seit 2026-10-06)

`services/dienstwaechter.py` — Thread im Assistenten, prüft alle 60 s
`/health` jeder Dienst-URL aus dem Profil (Speaches, Qwen, Gemma, Laya;
`dienste_aus_profil`). Weg länger als `gnadenfrist` (180 s) → Meldung an die
Argus-Gruppe, lokaler Container (über den Port gefunden) wird gestoppt und im
eigenen Scope gestartet, Ergebnis in derselben Meldung; höchstens 3 Versuche
mit 30 min Abstand. Still während `ruhe_units` (hier
`laya-nachtraining.service` — das Training stoppt Laya und Qwen absichtlich;
ein Heilversuch dort startete einen Container ins Training hinein). Tests:
`tests/test_dienstwaechter.py`.

Anlass: 2026-10-06 03:31–18:50 waren Qwen und Laya vom Host aus tot, und die
Rückfall-Ketten haben es perfekt verdeckt. Ursache war **rootless Podman**:
`rootlessport` bleibt im cgroup dessen, der `podman start` aufruft. Der
Probelauf des Nachtrainings (transiente Unit) startete die Container, endete
mit Timeout, und systemd tötete die Weiterleitungen mit. Seither startet
**jeder Container-Start in diesem Repo über `services/container.py`**
(`systemd-run --user --scope`), auch in `tools/laya_nachtraining.py`. Wer
von Hand startet: genauso, sonst hängt die Weiterleitung an der eigenen
tmux-/SSH-Sitzung.

## Sprecher-Zustand und die Schranke (`current_speaker.json`)

Der erkannte Sprecher war bis zum 2026-09-19 **ausschliesslich ein Label im
Prompt** (`🎤 [Sprecher: jochen]`). Kein Gate im Code, keins in den Werkzeugen
des Brains — die gesamte Absicherung war Prosa in der ausgerollten `AGENTS.md`,
inklusive einer Fortsetzungs-Ausnahme, die eine `unbekannt`e Eingabe als
Fortsetzung des zuletzt erkannten Sprechers erlaubte.

Am **2026-09-18** hat das im Fablab genau so versagt: Speaches-Diarization gab
ab 20:01 HTTP 500, jeder Turn wurde dadurch zu „unbekannt", und Mister Handy
hat Desktop-Rechner ausgeschaltet. Nachlesbar im Journal des Fablab-Rechners und in seiner
eigenen Antwort um 20:05:49.

Zwei Dinge sind daraus entstanden:

**1. Vier Status statt zwei** (`services/diarization.py`). `diarize()` liefert
ein `SpeakerVerdict` mit `bekannt` · `unbekannt` · `ausgefallen` ·
`nicht_eingerichtet`. Vorher wurde **jeder** Fehler zu `None` und damit zum
Label „unbekannt" — ein toter Dienst war nicht von einem Fremden zu
unterscheiden, die Identitaet fiel still nach aussen offen aus. `name` ist nur
bei `bekannt` gesetzt, damit alles Identitaetsgebundene (Sprecher-Stimme,
`last_speaker`) unveraendert weiterlaufen kann. Auch ein Join-Timeout in der
State-Machine zaehlt als `ausgefallen`, sonst waere das Gate per Timeout
aushebelbar.

**2. Eine Datei statt eines Prompt-Hinweises** (`services/speaker_state.py`).
Nach **jedem** Turn — auch einem gescheiterten — wird
`~/.openclaw/workspace/voice/current_speaker.json` atomar geschrieben. Wer
etwas Folgenreiches tut, liest sie selbst. Vollstaendiger Vertrag samt
Mindest-Implementierung und Abnahme-Pruefung: **`SPEAKER_STATE.md`**.

Die ausfuehrende Seite liegt **nicht in diesem Repo**: im Fablab ist es
`~/.openclaw/inventory/claw-power`, das seit 2026-09-19 `shutdown`/`reboot`
ablehnt, wenn der letzte frische Sprach-Turn (Fenster 120 s) nicht `bekannt`
war. Absichtlich ohne Abschalt-Option — was man abschalten kann, wird
wegargumentiert. Ist der letzte Turn aelter oder fehlt die Datei, greift die
Schranke nicht; eine Anweisung per Chat laeuft also normal durch.

**Ehrliche Grenze:** das ist kein Schutz gegen ein Modell mit Shell-Zugang als
derselbe Benutzer — es kann die Datei schreiben. Es ist ein Schutz gegen das,
was tatsaechlich passiert ist: eine Rationalisierung. Die echte Grenze waere,
Power-Aktionen hinter einen Dienst zu legen, den der Agent nicht als derselbe
Benutzer erreicht. Offen.

**Sprecher-Verifikation statt Diarization (`sprecher_verifikation`, seit
2026-10-05).** `services/sprecher_verifikation.py`: ein WeSpeaker-Fingerabdruck
der ganzen Aufnahme auf der CPU (~50 ms, gleiches Modell und gleicher
Rechenweg wie Speaches — Abweichung zur Messung 0,000000), Kosinus gegen
`voice/speakers/*.wav`. `bekannt` nur ab Schwelle 0,40 UND 0,15 Abstand zur
zweitbesten Stimme. Gemessen gegen 33 blind gehörte Aufnahmen
(`testsets/sprecher_labels.jsonl`, Audio gesichert in
`voice/corpus_sprecher/`) + Fernseh-Clips: 0 falsch zugeordnet; die
Diarization hatte von 27 gehörten Jochen-Aufnahmen nur 2 erkannt.
Wiederholen kurzer Aufnahmen (der Diarization-Trick) hilft hier nicht —
gemessen. Anlernen über den Brain (`voice_enroll_speaker`) bleibt; eine
geänderte Referenz wird ohne Neustart neu berechnet. **Schwelle nur gegen
`tools/sprecher_verifikation_test.py` ändern**, FALSCH muss 0 bleiben.
`sprecher_verifikation_url` (seit 2026-10-07, für den Fablab-Pi: 2,8 s →
0,1 s) lässt voice-analysis `/fingerabdruck` (openclaw-voice-stack) den
Vektor rechnen; dessen `_fbank` ist eine wörtliche Kopie — **wer die Rechnung
hier ändert, ändert sie dort mit**. Gemessen bitgleich (`--url` am Werkzeug).
Tests: `tests/test_sprecher_verifikation.py`.
**Zwei Stufen (`sprecher_schwelle_sicher`, seit 2026-11-11, Fablab 0,55):** Rosty, nicht angelernt, kam im Fablab zweimal als jochen durch (0,47/0,40, Abstand zu den übrigen Referenzen ≥ 0,15) — der Abstand misst nur gegen Angelernte. `bekannt` bleibt bei 0,40, `current_speaker.json` hat `sicher`, `aehnlichkeit`, `abstand`, und claw-power liest `sicher`. Grenzfälle mit Audio in `voice/sprecher_grenzfaelle/` (+ `grenzfaelle.jsonl`, max 300) — Rohstoff für ein gehörtes Fablab-Set. 0,55 ist gegen 9 Jochen-Aufnahmen dort (0,43–0,90) und Rostys Höchstwert 0,47 gewählt, nicht gegen ein Ohr-Set.

**Aenderungen hier nur gegen `tests/test_speaker_verdict.py`** (14 Tests, ohne
Netz). Der Test haelt genau die Bruchlinie fest, an der es schiefging: jeder
Fehlerweg muss `ausgefallen` ergeben, jeder gemessene Nicht-Treffer
`unbekannt`. Verschmelzen die beiden wieder, ist das Loch lautlos zurueck.

### Hinweis bei fehlender Anrede (`anrede_hinweis`, seit 2026-10-05)

Fehltrigger durch Fernseher oder Gespräche im Raum werden **nicht verworfen**,
sondern gehen mit einem Hinweis an den Brain (Jochen: „beim Schalten müsste
das ein extrem dummer Zufall sein, das geht eh zum Brain"). `anrede.py` prüft
im Erst-Turn, ob das Wakewort (oder ein Verhörer, aus dem Bundle-Namen)
unter den ersten vier Wörtern steht. Fehlt es und ist der Sprecher nicht
`bekannt`, hängt `locale.anrede_hinweis` hinter das Transkript; der Brain
entscheidet am Inhalt, notfalls `NO_REPLY`. Gemessen: 0 von 11 Fernseh-Clips
mit Anrede, 60 von 69 Aktuator-Kommandos mit. Die Regel ist bewusst eng
(Anlaut + Länge), weil „hast", „ganz", „Jackson" sonst als Anrede zählen.
Wirkung im Betrieb: `anrede_hinweis: true` in `wake_events.log` (outcome).
Die Regel steht auch in der ausgerollten `AGENTS.md` und in beiden READMEs.
Tests: `tests/test_anrede.py`.

## Abbruch mitten im Turn (`barge_in`, optional pro Profil)

Bis zum 2026-09-20 gab es genau ein Zeitfenster für einen Abbruch: das
Stopp-Wort **in der laufenden Aufnahme**, geprüft am Transkript in
STATE_PROCESSING (`_is_stop_command`). War die Aufnahme vorbei, lief der Turn
zu Ende — Bestätigung, Denken, Antwort, und was der Brain dabei tut.

Diese Lücke wurde durch die Ein-Satz-Optimierung größer: wer durchspricht,
bekommt kein „Ja?" mehr (`_ACK_DELAY_SEC`), merkt einen Fehltrigger also oft
erst, wenn der Assistent schon antwortet.

Das Fenster ist jetzt **STATE_WAITING** — dort las die Hauptschleife die
Chunks und warf sie weg. Der Abbruch benutzt dieselbe Wakeword-Erkennung wie
der Leerlauf, mit denselben Gates: `wake_gate.gate_passed` (aus `assistant.py`
herausgezogen, damit es die Regel genau einmal gibt) und
`wake_rms.loudest_window_rms`. Ein Abbruch soll weder leichter noch schwerer
auslösbar sein als der Ruf selbst.

**Das Stopp-Wort wird nicht am Wakeword-Ereignis erkannt, sondern danach am
Transkript.** Der Trigger feuert auf „Gaston", das „Stopp" davor steckt im
Pre-Roll (`_PRE_ROLL_SEC`, dieselbe Begründung wie beim durchgesprochenen
Kommando). Folge: „Stopp Gaston" und „Gaston, Stopp" wirken gleich. Der
Fall braucht keinen neuen State: WAITING → RECORDING → PROCESSING, und dort
entscheidet das vorhandene Stopp-Muster (mit `bargein_round` gilt das
mildere Ein-Wort-Muster wie bei Follow-up und Klärungs-Rückfrage).

**Ein Barge-in ist nur noch Abbruch, nie ein neuer Auftrag (seit
2026-10-21, Jochen: „nach einem stop gaston einfach nur schluss“).** Vorher
ging ein Barge-in ohne erkanntes Stopp-Wort an den Brain. Am 2026-10-21
18:19–18:21 las Qwen das „Stopp Gaston“ viermal nicht („Staubgastur. Kannst
immer alle probieren.“, „Gast hoch.“, ein Satz an jemand anderen,
„Gaston.“), jeder Barge-in wurde ein neuer Turn und musste wieder
abgebrochen werden, der letzte mit Antwort und Follow-up. Unter 25
Barge-ins im Journal (seit 2026-09-20) war kein echter neuer Auftrag. Das
Stopp-Muster entscheidet nur noch über „Okay“ und Fehltrigger-Label; ohne
Stopp-Wort endet der Turn still (`ausgang=bargein_ohne_stopp`, bzw.
`bargein_still`). Damit sind die Barge-in-Sperren in Aktuator, Timer, Musik
und Mikro nur noch Absicherung.

**Was „abbrechen" umfasst** (`state.TurnControl`, `workers._finish_cancelled`):
Wiedergabe sofort aus (`AudioSink.stop()`), ThinkingWorker aus, SSE-Verbindung
zu OpenClaw zu — letzteres bricht den Agent-Run **serverseitig** ab
(dokumentiert in `docs/gateway/openresponses-http-api.md` des Gateways: „Disconnecting
the HTTP client cancels … the agent run"), kein Telegram-Spiegel, kein
Follow-up, und mit `notify_brain` eine Systemnachricht in dieselbe Session,
damit der Brain den Abbruch im Verlauf sieht.

**Die Turn-Nummer ist der Kern, nicht ein Flag.** `TurnControl.begin()` vergibt
sie in STATE_PROCESSING, bevor irgendetwas gesprochen wird; jeder Worker
fragt `turn_stopped(nr)`. Ein verwaister Worker des abgebrochenen Turns läuft
noch Millisekunden weiter, während die Hauptschleife schon den nächsten Turn
aufnimmt — ohne Nummer würde er in den neuen hineinsprechen. `turn=None` heißt
ausdrücklich „gehört zu keinem abbrechbaren Turn" und ist nie gestoppt: sonst
verstummen Ansagen von außen (`voice_speak_text`), Aktuator-Antworten und
Quittungen nach einem Abbruch, auf den kein neuer Turn folgt — lautlos.

### Gaston erkennt seine eigene Stimme — aber die Echo-Unterdrückung nimmt sie weg

Zwei Läufe von `tools/bargein_echo_test.py` am 2026-09-20 (Messreihe im
Docstring des Werkzeugs):

| Lauf | Sätze | Selbst-Trigger | höchster Score |
|---|---|---|---|
| digital (reines TTS-Signal) | 40 | **5 (12,5 %)** | **0,97** |
| akustisch (Lautsprecher → XVF3800-AEC → Mikro) | 24 | **0** | **0,07** |

**Digital ist der Befund eindeutig und strukturell:** das Modell ist auf
synthetischen *thorsten*-Stimmen trainiert, und mit genau so einer spricht der
Assistent — die eigene Stimme liegt IN der Trainingsverteilung. Die
Selbst-Trigger verteilten sich über alle drei Gate-Pfade (1 Frame/0,76 und
0,81; 2 Frames/0,93; 3 Frames/0,97) und über vier verschiedene Sätze, darunter
„Das dauert noch einen Augenblick" — eine Denk-Phrase **ohne** Wakewort darin.
Es ist also nicht bloß die Bestätigung, die das Wakewort wiederholt; das Modell
springt auf diese Stimme an sich an.

**Akustisch fällt derselbe Satz von 0,97 auf 0,07.** Dass Ton ankam, steht in
denselben Zeilen: Raum-Grundpegel 36, Echo am Mikro 96–479, Wiedergabedauer
passend zur Dateilänge. Die Echo-Unterdrückung nimmt dem Signal nicht nur
Pegel, sondern die Wakeword-Eigenschaft — Abstand zur niedrigsten Schwelle
(`min_peak_single` 0,75) rund zehnfach.

**Die Vorab-Erwartung war falsch, und das steht dort so.** Vor dem Lauf war
notiert: „eher nicht — AEC dämpft den Pegel, aber das Gate hängt am Score."
Gemessen ist das Gegenteil. Deshalb steht in dieser Installation
`while_speaking: true`, der **Code-Default bleibt aber False**: die Zahl gilt
nur für respeaker-Modus MIT `use_speaker` (nur dann hat der XVF3800 die
Referenz auf dem I2S-Ausgang) und für `volume 0.8`. Bei `use_speaker: false`
geht der Ton über ALSA, es gibt keine Echo-Unterdrückung — dort ist die
digitale Zahl die zutreffende.

Neu messen nach: Wechsel der TTS-Stimme, der Lautstärke, des Wakeword-Modells
oder der Audio-Hardware.

**Die Folge fürs Training steht in `WAKEWORD_PROCESS.md`** („Das Modell erkennt
Gastons eigene Stimme"): die eigene TTS-Ausgabe gehört als adversariales
Negativ in die nächste Runde. Sie ist ohne Aufnahmesession in beliebiger Menge
herstellbar und trifft eine Fehltrigger-Klasse, die im Archiv fehlt, weil das
Mikro sie bisher nie zu hören bekam — mit `while_speaking: true` bekommt es sie
ab jetzt. Ein Modell, das die eigene Stimme kennt, wäre auch ohne
Echo-Unterdrückung robust; die aktuelle Rettung hängt allein an der Hardware.

Für `while_speaking: false` bleibt ein Detail im Code, das man nicht wegkürzen
darf: beim Übergang „eigene Ansage zu Ende → wieder zuhören" werden
`audio_source.flush()` **und** `bargein.reset()` gerufen. openwakeword
entscheidet aus einem Fenster von rund 1,4 s, die ersten Predictions danach
liefen also sonst über die eigene Stimme — messbar genau die, die digital zu
12,5 % triggert.

### Was der erste Live-Abbruch gezeigt hat (2026-09-20 15:45)

Der Abbruch selbst funktionierte auf Anhieb: Peak 0,94 über 5 Frames mitten in
der Bestätigung, „Rest der Ansage entfällt (3 Sätze)", kein Telegram, kein
Follow-up. Drei Dinge waren trotzdem falsch, und alle drei zeigt nur ein
echter Lauf:

**1. Ein Satz kam durch — der Wettlauf am `tts_lock`.** Um 15:45:49,29 kam der
Abbruch; um 15:45:49,82 wurde „Alles klar, Jochen." gesprochen. Der erste Satz
der Antwort hatte die Abbruch-Prüfung in `ReplyStreamSession.feed()` bereits
passiert und hing dann **am Lock**, den die noch sprechende Bestätigung hielt.
Als die korrekt abbrach, gab sie den Lock frei — und der wartende Satz lief mit
veralteter Prüfung durch. Aus Sicht des Nutzers hatte der Abbruch die Antwort
also nicht verhindert, nur verzögert. Behoben durch eine **zweite Prüfung
innerhalb des Locks**, in `speak()` und in `feed()`. Festgehalten in
`tests/test_bargein.py::TtsLockWettlaufTest` samt Gegenprobe — der Fehler
braucht nur die richtige halbe Sekunde, um lautlos zurückzukommen.

**2. Die Abbruch-Aufnahme lief 18,2 Sekunden.** Sie stand im Dialog-Modus
(2 s Nachlauf, 30 s Deckel), und in diesem Fenster sammelte sie die Frage einer
**zweiten Person** ein („hat das jetzt funktioniert?"), die anschließend als
neuer Auftrag beantwortet wurde. Der Ring blieb die ganze Zeit grün. Ein
Barge-in wird aber in einem Atemzug gesagt — „Stopp Gaston" oder ein kurzer
neuer Auftrag, niemand hält hier eine Denkpause. Deshalb greift jetzt sofort
das **Kommando-Endpointing** (1 s Nachlauf, 8 s Deckel), ohne die
`_COMMAND_MIN_SPEECH_SEC`-Sperre: die ist gegen den Ausklang des Wakeworts
gerichtet, und dass hier gerade gesprochen wurde, ist nicht geraten, sondern
der Anlass. Im `endpoint.log` steht so ein Turn als `mode=kommando` mit
`followup_round=0` — nachjustierbar gegen `tools/endpoint_replay.py`.

**Nachtrag 2026-10-06: der stille Abbruch.** Das Kommando-Endpointing allein
reichte nicht. Die Aufnahme endet erst bei „Stille *nach* Sprache", und das
Stopp-Wort steht beim Barge-in ganz im Pre-Roll (auch ein schnelles „Gaston
stopp" ist fertig, bevor der Trigger feuert) — den sieht der VAD nie. Alle
drei Abbrüche im Archiv (09-23, 10-05, 10-06) blieben deshalb 5–10 s offen,
bis der Nutzer bei rotem Ring noch einmal „Stopp" sagte. Jetzt endet die
Aufnahme nach einer Nachlauf-Länge ohne Sprache (`_ist_stiller_abbruch`,
`reason=bargein_still`) und geht **nie** an den Brain. Die STT läuft trotzdem:
findet sie das Stopp-Wort, gibt es Fehltrigger-Label und „Okay" wie bisher,
sonst `ausgang=bargein_still` ohne Label und ohne Quittung. Verworfen:
Pre-Roll als Sprache zählen — gleicher Schnitt, aber dann entscheidet die STT
am kurzen Stück über „Auftrag oder nicht", und Qwen las dort in 1 von 3
Fällen kein Stopp-Wort („Gastvorstellung."). Gemessen mit
`tools/endpoint_replay.py --bargein` (6 Barge-ins: 4 Abbrüche 5–18 s → 2,5 s,
der eine echte neue Auftrag unverändert). Tests:
`tests/test_bargein.py::StillerAbbruchTest`.

Dazu gehört `RespeakerSink.play_wav`: bleibt der Start-Anker aus (nach einem
STOP typisch, der Player meldet keinen neuen Abspiel-Zustand), zählt die
Hol-Annahme ab dem Senden, und die Anker-Wartezeit ist auf Datei + Annahme
gekappt. Vorher blockierte der 0,3-s-Abbruch-Beep die Hauptschleife 2,9 s.
Tests: `tests/test_wiedergabe_zeit.py`.

**3. Der Abbruch war an nichts zu erkennen.** Das einzige Signal war, dass die
Stimme aufhörte; danach 18 s grüner Ring und Stille. Jetzt kommt im Moment des
Abbruchs ein **fallender Doppelton** (740 → 466 Hz, `prerender_abort_beep()`)
und für dessen Dauer die rote Ring-Hälfte, dann das Aufnahme-Grün. Fallend und
zweitönig, damit er sich vom einzelnen steigenden Follow-up-Beep unterscheidet:
der eine sagt „ich höre jetzt zu", der andere „ich habe mitten im Satz
aufgehört". Ein Beep und keine Sprachausgabe, weil er sofort kommen muss —
Speaches braucht rund eine Sekunde, und genau in dieser Sekunde wartet der
Nutzer darauf, ob sein Abbruch ankam.

`barge_in.beep` schaltet ihn ab, `barge_in.ack` bleibt davon unberührt: der
Beep quittiert den **Abbruch**, das gesprochene „Okay." den **verstandenen**
Abbruch (also nur, wenn im Transkript ein Stopp-Wort stand).

**Keine eigene LED-Phase für den Abbruch — entschieden, nicht aufgeschoben**
(Jochen, 2026-09-20): der kurze Wechsel auf das Rot der Fehler-Phase genügt,
denn *der Abbruch ist ein Ereignis und kein Zustand*. Eine LED-Phase beschreibt,
was der Assistent gerade tut (zuhören, verarbeiten, sprechen) und hält an; ein
Abbruch hält nichts an, er beendet etwas. Deshalb kein Flash für eine Phase 13,
und deshalb ist das Rot hier keine Anleihe aus Verlegenheit, sondern das
passende Mittel: ein kurzes Aufleuchten, das sofort dem Aufnahme-Grün weicht.
Wer das erneut vorschlägt, ändert damit eine Entscheidung, nicht eine Lücke.

### Drei Fallen im Zusammenspiel mit dem ESP

Die ersten zwei kosteten je einen Messlauf, die dritte eine abgehackte Antwort
im echten Betrieb. Festgehalten sind sie **dort, wo man hineinläuft** — nicht
nur im Messwerkzeug: Falle 1 und 3 an
`RespeakerSink.play_wav` / `RespeakerClient._BUSY_STATES` und in der
ReSpeaker-Sektion beider READMEs (wer die Hardware nachbaut, stolpert sonst
genauso), Falle 2 im Docstring von
`SpeachesTts.synth()`, also an der Quelle dieser Bytes, plus eine Warnung an
`RespeakerSink._wav_seconds()`, der einzigen Stelle im Repo, die mit
`getnframes()` rechnet. Die verallgemeinerbaren Lehren (geratenes
Gültigkeitskriterium, nicht-deterministisches TTS) stehen bei den
Mess-Werkzeugen in beiden READMEs, neben den zwei älteren.

1. **Eine Ansage läuft als `PLAYING`, nicht als `ANNOUNCING`.** Die erste
   Fassung der Senke wartete auf `ANNOUNCING`, das nie kommt — jeder Satz lief
   in die 5-Sekunden-Startschranke und wurde dann „blind" abgewartet
   (5 s Zusatzlatenz pro Satz!). Nebenwirkung für die Messung: der Hörrahmen
   war 5–9 s länger als die Ansage, und was in dieser Zeit im Raum passierte,
   landete als Score im Ergebnis. Die Werte 0,42–0,70 des ersten Laufs kamen
   daher — nicht aus dem Echo. Siehe `RespeakerClient._BUSY_STATES`.
2. **Speaches-WAVs lügen im Header:** `nframes` steht auf dem
   Streaming-Platzhalter 2147483647, bei 22050 Hz also 97391 Sekunden. Jede
   Längenrechnung muss aus den gelesenen Bytes kommen. Die Senke ist davon
   nicht betroffen (sie rechnet auf der selbst geschriebenen 48-kHz-Datei), das
   Messwerkzeug war es.
3. **Der Player-Zustand taugt als Anker, nicht als Bedingung** — und das ist
   dieselbe Falle wie 1, einen Schritt weiter gedacht. Nachdem `_BUSY_STATES`
   das Abspielen erkannte, hing die Wiedergabe trotzdem am *Ende*-Ereignis. Das
   kommt aber nicht zuverlässig: ESPHome meldet nur **Änderungen**, und bleibt
   der Player von einem Satz zum nächsten durchgehend im Abspiel-Zustand, gibt
   es gar kein Event. Jeder solche Satz lief dann in eine Zeitschranke.
   Gemessen am 2026-09-20 in einer vorgelesenen Antwort: Überhänge von
   **+5,4 s und +5,5 s** zwischen den Sätzen, die Ausgabe klang abgehackt — und
   im Log stand nur zweimal „kein Ende-Zustand", die Lücken selbst musste man
   ausrechnen. Jetzt ist die **Länge der WAV-Datei** die Hauptgröße, der
   Zustand nur der Anker für den Startpunkt (bleibt er aus, gilt eine gemessene
   Hol-/Decoder-Annahme von 0,6 s). Überhang danach: +0,48 bis +0,54 s über vier
   Sätze, keine Warnung. Zwei Konsequenzen, die man nicht wegkürzen darf: jede
   Ansage bekommt eine **eigene URL** (vorher trugen alle Sätze einer Antwort
   dieselbe, `pid_threadid.wav` — dieselbe Adresse zweimal hintereinander), und
   ein Überhang über `_UEBERHANG_WARNUNG` (2 s) **meldet sich selbst im Log**,
   damit die nächste Regression dieser Art nicht erst im Ohr auffällt.

Dazu eine Lehre über Messwerkzeuge in diesem Repo: das erste
Gültigkeitskriterium des Werkzeugs war ein **geratener** Mikrofon-Pegel (200).
Gemessen liegt das Echo nach AEC bei 96–479 und der Raum bei 36 — die geratene
Schwelle lag mitten im Messbereich und erklärte gültige Läufe für ungültig.
Jetzt entscheidet, ob die Wiedergabe stattgefunden hat (Dauer gegen
Dateilänge), und der Raum-Grundpegel wird gemessen statt angenommen.

### Antworten als Strom (`tts_strom`, seit 2026-11-08)

Anlass: CosyVoice als Piper-Ersatz. Die Wiedergabe war Satz für Satz als
Datei — bei CosyVoice käme der erste Ton erst nach dem ganzen ersten Satz
(Median 1,6 s). Jetzt geht eine Brain-Antwort (`ReplyStreamSession`) als
**ein Strom** zum ReSpeaker (`audio/strom.py`, `RespeakerSink.strom_oeffnen`,
Adresse `/strom_*.wav` im jetzt mehrfädigen HTTP-Server). Gemessen am Gerät
und im Docstring von `strom.py`: wachsende WAV geht, nur 48 kHz Stereo 16 bit,
Startpuffer 1 s → `buffer_size: 128000` (0,5 s) in beiden Firmware-Dateien.
Der Strom füllt Lücken mit Stille (gesendete Länge = gespielte, Falle 3 bleibt
gelöst), schließt nach 1,5 s Leerlauf und hält `tts_lock`, bis der Player
fertig ist — die Senke ruft dann `bei_ende` aus ihrem Thread, der gibt den
Lock frei. `SpeachesTts.synth_strom` bestellt 48 kHz beim Dienst. Piper-
Rückfall schreibt in denselben Strom, nur solange vom Satz noch nichts
geschrieben ist. Satelliten, Bestätigung, Ansagen: weiter Dateien.
Hörprobe daheim 2026-11-08 (Jochen: „sehr sehr gut, kein Knacksen“), Ende
jedes Stroms konstant +0,81 s über der gesendeten Länge, Abbruch mitten im
Strom sofort. Tests: `tests/test_tts_strom.py`.

**Antwort-Dienst und eigene Stimmen (`antwort_tts_*`, seit 2026-11-08/09).**
Brain-Antworten spricht CosyVoice3 auf dem Fablab-Rechner (GPU1, User-Unit
`cosyvoice`, Port 8010; Dienst-Code liegt dort in `~/cosyvoice-dienst/`, nicht
in diesem Repo). Rückfall je Satz: Speaches, dann Piper (Jochen: daran merkt
man, dass der Dienst weg ist). Die Stimmen verwaltet der Assistent
(`services/stimmen.py`, Lager `voice/stimmen/` → privates Daten-Repo): der
Dienst bekommt sie per `POST /v1/voices`, wenn er 404 sagt, Kennung
`<namensraum>/<name>-<prüfwert>`. Mit Lager zeigen `voice_list_voices`/
`voice_set_voice` nur noch diese Stimmen; eine alte Piper-Vorliebe in
`speaker_voices.json` gilt dort als „keine Wahl“ → Standard-Stimme. Falle vom
2026-11-08: die gespeicherte Wahl „thorsten“ gegen „de_DE-thorsten-medium“ im
Profil galt als eigene Wahl und übersprang CosyVoice still — jetzt steht je
Satz `↳ modell/stimme` im Journal. Speicher des Dienstes am 2026-11-09 von
9,5 auf 5,5 GB (TensorRT-Engine mit Obergrenze 2000 statt 3000 Frames, vLLM
0,07 mit `max_model_len` 4096; Messung im MemPalace). **Seit 2026-11-09
spricht alles über den Antwort-Dienst** (Jochen: „die gewählte Stimme gilt
für alles“): `speak()` (Bestätigung, Quittungen, Ansagen) geht am
Haupt-Gerät denselben Strom wie die Antworten, der Datei-Weg (Satelliten)
fragt erst `AntwortTts.synth`. Feste kurze Sätze („Ja?“, „Okay.“,
Denk-Phrasen) kommen aus `voice/stimmen_cache/` — CosyVoice ist bei so kurzen
Texten unzuverlässig („Ja?“ roh 0,8–1,6 s, teils 1 s Stille davor; Piper
0,3 s), darum 5 Versuche, Stille weg, der zur erwarteten Länge passendste
(geschätzt, per Hörseite abzunehmen). Fehlt ein Satz im Cache, spielt Piper
und er wird im Hintergrund gerechnet. Das Echo-Fenster des „Ja?“ wächst mit
dessen Länge (`_ACK_ECHO_NACH_SEC`, mindestens die alte 1 s). Rückfall überall
Piper thorsten. Tests: `tests/test_stimmen.py`.
**Satzabbrüche liegen an der Probe** (`tools/tts_abbruch_test.py`): die
zweisätzige 12-s-Probe gaston2 brach 9/60 heikle Sätze ab, jeder ihrer Sätze
allein 0/60. Daher ein Satz je Probe, nach Gehör gewählt
(`tools/stimmprobe_zerlegen.py`; SER und Tonhöhe sagten das Ohr-Urteil nicht
voraus). Seit 2026-11-09 abends spricht daheim `gaston` (erster Satz).
**Neue Stimmen per Telegram (`services/stimmen_eingang.py`, Plugin
`voice_stimme_einreichen`/`voice_stimme_waehlen`, Sprech-Server
`/stimmen/*`):** derselbe Weg automatisch — zerlegen, Vorsortieren nach dem
Messbaren (Ende mitten im Wort, Testsatz zweimal mitgeschrieben: fremdes Wort
am Anfang, fehlendes Ende, Länge außerhalb 0,75–1,35 des Medians), bis zu 5
Hörproben als Sprachnachricht in den Hauskanal, Wahl per Nummer, Abbruch-Test
4×15, nur 0 Abbrüche kommt ins Lager. Nur Dateien aus OpenClaws
Eingangs-Ablage (`OPENCLAW_MEDIA_DIRS`). Jeder darf (Jochen: per Telegram
sind nur Berechtigte); Mikro-Aufnahmen als Quelle sind offen. Die
Qwen-Prüfung ist bei Einzelwörtern blind (ein „hh oh“ hörte sie als „okay“),
Ja/Okay bleiben Sache des Ohrs: nach dem Anlegen kommen 3 Fassungen „Ja?“,
nach der Wahl 3 „Okay.“ (Runde in `kurz/runde.json`; gemischt hintereinander
sind sie kaum zu vergleichen, Jochen 2026-11-14), als Audiodatei (MP3) mit
1,5 s Pause dahinter, weil Telegram weiterspielt. Wahl per
`voice_stimme_kurz_waehlen` (auch im Fablab ohne Hörseite;
`voice_stimme_kurz_anhoeren` für vorhandene Stimmen). **Eine angelegte Stimme
wird nie ersetzt** (Jochen 2026-11-14: keine darf verloren gehen). Erster echter
Durchlauf 2026-11-09: `edgar_3` aus einem Hörbuchausschnitt. **Standard für
alle** (`voice_set_voice` mit `fuer_alle`, seit 2026-11-09): steht in
`<lager>/_standard.json` und gewinnt gegen `antwort_tts_voice`; Anlass: der
Brain sollte „für alle“ umstellen, hatte kein Werkzeug dafür und meldete
trotzdem Vollzug. **Seit 2026-11-27 gilt jede Wahl ohne `for_speaker` für
alle** (Jochen: „setze eine Stimme“ heißt für alle, „für mich“ nur
ausdrücklich), und eigene Stimmen einzelner Sprecher fallen dabei weg. Anlass
Fablab: „stell deine Stimme auf Vader 2“ per Telegram war vorübergehend „für
den, der gerade spricht“, beim nächsten Sprach-Turn gewann Jochens
gespeicherte Vorliebe, und der Brain behauptete weiter Vader 2. Ohne Lager
bleibt die alte vorübergehende Wahl. Tests: `tests/test_stimmen_eingang.py`,
`tests/test_stimmen.py`.

### Satz-Planer (`satz_planer`, seit 2026-11-22, Branch `feature/satz-planer`)

Anlass: CosyVoice soll im Fablab auf zwei älteren Rechenkarten laufen (kein
vLLM/TensorRT dafür). Einzelne Sätze kommen dort mit RTF ~1,2 — im Strom holt
der Spielkopf die Synthese mitten im Satz ein, der Strom füllt Stille auf, es
stottert. Der Dienst dort rechnet gleichzeitige Anfragen als Pipeline (LLM
nacheinander am Stück, Flow parallel), über die ganze Antwort RTF ~0,96.

`ReplyStreamSession` mit Planer (`services/satz_planer.py`): `feed()` blockiert
nicht mehr, sondern legt einen `SatzPuffer` an und startet dessen Erzeuger
(`_erzeugen`, dieselbe Rückfall-Kette wie `_satz_in_strom`). Ein Erzeuger fragt
erst an, wenn der vorige Satz erstes Audio hat (`unterwegs`) — höchstens einer
voraus; sonst wartet eine Anfrage beim Dienst bis zum Timeout auf dessen LLM.
Der **erste** Satz einer Sitzung fragt erst an, wenn die Sitzung die Wiedergabe
hat (`_erzeugen_frei`, gesetzt nach `_strom_holen`): Bestätigung und Antwort
sind zwei Sitzungen, und ohne diese Sperre rechneten sie gleichzeitig beim
Dienst (bis zu 4 Anfragen, Tempo 0,3–0,5, Aussetzer bis 1,3 s im ersten echten
Gespräch 2026-11-22) — vor dem Planer serialisierte `tts_lock` das von selbst.
Ein Schreiber-Faden (`_planer_schreiben`) nimmt die Sätze der Reihe nach, holt
den Strom (`_strom_holen`, tts_lock wie bisher) und wartet, bis `freigeben()`
sagt, dass der Satz ohne Leerlauf durchspielt. **Schübe:** CosyVoice liefert
einen Satz in wachsenden Schüben (0,5/1/2/4 s Audio auf einmal,
`token_hop_len` verdoppelt sich); die erste Fassung rechnete mit gleichmäßigem
Tempo, gab nach dem zweiten Schub frei und lief vor dem großen dritten leer —
Jochen hörte im ersten Live-Test kurze Aussetzer, das Journal meldete nichts.
Jetzt fasst `SatzPuffer` Blöcke mit < 0,15 s Abstand zu Schüben zusammen,
`Schaetzer` lernt Wachstum (Start 2) und Schub-Maximum (Start 4 s), und
`freigeben()` spielt die fehlenden Schübe durch (nächster = min(Wachstum ×
letzter, Max), Ankunft + Größe/Tempo): vor jedem muss Gepuffertes + 0,3 s
Reserve reichen (der Strom füllt schon unter 0,15 s Vorsprung auf). Solange
der Satz nicht fertig ist, rechnet er mit mindestens einem weiteren Schub.
`vorsprung` = was im Strom noch vor dem Spielkopf liegt (`strom.vorsprung_s()`)
plus noch zu schreibende Pause; `dauer` = Zeichen × gelernte s/Zeichen
(Start 0,10); `tempo` = gemessen ab 1 s Audio, sonst gelernter Mittelwert
(`Schaetzer` im ReplySpeaker, über Antworten hinweg, Start `antwort_tempo`).
Danach Mindestpause (`satz_pause_s`, vom Strom schon aufgefüllte Stille seit
dem letzten Satz zählt mit, `strom.position_s()`), dann der Satz. `end()`
wartet den Schreiber ab. Kann die Senke keinen Strom, wird der fertige Satz als
WAV über den Datei-Weg gespielt (`_planer_datei`). Journal je Satz:
`↳ modell/stimme · geplant: X s gewartet, Y s Audio (geschätzt Z), Tempo T,
Schübe [...]` und `⚠️ N ms im Satz aufgefüllt` — **gemessen** am neuen Zähler
`WiedergabeStrom.aufgefuellt_bytes` zwischen erstem und letztem Block des Satzes
(die erste Fassung schätzte mit einer Schwelle von 0,05 s und übersah die
50-ms-Stücke, die der Strom schon unter 0,15 s Vorsprung einschiebt).

**Lernt aus eigenen Aussetzern (seit 2026-11-22 abends):** die Reserve je Schub
(Start 15 %, Grenzen 5–60 %) wächst nach einer gemessenen Lücke um
Lücke/größter Schub und sinkt nach sauberen Sätzen mit Schub ≥ 1,5 s um 0,5
Prozentpunkte. Tempo, s/Zeichen, Schub-Wachstum/-Max und Reserve überleben
Neustarts: `<workspace>/voice/satz_planer_zustand.json` (atomar geschrieben,
Werte beim Laden begrenzt, kaputt → Startwerte). Protokoll je Satz:
`<workspace>/voice/satz_planer.jsonl` (zeit, dienst, text, gewartet_s, audio_s,
dauer_geschaetzt_s, tempo, schuebe [[s seit erstem, größe]], luecke_ms,
reserve_je_schub, aussetzer [[s ab Satzanfang im Strom, ms]], spielbeginn
HH:MM:SS geschätzt), ab 5 MB einmal nach `.1`. Eine tägliche Zusammenfassung über
den Dienst-Wächter ist angedacht, aber erst nach ein paar Tagen Daten.
**Einzelne Aussetzer (seit 2026-12-10):** `luecke_ms` ist eine Summe — 5900 ms
im Fablab (09.12.) klangen nicht nach einem Loch, sondern nach kurzen
Unterbrechern. `WiedergabeStrom.auffuellungen` hält jede Auffüllung
zusammenhängend fest, `aussetzer` und `spielbeginn` im Protokoll machen
gehörte Haken einer Zeile zuordenbar. Findet sich zu einem gehörten Haken
keine Auffüllung, liegt die Ursache hinter dem Strom (WLAN, ESP-Puffer).
Beide Assistenten nutzen denselben CosyVoice-Dienst (Fablab-M60): Lücken
daheim 12/251, Fablab 8/187 (bis 09.12.); große Lücken fielen mit dem
parallel rechnenden Folgesatz zusammen. Erst auswerten, dann entscheiden
(Planer tunen oder Grundsätzliches).
**Ohne Voraus (`satz_planer_voraus: false`, Versuch seit 2026-12-12 13:12,
beide Orte, Jochen):** der Folgesatz fragt erst an, wenn der vorige fertig
gerechnet ist (`SatzPuffer.gerechnet`). Prüfstand `tools/satz_planer_probe.py`
über drei Stimmen: 8/177 statt 25/177 Sätze mit Aussetzer, Preis
+0,8–1,9 s Pause je Satzgrenze. `satz_planer_bremse` (zusätzliche Reserve
je erzeugter Sekunde) brachte wenig und bleibt 0. Auswerten am Betriebs-
Protokoll gegen die Zeit davor, Rückweg: Zeile aus `config.yaml`.
**Stotterer-Marke (seit 2026-12-19, Jochen):** „Gaston, halte fest, da war
ein Stotterer“ (auch „gestottert“, „Aussetzer“, „gehakt“; keine Frage,
nicht per Barge-in, auch im Follow-up) sichert ohne Brain die letzte
Antwort-Aufnahme (`last_reply.wav`, sonst bei der nächsten Antwort
überschrieben) und die Planer-Zeilen der letzten 5 min nach
`voice/stotterer/` (`services/stotter_marke.py`). Hört man den Haken in der
Aufnahme, steckt er in der Synthese, sonst in der Wiedergabe. Anlass: ein
gehörter Stotterer am 19.12. um 17:51 ohne gemessene Auffüllung, Aufnahme
schon weg. Gegen 59 594 Sätze: kein Treffer. Tests:
`tests/test_stotter_marke.py`.

Hörprobe 2026-11-22 (gerechnet aus gemessenen Zeiten des Dienstes): naiv 12
Aussetzer im Satz; mit Planer keine, Pausen an den Satzgrenzen. Jochen: „mit
Pausen sogar besser als durchgesprochen, macht die Trennung klarer und
verständlicher … wirkt fast wie ein rhetorisch geübter Sprecher“ — deshalb die
Mindestpause auch bei schnellem Dienst. `antwort_tts_timeout` (Default 8 s)
für Dienste, bei denen eine Anfrage in einer Schlange wartet. Default aus.
Tests: `tests/test_satz_planer.py` (Regel, Schätzer, Puffer; Ablauf mit echtem
Strom und je Satz eigenem Pegel: langsamer Dienst → jeder Satz am Stück,
Pausen ≥ Mindestpause; Schub-Dienst wie CosyVoice (0,5/1/2 s, Tempo 0,8) →
am Stück — dieser Test scheitert gegen die erste Fassung; Gegenprobe ohne
Planer reißt auf; schneller Dienst → nur Mindestpause).

### Klang-Marken (`tts_marken`, seit 2026-11-22)

`services/tts_marken.py`: deutsche Marken im Brain-Text → CosyVoice3-Tags, sonst
weg. `clean_for_tts` ruft zuerst `schuetzen` (Marken → Platzhalter aus Buchstaben,
überstehen Zeichenfilter und Verbalisierung) und am Ende `wiederherstellen`
(lesbare deutsche Form). `SpeachesTts._parameter` übersetzt mit `marken=True`
(nur der Antwort-Dienst, Profil `tts_marken`), sonst `entfernen`; ebenso
`piper_synth` und `ReplyRecorder` (dessen Text dient der Nachprüfung). Die Regel
für den Brain (`locale.openclaw_marken_regel`) hängt nur mit Schalter an der
Voice-Anweisung — Telegram-Chats ohne Sprache bekommen sie nicht.

Hörtest 2026-11-22 (Jochen, Stimme edgar_3, jede Marke einzeln):
gut — `[laughter]`, `<laughter>…</laughter>` (bei tiefer Stimme dezent),
`[breath]`, `[quick_breath]`, `[cough]`, `[mn]`, `[hissing]`,
`[vocalized-noise]`, `<strong>`; `[lipsmack]` klang nach Schnalzer (deshalb
`[schnalzen]`); `[sigh]` unsicher; nichts zu hören: `[clucking]`, `[noise]`.
`inference_instruct2` (fröhlich/traurig/wütend/leise) verworfen: starker
englischer Akzent („loool“), weil instruct2 die Sprach-Token der Stimmprobe für
das LLM weglässt. Falle dabei: mit `zero_shot_spk_id` verwirft CosyVoice einen
übergebenen prompt_text still. Tests: `tests/test_tts_marken.py`.

### Nebenwirkung: ReSpeaker-Wiedergabe läuft jetzt über den Media-Player

`RespeakerSink.play_wav` benutzte die ESPHome-**Announce-API**. Die beendet die
`voice_assistant`-Session des ESP (`handle_stop` → EOS), weshalb am Ende der
Methode `press_start_button()` stand. Folge: der Assistenz-Rechner war während **jeder**
Ansage taub — kein Wakeword, kein Barge-in, nichts. Jetzt geht die Wiedergabe
direkt über die `media_player`-Entity (`media_player_command(media_url=…,
announcement=True)`); die VA-Session bleibt unberührt, der Mic-Strom läuft
durch die Ansage hindurch, und das Echo nimmt der XVF3800 per AEC weg (er hat
die Referenz auf dem I2S-Ausgang). Zweiter Gewinn: eine Announce-Wiedergabe war
nicht abbrechbar, ein Media-Player-STOP ist es.

Kein Firmware-Wechsel nötig — die Entity samt `announcement_pipeline` steht
schon in `esphome/respeaker.yaml`. Das **Ende** der Wiedergabe wird seither am
Zustand des Players erkannt (ANNOUNCING → nicht mehr ANNOUNCING) statt an der
Announce-Antwort; bleibt das Zustands-Event aus, fällt die Senke auf die Länge
der WAV-Datei zurück, damit ein Turn nicht hängt. Die Player-Befehle gehen über
`loop.call_soon_threadsafe` und nicht wie die LED-Befehle direkt in den
asyncio-Client: ein verschluckter Wiedergabe-Befehl ließe einen Turn hängen,
eine verschluckte LED-Farbe nicht.

## ReSpeaker-Firmware: bauen, flashen, aufheben

**Eine erfolgreich getestete Firmware wird aufgehoben** (Jochen, 2026-10-02):

```bash
esphome/firmware_sichern.sh respeaker.yaml "was getestet wurde"
```

legt den letzten Build mit Zeitstempel, ESPHome-Version und Git-Stand unter
`~/esphome-firmware/<gerät>/` ab — **außerhalb des Repos**, denn eine gebaute
Firmware enthält WLAN-Passwort, OTA-Passwort und API-Schlüssel, und das Repo
ist öffentlich. `firmware.factory.bin` ist für USB (`esptool write_flash 0x0`),
`firmware.ota.bin` für OTA.

Anlass: am 2026-10-02 hat der erste Build mit ESPHome 2026.9 das
Build-Verzeichnis neu erzeugt und dabei die einzige Kopie der laufenden
April-Firmware gelöscht, samt der Quellen, aus denen sie entstand. Daraus
zwei Regeln:

- **Vor einem Flash muss es einen Rückweg geben:** die zuletzt getestete
  Firmware im Archiv, oder eine USB-Vollsicherung vom Gerät
  (`esptool read_flash 0 0x800000 …`, XIAO per USB am Assistenz-Rechner). Der
  OTA-Rollback des ESP32 springt nur zurück, wenn die neue Firmware gar nicht
  startet — nicht, wenn sie schlechter klingt.
- **Vor einem Wechsel der ESPHome-Version das Build-Verzeichnis
  (`esphome/.esphome/build/`) sichern**; ein Build kann es komplett ersetzen.

Gebaut wird mit `esphome-venv/bin/esphome` (2026.9.1). Die externen
Komponenten in `esphome/respeaker.yaml` hängen an vollen Commit-Hashes mit
`refresh: never` — vorher zog `ref: main` + `refresh: 0s` jeden Build still auf
den neuesten Stand, der dann eine andere ESPHome-Version verlangte. Ein Update
ist eine bewusste Änderung dieser Refs, zusammen mit `esphome` im venv und
`min_version`.

Stand 2026-10-06: auf dem Heim-Gerät läuft **2026.9.1** (Commit `157a7fb`,
Richtungszeiger nur bei Sprachenergie), gesichert unter
`~/esphome-firmware/respeaker-openclaw/2026-10-06_1821_…/`. Die Wiedergabe
darunter wird noch beobachtet (Befund 1 unten). Ein zweiter API-Client
(`esphome logs`) hat sich dort abgemeldet, ohne die Hör-Session zu reißen.
Rückweg ist die April-Firmware (ESPHome 2026.4.0, gebaut 2026-04-23 15:02 auf
dem alten Pi) in `~/esphome-firmware/respeaker-openclaw/2026-04-23_1502_…/`,
per OTA:
`esphome upload esphome/respeaker.yaml --device <ip> --file …/firmware.ota.bin`.

**2026.9.1 im Fablab getestet und zurückgenommen (2026-10-02 19:45–19:56).**
Zwei Befunde, beide vor dem nächsten Versuch zu klären:

1. **Wiedergabe zeitweise verstümmelt** (Jochen, vor Ort). Mit der
   Mai-Firmware unmittelbar davor klang derselbe Ablauf sauber. Ursache
   offen; der Lautsprecher-Puffer ist es nicht (Default jetzt 500 ms).
2. **Die Hör-Session riss ab, als sich ein zweiter API-Client abmeldete**
   (`esphome logs`). Verbindung blieb stehen, Audio kam keins mehr — sichtbar
   nur an der CPU-Last des Assistenten (≈ 4 % statt ≈ 30 %). Erst ein
   Neustart des Assistenten (neue Verbindung, „Start Listening") half.
   Getrennt davon, auch in der alten Firmware: `api: on_client_disconnected`
   setzt den LED-Ring zurück, egal welcher Client ging.

Was der Test geliefert hat: die Ist-Werte des XVF3800 (Fablab-Gerät, DSP
1.0.7) — `AUDIO_MGR_MIC_GAIN` 90, `AUDIO_MGR_REF_GAIN` 8, AGC an mit Maximum 32
und Zielpegel 0,0045, `PP_MIN_NS`/`PP_MIN_NN` 0,15/0,51, `AUDIO_MGR_OP_L`
(8,0), `AUDIO_MGR_OP_R` (7,3). Die Seeed-Firmware setzt also eigene Werte,
die Doku-Defaults gelten nicht. Mai-Firmware samt Build-Verzeichnis liegt in
`~/esphome-firmware/respeaker-fablab/` (Assistenz- und Fablab-Rechner).

**Kanal 1 ist schon der ASR-Strahl (gelesen 2026-12-31, Heim-Gerät).**
`AEC_ASROUTONOFF` 1, `AEC_ASROUTGAIN` 1,0: Kategorie 7 trägt damit die
ASR-Ausgänge je Strahl, `(7,3)` ist der Auto-Select-Strahl aus allen vier
Mikrofonen, feste Verstärkung, ohne AGC. Bis dahin stand in Firmware und
Werkzeugen „AEC-Residual von Mikrofon 3, ohne Beam“ — falsch. Kanal 0 `(8,0)`
ist der Kommunikations-Strahl mit Rauschunterdrückung und AGC (die Option
heißt historisch „ASR-Strahl“). Der Oktober-Vergleich lief also Strahl gegen
Strahl, nicht Einzelmikrofon gegen Strahl. Dazu gelesen: `AEC_HPFONOFF` 2
(Hochpass 125 Hz), `PP_DTSENSITIVE` 0, `PP_AGCGAIN` 32 (am Maximum),
`AUDIO_MGR_MIC_GAIN` 90, `AUDIO_MGR_REF_GAIN` 8 — wie im Fablab.

## Profile System

„Assistenz-Rechner" heißt hier der Rechner, auf dem `voice_assistant` läuft
und der den Audio-Strom des ReSpeakers empfängt — heute ein x86-Rechner mit
GPU. Früher war das ein Raspberry Pi; wo im Code oder in alten Notizen „der
Pi" steht, ist dieser Rechner gemeint. Hostnamen stehen bewusst nicht hier
(öffentliches Repo), sondern in `config.yaml` (`hostname_map`).

Das Profil wird per `GASTON_PROFILE` oder über `hostname_map` (Teilstring des
Hostnamens) gewählt. In `config.yaml` (nicht im Repo) stehen das Profil des
laufenden Betriebs (`mode: respeaker`, Aktuator, Überwacher) und ältere
Pi-Profile, teils noch im flachen Schema.

Jedes Profil hat einen **`mode`**-Schalter:

- `mode: local` — ALSA-Mic + ALSA-Speaker + openwakeword auf dem Assistenz-Rechner
- `mode: respeaker` — Mic + LED-Ring + optional Speaker über ReSpeaker XVF3800 + XIAO ESP32-S3
  (ESPHome Native API). Das Wakeword läuft auch hier als openwakeword auf dem
  Assistenz-Rechner gegen den Audio-Strom, nicht als `micro_wakeword` auf dem ESP.

Das alte flache YAML-Schema wird weiter akzeptiert und als `mode: local`
interpretiert (Rückwärtskompatibilität in `voice_assistant/config.py`).

Optionaler Profil-Block `wakewords:` (Multi-Wakeword + Routing, siehe
`Wakeword_Studio_Spec.md`): je Eintrag `bundle` (Name unter
`models/wakewords/<bundle>/` oder eingebautes openwakeword-Modell wie
`hey_jarvis`), plus optional `session`, `ack`, `tts_voice`, `threshold` —
fehlende Felder fallen auf die Profil-Defaults zurück. Fehlt der Block ganz,
verhält sich das Profil wie bisher (ein `hey_jarvis`-Eintrag). Beim Trigger
merkt sich `assistant.py`, welches Wakeword gefeuert hat, und nutzt dessen
`session`/`tts_voice` für den OpenClaw-Turn (Sprecher-Stimmenauflösung hat
weiterhin Vorrang vor der Wakeword-Stimme).

## Key External Dependencies

| Service | URL | Purpose |
|---|---|---|
| Speaches (GPU container) | `http://<speaches-host>:8000` | STT + TTS (OpenAI-compatible) |
| OpenClaw | `http://127.0.0.1:18789/v1/responses` | AI brain, SSE-streaming, session-based |
| WLED controller | `wled_controller.py` (repo-local) | LED-Status |
| Piper TTS | `~/.local/share/piper/*.onnx` | Lokaler TTS-Fallback |
| Telegram Bot API | `https://api.telegram.org/...` | Mirror queries and replies |
| ReSpeaker (ESPHome) | `<host>:6053` | Native API (Audio-Stream, Wakeword-Events, LED-Ring) — optional |

STT/TTS beide nutzen 60-Sekunden-Cooldown nach Fehler vor erneutem
Speaches-Versuch (`services/speaches.py:SpeachesState`).

### STT-Kette (seit 2026-10-05)

**Qwen3-ASR → Parakeet → Speaches/medium → faster-whisper-small**, jede
Stufe fällt bei Fehler auf die nächste (`SttPipeline`). Qwen läuft als
Container `llamacpp-qwenasr` (openclaw-voice-stack, Q8, Port 8094) und bekommt
Wakewort + je Ziel den ersten Namen aus `/capabilities` als Kontext
(`stt_llamacpp_url`, `services/stt.LlamaCppAsrStt`, Leck-Schutz
`ist_kontext_leck`). **Die Sprache ist fest Deutsch** (`stt_llamacpp_sprache:
German`, seit 2026-10-15, Jochen): ohne Vorgabe riet Qwen sie je Aufnahme
und schrieb bei leisen Aufnahmen Niederländisch oder Polnisch. Gemessen über
373 archivierte Aufnahmen mit Live-Kontext: 363 gleich, die 10 anderen
vorher fremdsprachig oder leer. Preis: ein Fernseh-Fehltrigger, vorher leer,
wird zu „Abendlicht.“ — Laya fragt dann zurück, Gemma würde schalten.
**Wartezeit auf Qwen wächst mit der Aufnahme** (`LlamaCppAsrStt.wartezeit`,
seit 2026-12-05): 5 s + 1,5 × Länge, mindestens `timeout` (15), höchstens
40 s (der Hauptloop gibt die STT nach 60 s auf). Fablab (Tesla M60) braucht
~0,85 s je Sekunde Audio; mit fest 15 s fielen am 2026-11-27 neun lange
Aufnahmen auf Speaches-small zurück. Nur `transcribe()`, die Wake-Prüfung
ruft `_anfrage` direkt und behält ihre kurze Frist.
Parakeet rechnet im Assistenten auf der CPU
(`stt_onnx_model`, `OnnxAsrStt`). `speaches_stt_model` bleibt medium — das ist
auch das Modell der Messwerkzeuge.

Gemessen (Messreihe im Docstring von `tools/stt_vergleich.py`, Hörproben in
`testsets/stt_referenz.jsonl`): am Aktuator Qwen 93/2/0, medium 88/7/1,
Parakeet 83/11/1; bei Brain-Fragen Qwen ≈ medium, Parakeet schwächer. Qwen
schreibt wortgetreu (Wiederholungen, Satzabbrüche) — **Transkripte nie „nach
Sinn“ bewerten**, das hat am 2026-10-05 drei richtige Qwen-Sätze zu
„erfunden“ erklärt. Nur blind gehört zählt.

Grafikspeicher (3060 Ti, 8 GB) reicht nur, weil **ser auf der CPU** läuft
(openclaw-voice-stack `384f117`): Qwen ~3,1 GB, Laya 1,8, Speaches (medium,
Piper, Diarization) Rest; Lasttest-Spitze 7,0 GB. Alles auf der GPU mit ser:
Qwen OOM bzw. Speaches-Diarization HTTP 500. Die Stimmungsanalyse bekommt
nur die ersten 10 s (`workers._MOOD_MAX_SEC`), sonst überschreitet ser auf
der CPU bei langen Aufnahmen die 2-s-Wartegrenze.

Sprechererkennung: siehe „Sprecher-Verifikation“ unten — statt ~2 s
Diarization ~50 ms auf der CPU.

## State Machine

Fünf Zustände in der Hauptschleife (`voice_assistant/assistant.py`):

1. **LISTENING** — WakewordEngine bekommt jeden 16-kHz-Chunk; triggert bei Score über
   dem Wakeword-Threshold (Config > manifest.yaml > Default 0.65)
2. **RECORDING** — Chunks werden gesammelt; endet bei Stille nach Sprache oder
   am Deckel. Zwei Parametersätze, siehe „Endpointing" unten
3. **PROCESSING** — wartet auf STT-Ergebnis aus `state.stt_queue`
4. **WAITING** — wartet auf `state.reply_done_event` (openclaw_worker setzt es).
   Hier läuft zugleich das Barge-in-Fenster: mit `barge_in.enabled` gehen die
   Chunks durch eine ZWEITE Wakeword-Instanz, statt verworfen zu werden
   (siehe „Abbruch mitten im Turn")
5. **PAUSE** — 1 s Totzone bevor es zurück in LISTENING geht

### Endpointing: Dialog vs. Kommando

Wann eine Aufnahme endet, hängt davon ab, ob der Nutzer das „Ja?" abgewartet
hat. Wer durchspricht (Ein-Satz), meint fast immer einen kurzen Schaltbefehl
für den Aktuator — da zählt Tempo und Denkpausen kommen nicht vor. Wer wartet,
stellt meist etwas Komplexeres, das an den Brain geht.

| | Nachlauf (Stille bis Ende) | Deckel |
|---|---|---|
| Dialog (Ja? abgewartet, Follow-ups) | `silence_seconds` (2,0 s) | `RECORDING_MAX_SEC` (30 s) |
| Kommando (Ein-Satz) | `command_silence_seconds` (1,0 s) | `command_max_seconds` (8 s) |

Der Kommando-Modus wird **nicht** schon von der Ein-Satz-Einstufung scharf,
sondern erst nach `_COMMAND_MIN_SPEECH_SEC` (0,5 s) tatsächlicher Sprache. Der
Ein-Satz-Entscheid fällt 0,4 s nach dem Trigger und spricht auch auf den
Ausklang des Wakewords an — ohne diese Sperre stirbt eine Aufnahme in der
Denkpause direkt nach „Gaston" und das Kommando ist komplett weg (belegt an
`20260730_181211`; 30 von 37 protokollierten Entscheidungen lauten
„Ein-Satz", der Erkenner springt also leicht an).

Seit 2026-10-04 zählt für diese Sperre nur Sprache ab 25 % des
Wakewort-Pegels (`_COMMAND_MIN_LEVEL_RATIO`). Anlass war `20261004_134706`:
„Gaston", dann gewartet. Eine leisere Hintergrundstimme füllte die 0,5 s, und
der Kommando-Modus schnitt nach 1 s ab. Gegen das Archiv ist das **nicht**
vermessen (bewusst, Jochen); der Fehlschlag wäre gutmütig, es gäbe 2 s statt
1 s Nachlauf. Die Ein-Satz-Entscheidung selbst (kein „Ja?") bleibt
ungeschützt. Dafür fängt der Verarbeitungsschritt sie ab: besteht das
Transkript eines Erst-Turns nur aus dem Wakewort (`_ist_nur_wakewort`), wird
das „Ja?" nachgeholt und eine Dialog-Aufnahme geöffnet, statt „Gaston." an
den Brain zu schicken. Das gilt einmal je Trigger, nicht nach Follow-up,
Rückfrage oder Barge-in. `endpoint.log`: `ausgang=nur_wakewort`, danach
`nach_nur_wakewort`, außerdem `wake_rms` und `laute_sprache_s` je Aufnahme.

**Das eigene „Ja?“ ist keine Eingabe (seit 2026-11-08).** Die
Echo-Unterdrückung lässt das kurze „Ja?“ durch, Qwen liest den Pegelstoß
0,3–0,9 s nach dem Abspielen als „Ja.“, „So. Da.“ oder „Danke.“ — fünfmal
ging so etwas an den Brain. Erstes Netz: der VAD zählt die erste Sekunde
nach dem „Ja?“ nicht als Sprache (`_ACK_ECHO_SEC`); folgt eine
Nachlauflänge lang nichts, endet die Aufnahme als „keine Sprache“
(`reason=kein_start_nach_ja`), ohne STT. Zweites Netz (`ack_echo.py`): reine
„Ja.“-Sätze am Rand des Transkripts fallen weg; bleibt nichts,
`ausgang=nur_ack_echo`, Änderungen als `result: "ack_echo"`. Verworfen,
gemessen: das Echo aus dem Audio schneiden (Qwen erfindet Sätze, echte
Befehle gingen kaputt). Das erste Netz ist nur sicher zusammen mit dem
folgenden Punkt — ohne ihn gingen Befehle im Pre-Roll verloren (14 im Archiv). Dazu **kein verspätetes „Ja?“**:
stehen im Wake-Clip-Text der Schranke ≥ 2 Wörter hinter dem Wakewort
(`_BEFEHL_IM_CLIP_WOERTER`), war der Befehl schon gesagt, bevor der Trigger
feuerte (langer Streak). Dann kein „Ja?“, der Pre-Roll zählt als Sprache,
Kommando-Nachlauf; `ack` trägt `befehl_im_wakeclip`. Erfindet Qwen Wörter,
holt `_ist_nur_wakewort` das „Ja?“ nach. Tests: `tests/test_ack_echo.py`.

**Langer Auftrag ohne Pause (seit 2026-12-13).** Am Kommando-Deckel (8 s)
wird nicht geschnitten, solange die letzte laute Sprache (≥ 25 % des
Wakewort-Pegels) höchstens 1 s zurückliegt: einmal auf den Dialog-Deckel
(30 s), Nachlauf bleibt 1 s, nie beim Barge-in (`_deckel_verlaengern`,
endpoint.log `deckel_verlaengert`). Anlass: man spricht nach „Gaston“
inzwischen einfach weiter; seit 2026-11-08 endeten 12 von 141
Kommando-Aufnahmen am Deckel, fast alle lange Brain-Aufträge mitten im Satz
abgeschnitten. Bewusst nicht gegen das Archiv vermessen (Jochen). **Seit
2026-12-19 nur, wenn bis zum Deckel mindestens die Hälfte laute Sprache
war** (`_DECKEL_MIN_LAUT_ANTEIL`): „So, spiel die Musik weiter.“, 5 s fast
Stille, ein Geräusch am Deckel verlängerte um 3,6 s (Anteil 0,10). Die 19
abgeschnittenen echten Aufträge im endpoint.log lagen bei 0,60–0,87. Tests:
`tests/test_deckel_verlaengern.py`.

**Follow-up ohne Sprache endet nach 10 s** (`_FOLLOWUP_START_SEC`, seit
2026-10-15), vorher erst am 30-s-Deckel (Jochen: „bleibt sehr lang aktiv“).
Die Grenze ist geschätzt, nicht gegen ein Archiv gemessen: Follow-up-Aufnahmen
werden nicht archiviert, im endpoint.log lag der Einsatz (obere Schranke aus
Dauer − Nachlauf − Sprechzeit) im Median bei 1,5 s, bei 9 von 200 über 10 s.
Seither steht der echte Einsatz als `sprache_ab_s` im endpoint.log — daran
nachjustieren. Dazu kann der Brain das Fenster selbst zulassen:
`NO_FOLLOWUP` (bis 2026-10-16 `KEIN_FOLLOWUP`, wird weiter erkannt) am Ende der Antwort (`openclaw.ohne_followup`, Regel in
`_DEFAULT_VOICE_INSTRUCTION`, weil die jede Spracheingabe begleitet) → kein
Follow-up, das Wort wird vor TTS und Telegram entfernt. Tests:
`tests/test_kein_followup.py`.

**Der eigene Beep ist keine Antwort** (`_followup_nur_blip`, seit 2026-10-15): er kommt im Mikrofon an, der VAD sah 7 Chunks (0,28 s) Sprache, und nach 2 s Stille ging das Fenster zu, bevor jemand antwortete. 16 von 275 Follow-ups im endpoint.log, alle mit VAD-Anteil ≤ 0,14 und leisem Pegel; echte kurze Antworten („ja“) lagen bei ≥ 0,28. Wäre die Aufnahme beim Stille-Ende ohnehin am VAD-Gate gescheitert, wird sie ohne den Blip weitergeführt.

**Kein Follow-up, solange eine Ansage aussteht; leise und fremd wird verworfen (seit 2026-10-21).** Anlass 21:39: der Brain hatte „das Ergebnis sage ich dir gleich“ geschickt, die `voice_speak_text`-Ansagen warteten, das Fenster hörte Rauschen (Spitze 622), Qwen machte daraus „Ich bin ein kleiner Junge.“. `state.ansage_wartet()` zählt über `announce_queue.unfinished_tasks` (nicht `qsize()`: der Worker hält die erste Ansage schon in der Hand). Und eine Follow-up-Aufnahme mit Spitze < `_FOLLOWUP_LEISE_SPITZE` (2500) UND Sprecher `unbekannt` geht nicht an den Brain (`ausgang=followup_leise_fremd`, `spitze` im endpoint.log). Nur die Kombination trägt: kurze echte Antworten sind oft `unbekannt` („Dem Monitor ein“, 0,10), aber laut. Messung über 83 Follow-ups im Kommentar an der Konstante; nicht gehört, Follow-ups werden nicht archiviert. Tests: `tests/test_kein_followup.py`.

**Ansagen des Brains laufen schon im Turn (seit 2026-10-21).** Ein OpenClaw-Turn endet erst, wenn das Modell ohne Tool-Aufruf antwortet; Text neben Tool-Aufrufen kommt bei GLM (Gateway hält ihn zurück) nie an, und `sessions_spawn` ist für main gesperrt, „im Hintergrund“ gab es also nie. `voice_speak_text`-Zwischenmeldungen warteten deshalb bis zum Turn-Ende (6 von 8 seit 2026-10-16, bis 5 min). Jetzt spricht der announce-worker reinen Text (= vom Brain) auch in STATE_WAITING, gebunden an `turn_control.turn` (Barge-in verwirft), ohne `daempfen()` (die Turn-Logik dämpft über `tts_lock`); Tupel (Timer, Mikro) warten weiter auf LISTENING. Voice-Direktive und AGENTS.md („Reaktion bei längeren Aufgaben“) sagen jetzt: Zwischenmeldung per `voice_speak_text`, im selben Zug weiterarbeiten, Schlussantwort ohne Wiederholung. Tests: `tests/test_ansage_im_turn.py`.
Die Wiederholung verbietet seit 2026-10-30 der Code (`state.TurnAnsagen`): der
Brain hielt sich 0 von 3 Mal an die Regel und sagte die Ansage wortgleich als
Schlussantwort noch einmal (07:20, zweimal gesprochen, zweimal im Chat). Sätze
der Schlussantwort, die im selben Turn schon angesagt wurden, werden weder
gesprochen noch gespiegelt (Vergleich ohne Satzzeichen/Groß-klein);
`pending_reply_text` behält die ganze Antwort, das Follow-up bleibt. Die erste
Ansage im Turn spiegelt vorher die Eingabe 🎤. Tests:
`tests/test_ansage_doppelt.py`.
Seit 2026-10-21 23:12 im Versuch: **Sub-Agents für main frei** (`openclaw.json`, Sicherung `openclaw.json.bak-vor-subagents-20261021`), `sessions_yield` bleibt gesperrt, Sub-Agents ohne `voice_speak_text` (`tools.subagents.tools.deny`). Lange Aufgaben: abgeben, Turn kurz beenden, das Ergebnis kommt als eigener Turn in den Hauskanal zurück und wird per `voice_speak_text` angesagt (AGENTS.md). Offen: ob Telegram das Ergebnis doppelt bekommt (Gateway-Zustellung + 🔊-Spiegel der Ansage).

**Warum überhaupt zwei Sätze:** Bei laufendem Fernseher endete die Aufnahme
nie — die Sprechpausen einer Störquelle sind ~1,7 s lang und setzen den
Stille-Zähler vor der 2-s-Schwelle zurück. Ein Turn lief so 21,9 s bis zum
Deckel (2026-08-01). Es braucht dafür keine Sprache im Hintergrund, nur
irgendein Geräusch alle ~1,5 s: `_chunk_speech_stats` verodert die vier
20-ms-VAD-Frames eines Chunks, ein einziger Frame genügt.

**Parameter nur gegen `tools/endpoint_replay.py` ändern.** Das Werkzeug spielt
die Endpointing-Logik über die archivierten `*_rec.wav` (siehe
`TRIGGER_AUDIO_DIR`) und weist per STT nach, ob ein Schnitt ein Kommando
zerschneidet. Gemessen am 2026-08-01 über die 30 Ein-Satz-Turns im Archiv:
Median 7,0 s → 5,8 s, kein einziges der 22 ausgeführten Kommandos beschädigt.
Zwei Fallen, die dabei beide zugeschlagen haben: den Pre-Roll muss das Replay
überspringen (der VAD sieht ihn im Betrieb nie, sonst zählt das Wakeword als
Sprache), und ein reiner Wortvergleich taugt nicht als Verlustkriterium —
STT-Varianten wie „Gastro-Monitor an" / „Gastro Monitoren" sehen aus wie ein
abgeschnittenes Kommando. Verlust wird deshalb aus der VAD-Spur bestimmt.

`endpoint.log` bekommt pro Turn `mode`, `rms_p10/median/max` und
`vad_frame_ratio` — der Rohstoff, um später zu entscheiden, ob eine
Pegelschwelle (`vad_voice_rms_min`) oder ein Frame-Anteil-Gate den Fernseher
vom Sprecher trennen kann. Geschrieben wird die Zeile auf **jedem** Ausgang,
auch bei Stopp-Wort und „keine Sprache" (`_flush_endpoint`); vorher fehlten
ausgerechnet die kaputten Aufnahmen im Log.

### Pegel-Gate (`wake_rms_min`)

Neben dem Score-Gate gibt es ein Pegel-Gate: der RMS des lautesten 300-ms-
Fensters im `wake_ring` muss eine Schwelle erreichen, sonst feuert der
Trigger nicht. Blockt leise Fehltrigger, die am Score-Gate vorbeikommen. Per
Profil-Parameter `wake_rms_min`, Default `0.0` = **aus** — ohne den Eintrag
verhält sich ein Profil wie bisher. Bewusst ein eigener Parameter, nicht
`vad_voice_rms_min` (der ist fürs VAD/Endpointing in Gebrauch). Unterschreitet
der Pegel die Schwelle, wird der Streak als Near-Miss mit `failed_on: "min_rms"`
und dem gemessenen `rms` archiviert, nicht getriggert — sonst verschwände
genau das, was man beobachten müsste. Die Schwelle gehört ins Profil, nicht
ins Bundle (`manifest.yaml`), denn sie hängt an Mikrofon und Gain.

**Änderungen an dieser Schwelle nur gegen `tools/wake_rms_replay.py`.** Das
Replay spielt die Pegelregel über das Archiv und zeigt, was sie geändert
hätte — analog zu `endpoint_replay.py` und `actuator_grammar_test.py`. Die
Rechnung ist in Replay und Live identisch (beide importieren
`loudest_window_rms` aus `voice_assistant/wake_rms.py`). Messreihe und
Begründung für den aktuellen Wert (seit 2026-12-06: **200**, davor 400 ab
2026-08-22, davor 300): Docstring des Werkzeugs. **Das Replay rechnet die
Anfangs-Schranke nicht mit** — mit ihr blockte 400 vor allem leise echte Rufe
(13.11.–06.12.: 8 Rufe gegen 2 Nicht-Rufe, nach Ohr). Bekannte Schwäche: absolute RMS-Werte sind
gain-abhängig (ReSpeaker ×4) — ändert sich Hardware/Gain, verschiebt sich die
Skala. Zweite, am 2026-08-22 sichtbar gewordene Schwäche: **eine absolute
Schwelle muss zugleich für den leisen Morgen und den lauten Abend passen** —
der teuerste Fehltrigger lag bei RMS 1691, der verlorene echte Ruf bei 336.

### Umgebungspegel (`umgebung:`, seit 2026-10-17, auf main seit 2026-10-27)

Jochens Idee: im Lärm (Fernseher, volles Fablab) strenger triggern; wer rufen
will, schaltet den Fernseher stumm. `umgebung.py` lernt den Ruhepegel selbst
(unteres Zehntel der Minuten-Mediane über 24 h, `umgebung.json`) und misst den
Raum gleitend (Median 30 s, ohne die letzten 3 s). Raum ≥ 4× Ruhe → Trigger
braucht ≥ 4 Frames, außer das Wakewort ist ≥ 6× so laut wie der Raum (Rufer
am Mikro). Sonst Near-Miss mit `failed_on: "umgebung"`. Jeder Trigger und
Near-Miss trägt das Feld `umgebung` im `wake_events.log`. Grundlage nur eine
grobe Messung an denselben Daten (Modul-Docstring): 6 von 9 lauten
Fernseh-Fehltriggern weg, 5 von 62 echten Rufen im Lärm verloren. Nach elf
Tagen Betrieb (17.–27.10.): 18 im Lärm geblockt (11 Geräusch/Fernseher,
3 echte Rufe, davon 2 bei der Wiederholung durchgekommen, 4 unklar/ohne
Label), 72 im Lärm durchgelassen (63 echt). Jochen: „voller Erfolg“, nach
main übernommen. Die Faktoren sind weiter nicht gegen ein Replay vermessen;
wer sie ändert, baut das zuerst. Der Barge-in ist
nicht betroffen. Ende der Aufnahme am Sprecher-Pegel ist noch offen
(hilft nur, wenn ein Mensch auslöst, nicht bei einem Fernseh-Trigger).
**`followup_im_laerm: false` (seit 2026-12-05, nur Fablab):** war der Raum vor
dem Ruf laut (dieselbe Regel), entfällt das Follow-up (Journal `🔊 Raum laut
… — kein Follow-up`, keine Zeile im endpoint.log). Anlass Fablab 2026-11-27
(Raum 960–4026, Ruhe 87): die Follow-ups nahmen Gerede auf und schickten es an
den Brain; 04.12. dort 29 Near-Misses, per Qwen alle Gerede. Daheim bleibt es
an: 5 von 22 Follow-ups seit 13.11. lagen im Lauten, nach Transkript alle
echte Antworten. Unabhängig von `scharf`, Satelliten nicht betroffen.
Tests: `tests/test_umgebung.py`.

### Aufnahme-Ende im Maschinenlärm (`vad_silero`, seit 2026-11-13)

Fablab 2026-11-04..07: mit Lasercutter-Lüftern (Grundpegel 700–1000, über
`vad_voice_rms_min` 900) hielt WebRTC-VAD 80–100 % der Chunks für Sprache,
Aufnahmen liefen bis zum 30-s-Deckel. `sprache_vad.py`: WebRTC entscheidet,
Silero (ONNX in `models/silero_vad/`) darf nur widersprechen, wenn der Chunk
leiser als `vad_silero_faktor` (2) × Raumpegel vor dem Ruf ist
(`umgebung.gleitend` zum letzten Leerlauf-Chunk, `_umg_zeit`); ohne
Raumpegel und bei Handy-Satelliten alte Regel. Silero allein war zu streng
(daheim 58 frühere Schnitte, ein „Stopp, Stopp“ weg). Gemessen (Dialog,
Qwen-Wortvergleich): daheim 12/483 früher, 0 Wörter verloren; Fablab
Lasercutter 30 s → 10,2/3,8 s. **Raumpegel wird nachgeführt (seit 2026-12-20):** je Chunk der höhere Wert aus
Raum vor dem Ruf und dem unteren Zehntel der Aufnahme (ab 1 s). Anlass Fablab
08.12.: Laser lief erst im Gespräch an, Follow-ups behielten den Raum des
ersten Rufs (172) und liefen 30 s; Replay: nur diese 2 von 261 anders
(8,6/9,4 s, wortgleich). Log: `vad_raum`, `vad_raum_max`, `silero_ueberstimmt_s`,
`vad_alt_ende_s`, `dsp_sprachenergie` (XVF3800-Sensor „Sprachenergie“, nur
Log). `followup_archivieren` legt Follow-ups als `*_followup<n>.wav` ab
(ohne Pre-Roll, darum nicht `_rec.wav`). **Änderungen nur gegen
`tools/endpoint_replay.py --dialog --silero`.** Tests:
`tests/test_sprache_vad.py`.

### Prüfung nach dem Trigger (`wake_pruefung:`, Schatten seit 2026-10-27, Schranke seit 2026-11-08)

**Seit 2026-11-08 verwirft das Anfangs-Maß wirklich** (`schranke: true`,
`anfang_grenze` −6,5): in der ersten Live-Woche mit Ohr-Labels lagen echte
Rufe alle ≥ −5,05, Fehlauslöser alle ≤ −8,2 (Zahlen in
`WAKEWORD_PROCESS.md`, „Schranke Anfangs-Maß“). Die Aufnahme läuft während
der Prüfung weiter; nur „Ja?“ und das Aufnahme-Ende warten (`schranke_wartet`
in STATE_RECORDING, höchstens `wake_pruefung.frist_s`, Default 2 s; Fablab seit 2026-12-19 3 s: dort dauert die Prüfung 1,1–2,0 s, lange Gesprächs-Clips länger als kurze Rufe, und 3 von 6 Frist-Fällen waren Gespräch). Ausfall von Qwen
oder Frist → durch, ein toter Dienst darf keine Rufe kosten. Verworfen →
Near-Miss mit `failed_on: "anfang"` (Jochen: „auf jeden Fall log, mit
Grund“), Trigger-Zeile und Wake-Clip entstehen erst nach dem Urteil. Rückweg:
`schranke: false`. **Fläche rettet (`flaeche_durch`, daheim 8,5 seit
2026-12-30):** darüber verwirft das Anfangs-Maß nicht allein
(`flaeche_rettet` im Log). Anlass: „Gaston, spiel mal …“, Score 0,99 über
11 Frames, Qwen las „Kastor spielt.“ (−6,549). Seit 08.11. lagen 4
verworfene über 8,5, alle echte Rufe per Ohr (leise), der höchste
Fehlauslöser bei 8,1. Die Fläche hängt am Modell, im Fablab aus.
**`anfang: auto` (seit 2026-12-09)** nimmt den Anfang je
Wakewort aus dessen Manifest (`text_erkennung.anfang`, sonst 4 Buchstaben des
längsten Worts aus `display`: Gaston → „Gast“, Mister Handy → „Mist“);
eingebaute Modelle (`hey_jarvis`) gehen ungeprüft durch. Im Fablab ohne
Schatten scharf (Jochen), weil das Archiv dort dieselbe Lücke zeigte
(49 Rufe ≥ −3,6, 6 Fehlauslöser ≤ −8,3). Der Rest des Abschnitts beschreibt
die Schatten-Zeit.


Jochens Idee: das Modell darf großzügig hören, eine zweite Stufe sortiert
Fehlauslöser danach aus. `wake_pruefung.py` rechnet bei jedem Trigger die
Fläche der Score-Kurve (Summe über der Schwelle) und lässt Qwen den Wake-Clip
transkribieren (ohne Kontext, der lässt Qwen Gaston erfinden; ~0,1 s). Hohe
Fläche oder das Wort im Text (`anrede_im_text(..., woerter=None)`, das Wort
steht im Wake-Clip am Ende) → durch, sonst `haette_verworfen`. **Nur Log**
(`wake_pruefung.jsonl`), am Turn ändert sich nichts. Offline an v5 gemessen:
5 von 15 Fehlauslösern blieben, 61 von 64 Rufen (Zahlen und Grenzen in
`WAKEWORD_PROCESS.md`). Erst nach Ohr-Review der `haette_verworfen`-Fälle
wird daraus eine Schranke. Verworfen: zweites Modell als Gegenprobe (nicht
nachvollziehbar), Richtung (Mikro an der Wand, Fernseher und Sprecher aus
derselben Richtung), Fernseher-Zustand (der Umgebungspegel deckt Lärm schon
vor dem Trigger ab). **Seit 2026-10-31 zusätzlich das Anfangs-Maß**
(`anfang: Gast`): Qwen schätzt an jeder Wortgrenze, wie gut „Gast…“ passt
(erzwungene Grammatik, Logprobs vor der Grammatik,
`LlamaCppAsrStt.anfang_logprob`). Unabhängig von der Schreibweise („Ganz
toll. Also.“ war ein echter Ruf). Gemessen: echte Rufe 205/223 statt 190
(Wortregel), Ohr-Fehlauslöser beide 0/23. Eigenes Urteil
`haette_verworfen_anfang`, die alte Regel bleibt daneben. Tests:
`tests/test_wake_pruefung.py`.

**Gelabelte Clips gehören gesichert, bevor das Archiv sie löscht.**
`TRIGGER_AUDIO_DIR` räumt beim Service-Start alles älter als
`TRIGGER_AUDIO_MAX_AGE_DAYS` ab; die Labels dazu leben unbegrenzt weiter. Am
2026-08-22 hat ein Neustart 56 Dateien gelöscht, darunter das Audio zu 6 per
Ohr gefällten Urteilen — die Messbasis des Replays fiel still von 26 auf 20
belegte Fehltrigger. Seither verschont `_cleanup_trigger_audio` ungesicherte
Ohr-Urteile, und `tools/wake_corpus.py` hebt gelabelte Clips in einen
Dauer-Korpus (`sichern`), meldet Erosion (`bilanz`) und misst das laufende
Bundle gegen den Korpus (`messen` — die Vorher-Zahl fürs Nachtraining).
`sichern` zieht seit 2026-10-31 geänderte Labels nach (Ordner wechseln, ein
Selbst-Label ohne Regel dahinter → `zurueckgezogen/`). Anlass: ein Abbruch
per Stopp-Wort labelte den Barge-in-Clip mit echtem „Stopp, Gaston“ als
Fehltrigger (`wake_triage._selbst_labels`, Tests
`tests/test_wake_selbst_labels.py`).

## Threading Model

- STT läuft in eigenem Thread, Ergebnis über `state.stt_queue`.
- Bestätigungs-TTS ("Ich habe verstanden: …") läuft in eigenem Thread (`ReplySpeaker`).
- `_openclaw_turn` in eigenem Thread: OpenClaw anfragen → Telegram spiegeln
  → Antwort satzweise vorlesen → `state.reply_done_event` setzen.
- `ThinkingWorker` feuert Lebenszeichen-Phrasen mit wachsendem Abstand
  (erster nach gesprochener Länge, dann ~25 s ×1.5 pro Wiederholung, max
  120 s), wenn OpenClaw zu langsam antwortet.
- `state.tts_lock` verhindert überlappende Audio-Wiedergabe. Er ist zugleich die
  Auskunft „es spricht gerade jemand von uns" — daran hängt das Barge-in-Fenster
  bei `while_speaking: false`.
- `state.turn_control` (`TurnControl`) trägt die Nummer des laufenden Turns.
  Jeder Worker fragt `turn_stopped(nr)` vor folgenreichen Schritten; ein
  Abbruch schließt registrierte Closer (SSE-Verbindung, Wiedergabe-Prozess).
  Siehe „Abbruch mitten im Turn".

## OpenClaw Request Format

Voice-Anfragen tragen eine Prompt-Direktive (Default:
`config.py:_DEFAULT_VOICE_INSTRUCTION`, pro Profil überschreibbar), **seit
2026-10-24 im Feld `instructions`** (`openclaw._payload`, Schalter
`openclaw_instructions`). Das Gateway setzt sie unter „## Conversation
Context“ in den Systemprompt dieses einen Turns und speichert sie nicht.
Im `input` steht nur, was zur Aufnahme gehört, plus eine kurze Erinnerung
(`locale.openclaw_voice_erinnerung`):

```
🎤 [Sprecher: jochen] {user_text}

[Akustische Stimmungsmessung …]   (optional)
[Hinweis zur Aufnahme …]          (optional: Anrede, Satellit, unklar)

[Wird vorgelesen: Fließtext, ohne Listen und Markdown.]
```

Ohne die Erinnerung schrieb Gaston Listen (die TTS liest „1.“ als „ersten“),
und ohne den Verweis auf `voice_enroll_speaker` in der Regel holte er dessen
Beschreibung nie und nannte den Trainingssatz nicht. Gemessen, siehe Werkzeug.
Ein unbekannter Sprecher darf einen neuen Namen anlernen, eine bestehende
Referenz überschreibt nur ein erkannter (`enroll_server.ueberschreiben_verweigert`,
Jochen 2026-10-24; Regel auch in AGENTS.md und in der Werkzeugbeschreibung).
Seit 2026-11-11 meldet der Anlern-Dienst jedes Anlernen, Erneuern und Löschen
selbst in den Telegram-Kanal des Profils, mit dem dabei erkannten Sprecher:
ein freier Name („felix“) ist sonst eine Identität, die jeder anlegen kann.

Vorher hing die Direktive am Transkript: bei jeder Sprachnachricht im
Sitzungsverlauf, im Gedächtnis-Index und im Dreaming, das ihre Beispiele für
Gesprächsinhalt hielt (ein Beispielname wurde zum Traummotiv; Bericht
im MemPalace `gaston-voice-assistant/decisions`, 2026-10-24). Daraus: **keine
Werkzeug-Anleitungen in die Direktive**, die gehören in die
Werkzeugbeschreibung (OpenClaw lädt sie bei Bedarf, der Name steht immer in
der Werkzeugliste). **Änderungen an der Direktive nur gegen
`tools/voice_instruction_test.py`** (Probe-Sessions, danach samt
Gedächtnisspuren gelöscht; Incognito hing am 2026-12-04; Messreihe im Docstring).

Die Direktive ist im Mandats-Stil formuliert (Ziel/Blickweise statt
Einzelregeln): gesprochene Antwort in Fließtext, Zahlen/Daten ausgeschrieben,
und "Du hütest den Sprachkanal" — bei Aufgaben, die (auch erst mitten in der
Arbeit erkennbar) länger dauern, sofort kurze Rückmeldung geben, im
Hintergrund weiterarbeiten und das Ergebnis per `voice_speak_text` ansagen.

Anfragen laufen per SSE-Streaming; der Read-Timeout
(`OPENCLAW_STREAM_TIMEOUT`, 600 s) überlebt lange Tool-Phasen ohne Deltas.
Bei Stream-Timeout wird der Auftrag NICHT erneut gepostet (Doppel-Ausführung),
sondern per `query_status()` nur das Ergebnis des laufenden Turns abgefragt.
Dasselbe gilt seit 2026-10-31 für jeden anderen Fehlschlag des Streams
(`response.failed`, abgerissen, leer): non-streaming nachgeschoben wird nur,
wenn die Stream-Anfrage mit HTTP-Fehler abgewiesen wurde, also kein Lauf
begann (`openclaw.FEHLER_ABGELEHNT`). Ein Turn ohne Antwort sagt je Art
`locale.brain_fehler`, `brain_weg` oder `no_reply_fallback` und schreibt den
Grund mit der Meldung des Gateways als `⚠️ Keine Antwort (…)` nach Telegram.
Anlass Fablab 2026-10-28: Modell beim Anbieter weg, zwei Läufe je Ruf, im
Chat nur die Frage, das sah aus wie Schweigen. Tests:
`tests/test_brain_fehler.py`.

Der `x-openclaw-session-key`-Header trägt die Session-Kennung (z.B.
`agent:main:telegram:group:-1003XXXXXXXXX`) und teilt die Session mit dem
Telegram-Chat.

## LED States

| LED-Index | Farbe   | Bedeutung |
|---|---|---|
| 0 | Blau    | Bereit, wartet auf Wakeword |
| 1 | Grün    | Wakeword erkannt, Aufnahme läuft |
| 2 | Gelb    | STT verarbeitet |
| 3 | Rot     | Pause nach Aufnahme |
| 4 | Lila    | Wartet auf OpenClaw |
| 5 | Cyan    | Liest Antwort vor |

Der `LedDirector` verteilt die Kommandos auf **alle aktiven** LED-Senken
(WLED und/oder ReSpeaker-Ring). Beide können parallel betrieben werden.

## File Paths

- Workspace: `~/.openclaw/workspace`
- Piper "Ja?" pre-rendered WAV: `~/.openclaw/workspace/ja.wav`
- Piper models: `~/openclaw_voice_assist/models/piper/de_DE-thorsten_emotional-medium.onnx`,
  `de_DE-thorsten-low.onnx` (im Projekt, gitignored wegen Größe; je `.onnx` + Pflicht-Sidecar `.onnx.json`)
- Wakeword-Bundles (eigene Wakewords, Manifest + `.tflite`):
  `~/openclaw_voice_assist/models/wakewords/<name>/` (committed außer
  `samples/`; siehe `models/wakewords/README.md`). Eingebaute openwakeword-
  Modelle (`hey_jarvis`, `alexa`, …) kommen weiterhin aus den Package-
  Ressourcen, kein Env-Var-Override nötig.
- Venv (Python 3.11, openwakeword/tflite/piper/num2words): `~/openclaw_voice_assist/ow-venv`
- ESPHome venv (getrennt, nur fürs Flashen): `~/openclaw_voice_assist/esphome-venv`

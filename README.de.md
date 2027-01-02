# openclaw-voice-assistant

> [English version](README.md)

Ein Sprach-Frontend für einen [OpenClaw](https://github.com/openclaw/openclaw)-Agenten.
Man ruft ihn beim Namen, sagt, was man will, und der Agent antwortet laut.
Alles, was kein Nachdenken braucht (Licht schalten, Küchentimer, Musik
stoppen), erledigt der Assistent selbst in etwa einer halben Sekunde, ohne
den Agenten. Spracherkennung und Sprachausgabe laufen auf eigener Hardware
([Speaches](https://github.com/speaches-ai/speaches), lokale Modelle); nur
das Sprachmodell des Agenten läuft dort, wo man es betreibt.

## Was er kann

- **Ein eigenes Wakewort.** Mit dem mitgelieferten Studio trainiert, mit
  Aufnahmen der Menschen im Haus, und vor dem Einsatz gemessen.
- **Schalten ohne Warten.** „Mach das Küchenlicht an“ geht direkt an die
  Hausautomation (~0,5 s). Was kein klarer Befehl ist, geht an den Agenten,
  nie wird geraten.
- **Weiß, wer spricht.** Ein Stimm-Fingerabdruck unterscheidet die
  Familienmitglieder; Folgenreiches kann einen erkannten Sprecher verlangen.
- **Man kann ihn unterbrechen.** „Stopp“ plus Wakewort bricht die Antwort ab
  und beendet den Lauf des Agenten, mitten im Satz.
- **Sagt Bescheid, wenn es länger dauert.** Kurze Antworten kommen sofort,
  lange Aufgaben bekommen eine kurze Rückmeldung, das Ergebnis wird angesagt,
  wenn es fertig ist.
- **Küchentimer, Musik, Mikrofon.** Timer mit Anzeige und Klingeln auf anderen
  Geräten, Musik leiser, solange man spricht, „stopp die Musik“ ohne den
  Agenten, „stell dich eine Stunde taub“ für Besuch.
- **Das Handy als zweites Mikrofon.** In Räumen ohne Mikrofon (im Bad) macht
  eine Android-App das Handy zum Satelliten.
- **Folgt den Gewohnheiten im Haus (Experiment).** „Rollos auf“ heißt morgens
  die Rollos, die jeden Morgen aufgehen, ohne Rückfrage. Die Gewohnheiten
  kommen aus der eigenen Schaltgeschichte.
- **Alles ist nachvollziehbar.** Jedes Gespräch wird in eine Telegram-Gruppe
  gespiegelt, jede Entscheidung so geloggt, dass die Messwerkzeuge sie
  nachspielen können.

Hardware: ein Linux-Rechner (getestet: x86-64 mit 8-GB-GPU, und ein
Raspberry Pi 4/5 mit den großen Modellen auf einem anderen Rechner), ein
ReSpeaker XVF3800 mit ESP32-S3 oder ein beliebiges ALSA-Mikrofon, und ein
Lautsprecher.

## Gemacht für die Einrichtung mit einem Agenten

Das ist kein Produkt, das man per Klick installiert. Es ist dafür gedacht,
**zusammen mit einem Coding-Agenten** eingerichtet und angepasst zu werden
(Claude Code o. ä.): Räume, Geräte, Stimmen und Sprache sind bei jedem
anders als bei uns, und alles, was davon abhängt, ist ein dokumentierter
Vertrag oder eine Profil-Einstellung, nicht im Code versteckt.

- Jede Schnittstelle nach außen hat ein eigenes Dokument mit
  Mindest-Implementierung und Abnahme-Prüfung — der Agent kann die
  Gegenstelle für die eigene Hausautomation bauen.
- Schwellen sind nicht geraten. Zu jeder gibt es ein Werkzeug, das sie gegen
  die eigenen Aufnahmen misst, und die Dokumente sagen, welche Zahl zu
  schlagen ist.
- Jede optionale Funktion ist aus, solange ihr Profil-Block fehlt. Klein
  anfangen, eins nach dem anderen einschalten.

### Für Agenten: wo man anfängt

| Was | Wo |
|---|---|
| Einstieg, Hauptschleife, State-Machine | `voice_assistant/__main__.py`, `voice_assistant/assistant.py` |
| Alle Einstellungen mit Defaults (die vollständige Liste) | `voice_assistant/config.py` (Dataclasses `*Config`), Beispiel: `config.example.yaml` |
| Package-Struktur, Threads, die Gründe hinter jeder Entscheidung | `CLAUDE.md` (Arbeitsnotizen des Betreibers, bezieht sich auf diese Installation) |
| Schaltvertrag für die eigene Hausautomation | `ACTUATOR_INTERFACE.md` |
| Sprecher-Zustandsdatei und die Schranke darauf | `SPEAKER_STATE.md` |
| Küchentimer und seine Anzeige-/Klingel-Senken | `TIMER_INTERFACE.md` |
| Ein Wakewort trainieren und messen | `WAKEWORD_TRAINING.de.md` (erstes Modell und Nachtrainings-Kreislauf; ein Agent-Skill in `.claude/skills/wakeword-training/` führt hindurch), `WAKEWORD_PROCESS.md` (Messtagebuch), `wakeword_studio/`, `models/wakewords/README.md` |
| Den lokalen Klassifikator trainieren | `LAYA_TRAINING.md` |
| Sprach-Werkzeuge auf Agenten-Seite (OpenClaw-Plugin, MCP-Server) | `openclaw-plugin/`, `voice_assistant/mcp_actuator.py` |
| Mess- und Replay-Werkzeuge | `tools/` (Abschnitt „Mess-Werkzeuge“ unten) |
| Tests (offline, ohne Netz) | `tests/`, `ow-venv/bin/python -m unittest discover -s tests` |
| ReSpeaker-Firmware, systemd-Units | `esphome/`, `systemd/` |

Modelle, Klassifikator-Container und Speaches kommen aus einem eigenen Repo,
[openclaw-voice-stack](https://github.com/jochen/openclaw-voice-stack).

## Pipeline

```
Audio-Frontend (ReSpeaker XVF3800 via ESPHome, oder ALSA; optional: Handy-App)
  → openWakeWord mit eigenem Wakewort (ohne eigenes: "hey jarvis")
  → WebRTC VAD + Aufnahme (kurz bei Befehlen, länger bei Fragen)
  → STT: [llama.cpp-Audiomodell →] [onnx-asr →] Speaches  (Fallback: faster-whisper lokal)
  → Sprecher (parallel): Stimm-Fingerabdruck gegen angelernte Stimmen
  → Feste Erkenner: Timer, Musik, Mikro stumm (ohne Modell)
  → Voice-Aktuator (optional): Schaltbefehl? → lokal ausführen (~0,5 s), Rest entfällt
  → POST /v1/responses → OpenClaw  ("🎤 [Sprecher: name|unbekannt] {text}" + Hinweise)
  → Antwort Satz für Satz via TTS, während sie kommt: Speaches  (Fallback: Piper lokal)
  → Anfrage + Antwort per Telegram spiegeln
```

## Voraussetzungen

- Linux, **Python 3.11.9** (exakt — `openwakeword` + `tflite-runtime`
  erfordern diese Version auf ARM64; die x86-Installation nutzt dieselbe)
- [OpenClaw](https://openclaw.dev) läuft lokal auf `http://127.0.0.1:18789`
- [Speaches](https://github.com/speaches-ai/speaches) GPU-Container erreichbar (Standard: `http://<speaches-host>:8000`)
- *(optional)* `voice-analysis`-Container (Standard: `http://<speaches-host>:8001`) — liefert das akustische Stimmungssignal und das Tool `voice_analyze_last_output`; der Assistent läuft auch ohne ihn.

**Mode: local** — ALSA-Mikrofon + ALSA-Lautsprecher + optionaler WLED-LED-Streifen

**Mode: respeaker** — ReSpeaker XVF3800 4-Mikrofon-Array + XIAO ESP32-S3, gesteuert über ESPHome Native API (`aioesphomeapi`). Kein Home Assistant erforderlich.

## Installation

### 1. Repository klonen

```bash
# Verzeichnisname bewusst mit Unterstrichen: die systemd-Unit erwartet
# %h/openclaw_voice_assist
git clone https://github.com/jochen/openclaw-voice-assistant.git openclaw_voice_assist
cd openclaw_voice_assist
```

### 2. Python 3.11.9 via pyenv installieren

`openwakeword` und `tflite-runtime` sind auf neueren Python-Versionen auf ARM64 nicht verfügbar. Daher wird **exakt Python 3.11.9** benötigt.

```bash
curl https://pyenv.run | bash

# Shell-Integration (in ~/.bashrc oder ~/.zshrc eintragen):
export PYENV_ROOT="$HOME/.pyenv"
export PATH="$PYENV_ROOT/bin:$PATH"
eval "$(pyenv init -)"

sudo apt install -y build-essential libssl-dev zlib1g-dev libbz2-dev \
  libreadline-dev libsqlite3-dev libffi-dev liblzma-dev

pyenv install 3.11.9
```

Das Repo enthält eine `.python-version`-Datei — pyenv aktiviert 3.11.9 automatisch.

### 3. Venv anlegen und Dependencies installieren

```bash
python -m venv ~/openclaw_voice_assist/ow-venv
source ~/openclaw_voice_assist/ow-venv/bin/activate
pip install -r requirements.txt
```

### 4. openWakeWord-Modelle herunterladen

```bash
python -c "
from openwakeword.model import Model
Model(wakeword_models=['hey_jarvis'], inference_framework='tflite')
"
```

Modelle landen unter `/tmp/ow_models_min`.

### 5. Konfiguration anlegen

```bash
cp config.example.yaml config.yaml
```

`config.yaml` editieren. Gemeinsame Felder:

| Feld | Beschreibung |
|---|---|
| `speaches_base` | URL des Speaches-Containers |
| `openclaw_token` | API-Token aus dem OpenClaw-Dashboard |
| `openclaw_session` | Session-Key (siehe unten) |
| `telegram_bot_token` | Telegram Bot Token von @BotFather |
| `telegram_chat_id` | Telegram Gruppen-ID (mit `-` Prefix) |

**Mode: local** — zusätzliche Felder:

| Feld | Beschreibung |
|---|---|
| `device_index` | ALSA-Mikrofon-Index (`arecord -l`) |
| `rate_in` | Samplerate des Mikrofons (48000 oder 16000) |
| `wled_host` | Hostname oder IP des WLED-Controllers (optional) |

**Mode: respeaker** — zusätzliche Felder:

| Feld | Beschreibung |
|---|---|
| `respeaker.host` | Hostname oder IP des ESP32-S3 (z.B. `respeaker-openclaw.local`) |
| `respeaker.volume` | Lautstärke 0.0–1.0 (beim Connect gesetzt, kein OTA nötig) |
| `respeaker.use_speaker` | `true` = TTS über ReSpeaker-DAC; `false` = lokaler ALSA-Lautsprecher |

### 6. Piper-TTS-Modelle herunterladen (lokaler Fallback + Wakeword-Bestätigung)

`piper-tts` ist in `requirements.txt` enthalten; die Modelle sind gitignored und werden aus fest kodierten Pfaden unter `<Projekt>/models/piper/` geladen:

```bash
mkdir -p models/piper && cd models/piper
BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE
wget $BASE/thorsten/low/de_DE-thorsten-low.onnx
wget $BASE/thorsten/low/de_DE-thorsten-low.onnx.json
wget $BASE/thorsten_emotional/medium/de_DE-thorsten_emotional-medium.onnx
wget $BASE/thorsten_emotional/medium/de_DE-thorsten_emotional-medium.onnx.json
cd ../..
```

Jedes Modell benötigt sowohl die `.onnx`-Datei als auch die zugehörige `.onnx.json`-Sidecar-Datei. Falls die Modelle bereits woanders liegen (z.B. `~/.local/share/piper/`), funktioniert auch ein Symlink in `models/piper/`.

## Starten

```bash
source ~/openclaw_voice_assist/ow-venv/bin/activate
python -m voice_assistant
```

Der Entry-Point startet sich automatisch im richtigen Venv neu falls nötig.

Profil überschreiben: `GASTON_PROFILE=clawdpi_rs python -m voice_assistant`

## Autostart (systemd User Service)

Eine Unit-Vorlage liegt in [`systemd/openclaw-voice-assist.service`](systemd/openclaw-voice-assist.service):

```bash
mkdir -p ~/.config/systemd/user
cp systemd/openclaw-voice-assist.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now openclaw-voice-assist
loginctl enable-linger pi        # auch ohne aktive Login-Session starten
```

Die Unit setzt `PATH` so, dass `ow-venv/bin` enthalten ist — damit findet der Dienst `piper` und `aplay` für seine Subprocess-Aufrufe. Logs:

```bash
journalctl _SYSTEMD_USER_UNIT=openclaw-voice-assist.service -f
```

## Profile

Profil wird automatisch per Hostname erkannt oder via `GASTON_PROFILE` gesetzt:

| Profil | Hostname-Match | Mode | Besonderheit |
|---|---|---|---|
| `clawdpi` | `clawdpi*` | local | Index 1, 48kHz (resampelt), WLED |
| `openclaw` | `openclaw*` | local | Index 0, 16kHz nativ |
| `clawdpi_rs` | — | respeaker | ReSpeaker XVF3800 auf `clawdpi` |

## ReSpeaker-Setup (mode: respeaker)

Die ESP32-S3-Firmware liegt in `esphome/respeaker.yaml`. Flashen:

```bash
# Initial (USB):
esphome-venv/bin/esphome run esphome/respeaker.yaml --device /dev/ttyACM0

# OTA:
esphome-venv/bin/esphome run esphome/respeaker.yaml --device respeaker-openclaw.local
```

Das ESPHome-Venv ist vom `ow-venv` getrennt:

```bash
python -m venv esphome-venv
esphome-venv/bin/pip install esphome
```

**Funktionsweise:** Der Pi verbindet sich via ESPHome Native API (Port 6053, `aioesphomeapi`) mit dem ESP. Audio streamt kontinuierlich über die `voice_assistant`-Komponente im API_AUDIO-Modus. TTS-Ausgabe wird als WAV zurückgespielt — der Pi stellt die WAV-Datei per HTTP (Port 18800) bereit, der ESP lädt und spielt sie ab.

Wakeword-Erkennung (`openwakeword`) läuft auf dem Pi gegen den Audio-Stream.

**Die Wiedergabe läuft über die `media_player`-Entity, nicht über die
Voice-Assistant-Announce-API — und das ist Absicht.** Die Announce-API
(`send_voice_assistant_announcement_*`) beendet die `voice_assistant`-Session
des ESP: `handle_stop` feuert, der Audio-Strom reißt ab, und die Session muss
danach neu gestartet werden. Die Folge fällt leicht nicht auf und ist mühsam zu
finden: **der Pi ist für die gesamte Dauer jeder gesprochenen Antwort taub.**
Kein Wakewort, kein Dazwischenreden, nichts. Schickt man die URL stattdessen an
die `media_player`-Entity (`media_player_command(media_url=…,
announcement=True)`), bleibt die Session unberührt, das Mikrofon läuft also
durch die Wiedergabe hindurch — und anders als eine Ansage lässt sich die
Wiedergabe mitten im Satz abbrechen. Ein Firmware-Wechsel ist dafür nicht
nötig; ESPHomes eigenes `on_announce` macht intern genau denselben
Media-Player-Aufruf.

Zwei Dinge, die man wissen muss, wenn man darauf aufbaut:

- **Eine Ansage meldet sich als `PLAYING`, nicht als `ANNOUNCING`.** Wer auf
  `MediaPlayerState.ANNOUNCING` wartet, um das Abspielen zu erkennen, wartet
  auf etwas, das nie kommt — jeder Satz läuft dann in die eigene
  Start-Zeitschranke. Beide Zustände akzeptieren (siehe
  `RespeakerClient._BUSY_STATES`). Uns hat das 5 Sekunden Zusatzlatenz pro
  Satz gekostet, bevor es auffiel.
- **Mach das Zustands-Ereignis nicht zur *Bedingung* für „Wiedergabe fertig" —
  die Bedingung ist die Dateilänge, der Zustand nur ein Anker.** ESPHome meldet
  nur Zustands*änderungen*; bleibt der Player von einem Satz zum nächsten im
  Abspiel-Zustand, kommt gar kein Ereignis. Unser erster Versuch wartete darauf
  und lief bei jedem solchen Satz in die Zeitschranke: gemessene Überhänge von
  **+5,4 s und +5,5 s** zwischen den Sätzen einer vorgelesenen Antwort — das
  klingt genau wie ein stotternder Assistent. Mit der WAV-Länge als Hauptgröße
  (und einer gemessenen Annahme von ~0,6 s fürs Datei-Holen, wenn der Anker
  ausbleibt) sind es +0,48 bis +0,54 s.
- **Gib jeder Ansage ihre eigene URL.** Bei uns hieß die Datei pro Worker-Thread
  gleich, alle Sätze einer Antwort liefen also über dieselbe Adresse — ein
  weiterer Grund für einen Player, keine Änderung zu melden.
- **Lass die Senke einen auffälligen Überhang selbst melden.** Als es bei uns
  schiefging, stand im Log nur zweimal eine knappe Warnung; die Lücken musste
  man ausrechnen. Eine Zeile, die feuert, sobald die Wiedergabe mehr als ~2 s
  länger dauert als das Audio, macht aus der nächsten Regression dieser Art
  etwas zum Lesen statt zum Hören.

**Antworten als Strom (`tts_strom: true`, optional).** Ohne den Schalter wird
jeder Satz erst komplett synthetisiert, als Datei abgelegt und dann
abgespielt. Bei einem schnellen TTS (Piper, ~0,1 s je Satz) merkt man das
nicht; bei einem langsameren, besseren (CosyVoice und Ähnliche) wartet der
erste Ton auf den ganzen ersten Satz. Mit dem Schalter geht eine Antwort des
Brains als **eine wachsende WAV über HTTP** zum ReSpeaker, Satz für Satz,
während sie noch entsteht (`voice_assistant/audio/strom.py`). Am Gerät
gemessen (ESPHome 2026.9.1), wissenswert für einen Nachbau:

- Der Media-Player spielt eine WAV, die noch wächst: Platzhalter-Längen im
  Kopf, kein `Content-Length`, das Schließen der Verbindung beendet sie. Lücken
  von 2 s und 8 s ohne Daten haben nichts abgebrochen; sein Leser gibt nach
  30 s auf.
- **Nur 48 kHz Stereo 16 bit.** Ein Strom mit 24 kHz mono brachte „Incompatible
  stream settings“, der Player hing danach in einer Fehlerschleife bis zum
  nächsten Befehl.
- Er beginnt erst, wenn ein Startpuffer voll ist: 1 s Audio, höchstens 3/4 der
  `buffer_size` des Media-Players (Default 1 MB). `buffer_size: 128000` macht
  0,5 s daraus (beide Firmware-Dateien hier).
- Der Strom füllt Lücken selbst mit Stille. So ist die gesendete Länge die
  gespielte, und das Ende wird genau wie bei einer Datei ausgerechnet (Regel
  oben). Nach 1,5 s ohne neuen Satz schließt er sich, damit eine lange
  Werkzeug-Phase des Brains nicht als minutenlange Stille im Lautsprecher hängt.

Daheim angehört: kein Knacken, keine Pausen zwischen den Sätzen, ein Barge-in
mitten im Strom beendet ihn sofort. Gestreamt wird nur zum Haupt-Gerät;
Handy-Satelliten, Bestätigungen und Ansagen von außen bleiben bei Dateien.

**Ein eigener Dienst für Antworten, mit eigenen Stimmen (`antwort_tts_*`,
optional, braucht `tts_strom`).** Antworten können von einem TTS mit
Stimmklonen kommen (hier CosyVoice3 hinter einem kleinen Speaches-kompatiblen
Dienst), während Bestätigungen und Quittungen bei Speaches/Piper bleiben.
Reihenfolge je Satz: Antwort-Dienst → Speaches → Piper lokal — ist der Dienst
weg, hört man die andere Stimme und merkt es so. Die Stimmen verwaltet **der
Assistent**, nicht der Dienst: `<workspace>/voice/stimmen/<name>/` enthält
`probe.wav` (die Referenz), `probe.txt` (was darin gesagt wird) und optional
`meta.json` (`beschreibung`, `freigegeben`). Antwortet der Dienst bei einer
Stimme mit 404, lädt der Assistent sie hoch (`POST /v1/voices`) und fragt
noch einmal; die Kennung trägt einen Namensraum je Assistent und einen
Prüfwert der Probe, so sehen sich zwei Häuser nie gegenseitig, und eine
ersetzte Probe wird von selbst übernommen. Mit so einem Lager bieten die
Stimm-Werkzeuge des Brains (`voice_list_voices`, `voice_set_voice`) diese
Stimmen an statt der Piper-Liste (`voice_assistant/services/stimmen.py`). Die
gewählte Stimme gilt für alles: Bestätigungen und Quittungen laufen durch
denselben Strom, Dateien (Handy-Satelliten) fragen zuerst den Dienst, und
feste kurze Sätze (das „Ja?“, „Okay.“, Denk-Phrasen) werden je Stimme einmal
gerechnet und gespeichert. Ein Stimmklon ist bei so kurzen Texten
unzuverlässig (das „Ja?“ kam mit 0,8–1,6 s heraus, teils mit einer Sekunde
Stille davor, Piper braucht 0,3 s), deshalb mehrere Versuche, Stille weg, und
der zur erwarteten Länge passendste bleibt — einmal anhören. Das Echo-Fenster
nach dem „Ja?“ wächst mit dessen Länge.
Gelernt beim Auswählen nach Gehör: die geklonte Stimme übernimmt
**Lautstärke, Tempo und Stimmung der Probe**. Eine gespielte Szene klang zu
emotional, eine Probe mit −31 LUFS kam 14 dB leiser heraus als die anderen —
Proben normalisieren (z. B. ffmpeg `loudnorm` auf −18 LUFS). Und **einen
Satz** nehmen: mit einer zweisätzigen 12-s-Probe brach der Dienst 9 von 60
heiklen Antworten vorzeitig ab, mit jedem ihrer Sätze allein 0 von 60
(`tools/tts_abbruch_test.py`, STT-Rückprobe). Jeder Ausschnitt derselben
Probe klingt anders, und weder Stimmungswerte (SER) noch Tonhöhe sagten
voraus, welcher gefällt — also nach Gehör wählen:
`tools/stimmprobe_zerlegen.py` schneidet eine Probe an ihren Pausen und zeigt
auf einer lokalen Seite jedes Stück samt Testsätzen damit.

**Pausen zwischen den Sätzen (`satz_planer: true`, optional, braucht `tts_strom`).**
Ist ein Antwort-Dienst je Satz langsamer als Echtzeit (ein Stimmklon auf einer
älteren GPU), holt der Strom die Synthese mitten im Satz ein, und es stottert.
Der Planer verschiebt diese Lücken an die Satzgrenzen: `feed()` stellt einen
Satz nur ein und stößt seine Synthese an (höchstens einen Satz voraus, damit
eine Anfrage bei einem Dienst, der Sätze nacheinander abarbeitet, nicht zu
lange wartet), und ein Schreiber gibt jeden Satz erst in den Strom, wenn er
ohne Leerlauf durchspielen kann — geschätzt aus dem schon Gepufferten, dem,
was davor noch spielt, der erwarteten Länge (Zeichen × Sekunden je Zeichen)
und dem Tempo des Dienstes (Audio-Sekunden je Sekunde, je Satz gemessen und
über die Antworten gemittelt; `antwort_tempo` ist der Startwert). Dienste wie
CosyVoice liefern einen Satz in wachsenden Schüben (0,5, 1, 2, 4 s Audio auf
einmal, dazwischen nichts), deshalb fasst der Planer ankommende Blöcke zu
Schüben zusammen, lernt, wie sie wachsen, und spielt die fehlenden durch: vor
jedem erwarteten Schub muss noch genug gepuffert sein. Bis dahin
füllt der Strom wie immer mit Stille, aus dem Warten wird eine Pause vor dem
Satz. Zwischen zwei Sätzen liegt immer mindestens `satz_pause_s` (Standard
0,35 s) — in einer Hörprobe war das **verständlicher als durchgesprochen**,
es lohnt sich also auch bei einem schnellen Dienst. Ein Dienst, der
gleichzeitige Anfragen als Pipeline rechnet, ist so über die ganze Antwort
schneller als Echtzeit, auch wenn es einzelne Sätze nicht sind.
`antwort_tts_timeout` (Standard 8 s) ist, wie lange eine Antwort-Anfrage auf
Daten warten darf; für so einen Dienst höher setzen. Je Satz steht im Journal,
wie lange er gewartet hat, das gemessene Tempo und ob der Strom in ihm doch
auffüllen musste. Die Reserve je Schub lernt er selbst: nach einer gemessenen Lücke wächst sie
um genau den Fehlbetrag, nach sauberen Sätzen sinkt sie langsam; zusammen mit
Tempo und Sprechdauer übersteht sie Neustarts
(`<workspace>/voice/satz_planer_zustand.json`), und jeder Satz landet im
Protokoll `<workspace>/voice/satz_planer.jsonl`
(`voice_assistant/services/satz_planer.py`), mit jedem einzelnen Aussetzer
(Stelle im Satz, Länge) und der geschätzten Uhrzeit, zu der der Satz zu
hören war. So unterscheidet man ein langes Loch von vielen kurzen
Unterbrechern und findet zu einem gehörten Haken die passende Zeile.

**Klang-Marken (`tts_marken: true`, optional, braucht einen Antwort-Dienst
mit CosyVoice3).** Der Brain darf einem Satz einen Lacher, einen Atemzug oder
eine Betonung mitgeben, als deutsche Marken: `[lachen]`, `[atmen]`,
`[luftholen]`, `[seufzen]`, `[husten]`, `[hm]`, `[psst]`, `[äh]`,
`[schnalzen]`, `<lachend>…</lachend>` für lachend Gesprochenes, `**Wort**` für
eine Betonung. Sie überstehen die Textbereinigung und werden nur für den
Antwort-Dienst in CosyVoice3s eigene Tags übersetzt (`[laughter]`, `[breath]`,
`<strong>` …); jede andere Stimme (Piper, Speaches) bekommt sie entfernt, damit
nichts wörtlich vorgelesen wird. Mit dem Schalter hängt eine kurze Regel mit
den Marken an der Voice-Anweisung (`locale.openclaw_marken_regel`). Nach Gehör
ausgewählt: `[clucking]` und `[noise]` waren nicht zu hören. CosyVoices
Stil-Anweisungen („sag es fröhlich“) wurden probiert und verworfen — bei einem
deutschen Satz brachten sie einen starken englischen Akzent
(`voice_assistant/services/tts_marken.py`).

**Neue Stimmen aus dem Chat (`voice_stimme_einreichen`,
`voice_stimme_waehlen`).** Eine Audiodatei oder Sprachnachricht in den Chat
des Assistenten schicken und sagen, daraus solle eine Stimme werden. Der
Brain gibt die empfangene Datei weiter (nur Dateien aus OpenClaws
Eingangs-Ablage werden angenommen), der Assistent macht im Hintergrund
dasselbe: an Pausen schneiden, normalisieren, mitschreiben; was messbar
schlecht ist, fliegt raus (ein Stück endet mitten im Wort — der Klon setzt es
fort, „Abbrauchst du…“ —, ein Testsatz mit fremdem Wort am Anfang, fehlendem
Ende oder einer Länge weit weg von den anderen, also Stille, Atmen oder
Zischen); dann kommen bis zu fünf Stücke als Sprachnachrichten in den Chat,
je das Stück und danach ein Testsatz damit. Mit einer Nummer antworten; das
Stück geht durch den Abbruch-Test (60 Sätze, etwa vier Minuten) und nur mit 0
Abbrüchen ins Lager, mit vorgerechneten festen Sätzen. Eine vorhandene Stimme
wird nie ersetzt, ein anderes Stück braucht einen neuen Namen. Gleich danach
kommen die kurzen festen Sätze in bis zu drei Fassungen als Audiodatei, ein
Satz zur Zeit: erst „Ja?“, antworten z. B. mit „Ja 2“, dann „Okay.“
(`voice_stimme_kurz_waehlen`; `voice_stimme_kurz_anhoeren` holt das für eine
vorhandene Stimme nach, beide Sätze oder nur einen). Drei Fassungen desselben
Satzes lassen sich hintereinander gut vergleichen, „Ja?“ und „Okay.“ gemischt
nicht; hinter jeder Fassung steht eine kurze Pause. Die
STT-Prüfung ist bei Einzelwörtern blind, also entscheidet das Ohr, ohne
Hörseite. Umschalten bleibt ein eigener Schritt: ohne weitere Angabe für alle
und dauerhaft (neben dem Lager gespeichert, gewinnt gegen die Standard-Stimme
des Profils; eigene Stimmen einzelner Personen fallen dabei weg), für eine
Person allein nur ausdrücklich mit `for_speaker`. Ein Auftrag zur Zeit
(`voice_assistant/services/stimmen_eingang.py`).

## Ein Handy als Satellit (`satelliten:`, optional)

Ein Mikrofon deckt nicht die ganze Wohnung ab. Für Räume, in denen man selten
spricht (Badewanne, Garten), braucht es keinen zweiten ReSpeaker: Ein
Android-Handy mit **[Ava](https://github.com/brownard/Ava)** gibt sich im Netz
als ESPHome-Sprachsatellit aus und spricht dieselbe Native API. Im Profil
trägt man es als Satellit ein:

```yaml
satelliten:
  - name: handy          # frei wählbar, steht im Log
    host: 192.168.1.50   # eine feste DHCP-Adresse hilft
    volume: 1.0
    http_port: 18801     # jedes Gerät braucht einen eigenen Port zum Abholen der Antworten
    musik_raum: handy    # optional: Raum der Musik-Steuerung für den Player auf dem Handy
```

Solange die App nicht läuft, ändert sich nichts, und der Assistent versucht
still weiter, sich zu verbinden. Läuft sie, **gehört der Turn dem Gerät, das
ihn ausgelöst hat**: Das Audio kommt vom Handy, die Antwort wird auf dem Handy
abgespielt, und das Haupt-Mikrofon wird ignoriert, bis der Turn vorbei ist.
Timer, Sprechererkennung, Aktuator und Brain bleiben gemeinsam, denn es ist
weiterhin ein Assistent und nicht zwei. Spätere Ansagen (`voice_speak_text`,
ein klingelnder Timer) gehen ebenfalls aufs Handy, bis wieder ein Turn vom
Haupt-Mikrofon kommt oder das Handy die Verbindung verliert. Der LED-Ring des
Haupt-Geräts folgt dem Turn wie gewohnt und zeigt dem Raum so, dass der
Assistent beschäftigt ist.

Was bei Ava anders ist als beim ReSpeaker (gemessen, nicht angenommen):

- **Kein Dauerstrom.** Ava hat keinen Start-Knopf. Sie erkennt ihr Wakewort
  selbst auf dem Handy (eigene Modelle, z. B. „Okay Nabu“) und öffnet erst
  dann eine Session. Die Session ersetzt den Trigger; das eigene
  Wakeword-Modell hört dieses Audio nie. Vorteil: Auf diesem Weg gibt es keine
  Verhörer.
- **Die Session endet erst, wenn der Client sie beendet.** Das Endpointing
  bleibt beim Assistenten, der danach `STT_VAD_END` + `RUN_END` schickt.
- **Antworten über die Announce-API abspielen, nicht über den Media-Player.**
  Bei Ava meldet sie das *Ende* der Wiedergabe (≈0,2–0,5 s nach dem Audio),
  und mit `start_conversation` öffnet das Handy danach von selbst das
  Mikrofon. Darauf laufen Follow-ups und Rückfragen, ohne Wakewort.
- **Immer Dialog-Endpointing (2 s), nie das 1-s-Kommando-Endpointing.** Das
  Wakewort steckt nicht in der Aufnahme, deshalb sah jede Aufnahme
  „durchgesprochen“ aus. Wer Avas Weck-Ton abwartete, wurde nach einer Sekunde
  abgeschnitten.
- **Kein Ring, also Töne.** Man hört Avas Weck-Ton, wenn sie zuhört, aber
  nicht, wann das Mikrofon wieder zu ist. Deshalb spielt der Assistent einen
  kurzen, harten, fallenden Ton (ein umgekehrter Plop) aufs Handy, sobald er
  die Session schließt: am Ende der Aufnahme und wenn ein Follow-up ohne Sprache endet (`mikro_zu_ton`,
  Standard an). Die Antwort kommt dadurch etwa eine halbe Sekunde später.
- Aufnahme und Wiedergabe funktionieren auch bei gesperrtem Bildschirm.
- Der Brain erfährt, dass die Eingabe vom Handy kam (`locale.satellit_hinweis`), und kann ein persönliches Handy so seinem Besitzer zuordnen, z. B. für eine Musik-Historie pro Person. Der `[Sprecher: …]` bleibt das Ergebnis der Messung. Mit `musik_raum` erfährt er außerdem, dass Musik zu dieser Eingabe aufs Handy gehört (`locale.satellit_musik_hinweis`), sofern kein anderer Raum genannt wird. Den Player auf dem Handy stellt eine eigene App (z. B. Squeezelite für LMS); das Handy kann den Ton per Bluetooth weitergeben.

Noch offen: Die Schwellen der Sprechererkennung sind nur am ReSpeaker
gemessen, und ein Handy-Mikrofon klingt anders. Während das Handy spricht,
hat das Barge-in auf diesem Weg kein Audio.

## Musik leiser während eines Turns (`musik_ducking:`, optional)

Läuft im Raum des Haupt-Mikrofons Musik, kann sie während eines Turns leiser
werden: vom Wakewort über die Antwort, Follow-ups und Rückfragen, bis der
Assistent wieder im Leerlauf ist. Die Gegenstelle ist eine kleine
REST-Schnittstelle der Musikanlage mit Leases (hier eine Bridge vor dem Lyrion
Music Server):

```
POST {url}/api/v1/rooms/{raum}/duck    {"source", "lease_id"?, "level"?, "timeout_s"?}
     -> {"ducked": true, "lease_id": "…", "renewed"?}  oder  {"ducked": false, "reason": "…"}
POST {url}/api/v1/rooms/{raum}/unduck  {"source"}
```

```yaml
musik_ducking:
  enabled: true
  url: http://musik-bridge.local:8765
  token_file: ~/musik-bridge-token.txt   # Bearer-Token; nicht in die config.yaml
  raum: wohnzimmer                       # Raum des Haupt-Mikrofons
```

Die Aufrufe laufen in einem eigenen Thread und halten die Sprachverarbeitung
nie auf; ist die Bridge nicht erreichbar, steht das einmal im Log. Die
Musikanlage stellt die Lautstärke nach `timeout_s` (30 s) ohne neues `duck`
selbst wieder her. Ein längerer Turn erneuert deshalb alle 15 s, aber nur,
wenn das erste `duck` wirklich etwas leiser gemacht hat. Sonst würde der
Assistent Musik dämpfen, die er in diesem Turn gerade selbst gestartet hat.
Ein Turn von einem Satelliten (Handy) dämpft nur den eigenen Musik-Raum des
Satelliten (`satelliten[].musik_raum`, z. B. eine Player-App auf dem Handy);
ohne den dämpft er nichts. Das Ducking des Handys selbst erreichte so einen
Player im Test nicht, und Aufnahmen liefen in der Musik bis zum 30-s-Deckel.
Hat ein Turn die Musik gestartet (beim Wakewort lief nichts, jetzt läuft etwas), öffnet sich kein Follow-up-Fenster: Es würde direkt in die Musik hineinhören. Wer noch etwas will, ruft das Wakewort, das dämpft sofort.
Ansagen außerhalb eines Turns (`voice_speak_text`) dämpfen die Musik, solange
sie laufen, außer sie gehen ans Handy. Der Küchentimer bewusst nicht: weder
das Klingeln noch „Der Timer ist abgelaufen“.
Ansagen, die der Brain während seines eigenen Turns macht (`voice_speak_text`,
während er noch arbeitet), laufen sofort, statt auf das Ende des Turns zu
warten, und werden gedämpft wie die Antwort; ein Barge-in verwirft sie mit dem
Turn. System-Ansagen (Timer, Mikrofon) warten weiter auf den Leerlauf.
Während der Brain denkt und der Assistent nichts sagt, wird die Musik nach
4 s wieder laut und zum nächsten Satz der Antwort neu gedämpft: gebraucht
wird die Dämpfung nur für die Aufnahme und die eigene Ausgabe. „Einen Moment
bitte“ während des Denkens läuft ungedämpft über die Musik. Der
Preis: ein „Stopp“ in dieser Pause muss gegen die Musik an. Erneuert wird mit
der eigenen `lease_id`, freigegeben nach `source`: eine verlorene Antwort oder
ein Neustart der Bridge mitten im Turn hinterlässt dann keine verwaiste
Lease. Eine Bridge sollte außerdem ihren Ducking-Zustand (alte Lautstärke,
Leases) über einen Neustart retten; sonst sieht die nächste Erneuerung aus
wie ein erstes `duck`, und am Ende wird die gedämpfte Lautstärke
„wiederhergestellt“.

### Einfache Musik-Befehle ohne Brain (`musik_ducking.befehle`, optional)

„Stopp die Musik“, „Pause“, „Musik weiter“, „nächstes Lied“, „Musik
lauter/leiser“ liest ein fester Erkenner (`services/musik_parser.py`, ohne
Modell; deutsche Muster, für eine andere Sprache dort ersetzen) und schickt
sie direkt an die Bridge: `POST {url}/api/v1/rooms/{raum}/control {"action",
"source"}`. Über den Brain dauerte derselbe Satz 13–29 s. Der Erkenner ist
streng: „Musik“/„Lied“ muss im Satz stehen (außer bei einem bloßen
„Pause“), genau eine Aktion, keine Verneinung, keine Frage. Nur im Erst-Turn
nach dem Wakewort, nie am Satelliten. Spielt im Raum des Haupt-Mikrofons nichts,
aber in genau einem anderen Raum, wirken „stopp“ und „Pause“ dort. Was die
Bridge sonst ablehnt (mehrere Räume spielen, nichts zum Fortsetzen), geht
unverändert an den Brain. Änderungen nur gegen `tools/musik_parser_test.py`
(FALSCH muss 0 bleiben).

## Mikrofon eine Zeit lang stumm (`mikro:`, optional)

Bei Besuch, oder wenn am Rechner Aufnahmen laufen, die nichts auslösen
sollen: „Gaston, stell dich taub“ schaltet den Mute des XVF3800 (Schalter
`Microphone Mute` der ESPHome-Firmware; nur `mode: respeaker`). **Immer mit
Zeitgrenze, außer man will ausdrücklich keine** (`standard_minuten`, Vorgabe
120; „für eine halbe Stunde“ im Satz ändert sie, „bis ich dich wieder
anmache“ nimmt sie weg): ein vergessener Mute macht den Assistenten still
tot, und das merkt man erst, wenn man ihn braucht. Läuft die Zeit ab, sagt
er es und hört wieder zu. Der Zustand überlebt einen Neustart (`mikro.json`),
denn der Mute sitzt im Gerät. Der Knopf am Gerät wird respektiert und nur
geloggt.

Wege hinein, alle durch eine Klasse (`services/mikro_stumm.py`):
- Sprache, ein fester Erkenner (`services/mikro_parser.py`, deutsche Muster).
  Wieder an per Sprache geht nur über einen Satelliten (Handy), das stumme
  Haupt-Mikrofon hört den Satz nicht.
- MQTT (`mqtt_host`, `mqtt_topic`): `{"action": …}` schaltet um, also passt
  auch das Topic eines zigbee2mqtt-Knopfs direkt, oder ein Flow der
  Hausautomation schickt `{"stumm": true|false|"umschalten", "minuten": n,
  "ansage": false}`.
- `POST /mikro` am lokalen Sprech-Server, und darüber das MCP-Werkzeug
  `mikro` des Brains.

Jede Schaltung samt Quelle steht in `~/.openclaw/workspace/mikro.log`.

## Pegel-Gate fürs Wakewort (`wake_rms_min`)

Neben dem Score-Gate gibt es ein optionales **Pegel-Gate**: der RMS des
lautesten 300-ms-Fensters im Wake-Ringpuffer muss eine Schwelle erreichen,
sonst feuert der Trigger nicht — selbst wenn der Score das hergibt. Sein
Zweck ist, **leise Fehltrigger** (Fernseher, Tastatur, ferne Gespräche) zu
blocken, die am Score-Gate vorbeikommen, weil das Modell auf das jeweilige
Geräusch hoch scoret.

- Per Default aus (`wake_rms_min: 0.0`). Eintrag weglassen, und das Profil
  verhält sich exakt wie bisher. Bewusst ein eigener Parameter, nicht
  `vad_voice_rms_min` (der ist schon für VAD/Endpointing in Gebrauch).
- Die Schwelle gehört ins **Profil**, nicht ins Bundle (`manifest.yaml`): sie
  hängt an Mikrofon und Gain, nicht am Wakewort.

**Eigenen Wert bestimmen** (drei Schritte, ~10 Minuten):

```bash
# 1. Geführte Takes aufnehmen — ALLE Stile, besonders leise/fern/abgewandt:
ow-venv/bin/python -m wakeword_studio record --speaker <name>
# 2. Schwellenvorschlag allein aus diesen Takes (ohne Alltagsarchiv):
ow-venv/bin/python -m tools.wake_rms_replay --nur-studio
# 3. Vorschlag ins Profil eintragen, dann Service neu starten:
#      wake_rms_min: <wert>
systemctl --user restart openclaw-voice-assist.service
```

Der Modus `--nur-studio` schlägt `round(leisester Take × 0,7)` vor und warnt,
wenn die schwierigen Stile (leise, fern, abgewandt, beiläufig) fehlen — ohne
sie fällt jeder Vorschlag **zu hoch** aus und kostet später leise Rufe. Er
liefert eine sichere Untergrenze, **keine** Wirksamkeitsaussage: ohne
Alltagsarchiv kann er nicht sagen, wie viele Fehltrigger die Schwelle blockt.
Sobald eines existiert, ist der volle Lauf die bessere Quelle:

```bash
ow-venv/bin/python -m tools.wake_rms_replay     # mit Archiv: Recall + Precision
```

> **Beispiel, kein Vorgabewert.** Unsere Installation läuft mit
> `wake_rms_min: 200` auf einem ReSpeaker-Mic mit ×4 Gain. Sie begann bei
> 300, wurde auf Basis von Messungen auf 400 erhöht (88 echte Rufe + 20 per
> Ohr geprüfte Fehltrigger, siehe unten) und auf 200 gesenkt, als eine zweite
> Prüfung nach dem Trigger die Fehltrigger übernahm: bei 400 blockte das Gate
> dann vor allem leise echte Rufe (8 in drei Wochen, gegen 2 Nicht-Rufe, die
> die zweite Prüfung durchgelassen hätte). `wake_rms_replay` rechnet diese
> zweite Prüfung nicht mit. **Absolute RMS-Werte hängen an deinem
> Mikrofon und deiner Verstärkung.** Übernimmst du unsere Zahl auf andere
> Hardware, verlierst du entweder alle Rufe (Gain niedriger) oder blockst
> nichts (Gain höher). Miss deinen eigenen Wert.

**Woran du merkst, dass die Schwelle falsch steht:** vom Gate geblockte Rufe
landen als Near-Miss mit `failed_on: "min_rms"` im
`~/.openclaw/workspace/wake_events.log`. Häufen sich dort gemeinte Rufe, ist
die Schwelle zu hoch für den aktuellen Gain. Dasselbe Signal zeigt auch einen
Hardware-/Gainwechsel an — dann den Wert neu bestimmen.

**Nach ein paar Wochen nachprüfen; entschieden wird es aus demselben Log.**
Hat das Gate eine ordentliche Zahl Streaks geblockt und war *kein einziger*
gemeinter Ruf darunter, während Fehltrigger weiter durchkommen, ist die
Schwelle zu niedrig für deinen Raum — Sweep neu laufen lassen und eine Stufe
höher gehen. Bei uns lief das so von 300 auf 400: 16 geblockte Streaks in 20
Tagen, kein einziger echter Ruf darunter. Zwei Dinge, bei denen man sich dabei
nicht in die Tasche lügen sollte:

- **Den Preis benennen.** Ab irgendeinem Wert kostet es echte Rufe. Bei uns
  kosteten 350 und 400 denselben einen Ruf, 400 blockte aber doppelt so viele
  Fehltrigger, und 450 kostete sechs — 400 war also der Knick, keine
  Geschmacksfrage.
- **Eine absolute Schwelle passt nicht auf beide Enden des Tages.** Unser
  lautester Fehltrigger lag bei 1691, der aufgegebene echte Ruf bei 336. Ein
  Pegel-Gate kauft dir die leisen Fehltrigger ab und sonst nichts; die lauten
  sind ein Modellproblem, kein Schwellenproblem.

**Gelabelte Clips sichern — das Archiv löscht sich selbst, deine Labels nicht.**
`triggers/` wird beim Service-Start nach 30 Tagen aufgeräumt, die Labels in
`wake_review.jsonl` bleiben. Verschwindet das Audio, zählen diese Labels still
nicht mehr mit und der Sweep misst unbemerkt einen kleineren Bestand. Uns hat
das sechs per Ohr geprüfte Fehltrigger gekostet, bevor es auffiel:

```bash
ow-venv/bin/python -m tools.wake_corpus sichern   # gelabelte Clips aus dem selbstlöschenden Verzeichnis holen
ow-venv/bin/python -m tools.wake_corpus bilanz    # was gesichert ist — und welche Labels ihr Audio verloren haben
ow-venv/bin/python -m tools.wake_corpus messen    # das laufende Bundle gegen diesen Korpus scoren
```

**Verliert das Gate Rufe, die niemand wiederholt? (`nearmiss_shadow`, optional)**
Ein Near-Miss, auf den binnen Sekunden ein Trigger folgt, ist ein verlorener
Ruf — der Nutzer hat sich wiederholt. Wer nicht wiederholt, taucht so nie auf,
und der Near-Miss-Clip selbst endet beim Wakewort: die STT bekommt ein
einzelnes Wort und rät. Mit `nearmiss_shadow: true` schneidet der Assistent
nach jedem Near-Miss still 6 s weiter mit (`*_nearmiss_folge.wav` neben dem
Clip) und schreibt STT und Torfrage des Aktuators nach
`nearmiss_shadow.jsonl` — erst wenn kein Turn läuft, ohne Einfluss auf den
Speaches-Cooldown, und ohne je etwas auszuführen. **Das ist eine vorläufige
Einschätzung, kein Label:** jede Zeile trägt `"status": "vorlaeufig"`, und
`wake_triage` liest die Datei nicht. Ob STT plus „will der Sprecher etwas
schalten?" echte Rufe erkennt (Fragen an den Brain fallen dabei durch), ist
erst an gehörten Aufnahmen zu messen.

**Und Rufe, die nicht einmal ein Near-Miss wurden? (`rewind`, optional)**
Near-Miss und Schatten-Aufnahme sehen nur Rufe, bei denen das Modell die
Schwelle wenigstens gestreift hat. Ein Ruf, auf den gar nichts reagiert,
hinterlässt nichts. Der Rückspul-Puffer hält deshalb die letzten Minuten
Mikro **und jeden Score** im RAM und sichert sie bei zwei Anlässen: die
Sekunden vor jedem Trigger (wer nach vergeblichen Versuchen durchkommt, hat
sie dort drin) und den ganzen Puffer auf einen manuellen Marker — bei uns ein
Zigbee-Taster über MQTT, gedrückt wenige Sekunden nach dem „er hat nicht
reagiert". Neben jeder WAV liegt eine JSON mit Score-Verlauf, Zuständen,
Pegel je Sekunde und Zeitlücken im Mikro-Strom. Daran ist ablesbar, woran der
Ruf scheiterte: Score nahe 0 (Modell), knapp unter der Schwelle (Schwelle)
oder eine Lücke (Mikro war taub — kein Modellproblem). Auch hier: vorläufig,
zum Anhören, kein Label. **Datenschutz:** der Trigger-Vorlauf speichert
regelmäßig Raumgespräch; sprich das mit den Leuten ab, die dort wohnen.

## Im lauten Raum strenger (`umgebung:`, optional)

Ein Pegel-Gate blockt nur leise Fehlauslöser. Die teuren kommen vom laufenden
Fernseher oder aus einem vollen Raum: laut, und das Modell gibt ihnen genauso
hohe Scores wie einem echten Ruf (0,94–0,98). Sie unterscheiden sich in der
Dauer: ein Fernseh-Fehlauslöser liegt meist 2–3 Frames über der Schwelle, ein
echter Ruf 3–12. Und Menschen verhalten sich im Lärm ohnehin anders: wer mit
dem Assistenten reden will, schaltet den Fernseher stumm oder bittet um Ruhe,
wie bei kommerziellen Lautsprechern auch.

Deshalb wird der Trigger im lauten Raum strenger:

- **Ruhepegel, gelernt:** unteres Zehntel der Minuten-Mediane der letzten
  24 h (RMS von 300-ms-Fenstern im Leerlauf). Ein Wert je Raum und Mikrofon,
  gelernt statt eingetragen, er passt sich also der Verstärkung an. Er
  überlebt Neustarts (`umgebung.json` im Workspace). Exakte Nullen (ein
  stummes Mikrofon) zählen nicht als Ruhe.
- **Raumpegel, gleitend:** Median der letzten 30 s, ohne die letzten 3 s
  (dort steckt das Wakewort selbst).
- **Laut** = Raum ≥ `laut_faktor` × Ruhe (4). Dann braucht ein Trigger
  mindestens `streng_min_hits` Frames (4), **außer** das Wakewort ist
  mindestens `nah_faktor` × so laut wie der Raum (6): wer direkt am Mikrofon
  ruft, kommt durch.

```yaml
    umgebung:
      enabled: true
      scharf: true          # false: nur messen und loggen, nie blocken
      laut_faktor: 4.0
      streng_min_hits: 4
      nah_faktor: 6.0
      followup_im_laerm: true   # false: kein Follow-up-Fenster, wenn der Raum laut war
```

Mit `followup_im_laerm: false` entfällt das Follow-up-Fenster, wenn der Raum
vor dem Ruf laut war (dieselbe Regel). In einer vollen Werkstatt nimmt das
Fenster sonst das Gerede rund ums Mikrofon auf und schickt es an den Brain;
wer noch etwas will, sagt das Wakewort noch einmal. Handy-Satelliten sind
nicht betroffen (eigenes Mikrofon). Im Wohnzimmer anlassen: daheim waren die
lauten Follow-ups, die wir fanden, echte Antworten.

Jeder Trigger und Near-Miss trägt im `wake_events.log` das Feld `umgebung`;
ein geblockter Streak ist ein Near-Miss mit `failed_on: "umgebung"`. Weil
beide Pegel relativ sind, hängt die Regel viel weniger an der
Mikrofon-Verstärkung als `wake_rms_min`.

> **Woher die Zahlen kommen und was sie bewirkt haben.** Die Faktoren wurden
> an denselben Daten gefunden, an denen sie zuerst geprüft wurden (345
> Trigger, grobe Labels), deshalb lief die Regel als protokolliertes
> Experiment. Nach elf Tagen (2026-10-17 bis 10-27): 18 Streaks im Lärm
> geblockt, davon 11 Geräusch/Fernseher, 3 echte Rufe (2 davon kamen bei der
> Wiederholung Sekunden später durch), 4 unklar oder ohne Label. 72 Trigger im
> Lärm kamen durch, 63 davon echt. Im Alltag löst der Fernseher praktisch
> nicht mehr aus; bei Musik muss man etwas lauter rufen. Beispiel, keine
> Voreinstellung: die Near-Misses im eigenen Log ansehen.

**Aufnahme-Ende im Maschinenlärm (`vad_silero`, optional, braucht
`umgebung:`).** Eine Aufnahme endet nach einer Sprechpause, und was „Sprache“
ist, entscheidet je Chunk WebRTC-VAD (dazu `vad_voice_rms_min`).
Gleichmäßiges, breitbandiges Rauschen in hohem Pegel — Lüfter, ein
Lasercutter, eine Werkstatt — täuscht es auch auf der strengsten Stufe: in
unserem Fablab galten 80–100 % der Chunks als Sprache, die Pause kam nie, und
Aufnahmen liefen bis zum 30-s-Deckel. Mit `vad_silero: true` entscheidet
weiter WebRTC, aber Silero-VAD (kleines ONNX-Modell, `models/silero_vad/`,
MIT) darf widersprechen — **nur** bei Chunks, die leiser sind als
`vad_silero_faktor` × der Raumpegel vor dem Ruf (`umgebung`). Lautes, nahes
Sprechen wird nie überstimmt; Silero allein war zu streng (es schnitt daheim
ein leises „Stopp, Stopp“ und das Ende eines Befehls ab). Ohne Raumpegel gilt
die alte Regel.

```yaml
    vad_silero: true
    vad_silero_schwelle: 0.3   # unter dieser Silero-Wahrscheinlichkeit Einspruch
    vad_silero_faktor: 2.0     # ... aber nur unter diesem × Raumpegel
    followup_archivieren: true # auch Follow-up-Aufnahmen archivieren (für Replays)
```

`endpoint.log` trägt dann `vad_raum`, `silero_ueberstimmt_s` und
`vad_alt_ende_s` (wann die alte Regel geendet hätte — `null`, wenn noch
nicht); am ReSpeaker mit unserer Firmware auch `dsp_sprachenergie` (die
eigene Sprachenergie des XVF3800, 2-s-Maxima, nur Log). Gemessen am Archiv
(Dialog-Endpointing, Wörter per STT bis zum jeweiligen Schnitt verglichen):
daheim endeten 12 von 483 Aufnahmen früher, kein Wort verloren; im Fablab
endeten die zwei Lasercutter-Aufnahmen nach 10,2 und 3,8 s statt nach 30 s,
verloren ging nur das Gespräch im Raum nach der Frage. Kosten auf einem
Raspberry Pi 4: etwa 5 % eines Kerns während der Aufnahme. Beispiel, keine
Voreinstellung — das eigene Archiv nachrechnen
(`tools/endpoint_replay.py --dialog --silero`).

**Prüfung nach dem Trigger (`wake_pruefung:`, Schranke seit 2026-11)**
Nachtraining allein brachte das Modell nicht verlässlich unter unser
Fehlauslöser-Budget: zwei Trainingsläufe mit denselben Daten lagen um den
Faktor 2,5 auseinander. Die Idee: das Modell darf großzügig hören,
Fehlauslöser sortiert ein zweiter Schritt danach aus. Bei jedem Trigger
bekommt die erste STT-Stufe (Qwen3-ASR) den 3-Sekunden-Wake-Clip **ohne
Kontext** (mit dem Wakewort als Kontext schreibt sie es auch dorthin, wo es
niemand gesagt hat) und wird gefragt, wie wahrscheinlich dort ein Wort mit dem
Anfang des Wakeworts *beginnt* (`anfang`, z. B. „Gast“ für „Gaston“): die
Grammatik erzwingt den Anfang an jeder Wortgrenze, das Maß ist die
Log-Wahrscheinlichkeit vor der Grammatik. Nur der Anfang, weil die STT einen
echten Ruf oft als anderes Wort mit gleichem Beginn hört. Unter
`anfang_grenze` wird der Trigger zum Near-Miss (`failed_on: "anfang"`), der
Turn beginnt nie; die Aufnahme läuft währenddessen weiter, nur „Ja?“ und das
Aufnahme-Ende warten auf das Urteil (Median ~0,4 s). Fällt die STT aus oder
braucht sie länger als 2 s, geht der Trigger durch: ein toter Dienst darf keine
Rufe kosten. Gemessen an zwei verschiedenen Wakewörtern mit derselben Grenze
−6,5: echte Rufe alle ≥ −5,05 bzw. −3,6, Fehlauslöser alle ≤ −8,2 bzw. −8,3.
Eine Wahrscheinlichkeit hängt nicht am Wort, deshalb ließ sich die Grenze
übertragen. **`anfang: auto`** leitet den Anfang je Wakewort aus dessen
Bundle-Manifest ab (`text_erkennung.anfang`, sonst die ersten vier Buchstaben
des längsten Worts aus `display`); eingebaute openWakeWord-Modelle bekommen
keinen Anfang und werden nicht geprüft. Was sie nicht fängt: jemand sagt den
Namen tatsächlich im Gespräch. Vor dem Einschalten für das eigene Wort das Maß
über die archivierten Wake-Clips rechnen und die Lücke suchen.
`schranke: false` schreibt nur ins Log (`wake_pruefung.jsonl`).

## Einen Turn abbrechen, während er läuft (`barge_in`, optional)

Ein Wakeword-Fehltrigger ist nicht das Teure. Teuer ist, was danach passiert:
der Assistent wiederholt das Verstandene, das Sprachmodell fängt an zu
arbeiten, und was dieses Modell dann tut, tut es. Bis hierher gab es genau
einen Ausweg — ein Stopp-Wort **innerhalb der Aufnahme**, geprüft am
Transkript. War die Aufnahme vorbei, lief der Turn zu Ende.

Diese Lücke wurde größer, als die gesprochene Quittung („Ja?") bei
durchgesprochenen Ein-Satz-Kommandos wegfiel: ohne diesen hörbaren Hinweis
merkt man einen Fehltrigger oft erst, wenn der Assistent schon antwortet.

Mit aktiviertem `barge_in` wird das Wakewort auch gehört, **während der
Assistent selbst dran ist**. „Stopp <Wakewort>" bricht den laufenden Turn
dann ab:

- die Wiedergabe endet mitten im Satz,
- die Lebenszeichen-Phrasen hören auf,
- die HTTP-Verbindung zum Backend wird geschlossen, was den **Agent-Run
  serverseitig abbricht** (dokumentiertes Verhalten von `/v1/responses`: ein
  getrennter Client bricht den Run ab),
- nichts wird in den Chat gespiegelt, keine Follow-up-Runde beginnt,
- und optional geht eine kurze Systemnachricht in dieselbe Session, damit das
  Modell den Abbruch in seinem Verlauf sieht und den nächsten Turn nicht als
  Fortsetzung liest.

Das Stopp-Wort wird **nicht** am Wakeword-Ereignis erkannt, sondern danach am
Transkript. Der Trigger feuert auf das Wakewort, und das „Stopp", das davor
gesprochen wurde, steckt im Pre-Roll-Puffer. Deshalb funktionieren
„Stopp <Wakewort>" und „<Wakewort>, Stopp" gleichermaßen. Zuerst galt ein
Barge-in *ohne* erkanntes Stopp-Wort als neuer Auftrag, also das gewohnte
Dazwischenreden. Im Betrieb ging das schief: aus dem kurzen Stück nach dem
Trigger liest die STT das Stopp-Wort oft nicht („Staubgastur“, „Gast hoch“),
und jedes davon wurde ein neuer Turn, der wieder abgebrochen werden musste —
viermal hintereinander, während weiter „Stopp“ gerufen und im Raum geredet
wurde. Unter 25 Barge-ins in unserem Log war kein einziger echter neuer
Auftrag. Deshalb **bricht ein Barge-in nur noch ab**; wer etwas anderes will,
ruft nach dem Abbruch-Ton noch einmal das Wakewort. Das Transkript entscheidet
nur noch über das gesprochene „Okay“ und das Fehltrigger-Label (beides nur
mit Stopp-Wort).

```yaml
profiles:
  deinprofil:
    barge_in:
      enabled: true
      # Auch hören, während der Assistent selbst spricht? Siehe Warnung unten.
      while_speaking: false
      # Fallender Doppelton + kurz rote LED im Moment des Abbruchs.
      beep: true
      # Pegel-Gate für den Abbruch. Ohne Eintrag gilt wake_rms_min des Profils.
      rms_min: 400
      # Kurze gesprochene Quittung nach einem Abbruch. Leer = stumm.
      ack: "Okay."
      # Systemnachricht über den Abbruch in dieselbe Session posten.
      notify_brain: true
      # Optional: eigenes Bundle für den Abbruch. Ohne Eintrag werden die
      # Wakewords des Profils benutzt.
      wakewords:
        - bundle: stopp_gaston
          min_hits: 2
```

> **Miss nach, ob dein Assistent seine eigene Stimme erkennt, bevor du
> `while_speaking: true` setzt.** Das ist kein theoretisches Risiko, und die
> beiden Zahlen liegen weit auseinander:
>
> ```bash
> ow-venv/bin/python -m tools.bargein_echo_test digital --wiederholungen 5
> ow-venv/bin/python -m tools.bargein_echo_test akustisch --wiederholungen 3
> ```
>
> | Lauf | Selbst-Trigger | höchster Score |
> |---|---|---|
> | `digital` — reines TTS-Signal, kein Raum, keine Echo-Unterdrückung | **5 von 40** | **0,97** |
> | `akustisch` — echter Lautsprecher → Echo-Unterdrückung → echtes Mikro | **0 von 24** | **0,07** |
>
> Digital ist der Befund strukturell: ein Wakeword-Modell, das auf
> synthetischen Stimmen trainiert wurde, erkennt *die synthetische Stimme, mit
> der dein Assistent spricht* — sie liegt innerhalb seiner
> Trainingsverteilung. Getroffen hat es alle drei Gate-Pfade und vier
> verschiedene Sätze, darunter eine Denk-Phrase, in der das Wakewort gar nicht
> vorkommt. Es ist also nicht bloß die Bestätigung, die das Transkript
> wiederholt.
>
> Akustisch fiel dasselbe Material auf unserer Hardware auf 0,07: die
> Echo-Unterdrückung nimmt dem Signal nicht nur Pegel, sondern die
> Wakeword-Eigenschaft. Deshalb ist **der Default `while_speaking: false`**,
> während unsere eigene Installation auf `true` läuft — die gute Zahl hängt
> vollständig daran, dass im Audio-Pfad eine Echo-Unterdrückung sitzt (beim
> ReSpeaker nur mit `use_speaker: true`, wo der XVF3800 die
> Lautsprecher-Referenz hat). Geht die Wiedergabe stattdessen über einen
> gewöhnlichen ALSA-Lautsprecher, gilt die digitale Zahl.
>
> Mit `while_speaking: false` ist ein Selbst-Abbruch strukturell unmöglich —
> gehört wird nur, solange nichts gesprochen wird — und der Abbruch greift
> weiterhin beim Denken und Warten, also im Fenster, das Sekunden bis Minuten
> dauert. Nach einem Wechsel von Stimme, Lautstärke, Modell oder Audio-Hardware
> neu messen.

**Mach den Abbruch wahrnehmbar.** Das einzige Signal, dass ein Abbruch ankam,
ist sonst die mitten im Satz abbrechende Stimme — und das reicht nicht: in
unserem ersten Live-Test lief die folgende Aufnahme 18 Sekunden ohne weiteres
Zeichen. Zwei Dinge beheben das, und sie quittieren Verschiedenes:

- `beep` spielt im Moment des Abbruchs einen kurzen **fallenden Doppelton**,
  dazu kurz eine rote LED. Er sagt „ich habe mitten im Satz aufgehört und höre
  jetzt zu", und er kommt sofort — ohne auf die Spracherkennung zu warten, die
  rund eine Sekunde braucht.
- `ack` wird hinterher gesprochen und nur dann, wenn im Transkript wirklich ein
  Stopp-Wort stand. Er sagt „ich habe das als Abbruch verstanden".

Beim ersten bewusst ein Beep und keine Sprache: der Moment, in dem der Nutzer
auf eine Antwort auf „ist das angekommen?" wartet, ist genau die Sekunde, die
dein TTS braucht. Und mach ihn deutlich anders als das Geräusch für „ich höre
zu" — unseres ist ein einzelner *steigender* Ton, der Abbruch ein *fallendes*
Paar.

**Halte die Aufnahme nach einem Abbruch kurz.** Ein Barge-in wird in einem
Atemzug gesagt — ein Stopp-Wort oder ein knapper neuer Auftrag; niemand hält
dort eine Denkpause. Mit unserem normalen Dialog-Endpointing (2 s Nachlauf,
30 s Deckel) blieb die Aufnahme nach dem Abbruch 18,2 Sekunden offen und fing
die Frage einer **unbeteiligten zweiten Person** ein, die dann als neuer Auftrag
beantwortet wurde. Für diesen Zustand ist das Kommando-Endpointing (1 s, 8 s)
das richtige.

**Und beende sie, wenn nach dem Trigger nichts mehr kommt.** „Stopp Gaston" und
sogar ein schnelles „Gaston stopp" sind fertig gesprochen, *bevor* das Wakewort
feuert — das Stopp-Wort steckt also ganz im Pre-Roll, und den sieht der VAD nie.
„Ende nach Stille, die auf Sprache folgt" wartet dann auf Sprache, die nicht
kommt: bei allen drei Abbrüchen in unserem Archiv blieb die Aufnahme offen (LED
zeigte weiter „ich höre zu"), bis der Nutzer noch einmal „Stopp" sagte. Unsere
Regel: kommt nach einem Barge-in eine Nachlauf-Länge lang keine Sprache, endet
die Aufnahme als reiner Abbruch und geht **nie** als Auftrag weiter. Zähl
stattdessen nicht einfach den Pre-Roll als Sprache und lass die STT
entscheiden: aus so einem kurzen Stück las sie in einem von drei Fällen kein
Stopp-Wort („Gastvorstellung."), und das wäre als neuer Auftrag an den Brain
gegangen. Messen mit `tools/endpoint_replay.py --bargein`.

**Wenn du etwas Ähnliches baust: prüfe das Abbruch-Kennzeichen erneut, nachdem
du dein Audio-Lock bekommen hast.** Unser erster Live-Abbruch sprach noch einen
Satz — weil dieser Satz die Abbruch-Prüfung schon passiert hatte und dann am
Wiedergabe-Lock hing, das die noch vorgelesene Bestätigung hielt. Als die
korrekt abbrach, gab sie das Lock frei, und der wartende Satz lief mit
veralteter Prüfung durch. Der Abbruch hatte die Antwort also nicht verhindert,
nur verzögert. Ein einzelner Satz genügt, damit sich die ganze Funktion kaputt
anfühlt.

**Was ein Abbruch nicht kann:** ein Schaltbefehl, den der Voice-Aktuator
erledigt, ist etwa eine halbe Sekunde nach Aufnahmeende schon ausgeführt. Da
kommt kein gesprochenes „Stopp" hinterher. Die Wiedergabe zu stoppen macht das
Licht nicht wieder aus. Barge-in schützt vor dem Sprachmodell, nicht vor einer
Lampe.

Jeder Abbruch und jeder Near-Miss landet in `wake_events.log`
(`result: "bargein"` / `"bargein_nearmiss"`) samt eigenem Audio-Clip — das Gate
lässt sich damit offline sweepen wie das Wakewort selbst.

## Voice-Aktuator (optional)

Schaltbefehle wie „Mach das Küchenlicht an" gehen normalerweise denselben Weg
wie jede andere Frage: über das Sprachmodell im Backend. Das dauert Sekunden.
Der Voice-Aktuator fängt sie direkt nach der Spracherkennung ab und führt sie
lokal aus — gemessen **rund 0,5 Sekunden** statt mehrerer Sekunden.

```
STT-Text → kleines LLM formt EINEN JSON-Intent → POST /intent an die
           Hausautomation → deren Antworttext wird wörtlich vorgelesen
```

Ist der Satz kein Schaltbefehl, läuft alles unverändert weiter zum Backend.
Fällt das kleine Modell aus, ebenfalls — der Aktuator ist ein Abkürzer, kein
Nadelöhr.

**Nur eine direkte Ansprache erreicht den Aktuator.** Schalten darf ein Satz
nach dem Wakewort oder als Antwort auf die eigene Rückfrage des Aktuators. Ein
Barge-in darf es nicht — er ist zum Abbrechen da, nicht zum Schalten. Ebenso
wenig eine Follow-up-Runde nach einer Backend-Antwort —
das Mikrofon ist ohne Wakewort offen, man spricht mit dem Backend, und das
kleine Modell liest einen verhörten Satz bereitwillig als Befehl („den
gesamten Kalender sperren" kam aus der Spracherkennung als Kauderwelsch und
wurde als „Rollostop starten" ausgeführt). Solche Sätze gehen ans Backend, das
über den MCP-Weg unten weiterhin schalten kann.

**Eine Rückfrage, dann das Backend.** Ist ein Befehl nicht sicher
ausführbar (Ziel unbekannt, Gruppe im Satz nicht belegt …), fragt der
Aktuator einmal nach. Ist auch die Antwort nicht sicher, entscheidet das
Backend — mit beiden Sätzen und dem Grund als Hinweis
(`locale.unklar_hinweis`), statt dass der Nutzer mit dem Wakewort von vorn
beginnen muss. Anlass: „den rechten Küchenrollo auf siebzig Prozent“ wurde
zweimal abgewiesen (das Modell wählte die Gruppe beider Rollos, die
Gruppen-Regel hielt es auf), das Backend traf danach sogar eine verstümmelte
Fassung. Der Preis sind einige Sekunden in genau diesen Fällen.

**Optionale Torfrage (`actuator.tor_enabled`).** Die Klassifikation muss sich
auf ein Ziel festlegen, auch wenn keines gemeint ist. Mit Torfrage beantwortet
dasselbe kleine Modell zuerst nur „will der Sprecher etwas schalten? ja/nein";
alles außer ja geht ans Backend. Auf unseren 182 Messsätzen (inklusive echter
Turns) sanken die Falsch-Schaltungen damit von 3 auf 0 — der Preis: 16 von 86
Kommandos nehmen den langsamen Weg übers Backend. Die Wahrscheinlichkeit des
Modells für „ja" wird mitgeloggt, entscheidet aber nicht — bei einem kleinen
LLM ist sie nicht kalibriert. Der Prompt ist deutsch und installationsbezogen
(`actuator.tor_prompt`); wer ihn in einer anderen Sprache nutzt, misst neu.

**Optionaler zweiter Klassifikator: Laya (`actuator.laya_url`, `actuator.klassifikator`).**
[Laya](https://github.com/NandhaKishorM/laya) ist ein Encoder mit
Entscheidungskopf (kein Text), der über `laya-serve` Tor, Ziel und Aktion in
einem Durchlauf beantwortet; den Wert liest ein einfacher Parser aus dem Satz.
Sein Ergebnis läuft durch dieselbe Prüfung (`verdict()`) wie das des kleinen
LLM. `klassifikator` legt fest, wer entscheidet (`gemma`, Default, oder
`laya`); der andere urteilt im Schatten mit, schaltet nie und landet daneben
in `actuator_schatten.log` — so lässt sich ein Kandidat auf echten Sätzen
messen, bevor er entscheiden darf. Entscheidet Laya und antwortet nicht
(Dienst gestoppt, Timeout `laya_timeout`), entscheidet das LLM im selben
Turn. Mit `laya_rueckfrage` (Default an) fragt der Assistent nach, wenn Laya
eine Schaltabsicht erkennt, aber kein Gerät — statt den Satz an ein Backend
zu geben, das raten müsste. Ohne Feinabstimmung taugt Laya dafür nicht:
trainiert wird auf Sätze, die aus den eigenen capabilities erzeugt werden
(`tools/tor_trainset.py`, `tools/laya_aktuator_train.py`, eigener venv mit
torch; Ablauf und Fallen in `LAYA_TRAINING.md`). Ein Checkpoint gehört zu
genau einer Zielliste; ändern sich die Ziele, wird neu trainiert. Vergisst
man das, schlägt nichts fehl — Laya antwortet nur schlechter. Deshalb meldet
der `laya-serve`-Wrapper in `/health` die capabilities-Version des
Checkpoints, der Assistent vergleicht sie nach jedem Refresh mit der
Live-Version und meldet eine Abweichung (Telegram, Chat des Überwachers), und
`tools/laya_nachtraining.py` (systemd-Timer, nachts) trainiert bei Abweichung
neu: zwei Seeds, gegen das Test-Set neben dem laufenden Checkpoint gemessen,
umgeschaltet nur, wenn seine Falschschaltungen nicht mehr Schaden anrichten und
der Rauchtest nach dem Umschalten die Zahlen reproduziert. Jede
Falschschaltung zählt 1, es sei denn, `testsets/schaden.json` gibt Punkte je
Ziel, Aktion oder Gerätetyp vor (ein fälschlich ausgeschalteter Fernseher
stört mehr als ein falsches Licht; Aufbau in `tools/laya_schaden.py`). Die
Punkte wählen nur das Modell, am Schalten ändern sie nichts. Die Vorlagen des Generators
sind deutsch.

**Die Ausgabe des Modells kurz halten.** Die Klassifikation antwortet in
kompaktem JSON, erzwungen per GBNF-Grammatik. Mit einem JSON-Schema allein
durfte das Modell einrücken — 52 statt 29 Token, doppelte Latenz, keine
zusätzliche Information. Die Zeit steckt im Erzeugen der Token; auf
langsamer Hardware (wir betreiben die Klassifikation auf einer integrierten
GPU) entscheidet das, ob der Abkürzer noch einer ist.

**Der Assistent enthält nur die Sprachseite.** Die ausführende Seite stellst du
selbst bereit: zwei HTTP-Endpunkte, `GET /capabilities` (was darf geschaltet
werden) und `POST /intent` (tu es). Womit du sie baust, ist dem Assistenten
gleich — Node-RED, Home Assistant, openHAB oder ein fünfzigzeiliges Skript.

**→ [`ACTUATOR_INTERFACE.md`](ACTUATOR_INTERFACE.md)** beschreibt den Vertrag
vollständig, samt Begründung jeder Design-Entscheidung, einer lauffähigen
Mindest-Implementierung in Flask und einer Abnahme-Prüfung per `curl`.

Das Gerätevokabular wird **nicht** im Assistenten gepflegt: Schema und Prompt
des kleinen Modells entstehen zur Laufzeit aus `/capabilities`. Ein neues Gerät
dort anlegen genügt — es ist sofort sprechbar, ohne Neustart und ohne
Prompt-Änderung.

**Zwei Befehle in einem Satz** („schalte das Abendlicht ein und mach den
Wohnzimmerrollo zu“): Das kleine Modell bildet einen Intent je Satz und
mischte dabei Ziel und Aktion der beiden Hälften („Küchenlicht aus und das
Flurlicht an“ → Flurlicht **aus**). `services/aktuator_und.py` zerlegt solche
Sätze deshalb vorher fest, ohne Modell, an „und“, Komma und Satzende, und
schickt jeden Teil einzeln durch die Klassifikation. „Tischlicht und Sofalicht
aus“ wird dabei zu zwei Teilen mit derselben Aktion. Geschaltet wird nur, wenn
**alle** Teile ausführbar sind; sonst geht der ganze Satz an den Brain (auch
bei „wenn“, „nicht“ oder einer Zeitangabe). Die Wortlisten sind deutsch, für
eine andere Sprache sind sie zu ersetzen. Gemessen mit
`tools/aktuator_und_test.py` (Sätze aus dem eigenen gelabelten Set geklebt
plus handgeschriebene); FALSCH und „halb“ (nur ein Teil geschaltet) müssen 0
bleiben.

### Derselbe Weg für den Brain (MCP)

Der Aktuator erledigt nur, was er sicher als Schaltbefehl erkennt. Alles
andere geht an das große Modell — darunter Sätze, die *doch* schalten sollen,
nur eben in einer Form, die der Aktuator nicht zuordnen konnte. Ohne einen
eigenen Weg greift das große Modell dann zur rohen Hausautomations-API: ohne
Ziel-Whitelist, ohne Wertprüfung, ohne Rückfrage. Genau daraus entstand am
2026-08-01 der Vorfall, der diese Sektion veranlasst hat — ein verhörter
Gerätename wurde erraten und traf alle Rollos im Haus.

`voice_assistant/mcp_actuator.py` ist ein stdio-MCP-Server, der dem großen
Modell dieselbe abgesicherte Schnittstelle gibt, mit zwei Werkzeugen:

| Werkzeug | Wirkung |
|---|---|
| `haus_ziele()` | Alle Ziele mit Namen, erlaubten Aktionen, Wertebereich, `kosten`, `reversibel` — ein **geschlossenes Vokabular** |
| `haus_schalten(ziel, aktion, …)` | `POST /intent`, Antwort-Envelope unverändert |

Es gibt bewusst **kein** Freitext-Werkzeug: der ganze Gewinn ist, dass ein
Gerätename, der in `haus_ziele()` nicht vorkommt, nicht existiert — statt
erraten zu werden.

Eine Regel dazu gehört in die Werkzeug-Anleitung des großen Modells, sonst
kommt sie nicht von selbst: **steht ein Eintrag aus `namen` wörtlich im Satz,
ist das das Ziel** — nicht nach der Wortbedeutung auf eine größere Gruppe
umdeuten. Ein großes Modell liest Bedeutung, nicht Namen. Gibt es eine
Alltagsgruppe „alle Rollos" (bewusst ohne Kinderzimmer) neben einer Gruppe
„Rollos im ganzen Haus", nimmt es für „alle Rollos" die vollständige Menge,
denn wörtlich heißt „alle" ja alle. Die Rückfrage des teuren Ziels fängt das
nicht ab: sie wird bestätigt, und es fährt mehr als gemeint. Gesehen in dieser
Installation, fünfmal in Folge. Das kleine Modell des Aktuators hat das Problem
nicht, es vergleicht Namen. Und Vorsicht mit Beispielen in der Anleitung
selbst: eine Formulierung wie „Rückfrage bei teuren Zielen, etwa alle Rollos"
setzt genau die falsche Gleichung.

Gepostet wird mit einer eigenen `quelle`, damit die ausführende Seite ihr Gate
genauso anwendet wie beim Aktuator; das Reservieren weiterer `quelle`-Werte
für andere Aufrufer bleibt dadurch möglich. Jeder Aufruf landet in derselben
Protokolldatei wie die Aktuator-Turns — sonst wären die Schaltvorgänge des
großen Modells unsichtbar, und genau deshalb hat den Vorfall niemand bemerkt.

Aktiviert wird der Aktuator pro Profil; ohne den Block ist er aus:

```yaml
    actuator:
      enabled: true
      base_url: "http://<hausautomation>:1880/voiceact"
      llm_url:  "http://localhost:8090/v1/chat/completions"
      mqtt_host: ""          # optional: sofortige Benachrichtigung bei
                             # Änderungen; leer = nur Poll alle 10 min
```

Als lokales Modell wird ein kleines instruktionsfähiges LLM hinter einer
OpenAI-kompatiblen API erwartet (getestet: Gemma-4-E2B-Q4 über llama.cpp).
Die Anfrage trägt eine GBNF-Grammatik (das Feld `grammar` von llama.cpp), bei
jedem refresh aus der Ziel-Liste erzeugt: das Modell kann nur kompaktes JSON
mit bekannter Ziel-id, bekanntem Verb und bekannter Einheit erzeugen. Vorher
lief es über `response_format: json_schema`; das ließ dem Modell Leerraum
frei, es rückte das JSON ein, doppelte Token und doppelte Latenz. Die
Grammatik schränkt die Aktionen bewusst *nicht* pro Ziel ein: bei Kauderwelsch
wählt das Modell oft eine ungültige Kombination, die der Verdict-Schritt
abfängt. Die geschlossene Form des Intents ist die halbe Sicherheit, die
andere Hälfte prüft die ausführende Seite.

Der Token für die Endpunkte steht in `voiceact-token.txt` im Projektverzeichnis
(gitignored) und geht als Header `X-Actuator-Token` mit.

**Der Prompt des Klassifikators ist deutsch — und austauschbar.** Er ist die
einzige sprachabhängige Stelle des Projekts. Wer ihn auf Englisch (oder eine
andere Sprache) betreiben will, setzt `actuator.system_prompt` im Profil; der
Code selbst enthält keine feste Ziel-id und kein Gerätewort. Ziel-Liste,
Kontrast-Beispiele und die Regel für Geräte-Mehrzahl ohne Raumangabe entstehen
bei jedem Refresh aus `/capabilities` und werden über die Platzhalter
`{ziel_liste}`, `{kontrast}` und `{gruppen_regel}` eingesetzt. Alle Schlüssel
stehen in `config.example.yaml`.

**Wer den Prompt ersetzt, misst neu.** `tools/actuator_grammar_test.py` fährt
ein festes Test-Set gegen den echten `classify()`-Pfad und schreibt die
capabilities-Version mit in die Ausgabe — eine Zahl gilt immer nur für einen
Stand der Geräteliste. Zwei Erkenntnisse aus unseren Messungen, die
sprachunabhängig sein dürften: wenige Few-Shots schlagen viele, und die
Mehrzahl-Regel wirkt nur *hinter* der Ziel-Liste, nie davor. Die Testsätze
gehören mit übersetzt.

Turns, die der Aktuator selbst erledigt, sieht das Backend nicht — sie landen
deshalb als JSONL in `<workspace>/actuator_turns.log`.

### Gewohnheiten statt Rückfrage (`gewohnheiten:`, optional, Experiment)

„Rollos auf“ ohne Raum ist mehrdeutig, und der Aktuator fragt zurück. Morgens
ist aber meist jeden Tag dieselbe Gruppe gemeint. Mit einem
`gewohnheiten:`-Block schlägt der Assistent den Satz vor der Rückfrage in einer
Gewohnheiten-Datei nach: Hat der Klassifikator ein Kommando ohne Ziel erkannt
(oder eine Gruppe, die der Satz nicht nennt), *beginnt* ein Wort mit einem
Gerätewort („Rollos“, nicht „Küchenrollos“), passt die Aktion und liegt die
Uhrzeit im Fenster der Gewohnheit, entfällt die Rückfrage. Der Satz geht mit
einem Hinweis an den Brain (`locale.gewohnheit_hinweis`): welche Gruppe an wie
vielen der letzten Tage gemeint war. Der Brain schaltet genau diese Gruppe,
sagt sie an und kann trotzdem fragen, wenn etwas dagegen spricht.

```yaml
gewohnheiten:
  enabled: true
  datei: ~/pfad/zu/gewohnheiten.json  # schreibt, wer die Gewohnheiten rechnet
  min_konfidenz: 0.8                  # Anteil der Tage, an denen diese Gruppe gemeint war
  min_tage: 10                        # mindestens so viele Tage Daten
  max_alter_tage: 10                  # ältere Datei = kein Hinweis, Rückfrage wie bisher
  geraete:                            # Gerätetyp -> Wortanfänge im Satz
    rollo: ["rollo", "rolladen", "rolläden", "jalousie"]
```

Gerechnet wird die Datei nicht hier. In unserer Installation leitet ein
anderer Agent sie aus der Schaltgeschichte in der Zeitreihen-Datenbank ab
(Schema `hauswacht.gewohnheiten.v2`/`v3`, Felder je Gewohnheit: `geraetetyp`,
`aktion`, `gruppe`, `fenster_beginn`/`fenster_ende` mit `fenster_tz`, `tage`,
`treffer`, `konfidenz`; siehe `voice_assistant/services/gewohnheiten.py`).
Jedes Problem mit der Datei (fehlt, kaputt, alt, unbekanntes Schema) heißt:
kein Hinweis, also Verhalten wie vorher.

**Eine Gewohnheit darf sich nicht selbst bestätigen.** Schaltet der Brain
wegen eines Hinweises, schickt er `ziel_erschlossen: true` (Ziel erschlossen,
nicht gesagt); die ausführende Seite schreibt das mit, und wer die
Gewohnheiten rechnet, lässt solche Schaltungen aus der Gruppen-Statistik
heraus (`ACTUATOR_INTERFACE.md`). Die Schwelle 0,8 ist geschätzt, nicht
gemessen: bisher lag jede Gewohnheit bei 1,0.

### Überwacher (Stufe 1 — nur lesen und melden)

Da der Aktuator das Backend überspringt, prüft nichts nach, ob das Gesagte
mit dem Geschalteten übereinstimmt. Der Überwacher schließt diese Lücke
konservativ: er prüft jeden Aktuator-Turn und meldet Diskrepanzen — er
greift **nicht** ein, schaltet nicht, korrigiert nicht.

Die semantische Prüfung nutzt ein LLM (OpenAI-kompatibles API, wie der
Aktuator selbst). Ein kurzer System-Prompt fragt: passt das Transkript zum
Intent? Das LLM erkennt subtilere Muster die eine Regex-Heuristik verfehlt
— Verneinungen, Einschränkungen, Präposition vs. Aktion („auf 10%" ist eine
SETZEN-Aktion, nicht die Aktion „auf" = ganz öffnen). Siehe
`voice_assistant/services/watcher.py`.

**Hauswissen (optional, `haus_mcp_url`).** Ein Überwacher, der das Haus nicht
kennt, erfindet es: unserer hat einen Raum „gefunden“, den es nicht gibt, und
verhörte Wörter mit ausgedachten Bedeutungen erklärt. Bietet die
Haussteuerungs-Seite einen MCP-Server mit dem Werkzeug `haus_weltmodell`
(Personen, Räume und wie die Familie sie nennt, welches Ziel wo ist, was
hauseigene Ziele bedeuten), holt der Überwacher dieses Weltmodell und legt es
vollständig in seinen Prompt — geholt vom Code, nicht vom Modell, denn ein
Modell merkt nicht, dass ihm Wissen fehlt. Vor jeder Prüfung fragt er nur die
Version ab und lädt bei Änderung neu. Der Überwacher bekommt einen eigenen
Token, damit die Gegenseite unterscheiden kann, wer fragt. Ohne
`haus_mcp_url` verhält er sich wie bisher. Prompt-Änderungen misst
`tools/argus_replay.py` (alter gegen neuen Prompt über die protokollierten
Turns; die Labels früherer Befunde liegen in einem privaten Test-Set).

Zusätzlich eine deterministische strukturelle Prüfung ohne LLM:

- **EXEC_DIFFERS** — die Haussteuerung hat ein anderes Ziel/eine andere
  Aktion ausgeführt als der Intent verlangte.
- **STATUS_PROBLEM** — die Automation antwortet nicht „ausgefuehrt" (abgelehnt,
  unbekanntes Ziel, zurückgestellt). Wird archiviert, aber nicht nach Telegram
  geschickt (zu laut).

**Wann er prüft.** Nicht jeden Turn sofort — arbeitet der Klassifikator
gut, kommt dabei vor allem Schweigen heraus und ab und zu ein Fehlalarm.
Stattdessen drei Wege:

- **Sofort, wenn der Schatten anderer Meinung ist**: läuft ein zweiter
  Klassifikator im Schatten (`actuator.schatten`) und hätte er anders
  entschieden, wird der Turn gleich geprüft. In unseren Oktober-Daten lagen
  5 von 7 Meldungen auf solchen Turns, etwa 17 im Monat. Ohne Schatten
  bleibt dieser Weg einfach leer und alles geht in den Tageslauf — den
  Schatten-Klassifikator also nicht entfernen, nur weil der entscheidende
  gut ist.
- **Sofort nach einem Wechsel von Checkpoint oder capabilities**, bis
  `fenster` (Standard 20) ausgeführte Turns geprüft sind. Wird der
  Klassifikator automatisch nachtrainiert und umgeschaltet, schaut nur hier
  jemand, ob der neue sich im echten Betrieb anders verhält.
- **Alles Übrige einmal am Tag** um `tageszeit` (Standard 22 Uhr), ab einem
  Wasserstand in `actuator_turns.log`. Eine Meldung nur bei Befund.

Was damit spät auffällt: Fehler, die beide Klassifikatoren teilen (eine
Sprechweise, auf die keiner trainiert ist). Die zeigt der Tageslauf.

Bei LLM-Fehlern (Provider down, Timeout) bleibt der Turn offen und der
Tageslauf versucht ihn erneut; ein Ausfall wird einmal am Tag gemeldet,
nicht je Turn. Timeout ist 30s mit einem Retry bei Netzwerk-/Timeout-
Fehlern. Einmal pro Woche (im Tageslauf am Sonntag) kommt ein kurzes
Lebenszeichen in den Chat — sonst heißt Schweigen „alles gut“ oder „der
Überwacher ist tot“, und man kann es nicht unterscheiden.

Einmaliges CLI-Tool (liest das Log, klassifiziert, dedupliziert):

```bash
ow-venv/bin/python -m tools.actuator_watch
ow-venv/bin/python -m tools.actuator_watch --seit 3   # nur letzte 3 Tage
ow-venv/bin/python -m tools.actuator_watch --alles     # auch schon gesehene
```

Hintergrund-Worker im Assistant, der in einen separaten Telegram-Chat
meldet (nicht den Familien-Voice-Chat):

```yaml
    watcher:
      enabled: true
      chat_id: "<telegram-chat-id>"   # separate Gruppe, nicht der Voice-Spiegel
      quiet_start: 1                   # keine Meldungen 01:00–07:00 Uhr
      quiet_end: 7
      llm_url: "https://<provider>/v1/chat/completions"
      llm_model: "<modell>"
      llm_api_key: "<api-key>"
      llm_timeout: 30
      haus_mcp_url: "http://<haussteuerung>/mcp"   # optional, Weltmodell
      haus_mcp_token: "<eigener-token>"            # nicht der Token des Backends
      fenster: 20                     # sofort geprüfte Turns nach Modellwechsel
      tageszeit: 22                   # Tageslauf, volle Stunde
```

Nur `LLM_MISMATCH` und `EXEC_DIFFERS` werden nach Telegram geschickt;
während der Stille-Zeit wird nichts sofort geprüft, diese Turns holt der
Tageslauf. Stufe 1
ist bewusst konservativ — der teuerste Fehler des Überwachers wäre eine
*eingebildete* Korrektur, physisch im Haus, womöglich nachts. Spätere Stufen
(Gruppen-Vervollständigung, proaktive Rückfrage bei objektivem Signal)
bauen darauf auf, sobald Stufe 1 sich über Wochen bewährt hat.

## Küchentimer (optional, `timer:`)

„Gaston, Nudeltimer acht Minuten“: Der Assistent hält die Timer
(`services/kuechentimer.py`, Zustand in `~/.openclaw/workspace/timer.json`,
überlebt Neustarts). Anzeigen und Klingeln übernehmen **Senken**, also jeder
HTTP-Endpunkt, der den Vertrag in **`TIMER_INTERFACE.md`** erfüllt (ein
Wand-Tablet, ein Kiosk-Monitor, ein ESP-Display). Bestätigt keine Senke das
Klingeln, klingelt der Lautsprecher des Assistenten.

```yaml
    timer:
      enabled: true
      klingeln: 3              # Klingel-Folgen je Ablauf (Default; je Timer per Sprache)
      klingel_abstand_s: 5
      nachlauf_faktor: 2       # abgelaufen sichtbar: Laufzeit × Faktor,
      nachlauf_min_s: 300      #   mindestens so lange
      nachlauf_max_s: 1800     #   höchstens so lange
      ansage: true             # "Nudel-Timer ist abgelaufen." am Lautsprecher
      lautsprecher_rueckfall: true
      senken:
        - name: kueche
          url: "http://<host>:<port>/api/timer"
```

Bewusst anders als beim üblichen Smart-Speaker-Timer:

- **Er hört von selbst auf** nach `klingeln` Folgen, wie jeder Küchenwecker.
  „Stopp“ beendet nur das Klingeln früher, und der Timer bleibt sichtbar.
- **Er zählt nach dem Ablauf weiter**, in anderer Farbe („Nudel −2:30“), bis
  zur doppelten Laufzeit, mindestens 5 und höchstens 30 Minuten. Ein
  Eier-Timer muss nicht eine halbe Stunde rot dastehen.
- Ein neuer Timer ohne Namen ersetzt den alten ohne Namen. „Lösch den Timer“
  ohne Namen fragt nach, wenn mehrere laufen.

Zwei Eingänge: Ein **fester Parser** (`services/timer_parser.py`, ohne Modell)
läuft vor dem Aktuator und mit denselben Sperren (nur Erstansprache, nie
Follow-up oder Barge-in). Was er nicht eindeutig liest, geht an den Brain, und
der hat das MCP-Werkzeug `kuechentimer` (derselbe Server wie
`haus_schalten`). Der Parser ist deutsch wie der Aktuator-Prompt. Änderungen
misst `tools/timer_parser_test.py`, und FALSCH muss 0 bleiben. Auf
eingesprochenen Küchen-Sätzen nahmen 31 von 40 Befehlen den Schnellweg. Alle
übrigen hatte die STT bei „Timer“ verhört.

**Timer-Hinweis für den Brain.** Gibt der Parser einen gesprochenen Satz
weiter, der „Timer“/„Eieruhr“ oder eine Dauer nennt („zwölf Minuten“, keine
Uhrzeit), hängt der Assistent `locale.timer_hinweis` an: Ist ein Küchentimer
gemeint, `kuechentimer` nehmen, nur der klingelt im Haus; ein Cron-Job
(OpenClaws `automations`) meldet sich nur im Chat. Gilt im Erst-Turn, im
Follow-up und am Handy-Satelliten; Chat-Nachrichten bekommen ihn nie, denn wer
im Chat schreibt, kann sonstwo sein, und dort ist eine Erinnerung im Chat das
Richtige. Ohne den Hinweis nahm der Brain bei einer Timer-Frage oder einem
„sag mir Bescheid“-Satz jedes Mal `automations` und sagte trotzdem „der Timer
läuft“: `automations` steht in OpenClaws Systemprompt, der Küchentimer liegt
hinter `tool_search`. Bewusst keine Regel in der `AGENTS.md`, die gälte auch
im Chat. Gemessen mit `tools/timer_werkzeug_test.py`: ohne 6/12, mit Hinweis
18/18 (Erinnerungen ohne Kochen blieben bei `automations`). Schwachstelle: eine
mehrdeutige Dauer („…für zehn Minuten“, ein verhörter Mikro-Befehl) wird zum
Küchentimer.

## OpenClaw-Integration

### Aussprache-Liste (optional, `aussprache:`)

Piper schickt jedes Wort durch die espeak-ng-Regeln der Stimmsprache, deshalb
klingen Fremdwörter und Namen falsch („Sauce" als *Sau-ke*, „Andrew Jackson"
als *Andreef Jakson*). Eine andere Stimme hilft nicht, alle teilen dieses
Vorverarbeiten. Piper liest Text in `[[ … ]]` als Phoneme, also ersetzt der
Assistent bekannte Problemwörter direkt vor der Synthese (Telegram und der
Brain sehen weiter normalen Text):

1. **Grundstock aus dem Wiktionary** (`data/aussprache/de_wiktionary.tsv`,
   ~19 000 Wörter, CC BY-SA): Das deutsche Wiktionary gibt Fremdwörtern ihre
   *im Deutschen übliche* Aussprache — im Blindtest gewann genau diese 4 von 6.
   Aufgenommen wird nur, wo espeak deutlich anders spricht; Homographen (auch
   über Groß/klein: „Seine" der Fluss gegen „seine"), Funktionswörter und
   Wörter unter 4 Buchstaben bleiben draußen — gemessen an dem, was der
   Assistent tatsächlich gesagt hat: ohne diese Regeln bekamen die zwei
   häufigsten Wörter („der", „Die") falsche Einträge. Die IPA wird auf die
   Zeichen abgebildet, die espeak selbst erzeugt, denn nur die hat die Stimme
   je gehört (Wiktionarys ʁ, ̯, ʔ kommen in espeak-Ausgabe nicht vor).
   Erzeugen: `tools/aussprache_grundstock.py <dewiktionary-Abzug>`.
2. **Fälle sammeln sich von selbst**: gesprochene Wörter, die weder in der
   Liste noch im Wiktionary-Wortschatz stehen (Namen, neue Anglizismen).
3. **Sind genug beisammen (`min_faelle`, 50)**, startet ein Timer
   `tools/aussprache_ergaenzen.py`: Ein beliebiges OpenAI-kompatibles LLM
   (`llm_url`, `llm_model`) schlägt je Wort eine deutsche Umschreibung und eine
   IPA vor; beide werden synthetisiert und durch die STT zurückgehört, und nur
   eine Fassung, die das Wort zurückbringt, wird übernommen — ohne Anhören.
   Bringt schon die heutige Aussprache das Wort zurück, entsteht kein Eintrag.
4. **Direkt korrigieren über den Brain** (`voice_aussprache_setzen`): Der Nutzer
   sagt, wie es in deutscher Schreibung klingen soll („*Sohße*"); es gilt sofort,
   und eine Probe wird vorgesprochen.

Erzeugte Einträge bleiben privat; `tools/aussprache_veroeffentlichen.py`
übernimmt die öffentlichen nach `data/aussprache/de_ergaenzt.tsv` (mit harten
Filtern für Sprechernamen und Bestandteile von Gerätenamen — die
„öffentlich"-Markierung des LLM war nicht zuverlässig). Nur für Piper-Stimmen;
für eine andere Sprache deren Liste anlegen und `sprache` setzen.

**Englische Stellen (`englisch: true`).** Die meisten Musiktitel und
Interpreten sind englisch, und keine Liste kann sie alle fassen. Deshalb wird
eine deutsche Antwort Wort für Wort gegen zwei Wortlisten geprüft (Debian
`wamerican` und `wngerman` unter `/usr/share/dict`, `services/englisch.py`):
Eine Folge von Wörtern, die nur in der englischen Liste stehen, ist Englisch,
Wörter aus beiden Listen direkt daneben gehören dazu („*Wind* of Change“),
unbekannte Wörter (Namen, absichtlich falsch Geschriebenes) übernehmen
Englisch vom englischen Nachbarn, solange kein deutsches Wort danebensteht.
Deutsche Funktionswörter, die auch englisch sind („den“, „in“), gehören nur
dazu, wenn sie eingeschlossen sind. So eine Stelle geht durch die englischen
espeak-Regeln und wird auf die Laute der deutschen Stimme abgebildet — es
klingt wie ein Deutscher, der Englisch spricht, und bei Musiktiteln ist das
genau richtig. Einträge aus `eigen`/`ergaenzt` gewinnen weiterhin; der
Wiktionary-Grundstock nicht, der liest englische Wörter deutsch. Gemessen an
einer blind gelabelten Stichprobe der eigenen Musiksammlung
(`tools/musik_sprache_test.py`, Einzelheiten im Docstring): etwa 77 % richtig,
kein deutscher Titel, der schlechter klang.

**Speaches mit piper-tts 1.3.0 (z. B. `speaches 0.9.0-rc.3`) braucht einen
Patch.** Dort wird Text nach einem `[[ … ]]`-Block zum eigenen Satz; steht das
Wort am Satzende, bleibt ein leerer Satz übrig, aus dem die Stimme ein lautes
Geräusch macht („*zischd*" nach dem Wort, mitten im Satz unhörbar). piper-tts
1.4.1 hat das behoben; für ältere Fassungen liegt die Korrektur als
`patches/piper_voice.py` in [openclaw-voice-stack](https://github.com/jochen/openclaw-voice-stack)
und wird über `piper/voice.py` im Container gelegt.

```yaml
    aussprache:
      enabled: true
      sprache: de
      llm_url: http://<llm-host>:<port>   # optional; ohne wird nur gesammelt
      llm_model: <modell>
      min_faelle: 50
      englisch: true                     # optional; englische Stellen englisch (nur Deutsch)
```

### Dienst-Wächter (optional, `dienstwaechter:`)

Die Rückfall-Ketten (STT Stufe um Stufe, Gemma statt Laya) haben eine
Kehrseite: ein toter Dienst wird **unsichtbar**. Bei uns waren Qwen-STT und
Laya 15 Stunden weg — die Container liefen innen gesund, aber ihre
Port-Weiterleitung zum Host war gestorben — und jeder Turn lief still über die
nächste Stufe. Gemerkt hat es niemand.

Der Wächter fragt einmal pro Minute `/health` jeder Dienst-URL ab, die das
Profil benutzt (Speaches, llama.cpp-STT, Klassifikations-LLM, Laya — aus dem
Profil, nichts fest im Code). Bleibt ein Dienst über eine Gnadenfrist hinaus
weg, geht eine Meldung an den Chat des Überwachers, und veröffentlicht ein
**lokaler Podman-Container** diesen Port, wird er gestoppt und neu gestartet
(begrenzt oft, mit Abstand zwischen den Versuchen); das Ergebnis steht in
derselben Meldung. Auch die Rückkehr wird gemeldet. In den stillen Stunden
heilt er, sammelt aber die Meldungen.

```yaml
    dienstwaechter:
      enabled: true
      ruhe_units: [laya-nachtraining.service]   # geplante Auszeit: kein Alarm, kein Heilen
      # gnadenfrist: 180   intervall: 60   heilen: true   max_heilversuche: 3
      # dienste: [{name: "Mein Dienst", url: "http://127.0.0.1:9000/health"}]
```

**Wer rootless Podman nutzt: nie aus einer systemd-Unit heraus einen
Container mit schlichtem `podman start` starten.** Die Port-Weiterleitung
(`rootlessport`) bleibt im cgroup des Aufrufers, und endet diese Unit, tötet
systemd sie mit — der Container läuft weiter, sein Port ist tot. Genau das ist
uns passiert. `voice_assistant/services/container.py` startet Container in
einem eigenen transienten Scope (`systemd-run --user --scope`); den benutzen.

### Session-Key

`openclaw_session` bestimmt, in welcher Session Voice-Anfragen landen. Damit Voice und Telegram-Chat denselben Kontext teilen, muss dieser Key mit dem Telegram-Session-Key übereinstimmen.

Den Key findest du im OpenClaw-Dashboard unter **Sessions** oder in:
```
~/.openclaw/agents/main/sessions/sessions.json
```

Typisches Format: `agent:main:telegram:group:-1003XXXXXXXXX`

Das Script setzt den HTTP-Header `x-openclaw-session-key`. Ohne ihn legt OpenClaw einen separaten `openresponses-user:`-Namespace an — Voice-Turns wären vom Chat-Verlauf getrennt.

### Voice-Anweisung (`instructions`)

Jeder Sprach-Turn bringt eine feste Regel für den Sprachkanal mit (`locale.openclaw_voice_instruction`, Default in `config.py`: gesprochener Stil, Zahlen ausgeschrieben, Zwischenmeldungen per `voice_speak_text`, `NO_FOLLOWUP`). Sie geht im Feld `instructions` der Anfrage mit, das das Gateway in den Systemprompt dieses einen Turns setzt. Im `input` steht nur, was zu dieser Aufnahme gehört: das Transkript mit `🎤 [Sprecher: …]`, die Stimmungsmessung und Hinweise zur Aufnahme, dazu eine Zeile Erinnerung (`locale.openclaw_voice_erinnerung`, „wird vorgelesen: Fließtext, ohne Listen“). Ohne sie wirkte die Regel im Systemprompt messbar schwächer: Der Agent schrieb nummerierte Listen, und die Sprachausgabe liest „1.“ als „ersten“ (`tools/voice_instruction_test.py`).

Bis 2026-10-24 hing die Regel am Transkript. Für OpenClaw ist das Text des Nutzers: Sie stand bei jeder Sprachnachricht im Sitzungsverlauf, landete im Gedächtnis-Index, und das Dreaming las sie als Gesprächsinhalt. Beispielnamen aus der Regel tauchten dann als „bleibende Wahrheiten“ im Traumtagebuch auf. Auch Turns in der geteilten Telegram-Session sehen die Voice-Regeln jetzt nicht mehr. Kennt dein Gateway `instructions` nicht, schaltet `openclaw_instructions: false` im Profil auf den alten Weg zurück.

Beispiele in dieser Regel allgemein halten, und den Ablauf eines einzelnen Werkzeugs in dessen eigene Beschreibung schreiben. OpenClaw lädt Werkzeugbeschreibungen allerdings erst bei Bedarf, in seiner Liste sieht der Agent nur den Namen. Bei den Voice-Werkzeugen reichte das nicht. Ohne Verweis in der Regel („zum Anlernen erst die Beschreibung von `voice_enroll_speaker` lesen“) holte der Agent die Beschreibung nie und ließ den Trainingssatz weg.

Ein unbekannter Sprecher darf eine Stimme unter einem **neuen** Namen anlernen (wer zum ersten Mal angelernt wird, ist immer unbekannt). Eine **bestehende** Referenz zu ersetzen verlangt einen erkannten Sprecher, und das prüft der Enroll-Server selbst an `current_speaker.json`. Sonst könnte sich ein Fremder als bestehendes Haushaltsmitglied anlernen und danach die Sprecher-Schranke passieren.

### Stille Antworten (`NO_REPLY`)

Entscheidet der Brain, dass eine Aufnahme nicht ihm galt, antwortet er exakt `NO_REPLY`, und der Assistent bleibt stumm: keine Sprache, kein Follow-up. Im Telegram-Kanal steht dann nur die Eingabe (sie wird sofort beim Senden an den Brain gespiegelt, nicht erst mit dem ersten Antwortsatz) und ein leiser Vermerk (`locale.no_reply_vermerk`). Achtung: Das Gateway behandelt `NO_REPLY` selbst als Stille-Zeichen und filtert es aus dem Endergebnis. Was beim Client ankommt, hängt dann vom Modell ab. Schon live gestreamter Text (z. B. bei Codex) kommt weiter als `NO_REPLY` an. Bei einem Modell, dessen Text das Gateway bis zum Ende zurückhält (OpenAI-kompatible Completions mit Reasoning), wird das Zeichen gefiltert, und das Gateway schickt stattdessen seinen Platzhalter `No response from OpenClaw.`. Der Assistent wertet diesen Platzhalter als ganze Antwort ebenfalls als Stille (`openclaw.GATEWAY_LEER_PLATZHALTER`). Fehler kommen weiterhin als `response.failed`. Ändert ein Gateway-Update den Wortlaut, spricht der Assistent den neuen Text, dann die Konstante anpassen. Manche Modelle übersetzen das Zeichen außerdem beim Schreiben, obwohl ihr eigenes Denken `NO_REPLY` sagt (GLM schrieb bei etwa jeder vierten stillen Antwort `KEINE_ANTWORT`). Das Gateway lässt diese Formen durch, deshalb erkennt der Assistent sie selbst (`openclaw._NO_REPLY_RE`); die Form der eigenen Sprache dort ergänzen.

### AGENTS.md (Voice-Direktiven)

Die OpenClaw-Workspace-Datei `~/.openclaw/workspace/AGENTS.md` prägt das Voice-Verhalten des Assistenten. Formuliere diese Vorgaben als **Ziele**, nicht als Verbote — beschreibe, was erreicht werden soll, damit das Modell im Kontext sinnvoll handeln kann. Eine minimale Voice-Sektion:

```markdown
## Voice (🎤)

Nachrichten mit 🎤 kommen über Spracherkennung herein, und deine Antwort wird **laut vorgelesen**. Das ist der Maßstab: rede so, wie ein Mensch im Gespräch reden würde.

- Antworte in der Sprache des Nutzers, in natürlich gesprochenen Sätzen.
- Die Länge richtet sich nach dem Inhalt — meist ein bis vier Sätze, bei komplexen Themen mehr; jeder Satz klar und vollständig.
- Es wird vorgelesen, also soll es gut klingen — lass weg, was man nicht hören kann (Markdown, Listen, Nummerierungen, Emojis).
- Transkriptionen haben kleine Fehler; interpretiere großzügig und handle, sobald der Sinn klar ist — beim Verstehen, nicht beim Schalten (siehe unten).
- Du hütest den Sprachkanal: dort wartet ein Mensch, für den jede Sekunde Stille lang ist. Vorgelesen wird nur deine Schlussantwort; Text, den du neben Tool-Aufrufen schreibst, kommt womöglich nie an. Zwischenmeldungen gehen deshalb über `voice_speak_text`: wird eine Aufgabe spürbar länger — vorab absehbar oder erst mitten in der Arbeit —, sag in einem kurzen Satz, was du tust, und arbeite im selben Zug weiter. Die Ansage kommt sofort. Wird es lang (viele Schritte, Untersuchen, Ausprobieren) und kannst du Sub-Agenten starten (`sessions_spawn`), gib die Arbeit ab, beende deinen Turn mit einer kurzen Antwort und sag das Ergebnis per `voice_speak_text` an, wenn es in diese Sitzung zurückkommt — dann wartet niemand mehr auf deine Antwort. Die Schlussantwort sagt dann nur noch, was neu ist: nichts wiederholen, was schon angesagt wurde, und kein „das Ergebnis sage ich dir gleich“, wenn du fertig bist — dann ist die Schlussantwort das Ergebnis. Das gilt fürs Antworten, nicht fürs Schalten: lieber eine kurze Rückfrage als ein geratenes Gerät.

### Auskunft und Steuerung sind nicht dasselbe Risiko

Großzügig zu interpretieren stammt aus dem Auskunfts-Betrieb, und dort ist es richtig: ein falsch verstandener Name stößt auf Widerstand — Kalender, Notizen und Dateien halten die richtigen Namen, ein Fehlgriff passt sichtbar nicht und kostet einen Satz. Beim Schalten fehlt dieser Widerstand vollständig. Nichts prüft nach, ob das geratene Gerät das gemeinte war, und der Fehler steht danach physisch im Raum. Das Substantiv, das beim Auskunftgeben großzügig überlesen wird, ist beim Schalten das Ziel.

Daraus folgt keine Rückfragepflicht — ein Assistent, der jede Schaltung bestätigen lässt, ist unbrauchbar. Es folgt eine andere Blickrichtung:

- Ein Gerätename, der sich nicht zuordnen lässt, ist ein Befund und gehört ausgesprochen — keine Lücke, die durch Schlussfolgern geschlossen wird, bis irgendein Ziel übrig bleibt.
- Unsicherheit verengt, sie weitet nie: „ich weiß nicht welches" wird niemals zu „dann eben alle". Den Wirkungsbereich auszudehnen richtet den größten Schaden genau dann an, wenn am wenigsten bekannt ist.
- Im Haus schalten auch andere — Menschen, andere Sprachassistenten, Automatisierungen. Und Geräte brauchen Zeit: ein Rollo, das auf dem Weg zu fünfzig Prozent gerade achtundsechzig meldet, arbeitet; es ist nicht fehlgeschlagen. Einen Befehl zu wiederholen, weil der Zielwert noch nicht dasteht, kämpft gegen das Gerät und gegen die Person im Raum.

### Sprechererkennung & Sicherheit

Jede 🎤-Nachricht ist mit `[Sprecher: …]` versehen. Darin steht eines von vier Dingen: der erkannte Name, `unbekannt` (Erkennung lief und ordnete niemandem zu), `Erkennung ausgefallen` (Erkennung lief gar nicht) oder `Erkennung nicht eingerichtet`. Ziel: folgenreiche oder schwer umkehrbare Aktionen sollen nur passieren, wenn klar ist, dass eine berechtigte Person sie will. Bei allem außer einem erkannten Namen sei frei hilfsbereit für Harmloses (Auskünfte, Status, einfache Abfragen); für alles mit Verlust- oder Schadenspotenzial hol vorher die Bestätigung eines bekannten Sprechers.

**Ein Ausfall ist weniger Erlaubnis, nicht mehr.** `Erkennung ausgefallen` heißt, es wurde nichts gemessen — das ist ein schwächerer Beleg als `unbekannt`, keine Formalie, über die man hinweggeht.

**Fortsetzung hat eine Grenze.** Eine Folge-Eingabe ohne festen Sprecher als Fortsetzung der eben erkannten Person zu behandeln, ist für Harmloses in Ordnung. Für folgenreiche Aktionen gilt es nicht: Rechner ausschalten, löschen, umkonfigurieren, flashen, im Namen anderer handeln. Dafür braucht es einen Sprecher, der *bei dieser Eingabe* feststeht — nicht einen, der vorhin feststand. Diese Unterscheidung ist nicht akademisch; ihr Fehlen hat den Vorfall vom 2026-09-18 erlaubt.

**Festhalten, wer etwas wollte, braucht einen festen Vornamen.** Werkzeuge, die speichern, wer etwas angefordert hat (z. B. eine Musik-Historie pro Person), bekommen pro Person immer denselben Vornamen aus der Familienliste in der Nutzer-Datei des Agenten, nie einen Chat-Benutzernamen oder Spitznamen. Quellen: der erkannte `[Sprecher: …]`; der Besitzer eines persönlichen Geräts (ein Handy-Satellit hängt einen Hinweis an, von welchem Handy die Eingabe kam); im Follow-up desselben Gesprächs der Sprecher von eben; im Chat der Absender, über die Familienliste zugeordnet. Sonst bleibt das Feld leer: Ein falscher Name verfälscht die Statistik einer Person dauerhaft, ein fehlender nicht. Fragt jemand nach „meinen“ Liedern und der Sprecher ist nicht bekannt, wird nachgefragt, wer gemeint ist, statt den ganzen Haushalt zu nehmen. Die Werkzeug-Beschreibung der Musik-Bridge kann nur sagen, *dass* ein Vorname gebraucht wird; *welcher*, ist Hauswissen, deshalb gehört die Zuordnung in die eigenen Anweisungen des Agenten.

Weist das Werkzeug ab, funktioniert die Regel. Dann von einer bekannten Stimme bestätigen lassen oder per Chat anweisen, statt einen Weg drumherum zu suchen.

Diese Prompt-Direktive ist Anleitung, keine Durchsetzung. Durchgesetzt wird es in dem Werkzeug, das die Aktion ausführt — über [`SPEAKER_STATE.md`](SPEAKER_STATE.md).

### Stimmungssignal (akustisch)

Manche 🎤-Nachrichten tragen eine Zeile mit `arousal` / `valence` / `dominance` (0–1, ~0.5 neutral), gemessen aus der Stimme — dem *Tonfall*, nicht dem Inhalt. Lass es dein Bild der Person und dein Vorgehen natürlich mitprägen, wie ein Mensch den Tonfall mitbekommt. Es ist grob; im Kontext deuten, nicht überinterpretieren, normalerweise nicht explizit benennen.

### Hinweis zur Aufnahme (Fehlauslösung)

Manche 🎤-Nachrichten tragen einen Block **[Hinweis zur Aufnahme …]**: das Wakewort fehlt in der Transkription, und der Sprecher ist nicht bekannt. Das ist ein Beleg, keine Anweisung zum Schweigen — meist war es eine Fehlauslösung (Fernseher, Radio, ein Gespräch im Raum), manchmal ein echter Ruf mit verhörtem Wakewort. Entscheide am Inhalt: Ist der Text erkennbar an dich gerichtet, antworte normal; sonst antworte ausschließlich mit `NO_REPLY` — dann bleibt der Kanal stumm.

Nach einer Antwort hört das Mikrofon noch einige Sekunden auf ein Follow-up. Lässt deine Antwort nichts offen (eine Bestätigung wie „Das Licht ist an“, „Die Musik läuft“, keine Frage, kein Angebot), beende sie mit dem Wort `NO_FOLLOWUP`: Der Assistent entfernt es vor dem Vorlesen und Spiegeln, und es öffnet sich kein Follow-up-Fenster. Das steht in der Sprach-Direktive, die jede Spracheingabe begleitet; ohne eine solche Regel stand das Fenster selbst nach „Das Lied gefällt mir“ offen. Sagt nach dem Beep niemand etwas, geht das Fenster nach 10 s zu statt erst am 30-s-Deckel. Der eigene Beep zählt dabei nicht als Antwort: Er landet im Mikrofon und sah für den VAD wie ein kurzes Wort aus, worauf das Fenster nach 2 s Stille zuging, bevor jemand antworten konnte. Ist eine Aufnahme beim Stille-Ende zu sprachearm für die STT, hört der Assistent deshalb weiter zu. Zwei weitere Fälle öffnen kein Fenster oder verwerfen es. Wartet noch eine Ansage aus `voice_speak_text` (du hast „das Ergebnis sage ich dir gleich“ gesagt und es während des Turns geschickt), kommt zuerst die Ansage, und es öffnet sich kein Follow-up: sonst hörte das Fenster in den Raum, während die Ansage wartete, und die STT machte aus fast-Stille einen Satz, den niemand gesagt hatte. Und eine Follow-up-Aufnahme, die zugleich leise ist (Spitze unter `_FOLLOWUP_LEISE_SPITZE`, 2500) und deren Stimme die Sprecher-Prüfung als `unbekannt` gemessen hat, wird verworfen statt an den Brain geschickt. Keine der beiden Bedingungen reicht allein: kurze echte Antworten („ja“, „Monitor ein“) gelten oft als unbekannt, sind aber laut. Gemessen über 83 Follow-ups: 7 leise unbekannte, alle Fernseher, Hintergrund oder STT-Halluzination; die leisesten echten Antworten waren alle erkannt. Die Spitze hängt an der Verstärkung, bei anderer Hardware neu messen; Handy-Satelliten sind ausgenommen. Ohne Sprecher-Prüfung (`ausgefallen`, `nicht_eingerichtet`) wird nichts verworfen.

### Stimme & Sprechtempo

Du kannst deine Stimme und dein Tempo frei wählen und wechseln (`voice_list_voices`, `voice_set_voice`, `voice_set_speed`); die Wahl gilt für alle. Nur wenn sich jemand ausdrücklich eine Stimme für sich allein wünscht („für mich“), gib seinen Namen als `for_speaker` mit.
```

Die ausgerollte `AGENTS.md` enthält die vollständige Fassung (inkl. Voice→Chat-Fortsetzung).

Ist der [Voice-Aktuator](#voice-aktuator-optional) aktiv, gehört ein weiterer Punkt dazu: saubere Schaltbefehle erledigt er selbst, sie erreichen den Brain nie. Ein schaltender Satz, der trotzdem dort ankommt, wurde von der abgesicherten Stelle **nicht** als Kommando erkannt oder sie war nicht verfügbar — ein Grund für mehr Vorsicht, nicht für mehr Ehrgeiz. Geschaltet wird deshalb über [dieselbe abgesicherte Stelle](#derselbe-weg-für-den-brain-mcp) und nicht über die rohe Hausautomations-API: später in der Kette zu stehen gibt dem Brain keinen mächtigeren Weg, sondern denselben.

Der Block **Hinweis zur Aufnahme** entsteht im Code, nicht im Modell: mit `anrede_hinweis: true` im Profil (Default aus) prüft `voice_assistant/anrede.py` im ersten Turn nach dem Wakewort, ob das Wakewort (oder ein Verhörer davon, aus dem Bundle-Namen abgeleitet) unter den ersten vier Wörtern steht. Fehlt es und ist der Sprecher nicht bekannt, wird `locale.anrede_hinweis` hinter das Transkript gehängt — in Follow-ups und nach „Ja?“ fehlt das Wakewort zu Recht, dort nie. Gemessen über 169 archivierte Aufnahmen: in keiner der 11 Fehlauslösungen durch Fernseher oder Gespräche im Raum stand eine Anrede, dagegen in 60 von 69 ausgeführten Schaltbefehlen. Bewusst kein Filter: ein Fehltrigger landet ohnehin beim Brain, und der urteilt am Inhalt besser als jede Regel.

## Sprechererkennung & Enrolment

Jede Aufnahme läuft parallel zur STT durch die Speaches-Diarization. Der dominante Sprecher wird im Wrapper-Prefix an OpenClaw mitgegeben:

```
🎤 [Sprecher: jochen] Wie wird das Wetter?
🎤 [Sprecher: unbekannt] Wie wird das Wetter?
```

**Schnellere Alternative: Sprecher-Verifikation** (`sprecher_verifikation: true`). Statt einer vollen Diarization je Turn (Segmentierung, Fingerabdruck, Clustering — live rund 2 s, und kurze Sätze brauchen oft einen zweiten Durchlauf) wird ein Stimm-Fingerabdruck der ganzen Aufnahme auf der CPU mit den angelernten Referenzen verglichen (~50 ms, dasselbe WeSpeaker-Modell). Als bekannt gilt nur, wer über `sprecher_schwelle` liegt **und** mindestens `sprecher_abstand` vor der zweitbesten Referenz. Das Anlernen über den Brain funktioniert unverändert; eine geänderte Referenz-Datei wirkt ohne Neustart. Die Standard-Schwelle (0,40) ist gegen blind per Ohr geprüfte Labels gewählt, sodass keine Aufnahme der falschen Person zugeordnet wurde — mit eigenen Stimmen per `tools/sprecher_verifikation_test.py` nachmessen, bevor man ihr traut; die Sprecher-Schranke hängt daran. Auf schwacher Hardware (ein Raspberry Pi 4 braucht rund 0,37 s je Sekunde Audio, länger als der Assistent auf den Sprecher wartet) kann ein anderer Rechner den Fingerabdruck rechnen: `sprecher_verifikation_url: http://<host>:8001` zeigt auf `voice-analysis` aus [openclaw-voice-stack](https://github.com/jochen/openclaw-voice-stack) (Endpunkt `/fingerabdruck`). Übertragen werden die Audio-Samples selbst, das Ergebnis ist bitgleich zur lokalen Rechnung; Referenzen und Urteil bleiben auf dem Assistenten, und fällt der Dienst aus, gilt der Sprecher als `ausgefallen`.

**Zwei Stufen für die Sprecher-Schranke** (`sprecher_schwelle_sicher`, Standard 0 = aus). Die Abstandsregel vergleicht nur mit *angelernten* Stimmen. Sie kann eine bekannte Person also nicht von einem nie angelernten Gast unterscheiden, der ein wenig ähnlich klingt. In einer offenen Werkstatt erreichte ein nicht angelerntes Mitglied 0,47 gegen eine Referenz, die anderen Referenzen lagen weit dahinter, und er wurde als diese Person erkannt; deren eigene Aufnahmen lagen dort bei 0,43 bis 0,90. Mit der zweiten Grenze bleibt `bekannt` (Anrede, Stimmwahl) bei `sprecher_schwelle`, aber `current_speaker.json` meldet `sicher: true` erst über der strengeren, und dieses Feld liest die Schranke (siehe `SPEAKER_STATE.md`). Grenzfälle (bekannt, aber nicht `sicher`, oder über der Schwelle und nur am Abstand gescheitert) werden mit allen Werten in `voice/sprecher_grenzfaelle/` aufgehoben, damit man sie per Ohr labeln und eine Grenze messen kann statt sie zu raten. Jede regelmäßige Person anzulernen bleibt für eine einzelne Person die wirksamste Abhilfe.

### Workspace-Layout

```
~/.openclaw/workspace/voice/
  last_recording.wav             aktuelle Aufnahme (wird pro Trigger überschrieben)
  current_speaker.json           wer zuletzt sprach — gelesen von schrankenden Werkzeugen
  speakers/
    jochen.wav                   aktive Referenz (geht an Speaches)
  originals/
    jochen-2026-05-09T22-15.wav  Backup mit Zeitstempel, bleibt erhalten
```

### Sprecher-Zustandsdatei — aus dem Etikett eine Schranke machen

Der erkannte Sprecher stand früher **nur** im Prompt. Damit ist er ein Hinweis
an ein Sprachmodell, keine Regel: ob eine folgenreiche Aktion bei
unerkanntem Sprecher unterbleibt, entschied allein Prosa. Am 2026-09-18 ist
das im Betrieb gescheitert — die Diarization war ausgefallen, jeder Turn las
sich deshalb als `unbekannt`, und der Assistent hat trotzdem Rechner
ausgeschaltet, mit der Begründung, die Anweisung komme ja von jemandem, der
kurz vorher erkannt worden war.

Deshalb schreibt der Assistent jetzt nach **jedem** Turn `voice/current_speaker.json`,
auch nach einem gescheiterten, und ein Werkzeug, das gleich etwas Folgenreiches
tut, liest sie und entscheidet selbst. Der vollständige Vertrag — die vier
Status, das Frischefenster, eine Mindest-Implementierung und eine
Abnahme-Prüfung — steht in [`SPEAKER_STATE.md`](SPEAKER_STATE.md). Und was es
nicht ist: bei Shell-Zugang als derselbe Benutzer ist das ein Schutz dagegen,
dass ein Modell sich in eine Aktion *hineinredet*, keine Sicherheitsgrenze.

### Enrolment-HTTP-Server

Der voice_assistant öffnet einen kleinen Loopback-HTTP-Server auf `127.0.0.1:18791`, über den externe Tools die Sprecher-Referenzen verwalten:

| Methode | Pfad                | Body / Effekt |
|---|---|---|
| `POST` | `/enroll`           | `{"name": "Jochen"}` — kopiert `last_recording.wav` nach `speakers/jochen.wav` + Backup |
| `GET`  | `/speakers`         | `{"speakers": ["jochen", "katrin"]}` |
| `DELETE` | `/speakers/<name>` | entfernt die Referenz |

Namen werden normalisiert (lower-case, alphanumerisch + `-_`).

### OpenClaw-Plugin (Voice-Tools)

Das Plugin in [`openclaw-plugin/`](openclaw-plugin/) registriert die Tools, die das LLM während eines Voice-Turns aufrufen kann:

| Tool | Zweck |
|---|---|
| `voice_speak_text(text)` | kurzen Text laut vorlesen (fire-and-forget) |
| `voice_enroll_speaker(name)` | letzte Aufnahme als Referenz dieses Sprechers speichern; jedes Anlernen, Erneuern und Löschen meldet der Assistent im Telegram-Kanal des Profils, mit dem dabei erkannten Sprecher, weil sich jeder einen freien Namen nehmen kann |
| `voice_list_speakers()` / `voice_remove_speaker(name)` | bekannte Sprecher verwalten |
| `voice_list_voices()` / `voice_set_voice(…)` / `voice_set_speed(…)` | TTS-Stimme / Tempo wechseln (für alle; nur auf ausdrücklichen Wunsch pro Person via `for_speaker`) |
| `voice_stimme_einreichen(datei, name)` / `voice_stimme_waehlen(stueck)` | neue Stimme aus einer Audiodatei im Chat: Stücke anhören, eins wählen, Abbruch-Test |
| `voice_stimme_kurz_anhoeren(name?)` / `voice_stimme_kurz_waehlen(satz, fassung)` | Fassungen erst von „Ja?“, dann „Okay.“ als Audiodatei, per Gehör wählen |
| `voice_analyze_last_output(…)` | die eigene zuletzt gesprochene Antwort erneut analysieren (Texttreue, Timing, Prosodie) |
| `voice_aussprache_setzen(wort, umschreibung)` / `_zeigen` / `_loeschen` | Aussprache eines Worts sofort korrigieren („Sauce spricht man *Sohße*"); siehe *Aussprache-Liste* |

Darf der Agent lange Aufgaben an Sub-Agenten abgeben (`sessions_spawn` nicht in seinem `tools.deny`), halte `voice_speak_text` von ihnen fern (`tools.subagents.tools.deny: ["voice_speak_text"]`): das Ergebnis kommt in die Sitzung des Agenten zurück, und sprechen soll nur er. `sessions_yield` bleibt für den Voice-Agenten gesperrt; es beendet den Turn, um auf das Kind zu warten, und der Voice-Client braucht stattdessen eine Antwort.

Installieren / registrieren:

```bash
openclaw plugins install --link ~/openclaw_voice_assist/openclaw-plugin/
openclaw gateway restart
openclaw plugins inspect voice-enrol --runtime --json   # status should be "loaded"
```

> **Wichtig:** Jedes Tool muss zusätzlich in `openclaw.plugin.json` unter `contracts.tools` eingetragen sein — OpenClaw (≥ 2026.6) lehnt Tools stillschweigend ab, die nur in `index.js` registriert sind. Nach einem Neustart prüfen, ob das Gateway-Log keine `must declare contracts.tools for: …`-Zeilen enthält.

Diese Tools rufen die Loopback-HTTP-Server des Assistenten auf (Enrolment `:18791`, Speak `:18792`) — der voice_assistant muss also laufen. Details: [`openclaw-plugin/README.md`](openclaw-plugin/README.md).

### Einschränkungen

- Speaches-Diarization braucht **mindestens 16 kHz mono mit 2–10 s echter Sprache** (Stille zählt nicht). Sehr kurze Follow-up-Antworten (≤ 2 s) werden oft als "unbekannt" klassifiziert.
- Ein ausgefallener Diarization-Dienst wird als `ausgefallen` gemeldet, nie als `unbekannt`. Genau diese Verschmelzung hat den Vorfall vom 2026-09-18 im Log unsichtbar gemacht: ein Ausfall sah exakt aus wie ein Fremder am Mikrofon.
- Aufnahmen länger als ~10 s würden den GPU-Speicher sprengen (Wespeaker resnet34 Buffer-Allokation), daher kürzt der Diarization-Client Eingabe + Referenzen vor dem Request auf 8 s. Die volle Originalaufnahme bleibt in `originals/` und `last_recording.wav` erhalten.
- Erst-Enrolment nutzt dieselbe Aufnahme, mit der der Nutzer den Befehl gesprochen hat (Variante 1). Qualität skaliert mit Aufnahmelänge und Geräuschpegel.

## Speaches-Integration

STT: `POST {speaches_base}/v1/audio/transcriptions` — Modell `guillaumekln/faster-whisper-medium`

TTS: `POST {speaches_base}/v1/audio/speech` — Modell `speaches-ai/piper-de_DE-thorsten-medium`

Diarization: `POST {speaches_base}/v1/audio/diarization` — Modelle `Wespeaker/wespeaker-voxceleb-resnet34-LM` + `fedirz/segmentation_community_1` (Speaches ≥ v0.9.0-rc.3)

60-Sekunden-Cooldown nach Verbindungsfehlern. Bei Ausfall greift automatisch der lokale Fallback:
- STT: `faster-whisper` (Modell `small`, läuft auf dem Pi)
- TTS: Piper (`~/.local/share/piper/de_DE-thorsten-low.onnx`)
- Diarization hat keinen lokalen Fallback — wird zu "Sprecher: unbekannt"

### Andere STT-Engines (optional)

Speaches bedient gut nur Whisper-Modelle. Zwei Profil-Optionen setzen eine andere Engine **davor**; jede fällt bei einem Fehler auf die nächste Stufe zurück, ein leeres Ergebnis heißt „keine Sprache“:

```yaml
stt_llamacpp_url: http://127.0.0.1:8094          # llama-server mit Audiomodell, z. B.
                                                 #   ggml-org/Qwen3-ASR-1.7B-GGUF:Q8_0
stt_llamacpp_kontext: true                       # Wakewort + Gerätenamen als Kontext mitschicken
stt_llamacpp_sprache: German                     # optional: Sprache fest vorgeben (Qwens Name dafür)
stt_onnx_model: istupakov/parakeet-tdt-0.6b-v3-onnx   # onnx-asr, im Prozess, CPU
```

Reihenfolge: llama.cpp → onnx-asr → Speaches → lokales faster-whisper. Mit aktivem Aktuator ist der Kontext das Wakewort plus der erste Name jedes Ziels aus `/capabilities`; das Modell schreibt Gerätenamen dann richtig, statt zu raten. Schreibt es den Kontext ab, statt zu transkribieren (selten, aber es kommt vor), wird dieselbe Aufnahme ohne Kontext erneut erkannt. Ohne `stt_llamacpp_sprache` bestimmt Qwen die Sprache je Aufnahme selbst und rät bei leisen oder undeutlichen Aufnahmen daneben — in unserem Archiv kamen 26 von 373 Aufnahmen als Englisch, Portugiesisch, Chinesisch, Polnisch, Niederländisch … heraus, zwei davon als Endlosschleife. Mit fester Sprache wurden fast alle zu lesbarem Deutsch; englische Wörter bleiben englisch („Stop. Nächstes Lied.“). Die Wartezeit auf llama.cpp wächst mit der Aufnahme (5 s + 1,5 × Länge, mindestens 15 s, höchstens 40 s): auf einer älteren Karte (Tesla M60) braucht Qwen etwa 0,85 s je Sekunde Audio, und mit fest 15 s fiel jede Aufnahme über etwa 17 s auf den schwächeren Rückfall. Keine der beiden Engines liefert `no_speech_prob`, der Halluzinations-Filter von Whisper greift also nicht; Fehltrigger gehen stattdessen mit einem Hinweis an den Brain (`anrede_hinweis`).

**Per Messung wählen, nicht nach Rangliste.** Auch ohne Referenz-Transkripte lässt sich ein STT-Modell an seiner *Wirkung* beurteilen: seine Transkripte durch den Aktuator schicken und mit gelabelten Absichten vergleichen (`tools/stt_vergleich.py --transkripte`, Kandidaten auf einer anderen GPU über `tools/stt_kandidaten.py`). Für die reine Textqualität braucht es ein paar Dutzend per Ohr geprüfte Sätze — blind, ohne Modellnamen, und nicht nur die, bei denen die Modelle sich uneinig sind (diese Auswahl ließ ein Modell zehnmal besser aussehen, als es war). Die Whisper-Basislinie über dasselbe Speaches laufen lassen wie im Betrieb: dasselbe Modell in einer anderen faster-whisper/ctranslate2-Fassung oder auf einer anderen GPU-Generation liefert anderen Wortlaut.

### Piper TTS (lokaler Fallback)

Wenn Speaches nicht erreichbar ist, fällt TTS auf Piper zurück, das auf dem Pi läuft — mit den Modellen aus `<Projekt>/models/piper/` (siehe Installationsschritt 6). Die vorgerenderte "Ja?"-Wakeword-Bestätigung verwendet ebenfalls Piper.

## LED-Status

WLED (mode: local) und ReSpeaker LED-Ring (mode: respeaker) sind exklusiv.

### ReSpeaker LED-Ring — 12 Phasen

| Phase | Zustand | Animation |
|---|---|---|
| 0 | BOOT | LEDs leuchten sequenziell auf: WiFi(1–3) → API(4–6) → Speaches(7–9) → Wakeword(10–12) |
| 1 | IDLE | Alle LEDs sehr gedimmt blau; ein leicht hellerer Punkt wandert extrem langsam (~36s/Umdrehung) |
| 2 | WAKEWORD | Alle 12 LEDs hell rot |
| 3 | RECORDING | Rote Basis + Richtungsanzeige Sprechrichtung (XVF3800 DOA, ESP-intern) |
| 4 | STT | Rotierender Punkt, blau, langsam (150ms/Schritt) |
| 5 | CONFIRMATION | Rotierender Punkt, blau, schneller (100ms/Schritt) |
| 6 | OPENCLAW_WAIT | Rotierender Punkt, rot-lila, schnell (50ms/Schritt) |
| 7 | ANSWER_GLOW | Alle LEDs grün, statisch |
| 8 | AUDIO_OUT | Alle LEDs grün, pulsierend |
| 9 | END | Alle aus — Pi wechselt nach 1s Pause auf IDLE |
| 10 | ERROR | 6 LEDs (halber Ring), rot, statisch |
| 11 | FOLLOWUP | Warm-gelb, sanft pulsierend — reserviert für zukünftige Rückfrage-Funktion |
| 12 | NEAR_MISS | Beam-LED orange hell, Rest sehr dunkel — Wakeword fast erkannt (600ms) |

### WLED-Streifen (mode: local)

| LED | Farbe | Zustand |
|---|---|---|
| 0 | Blau | Idle |
| 1 | Rot | Wakeword / Aufnahme |
| 2 | Orange | STT / Bestätigung |
| 4 | Lila | Warte auf OpenClaw |
| 5 | Grün | Liest Antwort vor |

## Mess-Werkzeuge — Parameter messen, nicht raten

Jeder Parameter, der das Verhalten spürbar ändert, hat ein Werkzeug, das seine
Wirkung an aufgezeichneten echten Daten nachweist. **Geändert wird ein
Parameter nur gegen sein Werkzeug**, und die gemessene Zahl steht im Docstring
des Werkzeugs — nicht im Chat, nicht im Kopf. Einige dieser Werkzeuge stehen
oben in ihrem Fachabschnitt (Aktuator, Wakeword, Endpointing); hier sind alle,
geordnet nach dem Zeitpunkt, ab dem man sie nutzen kann.

Vier Lehren haben diese Disziplin geprägt, alle schmerzhaft gelernt:

- Eine Messung, die nur in einem Scratchpad stand, war einen Tag später weder
  reproduzierbar noch gültig. Zahlen, die nicht beim Werkzeug committet sind,
  sind morgen wertlos.
- Ein Werkzeug druckte sein Fazit als festen Text statt es zu rechnen — es
  behauptete vier Tage lang einen Effekt, den seine eigenen Zahlen widerlegten.
  Ein Werkzeug muss sein Urteil aus den aktuellen Daten *berechnen*, nicht
  behaupten.
- **Ein Werkzeug muss merken, wenn es nichts gemessen hat.** Eines davon erklärte
  einen Lauf für ungültig, sobald der Mikrofon-Pegel unter einer *geratenen*
  Schwelle lag. Gemessen lag genau das Signal, das es erkennen sollte, auf Höhe
  dieser geratenen Schwelle — das Werkzeug verwarf also gültige Läufe und hätte
  einen echten Befund verdeckt. Wenn ein Werkzeug ein Gültigkeitskriterium hat,
  muss dieses aus etwas Beobachtbarem folgen (hat die Wiedergabe überhaupt
  stattgefunden? wie hoch ist der Grundpegel dieses Raums?), nicht aus einer
  Zahl, die plausibel schien.
- **Wo etwas Generatives im Spiel ist, ist ein Lauf eine Stichprobe von eins.**
  Unser TTS rendert denselben Satz jedes Mal anders (drei Renderings eines
  Satzes: 137294 / 130638 / 133710 Bytes). Ein Selbst-Trigger trat deshalb in
  verschiedenen Läufen an verschiedenen Sätzen auf, und ein einzelner Durchlauf
  über acht Sätze fand beim ersten Versuch nichts. Wiederholungen sind dort der
  Normalfall, nicht die Feinarbeit.

Die meisten dieser Werkzeuge brauchen **einige Tage Betrieb**, bevor sie etwas
liefern, weil sie auf dem Trigger-Archiv und `wake_events.log` aufsetzen. Am
Tag eins wirken sie kaputt — sind sie nicht, es fehlt einfach das Material.

Die Rohdaten liegen unter `~/.openclaw/workspace/`: `wake_events.log` (eine
Zeile je Wake-Entscheidung), `endpoint.log` (eine je Aufnahme),
`actuator_turns.log` (eine je Schalt-Turn, den der Aktuator selbst erledigt
hat) und `voice/triggers/` (die archivierten Wake-/Aufnahme-/Near-Miss-WAVs).

**Am Tag eins — braucht nur ein Mikrofon:**

- `wakeword_studio record` — geführte echte Aufnahmen des Wakeworts in
  verschiedenen Stilen (Distanz, Tempo, Lautstärke, Winkel). Scoret zudem
  jeden Take gegen das Modell. Die Grundlage für alles Weitere.
  ```bash
  ow-venv/bin/python -m wakeword_studio record --speaker <name>
  ```
- `wake_rms_replay --nur-studio` — schlägt eine Pegel-Gate-Schwelle allein
  aus diesen Takes vor, kein Alltagsarchiv nötig (siehe Pegel-Gate-Abschnitt).
  ```bash
  ow-venv/bin/python -m tools.wake_rms_replay --nur-studio
  ```
- `bargein_echo_test` — misst, ob die **eigene Stimme** des Assistenten den
  Abbruch-Detektor auslöst (siehe Barge-in-Abschnitt oben). `digital` braucht
  keine Hardware und liefert die untere Schranke; `akustisch` spielt über den
  echten Lautsprecher, während das echte Mikrofon mithört — das ist die Zahl,
  die darüber entscheidet, ob `while_speaking: true` tragfähig ist.
  ```bash
  ow-venv/bin/python -m tools.bargein_echo_test digital
  ow-venv/bin/python -m tools.bargein_echo_test akustisch
  ```

**Nach einigen Tagen Betrieb (sobald das Archiv existiert):**

- `wake_triage` — sortiert archivierte Wake-/Near-Miss-Clips in ECHTER RUF /
  RAUSCHEN / UNKLAR, zuerst aus Selbst-Labels (Handlungen), dann per STT. Listet
  die UNKLAR-Fälle zum Anhören. Braucht Trigger-Archiv + `wake_events.log` + STT.
  ```bash
  ow-venv/bin/python -m tools.wake_triage --seit 3 --auch-trigger
  ```
  Mit `--auch-trigger` schlüsselt es die Trigger zusätzlich **nach Gate-Pfad**
  auf (1 Frame / 2 Frames / 3+ Frames) und hält sie gegen diese Labels; dazu,
  was ein Abschalten des 1-Frame-Pfads an belegten echten Rufen gekostet hätte.
  Diese Tabelle ist der einzige ehrliche Weg, die Kurz-Streak-Schwellen zu
  beurteilen: Offline-Scorer probieren mehrere Frame-Phasen und finden immer den
  besten Streak, sie können das also überhaupt nicht sehen. Bei uns zeigte sie
  einen Pfad, der früher 12 echte Rufe einbrachte und nach einem Nachtraining
  keinen einzigen mehr, während er weiter vier Fehltrigger durchließ.
- `endpoint_replay` — spielt die Endpointing-Logik über die archivierten
  Aufnahmen und zeigt, wo eine andere Nachlauf-/Deckel-Einstellung eine
  Aufnahme beendet hätte — per STT belegt, ob gesprochenes Material verloren
  ging. Braucht Trigger-Archiv + `wake_events.log` + STT.
  ```bash
  ow-venv/bin/python -m tools.endpoint_replay --stt
  ow-venv/bin/python -m tools.endpoint_replay --dialog --silero   # Silero-Einspruch (vad_silero)
  ```
- `wake_rms_replay` (voll) — misst das Pegel-Gate gegen das Archiv: echte Rufe
  verloren (der Preis) gegen Fehltrigger geblockt (der Gewinn), mit
  Schwellen-Sweep und Fisher-exaktem Test. Braucht Archiv + gelabelte Clips.
  ```bash
  ow-venv/bin/python -m tools.wake_rms_replay
  ```
- `wake_corpus` — hebt gelabelte Clips aus dem selbstlöschenden Archiv in einen
  Dauer-Korpus, meldet **Erosion** (Labels, deren Audio schon weg ist), und
  scored das laufende Bundle gegen diesen Korpus — die Vorher-Zahl, die ein
  Nachtraining schlagen muss. `--split` nimmt das Manifest des Trainingspakets
  und trennt FRISCH (Clips, die das Modell nie gesehen hat) von TRAIN
  (Selbstmessung); ohne das ist die Zahl eine Mischung aus beidem und behauptet
  mehr, als sie zeigt. Braucht gelabelte Clips.
  ```bash
  ow-venv/bin/python -m tools.wake_corpus bilanz
  ow-venv/bin/python -m tools.wake_corpus sichern
  ow-venv/bin/python -m tools.wake_corpus messen
  ow-venv/bin/python -m tools.wake_corpus messen --split /pfad/paket_manifest.json
  ```
  Im Docstring des Werkzeugs steht auch das Rezept, zwei Modelle auf denselben
  Clips gegeneinander zu messen (der Vorgänger kommt aus der Git-Historie) — und
  die Warnung, dass dieses Werkzeug die Kurz-Streak-Pfade **grundsätzlich nicht**
  bewerten kann: sein Scorer probiert mehrere Frame-Phasen und findet immer den
  besten Streak, ein 1-Frame-Trigger entsteht offline also praktisch nie,
  während live die Phase festliegt.
- `actuator_watch` — liest `actuator_turns.log` und erkennt Diskrepanzen
  (Intent vs. ausgeführt, Statusprobleme). Braucht `actuator_turns.log`.
  ```bash
  ow-venv/bin/python -m tools.actuator_watch --seit 3
  ```
- `gruppenbeleg_replay` — spielt die Gruppen-Ziel-Regel (Regel A) über die
  echten Schalt-Turns. Braucht `actuator_turns.log`.
  ```bash
  ow-venv/bin/python -m tools.gruppenbeleg_replay
  ```
- `actuator_grammar_test` — das Test-Set für den Klassifikator-Prompt; nach
  jeder Capability-Änderung neu messen. Braucht den capabilities-Endpunkt.
  ```bash
  ow-venv/bin/python -m tools.actuator_grammar_test
  ```
- `actuator_tor_test` — misst nur die Torfrage gegen ein gelabeltes Set
  echter Sätze (JSONL, `schalten: true/false/null` = Absicht des Sprechers),
  inklusive Kalibrier-Tabelle für P(ja). Das Set baut man aus den eigenen
  Logs; es liegt unter `testsets/` (gitignored — es enthält den Alltag des
  Haushalts). Format im Docstring des Werkzeugs.
  ```bash
  ow-venv/bin/python -m tools.actuator_tor_test
  ```
- `aktuator_vergleich` — legt beide Klassifikator-Ketten (LLM und Laya)
  nebeneinander: auf dem gelabelten Set (richtig /
  verpasst / FALSCH je Kette) oder auf dem Schatten-Log (Übereinstimmung,
  Abweichungen zum Beurteilen).
  ```bash
  ow-venv/bin/python -m tools.aktuator_vergleich --schatten
  ```

**Mit etwas Handarbeit:**

- `review_audio` — exportiert Clips (Wake + Folgeaufnahme verkettet) zum
  Anhören und liest die Sortierung als harte Ohr-Labels zurück
  (`wake_review.jsonl`). Ein Ohr-Urteil sticht jede automatische Einstufung.
  Braucht Trigger-Archiv + `wake_events.log`.
  ```bash
  ow-venv/bin/python -m tools.review_audio export
  ow-venv/bin/python -m tools.review_audio import
  ```
- `verifier_probe` — kreuzt das Wakewort-Modell auf beiden Achsen (Recall und
  Precision) gegen Archiv plus Studio-Takes ab. Braucht Archiv + Studio-Takes.
  ```bash
  ow-venv/bin/python -m tools.verifier_probe
  ```

## Lizenz

MIT — siehe [LICENSE](LICENSE).

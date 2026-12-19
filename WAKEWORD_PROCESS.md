# Wakewort: Messtagebuch

Was am gaston-Wakewort dieser Installation gemessen, versucht und entschieden
wurde, Runde für Runde, mit allen Zahlen. **Wie man nachtrainiert** (Ablauf,
Befehle, Fallen) steht in `WAKEWORD_TRAINING.de.md` (englisch `WAKEWORD_TRAINING.md`); diese Datei ist der Beleg
dazu und wächst nach unten.

## Stand (2026-12-07)

- **Runde 8: Ensemble aller vier Läufe live seit 2026-12-07** (Jochen); Auswertung 2026-12-19: 2 Fehltrigger nach Ohr in 11,8 Tagen (l2: 1 in 25), Abbruchregel (≥ 3 in 7 Tagen) nicht erreicht, halb so viele verlorene Rufe — bleibt. Abschnitt „Live-Versuch Ensemble“, Ergebnis. Kein Rezept hielt die Schranke: alle Kandidaten
  gewinnen Recall, verfehlen aber FP/h (bis 0,75 statt ≤ 0,5). Nur das
  Ensemble aller vier Läufe hält jede Zeile (nicht vorab als Regel
  formuliert). Abschnitt
  „Ergebnis Runde 8“.

## Stand (2026-12-06)

- **Bilanz 13.11.–06.12.:** 1 Fehltrigger in 121 Triggern (Ohr/Transkript),
  Schranke verwarf 38, alle zu Recht. Engpass ist jetzt der Recall (~28 Rufe
  wiederholt). Pegel-Gate 400 → 200. voll4 gegen l2 auf frischen Clips: kein
  Recall-Gewinn, nur weniger Auslöser auf Nicht-Rufen → nicht live.
  Abschnitt „Bilanz 13.11.–06.12. und voll4 gegen l2“.

## Stand (2026-11-13)

- **Live: R7 voll l2 (seit 2026-10-31 18:08), Woche ausgewertet, bleibt.**
  Nach Ohr 1,9 Fehltrigger/Tag gegen 2,6 bei v5, echte Rufe gleich
  (Abschnitt „Live-Versuch R7 voll l2“, Ergebnis). Nächster Modellschritt:
  voll4-Ensemble (die Schranke ist jetzt bestätigt).
- **Seit 2026-11-08 Schranke nach dem Trigger: das Anfangs-Maß verwirft**
  (`wake_pruefung.schranke`, Grenze −6,5). In der l2-Woche lagen echte Rufe
  alle ≥ −5,05, Ohr-Fehlauslöser alle ≤ −8,2. Verworfenes steht als
  Near-Miss `failed_on: "anfang"` in wake_events.log. **Live bestätigt
  (2026-11-13):** 5 Tage, 40 Trigger, 0 Fehltrigger nach Ohr; von 5
  Verworfenen war 1 ein echter Ruf (wiederholt). Abschnitt
  „Schranke Anfangs-Maß“, Bilanz.
- **Streuung je Lauf** bleibt das Hauptproblem jeder Schranke (gleiche Daten,
  acht Läufe: FP/h 0,19 bis 1,22). Ensemble (Score-Mittel aller Läufe eines
  Rezepts) gemessen: voll4 besteht die R7-Schranke, die Live-Engine kann es
  seit 2026-10-31 (`model:` als Liste). Abschnitt „Ensemble: Score-Mittel …“.
- Trainiert wird seit 2026-10-31 mit `wakeword_studio/train_runde.py`
  (Rezepte parallel, eine Training je GPU).

Ab „Stand 2026-08-22 (historisch)“ weiter unten beginnt das Tagebuch; ältere
Abschnitte geben den damaligen Wissensstand wieder und werden nicht
nachträglich geglättet, sondern durch spätere ergänzt.

## Ziel

Der Schwellen-Weg ist ausgereizt — FPs und echte Rufe überlappen im Peak-Bereich
(FPs bis 0.99, echte Rufe ab 0.80). Peak allein trennt sie nicht. Der nächste
Schritt ist Nachtrainieren mit einem gelabelten Datensatz aus dem Alltag.

## Wie die Logdaten entstehen

1. Jemand spricht im Raum. Das Wakeword-Modell scoret jeden Frame.
2. Feuert das Gate (`min_peak_single 0.75`): das **Wake-Clip** (`*_wake.wav`)
   wird gespeichert — die Audio die den Peak ausgelöst hat. Evtl. „Gaston",
   evtl. etwas ganz anderes.
3. Gleichzeitig startet die **Folgeaufnahme** (`*_rec.wav`) — was NACH dem
   Trigger gesagt wurde.
4. `wake_events.log` schreibt peak, hits, failed_on, audio-Dateiname.

## Trigger klassifizieren

Das Wake-Clip ist NICHT zuverlässig. Die STT verhört „Gaston" regelmäßig als
„Gestalt.", „Gastow.", „Gasthof.", „Kastoff.", „Gestern?", „Das ist toll",
„Das war's". Bekannt — siehe `tools/wake_triage.py`.

Der zuverlässige Indikator ist die Folgeaufnahme (`*_rec.wav`):

| Folgeaufnahme | Klassifikation |
|---|---|
| Klares Kommando („Schalt das Küchenlicht ein") | **ECHTER RUF** — Jochen hat „Gaston" gesagt, dann sein Kommando |
| „Stopp Stopp!" | wahrscheinlich **FEHLTRIGGER** — per Ohr nachgeprüft (2026-10-31) aber nur 16 von 29; in 8 war ein klares Gaston. Seither kein Selbst-Label mehr |
| Nichts | wahrscheinlich **FEHLTRIGGER** |
| Wirres | wahrscheinlich **FEHLTRIGGER** |

**Ausnahme:** „Stopp" kann auch in einer Selbstkorrektur stehen
(„Schalt das Arbeitsplattentischlicht an. Arbeitsplatten? Nein. Warte. Stopp.")
— das ist ein **ECHTER RUF**. Die Heuristik muss den Kontext prüfen, nicht
bloß das Wort „Stopp".

## Zwei Zwecke der Sammlung

1. **Echte Rufe** (Positiv-Set): Aussprache-Referenz + Validierungs-Set fürs
   Training. Spec: Recall ≥ 0.9. Ursprünglich nur synthetisch trainiert; seit
   Runde 3 (2026-09-16) gehen echte Rufe ×10 neben die synthetischen ins
   Training, die Val-Tage bleiben getrennt.
2. **Fehltrigger** (Negativ-Set / harte Negativbeispiele): GEGENCHECK des
   trainierten Modells. Spec: < 1 FP/Stunde. Mindestens so wichtig wie die
   echten Rufe — das Modell muss gegen sie getestet werden vor Deploy.

## Werkzeuge

- `wake_triage.py` — sortiert in ECHTER RUF / RAUSCHEN / UNKLAR, aus **zwei
  Quellen in dieser Rangfolge**:
  1. **Selbst-Labels** aus Handlungen, die nur bei einem echten Ruf bzw. nur
     bei einem Fehltrigger vorkommen (siehe Abschnitt unten). Kein Mensch,
     keine STT, kein Schwellwert.
  2. **STT-Einstufung** für alles, was Regel 1 nicht erreicht — schwächer, das
     Wort „Gaston" wird regelmäßig verhört.
  Zeigt zusätzlich den Sprechfluss ([Ein-Satz]/[Pause], aus der
  protokollierten ack-Entscheidung) und Wiederkehrer. Dedupliziert via
  `wake_triage.jsonl`.
- `wakeword_studio record` — geführte echte Aufnahmen (eigenes Package).
- `review_audio.py` — Clips zum Anhören exportieren und die Sortierung als
  **harte Ohr-Labels** zurücklesen (`wake_review.jsonl`). Ein Ohr-Urteil
  sticht jede Regel und jede STT — es ist die stärkste Label-Quelle.
  **Vor dem Anhören das Mikro stumm schalten**, sonst lösen die
  abgespielten Clips selbst Trigger aus und landen als neue Fehltrigger im
  Archiv (Jochen, 2026-10-19): `curl -X POST 127.0.0.1:18792/mikro -d
  '{"stumm": true, "minuten": 30, "ansage": false}'`, danach
  `{"stumm": false}` (oder „Gaston, stell dich taub“; siehe `mikro:` in
  CLAUDE.md).
- `wake_rms_replay.py` — Pegel-Gate gegen das Archiv messen (siehe unten).
- Trigger-Archiv: `~/.openclaw/workspace/voice/triggers/`
- Labels (stärkste Quelle zuerst): `~/.openclaw/workspace/wake_review.jsonl`
  (Ohr) > Selbst-Labels (`wake_triage.py`) > `wake_triage.jsonl` (STT).

## Pegel-Gate (`wake_rms_min`)

Neben dem Score-Gate gibt es ein **Pegel-Gate**: der RMS des lautesten
300-ms-Fensters im `wake_ring` muss eine Schwelle erreichen, sonst feuert der
Trigger nicht — selbst wenn der Score das hergibt. Es blockt leise
Fehltrigger (Fernseher, Tastatur, ferne Gespräche), die am Score-Gate
vorbeikommen, weil das Modell auf das jeweilige Geräusch hoch scoret.

- Per Profil-Parameter `wake_rms_min` (Default `0.0` = **aus**). Ohne den
  Eintrag verhält sich ein Profil exakt wie bisher. Bewusst ein eigener
  Parameter, nicht `vad_voice_rms_min` wiederverwendet — der ist schon fürs
  VAD/Endpointing in Gebrauch.
- Die Schwelle gehört ins **Profil**, nicht ins Bundle (`manifest.yaml`): sie
  hängt an Mikrofon und Gain, nicht am Wakewort.
- Unterschreitet der Pegel die Schwelle, wird der Streak **nicht** getriggert,
  sondern als Near-Miss archiviert und geloggt mit `failed_on: "min_rms"` und
  dem gemessenen `rms`-Wert. Sonst verschwände genau das, was man beobachten
  müsste — und ein zu hoch gesetzter Wert wäre unsichtbar.
- **Änderungen an dieser Schwelle nur gegen `tools/wake_rms_replay.py`.** Das
  Replay spielt die Pegelregel über das Archiv und zeigt, was sie geändert
  hätte — analog zu `endpoint_replay.py` und `actuator_grammar_test.py`. Die
  Rechnung (lautestes 300-ms-Fenster) ist in Replay und Live identisch, beide
  importieren `loudest_window_rms` aus `voice_assistant/wake_rms.py`.
- Bekannte Schwäche: **absolute RMS-Werte sind gain-abhängig** (ReSpeaker
  verstärkt ×4). Ändert sich Hardware oder Gain, verschiebt sich die ganze
  Skala und die Schwelle stimmt nicht mehr. Woran man das merkt: steigt der
  Anteil geblockter echter Rufe im Near-Miss-Log (`failed_on: min_rms`), ist
  die Schwelle zu hoch für die aktuelle Verstärkung. Messreihe und
  Begründung für den aktuellen Wert (seit 2026-08-22: **400**, vorher 300):
  Docstring von `tools/wake_rms_replay.py`.
- **Die gelabelten Clips gehören gesichert, bevor das Archiv sie löscht.**
  `TRIGGER_AUDIO_DIR` räumt beim Service-Start alles älter als 30 Tage ab, die
  Labels dazu leben unbegrenzt weiter — am 2026-08-22 kostete das 6 Ohr-Urteile
  (siehe „Was am 2026-08-22 verloren ging"). `tools/wake_corpus.py sichern`
  hebt gelabelte Clips heraus, `bilanz` meldet Erosion.

## Was sich von selbst labelt

Der Nutzer labelt beim Benutzen mit, ohne es zu merken. Die Regeln, gemessen
am Bestand vom 2026-07-25..28 (Änderungen in der Tabelle vermerkt):

| Beobachtung | Label | warum es trägt |
|---|---|---|
| Near-Miss, dem binnen 15 s ein Trigger folgt | echter Ruf, **verloren** | der Nutzer hat sich wiederholt, weil der erste Ruf nicht ankam |
| Trigger, aus dem ein ausgeführtes Schaltkommando wurde | echter Ruf | ein Fehltrigger erzeugt praktisch nie ein gültiges Intent |
| ~~Trigger, den der Nutzer mit einem Stopp-Wort abbrach~~ | ~~Fehltrigger~~ | **abgeschafft 2026-10-31**: per Ohr nur 16 von 29 richtig, und beim Barge-in landete das Label auf dem Clip mit dem echten „Stopp, Gaston“ |
| Barge-in-Clip mit erkanntem Stopp-Wort (seit 2026-10-31) | echter Ruf | darin steht das „Stopp, Gaston“, das den Abbruch auslöste |

Die erste Regel ist die wertvollste: sie labelt genau das, was das Gate
**verpasst** hat, statt zu bestätigen, was es ohnehin durchlässt. Von 19 so
gefundenen Fällen hatte die STT-Einstufung 10 als UNKLAR liegen gelassen und
2 als RAUSCHEN falsch einsortiert.

Bewusst **kein** Label: „keine Sprache" oder leeres Transkript nach einem
Trigger. Das sieht nach Fehltrigger aus, deckt aber auch den Fall ab, dass der
Ruf echt war und der Nutzer dann unterbrochen wurde.

**Die Grenze, die bleibt:** ein verlorener Ruf, den der Nutzer *nicht*
wiederholt hat, taucht nirgends auf. Der Prozess misst nicht den wahren
Recall, sondern nur den beobachtbaren Teil — und schätzt ihn systematisch zu
gut. Für die Recall-Zahl der Spec zählt weiterhin nur das Validierungs-Set aus
`wakeword_studio record`.

## Ein-Satz gegen Pause

Seit dem Pre-Roll (2026-07-28) hält der Assistent je Trigger fest, ob
durchgesprochen wurde. Aus dem Audio ist das **nicht** rekonstruierbar — der
Wake-Clip endet, bevor das nächste Wort beginnt; die naheliegende
Tail-RMS-Heuristik traf gegen die echte Entscheidung nur 6 von 9 Fällen.

Das ist die Datenbasis für eine offene Frage: „Gaston" im Satzfluss wird
schneller und unbetont gesprochen, das Modell kennt nur die isolierte Form
(30 000 synthetische Einzelwort-Samples). Bestätigt sich das, gehören
Ein-Satz-Aufnahmen ins Nachtraining, nicht nur isolierte Takes.

**Es geht dabei ausschließlich um die Aussprache, nicht um eine Störung durch
das Folgewort.** openwakeword ist kausal — was nach „Gaston" gesagt wird, kann
den Score am Wakewort nicht mehr drücken; gemessen sind die Scores bis zum
Gipfel bitidentisch, ob Sprache oder Stille folgt. Wer eine Erklärung dafür
sucht, dass Ein-Satz-Rufe schlechter ankommen, muss sie in der Aussprache
suchen, nicht im Signalweg.

**Die Frage ist offen — und diese Tabelle kann sie nicht schließen.**
Gemessen am 2026-08-02 über alle 46 protokollierten ack-Entscheidungen:
durchgesprochen 13/35 kurze Streaks (37 %), mit Pause 7/11 (64 %),
Peak-Median beide 0.94, Fisher exakt p = 0.17. Kein Unterschied
nachgewiesen — und die Richtung zeigt, wenn überhaupt, gegen die Hypothese.

Zwei Gründe, warum das trotzdem kein Freispruch ist:

1. **Survivorship-Bias, prinzipiell.** Die Tabelle zählt nur TRIGGER, denn
   nur dort steht der Sprechfluss fest (ein Near-Miss erzeugt kein `ack`).
   Verliert Durchsprechen Rufe, fehlen genau diese Rufe im Nenner. Die
   Messung sieht die Überlebenden und schätzt Durchsprechen darum zu gut.
2. n = 11 in der Pause-Gruppe trägt keine Aussage in beide Richtungen.

**Die frühere Zahl „25 % gegen 3 % (n=12 bzw. 35)" ist ungültig** und war es
schon, als sie notiert wurde. Am 2026-07-28 existierten erst 5 `ack`-Zeilen —
aus denen konnte n=12/35 nicht stammen. Sie kam aus der Tail-RMS-Heuristik,
die im Absatz darüber mit 6 von 9 Treffern als untauglich verworfen wird;
ihre Gruppengrößen sind gegenüber den echten Labels gerade vertauscht (sie
las lauten Ausklang als Pause statt als Weitersprechen). Eine Zahl aus einem
im selben Dokument verworfenen Verfahren hat vier Tage lang als
Entscheidungsgrundlage gedient — deshalb steht sie hier als Warnung statt
gelöscht zu werden.

### Nachtrag 2026-10-01: zum ersten Mal verpasste Rufe im Nenner — VORLÄUFIG

Der Rückspul-Puffer (`rewind:`, Marker-Taster) liefert, was der Tabelle oben
fehlte: Rufe, die **nicht** ausgelöst haben, samt Audio. Jochens Eindruck dazu:
je flüssiger „Gaston" in den Satz übergeht, desto eher wird er verpasst.

Gemessen (Skripte im Session-Scratchpad, noch nicht im Repo; Pause = längste
stille Strecke im Pegel zwischen „Gaston" und dem nächsten Wort, Wortgrenzen
aus Whisper-Wortzeitstempeln), alles seit v3 (2026-09-16):

| | n | Pause median | Pause ≥ 100 ms |
|---|---|---|---|
| Treffer (`*_rec.wav`) | 54 | 95 ms | 27 |
| verpasst (Marker-Clips, Live-Score < 0,35) | 12 | **0 ms** | 1 |

Unter 50 ms Pause: 24 Treffer, 11 verpasst. Ab 50 ms: 30 Treffer, 1 verpasst.

Gegenprobe zur Kausalität (bestätigt den Absatz oben, nichts Neues): bei 27
Treffern die Pause herausgeschnitten → 25/27 lösen weiter aus, Score-Median
0,97 → 0,97; bei 14 verpassten 300 ms Stille nach „Gaston" eingefügt → 2/14
vorher, 2/14 nachher. **Was folgt, ist egal — falls es am Fluss liegt, dann an
der Aussprache des Worts selbst.** Die Wortdauer trennt nicht deutlich
(Median 760 ms Treffer, 680 ms verpasst), der Pegel auch nicht (verpasst eher
lauter).

**Warum das noch kein Befund ist:** Die 12 verpassten Rufe stammen aus drei
Episoden, 8 davon aus denselben 90 Sekunden (29.09. 14:16) — ein Sprecher, ein
Platz, eine Situation. Die Treffer kommen aus zwei Wochen und von allen. Die
Pause ist aus Whisper-Grenzen und Pegel abgeleitet, nicht gehört. Nach Jochens
Vorgabe: gemeinsam anhören, dann bewerten.

**Was es sauber klären würde:** dieselbe Person, derselbe Platz, je 10 Takes
„Gaston, schalte …" flüssig und mit Pause (`wakeword_studio record`, Scores
werden sofort mitgeschrieben). Und unabhängig vom Ausgang: die verpassten
Marker-Rufe sind genau die Positiv-Beispiele, die dem Modell fehlen — echte,
im Satz gesprochene „Gaston" — und gehören in die nächste Trainingsrunde
(dort aber erst auf die letzten ~1,8 s schneiden, siehe Runde 3).


## Pegel als zweite Dimension (2026-08-02)

„An den Schwellen ist nichts mehr zu holen" galt immer für den **Score**. Der
**Pegel** ist davon unabhängig — und er trennt.

Anlass war das Anhören der Fehltrigger: sie waren durchweg leise, die echten
Rufe darunter hörbar lauter. Gemessen (RMS des lautesten 300-ms-Fensters):

| Schwelle | echte Rufe verloren | Fehltrigger geblockt | Fisher |
|---|---|---|---|
| 300 | **0 / 77** | 10 / 24 | p = 1,0e-07 |
| 400 | **0 / 77** | 16 / 24 | p = 4,6e-13 |
| 450 | 5 / 77 | 18 / 24 | — |

Die 77 sind 57 belegte Rufe aus dem Archiv plus die 20 geführten Studio-Takes.
Letztere sind der eigentliche Beleg, weil dort absichtlich schwierige Fälle
drin sind: „leise" (427), „abgewandt" (675), „fern" (1129) — keiner fällt unter
400. Der leiseste echte Ruf überhaupt liegt bei 402.

**Gewählt war 300, nicht 400.** Bei 400 stünde die Schwelle zwei Zähler über
dem leisesten je beobachteten Ruf; das ist an die Stichprobe angepasst und der
nächste leise Ruf fällt durch. Der Sweep im Werkzeug zeigt den Kipppunkt: bei
450 kostet es die ersten fünf Rufe.

### Nachtrag 2026-08-22: erhöht auf 400

Die Familie meldete auffällig viele Fehltrigger. Der Befund aus
`wake_events.log`: am 21.08. drei Trigger, alle falsch, dazu zwei weitere in
der Nacht — und seit dem 19.08. abends **kein einziger echter Ruf** mehr
darunter. An Code oder Config lag es nicht, der Prozess lief da seit 19 Tagen
unverändert; die Umgebung war lauter geworden (Median des lautesten Fensters
je Tag: 341 → 549 → 592 → 909).

Damit war die oben notierte Beobachtungswette entschieden — und zwar in die
Richtung „Schwelle zu niedrig für diesen Raum": **16 geblockte Streaks in 20
Tagen Betrieb, kein einziger belegter echter Ruf darunter**, während die
Fehltrigger weiterliefen.

| Schwelle | echte Rufe verloren | Fehltrigger geblockt |
|---|---|---|
| 300 | 0 / 88 | 7 / 20 |
| 350 | 1 / 88 | 9 / 20 |
| **400** | **1 / 88** | **14 / 20** |
| 450 | 6 / 88 | 16 / 20 |

**Was 400 kostet, ausdrücklich benannt:** einen belegten echten Ruf
(`20260805_065303`, RMS 336) — ein frühmorgens leise gesprochenes
Rollo-Kommando, hart belegt durch die Aktuator-Ausführung. Der leiseste echte
Ruf liegt damit nicht mehr bei 402, sondern bei 336; die Faustregel „25 % unter
dem leisesten Ruf" ergäbe heute **252**, also eine Senkung. Die beiden Regeln
zeigen in verschiedene Richtungen. Gewählt ist die gemessene Wirkung, nicht die
Faustregel.

**Was 400 nicht löst:** von den fünf Fehltriggern des 21./22.08. hätte es
genau einen geblockt (RMS 316). Die anderen lagen bei 588–1691 und kamen mit
Score 0.93–0.98 durch — für jedes Gate ununterscheidbar von einem echten Ruf.
Der eigentliche Hebel bleibt das Nachtraining.

**Geprüft und verworfen: ein Sprach-Gate.** Die Triage meldete fünf der sechs
letzten Fehltrigger als „kein Sprachanteil", das klang nach einem billigen
Filter. Über alle 114 gelabelten Trigger-Clips gerechnet trennt WebRTC-VAD
aber nicht: Sprachanteil im Wake-Fenster bei echten Rufen Median 0,36, bei
Fehltriggern 0,35. Bei einer Schwelle, die 4 von 41 Fehltriggern blockt, ist
der Gewinn Rauschen. Nicht einbauen.

### Was am 2026-08-22 verloren ging

Der Neustart nach der Änderung hat den Archiv-Cleanup ausgelöst: **56 Dateien
älter als 30 Tage gelöscht, darunter das Audio zu 6 per Ohr entschiedenen
Fehltriggern.** Die Labels stehen weiter in `wake_review.jsonl`, das Audio
dazu ist weg. Die Negativseite des Sweeps fiel dadurch im selben Lauf von 26
auf 20 belegte Fehltrigger — ohne dass ein Werkzeug etwas gemeldet hätte, es
rechnete einfach mit weniger. Ohr-Urteile sind das teuerste Label des
Verfahrens und waren am schlechtesten geschützt.

Behoben:
- `_cleanup_trigger_audio` verschont ungesicherte Ohr-Urteile
  (`voice_assistant/assistant.py:_geschuetzte_clips`).
- `tools/wake_corpus.py` hebt gelabelte Clips in einen Dauer-Korpus außerhalb
  des selbstlöschenden Verzeichnisses und meldet Erosion.

Nicht behebbar: die 6 Clips sind fort, Messreihen von vor dem 2026-08-22 sind
nicht mehr exakt reproduzierbar.

Wie das Gate arbeitet und was bei Änderungen zu beachten ist, steht oben unter
„Pegel-Gate (`wake_rms_min`)" — hier nur die Messung dahinter.

Dieser Weg ist **unabhängig vom Verifier** (siehe `tools/verifier_probe.py`)
und deutlich einfacher: ein Parameter statt eines sprecherspezifischen Modells,
kein Training, keine Sprecherbindung. Beide lassen sich kombinieren — Pegel
davor, Verifier dahinter. Ob der Verifier daneben noch etwas beiträgt, ist
offen und erst zu messen, wenn das Pegel-Gate scharf ist.

### Mehr Mikrofon-Verstärkung bringt dem Modell nichts (2026-10-02)

Frage: hilft eine höhere Eingangsverstärkung, wenn man das Pegel-Gate
entsprechend mit anhebt? Anlass war der Eindruck, die Aufnahmen seien leise,
und die Erinnerung an eine frühere Absenkung — die war aber im **Fablab**
(`fcd4cb9`, `respeaker-fablab.yaml`), nicht hier. Und die dort gesenkten
Firmware-Werte `auto_gain`/`volume_multiplier`/`noise_suppression_level`
wirken in diesem Aufbau gar nicht: ESPHome schickt sie als `audio_settings`
an den Server, `RespeakerSource` nimmt sie entgegen und ignoriert sie. Die
einzige Verstärkung ist das digitale `samples * 4` in `audio/respeaker.py`.

Gemessen mit `wake_corpus messen --gain G --rms-min 400` (Clips × G mit
Übersteuerung wie live, Pegel-Gate 400 × G) über den Dauer-Korpus:

| | ×1 | ×1,5 | ×2 |
|---|---|---|---|
| v4, ganzer Korpus — echte Rufe | 152/180 | 153/180 | 153/180 |
| v4, ganzer Korpus — Fehltrigger | 24/79 | 24/79 | 24/79 |
| v3, frisch (nach 2026-09-16) — echte Rufe | 70/100 | 70/100 | 70/100 |
| v3, frisch — Fehltrigger | 25/50 | 25/50 | 25/50 |

v4 hat den Korpus im Training gesehen (Pegel ×1); v3 auf den frischen Clips
ist die ehrliche Gegenprobe. Beide Modelle bleiben auf ±1 Clip gleich: der
Score ist praktisch pegelunabhängig, und mit mitskaliertem Gate ändert sich
nichts. Die STT normalisiert ohnehin auf Peak. Damit ist ein Mehr an
**digitaler** Verstärkung erledigt.

**Grenze dieser Messung (Jochen):** im Korpus steht nur, was schon einmal
aufgefallen ist — als Trigger, Near-Miss oder im Rückspul-Puffer. Ein Ruf,
der zu leise war, um überhaupt aufzufallen, fehlt; genau um den ginge es bei
mehr Empfindlichkeit. Beantwortbar ist das nur mit neuen, geführten
Aufnahmen (feste Positionen, vorher/nachher). Physikalisch bestätigt die
Messung nur, was ohnehin gilt: digitale Verstärkung verbessert den
Rauschabstand nicht.

Und der Pegel ist nicht abgesenkt, er ist geregelt: der XVF3800 hat eine
eigene AGC (`PP_AGCONOFF`, Default an) mit Zielpegel `PP_AGCDESIREDLEVEL`
0,0045 ≈ −23,5 dBFS RMS — passt zu den gemessenen Spitzen von −16 bis
−21 dBFS. Die Stellschrauben dort (AGC-Maximum, Rauschunterdrückung,
Beam) sind der nächste Schritt, siehe `esphome/respeaker.yaml`. Offen bleibt nur die analoge Seite
(Mikrofon-Gain/AGC im XVF3800 selbst) — die ist nicht über die Firmware
dieses Repos eingestellt und ungemessen.

## Umgebungspegel: im Lärm strenger (2026-10-17, auf main seit 2026-10-27)

Gegen die teuren Fehlauslöser (Fernseher, voller Raum) hilft weder das
Pegel-Gate (die sind laut) noch der Score (0,94–0,98 wie echte Rufe). Sie sind
aber kurz: grob gemessen über 345 Trigger mit Vorlauf hatten
Fernseh-Fehlauslöser im Lärm meist 2–3 Frames, echte Rufe 3–12. Jochens Idee
dazu: wer im Lärm rufen will, schaltet den Fernseher stumm, also darf das
Wakewort dann strenger sein. Regel und Begründung stehen in
`voice_assistant/umgebung.py`: gelernter Ruhepegel, gleitender Raumpegel,
laut ab 4× Ruhe, dann ≥ 4 Frames, außer der Rufer ist ≥ 6× so laut wie der
Raum. Vorab geschätzt: 6 von 9 lauten Fernseh-Fehlauslösern weg, 5 von 62
echten Rufen im Lärm verloren, an denselben Daten gefunden und mit
behelfsmäßigen Labels, deshalb als Experiment mit Log jeder Entscheidung.

Bilanz nach elf Tagen (17.–27.10., Labels Ohr > Selbst > STT):

| | gesamt | Geräusch/Fernseher | echter Ruf | unklar/ohne |
|---|---|---|---|---|
| im Lärm geblockt (Near-Miss `umgebung`) | 18 | 11 | 3 | 4 |
| im Lärm durchgelassen | 72 | 9 | 63 | 0 |

Von den 3 geblockten Rufen kamen 2 bei der Wiederholung Sekunden später
durch. Jochens Eindruck: beim Fernsehen fast keine Fehltrigger mehr, bei
Musik etwas lauter rufen („logisch“), bei Tischgesprächen etwas mehr
Near-Misses („nicht tragisch“). Ein Fehler unterwegs: ein stummes Mikrofon
(exakte Nullen) zog den Ruhepegel auf 0 und schaltete die Regel aus, seither
zählen Nullen nicht als Ruhe. Nicht gebaut: ein Replay gegen gehörte Labels;
wer die Faktoren ändert, baut es zuerst. Die Regel wirkt **vor** dem Trigger;
die Prüfung nach dem Trigger (Abschnitt unten, 2026-10-27) ist eine zweite,
unabhängige Stufe.

## Prozess (wiederholend)

Der Kreislauf Sammeln → Labeln → Sichern → Paket → Schranke → Trainieren →
Messen → Entscheiden steht mit Befehlen in `WAKEWORD_TRAINING.de.md`. Die frühere
Fassung hier (Recall ≥ 0,9 und < 1 FP/h als einziges Gate, Training rein
synthetisch) ist seit Runde 3 überholt.

## Das Modell erkennt Gastons eigene Stimme (2026-09-20)

Beim Einbau des Abbruchs mitten im Turn (`barge_in`, siehe CLAUDE.md und
`tools/bargein_echo_test.py`) kam ein Befund heraus, der fürs **Training**
wichtiger ist als für den Abbruch:

> Das gaston-Modell erkennt die TTS-Stimme, mit der Gaston selbst spricht.
> Gemessen am reinen TTS-Signal: **5 Selbst-Trigger auf 40 Renderings (12,5 %),
> höchster Score 0,97.**

Das ist kein Zufall, sondern eine Lücke in der Trainingsverteilung. Trainiert
wird synthetisch auf Piper-Stimmen (`manifest.yaml`, `voices:` — thorsten-medium
/ high / emotional, karlsson, pavoque, …), und der Assistent spricht mit
`de_DE-thorsten-medium`. Seine eigene Stimme ist für das Modell nicht „jemand
anders", sie ist **Trainingsmaterial für die positive Klasse**.

Belege, die zeigen, dass es wirklich die Stimme ist und nicht bloß das Wort:

- Getroffen wurden alle drei Gate-Pfade (1 Frame/0,76 und 0,81;
  2 Frames/0,93; 3 Frames/0,97) und vier verschiedene Sätze.
- Darunter **„Das dauert noch einen Augenblick"** — eine Denk-Phrase, in der das
  Wakewort überhaupt nicht vorkommt.
- Umgekehrt: das korrekt ausgesprochene „Gaston" blieb in einem Lauf bei 0,58,
  während der STT-Verhörer „Gastau" 0,93 erreichte — dieselbe Nasal-Eigenschaft,
  die unter `spellings:` im Manifest steht.

**Was daraus für die nächste Trainingsrunde folgt:** Gastons eigene
TTS-Renderings gehören als **adversariale Negative** in den Datensatz. Sie sind
in beliebiger Menge und ohne Aufnahmesession herstellbar (jeder Satz, den er
je gesagt hat, plus die Bestätigungs- und Denk-Phrasen aus der Profil-Config)
und treffen eine Klasse von Fehltriggern, die im Alltagsarchiv kaum auftaucht —
weil das Mikro sie bisher nie zu hören bekam. Ab jetzt bekommt es sie: mit
`barge_in.while_speaking: true` hört der Assistent durch seine eigene Ansage
hindurch.

**Warum es trotzdem live funktioniert:** akustisch fällt derselbe Satz auf
Score **0,07** — die Echo-Unterdrückung des XVF3800 nimmt dem Signal die
Wakeword-Eigenschaft (Messreihe im Docstring von
`tools/bargein_echo_test.py`). Diese Rettung hängt vollständig an der Hardware:
ohne Echo-Unterdrückung im Audio-Pfad (`use_speaker: false`, ALSA-Lautsprecher)
gilt die digitale Zahl. Ein Modell, das die eigene Stimme nicht kennt, wäre
unabhängig davon robust — deshalb der Eintrag hier und nicht nur in der
Barge-in-Doku.

## Was NICHT zu tun ist

- An den **Score**-Schwellen weiter justieren — ausgereizt, die Begründung mit
  Messwerten steht an jedem Parameter in `models/wakewords/gaston/manifest.yaml`.
  (Das **Pegel**-Gate `wake_rms_min` ist davon ausgenommen: eine andere
  Dimension, siehe „Pegel als zweite Dimension". Es wird gegen
  `tools/wake_rms_replay.py` geändert, nicht nach Gefühl.)
- FPs als „egal" abtun — sie sind der wertvollste Teil des Datensatzes.
- Die Folgeaufnahme als Fehltrigger-Indikator fehlinterpretieren — sie ist der
  BELEG für einen echten Ruf, nicht der Fehltrigger selbst.
- Echte Aufnahmen der Val-Tage ins Training mischen — sie sind die Messung.
  (Echte Clips der Train-Tage gehören seit Runde 3 ins Training.)
- Gastons **eigene** TTS-Stimme bei den Negativen vergessen — sie ist die eine
  Stimme, die garantiert täglich vor dem Mikro steht, und das Modell erkennt sie
  derzeit als Wakewort (siehe „Das Modell erkennt Gastons eigene Stimme").
- Ohne Prozess-Verständnis Klassifizierungen vornehmen.

## Stand 2026-08-22 (historisch)

> Der aktuelle Stand steht oben. Zahlen altern. Was hier steht, ist mit `tools/wake_triage.py` in Minuten neu
> zu erheben — die Datei sagt, **wo der Prozess steht und was als naechstes
> ansteht**, nicht was gerade in den Logs liegt.

**Wo der Prozess steht (2026-08-22, nachts):**

Es laufen drei Faeden nebeneinander. Der aktive ist Nummer 1.

**Faden 1 — Pegel-Gate ausgewertet, Schwelle auf 400, Wette geschlossen.**
Die am 2026-08-02 formulierte Frage („stimmt die Schwelle im Alltag?") ist
nach 20 Tagen Betrieb beantwortet: 16 geblockte Streaks, kein belegter echter
Ruf darunter, Fehltrigger liefen weiter durch — der Fall „Schwelle zu niedrig
fuer diesen Raum". `wake_rms_min: 400` steht seit dem 2026-08-22, 01:03 im
Profil `gastonllm`. Messung, Preis (ein belegter echter Ruf) und die verworfene
Sprach-Gate-Idee: Abschnitt „Nachtrag 2026-08-22" oben.

Die neue offene Frage ist dieselbe wie vorher, nur in die andere Richtung:

    grep min_rms ~/.openclaw/workspace/wake_events.log

- Tauchen dort jetzt Rufe auf, die jemand gemeint hat? → 400 ist zu hoch,
  zurueck auf 350 (kostet denselben einen Ruf, blockt 9 statt 14).
- Kommen Fehltrigger weiter durch, ohne dass echte Rufe verloren gehen? → das
  Gate ist ausgereizt, der Rest ist Modellarbeit (Faden 4).
- **Erst mit ein paar Tagen Betrieb ist das entscheidbar.** Vorher nicht am
  Wert drehen.

Bekannte Schwaeche, die dieser Fall offengelegt hat: eine ABSOLUTE Schwelle
muss zugleich fuer den leisen Morgen (Ruf bei 336) und den lauten Abend
(Fehltrigger bei 1691) passen — das kann sie nicht. Der naheliegende naechste
Entwurf ist ein Abstand zum gleitenden Grundpegel statt eines festen Werts;
`wakeword_studio/recorder.py:331` rechnet bereits so. Nicht gebaut, nicht
gemessen — notiert als Idee, nicht als Plan.

**Faden 4 — Nachtraining: Material und Ausgangsmessung liegen bereit.**
Der Grund steht im Nachtrag: die starken Fehltrigger (Score 0.93–0.98) sind
score- und pegelseitig nicht trennbar. `tools/wake_corpus.py` sichert die
gelabelten Clips dauerhaft (88 Stueck: 68 echte Rufe, 20 Fehltrigger) und
misst das laufende Bundle dagegen.

**Ausgangswert 2026-08-22, gaston @ threshold 0.35 (`wake_corpus messen`):**

    positiv   51/68  loesen aus  (75 %)   ← darf NICHT fallen
    negativ   19/20  loesen aus  (95 %)   ← soll fallen

Die 95 % sind fast tautologisch — der Negativ-Korpus besteht aus Clips, die
live getriggert HABEN. Der Wert taugt nicht als Guete des Modells, nur als
Vorher-Zahl fuer ein Nachher. Was noch fehlt, bevor trainiert wird:
- Die Negativseite ist mit 20 harten Labels duenn. 254 weitere `rauschen`-Clips
  liegen STT-gelabelt bereit; sie gehoeren per Ohr bestaetigt
  (`tools/review_audio.py`), bevor sie als Negativbeispiele taugen —
  ein faelschlich als Rauschen trainierter echter Ruf bringt genau das Wort
  bei, das nicht erkannt werden soll.
- Trainiert wird auf dem GPU-Host (`~/ai-stack/wakeword-studio/`, Spec Phase C);
  von diesem Pi aus ist das nicht erreichbar.

**Faden 2 — Verifier: gemessen, NICHT deploy-reif, liegt bewusst still.**
`tools/verifier_probe.py`, Messreihe im Docstring. FP-Achse traegt
hoch-signifikant (44 → 9 ueber 104 Clips, p < 0,001), Recall-Achse nicht
(12/16 → 15/16, McNemar p = 0,25). Eine Achse von zweien reicht nicht.

**Dieser Faden wird erst wieder angefasst, wenn Faden 1 ausgewertet ist** —
gut moeglich, dass das Pegel-Gate den Verifier ueberfluessig macht: ein
Parameter statt eines sprecherspezifischen Modells. Wenn doch weiter:
(a) Kreuzvalidierung ueber die Tagespartitionen, damit alle 55 harten Rufe
Testfall werden statt 16; (b) die Ohr-Labels einhaengen — `verifier_probe`
liest `wake_review.jsonl` noch NICHT, obwohl zwei der 24 Urteile die Messung
direkt betreffen (ein geretteter und ein unterdrueckter echter Ruf).

**Faden 3 — Ein-Satz-Aufnahmen: offen, ruht.** Siehe „Ein-Satz gegen Pause".
Die Alltagsstatistik kann die Frage prinzipiell nicht beantworten
(Survivorship-Bias). Es braucht einen kontrollierten Vergleich: beide Formen
vom selben Sprecher in derselben Session. `wakeword_studio record` nimmt
heute NUR isolierte Takes auf (`VARIATIONS` in `recorder.py`, alle 10
Eintraege isoliert) — es muesste Ein-Satz-Takes fuehren („Gaston, schalte das
Tischlicht ein") und im Scoring beide Gruppen trennen. Dieselbe Aenderung
liefert bei Bedarf gleich die Trainingsdaten.

**Bestand 2026-08-22 nachts** (2026-08-02 in Klammern): 580 (391) archivierte
Clips. Labels: 119 (106) echter_ruf, 280 (104) rauschen, 86 (54) unklar. Davon
**24 per Ohr entschieden** (`wake_review.jsonl`, 2 echter_ruf / 22 rauschen) —
die staerkste Quelle, aber **zu 6 davon existiert kein Audio mehr**, sie zaehlen
in keiner Messung mehr mit. Dauerhaft gesichert sind 88 Clips
(`tools/wake_corpus.py bilanz`). Fuer Schritt 4/5 (Trainieren/Validieren) ist
genug Material da; es fehlt nicht an Daten, sondern an der Entscheidung, was
trainiert werden soll.

**Kleinere offene Punkte:**
- Die UNKLAR-Faelle per Ohr entscheiden — jetzt mit
  `tools/review_audio.py --klasse unklar` statt `aplay` von Hand.
- Die ~78 weichen `rauschen`-Labels (STT-geraten, „kein Text erkannt") per
  Ohr pruefen, falls die FP-Zahlen belastbarer werden sollen. 16 Minuten
  Hoerzeit fuer alle.
- `--nur-studio` schlaegt die Schwelle aus dem leisesten Take vor; bei uns
  haben die kritischen Stile `leise` und `fern` nur je EINEN Take. Fuer die
  eigene Anlage war das durch 57 Alltagsrufe abgesichert, fuer einen Fremden
  ist es duenn — eine Warnung bei n=1 je kritischem Stil waere sinnvoll.

**Was NICHT als naechstes ansteht:** weiter passiv sammeln und die
Ein-Satz-Bilanz nochmal lesen. Das war die Empfehlung vom 2026-07-28 und ist
mit der Messung vom 2026-08-02 erledigt.

**Was NICHT mehr zu versuchen ist:** an den Schwellen drehen. Die Begruendung
mit Messwerten steht in `models/wakewords/gaston/manifest.yaml` an jedem
einzelnen Parameter. Zwei belegte echte Rufe kamen mit Peak 0.37/0.38 an, dort
liegt Rauschen gleichauf — die sind durch keine Schwelle zu retten.

Im MemPalace (Wing `clawdpi1-home-pi-openclaw-voice-assist`, Room `decisions`,
Drawer `...11c2e98f58cb...`) liegt der ausfuehrliche Prozess-Drawer mit
Session-Kontext und Fehlerdokumentation. Diese Datei ist die Repo-Seite
desselben — beide sind gegenseitig verlinkt.

## Nachtraining Runde 3 — Kandidat gaston_v3 (2026-09-16)

Erster Lauf mit den echten Clips ("Hebel b"): 47 echte Rufe + 19 belegte
Fehltrigger (×10 dupliziert) zu den 30k synthetischen, Paket und Split siehe
`wake_corpus paket` (Seed 20260916).

**Falle, an der der erste Lauf scheiterte:** `augment_clips` schneidet Clips
über `total_length` (hier 2 s) per **Münzwurf** vorn ODER hinten ab
(`data.py:create_fixed_size_clip`). Die 3-s-Archiv-Clips tragen das Wakewort
am Ende — die Hälfte der echten Positives ging als "Gaston"-gelabeltes
Raum-Audio OHNE Wakewort ins Training. Ergebnis: Recall brach ein (Studio
50→25 %). **Wer echte Archiv-Clips einspeist, schneidet sie vorher auf die
letzten 1,8 s.** Mit dem Fix (Runde 2 desselben Tages):

| Messung | gaston (live) | gaston_v3 |
|---|---|---|
| val/positive (27 echte Rufe, Val-Tage) | 74 % | **93 %** |
| val/positive_studio (20 Takes leise/fern) | 50 % | **60 %** |
| val/negative (6 belegte FP, Val-Tage) | 6 lösen aus | **4** |
| train/negative (19 belegte FP, Training) | 17 lösen aus | 8 (Selbstmessung) |
| FP/h generisch, 3-Frame-Streak @0.35 | 0,00 | 0,00 |

Gepaart (alt→neu): val/positive **5 Gewinne, 0 Verluste** (darunter der
komplette Wiederholungs-Cluster 20260731_1754xx; McNemar einseitig p=0,031,
zweiseitig 0,0625 — Richtung klar, knapp an der Schwelle). Studio 3:1
(verloren: der "schnell"-Take). val/negative: 2 der 6 bekannten Fehltrigger
eliminiert, **darunter 20260822_003128 — der "Stopp und Stopp"-Fehltrigger,
mit dem die Familienbeschwerde anfing**. Keine neuen FP im generischen Set.

**Deployt am 2026-09-16** (Jochens Entscheid): v3 ersetzt das Modell im
`gaston`-Bundle, der Vorgänger liegt in der Git-Historie. Die Gate-Parameter
(`min_peak_short` 0.9, `min_peak_single` 0.75) sind an den Score-Verteilungen
des **Vorgängers** geeicht und wurden bewusst nicht angefasst.

### Beobachtungswette v3 (formuliert VOR den Daten, wie beim Pegel-Gate)

Die Offline-Zahlen sagen 93 % Recall und weniger bekannte Fehltrigger voraus.
Live können Frame-Phasen anders fallen (Methoden-Warnung 2026-07-26). Nach
**~3 Wochen Betrieb** entscheidet `wake_events.log` + Triage:

1. **FP-Rate** (`Trigger mit Fehltrigger-Outcome pro Tag`): vorher 1,16/Tag.
   Fällt sie deutlich (< ~0,6/Tag), hat das Nachtraining geliefert. Bleibt
   sie gleich, war der Val-Gewinn Offline-Artefakt → zurück zu Schritt 4.
2. **Verlustquote** (Selbst-Label „wiederholt" unter den Near-Misses):
   zuletzt 5 von 16 Rufversuchen (~31 %). Soll spürbar fallen. Steigt sie,
   ist v3 live schlechter als gemessen → Rollback (Git-Historie) und Befund.
3. **1-Frame-/Kurz-Streak-Pfade**: die Peaks von v3 sind anders verteilt —
   häufen sich echte Rufe als Near-Miss mit `failed_on: min_peak` oder
   knapp unter `min_peak_single`, sind die Kurz-Streak-Schwellen für v3 neu
   zu messen (nur gegen die live geloggten Score-Verläufe, nicht offline).

Rollback-Weg: die drei Modell-Dateien aus der Git-Historie
(`git checkout <alt> -- models/wakewords/gaston/`), Service-Neustart.

### Zwischenlesung der Wette nach 4 Tagen (2026-09-20) — NICHT geschlossen

Die Wette will ~3 Wochen. Nach 4 Tagen ist sie nicht entscheidbar, aber drei
Dinge sind schon messbar, und eines davon zeigt in eine unerwartete Richtung.
Alle Zahlen sind mit `tools/wake_triage.py --seit N --auch-trigger`,
`tools/wake_corpus.py messen --split` und `wake_events.log` reproduzierbar.

**Das Modell ist besser — gemessen auf Material, das es nie gesehen hat.**
v2 gegen v3 auf denselben Korpus-Clips, identische Gate-Parameter (nur die
tflite getauscht, v2 aus `daf5518^`), und getrennt nach dem Tages-Split des
damaligen Trainingspakets:

| auf FRISCHEN Clips (32 positiv / 7 negativ) | echte Rufe | Fehltrigger durchgelassen |
|---|---|---|
| v2 | 24/32 = 75 % | 6/7 = 86 % |
| v3 | 30/32 = **94 %** | 4/7 = **57 %** |

v3 ist auf beiden Achsen besser, und zwar auf Clips, die **keines** der beiden
Modelle im Training hatte. Der Verdacht „beim Nachtraining ist etwas Falsches
hineingerutscht" ist damit ausgeräumt. Nebenbefund gegen Überanpassung: v3
erkennt auf den frischen Clips (94 %) *mehr* als auf den Trainingsclips (85 %).

**Die FP-Rate im Betrieb ist unverändert — Kriterium 1 zeigt nach unten.**
Mit derselben Triage-Methode über beide Zeiträume: **1,33 Fehltrigger/Tag vorher,
1,40/Tag nachher.** Die Wette verlangt „< ~0,6/Tag, sonst war der Val-Gewinn
Offline-Artefakt". Bei n=7 Fehltriggern in 4 Tagen ist das keine Entscheidung,
aber die Richtung ist nicht die erhoffte. Beides zugleich wahr zu haben ist
kein Widerspruch: der Korpus misst, ob v3 die **bekannten** Fehltrigger
abstellt; der Alltag produziert **neue** — Gesprächsfetzen, die kein Modell
gesehen hat. Genau diese Grenze steht im Docstring von `wake_corpus`.

**Kriterium 3 ist das eigentliche Ergebnis: der 1-Frame-Pfad kauft nichts mehr.**
Trigger nach Gate-Pfad, gegen die Labels:

| Pfad | vor v3: echt / Fehltrigger | nach v3: echt / Fehltrigger |
|---|---|---|
| 1 Frame (`min_peak_single`) | 12 / **29** | **0** / **4** |
| 2 Frames (`min_peak_short`) | 9 / 14 | 1 / 2 |
| 3+ Frames (`min_peak`) | 55 / 17 | 1 / 1 |

Der 1-Frame-Pfad war immer FP-lastig (29 von 73 Fehltriggern vor v3, also 66 %
seiner eigenen Trigger), aber er hatte eine Rechtfertigung: er holte 12 belegte
echte Rufe herein, und eingebaut wurde er am 2026-07-26, weil 4 von 6
verlorenen Rufen nur so zurückkamen. **Mit v3 holt er keinen einzigen mehr** —
v3 erreicht echte Rufe mit richtigen Streaks und braucht die Rettung nicht.
Übrig bleibt die Fehltrigger-Seite: 4 von 7 Fehltriggern der letzten 4 Tage
kamen über diesen Pfad.

Das ist die plausibelste Erklärung für „v3 ist offline besser, der Alltag fühlt
sich gleich an": das Modell wurde besser, aber ein Gate-Pfad, der auf die
Score-Verteilung des VORGÄNGERS geeicht war, lässt weiter Gesprächsfetzen
durch. Genau die Eichung, die `manifest.yaml` beim Deploy als offen markiert
hat.

**Methodisch wichtig, und es bestätigt die Wette:** das ist offline NICHT
messbar. Ein Korpus-A/B „v3 mit gegen v3 ohne `min_peak_single`" ergab exakt
dieselben Zahlen (94 % / 57 % in beiden Fällen), weil der Offline-Scorer
mehrere Frame-Phasen probiert und immer den besten Streak findet — ein
1-Frame-Trigger entsteht dort praktisch nie, live liegt die Phase fest. Die
Wette hat das vorausgesagt („nur gegen die live geloggten Score-Verläufe, nicht
offline"). Die Tabelle oben ist deshalb jetzt Teil von
`tools/wake_triage.py` (Abschnitt „TRIGGER NACH GATE-PFAD"), damit die Wette
mit einem Befehl und nicht mit einem Wegwerf-Skript gelesen wird.

**Was daraus NICHT folgt:** `min_peak_single` jetzt abzuschalten. Vier Tage mit
5 belegten echten Rufen sind zu wenig — ein kurzes Fenster mit wenigen Rufen
sieht immer so aus, als kaufe der Pfad nichts. Die Wette läuft bis ~3 Wochen;
bleibt die Tabelle dann so, ist das Abschalten (oder eine Anhebung auf die neue
Score-Verteilung) der erste Schritt, und zwar mit eigener, vorab formulierter
Wette.

**Nebenbefund, der eigene Aufmerksamkeit verdient:** von 792 Labels haben
**307 kein Audio mehr**, darunter 6 Ohr-Urteile aus dem Juli. `wake_corpus
sichern` hat am 2026-09-20 nichts Neues gefunden (alles Haltbare ist im Korpus),
die Erosion ist also Altlast von vor der Schutzregel — aber sie verkleinert
jede künftige Messbasis dauerhaft.

### Bilanz der Beobachtungswette v3 (2026-10-01) — nicht bestanden, aber kein Rollback

Nach 15 Tagen statt der angepeilten drei Wochen, weil die Kriterien schon klar
ausfallen. Zeiträume getrennt, weil am 2026-09-25 21:38 der 1-Frame-Pfad
abgeschaltet wurde (siehe Wette unten). Methode wie in der Zwischenlesung:
`tools/wake_triage.py --seit 16 --auch-trigger`, Labels aus
`wake_triage.jsonl`, Verlustquote = Near-Misses mit Selbst-Label
„wiederholt“ / (diese + echte Trigger).

| | vorher | A 16.–25.09. (1-Frame an) | B 25.09.–01.10. (1-Frame aus) |
|---|---|---|---|
| 1. Fehltrigger/Tag | 1,16 (Zwischenlesung: 1,33) | **2,26** | **1,99** |
| 2. Verlustquote | 31 % (5/16) | **47 %** (9/19; mit STT-Labels 60 %) | **35 %** (18/51; 37 %) |
| 3. 1-Frame-Pfad | — | 0 echt / 12 Fehltrigger | abgeschaltet |

**Nach den eigenen Regeln nicht bestanden:** Kriterium 1 verlangte < ~0,6
Fehltrigger/Tag — die Rate ist eher gestiegen. Kriterium 2 verlangte, dass
die Verlustquote fällt; „steigt sie → Rollback“.

**Warum trotzdem kein Rollback — direkter Vergleich v2/v3 (2026-10-01):**
alle Korpus-Clips seit dem v3-Deploy (16.09. 14:37), für BEIDE Modelle
unbekannt, je mit dem eigenen Manifest gescort (v2 aus `daf5518^`):

| 62 echte Rufe | ausgelöst |
|---|---|
| v2 | 47 (76 %) |
| v3 | 52 (84 %) |

14 Rufe gehen verschieden aus: 9 fängt nur v3, 4 nur v2 (McNemar nicht
signifikant). Drei der vier v2-Treffer sind vom lauten Abend des 01.10.
(Pegel-Median ~10× höher als am 29.09.) — Hinweis, kein Befund. Für die
Fehltrigger-Seite gibt der Korpus nichts her: seit dem 16.09. nur 5 hart
gelabelte Negative (die STT-gelabelten werden nicht gesichert).

**Einschränkungen der Wette selbst:** die Basis „31 %“ stammt aus 16
Rufversuchen; die Fehltrigger sind fast alle STT-gelabelt (hart: 3 in A,
1 in B); die Nutzung hat sich geändert (B: fünfmal so viele echte Rufe/Tag,
Aktuator-Tests, laute Abende).

**Nachtrag 2026-10-01 nachts — mit Ohr-Labels neu gerechnet.** Jochen hat
95 Clips seit v3 angehört (`tools/review_audio.py`, Stapel A: Trigger mit
STT-Label „rauschen/unklar“, B: Near-Misses, C: Marker-Rufe). Von den
Triggern in Stapel A waren **18 echte Rufe**, die die STT als Rauschen oder
unklar geführt hatte. Mit Ohr > Selbst > STT:

| | vorher | A 16.–25.09. | B 25.09.–01.10. |
|---|---|---|---|
| Fehltrigger/Tag (jetzt alle hart) | 1,16 | 2,37 | **1,16** |
| Verlustquote | 31 % | 52 % | **28 %** |

Seit der 1-Frame-Pfad aus ist, liegt v3 bei den Fehltriggern genau auf dem
alten Stand und bei der Verlustquote leicht darunter — Kriterium 1 bleibt
verfehlt (< 0,6), Kriterium 2 ist nicht verletzt. Die erste Rechnung oben
(1,99/Tag, 35 %) beruhte auf STT-Labels und war zu schlecht. Das Abschalten
des 1-Frame-Pfads hat die Fehltrigger halbiert (2,37 → 1,16/Tag).

**Lesart:** v3 ist auf frischen Rufen nicht schlechter als v2, eher besser —
aber es hat im Betrieb nicht geliefert, was der Offline-Gewinn versprach.
Die Wette sagt für diesen Fall „zurück zu Schritt 4“: Runde 4 mit den echten
Fehlschlägen seit v3 (Near-Miss-Mitschnitte, Marker-Clips, siehe Nachtrag
„zum ersten Mal verpasste Rufe im Nenner“), und vorher die Fehltrigger-Seite
belastbarer machen (Ohr-Labels für eine Stichprobe der STT-„rauschen“).
Entscheidung über Merge von `feature/wakeword-nachtraining`: Jochen.

## Nachtraining Runde 4 — Schranke, formuliert VOR dem Training (2026-10-02 nachts)

Jochen hat das Training freigegeben und ist schlafen gegangen („mach alles
komplett fertig“). Deshalb steht hier VORHER, was v4 erfüllen muss, um
ohne Rückfrage deployt zu werden — und was sonst passiert.

Paket: `wake_corpus paket`, Seed 20260916 (wie Runde 3), Positive selbst
geschnitten (1,8 s), Marker-Rufe je Wakewort, Ohr-Labels aus dem Review
vom 2026-10-01. Einspeisung wie Runde 3: `real_*`, je ×10, die
Runde-3-Clips raus (Sicherung daneben), 30k synthetische unverändert.

Vergleich auf den FRISCHEN Val-Clips des Pakets (11 Tage). Drei davon
(20260801, 20260802, 20260906) waren Trainingstage von v3 — dort misst
sich v3 selbst, der Vergleich wird für v4 strenger. Zusätzlich wird ohne
diese drei Tage gerechnet.

| | v3 (Vorher) | v4 muss |
|---|---|---|
| val/positive (48) | 37 lösen aus | **≥ 37**, gepaart nicht mehr Verluste als Gewinne |
| val/negative (36, harte Fehltrigger) | 21 lösen aus | **≤ 21** |
| val/positive_studio (20 Takes leise/fern) | wird gemessen | **≥ v3 − 1** |
| FP/h generisch (`eval_debounce.py`, 3-Frame @0,35) | 0,00 (Runde 3) | **≤ 0,5** |

**Alle vier erfüllt →** Deploy (Modell im `gaston`-Bundle ersetzen,
Gate-Parameter unverändert, v3 bleibt in der Git-Historie), neue
Beobachtungswette, Morgen-Bericht an Jochen mit Rollback-Befehl.
**Eins verfehlt →** kein Deploy; Kandidat als Bundle `gaston_v4` daneben
ablegen, Befund notieren, Entscheidung bei Jochen.

### Ergebnis Runde 4 (2026-10-02 00:40) — alle vier erfüllt, deployt

Training auf dem ai-stack 23:59–00:36 (Augment 26 min, Training 11 min;
`llm` gestoppt und per `trap` wieder gestartet; der Fehlercode von
`train.py` kommt nur von der eingebauten tflite-Umwandlung — `onnx_tf`
fehlt dort, wie in Runde 3 —, Umwandlung separat mit `onnx2tf -kat x`).
Eingespeist: 131 Positiv-Stücke + 43 Negative aus dem Paket, je ×10, statt
der 47/19 aus Runde 3 (die liegen in `train_out/backup_r3_20261002/` samt
v3-Modell und Feature-Dateien).

| frische Val-Tage | v3 | v4 | Schranke |
|---|---|---|---|
| echte Rufe (48) | 37 | **41** — gepaart 8 Gewinne / 4 Verluste | ✓ |
| harte Fehltrigger (36) | 21 | **17** — 8 weg, 4 neu | ✓ |
| ohne die 3 v3-Trainingstage | 32/43, 18/29 | **37/43, 13/29** | — |
| Studio (20) | 12 | **14** | ✓ |
| FP/h generisch, 3-Frame @0,35 | 0,00 | **0,09** | ✓ |

v4 erkennt u. a. die verpassten Rufe vom Abend des 01.10. (21:54:37, 22:06:51,
22:07:09, 22:07:31) und lässt A039 fallen (der Fehltrigger, den Jochen per
Ohr zweimal geprüft hat). Verloren: drei Trigger-Rufe, bei denen v4 auf
0,60–0,68 fällt — knapp unter `min_peak` 0,7. Offline-Messung (beste von
mehreren Frame-Phasen) — live entscheidet die Beobachtung.

Deploy nach der vorab festgelegten Regel: `gaston.tflite/.onnx/.onnx.data`
im Bundle ersetzt, Gate-Parameter unverändert. **Rollback:**
`git checkout <Deploy-Commit>^ -- models/wakewords/gaston/` und
`systemctl --user restart openclaw-voice-assist`.

### Beobachtungswette v4 (formuliert VOR den Daten)

Bezug ist der Zeitraum B der v3-Bilanz (25.09.–01.10., 1-Frame aus,
Ohr-Labels): **1,16 Fehltrigger/Tag, Verlustquote 28 %.** Nach ~2 Wochen,
gelesen wie die v3-Bilanz (Triage + Ohr-Review der STT-„rauschen“, Ausschluss-
Fenster beachten):

1. **Fehltrigger/Tag** soll unter 1,16 fallen. Steigt sie deutlich (> 1,5),
   ist der Offline-Gewinn auf der FP-Seite ein Artefakt → Rollback prüfen.
2. **Verlustquote** soll unter 28 % fallen. Steigt sie über 35 % → Rollback.
3. **Gate-Parameter**: liegen echte Rufe gehäuft als Near-Miss bei
   0,6–0,7 (`failed_on: min_peak`) — das Verlustmuster der 3 Offline-Verluste —,
   ist `min_peak` für v4 neu zu messen, nur gegen live geloggte Verläufe.

### Wette 1-Frame-Pfad aus (2026-09-25, formuliert VOR den Daten)

`min_peak_single` 0.75 → 0.0, vorzeitig vor dem Ende der v3-Wette. Stand beim
Abschalten (`wake_triage --seit 10 --auch-trigger`, seit v3-Deploy):

| Gate-Pfad | echt | Fehltrigger | unklar |
|---|---|---|---|
| 1 Frame | 0 | 12 | 2 |
| 2 Frames | 3 | 4 | 1 |
| 3+ Frames | 9 | 5 | 5 |

Allein am 25.09. kamen 5 von 10 Triggern über diesen Pfad, alle mit leerer
oder sinnloser Transkription.

**Messbar bleibt es:** ein Einzel-Frame ≥ 0,75 wird jetzt als Near-Miss mit
`failed_on: min_hits` archiviert — genau die Ereignisse, die vorher getriggert
hätten. Nach **~3 Wochen (bis ~2026-10-16)** diese Klasse triagieren:

1. **Geliefert**, wenn die Fehltrigger-Rate pro Tag deutlich fällt (Bezug:
   12 FP über den Pfad in 10 Tagen) und unter den 1-Frame-Near-Misses ≥ 0,75
   **höchstens 1** belegter echter Ruf liegt.
2. **Zurück auf 0,75**, wenn dort mehr belegte echte Rufe als Fehltrigger
   liegen — dann war der 10-Tage-Stand ein kurzes Fenster.
3. Dazwischen: Wiederholungsrate (Selbst-Label „wiederholt") vorher/nachher
   vergleichen. Ein Ruf, der sofort wiederholt wird, kostet Sekunden, ein
   Fehltrigger einen falschen Turn.

**Zwischenstand 2026-10-01, VORLÄUFIG (aus den Marker-Clips, nicht aus der
Near-Miss-Triage):** zwei Rufe am 30.09. 07:18, beide „Gaston, schalt(e) das
Abendlicht aus", erreichten je genau EINEN Frame über der Schwelle (0,83 und
0,90) und lösten deshalb nicht aus; mit `min_peak_single` 0,75 hätten beide
ausgelöst. Das wären schon zwei belegte echte Rufe in der Klasse, für die
Kriterium 1 höchstens einen erlaubt. Gezählt wird bei der Auswertung.

**Zwischenzählung 2026-10-01 22:10, VORLÄUFIG (nach STT-Text, nicht nach
Ohr):** seit dem Abschalten 18 Ein-Frame-Near-Misses ≥ 0,75 — 3 davon echte
Rufe (30.09. 07:18 ×2 mit 0,83/0,90; 01.10. 22:08 mit 0,96, „Gastau, schalte
das Tischlicht aus“), 15 vermutlich Fehltrigger (Fernsehen, Gespräch). Zurück
auf 0,75 hieße also +3 Rufe gegen +15 falsche Turns in ~6,5 Tagen. Alle drei
Rufe kamen beim nächsten Versuch binnen Sekunden durch. Nach den Kriterien
oben: weder 1 (≤ 1 echter Ruf) noch 2 (mehr echte als falsche) — Fall 3, und
der spricht fürs Ausgeschaltet-Lassen.

Derselbe Abend zeigte, wo der größere Verlust liegt: „Gaston. Gaston.“ und
„Gaston? Gaston?“ — einzeln, mit Pause gesprochen — kamen auf 0,65 und 0,42.
Das ist keine Gate-Frage, sondern eine des Modells. Material für die nächste
Trainingsrunde liegt an zwei Stellen, die sich ergänzen: die Marker-Clips
(`*_marker_rueckspul.wav`, 120 s VOR jedem Tastendruck — auch Rufe mit Score
≈ 0, die nie ein Near-Miss wurden) und die Near-Miss-Mitschnitte
(`*_nearmiss_folge.wav`, 6 s nach jedem Near-Miss — auch Rufe NACH dem
letzten Tastendruck).

**Falle beim Auswerten der Marker-Clips:** Sprachabschnitte über „Pegel >
3 × Median" zu suchen, versagt in lauter Umgebung. Am 2026-10-01 abends lag
der Median bei 285 (am 29.09.: ~25) — die Schwelle damit bei ~855, die Rufe
bei 730–770. Die Rufe waren im Clip, die Suche sah sie nicht. Abschnitte am
Grundrauschen (unteres Perzentil) oder an der Score-Spur festmachen, nicht am
Median.

Wichtig für die v3-Wette: deren Kriterium 2 (Verlustquote) wird ab heute
durch diese Änderung mitbewegt — Zeiträume vor und nach dem 25.09. getrennt
lesen. Offline nicht messbar (der Korpus-Scorer findet über mehrere
Frame-Phasen immer den besten Streak).

## Nachtraining Runde 5 — Schranke, formuliert VOR dem Training (2026-10-11 nachts)

Anlass (Jochen, 2026-10-10): nach „Gaston“ muss man eine spürbare Lücke
lassen, sonst kommt der Ruf nicht an. Gemessen bestätigt: von 54 flüssig
gesprochenen Timer-Sätzen („Gaston, stell …“, Jochen, 2026-10-10) löst v4
nur 12 aus. Die Wette v4 wird dafür vorzeitig beendet (Jochen hat ab Montag
keine Zeit); Bezugszahlen der Wette bleiben für die Beobachtung von v5.

**Labels mit weniger Hören.** Statt eines Voll-Reviews nur 50 Clips per Ohr,
ausgewählt nach „Signale widersprechen sich und der Clip wäre wertvoll“
(Jochen: lieber einen Clip weglassen als falsch einsortieren). Ergebnis:
**42 von 50 waren echte Rufe**, fast alle Trigger, deren Wake-Clip die STT
als leer oder Verhörer las („Gestalt“, „Das ist toll“, „Rastun“). Die
STT-Triage taugt auf dem kurzen Wake-Clip also nicht als Negativ-Label für
TRIGGER. Automatisch übernommen wurden nur Beinahe-Treffer mit Peak ≥ 0,5,
bei denen medium UND Qwen weder im Clip noch im 6-s-Mitschnitt danach eine
Gaston-Form hören, die Torfrage „kein Befehl“ sagt und kein Selbst-Label
(Wiederholung) existiert: 128 Negative (7 weitere fielen durch Qwen heraus).
Im Paket getrennt geführt (`auto_*`), in der Validierung eigene Gruppen.

Paket: `wake_corpus paket`, Seed 20260916, 8 Val-Tage (die Aufteilung ist
mit mehr Material eine andere als in Runde 4 — einige Val-Tage waren
Trainingstage von v4, der Vergleich ist also für v5 strenger). Dazu die
Timer-Sätze: ungerade Nummern ins Training (auf „Gaston“ geschnitten), gerade
(27, ganz) als Prüfsatz `val/positive_timer`.

| Validierung | v4 (Vorher) | v5 muss |
|---|---|---|
| flüssige Sätze `positive_timer` (27) | 5 | **≥ 10** |
| echte Rufe `positive` (130) | 113 | **≥ 111** |
| Fehltrigger `negative` + `negative_auto` (21 + 25) | 12 + 10 = 22 | **≤ 22** |
| Studio-Takes (20) | 14 | **≥ 13** |
| FP/h generisch (`eval_debounce.py`, 3-Frame @0,35) | 0,09 | **≤ 0,5** |

**Alle erfüllt →** Deploy wie Runde 4 (Modell im `gaston`-Bundle ersetzen,
Gate-Parameter unverändert), Korpus vorher sichern, Bericht mit
Rollback-Befehl. **Eins verfehlt →** kein Deploy, Kandidat daneben,
Entscheidung bei Jochen.

### Ergebnis Runde 5 (2026-10-11 01:05) — alle fünf erfüllt, deployt

Training im Fablab 00:24–01:03 (Augment 27 min, Training 11 min; `llm`
gestoppt und per `trap` im eigenen Scope wieder gestartet; tflite wie in
Runde 4 separat per `onnx2tf -kat x`, float32). Eingespeist: 300
Positiv-Stücke (davon 26 Timer-Sätze, 14 auto) + 175 Negative (davon 103
auto), je ×10. Runde-4-Clips samt v4-Modell in
`train_out/backup_r4_20261011/`.

| Validierung | v4 | v5 | gepaart | Schranke |
|---|---|---|---|---|
| flüssige Sätze (27) | 5 | **10** | +5 / −0 | ≥ 10 ✓ |
| echte Rufe (130) | 113 | **116** | +8 / −5 | ≥ 111 ✓ |
| Fehltrigger (21 + 25) | 22 | **16** | 2 neu / 8 weg | ≤ 22 ✓ |
| Studio (20) | 14 | **19** | +5 | ≥ 13 ✓ |
| FP/h generisch | 0,09 | **0,09** | | ≤ 0,5 ✓ |

Alle 54 Timer-Sätze (Hälfte im Training): v4 12, v5 25. **Ehrlich gelesen:
die Lücke ist kleiner, nicht weg** — 17 von 27 ungesehenen flüssigen Sätzen
lösen weiter nicht aus. Material dafür ist jetzt leicht zu bekommen:
flüssige Sätze wie die Timer-Aufnahmen, auch von anderen Stimmen.

**Rollback:** `git checkout 42797ef^ -- models/wakewords/gaston/` und
`systemctl --user restart openclaw-voice-assist`.

### Beobachtungswette v5 (formuliert VOR den Daten)

Bezug ist die (vorläufige, STT-gelesene) Zwischenzählung v4 vom 07.10.:
~3 Fehltrigger/Tag, ~37 % Verlust — gelesen wird v5 genauso, damit der
Vergleich gleich schief ist. Nach ~2 Wochen:

1. **Fehltrigger/Tag** nicht über dem v4-Wert. Deutlich darüber → Rollback prüfen.
2. **Verlustquote** soll fallen; steigt sie, war der Gewinn bei den flüssigen
   Sätzen ein Artefakt des einen Sprechers.
3. **Ein-Satz-Anteil** der Trigger (`ack`-Entscheidung im `wake_events.log`)
   soll steigen — das ist die Wirkung, um die es ging.

### Bilanz der Beobachtungswette v5 (2026-10-25): nach Wortlaut nicht bestanden, kein Rollback

Gezählt mit `labels_fuer_clips` (Ohr > Selbst > STT), v4 = 02.–11.10. (9 Tage),
v5 = 11.–25.10. (14,5 Tage):

| | v4 | v5 | Kriterium |
|---|---|---|---|
| Fehltrigger/Tag, nur Selbst-Labels | 0,78 | 1,79 | 1 ✗ |
| Fehltrigger/Tag, Ohr + Selbst | 1,33 | 2,34 | |
| Verlustquote | 38 % | 44 % | 2 ✗ |
| Ein-Satz-Anteil der Trigger | 85 % | 73 % | 3 ✗ |

Die Bezugszahl der Wette (~3/Tag, ~37 %, STT-Lesung vom 07.10.) ist nicht
nachvollziehbar gezählt; verglichen wird deshalb mit derselben Zählung heute.
Die Labels sind trotzdem ungleich: die v4-Trigger sind nach dem Review für
Runde 5 fast ganz Ohr/Selbst, bei v5 sind 112 von 279 nur STT. Das
Umgebungspegel-Experiment (ab 17.10.) erklärt es nicht: v5 vor dem 17.10.
schon 42 % Verlust, 69 % Ein-Satz.

**Offline-Gegenprobe** (v4 aus `42797ef^`, beide Modelle auf denselben Clips
seit dem Deploy; Raum = gleitender Median aus dem Log bzw. aus `*_vorlauf.wav`,
„ruhig“ unter 96 = 4 × Ruhe):

- **Ruhiger Raum:** von 13 hart belegten Fehltriggern hätte v4 **9 nicht**
  ausgelöst (v4 0,03–0,57, v5 0,77–0,93), 7 davon ohne Sprache im Wake-Clip,
  viermal danach „Stopp, Stopp!“. Per Ohr am 21.10.: Klappern, Aufräumen,
  Gegenstand auf der Küchenplatte („Lautstärkeform wie Gaston“). Das ist eine
  **neue Fehlerklasse von v5**, Jochens Eindruck stimmt.
- **Lauter Raum:** 16 von 21 harten Fehltriggern hätte v4 auch ausgelöst; der
  Anstieg dort (0,89 → 1,45/Tag) liegt eher an der Umgebung als am Modell.
- **Echte Rufe:** von 90 hart belegten v5-Triggern hätte v4 11 nicht ausgelöst.
- **Fernseh-Fehltrigger seltener** (Jochens Eindruck): mit dem Archiv nicht
  belegbar. Archiviert wird nur, worauf das laufende Modell anspringt; die
  zwei sauberen Val-Tage der v4-Zeit hatten zu wenige Fehltrigger. Der Scan
  über die 485 Vorläufe taugt nicht als FP-Rate: die 30 s vor einem Trigger
  enthalten meist eigene frühere Rufe (beide Modelle ~30 Auslöser/h).

Vermutung, nicht gemessen: die flüssigen Sätze machen den Anlaut
empfindlicher, und ein Klopfen ähnelt einem harten G/K. Unter den 14
Auto-Positiven von Runde 5 sind 2 Gerede („Gastraum“, „Gastein“), keine
Klopfer. Kein Rollback: v4 verlöre die flüssigen Rufe wieder. Stattdessen
Runde 6 mit Geräusch-Negativen.

## Nachtraining Runde 6 — Schranke, formuliert VOR dem Training (2026-10-25)

Ziel: die Geräusch-Fehltrigger im ruhigen Raum weg, ohne den Gewinn von
Runde 5 (flüssige Sätze) zu verlieren.

**Material.** Alles Hart-Gelabelte seit dem Paket von Runde 5 (11.10.
00:19), dazu das Ohr-Review der 121 v5-Trigger, die nur STT-Labels haben
(Hörseite, Reihenfolge: nur-v5-Fälle zuerst), und Auto-Negative nach der
Regel von Runde 5 (Near-Miss Peak ≥ 0,5, medium UND Qwen ohne Gaston-Form in
Clip und Folge, Torfrage nein, kein Selbst-Label). Neu: bei den Auto-Negativen
wird der Raum mitgeschrieben (`umgebung.laut`), Kandidaten aus dem ruhigen
Raum sind das Klapper-Material. Keine gestellten Geräusch-Aufnahmen (Jochen).

**Ohr-Review 2026-10-25 (121 v5-Trigger mit STT-Label):** 100 echte Rufe,
17 Fremdes (12 Person im Raum, 6 Geräusch, 1 Musik; Husten, Schnarchen),
2 unklar. Von 53 STT-„rauschen“ waren 41 echte Rufe — wie in Runde 5 taugt
die STT auf Trigger-Clips nicht als Negativ-Label. Ein Selbst-Label lag
falsch: `20261018_151852` (nach „Stopp“ als Fehltrigger gezählt) war ein
„Stopp Gaston“; im ruhigen Raum bleiben damit 8 von 12 harten Fehltriggern,
die v4 nicht ausgelöst hätte. `20261011_113145` („Gastoncode“, gesagt, aber
nicht gemeint) bleibt als Sonderfall draußen.

**Jochens Hinweis zur Qualität der echten Rufe:** viele sind zweifelhaft,
oft mit Geräuschen davor und danach; kommentiert hat er nur die
auffälligsten („klopfen und dann gaston“, „mit Musik“). Folge für die
Auswahl, festgelegt vor dem Training: ins **Training** kommen nur Positive,
bei denen im geschnittenen 1,8-s-Stück medium ODER Qwen eine Gaston-Form
hört, und keine mit Geräusch- oder Musik-Notiz. Die übrigen echten Rufe
gehen nur in die Validierung (eigene Gruppe `positive_zweifel`, gemessen,
nicht Teil der Schranke). Grund: ein Positiv mit einem Klopfer im
Schnittfenster lehrt das Modell, dass Klopfen zu „Gaston“ gehört — genau
die Fehlerklasse, um die es geht. Ob das schon in Runde 5 passiert ist (42
per Ohr gerettete Rufe, deren Clip die STT nicht verstand, gingen dort ins
Training), ist nicht gemessen; der Vergleich der Gruppe
`negative_geraeusch` zwischen v5 und v6 zeigt es indirekt.

**Split.** Die Val-Tage von Runde 5 bleiben Val (sonst ist die v5-Zahl
nicht mehr gültig, v5 hätte diese Tage im Training nie gesehen, v6 schon).
Von den Tagen ab 12.10. kommen nach Seed 20260916 ganze Tage dazu,
Ziel 30 %. Neue Val-Gruppe `negative_geraeusch`: Fehltrigger mit
Ohr-`herkunft` geraeusch und harte Fehltrigger im ruhigen Raum, je nach Tag
Train oder Val wie alles andere.

| Validierung | v5 (Vorher) | v6 muss |
|---|---|---|
| flüssige Sätze `positive_timer` (27) | 10 | **≥ 10** |
| echte Rufe R5-Val `positive` (130) | 116 | **≥ 114** |
| Fehltrigger R5-Val (21 + 25) | 16 | **≤ 16** |
| Studio-Takes (20) | 19 | **≥ 18** |
| FP/h generisch (`eval_debounce.py`) | 0,09 | **≤ 0,5** |
| echte Rufe neue Val-Tage (94) | 82 | **≥ v5 − 2 % → ≥ 80** |
| Fehltrigger neue Val-Tage (hart, 20) | 20 | **≤ v5 → ≤ 20** |
| `negative_geraeusch` Val (4) | 4 | **höchstens halb so viele wie v5, mindestens 1 weniger → ≤ 2** |

Die drei offenen Vorher-Zahlen misst `wake_corpus messen` mit v5 auf dem
fertigen Paket, eingetragen werden sie hier, bevor das Training startet. Die
Regeln stehen jetzt und werden danach nicht angepasst. Die Geräusch-Gruppe
ist klein; ihre Zahl wird gepaart gelesen (welche Clips kippen, in welche
Richtung), nicht nur als Quote.

**Alle erfüllt →** Deploy wie Runde 5, Korpus vorher sichern, Bericht mit
Rollback-Befehl. **Eins verfehlt →** kein Deploy, Kandidat daneben,
Entscheidung bei Jochen.

### Paket und Vorher-Zahlen Runde 6 (2026-10-25, vor dem Training)

Gebaut mit `tools/wake_paket.py bauen` (neu, hält die Handarbeit von Runde 5
fest), Paket `~/wake-pakete/gaston_r6_paket` (Familienstimmen, nicht im
Repo). Neue Val-Tage: 11., 12., 16., 17., 19., 23.10. Training: 394
Positive (368 echte Rufe, 26 Timer-Sätze), 282 Negative (169 Auto, davon
103 aus Runde 5; 92 hart; 21 mit Ohr-Herkunft, darunter 8 Geräusch). Die
Qualitätsregel nahm 76 von 444 echten Rufen der Trainings-Tage heraus
(`val/positive_zweifel`), 27 davon Ohr-Rufe. 151 Clips, die seit Runde 5 an
deren Val-Tagen dazukamen, gehen absichtlich nirgendwohin.

`wake_paket messen`, alle Modelle mit dem heutigen Manifest (Gate gleich,
nur das Modell verschieden); v2 aus `daf5518^`, v3 aus `16ae2ee^`, v4 aus
`42797ef^`:

| Gruppe | n | v2 | v3 | v4 | v5 |
|---|---|---|---|---|---|
| Vorrunde: echte Rufe | 130 | 62 | 73 | 113 | 116 |
| Vorrunde: Fehltrigger + auto | 21 + 25 | 7 + 2 | 12 + 4 | 12 + 10 | 10 + 6 |
| Vorrunde: Studio | 20 | 10 | 12 | 14 | 19 |
| Vorrunde: flüssige Sätze | 27 | 2 | 3 | 5 | 10 |
| neu: echte Rufe | 94 | 30 | 41 | 61 | 82 |
| neu: Fehltrigger hart | 20 | 8 | 9 | 14 | 20 |
| neu: Geräusch | 4 | 1 | 0 | 2 | 4 |
| neu: auto | 31 | 0 | 2 | 2 | 16 |
| `positive_zweifel` | 76 | 20 | 30 | 44 | 62 |

Die Vorrunden-Zeilen von v4 und v5 stimmen exakt mit dem Ergebnis von
Runde 5 überein, das Werkzeug misst also dasselbe. **Lesart der neuen
Zeilen:** die Clips stammen aus der v5-Zeit und sind damit von v5
ausgewählt (Trigger und Near-Misses von v5). Auf den Negativ-Zeilen sieht
v5 deshalb zwangsläufig schlecht aus, „≤ 20 von 20“ ist als Kriterium
leer, und der Vergleich mit v2–v4 ist dort schief. Für v6 gegen v5 gilt
das nicht: v6 hat diese Tage nicht gesehen und muss genau v5s Fehler
abstellen. Die FP-Seite tragen die Vorrunden-Fehltrigger und FP/h. v3 hatte
Tage der Vorrunden-Val vermutlich im Training (Runde 3, echte Clips bis
16.09.); seine Vorrunden-Zahlen sind teils Selbstmessung.

**Wette v6, falls deployt** (formuliert jetzt): nach ~2 Wochen, gleiche
Zählung wie die v5-Bilanz. (1) Harte Fehltrigger im ruhigen Raum unter
v5s 0,90/Tag. (2) Verlustquote nicht über 44 %. (3) Harte Fehltrigger im
lauten Raum nicht über 1,45/Tag.

### Ergebnis Runde 6 (2026-10-25 17:40) — FP/h verfehlt, kein Deploy

Training im Fablab 17:00–17:40 (Augment 28 min, Training 11 min; `llm`
gestoppt, per `trap` im eigenen Scope wieder gestartet, SSH-Sitzung bis dahin
offen gehalten, weil dort kein Linger gesetzt ist). Runde-5-Clips samt
v5-Modell in `train_out/backup_r5_20261025/`, Kandidat in
`train_out/gaston_v6_tflite/` (`onnx2tf -kat x`, float32). Eingespeist 394
Positive + 282 Negative, je ×10.

| Validierung | v5 | v6 | gepaart | Schranke |
|---|---|---|---|---|
| flüssige Sätze (27) | 10 | **19** | +10 / −1 | ≥ 10 ✓ |
| echte Rufe Vorrunde (130) | 116 | **120** | +6 / −2 | ≥ 114 ✓ |
| Fehltrigger Vorrunde (21 + 25) | 16 | **16** | 2 neu / 2 weg | ≤ 16 ✓ |
| Studio (20) | 19 | **18** | −1 („beiläufig“) | ≥ 18 ✓ |
| FP/h generisch (`eval_debounce.py`, 3-Frame @0,35) | 0,09 | **0,84** | | ≤ 0,5 ✗ |
| echte Rufe neu (94) | 82 | **80** | +3 / −5 | ≥ 80 ✓ |
| Fehltrigger neu (20) | 20 | **15** | 0 neu / 5 weg | ≤ 20 ✓ |
| Geräusch neu (4) | 4 | **2** | 0 neu / 2 weg | ≤ 2 ✓ |
| `positive_zweifel` (76, nicht Schranke) | 62 | 65 | +5 / −2 | |

Sieben von acht erfüllt, die FP/h nicht: auf dem generischen Fremd-Audio
löst v6 rund neunmal so oft aus wie v5 (bei jeder Schwelle 0,25–0,5
zwischen 0,56 und 1,03/h, v5 durchgehend 0,09). Die Trainingsmetrik hatte
es angekündigt (intern FP/h 3,81 gegen 0,97 in Runde 5 und 0,53 in Runde 4;
Recall 0,17 gegen 0,20 und 0,24). Nach der Regel: kein Deploy, Kandidat
daneben, Entscheidung bei Jochen. v5 läuft unverändert.

Ursache offen. Nicht unterschieden: Streuung des Trainings (ein Lauf je
Runde, nie wiederholt) gegen eine Wirkung der neuen Auswahl (Qualitätsregel
nimmt 76 schwierige Positive heraus, 66 neue Auto-Negative).

### Wiederholung Runde 6 (2026-10-25 20:50) — Streuung groß, kein Lauf besteht

Drei weitere Läufe nur mit `--train_model` auf denselben Features (train.py
setzt keinen Seed). Schranke wie oben, Live-Gate, FP/h 3-Frame @0,35:

| | v5 | L1 (v6) | L2 | L3 | L4 | Schranke |
|---|---|---|---|---|---|---|
| FP/h generisch | 0,09 | 0,84 | 0,56 | 0,56 | 0,37 | ≤ 0,5 |
| interne FP/h | 0,97 | 3,81 | 3,10 | 3,27 | 1,77 | – |
| echte Rufe Vorrunde /130 | 116 | 120 | 119 | 119 | 119 | ≥ 114 |
| FT Vorrunde /46 | 16 | 16 | 17 | 17 | 15 | ≤ 16 |
| Studio /20 | 19 | 18 | 17 | 20 | 15 | ≥ 18 |
| flüssige Sätze /27 | 10 | 19 | 16 | 19 | 11 | ≥ 10 |
| echte Rufe neu /94 | 82 | 80 | 86 | 82 | 80 | ≥ 80 |
| FT neu /20 | 20 | 15 | 14 | 12 | 12 | ≤ 20 |
| Geräusch /4 | 4 | 2 | 2 | 2 | 2 | ≤ 2 |

Kein Lauf erfüllt alles: L4 scheitert am Studio (15), L2 an FT und Studio,
L3 an FP/h und FT. Die Streuung allein eines Laufs ist größer als die meisten
Abstände, auf die die Schranke prüft (Studio 15–20, flüssige Sätze 11–19,
FP/h 0,37–0,84). Alle vier liegen bei FP/h über v5 — für Runde 5 ist die
Streuung nie gemessen, ob v5 ein Glückslauf war, ist offen. Konsequenz: ein
Einzellauf ist keine Messung. Weiter so lange Läufe würfeln, bis einer
besteht, wäre Auswahl am Val-Set (die Schranke würde zum Trainingskriterium).

### Wiederholung Runde 5 (2026-10-25 21:55) — v5 war kein Glückslauf

Gleicher Versuch mit den gesicherten R5-Features (`backup_r5_20261025`),
3× `--train_model`. FP/h 3-Frame @0,35:

| | L1 | L2 | L3 | L4 |
|---|---|---|---|---|
| Runde 5 | 0,09 (v5) | 0,19 | 0,09 | 0,00 |
| Runde 6 | 0,84 | 0,56 | 0,56 | 0,37 |

Interne FP/h Runde 5: 0,97 / 2,12 / 1,24 / 0,53, Runde 6: 3,81 / 3,10 /
3,27 / 1,77. Die Reihen überlappen nicht: der Anstieg kommt aus der Auswahl
von Runde 6, nicht aus der Streuung. Verdacht zuerst auf die Qualitätsregel
(76 schwierige Rufe nicht trainiert, das Modell zieht die Grenze weiter);
die 66 neuen Auto-Negative sollten FP/h eher senken. Nächster Versuch:
Runde 6 ohne Qualitätsregel (die 76 aus `val/positive_zweifel` ×10 in
positive_train), sonst unverändert.

Haus-Clips der Runde-5-Läufe (Paket R6, Live-Gate):

| | v5 (L1) | L2 | L3 | L4 |
|---|---|---|---|---|
| FP/h | 0,09 | 0,19 | 0,09 | 0,00 |
| echte Rufe Vorrunde /130 | 116 | 120 | 112 | 104 |
| FT Vorrunde /46 | 16 | 18 | 14 | 14 |
| Studio /20 | 19 | 20 | 17 | 16 |
| flüssige Sätze /27 | 10 | 22 | 9 | 9 |
| echte Rufe neu /94 | 82 | 87 | 77 | 70 |
| FT neu /20 | 20 | 18 | 19 | 19 |
| Geräusch /4 | 4 | 4 | 2 | 2 |

Auch mit den alten Daten wandert jeder Lauf auf einer Linie zwischen
„hört mehr“ (L2: 120 Rufe, 22 Sätze) und „ist strenger“ (L4: 104 Rufe,
FP/h 0). v5 liegt in der Mitte. Runde 6 hält dagegen die Rufe stabil bei
119–120 und senkt die neuen Fehltrigger (12–15 statt 18–20) — bezahlt mit FP/h
auf Fremd-Audio. Die Geräusch-Zahl (2 von 4) schafft auch Runde 5 in zwei von
vier Läufen, sie ist bei n=4 kein Beleg für die neuen Daten.

### Runde 6 ohne Qualitätsregel (2026-10-25 23:19) — nicht die Ursache

Die 76 Zweifel-Rufe ×10 zusätzlich in positive_train, augment neu, 3×
`--train_model`. FP/h 3-Frame @0,35: 0,47 / 0,84 / 0,37 (interne FP/h
4,16 / 7,08 / 4,96). Gleicher Bereich wie Runde 6 mit Regel (0,37–0,84),
klar über Runde 5 (0,00–0,19). Die Qualitätsregel erklärt den Anstieg also
nicht. Was Runde 6 sonst von Runde 5 unterscheidet: die neuen
Trainings-Positiven der Tage ab 11.10., die 66 neuen Auto-Negative, die
weggelassenen Auto-Positive der Vorrunde.

Haus-Clips ohne Qualitätsregel (3 Läufe, `val/positive_zweifel` ist hier
trainiert und zählt nicht): echte Rufe Vorrunde 126–127/130, neu 90–93/94,
flüssige Sätze 16–24, Studio 18–19, FT Vorrunde 20–21/46, FT neu 16/20,
Geräusch 1–2/4. Die Zweifel-Rufe bringen also viel Recall und kosten etwa
fünf Fehltrigger auf den alten Tagen; an FP/h ändern sie nichts.

### Nur sichere Labels (2026-10-26 00:28) — FP/h weg, Recall auch

Jochens Frage: steckt Fehlerhaftes aus frühen Runden „immer noch drin“?
Antwort vorab: in den Gewichten nicht — `train.py` lädt kein Vorgänger-Modell,
jede Runde startet zufällig und trainiert auf 30k synthetisch + den echten
Clips des aktuellen Pakets (3 940 = 394 × 10). In den Daten schon: jedes Paket
übernimmt den Train-Teil der Vorrunde. Herkunft der 394 Train-Positiven von
Runde 6: 111 Ohr, 257 Selbst (aus Handlungen: wiederholt nach Near-Miss,
Befehl ausgeführt), 26 Timer. Negative: 78 Ohr, 35 Selbst (Stopp-Abbruch),
169 Auto (nur STT, kein Gaston gehört — dieselbe STT, die 41 von 53 echten
Rufen „Rauschen“ nannte).

Versuch: nur Ohr-Positive + Timer (137) und Ohr-Negative (78), je ×10, 30k
synthetisch unverändert, augment einmal, 3× `--train_model`. Nulllinie das
rein synthetische Modell vom 05.07. (in den Tabellen „v2“, Git `1702b34`):

| | synth. (v2) | nur sicher L1–L3 | Runde 6 | v5 |
|---|---|---|---|---|
| FP/h @0,35 | 0,00 | 0,00 / 0,00 / 0,00 | 0,37–0,84 | 0,09 |
| echte Rufe Vorrunde /130 | 62 | 81 / 89 / 82 | 119–120 | 116 |
| echte Rufe neu /94 | 30 | 46 / 45 / 48 | 80–86 | 82 |
| Studio /20 | 10 | 12 / 11 / 10 | 15–20 | 19 |
| flüssige Sätze /27 | 2 | 4 / 5 / 6 | 11–19 | 10 |
| FT Vorrunde /46 | 9 | 11 / 9 / 13 | 15–17 | 16 |
| FT neu /20 | 8 | 10 / 10 / 7 | 12–15 | 20 |
| Geräusch /4 | 1 | 1 / 1 / 1 | 2 | 4 |

Lesart: kein sauberer Beleg für „schlechte Labels“. Weniger echte Positive
ergeben ein strengeres Modell — es liegt auf derselben Linie Recall gegen
Fehlauslöser wie alle anderen, nur weit am strengen Ende (zwischen synth.
und v4). Die 257 Selbst-Positiven bringen den Großteil des Recalls. Was FP/h
treibt, ist damit eingegrenzt, aber nicht getrennt: Selbst-Positive,
Auto-Negative oder schlicht die Menge. Trennen ginge mit zwei Läufen „sicher
+ Selbst-Positive“ und „sicher + Auto-Negative“.

### Trennläufe (2026-10-26 08:55) — FP/h kommt mit den Selbst-Positiven

Je augment + 2× `--train_model`. A = sicher + 257 Selbst-Positive (ohne
Auto- und Selbst-Negative), B = sicher + 169 Auto-Negative. Die 11
„person“-Negativen hat Jochen vorher angehört: in keinem ein Gaston.

| | nur sicher | A L1 / L2 | B L1 / L2 | Runde 6 |
|---|---|---|---|---|
| FP/h @0,35 | 0,00 | 0,28 / 0,28 | 0,00 / 0,00 | 0,37–0,84 |
| echte Rufe Vorrunde /130 | 81–89 | 120 / 121 | 50 / 65 | 119–120 |
| echte Rufe neu /94 | 45–48 | 86 / 85 | 42 / 44 | 80–86 |
| Studio /20 | 10–12 | 19 / 19 | 15 / 10 | 15–20 |
| flüssige Sätze /27 | 4–6 | 12 / 9 | 5 / 3 | 11–19 |
| FT Vorrunde /46 | 9–13 | 17 / 18 | 9 / 10 | 15–17 |
| FT neu /20 | 7–10 | 15 / 17 | 6 / 6 | 12–15 |
| Geräusch /4 | 1 | 2 / 2 | 2 / 2 | 2 |

Lesart: die Auto-Negativen machen das Modell nur strenger (Recall halbiert,
FP/h bleibt 0) — sie treiben FP/h nicht. Die Selbst-Positiven bringen fast den
ganzen Recall von Runde 6 und FP/h 0,28. A liegt bei FP/h sogar unter allen
vier Runde-6-Läufen, obwohl ihm nur die Negativen fehlen; bei zwei Läufen je
Seite ein Hinweis, kein Beleg. Ob die Selbst-Positiven durch schlechte Clips
oder durch die Menge wirken, klärt nur das Ohr: Hörseite mit vier Urteilen
(Gaston klar / halb oder überdeckt / kein / weiß nicht), abgespielt wird der
Trainingsschnitt. Kriterium (Jochen, 2026-10-26): ist das Wort zu hören, nicht
ob Gaston gemeint war.

### Ohr-Review der Selbst-Positiven und Lauf C (2026-10-27 00:33)

Jochen hat alle 257 Selbst-Positiven im Trainingsschnitt gehört: 227 Gaston
klar, 28 halb/überdeckt, 0 kein, 2 weiß nicht. Viele klare sind leise, weit
weg oder andere Familienstimmen. Die Selbst-Regel liefert also fast nur echte
Gastons; die 11 „person“-Negativen enthalten keins.

Lauf C = sicher + nur die 227 klaren (ohne die 30 halben/unklaren), 2 Läufe:

| | A (alle 257) L1 / L2 | C (227 klar) L1 / L2 |
|---|---|---|
| FP/h @0,35 | 0,28 / 0,28 | 0,56 / 1,40 |
| echte Rufe Vorrunde /130 | 120 / 121 | 123 / 122 |
| echte Rufe neu /94 | 86 / 85 | 90 / 90 |
| Studio /20 | 19 / 19 | 18 / 19 |
| FT Vorrunde /46 | 17 / 18 | 16 / 23 |
| FT neu /20 | 15 / 17 | 16 / 16 |

Ohne die 30 halben wird das Modell nicht sauberer, eher großzügiger, und
C2 ist mit 1,40 der höchste Wert aller Läufe. Die Streuung zwischen zwei
Läufen derselben Daten (0,56 / 1,40) ist größer als jeder Unterschied, den
das Weglassen von 30 Clips erklären könnte. Robust über alle Versuche sind nur
zwei Befunde: die Selbst-Positiven bringen Recall und FP/h, die
Auto-Negativen kosten Recall und senken FP/h nicht messbar.

### Ohr-Review der Auto-Negativen, Stimmen im Paket (2026-10-27)

Jochen hat alle 169 Auto-Negativen (ganzer Clip) gehört: 167 kein Gaston,
2 weiß nicht, kein einziges „klar“. Dazu die 11 „person“-Negativen, alle kein.
Die Negativen sind also sauber. Dass sie in Lauf B den Recall halbieren, liegt
nicht an versteckten Gastons. Sie sind schwere Negative: Nah-Treffer, die dem
Wort ähnlich klingen. Zu hören war sehr oft der Fernseher, öfter Jochen selbst,
kaum die anderen Familienstimmen (Jochen).

Jochens Frage daraus: haben wir zu oft auf seine Stimme trainiert? Gezählt mit
der Sprecher-Verifikation (Schwelle 0,40 / Abstand 0,15, Referenzen nur
zwei Stimmen; die übrigen Familienstimmen sind nicht angelernt):

| Teil des Pakets | jochen | zweite Stimme | unbekannt |
|---|---|---|---|
| train/positive (394, ×10 im Training) | 298 | 2 | 94 |
| train/negative (282, ×10) | 26 | 2 | 254 |
| davon auto-Negative (169) | 3 | 0 | 166 |
| val/positive (94) | 59 | 1 | 34 |
| val_vorrunde/positive (130) | 103 | 0 | 27 |

„jochen“ ist eine Untergrenze: auf 1,8-s-Schnitten und mit Fernseher im
Hintergrund bleibt auch seine Stimme oft „unbekannt“ (die Schwelle ist auf
ganze Aufnahmen gemessen). Selbst so: mindestens drei Viertel der echten Rufe
sind Jochen, unter den echten Negativen nur jeder Zehnte. Im Training heißt
das rund 3000 Jochen-Gastons (≈ 9 % aller Positiven neben 30 000
synthetischen) gegen gut 250 Jochen-Nicht-Gastons. Ein Modell kann daraus
„Jochens Stimme + ähnlicher Laut“ als Abkürzung lernen. Belegt ist das nicht.
Prüfen ließe es sich, indem man die Fehltrigger der Validierung nach Sprecher
aufteilt. Und auch die Validierung ist zu drei Vierteln Jochen, der Recall
misst also vor allem ihn.

Zweiter Gedanke (Jochen): „Gaston“ ist kurz, zwei Silben ohne „Hey“ oder
„Okay“ davor. openwakeword empfiehlt längere Wörter, weil ein kurzes Wort
weniger Merkmale trägt und öfter zufällig in Sprache vorkommt. Die
Fehltrigger-Rate ist hier also strukturell höher als bei „Hey Jarvis“. Das
Wort bleibt (bewusste Entscheidung), also muss die Trennschärfe aus Daten
und Gate kommen.

### Streuung senken statt Glückslauf wählen (Idee, 2026-10-27)

Zwei Läufe derselben Daten lagen bei 0,56 und 1,40 FP/h. Den besten von
mehreren Läufen zu nehmen, passt das Modell an die Validierung an (der
Glückslauf ist morgen keiner mehr). Stattdessen: mehrere Läufe derselben Daten
als Ensemble betreiben und ihre Werte je Frame mitteln. Die Modelle sind
winzig (~200 kB), drei parallel kosten kaum Rechenzeit. Mitteln glättet die
zufälligen Ausreißer einzelner Läufe. Die Schranke gälte dann für das
Ensemble, und mehrere Läufe sind ohnehin nötig, um eine Datenänderung von der
Streuung zu unterscheiden. Braucht eine Änderung am Assistenten
(`openwakeword_engine.py`, mehrere Modelle je Bundle), deshalb erst offline
messen: die vorhandenen Läufe (v6_l2–4, A1/A2, C1/C2 …) per Mittelwert auf
`validation_set_features.npy` und die Haus-Clips. Noch nicht gemacht.

### Fehltrigger und Recall nach Sprecher (2026-10-27)

Val-Clips des R6-Pakets per Sprecher-Verifikation eingeteilt: `jochen`
(erkannt), `halb` (unbekannt, aber Ähnlichkeit zu jochen ≥ 0,25, meist er
leise oder überdeckt), `fremd` (< 0,25: Fernseher, andere Familienstimmen).
Die zweite angelernte Stimme wurde nur einmal sicher erkannt und fehlt in der Tabelle. Live-Gate
wie `wake_paket messen`. Skript und Rohdaten: Scratchpad
`sprecher_aufteilung.py/.json` (nicht im Repo, Familienstimmen).

| Modell | Recall jochen /162 | halb /40 | fremd /21 | FT jochen /14 | halb /10 | fremd /77 |
|---|---|---|---|---|---|---|
| v2 rein synthetisch | 37 % | 48 % | 57 % | 57 % | 10 % | 12 % |
| v5 live | 92 % | 85 % | 67 % | 100 % | 60 % | 47 % |
| R6 v6 / l4 | 96 / 96 % | 75 / 75 % | 62 / 57 % | 86 / 71 % | 70 / 50 % | 40 / 30 % |
| nur sicher l1 | 56 % | 60 % | 57 % | 50 % | 20 % | 17 % |
| A1 / A2 | 97 / 96 % | 92 / 90 % | 52 / 67 % | 71 / 86 % | 60 / 70 % | 35 / 40 % |
| C1 / C2 | 98 / 96 % | 88 / 90 % | 90 / 90 % | 86 / 86 % | 80 / 80 % | 40 / 57 % |

Lesart:
- **Das rein synthetische Modell hört Jochen am schlechtesten** (37 % gegen
  57 % bei fremden Stimmen). Das Nachtraining hat das gedreht: Jochen
  92–98 %, fremde Stimmen meist nur 52–67 %. Der Recall-Gewinn aller Runden
  ist vor allem ein Jochen-Gewinn.
- **Jochens Nicht-Gastons lösen am häufigsten aus**, schon bei v2 (57 %
  gegen 12 % fremd), bei v5 alle 14. Seine Stimme liegt offenbar von Haus aus
  nah an der synthetischen Trainingsstimme. Das Nachtraining hebt die
  Fehltrigger aber bei allen Sprechern, nicht nur bei ihm.
- **C hört fremde Stimmen deutlich besser** (90 %): die 227 klaren
  Selbst-Positiven enthalten leise und ferne Rufe anderer Familienmitglieder. Dafür
  zahlt C mit mehr fremden Fehltriggern (C2 57 %).
- Grenzen: n klein (14 Jochen-Negative, 21 fremde Rufe); alle Val-Negativen
  sind Clips, auf die ein Live-Modell reagiert hat, die Raten sind also
  absolut hoch und nur untereinander vergleichbar; „halb“/„fremd“ ist eine
  Schätzung, nicht alle Stimmen sind angelernt.

Jochens Vermutung („zu oft meine Stimme“) trifft beim Recall: das Modell ist
auf ihn zugeschnitten, und die Familie profitiert weniger. Bei den
Fehltriggern ist es nicht einseitig. Folgerung für das Material: mehr echte
Rufe der anderen Familienmitglieder, und mehr Nicht-Gastons von Jochen als
Gegengewicht (er redet viel in der Nähe des Mikros).

Ensemble offline (Mittel der Scores je Frame; Einzelwerte reproduzieren die
Fablab-Werte exakt):

| | einzeln FP/h | gemittelt | echte Rufe Vorrunde / neu | FT Vorrunde / neu |
|---|---|---|---|---|
| R6 (4 Läufe) | 0,84 / 0,56 / 0,56 / 0,37 | 0,56 | 117 / 81 | 17 / 25 |
| A (2) | 0,28 / 0,28 | 0,19 | 119 / 85 | 16 / 23 |
| C (2) | 0,56 / 1,40 | 0,93 | 122 / 89 | 19 / 36 |
| A+C (4) | | 0,56 | 121 / 85 | 17 / 25 |

Mitteln liefert die Mitte der Einzelläufe, nicht den besten. Der Gewinn ist
die geringere Abhängigkeit vom Zufall eines Laufs. A gemittelt (0,19) ist der
beste Wert ohne herausgepickten Lauf. Er beruht aber auf zwei Läufen, für
eine Aussage braucht es mehr.

### Prüfung nach dem Trigger, im Schatten (2026-10-27)

Statt ein Modell zu trainieren, das von sich aus sauber ist: das Modell darf
großzügig hören (Ziel später C, Familie 90 %), eine zweite Stufe sortiert
Fehlauslöser aus (Jochen). Besprochen und verworfen: zweites Modell als
Gegenprobe (macht das Verhalten unnachvollziehbar), Richtung (Mikro an der
Wand, Sprecher und Fernseher aus ähnlicher Richtung, Wandreflexionen),
Fernseher-Zustand aus Home Assistant (Musik genauso; der Umgebungspegel
wirkt schon vor dem Trigger und trägt).

Offline an den v5-Triggern seit 2026-10-11 (64 echt, 15 Fehlauslöser, 42
Zweifel; Score-Kurven aus `wake_events.log`, Qwen ohne Kontext auf den
Wake-Clips des R6-Pakets):

- Qwen braucht je Wake-Clip im Median 0,09 s (p90 0,16, max 0,37), die
  Wortsuche Mikrosekunden. Laya braucht es dafür nicht. Mit „Gaston“ als
  Kontext erfindet Qwen das Wort („Was genau?“ → „Gaston.“), deshalb ohne.
- Qwen findet das Wort in 119/130 (Vorrunde) und 69/94 (neu) echten Rufen,
  in 7/20 und 5/21 ohr-gelabelten Negativen (darunter „Stopp, Gaston“).
- Fläche der Score-Kurve allein: 12/15 Fehlauslöser unter 2,7, aber auch
  13/64 echte Rufe.

| Grenze Fläche | Fehlauslöser übrig | echte Rufe übrig | Zweifel übrig |
|---|---|---|---|
| keine Prüfung | 15/15 | 64/64 | 42/42 |
| 2,5 + Qwen | 6/15 | 62/64 | 34/42 |
| 2,7 + Qwen | 5/15 | 61/64 | 32/42 |

Grenzen der Messung: 15 Fehlauslöser; ein Teil der echten Rufe ist über die
STT gelabelt (zirkulär zur Qwen-Prüfung); die Zweifel sind gerade die, in denen
die STT kein Gaston hörte; die Wortregel ist breit („Gasthof“, „Kastor“ zählen);
alles an v5, C hat andere Kurven. Deshalb Schatten (`wake_pruefung:` im
Profil, `voice_assistant/wake_pruefung.py`): jede Prüfung als Zeile in
`wake_pruefung.jsonl`, mit Text, damit engere Wortregeln offline
nachrechenbar sind. Nach ein bis zwei Wochen: alle `haette_verworfen` und eine
Stichprobe der übrigen anhören, dann zählen.

#### Anfangs-Maß statt Wortliste (2026-10-31)

Anlass: drei Fehlauslöser an einem Tag, der Schatten hätte einen verworfen;
die anderen zwei kamen über die Fläche. Die Fläche ist kein unabhängiger
Beleg, sie fasst nur die Sicherheit des Modells zusammen, das ausgelöst hat.
Die Wortregel ist unabhängig, scheitert aber an der Schreibweise: ein echter
Ruf kam als „Ganz toll. Also.“.

Statt Qwen zu fragen „was hast du gehört?“, fragt das Maß „wie gut passt
‚Gast…‘ hier?“: der Anfang wird per Grammatik erzwungen, llama-server meldet
die Logprobs des Modells vor der Grammatik. Erzwungen an jeder Wortgrenze des
freien Textes, das Maximum zählt. Das volle „Gaston“ taugt nicht (Qwen ist
bei echten Rufen oft sicher bei „Gasthof“, Gaston −20 bis −40), genau „Gast“
auch nicht (zwingt die Zerlegung „G“+„ast“, wo Qwen „G“+„aston“ will: ein
klarer Ruf fiel von −0,24 auf −4,5). Deshalb „Gast“ plus beliebige Buchstaben.

R6-Val, Original-3-s-Wake-Clips aus dem Korpus, mit dem eingebauten Code:

| | n | Wortregel | Anfang ≥ −3 | Anfang ≥ −4 | Anfang ≥ −6 |
|---|---|---|---|---|---|
| echte Rufe | 223 | 190 | 199 | 205 | 214 |
| Fehlauslöser, Ohr | 23 | 0 | 0 | 0 | 0 |
| Fehlauslöser, Selbst-Label | 12 | 6 | 4 | 5 | 6 |
| davon Barge-in-Clips | 6 | 6 | 6 | 6 | 6 |
| Zweifel | 74 | 21 | 34 | 39 | 49 |

Der beste Ohr-Fehlauslöser liegt bei −8,5. Median 0,31 s je Clip. Die Grenze
−4 ist am Korpus abgelesen. Die Paket-Clips (1,8 s) geben deutlich
schlechtere Werte, gemessen wird deshalb an den 3-s-Originalen, die auch live
geprüft werden.

**Labelfehler gefunden (Jochens Frage):** die „Fehlauslöser“ mit „Stopp,
Gaston“ im Text sind Barge-in-Clips. `wake_triage._selbst_labels` Regel 3
(Abbruch per Stopp-Wort → rauschen) hängt das Label an das Audio der
outcome-Zeile, und bei einem Barge-in ist das der Barge-in-Clip selbst, mit
einem echten „Stopp, Gaston“. Im Korpus 24 Barge-in-Clips als rauschen/selbst,
im R6-Paket 14 unter negative (10 train, 4 val), dazu val_vorrunde; im
R5-Paket (v5) 4.

Behoben am selben Tag: Regel 3 gilt nur noch für die erste Aufnahme nach dem
Trigger, ein Barge-in-Clip mit Stopp-Wort ist ein echter Ruf (Regel 4), und
`wake_corpus sichern` zieht geänderte Labels im Korpus nach (bisher blieb ein
gesicherter Clip für immer in seinem ersten Ordner). Ergebnis: 24 Barge-in-
Clips negativ → positiv, 18 Trigger nach `zurueckgezogen/` (ohne Label, nicht
im Training). Diese Trigger wurden erst per Barge-in abgebrochen; nach
Transkript etwa zwei Drittel Fehlauslöser, ein Drittel echte Rufe mit
schlechter Antwort („Gaston, ist alles gut bei dir?“). Ein Kandidat fürs
Ohr-Review, kein hartes Label. gaston-privat ee9227b. Die Pakete R5/R6 sind
damit veraltet; das nächste Paket aus dem Korpus neu schnüren.

**Ohr-Runde über alle Stopp-Labels (2026-10-31, 47 Clips, gaston-privat
fd6aa27).** Frage wie immer: ist „Gaston“ im Wake-Clip zu hören, egal ob
gemeint.

| | n | Gaston klar | kein | halb/unklar |
|---|---|---|---|---|
| Stopp in der ersten Aufnahme (Regel 3) | 29 | 8 | 16 | 5 |
| per Barge-in abgebrochen (zurückgezogen) | 18 | 5 | 11 | 2 |

Regel 3 traf also nur in 16 von 29 Fällen. Der Grund steht in Jochens
Notizen: ein Stopp sagt „nicht gemeint“, nicht „nicht gesagt“. Mehrere der
klaren Fälle sind beiläufige Erwähnungen („Gaston Hauskanal“, „versehentliche
Erwähnung“), einmal Felix. Fürs Training sind das Positive. Alle 47 tragen
jetzt Ohr-Labels (review `stopp_labels_2026-10-31`). Korpus danach: positiv
744, negativ 133, zurückgezogen 7. Regel 3 ist danach abgeschafft (Jochen):
ein Stopp vergibt kein Selbst-Label mehr, `wake_triage` listet solche Trigger
als Hörkandidaten (`gestoppte_ohne_ohr`). `wake_review.jsonl` liegt seit
demselben Tag in `gaston-privat` (Symlink), vorher in keinem Git.

### Paket Runde 7 (2026-10-31): R6 mit korrigierten Labels

`~/wake-pakete/gaston_r7_paket`, gebaut wie R6 (`--vorrunde` R5, Seed
20260916, `--neu-ab` 20261011, Val-Anteil 0,3), aber nach der Korrektur der
Stopp-Labels (Barge-in-Clips mit „Stopp, Gaston“ jetzt positiv, Stopp-Abbrüche
per Ohr gelabelt). Neu dabei: die Tage bis 2026-10-31, und
`val_vorrunde/umgelabelt_positiv` (5 Clips aus R5-val/negative, die Gaston
enthalten; `_val_umsortieren`). Im Training keine falschen Negativen mehr aus
Barge-ins, 24 Barge-in-Clips als Positive.

| | R6 | R7 |
|---|---|---|
| train/positive | 394 | 440 |
| train/negative | 282 | 289 |
| val/positive (neu) | 94 | 115 |
| val/negative (neu) | 20 | 14 |
| val-Tage neu / train-Tage neu | 6 / 9 | 7 / 14 |

Vorher-Zahl v5 auf R7 (`wake_paket messen`, ausgelöst / n):

| Gruppe | v5 |
|---|---|
| val_vorrunde/positive | 116 / 130 |
| val_vorrunde/positive_studio | 19 / 20 |
| val_vorrunde/positive_timer (flüssige Sätze) | 10 / 27 |
| val_vorrunde/negative + negative_auto | 11 / 41 |
| val_vorrunde/umgelabelt_positiv | 5 / 5 |
| val/positive | 105 / 115 |
| val/negative | 14 / 14 |
| val/negative_geraeusch | 3 / 3 |
| val/negative_auto | 17 / 29 |
| val/positive_zweifel (nicht Schranke) | 63 / 81 |

`val/negative` sind v5-Fehltrigger, daher 14/14. Die R6-Zahlen sind mit R7
nicht direkt vergleichbar (andere Tage im Split, korrigierte Labels). Schranke
für Runde 7: vor dem Training mit Jochen festlegen.

## Nachtraining Runde 7 — Schranke, formuliert VOR den Ergebnissen (2026-10-31 15:40)

Schranke wie Runde 6 (Jochen), Zahlen an v5 auf dem R7-Paket. Zwei Rezepte
im Fablab (`run_r7.sh`), je augment + 2× `--train_model`: **voll** (alles
aus `train/`, wie Runde 6: 440 Positive, 289 Negative) und **C** (nur
Gehörtes: 114 Ohr-Positive + 26 Timer + 210 per Ohr klare Selbst-Positive,
100 Ohr-Negative; die 14 ungehörten Barge-in-Positiven nur in voll).

| Validierung | v5 (Vorher) | Kandidat muss |
|---|---|---|
| flüssige Sätze `positive_timer` (27) | 10 | ≥ 10 |
| echte Rufe R5-Val `positive` (130) | 116 | ≥ 114 |
| Fehltrigger R5-Val (16 + 25) | 11 | ≤ 11 |
| Studio-Takes (20) | 19 | ≥ 18 |
| FP/h generisch (`eval_debounce.py`) | 0,09 | ≤ 0,5 |
| echte Rufe neue Val-Tage (115) | 105 | ≥ 103 (v5 − 2 %) |
| Fehltrigger neue Val-Tage (14) | 14 | ≤ 14 |
| `negative_geraeusch` (3) | 3 | ≤ 1 (halb so viele, mindestens 1 weniger) |

Nicht Schranke, nur gelesen: `umgelabelt_positiv` (5), `positive_zweifel` (81),
`negative_auto`. Erwartung vorab: C verfehlt FP/h wie am 27.10. (0,56 / 1,40),
C ist als Modell für die Prüfung nach dem Trigger gedacht, die die Schranke
nicht sieht. Vier Läufe, und die Streuung je Lauf ist groß: besteht nur ein
Lauf eines Rezepts, ist das kein Deploy-Grund (Auswahl am Val-Set), sondern
Entscheidung bei Jochen.

## Nachtraining Runde 7 — Ergebnis (2026-10-31 18:00)

Vier Läufe, 15:36–17:18 im Fablab (augment ~28 min je Rezept, train ~11 min je
Lauf). `train rc=1` bei allen vier ist der bekannte Abbruch am Ende von
train.py (`onnx_tf` fehlt, die tflite macht `onnx2tf` danach), wie in Runde 6.
Gemessen mit `wake_paket messen` (Live-Manifest von v5 bei jedem Kandidaten),
FP/h aus `eval_debounce.py`, 3-Frame @0,35.

| Validierung | v5 | voll l1 | voll l2 | C l1 | C l2 | muss |
|---|---|---|---|---|---|---|
| flüssige Sätze `positive_timer` (27) | 10 | 21 | 13 | 16 | 15 | ≥ 10 |
| echte Rufe R5-Val (130) | 116 | 125 | 121 | 122 | 120 | ≥ 114 |
| Fehltrigger R5-Val (16 + 25) | 11 | **12** | **12** | **18** | **16** | ≤ 11 |
| Studio-Takes (20) | 19 | 20 | 19 | 18 | 18 | ≥ 18 |
| FP/h generisch | 0,09 | **0,75** | 0,28 | **1,22** | **0,65** | ≤ 0,5 |
| echte Rufe neue Val-Tage (115) | 105 | 110 | 105 | 109 | 106 | ≥ 103 |
| Fehltrigger neue Val-Tage (14) | 14 | 6 | 7 | 8 | 11 | ≤ 14 |
| `negative_geraeusch` (3) | 3 | 0 | 0 | 1 | 1 | ≤ 1 |

Nur gelesen: `umgelabelt_positiv` 5/5 bei allen; `positive_zweifel` 63 / 68 /
66 / 69 / 71; `val/negative_auto` 17 / 14 / 10 / 18 / 19;
`val_vorrunde/positive_auto` 11 / 12 / 11 / 10 / 11.

**Kein Lauf besteht.** voll l2 verfehlt nur die R5-Fehltrigger, 12 statt 11.
Die Paar-Messung gegen v5 dort: neu ausgelöst
`20260918_191023_gaston_nearmiss`, `20261010_212733_gaston_wake` (beide per
Ohr Rauschen) und `auto_20261010_211957` (STT, leerer Text), nicht mehr
`20260927_225918` (Ohr) und `auto_20261010_080842`. Die Zeile verfehlt also
an gehörten Labels, kein Labelfehler. C verfehlt FP/h wie vorab erwartet.

Was die Runde trotzdem zeigt: Bei den Fehltriggern der neuen Val-Tage und
den Geräuschen sind alle vier klar besser als v5 (6–11 statt 14, 0–1 statt
3). Bei den alten R5-Fehltriggern ist es kein einziger. Die Streuung je
Lauf ist wieder groß (FP/h voll 0,75 gegen 0,28, Timer 21 gegen 13).
Nach der Regel oben kein Deploy. Ob voll l2 trotz der Zeile ein Kandidat
ist, entscheidet Jochen.

Modelle: `~/wake-pakete/modelle/gaston_r7{voll,C}_l{1,2}/gaston/` (Live-Manifest
daneben), Quellen im Fablab `train_out/gaston_r7*_src`.

### Live-Versuch R7 voll l2 (seit 2026-10-31 18:08)

Jochens Entscheidung trotz verfehlter Schranke: die Daten sind besser
(Stopp-Labels korrigiert), alle vier Läufe zeigen weniger neue Fehltrigger.
Dagegen steht: voll l1 mit denselben Daten hatte FP/h 0,75, was l2 von l1
unterscheidet, ist Zufall. Rückweg: Bundle-Dateien aus `42797ef`.

Vergleichszahl v5, festgehalten VOR dem Versuch (`tools/wake_live_bilanz.py`,
nach `wake_triage --seit 8 --auch-trigger`), Woche 2026-10-24 bis 10-31 18:00:

| je Tag | v5 |
|---|---|
| Trigger echter Ruf | 7,1 (57) |
| Trigger Rauschen (Fehltrigger) | 2,5 (20, davon 13 per Ohr) |
| Trigger unklar | 1,25 (10) |
| Near-Miss echter Ruf (verpasst, STT) | 3,1 (25) |

Gelesen wird nach einer Woche dasselbe für l2, mit denselben Labelquellen
(die Ohr-Anteile vorher angleichen, sonst vergleicht man Labelquellen).
Mehr Fehltrigger am Tag als v5 → zurück auf v5.

**Ablauf der Auswertung (vorbereitet 2026-11-01, fällig ~2026-11-07 18:09):**

```bash
ow-venv/bin/python -m tools.wake_corpus sichern            # vor jedem Neustart ohnehin
ow-venv/bin/python -m tools.wake_triage --seit 8 --auch-trigger
# Ohr: Fehltrigger-Kandidaten der l2-Woche anhören (review_audio.py export
# --liste, Mikro vorher stumm), bis der Ohr-Anteil der Fehltrigger etwa dem
# von v5 entspricht (13 von 20). Urteile nach wake_review.jsonl, dann:
ow-venv/bin/python -m tools.wake_live_bilanz 2026-10-31T18:09 2026-11-07T18:09
```

Gelesen gegen die v5-Tabelle oben. Entscheidend ist nur „Trigger Rauschen je
Tag“ (v5 2,5): darüber → v5 zurück (`git checkout 42797ef --
models/wakewords/gaston/{gaston.tflite,gaston.onnx,gaston.onnx.data,manifest.yaml}`).
Echte Rufe je Tag und verpasste Rufe sind Zusatzinformation, keine Bedingung.
Achtung „je Tag“: das Werkzeug teilt durch Tage *mit Ereignissen*; bei einem
Tag ohne jedes Ereignis (verreist) von Hand auf 7 Tage umrechnen.

**Danach, wenn Jochen es so entscheidet: voll4 live.** Fertiges Bundle
`~/wake-pakete/bundle_voll4/gaston/` (vier tflite als Kopien, Manifest mit
`model:` als Liste und Kopf mit Messung und Rückweg; gegen die Messbundles
geprüft: 20 Studio-Takes, Score-Abweichung 0, Live-Engine lädt es):

```bash
ow-venv/bin/python -m tools.wake_corpus sichern
cd models/wakewords/gaston
git rm -q gaston.tflite gaston.onnx gaston.onnx.data
cp ~/wake-pakete/bundle_voll4/gaston/* .
git add gaston_r7voll_l1.tflite gaston_r7voll_l2.tflite \
        gaston_r7bvoll_l1.tflite gaston_r7bvoll_l2.tflite manifest.yaml
systemctl --user restart openclaw-voice-assist.service
journalctl --user -u openclaw-voice-assist.service | grep "Ensemble aus 4"
```

Dann eine neue Vergleichswoche ab dem Neustart, dieselbe Abbruchregel gegen
v5 (2,5 Fehltrigger/Tag), dieselbe Auswertung wie oben.

**Ergebnis (ausgewertet 2026-11-08).** Die 36 Trigger, die die STT als
rauschen/unklar führte, alle per Ohr gehört (`review: l2_woche_2026-11-08`):
22 echte Rufe, 13 Fehltrigger, 1 unklar. Vor dem Anhören sah l2 nach 3,4
Fehltriggern und halb so vielen echten Rufen aus; das war die STT.

| je Tag (7 Tage) | v5 | R7 l2 |
|---|---|---|
| Trigger echter Ruf | 7,3 (57) | 6,9 (48, 22 per Ohr) |
| Trigger Rauschen (Fehltrigger) | 2,6 (20, 13 per Ohr) | **1,9** (13, alle per Ohr) |
| Trigger unklar | 1,3 (10) | 0,1 (1) |
| Near-Miss echter Ruf (STT) | 3,2 (25) | 3,4 (24) |

Abbruchregel nicht erfüllt, l2 bleibt. Grenze der Aussage: bei v5 sind 7
der 20 Fehltrigger nur STT; wären sie alle echte Rufe, stünde v5 bei 1,7.
Besser ist l2 also nicht belegt, schlechter auch nicht. 6 der 13
Fehltrigger wurden per „Stopp“ abgebrochen.

### Schranke Anfangs-Maß (seit 2026-11-08)

Das Anfangs-Maß (Abschnitt „Anfangs-Maß statt Wortliste“) über alle 74
Trigger seit 2026-10-31 13:05 mit Labels:

| Grenze | echte Rufe verloren (von 53) | Fehlauslöser durch (16, 13 per Ohr) |
|---|---|---|
| −4 (Schatten) | 2 („Kasten.“ −5,05, „Das doch.“ −4,49) | 1 (STT-Label, „Gaston Marello.“ −0,02) |
| −5,5 … −8 | 0 | dieselbe 1 |

Die eine durchgelassene ist ein STT-Label mit „Gaston“ im Text, vermutlich
ein echter Ruf. Per Ohr: echte Rufe ≥ −5,05, Fehlauslöser ≤ −8,2 (offline
2026-10-31: bester Fehlauslöser −8,5). Gewählt −6,5, etwa die Mitte der
Lücke. Die alte Regel (Fläche oder Wort) hätte nur 5 der 13 Fehlauslöser der
l2-Woche verworfen; sie bleibt Log.

Umsetzung (`wake_pruefung.py`, `assistant.py`): die Aufnahme beginnt sofort,
Qwen rechnet parallel (Median 0,43 s, p90 0,72, max 1,27); „Ja?“ und
Aufnahme-Ende warten auf das Urteil, höchstens 2 s. Ausfall oder Frist →
durch. Trigger-Zeile und Wake-Clip werden erst nach dem Urteil geschrieben:
durch → `trigger` mit Block `schranke`, verworfen → `nearmiss`,
`failed_on: "anfang"`, `_nearmiss.wav`, Near-Miss-Schatten mit dem schon
Aufgenommenen als Anfang. Live-Probe 11:47–11:48: 4 Rufe (2 mit Pause, 2
durchgesprochen) durch, −0,01 bis −0,14, Wartezeit 0,29–0,55 s.

Zu beobachten: verworfene Fälle per Ohr prüfen (`failed_on: anfang` in
wake_triage), und ob die Grenze bei mehr Fehlauslösern hält.

**Bilanz nach 5 Tagen (2026-11-13, Ohr-Review Stapel S, 08.11. 22:23 bis
13.11. ~21:50):** 40 Trigger, per Ohr alle 40 echte Rufe, **0 Fehltrigger**
(v5-Woche 2,5/Tag, l2-Woche 1,7/Tag); echte Rufe 8,0/Tag. Im Raum fiel es
auch ohne Zahlen auf (aus dem Haushalt: „praktisch keiner mehr“). Verworfen hat die
Schranke 5:

| Zeit | Anfang | Qwen im Wake-Clip | Ohr |
|---|---|---|---|
| 10.11. 17:55 | −24,9 | „was dafür sorgt, dass man wenn man zu viel macht“ | Fehlauslöser |
| 10.11. 20:27 | −7,4 | „Gestern, du weißt schon, Zahlen etc.“ | Fehlauslöser |
| 11.11. 20:16 | −14,2 | „War bestimmt verstorben.“ | Fehlauslöser |
| 11.11. 20:31 | −19,1 | „Das Tor scheint dis.“ | **echter Ruf** |
| 11.11. 20:50 | −11,6 | „Wenn du Songs hast oder dann kommt ein Schuh.“ | unklar („Gaston“ im Satz, danach „Stopp Stopp“) |

Der verlorene Ruf wurde 13 s später wiederholt, kam durch und schaltete. Er
lag weit unter der Grenze, nicht an ihr: an −6,5 zu drehen hätte ihn nicht
gerettet, nur Fehlauslöser durchgelassen (der nächste lag bei −7,4). Die
Grenze bleibt. Was die Schranke bei einem verwaschenen Ruf kostet, ist eine
Wiederholung.

### Paralleles Training, Probelauf r7b (2026-10-31 18:15–19:12)

Erster Lauf von `wakeword_studio/train_runde.py`: dasselbe Paket und
dieselben zwei Rezepte wie Runde 7, je zwei Läufe, `--gpus 0,1
--augment-parallel 2 --weiche llm`. Zweck: Dauer und Streuung messen,
kein Deploy-Kandidat.

| Schritt | sequentiell (R7) | parallel (r7b) |
|---|---|---|
| augment je Rezept | ~28 min | 27,5 / 28,8 min, beide gleichzeitig |
| train je Lauf | ~11 min | 12,8–14,5 min, zwei gleichzeitig |
| ganze Runde (2 Rezepte × 2 Läufe) | ~100 min | **56 min** |

Zwei Augments nebeneinander bremsen sich nicht (je ein Kern). Zwei Trainings
nebeneinander kosten je 2–3 min mehr, vermutlich die DataLoader-Worker
(`cpu/2` je Training, also alle 12 Kerne). Container `llm` lief um 19:11:58
wieder, der fern-Timer daheim ebenso.

FP/h (3 Frames @0,35) gegen dieselben Rezepte in Runde 7:

| | voll l1 | voll l2 | C l1 | C l2 |
|---|---|---|---|---|
| Runde 7 | 0,75 | 0,28 | 1,22 | 0,65 |
| r7b | 0,56 | 0,75 | 0,37 | 0,19 |

Gleiche Daten, gleiches Rezept, FP/h zwischen 0,19 und 1,22. Die 0,28 des
live laufenden voll l2 ist also ein günstiger Zug, kein Merkmal des Rezepts;
Rezept C, in Runde 7 wegen FP/h verworfen, hat hier den besten Wert. Das
stützt die Ensemble-Idee („Streuung senken statt Glückslauf wählen“) und
spricht dagegen, eine Schranke an einem einzelnen Lauf zu entscheiden.
Die r7b-Modelle (`~/wakeword-studio/runden/r7b/` im Fablab) sind nicht mit
`wake_paket messen` gemessen.

### Ensemble: Score-Mittel statt Glückslauf (2026-10-31 20:30)

Frage (Jochen, nach den Streuungszahlen oben): nimmt das Mitteln mehrerer Läufe
die Streuung weg, ohne schlechter zu werden? Kein neues Training: die acht
Läufe von Runde 7 und r7b (je vier voll und C, gleiche Daten). Gemittelt wird
der Score je Frame (`wakeword_studio/scoring.py`, Manifest mit `model:` als
Liste); Gewichte lassen sich nicht mitteln, die Läufe haben keinen gemeinsamen
Start. Gegenprobe: ein Modell mit sich selbst gemittelt scort exakt wie
einzeln (Test `tests/test_scoring_ensemble.py`). Zum Zeitpunkt der Messung
nur im Scorer; die Live-Engine kann es seit dem Nachtrag unten.

FP/h generisch (3 Frames @0,35) über alle Teilmengen eines Rezepts:

| | Einzeln (4) | Zweier (6) | Dreier (4) | alle vier |
|---|---|---|---|---|
| voll | 0,28–0,75, Median 0,66 | 0,47–0,75 | 0,37–0,56 | **0,47** |
| C | 0,19–1,22, Median 0,51 | 0,28–0,75 | 0,47–0,75 | **0,56** |

Alle acht gemittelt: 0,37. Das Mittel nimmt die Ausreißer weg und landet
etwa beim Median, nicht beim besten Lauf.

Gegen das R7-Paket, Live-Gate, Schranke von Runde 7 (unverändert):

| Validierung | v5 | live: voll l2 (R7) | voll4 | C4 | alle8 | muss |
|---|---|---|---|---|---|---|
| `positive_timer` (27) | 10 | 13 | 16 | 13 | 11 | ≥ 10 |
| echte Rufe R5-Val (130) | 116 | 121 | 122 | 120 | 121 | ≥ 114 |
| Fehltrigger R5-Val (16 + 25) | 11 | **12** | 9 | **13** | 10 | ≤ 11 |
| Studio-Takes (20) | 19 | 19 | 18 | **17** | **17** | ≥ 18 |
| FP/h generisch | 0,09 | 0,28 | 0,47 | **0,56** | 0,37 | ≤ 0,5 |
| echte Rufe neue Val-Tage (115) | 105 | 105 | 107 | 103 | 106 | ≥ 103 |
| Fehltrigger neue Val-Tage (14) | 14 | 7 | 6 | 6 | 5 | ≤ 14 |
| `negative_geraeusch` (3) | 3 | 0 | 0 | 1 | 1 | ≤ 1 |

**voll4 besteht alle acht Zeilen**, als einziger gemessener Kandidat der
Runde ohne Auswahl unter Läufen. C4 verfehlt Fehltrigger und FP/h, alle8 die
Studio-Takes um einen. Paare zum Vergleich: voll R7 l1+l2 Fehltrigger R5 12,
FP/h 0,56; voll r7b l1+l2 Fehltrigger 8, FP/h 0,75 — zwei Läufe mitteln
reicht nicht.

Einzeln gemessen (r7b, neue Streuungsdaten): voll l1 / l2 / C l1 / C l2 —
Fehltrigger R5 11 / 10 / 11 / 16, FP/h 0,56 / 0,75 / 0,37 / 0,19, Studio 19 /
20 / 18 / 17. **C r7b l1 besteht ebenfalls alle Zeilen** — ein Einzellauf von
acht, genau der Glückslauf, vor dem die Regel warnt.

Ehrliche Grenzen: fünf Ensembles gemessen, voll4 besteht; das ist eine milde
Auswahl, aber nicht unter Läufen, sondern zwischen „alle Läufe eines Rezepts“
der beiden Rezepte (voll war vorab das Rezept des Live-Versuchs). FP/h 0,47
liegt knapp unter der Grenze und klar über v5 (0,09). Live kostet ein
Ensemble vier Modell-Köpfe statt einem (Merkmale nur einmal); die Engine
müsste dafür `model:` als Liste lernen. Entscheidung offen (Jochen), der
Live-Versuch voll l2 läuft unverändert weiter.

Bundles: `~/wake-pakete/modelle/ens_{voll4,C4,alle8,vollR7,vollR7b}/gaston/`
(Symlinks auf die Einzelmodelle), FP/h-Rechnung `ensemble_fph.json` im Fablab.

**Nachtrag 21:30: die Live-Engine kann Ensembles** (Jochen: „bau die Engine
jetzt schon um“, damit voll4 nach der l2-Woche startklar ist). Steht unter
`model:` im Manifest eine Liste, lädt `OpenWakewordEngine` alle Köpfe in ein
`Model` und mittelt je Frame; Gate-Parameter gelten auf dem Mittel, wie in der
Messung. Engine und Scorer teilen sich jetzt `_resolve_modelle`, die Messung
rechnet also genau wie live. Kosten auf dem Assistenz-Rechner: 2,66 → 2,77 ms
je 80-ms-Frame (60 s Rauschen, gaston gegen voll4). Gegenprobe: Köpfe a und b
aus derselben Datei sind bitgleich; zwei frisch geladene Instanzen weichen in
den Aufwärm-Frames um bis 1,5e-4 voneinander ab, auch ohne Ensemble. Live
geschaltet ist nichts, das Bundle bleibt voll l2.

### Bilanz 13.11.–06.12. und voll4 gegen l2 auf frischen Clips (2026-12-06)

Live: R7 voll l2, Anfangs-Schranke −6,5, Pegel-Gate 400. Ohr-Review
`bilanz_2026-12-06` (60 Urteile): 121 Trigger, davon **1 kein Ruf** (Jochens
eigene Stimme, Anfang −5,3), die übrigen echte Rufe (11 gehört, Rest nach
Qwen-Transkript der Folgeaufnahme) — 0,04 Fehltrigger/Tag. Die Schranke
verwarf seit 22.11. 38, alle zu Recht. Etwa 28 Rufe brauchten eine
Wiederholung (Selbst-Labels), meist `min_hits`/`min_peak`.

**Pegel-Gate 400 → 200** (Jochen): von 105 `min_rms`-Near-Misses hätte die
Schranke 95 verworfen; die 10 übrigen waren nach Ohr 8 echte Rufe (leise
Nachtrufe, RMS 224–399) und 2 kein Ruf. Begründung im Docstring von
`tools/wake_rms_replay.py`.

**voll4 gegen l2**, gepaart auf allen archivierten Wake-/Near-Miss-Clips
seit 13.11. 21:50 (nach dem R7-Training, also frisch), Scorer aus
`wakeword_studio/scoring.py` (Skript im Scratchpad, nicht im Repo):

| | Clips | l2 löst aus | voll4 löst aus |
|---|---|---|---|
| echte Rufe (Ohr, Selbst-Label, Trigger nach Transkript) | 165 | 158 | 156 |
| kein Ruf nach Ohr | 61 | 61 | 49 |
| übrige Near-Misses (STT-Label oder ohne) | 1434 | 594 | 497 |

Bei den Rufen unterscheiden sich 6: 2 nur voll4, 4 nur l2 (McNemar nicht
signifikant). voll4 ist also **vorsichtiger**: etwa ein Fünftel weniger
Auslöser auf Nicht-Rufen, bei den Rufen kein Gewinn. Genau die Fehltrigger
fängt aber seit 2026-11-08 die Schranke ab; der Engpass ist der Recall.
**Deshalb voll4 nicht live** (Vorschlag an Jochen). Grenze der Messung: der
Clip-Scorer ist großzügiger als live (keine `min_peak_short`-Stufe, mehrere
Frame-Lagen): von 44 live verpassten Rufen löst l2 offline 37 aus. Für eine
Recall-Frage taugt er deshalb nur als grober Vergleich.

### Paket Runde 8 (2026-12-06): echte Rufe seit 01.11., Vorrunde R7

`~/wake-pakete/gaston_r8_paket`, `wake_paket bauen --vorrunde gaston_r7_paket
--neu-ab 20261101`, Seed 20260916, Val-Anteil 0,3. Erste Runde, deren
Vorrunde selbst mit `bauen` entstand: das Werkzeug brach dabei mit KeyError
ab (R7 trug kein `val_tage`), und die R5-Val-Tage wären ins Training
gerutscht. Jetzt bleiben alle eingefrorenen Tage draußen, die Val-Gruppen von
R5 stehen in `val_frueher/`, die von R7 in `val_vorrunde/`.

| | R7 | R8 |
|---|---|---|
| train/positive | 440 | 531 (146 Ohr, 359 Selbst, 26 Timer) |
| train/negative | 289 | 769 (433 neue Auto-Negative, 189 aus R7, 147 gelabelt) |
| val/positive (neu) | 115 | 58 |
| val/negative (neu, l2-Trigger) | 14 | 21 |
| val/positive_zweifel (nicht trainiert) | 81 | 131 (44 Ohr, 87 Selbst) |
| Val-Tage neu / Train-Tage neu | 7 / 14 | 10 / 24 |

Vorher-Zahl (`wake_paket messen`, ausgelöst / n), l2 live und voll4
(Ensemble, nicht live):

| Gruppe | n | l2 | voll4 |
|---|---|---|---|
| val_frueher/positive (R5-Rufe) | 130 | 121 | 122 |
| val_frueher/positive_timer (flüssige Sätze) | 27 | 13 | 16 |
| val_frueher/positive_studio | 20 | 19 | 18 |
| val_frueher/negative + negative_auto | 41 | 12 | 9 |
| val_vorrunde/positive (R7-Rufe) | 115 | 105 | 107 |
| val_vorrunde/negative | 14 | 7 | 6 |
| val_vorrunde/negative_geraeusch | 3 | 0 | 0 |
| val/positive (neue Rufe) | 58 | 50 | 53 |
| val/negative (l2-Trigger, nach Ohr/Schranke kein Ruf) | 21 | 21 | 18 |
| val/negative_geraeusch | 5 | 5 | 4 |
| val/negative_auto | 187 | 99 | 77 |
| val/positive_zweifel | 131 | 105 | 102 |
| val_vorrunde/positive_zweifel | 81 | 66 | 63 |

Die l2-Zahlen auf `val_frueher` und `val_vorrunde` sind dieselben wie in der
R7-Ergebnistabelle (121, 13, 19, 12, 105, 7, 0): die Messung ist
reproduzierbar. Training erst nach dem Umbau der Fablab-GPU, Schranke vorher
mit Jochen.

## Nachtraining Runde 8 — Schranke, formuliert VOR dem Training (2026-12-06)

Jochen hat den Entwurf angenommen („hört sich gut an, kann ich so aber nicht
wirklich beurteilen“) und die Wahl der Rezepte an Claude gegeben. Ziel der
Runde ist Recall, daher verlangt die erste Zeile einen Gewinn, die übrigen
nur, dass nichts schlechter wird.

| Validierung | l2 (Vorher) | Kandidat muss |
|---|---|---|
| **echte Rufe neue Val-Tage `val/positive` (58)** | 50 | **≥ 52** |
| echte Rufe R7-Val `val_vorrunde/positive` (115) | 105 | ≥ 103 |
| echte Rufe R5-Val `val_frueher/positive` (130) | 121 | ≥ 119 |
| flüssige Sätze `positive_timer` (27) | 13 | ≥ 12 |
| Studio-Takes (20) | 19 | ≥ 18 |
| Fehltrigger R5-Val (16 + 25) | 12 | ≤ 12 |
| Fehltrigger R7-Val `val_vorrunde/negative` (14) | 7 | ≤ 8 |
| Geräusche (3 + 5) | 5 | ≤ 5 |
| FP/h generisch (`eval_debounce.py`) | 0,28 | ≤ 0,5 |

Nur gelesen: `val/negative` (l2-Trigger, 21/21), `negative_auto`,
`positive_zweifel`, `umgelabelt_positiv`, `positive_auto`.

+2 bei 58 Rufen liegt nahe an der Streuung zwischen Läufen. Deshalb zählt ein
Rezept nur, wenn **beide Läufe oder ihr Ensemble** (Score-Mittel, wählt
nichts aus) die Schranke halten; ein einzelner bestandener Lauf ist kein
Deploy-Grund. Grenze: der Clip-Scorer ist beim Recall großzügiger als live.

Rezepte (Claude, im Auftrag): je 2 Läufe.
- **voll**: alles aus `train/` (531 Positive, 769 Negative).
- **voll_z**: dazu die 44 per Ohr gelabelten Rufe aus `val/positive_zweifel`
  (STT hört im 1,8-s-Schnitt kein Gaston). Grund: der Engpass sind leise,
  schwierige Rufe, und genau die filtert die Zweifel-Regel heraus. Die
  87 Selbst-Labels dort bleiben draußen (ungehört). Für voll_z ist
  `val/positive_zweifel` nicht mehr ungesehen.

Vor dem Training: Ohr-Stichprobe der 433 neuen Auto-Negativen (Jochen).
Trainiert wird erst nach dem Umbau der Fablab-GPU.

Ohr-Stichprobe der Auto-Negativen (2026-12-06 abends): 40 zufällig aus den
433 neuen (Seed 20261206; 20 min_hits, 16 min_peak, 2 min_rms, 2 umgebung),
Jochen hat alle gehört: **40 von 40 kein Ruf** („ist eindeutig“). Bei 0/40
liegt der Anteil echter Rufe unter den 433 mit 95 % unter ~7 %; die Regel
bleibt, das Paket bleibt unverändert (die 40 tragen jetzt Ohr-Labels,
`review: r8_auto_2026-12-06`). Damit ist R8 trainingsbereit; es wartet auf
die Fablab-GPU.

### Ergebnis Runde 8 (2026-12-07) — kein Rezept hält die Schranke

Trainiert 2026-12-06 23:46 bis 2026-12-07 01:08 im Fablab, nur GPU1 (GPU0
gehört seit dem Umbau llm2). Gemessen mit `wake_paket messen` (Live-Gate
0,35 / 2 Frames / Spitze 0,7) und FP/h generisch (3 Frames @0,35, gleiche
Rechnung wie `train_runde.py`; die Einzelwerte stimmen überein). Ensemble =
Score-Mittel. **Drei Ensembles verglichen**: je Rezept und alle vier Läufe.

| Validierung | l2 | muss | voll l1 | voll l2 | voll_z l1 | voll_z l2 | Ens voll | Ens voll_z | Ens alle 4 |
|---|---|---|---|---|---|---|---|---|---|
| neue Rufe (58) | 50 | ≥ 52 | 55 | 53 | 53 | 57 | 54 | 54 | 54 |
| R7-Rufe (115) | 105 | ≥ 103 | 110 | 109 | 106 | 112 | 109 | 110 | 109 |
| R5-Rufe (130) | 121 | ≥ 119 | 123 | 123 | 119 | 123 | 123 | 123 | 122 |
| Timer (27) | 13 | ≥ 12 | 23 | 21 | 13 | 18 | 21 | 14 | 15 |
| Studio (20) | 19 | ≥ 18 | 19 | 20 | 20 | 20 | 20 | 20 | 20 |
| FT R5 (16 + 25) | 12 | ≤ 12 | 10 | 10 | 11 | 9 | 9 | 10 | 8 |
| FT R7 (14) | 7 | ≤ 8 | 6 | 6 | 7 | **11** | 7 | **9** | 8 |
| Geräusche (3 + 5) | 5 | ≤ 5 | 5 | 4 | 5 | **6** | 5 | 5 | 4 |
| FP/h | 0,28 | ≤ 0,5 | **0,75** | **0,56** | 0,37 | **0,75** | **0,75** | **0,75** | 0,47 |

Nur gelesen: `val/negative_auto` (187) l2 99 → 62–80 bei allen Kandidaten;
`val/positive_zweifel` (131) l2 105 → 103–116 (für voll_z nicht ungesehen).

- **voll**: beide Läufe und das Ensemble verfehlen nur FP/h, alles andere
  hält, Recall deutlich besser (Timer 13 → 21–23). Nicht bestanden.
- **voll_z**: l1 hält alles, l2 verfehlt FT R7, Geräusche und FP/h, das
  Ensemble FT R7 und FP/h. Nach der Regel nicht bestanden; l1 allein wäre
  Glückspicken.
- **Ensemble aller vier** hält jede Zeile (FT R7 genau auf der Grenze 8,
  FP/h 0,47). Es wählt nichts aus, stand aber **nicht** in der vorab
  formulierten Regel (die sprach von einem Rezept) und ist eines von drei
  verglichenen Ensembles. Ein Kandidat, kein Ergebnis.

Recall gewinnt jeder Kandidat; was alle verfehlt, ist FP/h auf dem
generischen Set (0,28 → 0,37–0,75). Entscheidung über Deploy oder Live-Versuch:
Jochen.

### Live-Versuch Ensemble aller vier R8-Läufe (ab 2026-12-07, Jochen)

Jochen: „ja gerne den live-versuch“. Festgelegt **vor** dem Umschalten:

Vergleich l2, `wake_live_bilanz 2026-11-13T21:50 2026-12-07T22:00`
(25 Tage, Anfangs-Schranke −6,5; Pegel-Gate erst ab 06.12. auf 200):

| je Tag | l2 |
|---|---|
| Trigger gesamt (nach Schranke) | 5,3 (132) |
| Trigger kein Ruf (Ohr, Bilanz 06.12.) | 0,04 (1 in 121) |
| Near-Miss echter Ruf (Wiederholung nötig) | 1,84 (46) |

- **Abbruch:** 3 oder mehr Trigger, die nach Ohr kein Ruf waren, in den
  ersten 7 Tagen → l2 zurück. l2 hatte 1 in 25 Tagen; das Ensemble darf
  mehr, die Schranke fängt den Großteil ab, aber nicht unbegrenzt.
- **Ziel (Zusatzinformation, keine Bedingung):** weniger Near-Miss echter
  Ruf je Tag als 1,84, bei gleich vielen echten Rufen im Haus.
- Gate-Parameter unverändert. Auswertung nach 7 Tagen: frische Triage,
  Ohr-Review der Trigger ohne klares Transkript, dann `wake_live_bilanz` ab
  dem Neustart.
- Rückweg l2: `git checkout 3a45763 --
  models/wakewords/gaston/{gaston.tflite,gaston.onnx,gaston.onnx.data,manifest.yaml}`,
  die vier `gaston_r8*.tflite` entfernen, Korpus sichern, Neustart.

#### Ergebnis (Auswertung 2026-12-19, 07.12. 22:15 – 19.12. ~18:00, 11,8 Tage)

Frische Triage (`wake_triage --seit 13 --auch-trigger`), dann nur gehört,
was das Transkript des Turns nicht klärt (Review `ensemble_2026-12-19`,
8 Clips, nach Wichtigkeit gruppiert):

| je Tag | l2 (25 Tage) | Ensemble (11,8 Tage) |
|---|---|---|
| Trigger gesamt (nach Schranke) | 5,3 | 5,2 (61) |
| Trigger kein Ruf (Ohr) | 0,04 (1) | 0,17 (2: 13.12. 22:55, 19.12. 15:49; dazu 1 unklar 19.12. 15:25) |
| Near-Miss echter Ruf (STT-Triage) | 1,84 | 0,93 (11) |

- 58 der 61 Trigger echte Rufe: 53 nach Transkript des Turns
  („Gaston, stell einen Timer …“, „Das Lied gefällt mir.“), 2 gehört
  (09.12. 00:37 geflüstertes „Gaston, gute Nacht“, STT „Guten Abend“;
  13.12. 09:35 Petra, danach nichts).
- **Abbruchregel nicht erreicht:** in den ersten 7 Tagen 1 Fehltrigger nach
  Ohr, über die ganze Zeit 2. Das Ensemble bleibt.
- Preis gegen l2: etwa viermal so viele Fehltrigger je Tag (2 statt
  rechnerisch 0,5 in derselben Zeit), beide in Gesprächen am Tisch
  (Anfangs-Maß −5,1 und −5,6, knapp über der Grenze −6,5). Gewinn: halb so
  viele Rufe, die wiederholt werden müssen.
- Schranke: 3 verworfene Rufe mit Wiederholung binnen 20 s gehört — 2 echte
  Rufe (18.12. 01:21 „Gaston, gute Nacht“, Anfang −9,5; 19.12. 17:36,
  −12,2), 1 kein Ruf (15.12. 08:20 „das kommt davon“). Die übrigen 56
  Verwerfungen nicht gehört (keine Wiederholung, Anfang −13 bis −28, STT
  ohne „Gaston“).
- Jochens Beobachtung: der geflüsterte Nachtruf ist sehr leise
  (wake_rms 348 bei Raum 35), obwohl es still war.

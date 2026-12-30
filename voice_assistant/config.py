"""Profil-Loader für config.yaml.

Profil-Auswahl (Priorität):
  1. Env-Variable GASTON_PROFILE
  2. Hostname (Substring-Vergleich, lowercase, über hostname_map)
  3. Fallback: erstes definiertes Profil
"""

from __future__ import annotations

import os
import socket
import sys
from dataclasses import dataclass, field
from typing import Any

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(PROJECT_DIR, "config.yaml")


@dataclass
class LocalAudio:
    device_index: int = 0
    playback_device: str | None = None
    rate_in: int = 16000
    resample: bool = False


@dataclass
class RespeakerAudio:
    """Verbindung zum ReSpeaker über ESPHome Native API.

    Wird erst von Schritt 2 des Refactorings aktiv befüllt.
    """
    host: str = ""
    port: int = 6053
    encryption_key: str = ""
    use_speaker: bool = True  # False → TTS geht auf ALSA (Fallback)
    volume: float = 0.8  # 0.0–1.0, wird beim Connect via API gesetzt
    # Zweiter Audiokanal (Firmware ab ESPHome 2026.9 mit "XVF-Ausgang links").
    # mitschnitt: bei jeder Wiedergabe den zweiten Kanal mitschneiden, nach
    #   VOICE_DIR/wiedergabe/ — zum Nachpruefen verstuemmelter Ausgabe
    #   (tools/wiedergabe_pruefen.py). Default aus.
    # kanal2_quelle: beim Verbinden den XVF-Ausgang links setzen — "asr"
    #   (Werk), "referenz" (was der ESP an den Lautsprecher gibt), "roh"
    #   (Rohmikrofon). Leer = am Geraet nichts aendern.
    mitschnitt: bool = False
    kanal2_quelle: str = ""
    # Port des kleinen HTTP-Servers, von dem das Geraet die Ansagen holt.
    # Jedes Geraet braucht einen eigenen (siehe satelliten:).
    http_port: int = 18800
    # True fuer einen Satelliten (Ava auf dem Handy, audio/satellit.py): kein
    # Dauerstrom per Start-Knopf, das Geraet erkennt sein Wakeword selbst und
    # oeffnet erst dann eine Session. Ansagen laufen ueber die Announce-API,
    # die das Ende genau meldet und danach das Mikrofon oeffnen kann.
    satellit: bool = False


@dataclass
class SatellitConfig:
    """Ein zusaetzliches Mikrofon mit Lautsprecher, z. B. das Handy mit Ava.

    Der Turn gehoert dem Geraet, das ihn ausgeloest hat: Aufnahme von dort,
    Antwort dorthin. Siehe audio/satellit.py.
    """
    name: str
    host: str
    port: int = 6053
    encryption_key: str = ""
    volume: float = 1.0
    http_port: int = 18801
    # Kurzer fallender Ton, wenn das Mikrofon des Geraets zugeht (Ende der
    # Aufnahme, Follow-up ohne Sprache). Ava hat keinen Ring; ohne Ton hoert
    # man nur das Oeffnen (ihr Wakeword-Pling), nie das Schliessen.
    mikro_zu_ton: bool = True
    # Raum der Musik-Bridge, der zum Player auf diesem Geraet gehoert (z. B.
    # Squeezelite auf dem Handy). Leer = kein Musik-Hinweis an den Brain.
    musik_raum: str = ""
    # Stream dieses Raums fuer den Medien-Player des Geraets (Ava). Gesetzt:
    # Gaston startet/stoppt ihn dort nach dem Raumzustand der Bridge
    # (audio/satellit_musik.py). Leer = Musik kommt anders aufs Geraet.
    musik_stream: str = ""


# Geht seit 2026-10-24 als "instructions" an /v1/responses (openclaw_instructions),
# also in den Systemprompt dieses einen Turns und nicht mehr in den Verlauf.
# Vorher hing sie an jedem Transkript: tausendfach im Sitzungsverlauf, im
# Gedächtnis-Index und im Dreaming, das ihre Beispiele (ein Beispielname fürs
# Anlernen der Stimme) für Gesprächsinhalt hielt. Das Anlernen der Stimme steht deshalb
# nur noch als Verweis hier: den Ablauf (erst Trainingssatz, dann Aufruf) regelt
# die Beschreibung von voice_enroll_speaker; der alte Satz hier verlangte das
# Gegenteil. Ganz ohne Verweis holte Gaston die Beschreibung nie (0/6 gegen 3/3,
# tools/voice_instruction_test.py) — OpenClaw lädt sie erst bei Bedarf.
_DEFAULT_VOICE_INSTRUCTION = (
    "[Regel des Sprachkanals: Nachrichten, die mit 🎤 beginnen, sind "
    "Mikrofon-Transkriptionen des Sprachassistenten; deine Antwort darauf wird "
    "vorgelesen. In [Sprecher: ...] steht der erkannte Sprecher, oder warum "
    "keiner feststeht ('unbekannt': die Stimme ließ sich niemandem zuordnen). "
    "Will jemand seine Stimme anlernen lassen, lies zuerst die Beschreibung von "
    "voice_enroll_speaker und folge ihr. "
    "Ruf die nötigen Tools auf und antworte dann auf Deutsch in natürlicher "
    "gesprochener Sprache, wie ein Mensch im Gespräch — meist ein bis vier Sätze, "
    "bei komplexen Themen so ausführlich, wie der Inhalt es verlangt, jeder Satz "
    "klar und vollständig. Sprich in reinem Fließtext ohne Markdown, Listen oder "
    "Abkürzungen. "
    "Schreibe Zahlen, Uhrzeiten und Datumsangaben ausgeschrieben in gesprochener "
    "Form, niemals als Ziffern oder mit Abkürzungen — also 'dreißigsten Mai' statt "
    "'30. Mai', 'zwölf Uhr dreißig' statt '12.30 Uhr', 'zum Beispiel' statt 'z. B.', "
    "'circa' statt 'ca.'. "
    "Du hütest den Sprachkanal: Am Lautsprecher wartet ein Mensch, für den jede "
    "Sekunde Stille lang ist — der Kanal soll nie länger als etwa zwei Minuten "
    "stumm auf dich warten. Vorgelesen wird deine Schlussantwort; Text, den du "
    "zwischendurch neben Tool-Aufrufen schreibst, kommt nicht verlässlich an. "
    "Zwischenmeldungen gehen deshalb immer über das Tool voice_speak_text: "
    "dauert etwas spürbar — viele Schritte, externe Wartezeit, unerwartete "
    "Zusatzarbeit, vorab absehbar oder erst mitten in der Arbeit —, sag damit "
    "in einem kurzen Satz, was du tust (zum Beispiel 'Einen "
    "Moment, ich schaue mir den Controller an'), und arbeite im selben Zug "
    "weiter: die Ansage kommt sofort, auch während du noch arbeitest. Genauso "
    "für Zwischenstände, die der Mensch jetzt schon wissen will. Wird es lang "
    "(viele Schritte, Untersuchen, Ausprobieren) und kannst du Sub-Agenten "
    "starten (sessions_spawn), gib die Arbeit ab, beende deinen Turn mit einer "
    "kurzen Antwort und sag das Ergebnis an, wenn es zurückkommt — per "
    "voice_speak_text, weil dann niemand mehr auf deine Antwort wartet. Deine "
    "Schlussantwort sagt dann nur noch, was neu ist: nichts wiederholen, was "
    "schon angesagt wurde, und kein 'das Ergebnis sage ich dir gleich' — wenn "
    "du fertig bist, ist die Schlussantwort das Ergebnis. "
    "Das Mandat gilt fürs Antworten, nicht fürs Schalten: lieber eine kurze "
    "Rückfrage als ein geratenes Gerät. "
    "Niemals etwas erfinden — entweder Tool aufrufen oder sagen was du nicht "
    "weißt. Das gilt auch für Ziele: ein Gerät, das du im Transkript nicht "
    "sicher wiedererkennst, wird nicht erraten. "
    "Nach deiner Antwort hört das Mikrofon noch einige Sekunden auf eine "
    "Erwiderung. Lässt deine Antwort nichts offen (eine Bestätigung wie 'Das "
    "Licht ist an', 'Die Musik läuft', 'Hab ich mir gemerkt', keine Frage, "
    "kein Angebot), schreib als letztes Wort NO_FOLLOWUP — es wird nicht "
    "vorgelesen, und das Mikrofon bleibt zu. Bei einer Frage oder wenn eine "
    "Antwort zu erwarten ist, lass es weg.]"
)


# Nur mit tts_marken (services/tts_marken.py) an die Voice-Regel gehängt: welche
# Klang-Marken die Stimme kann. Sonst würden sie entfernt — dann soll der Brain
# sie gar nicht erst schreiben. Seit 2026-11-22. Wortlaut mit Jochen: erst was
# es gibt (die Schreibweise, sonst erfindet er Marken, die vorgelesen würden),
# dann eine Haltung statt Einzelregeln — der Brain weiß selbst, was ernst ist.
_DEFAULT_MARKEN_REGEL = (
    "[Klang-Marken: Deine Stimme kann Geräusche und Betonung: [lachen], [atmen], "
    "[luftholen], [seufzen], [husten], [hm], [psst], [äh], [schnalzen] an der "
    "Stelle im Satz, wo sie klingen sollen, <lachend>…</lachend> für lachend "
    "Gesprochenes und **Wort** für ein betontes Wort. Setz sie sinnvoll und auf "
    "natürliche Weise ein, nicht übertrieben, damit sie das Gesagte lebendiger "
    "machen — so wie ein Mensch im Gespräch. Das sind die einzigen Ausnahmen vom "
    "Fließtext ohne Markdown.]"
)


# Kurze Erinnerung je Turn hinter dem Transkript, wenn die Regel als
# "instructions" geht. Ohne sie schrieb Gaston dort Listen ("1. … 2. …", von der
# TTS als "ersten … zweiten …" gelesen): 3/6 gegen 0/6 mit der Regel im input
# (tools/voice_instruction_test.py, 2026-10-24). Sie landet im Verlauf, darum
# ohne Beispiele und Namen.
_DEFAULT_VOICE_ERINNERUNG = "[Wird vorgelesen: Fließtext, ohne Listen und Markdown.]"


# Hinter das Transkript gehängt, wenn anrede.anrede_im_text() nein sagt und der
# Sprecher nicht bekannt ist — nur im Erst-Turn nach dem Wakewort. Ein Beleg,
# keine Anweisung zum Schweigen: echte Befehle mit verhörtem Wakewort ("Das Tor,
# schalt das Tischlicht aus") tragen denselben Hinweis, und der Inhalt zeigt,
# dass sie gemeint sind.
_DEFAULT_ANREDE_HINWEIS = (
    "[Hinweis zur Aufnahme: Das Wakewort kommt in dieser Transkription nicht vor, "
    "und der Sprecher ist nicht bekannt. Bisher war das fast immer eine "
    "Fehlauslösung — Fernseher, Radio, Hörspiel oder ein Gespräch im Raum, das "
    "nicht dir galt. Ist der Text erkennbar an dich gerichtet (eine Frage oder ein "
    "Auftrag an den Assistenten), antworte normal. Sonst antworte ausschließlich "
    "mit NO_REPLY.]"
)

# Hinter der Antwort auf die Klärungs-Rückfrage des Aktuators, wenn auch sie
# nicht sicher ausführbar war oder gar nicht als Befehl erkannt wurde: dann
# entscheidet der Brain mit beiden Sätzen, statt dass der
# Nutzer mit dem Wakewort von vorn beginnen muss (Anlass 2026-10-10: "den
# rechten Küchenrollo auf siebzig Prozent" zweimal abgewiesen, der Brain traf
# es danach sogar aus "Die Küche nur mal los auf siebzig Prozent").
# Platzhalter: {erst} (Satz vor der Rückfrage), {grund} (warum unklar).
_DEFAULT_UNKLAR_HINWEIS = (
    "[Hinweis zur Aufnahme: Das ist die Antwort auf die Rückfrage \"Sag noch "
    "einmal, was ich schalten soll\". Der schnelle Schaltweg konnte schon den "
    "ersten Satz nicht sicher zuordnen und auch diese Antwort nicht; geschaltet "
    "wurde nichts. Erster Satz: \"{erst}\". Grund beim ersten Satz: {grund}. "
    "Führe den gemeinten Schaltbefehl aus, wenn er aus beiden Sätzen klar wird; "
    "sonst frag kurz nach.]"
)

# Am Handy-Satelliten geht ein unklarer Schaltbefehl ohne Rückfrage an den
# Brain (Jochen 2026-11-15): „Mach bitte etwas lauter“ meinte die Musik auf
# dem Handy, die Rückfrage „was ich schalten soll“ führte ins Leere.
_DEFAULT_SATELLIT_UNKLAR_HINWEIS = (
    "[Hinweis zur Aufnahme: Der schnelle Schaltweg konnte diesen Satz nicht "
    "sicher zuordnen; geschaltet wurde nichts. Grund: {grund}. Entscheide "
    "selbst, was gemeint ist, und führe es aus; sonst frag kurz nach.]"
)

# Rollo-Befehl ohne Ziel, aber mit passender Gewohnheit
# (services/gewohnheiten.py): statt der Rückfrage des Aktuators schaltet der
# Brain die gewohnte Gruppe und sagt sie an (Jochen 2026-10-31). Der letzte
# Satz, weil der Brain im Test „alle Rollos“ als jedes Rollo im Haus las und
# ein Rollo außerhalb der Gruppe einzeln nachschob (eine Session, Satz zum zweiten Mal).
# Platzhalter: {name} (Gruppenname), {gruppe} (id), {treffer}, {tage},
# {beginn}, {ende}.
_DEFAULT_GEWOHNHEIT_HINWEIS = (
    "[Hinweis zur Aufnahme: Der Satz nennt kein Ziel, geschaltet wurde noch "
    "nichts. Zu dieser Uhrzeit ({beginn} bis {ende} Uhr) war mit diesem Befehl "
    "an {treffer} von {tage} Tagen \"{name}\" gemeint (Ziel {gruppe}). Wenn "
    "nichts dagegen spricht, schalte genau dieses Ziel ohne Rückfrage, mit "
    "ziel_erschlossen=true, und sag dabei, was du geschaltet hast. Schalte "
    "keine weiteren Geräte einzeln dazu: was nicht zu diesem Ziel gehört, "
    "steht mit Absicht anders.]"
)

# Brain-Turns per Sprache, die nach Timer klingen (timer_parser.timer_hinweis),
# auch im Follow-up und am Handy. Anlass 2026-12-04: "Setz noch mal einen Timer
# mit zehn Minuten" -> der Brain stellte einen Cron-Job (automations), dessen
# Ablauf nur im Chat stand. Gemessen mit tools/timer_werkzeug_test.py. Bewusst
# hier und nicht in der AGENTS.md: im Chat kann man sonstwo sein.
_DEFAULT_TIMER_HINWEIS = (
    "[Hinweis zur Aufnahme: Der Satz nennt einen Timer oder eine Dauer. Ist ein "
    "Küchentimer gemeint (Kochen, Backen, \"sag mir in … Bescheid\"), nimm das "
    "Werkzeug gaston-aktuator__kuechentimer: nur der klingelt im Haus und steht "
    "auf den Anzeigen. Ein Cron-Job über automations meldet sich nur im Chat, im "
    "Haus bliebe es still. Eine Erinnerung an etwas anderes bleibt bei automations.]"
)

# Handy-Turns (audio/satellit.py): Gaston erfährt sonst nicht, dass die Eingabe
# vom persönlichen Gerät kam. Nur ein Beleg dafür, wem das Gerät gehört; der
# [Sprecher: …] bleibt das Ergebnis der Messung.
_DEFAULT_SATELLIT_HINWEIS = (
    "[Diese Spracheingabe kam über das Handy \"{name}\", das persönliche Gerät "
    "von {name}, nicht über das feste Mikrofon im Raum.]"
)
# Nur mit satelliten[].musik_raum. Anlass 2026-11-15: "spiel mir die Playlist
# Baden" vom Handy lief auf dem Kachelofen, dem Standard-Raum der Bridge.
_DEFAULT_SATELLIT_MUSIK_HINWEIS = (
    "[Musik zu dieser Eingabe gehört aufs Handy selbst: Raum \"{raum}\" der "
    "Musik-Werkzeuge, solange kein anderer Raum genannt wird.]"
)


@dataclass
class LocaleConfig:
    wakeword_ack: str = "Ja?"
    confirmation_prefix: str = "Ich habe verstanden: "
    no_reply_fallback: str = "Entschuldigung, ich konnte keine Antwort erhalten."
    # Der Brain hat den Lauf mit Fehler beendet (z. B. Modell beim Anbieter
    # weg) bzw. das Gateway ist nicht erreichbar. Der Grund steht im Telegram.
    brain_fehler: str = "Mein Sprachmodell hat einen Fehler gemeldet, ich kann gerade nicht antworten."
    brain_weg: str = "Ich erreiche mein Sprachmodell gerade nicht."
    # Telegram-Vermerk nach NO_REPLY (die Eingabe steht schon im Chat)
    no_reply_vermerk: str = "🔇 keine Antwort (nicht an mich gerichtet)"
    openclaw_voice_instruction: str = _DEFAULT_VOICE_INSTRUCTION
    openclaw_voice_erinnerung: str = _DEFAULT_VOICE_ERINNERUNG
    openclaw_marken_regel: str = _DEFAULT_MARKEN_REGEL
    anrede_hinweis: str = _DEFAULT_ANREDE_HINWEIS
    unklar_hinweis: str = _DEFAULT_UNKLAR_HINWEIS
    satellit_unklar_hinweis: str = _DEFAULT_SATELLIT_UNKLAR_HINWEIS
    gewohnheit_hinweis: str = _DEFAULT_GEWOHNHEIT_HINWEIS
    satellit_hinweis: str = _DEFAULT_SATELLIT_HINWEIS
    satellit_musik_hinweis: str = _DEFAULT_SATELLIT_MUSIK_HINWEIS
    timer_hinweis: str = _DEFAULT_TIMER_HINWEIS
    thinking_phrases: list = field(default_factory=lambda: [
        "Einen Moment bitte.",
        "Ich schaue kurz nach.",
        "Ich bin noch dabei.",
        "Fast fertig.",
        "Noch einen Augenblick.",
    ])

    def unklar_hinweis_fuer(self, erst: str, grund: str | None) -> str:
        # replace statt format: Transkripte dürfen geschweifte Klammern enthalten
        return (self.unklar_hinweis.replace("{erst}", erst or "")
                .replace("{grund}", grund or "unbekannt"))

    def satellit_unklar_hinweis_fuer(self, grund: str | None) -> str:
        return self.satellit_unklar_hinweis.replace("{grund}", grund or "unbekannt")

    def gewohnheit_hinweis_fuer(self, g, name: str) -> str:
        werte = {"name": name, "gruppe": g.gruppe, "treffer": g.treffer,
                 "tage": g.tage, "beginn": g.fenster_beginn, "ende": g.fenster_ende}
        text = self.gewohnheit_hinweis
        for k, v in werte.items():
            text = text.replace("{" + k + "}", str(v))
        return text


@dataclass
class LedsConfig:
    wled_enabled: bool = True
    wled_host: str = "wled.local"
    respeaker_ring_enabled: bool = False


# --- Aktuator: Prompt-Vorlagen (sprachabhängig, deshalb hier und nicht im Code)
#
# Der Prompt ist die einzige Stelle, an der dieses Projekt Deutsch VORAUSSETZT,
# und er nennt Beispiel-ids aus DIESER Installation (flurlicht, felixheizung,
# kuechenrollo_links, …). Beides gehört nicht in ein öffentliches Repo als
# unveränderliche Wahrheit — wer eine andere Sprache oder andere Geräte hat,
# überschreibt `actuator.system_prompt` im Profil und ist fertig.
#
# Die Beispiele sind gemessen, nicht geraten (siehe tools/actuator_grammar_test.py
# und den Docstring von actuator._build_system_prompt). Wer sie ersetzt, misst
# neu — auch in der eigenen Sprache. Weniger Beispiele waren dabei mehrfach
# besser als mehr.
#
# Platzhalter, die zur Laufzeit ersetzt werden (einfache Textersetzung, KEIN
# str.format — die geschweiften Klammern der JSON-Beispiele bleiben deshalb
# so stehen, wie man sie schreibt):
#   {kontrast}      aus den capabilities erzeugte Einzelgerät-gegen-Gruppe-Paare
#   {ziel_liste}    die Ziel-Liste
#   {gruppen_regel} aus den capabilities erzeugte Regel(n) für Geräte-Mehrzahl
#                   ohne Raumangabe — steht bewusst GANZ AM ENDE, hinter der
#                   Ziel-Liste (gemessen: davor wirkt sie nicht)
_DEFAULT_ACTUATOR_PROMPT = """Du bist der lokale Schalt-Aktuator. Wandle den gesprochenen Satz in EIN JSON-Intent. Gib NUR das JSON aus.
aktion: ein/aus (Licht,Schalter), auf/zu (Rollo ganz oeffnen/schliessen; "hoch"=auf,"runter"=zu), setzen (Zahlenwert), aktivieren (Szene), starten (Routine).
wert(Zahl)+einheit nur bei setzen (prozent Rollo, grad Heizung), sonst null. Kein Steuerkommando -> ist_kommando=false, ziel="", rest null.
Waehle das passende ziel aus der Liste (id links). Aliase stehen rechts.
EINZAHL vs MEHRZAHL: "das <Geraet>" meint EIN einzelnes Ziel. "die"/"alle <Geraete> in <Raum>" meint das Sammel-Ziel fuer diesen Raum, falls die Liste eines fuehrt.

Beispiele:
Schalte das Flurlicht ein -> {"ist_kommando":true,"aktion":"ein","ziel":"flurlicht","wert":null,"einheit":null}
Stell die Felixheizung auf 22 Grad -> {"ist_kommando":true,"aktion":"setzen","ziel":"felixheizung","wert":22,"einheit":"grad"}
Mach das Kuechenrollo links zu -> {"ist_kommando":true,"aktion":"zu","ziel":"kuechenrollo_links","wert":null,"einheit":null}
Mach alle Rollos in der Kueche zu -> {"ist_kommando":true,"aktion":"zu","ziel":"kuechenrollos","wert":null,"einheit":null}
Mach alle Rollos zu -> {"ist_kommando":true,"aktion":"zu","ziel":"alle_rollos","wert":null,"einheit":null}
Wohnzimmerrollo auf 70% -> {"ist_kommando":true,"aktion":"setzen","ziel":"wohnzimmerrollo","wert":70,"einheit":"prozent"}
Rollo auf 70% -> {"ist_kommando":false,"aktion":null,"ziel":"","wert":null,"einheit":null}
Rollo zu -> {"ist_kommando":false,"aktion":null,"ziel":"","wert":null,"einheit":null}
{kontrast}Erzaehl mir einen Witz -> {"ist_kommando":false,"aktion":null,"ziel":"","wert":null,"einheit":null}

Bekannte Ziele:
{ziel_liste}

{gruppen_regel}"""

# Eine Zeile je Gruppe, die einen Alias "alle <Mehrzahl>" führt. Platzhalter:
#   {einzahl_gross} {einzahl}  aus dem `typ` der Mitglieder ("rollo" -> Rollo/ROLLO)
#   {mehrzahl}                 das Wort aus dem "alle …"-Alias
#   {ziel}                     die id der Gruppe
# Steht der Satz erst hinter der Ziel-Liste, trägt er — davor gewinnt die Liste.
_DEFAULT_ACTUATOR_GRUPPEN_REGEL = (
    '{einzahl_gross} OHNE RAUM: "{einzahl}" oder "{mehrzahl}" OHNE Raumangabe und OHNE '
    '"alle" ist KEIN Kommando fuer {ziel}. Antworte ist_kommando=false. '
    'Nur "alle {mehrzahl}" (mit dem Wort "alle") ist {ziel}.'
)

# Satzschablonen für die aus den capabilities erzeugten Kontrast-Beispiele.
# Fehlt eine Aktion, wird "<aktion> {}" genommen.
_DEFAULT_ACTUATOR_BEISPIEL_SAETZE = {
    "ein": "Schalte {} ein", "aus": "Schalte {} aus",
    "auf": "Mach {} auf", "zu": "Mach {} zu",
    "aktivieren": "Aktiviere {}", "starten": "Starte {}",
}

# Torfrage VOR der Klassifikation: "will der Sprecher etwas schalten?" — eine
# eigene, kurze Entscheidung mit der Antwort ja/nein (ein bis zwei Token).
# Anlass (2026-09-23): der Aktuator schaltete aus Gerede heraus ("…den
# gesamten Kalender bitte komplett sperren" -> rollostop/starten). Die
# Klassifikation muss sich auf EIN Ziel festlegen, auch wenn keines gemeint
# ist; die Torfrage darf einfach nein sagen.
#
# Gemessen 2026-09-23 auf 182 Saetzen (32 aus actuator_grammar_test.py, 65
# echte Aktuator-Turns, 85 echte Brain-Turns), Gemma-4-E2B, zusammen mit der
# Klassifikation: ohne Tor 172 richtig / 3 falsch geschaltet; mit diesem Tor
# 163 / 0. Der Preis sind Kommandos, die das Tor uebersieht (16 von 86, viele
# davon STT-Kauderwelsch) — die gehen an den Brain, also langsam statt falsch.
# Varianten (Messreihe):
#   T1  Klassifikations-Prompt auf ja/nein umgeschrieben   161 / 0, 19 uebersehen
#   T2  eigener Prompt, "verhoerte Woerter zaehlen"       163 / 2  (Kauderwelsch kam durch)
#   T3  T2 + Beispiele Einzahl-mit-Wert / Mehrzahl         163 / 0, 16 uebersehen  <- dieser
#   T4  T3 ohne die Verhoert-Zeile                         163 / 0, 17 uebersehen
# Die Beispiele stammen bewusst NICHT aus den Messsaetzen.
#
# Platzhalter wie beim Klassifikations-Prompt: {ziel_liste}, {gruppen_regel}
# (letztere aus actuator.tor_gruppen_regel). Die Mehrzahl-Regel ist hier eine
# ANDERE als im Klassifikations-Prompt: "die Rollos zu" macht erst die lokale
# Mehrzahl-Regel NACH dem Modell zu alle_rollos — die Torfrage muss also ja
# sagen, sonst kommt der Satz dort nie an (mit dem umgeschriebenen
# Klassifikations-Prompt sagte sie nein: "Rollos runter" P(ja)=0,000).
_DEFAULT_ACTUATOR_TOR_PROMPT = """Du bist das Tor vor dem Schalt-Aktuator. Entscheide NUR: Will der Sprecher mit diesem Satz eines der bekannten Ziele schalten? Antworte NUR mit ja oder nein.
ja: ein Schaltwunsch fuer ein Ziel aus der Liste: ein/aus, auf/zu, hoch/runter, auf einen Wert setzen, Szene aktivieren, Routine starten. Auch wenn einzelne Woerter verhoert klingen, zaehlt die erkennbare Absicht.
nein: Gespraech, Fragen, Kommentare, Bestaetigungen, Erzaehlungen, Wuensche an etwas, das nicht in der Liste steht. Dass ein Raum oder Geraet im Satz vorkommt, macht ihn noch nicht zum Schaltwunsch.

Beispiele:
Schalte das Flurlicht ein -> ja
Stell die Felixheizung auf 22 Grad -> ja
Mach das Kuechenrollo links zu -> ja
Die Rollos bitte hoch -> ja
Rollos wieder rauf -> ja
Mach mal das Licht im Flur aus -> ja
Das Rollo bitte runter -> nein
Rollo auf 30 Prozent -> nein
Ja, passt so. -> nein
Im Wohnzimmer ist es heute richtig gemuetlich -> nein
Das Licht war gestern viel zu hell -> nein
Wie spaet ist es? -> nein

Bekannte Ziele:
{ziel_liste}

{gruppen_regel}"""

_DEFAULT_ACTUATOR_TOR_GRUPPEN_REGEL = (
    '{einzahl_gross} OHNE RAUM: "{einzahl}" in der Einzahl OHNE Raumangabe ist nein. '
    'Die Mehrzahl "{mehrzahl}" ist ja, auch ohne das Wort "alle".'
)


@dataclass
class ActuatorConfig:
    """Voice-Aktuator v1 — schneller lokaler Schalt-Pfad (siehe ACTUATOR_V1_PLAN.md
    und voice_assistant/services/actuator.py). Default enabled=False: Profile ohne
    den `actuator:`-Block verhalten sich exakt wie vor diesem Umbau."""
    enabled: bool = False
    # Leer = muss im Profil gesetzt werden. Kein echter Host als Default —
    # das Repo ist öffentlich, die Adresse gehört in die (gitignorierte)
    # config.yaml. Siehe ACTUATOR_INTERFACE.md.
    base_url: str = ""
    # leer -> Default <repo-root>/voiceact-token.txt (siehe _parse_profile,
    # aus PROJECT_DIR abgeleitet statt hart kodiert)
    token_file: str = ""
    llm_url: str = "http://localhost:8090/v1/chat/completions"
    llm_timeout: float = 5.0
    intent_timeout: float = 1.5
    mqtt_host: str = ""
    mqtt_port: int = 1883
    refresh_poll_sec: int = 600
    # Sprach-/installationsabhängig — siehe die Vorlagen oben.
    system_prompt: str = _DEFAULT_ACTUATOR_PROMPT
    gruppen_regel: str = _DEFAULT_ACTUATOR_GRUPPEN_REGEL
    beispiel_saetze: dict = field(
        default_factory=lambda: dict(_DEFAULT_ACTUATOR_BEISPIEL_SAETZE)
    )
    # Ziel-Typen, für die der Beispielblock im Prompt den Einzelgerät-gegen-
    # Gruppe-Fall schon zeigt. Der erzeugte Kontrast-Block überspringt sie —
    # ein zweites Beispiel für dieselbe Lehre hilft nicht, es schadet
    # (gemessen, siehe actuator._kontrast_beispiel). Wer den Prompt ersetzt,
    # pflegt diese Liste mit.
    beispiel_typen: list = field(default_factory=lambda: ["rollo"])
    # Torfrage vor der Klassifikation (siehe _DEFAULT_ACTUATOR_TOR_PROMPT).
    # Default aus: ohne den Eintrag verhält sich ein Profil wie vorher.
    tor_enabled: bool = False
    tor_prompt: str = _DEFAULT_ACTUATOR_TOR_PROMPT
    tor_gruppen_regel: str = _DEFAULT_ACTUATOR_TOR_GRUPPEN_REGEL
    # Zweiter Klassifikator: Laya (laya-serve unter laya_url) beantwortet
    # Tor, Ziel und Aktion in einem Durchlauf. Leer = kein Laya; dann
    # entscheidet Gemma allein wie vor dem Einbau. Siehe
    # voice_assistant/services/aktuator_schatten.py und laya_intent.py.
    laya_url: str = ""
    # Als Entscheider muss Laya schnell sein (gemessen ~90 ms): nach diesem
    # Timeout entscheidet Gemma im selben Turn.
    laya_timeout: float = 2.0
    laya_schwelle: float = 0.5
    # Tor ja, Geraet unklar -> Rueckfrage statt Brain (Entscheidung
    # 2026-10-01, Begruendung in aktuator_schatten.py).
    laya_rueckfrage: bool = True
    # Wer entscheidet: "gemma" (Default — ohne den Eintrag wie vorher) oder
    # "laya". Mit "laya" ist Gemma der Rueckfall, wenn Laya nicht antwortet.
    klassifikator: str = "gemma"
    # Die nicht entscheidende Kette im Schatten mitlaufen lassen
    # (actuator_schatten.log, tools/aktuator_vergleich.py --schatten).
    # Entscheidet Gemma, laeuft Laya mit, sobald laya_url gesetzt ist.
    schatten: bool = True


@dataclass
class RewindConfig:
    """Rückspul-Puffer (voice_assistant/rewind.py): die letzten Minuten Mikro
    samt Score-Verlauf im RAM, auf die Platte nur bei einem Anlass. Default
    enabled=False: ohne den `rewind:`-Block wird nichts gepuffert."""
    enabled: bool = False
    # Pufferlaenge. Ein manueller Marker kommt Sekunden nach dem verlorenen
    # Ruf — 120 s decken auch den Griff zum Taster am anderen Ende des Raums.
    seconds: float = 120.0
    # Bei jedem Trigger so viel VOR dem Trigger sichern (0 = aus): kommt der
    # Nutzer nach vergeblichen Versuchen doch durch, stecken sie hier drin.
    before_trigger_seconds: float = 30.0
    # Manueller Marker per MQTT, z.B. ein Zigbee-Taster via zigbee2mqtt. Jede
    # Nachricht mit nicht-leerem "action" sichert den ganzen Puffer; Status-
    # Meldungen des Geraets (Batterie, Linkqualitaet) haben keins.
    # Leerer Host oder leeres Topic = kein Marker.
    marker_mqtt_host: str = ""
    marker_mqtt_port: int = 1883
    marker_topic: str = ""


@dataclass
class MikroConfig:
    """Mikrofon stumm schalten mit Zeitgrenze (services/mikro_stumm.py).

    Default enabled=False. Braucht mode respeaker (Mute-Schalter des
    XVF3800). ``mqtt_topic`` leer = kein MQTT-Eingang (Zigbee-Knopf über
    Node-RED oder direkt das zigbee2mqtt-Topic des Knopfs).
    """
    enabled: bool = False
    standard_minuten: float = 120.0
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_topic: str = ""


@dataclass
class GewohnheitenConfig:
    """Gewohnheiten als Hinweis an den Brain (services/gewohnheiten.py).

    Default enabled=False. ``datei`` ist die Nachschlag-Tabelle, die ein
    anderer Agent aus der Schaltgeschichte rechnet. ``geraete``: Gerätetyp →
    Wortanfänge, an denen der Satz das Gerät ohne Ort nennt.
    """
    enabled: bool = False
    datei: str = ""
    max_alter_tage: float = 10.0
    min_konfidenz: float = 0.8
    min_tage: int = 10
    geraete: dict = field(default_factory=lambda: {
        "rollo": ["rollo", "rolladen", "rolläden", "jalousie"]})


@dataclass
class WatcherConfig:
    """Überwacher Stufe 1 (nur LESEN + MELDEN, siehe services/watcher.py und
    tools/actuator_watch.py). Default enabled=False: ohne den `watcher:`-Block
    läuft kein Überwacher-Thread."""
    enabled: bool = False
    # Telegram-Ziel für Befund-Meldungen. Leer = kein Melden (nur sammeln).
    # Separater Chat, NICHT der Family-Voice-Chat — bewusst getrennt.
    chat_id: str = ""
    # Bot-Token, leer = profil-telegram_bot_token wird genutzt (gleicher Bot,
    # anderer Chat).
    bot_token: str = ""
    # Prüintervall in Sekunden (min 60, default 5 Min).
    poll_interval: int = 300
    # Stille Stunden (volle Stunden 0–23). In dieser Zeit wird nichts gesendet,
    # Befunde gesammelt. Default 01:00–07:00. Bereich über Mitternacht möglich.
    quiet_start: int = 1
    quiet_end: int = 7
    # LLM-Endpoint für die semantische Prüfung (Transkript vs. Intent).
    # OpenAI-kompatibel, wie actuator.llm_url. Leer = semantische Prüfung aus.
    llm_url: str = ""
    # Modellname, z.B. "vllm/release/deepseek-v41-flash" (glm-5-2 bis
    # 2026-11-01, dann beim Anbieter abgeschaltet). Leer = semantische Prüfung
    # aus. Ein Modellwechsel nur gegen tools/argus_replay.py.
    llm_model: str = ""
    # API-Key für den Provider. Leer = kein Auth-Header (lokaler Endpunkt).
    llm_api_key: str = ""
    # Timeout für den LLM-Call in Sekunden. Höher als der Aktuator (5s) weil
    # der Overseer-Thread nicht blockiert — lieber spät melden als gar nicht.
    # Bei Lastspitzen/Reasoning braucht GLM-5-2 manchmal >10s.
    llm_timeout: float = 30.0
    # Taktung seit 2026-11-01 (services/watcher.Overseer): sofort nur bei
    # Uneinigkeit mit dem Schatten und für `fenster` ausgeführte Turns nach
    # einem Wechsel von Laya-Checkpoint oder capabilities; alles Übrige
    # täglich um `tageszeit` Uhr, sonntags dazu ein Lebenszeichen.
    fenster: int = 20
    tageszeit: int = 22
    # Haus-MCP der Gegenstelle (Streamable HTTP), aus dem Argus das Weltmodell
    # holt (Werkzeug haus_weltmodell). Leer = ohne Weltmodell, Prompt wie bis
    # 2026-10-04. Eigener Token je Client — NICHT der des Brains, damit die
    # Gegenstelle unterscheiden kann, wer fragt.
    haus_mcp_url: str = ""
    haus_mcp_token: str = ""


@dataclass
class DienstWaechterConfig:
    """Dienst-Waechter (services/dienstwaechter.py): merkt, wenn STT, Laya,
    Klassifikations-LLM oder Speaches wegbleiben, meldet es an die Gruppe des
    Ueberwachers (watcher.chat_id) und startet lokale Container neu.

    Default enabled=False: ohne den Block laeuft nichts. Die Dienste stehen
    nicht hier, sie kommen aus dem Profil (jede gesetzte URL, die der
    Assistent benutzt); ``dienste`` ergaenzt weitere als {name, url}.
    """
    enabled: bool = False
    intervall: float = 60.0
    # So lange darf ein Dienst weg sein, bevor gemeldet und geheilt wird —
    # ein Container-Neustart von Hand oder ein Modell-Laden soll nicht melden.
    gnadenfrist: float = 180.0
    heilen: bool = True
    max_heilversuche: int = 3
    heil_abstand: float = 1800.0
    # systemd-User-Units, waehrend derer Ausfaelle geplant sind (z.B. ein
    # Training, das Container stoppt, um die GPU frei zu haben).
    ruhe_units: tuple[str, ...] = ()
    dienste: tuple[tuple[str, str], ...] = ()


@dataclass
class UmgebungConfig:
    """Umgebungspegel (voice_assistant/umgebung.py): im Lärm triggert das
    Wakewort strenger. Experiment seit 2026-10-17.

    enabled=False: ohne den Block wird nichts gemessen. scharf=False misst und
    loggt nur (wake_events.log, Feld ``umgebung``), ohne zu blocken.

    followup_im_laerm=False: ist der Raum vor dem Ruf laut (gleiche Regel,
    ``laut_faktor`` × Ruhe), entfällt das Follow-up-Fenster (seit 2026-12-05,
    Fablab: am 2026-11-27 nahmen Follow-ups das Gerede im Raum auf und
    schickten es an den Brain). Unabhängig von ``scharf``. Satelliten nicht
    betroffen (eigenes Mikro).
    """
    enabled: bool = False
    scharf: bool = True
    followup_im_laerm: bool = True
    laut_faktor: float = 4.0
    streng_min_hits: int = 4
    nah_faktor: float = 6.0
    gleit_sec: float = 30.0
    ruhe_stunden: float = 24.0


@dataclass
class WakePruefungConfig:
    """Prüfung nach dem Trigger, im Schatten (voice_assistant/wake_pruefung.py).
    Seit 2026-10-27. Ohne ``schranke`` nur Log, verworfen wird nichts.

    flaeche_grenze: Summe der Scores über der Schwelle, ab der ein Trigger
    ohne Text-Prüfung als echt gälte (gemessen an v5, WAKEWORD_PROCESS.md).
    anfang: Wortanfang des Wakeworts (hier "Gast"), dessen Wahrscheinlichkeit
    Qwen zusätzlich schätzt; leer = aus. Braucht stt_llamacpp_sprache.
    "auto" (seit 2026-12-09): je Wakewort aus dessen Manifest
    (``wake_pruefung.anfang_aus_manifest``); eingebaute Modelle ohne Manifest
    werden dann nicht geprüft. Ein fester Wert gilt für alle Wakewörter.
    anfang_grenze: log P, unter der das Anfangs-Maß verworfen hätte.
    schranke: das Anfangs-Maß verwirft wirklich (seit 2026-11-08); braucht
    ``anfang``. Verworfene Trigger werden Near-Miss mit failed_on "anfang".
    frist_s: so lange warten "Ja?" und Aufnahme-Ende höchstens auf das Urteil,
    danach durch (seit 2026-12-19 je Profil; Fablab 3 s, siehe
    wake_pruefung.SCHRANKE_FRIST_SEC).
    flaeche_durch: ab dieser Fläche verwirft das Anfangs-Maß nicht allein
    (seit 2026-12-30, 0 = aus). Leise echte Rufe mit klarem Score, die Qwen
    verhört („Kastor“, „Ganz toll“); Fläche hängt am Modell, darum je Profil.
    """
    enabled: bool = False
    flaeche_grenze: float = 2.7
    anfang: str = ""
    anfang_grenze: float = -4.0
    schranke: bool = False
    frist_s: float = 2.0
    flaeche_durch: float = 0.0


@dataclass
class MusikDuckingConfig:
    """Musik leiser waehrend eines Turns (services/musik_ducking.py).

    Default enabled=False. ``raum`` ist der Raum des Haupt-Mikrofons bei der
    Musik-Bridge; Satelliten-Turns daempfen nichts. Das Token steht in einer
    Datei (``token_file``), nicht in der config.yaml.
    """
    enabled: bool = False
    url: str = ""
    token_file: str = ""
    raum: str = ""
    level: int | None = None          # None = Vorgabe der Bridge
    lease_s: float = 30.0             # Auto-Restore der Bridge ohne Erneuerung
    erneuern_s: float = 15.0
    # Einfache Musik-Befehle ("stopp die Musik") direkt an dieselbe Bridge,
    # ohne Brain (services/musik_befehle.py). Braucht ihren control-Endpunkt.
    befehle: bool = False


@dataclass
class TimerSenkeConfig:
    name: str
    url: str
    token: str = ""


@dataclass
class TimerConfig:
    """Küchentimer (services/kuechentimer.py, Vertrag TIMER_INTERFACE.md).

    Default enabled=False. ``senken`` sind Anzeigen, die den Zustand
    bekommen und klingeln (z. B. ein Tablet-Viewer); ohne Senke oder wenn
    keine das Klingeln bestätigt, klingelt der Lautsprecher des Assistenten.
    """
    enabled: bool = False
    klingeln: int = 3                 # Klingel-Folgen je Ablauf (Default)
    klingel_abstand_s: float = 5.0    # Abstand der Folgen
    # So lange bleibt ein abgelaufener Timer sichtbar: Laufzeit × Faktor,
    # begrenzt auf [nachlauf_min_s, nachlauf_max_s].
    nachlauf_faktor: float = 2.0
    nachlauf_min_s: float = 300.0
    nachlauf_max_s: float = 1800.0
    ansage: bool = True               # "Der Timer ist abgelaufen." am Lautsprecher
    lautsprecher_rueckfall: bool = True
    senken: tuple[TimerSenkeConfig, ...] = ()


@dataclass
class AusspracheConfig:
    """Aussprache-Liste fuer Piper-Stimmen (services/aussprache.py).

    Default enabled=False. Die Liste ist sprachgebunden (``sprache``): der
    Grundstock liegt als ``data/aussprache/<sprache>_*.tsv`` im Repo, eigene
    und neu erzeugte Eintraege im Workspace. Das LLM fuer den
    Ergaenzungslauf (tools/aussprache_ergaenzen.py) ist irgendein
    OpenAI-kompatibler Endpunkt; ohne ``llm_url`` wird nur gesammelt.
    """
    enabled: bool = False
    sprache: str = "de"
    llm_url: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    # Ab so vielen gesammelten Faellen laeuft ein Ergaenzungslauf.
    min_faelle: int = 50
    # Englische Stellen (Musiktitel, Interpreten) mit englischen Regeln
    # sprechen (services/englisch.py). Braucht die Wortlisten unter
    # /usr/share/dict (Debian: wamerican, wngerman); nur fuer sprache "de".
    englisch: bool = False


@dataclass
class BargeInConfig:
    """Abbruch mitten im Turn ("Stopp Gaston"), optional pro Profil.

    Ohne den Profil-Block `barge_in:` verhaelt sich ein Profil exakt wie vor
    dem Einbau (enabled=False). Das Fenster ist STATE_WAITING: Bestaetigung
    ("Ich habe verstanden: ..."), Denk-Phrasen und das Vorlesen der Antwort.

    wakewords: leer = dieselben Bundles wie im `wakewords:`-Block des Profils.
        Ein eigenes Bundle (z.B. ein nachtrainiertes "stopp_gaston") wird hier
        eingetragen und ist dann eine reine Config-Aenderung — der Code kennt
        keinen Bundle-Namen.
    rms_min: None = wake_rms_min des Profils uebernehmen. Eigener Wert nur mit
        eigener Messung (tools/bargein_echo_test.py), denn das Fenster liegt
        NEBEN der eigenen Wiedergabe und hat damit eine andere Grundlast als
        das Wakeword-Gate im Leerlauf.
    ack: kurze Quittung nach einem Abbruch. Leer = stumm (nur LED).
    notify_brain: nach dem Abbruch eine Systemnachricht in dieselbe Session
        posten, damit der Brain den Abbruch im Verlauf sieht und beim naechsten
        Turn nicht weiterarbeitet. Kostet einen zusaetzlichen Turn.
    """
    enabled: bool = False
    wakewords: list = field(default_factory=list)
    rms_min: float | None = None
    ack: str = "Okay."
    notify_brain: bool = True
    # Kurzes Signal im Moment des Abbruchs (fallender Doppelton + rote LED).
    #
    # Es quittiert etwas anderes als `ack`: der Beep sagt "ich habe mitten im
    # Satz aufgehoert und hoere jetzt zu" und kommt SOFORT, ohne auf die STT zu
    # warten. `ack` bestaetigt hinterher den verstandenen Abbruch. Am
    # 2026-09-20 fehlte der Beep und der Abbruch war 18 Sekunden lang an
    # nichts zu erkennen — ausser daran, dass die Stimme aufhoerte.
    beep: bool = True
    # Auch waehrend der EIGENEN Ansage lauschen (Bestaetigung, Denk-Phrasen,
    # Vorlesen) — oder nur in den Luecken dazwischen.
    #
    # Default False, und das ist gemessen, nicht vorsichtig geraten
    # (tools/bargein_echo_test.py digital, 2026-09-20): das gaston-Modell
    # erkennt Gastons EIGENE Stimme. Der Satz "Ich habe verstanden: Gastau,
    # Wohnzimmerrollo auf siebzig Prozent" ergab zwei Frames mit Peak 0.975 und
    # haette den Turn selbst abgebrochen. Der Grund ist strukturell: das Modell
    # ist auf synthetischen thorsten-Stimmen trainiert, und genau damit spricht
    # der Assistent (speaches_tts_voice: de_DE-thorsten-medium) — die eigene
    # Stimme liegt in der Trainingsverteilung. Dazu kommt, dass die
    # Bestaetigung das Transkript wiederholt, in dem wegen des Pre-Rolls sehr
    # oft das Wakewort steht.
    #
    # Mit False ist Selbst-Abbruch strukturell unmoeglich (es wird nur gehoert,
    # wenn nichts gesprochen wird) und der Abbruch greift trotzdem beim Denken
    # und Warten — also im Fall, der wirklich weh tut: der Brain arbeitet
    # Sekunden bis Minuten. True gehoert erst zusammen mit einem eigenen
    # Bundle ("stopp_gaston") oder nach einem akustischen Lauf, der zeigt,
    # dass die Echo-Unterdrueckung das wegnimmt.
    while_speaking: bool = False


@dataclass
class WakewordConfig:
    """Ein aktives Wakeword + sein Routing-Ziel (Multi-Wakeword, Meilenstein 1
    der Wakeword-Studio-Spec, siehe Wakeword_Studio_Spec.md Teil 2).

    bundle: Name eines Bundle-Verzeichnisses unter models/wakewords/<bundle>/
        ODER ein eingebauter openwakeword-Modellname ('hey_jarvis', 'alexa', …).
        Auflösung passiert in wakeword/openwakeword_engine.py.
    threshold: None = aus manifest.yaml (oder Default 0.5) ableiten.
    """
    bundle: str
    session: str = ""
    ack: str = ""
    tts_voice: str = ""
    threshold: float | None = None
    # None = aus manifest.yaml (oder Default 3) ableiten. Siehe WakewordHit.min_hits.
    min_hits: int | None = None
    # None = aus manifest.yaml (oder Default 0.0 = aus) ableiten.
    # Siehe WakewordHit.min_peak.
    min_peak: float | None = None
    # None = aus manifest.yaml (oder Fallback auf min_peak) ableiten.
    # Siehe WakewordHit.min_peak_short.
    min_peak_short: float | None = None
    # None = aus manifest.yaml (oder Default 0.0 = aus) ableiten.
    # Siehe WakewordHit.min_peak_single.
    min_peak_single: float | None = None


@dataclass
class Profile:
    """Gebündelte Profil-Konfiguration, nach Sachgebiet gruppiert."""
    name: str

    # mode = "local" (ALSA + openwakeword) oder "respeaker" (ESPHome Stream)
    mode: str = "local"

    local_audio: LocalAudio = field(default_factory=LocalAudio)
    respeaker: RespeakerAudio = field(default_factory=RespeakerAudio)
    leds: LedsConfig = field(default_factory=LedsConfig)

    # Speaches
    speaches_base: str = ""
    speaches_stt_model: str = ""
    # STT im eigenen Prozess (onnx-asr, CPU) VOR Speaches, z. B.
    # "istupakov/parakeet-tdt-0.6b-v3-onnx". Leer = aus, Speaches zuerst wie
    # bisher. speaches_stt_model bleibt dann Rückfall und das Modell der
    # Messwerkzeuge. Siehe services/stt.OnnxAsrStt.
    stt_onnx_model: str = ""
    stt_onnx_threads: int = 8
    # STT über einen llama-server mit Audio-Modell (Qwen3-ASR), VOR onnx-asr
    # und Speaches. Leer = aus. Mit stt_llamacpp_kontext bekommt das Modell
    # Wakewort + Gerätenamen aus /capabilities mit (gemessen deutlich besser
    # bei Gerätenamen). Siehe services/stt.LlamaCppAsrStt.
    stt_llamacpp_url: str = ""
    stt_llamacpp_kontext: bool = True
    # Sprache fest vorgeben (Qwen-Name, z. B. "German"). Leer = das Modell
    # bestimmt sie je Aufnahme selbst und landet bei leisen Aufnahmen
    # gelegentlich im Niederlaendischen oder Polnischen.
    stt_llamacpp_sprache: str = ""
    # Sprechererkennung per Stimm-Fingerabdruck auf der CPU statt Diarization
    # über Speaches (services/sprecher_verifikation.py). Default aus. Schwelle
    # und Abstand nur gegen tools/sprecher_verifikation_test.py ändern.
    sprecher_verifikation: bool = False
    sprecher_schwelle: float = 0.40
    sprecher_abstand: float = 0.15
    # Strengere Grenze für die Sprecher-Schranke (current_speaker.json
    # `sicher`). 0 = aus: bekannt ist sicher. Seit 2026-11-11 (Fablab: ein
    # nicht angelernter Gast kam bis 0,47 an jochen heran). Grenzfälle werden
    # dann in voice/sprecher_grenzfaelle/ aufgehoben.
    sprecher_schwelle_sicher: float = 0.0
    # Fingerabdruck auf einem anderen Rechner rechnen lassen (voice-analysis
    # /fingerabdruck, openclaw-voice-stack) — fuer schwache Hardware wie den
    # Pi 4 (2,8 s statt 50 ms). Leer = lokal.
    sprecher_verifikation_url: str = ""
    speaches_tts_model: str = ""
    speaches_tts_voice: str = ""

    # OpenClaw
    openclaw_token: str = ""
    openclaw_session: str = ""
    # Streaming-Antwort (/v1/responses mit stream=true): Sätze werden gesprochen,
    # sobald sie generiert sind. Bei Fehler automatischer Fallback auf non-streaming.
    openclaw_stream: bool = True
    # locale.openclaw_voice_instruction als Feld "instructions" senden (landet im
    # Systemprompt dieses Turns, nicht im Sitzungsverlauf). False = alter Weg,
    # angehängt ans Transkript — für ein Gateway, das "instructions" nicht kennt.
    openclaw_instructions: bool = True
    # Hinweis an den Brain, wenn im Erst-Turn das Wakewort im Transkript fehlt
    # und der Sprecher nicht bekannt ist (voice_assistant/anrede.py). Der Text
    # steht in locale.anrede_hinweis. Default aus.
    anrede_hinweis: bool = False
    # Brain-Antworten als Strom zum ReSpeaker statt Satz fuer Satz als Datei
    # (audio/strom.py): der erste Ton kommt, waehrend der Satz noch entsteht.
    # Nur Haupt-Geraet im respeaker-Modus, sonst wie bisher. Default aus.
    tts_strom: bool = False
    # Eigener TTS-Dienst nur fuer Brain-Antworten im Strom (Speaches-API,
    # z. B. CosyVoice im Fablab, seit 2026-11-08). Leer = speaches wie bisher.
    # Wirkt nur mit tts_strom. Rueckfall: speaches, dann Piper.
    antwort_tts_url: str = ""
    antwort_tts_model: str = ""
    antwort_tts_voice: str = ""
    # Eigene Stimmen dazu, lokal verwaltet (services/stimmen.py, seit
    # 2026-11-09). Liegt antwort_tts_voice dort, wird die Auswahl des Brains zu
    # diesen Stimmen, und der Dienst bekommt sie bei Bedarf hochgeladen.
    # Leer = <workspace>/voice/stimmen. Namensraum trennt die Häuser beim
    # Dienst; leer = Profilname.
    antwort_tts_stimmen: str = ""
    antwort_tts_namensraum: str = ""
    # Wartezeit auf den Antwort-Dienst (Sekunden ohne Daten). 8 s passt zu
    # einem Dienst, der jede Anfrage sofort rechnet; einer, der Saetze als
    # Pipeline nacheinander abarbeitet, laesst die naechste Anfrage warten.
    antwort_tts_timeout: float = 8.0
    # Satz-Planer (services/satz_planer.py, seit 2026-11-22), nur im Strom:
    # Saetze vorausschicken, jeden erst sprechen, wenn er ohne Luecke
    # durchlaeuft, Mindestpause dazwischen. antwort_tempo = erwartetes
    # Tempo des Antwort-Dienstes (1/RTF) bis zur ersten Messung. Default aus.
    satz_planer: bool = False
    satz_pause_s: float = 0.35
    antwort_tempo: float = 1.0
    # Folgesatz schon anfragen, wenn der laufende erstes Audio hat (true),
    # oder erst, wenn er fertig gerechnet ist (false). Und: wie stark spätere
    # Schübe langsamer werden (s je s schon Erzeugtes, 0 = nicht).
    # Seit 2026-12-12, gemessen mit tools/satz_planer_probe.py.
    satz_planer_voraus: bool = True
    satz_planer_bremse: float = 0.0
    # Klang-Marken des Brains ([lachen], [atmen], **Wort** …,
    # services/tts_marken.py) an den Antwort-Dienst geben. Nur fuer CosyVoice3;
    # sonst (und bei jeder anderen Stimme) werden sie entfernt. Default aus.
    tts_marken: bool = False

    # Telegram
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # TTS
    tts_prefix: str = ""

    # VAD-Empfindlichkeit — per Profil überschreibbar
    # vad_aggressiveness: 0 (least) … 3 (most aggressive noise rejection)
    vad_aggressiveness: int = 3
    # RMS-Mindestschwelle für Sprachdetektion; 0 = deaktiviert.
    # Chunks unter diesem Pegel zählen nie als Sprache, auch wenn VAD True sagt.
    # Nützlich in Lärm-Umgebungen (Fablab): Hintergrundrauschen-RMS messen,
    # dann Schwelle knapp darüber setzen (z.B. 900 wenn Rauschen ca. 724 RMS).
    vad_voice_rms_min: float = 0.0
    # Silero als Einspruch gegen WebRTC-"Sprache" im Raumpegel (sprache_vad.py):
    # Lüfter/Maschinen hielten Aufnahmen bis zum Deckel offen. Braucht den
    # Umgebungspegel (umgebung.enabled), sonst bleibt es bei WebRTC allein.
    vad_silero: bool = False
    vad_silero_schwelle: float = 0.3
    vad_silero_faktor: float = 2.0
    # Follow-up-Aufnahmen archivieren (Trigger-Archiv, *_followup<n>_rec.wav),
    # damit das Endpointing auch dort nachrechenbar ist. Default aus.
    followup_archivieren: bool = False
    # Pegel-Gate fürs WAKEWORD (nicht VAD!). 0 = deaktiviert. RMS des lautesten
    # 300-ms-Fensters im wake_ring zum Trigger-Zeitpunkt; unterschreitet der
    # Pegel diese Schwelle, feuert der Trigger NICHT. Blockt leise Fehltrigger
    # (Fernseher, Tastatur, ferne Gespräche), die am Score-Gate vorbeikommen.
    # BEWUSST ein eigener Parameter, nicht vad_voice_rms_min wiederverwendet —
    # der ist schon fürs VAD/Endpointing in Gebrauch (assistant.py:_chunk_speech_stats,
    # recorder.py). Absolute RMS-Werte sind gain-abhängig (ReSpeaker ×4); ändert
    # sich Hardware/Gain, verschiebt sich die Skala. Änderungen an dieser
    # Schwelle NUR gegen tools/wake_rms_replay.py (siehe WAKEWORD_PROCESS.md).
    # Messreihe und Begründung 300: Docstring von tools/wake_rms_replay.py.
    wake_rms_min: float = 0.0
    # Schatten-Aufnahme nach jedem Near-Miss (voice_assistant/nearmiss_shadow.py):
    # 6 s mitschneiden, STT + Torfrage NUR ins Log, nie ausgefuehrt. Default aus.
    nearmiss_shadow: bool = False
    # Endpointing: Stille-Dauer (Sekunden) bis die Aufnahme beendet wird.
    # ZEITBASIERT — gilt identisch auf allen Profilen, egal wie lang ein
    # Audio-Chunk je nach Quelle real ist (ALSA-16k=80ms, ALSA-48k-resample≈27ms,
    # ReSpeaker=40ms). Der frühere chunk-basierte Wert war je Profil 0,67–2,0 s.
    silence_seconds: float = 2.0
    # Legacy-Override in *Chunks*. > 0 schlägt silence_seconds; nur für
    # Rückwärtskompatibilität. Bevorzugt silence_seconds setzen.
    silence_chunks_limit: int = 0
    # Endpointing im KOMMANDO-Modus: greift, sobald ein Turn als Ein-Satz
    # eingestuft wurde (der Nutzer spricht durch, ohne das "Ja?" abzuwarten).
    # Solche Turns sind fast immer kurze Schaltbefehle für den Aktuator — da
    # zählt Tempo, und lange Denkpausen kommen nicht vor. Gemessen über 59
    # störungsfreie Turns im Archiv (dur ≤ 6 s): Sprechpause im Satz p90 0,44 s
    # / max 1,68 s, Netto-Sprechzeit max 3,88 s. 1,0 s Nachlauf hätte davon 2
    # Turns zu früh geschnitten, 8 s Deckel keinen einzigen (1,5 s Pre-Roll +
    # 3,9 s Sprechzeit + 1,0 s Nachlauf ≈ 6,4 s).
    # Der Dialog-Modus (Nutzer hat das "Ja?" abgewartet) behält
    # silence_seconds / RECORDING_MAX_SEC — dort sind lange Sätze normal.
    command_silence_seconds: float = 1.0
    command_max_seconds: float = 8.0

    # Locale
    locale: LocaleConfig = field(default_factory=LocaleConfig)

    # Wakewords — fehlt der Block in config.yaml: ein Eintrag 'hey_jarvis'
    # mit Profil-Defaults (Rückwärtskompatibilität, siehe _parse_wakewords).
    wakewords: list = field(default_factory=list)

    # Voice-Aktuator v1 — fehlt der Block: enabled=False, Profil verhält sich
    # wie bisher (siehe ActuatorConfig).
    actuator: ActuatorConfig = field(default_factory=ActuatorConfig)

    # Überwacher Stufe 1 — fehlt der Block: kein Watcher-Thread.
    watcher: WatcherConfig = field(default_factory=WatcherConfig)

    # Aussprache-Liste — fehlt der Block: Piper spricht wie bisher.
    aussprache: AusspracheConfig = field(default_factory=AusspracheConfig)

    # Küchentimer — fehlt der Block: kein Timer, Timer-Sätze gehen an den Brain.
    timer: TimerConfig = field(default_factory=TimerConfig)

    # Musik-Ducking — fehlt der Block: Musik bleibt laut.
    musik_ducking: MusikDuckingConfig = field(default_factory=MusikDuckingConfig)

    # Dienst-Waechter — fehlt der Block: kein Waechter-Thread.
    dienstwaechter: DienstWaechterConfig = field(default_factory=DienstWaechterConfig)

    # Umgebungspegel — fehlt der Block: kein strengeres Wakewort im Lärm.
    umgebung: UmgebungConfig = field(default_factory=UmgebungConfig)

    # Prüfung nach dem Trigger (Schatten) — fehlt der Block: nichts geprüft.
    wake_pruefung: WakePruefungConfig = field(default_factory=WakePruefungConfig)

    # Rückspul-Puffer — fehlt der Block: nichts wird gepuffert.
    rewind: RewindConfig = field(default_factory=RewindConfig)

    # Mikro stumm schalten — fehlt der Block: kein „stell dich taub“.
    mikro: MikroConfig = field(default_factory=MikroConfig)

    # Gewohnheiten als Hinweis — fehlt der Block: Rückfrage wie bisher.
    gewohnheiten: GewohnheitenConfig = field(default_factory=GewohnheitenConfig)

    # Abbruch mitten im Turn ("Stopp Gaston"). Default: aus.
    barge_in: BargeInConfig = field(default_factory=BargeInConfig)
    # Weitere Geraete neben dem Haupt-Mikrofon (audio/satellit.py). Leer =
    # Verhalten wie vorher.
    satelliten: list[SatellitConfig] = field(default_factory=list)


def _load_yaml() -> dict[str, Any]:
    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError:
        print("❌  PyYAML not installed: pip install pyyaml")
        sys.exit(1)
    if not os.path.exists(CONFIG_PATH):
        print(f"❌  config.yaml not found: {CONFIG_PATH}")
        print("    Copy config.example.yaml to config.yaml and fill in your values.")
        sys.exit(1)
    with open(CONFIG_PATH, "r") as f:
        return yaml.safe_load(f) or {}


def _detect_profile_name(cfg: dict[str, Any]) -> str:
    profiles = cfg.get("profiles", {})
    hostname_map = cfg.get("hostname_map", {})

    env = os.environ.get("GASTON_PROFILE", "").strip().lower()
    if env and env in profiles:
        return env

    hostname = socket.gethostname().lower()
    for key, profile in hostname_map.items():
        if key in hostname:
            return profile

    fallback = next(iter(profiles), None)
    if fallback:
        print(f"⚠️  No profile for hostname '{hostname}' → using '{fallback}'")
        return fallback

    print("❌  No profiles defined in config.yaml.")
    sys.exit(1)


def _parse_wakeword_entry(
    entry: dict[str, Any] | None,
    openclaw_session: str,
    speaches_tts_voice: str,
    wakeword_ack: str,
) -> WakewordConfig | None:
    """Ein Eintrag aus einem `wakewords:`-artigen Block → WakewordConfig.

    Eigene Funktion, weil der Barge-in-Block (`barge_in.wakewords:`) dasselbe
    Schema benutzt — ein zweiter Parser wuerde beim naechsten neuen Feld
    auseinanderlaufen.
    """
    entry = entry or {}
    bundle = str(entry.get("bundle", "")).strip()
    if not bundle:
        print("⚠️  wakewords-Eintrag ohne 'bundle' übersprungen")
        return None
    threshold_raw = entry.get("threshold")
    min_hits_raw = entry.get("min_hits")
    min_peak_raw = entry.get("min_peak")
    min_peak_short_raw = entry.get("min_peak_short")
    min_peak_single_raw = entry.get("min_peak_single")
    return WakewordConfig(
        bundle=bundle,
        session=str(entry.get("session") or openclaw_session),
        ack=str(entry.get("ack") or wakeword_ack),
        tts_voice=str(entry.get("tts_voice") or speaches_tts_voice),
        threshold=float(threshold_raw) if threshold_raw is not None else None,
        min_hits=int(min_hits_raw) if min_hits_raw is not None else None,
        min_peak=float(min_peak_raw) if min_peak_raw is not None else None,
        min_peak_short=float(min_peak_short_raw) if min_peak_short_raw is not None else None,
        min_peak_single=float(min_peak_single_raw) if min_peak_single_raw is not None else None,
    )


def _parse_wakewords(
    raw: dict[str, Any], openclaw_session: str, speaches_tts_voice: str, wakeword_ack: str
) -> list[WakewordConfig]:
    """Baut die Liste aktiver Wakewords aus dem optionalen `wakewords:`-Block.

    Fehlt der Block: ein Eintrag 'hey_jarvis' mit den Profil-Defaults — exakt
    das bisherige Verhalten (Rückwärtskompatibilität wie beim alten flachen
    YAML-Schema).
    """
    entries_raw = raw.get("wakewords")
    if not entries_raw:
        return [
            WakewordConfig(
                bundle="hey_jarvis",
                session=openclaw_session,
                ack=wakeword_ack,
                tts_voice=speaches_tts_voice,
            )
        ]

    result: list[WakewordConfig] = []
    for entry in entries_raw:
        wc = _parse_wakeword_entry(entry, openclaw_session, speaches_tts_voice, wakeword_ack)
        if wc is not None:
            result.append(wc)
    if not result:
        print("⚠️  wakewords-Block leer/ungültig → Fallback auf 'hey_jarvis'")
        return [
            WakewordConfig(
                bundle="hey_jarvis",
                session=openclaw_session,
                ack=wakeword_ack,
                tts_voice=speaches_tts_voice,
            )
        ]
    return result


def _parse_barge_in(
    raw: dict[str, Any],
    profile_wakewords: list[WakewordConfig],
    wake_rms_min: float,
    openclaw_session: str,
    speaches_tts_voice: str,
    wakeword_ack: str,
) -> BargeInConfig:
    """Baut den optionalen `barge_in:`-Block. Fehlt er, ist Barge-in aus.

    Die Wakeword-Liste faellt bewusst auf die Profil-Wakewords zurueck: Stufe 1
    des Abbruchs benutzt dasselbe, bereits gemessene Modell ("Stopp Gaston" —
    das "Stopp" steckt im Pre-Roll und wird per STT geprueft). Ein eigenes,
    nachtrainiertes Bundle ist spaeter nur ein Eintrag hier.
    """
    raw_bi = raw.get("barge_in") or {}
    _d = BargeInConfig()
    if not raw_bi:
        return _d

    entries_raw = raw_bi.get("wakewords") or []
    wakewords: list[WakewordConfig] = []
    for entry in entries_raw:
        wc = _parse_wakeword_entry(entry, openclaw_session, speaches_tts_voice, wakeword_ack)
        if wc is not None:
            wakewords.append(wc)
    if not wakewords:
        wakewords = list(profile_wakewords)

    rms_raw = raw_bi.get("rms_min")
    ack_raw = raw_bi.get("ack")
    return BargeInConfig(
        enabled=bool(raw_bi.get("enabled", _d.enabled)),
        wakewords=wakewords,
        rms_min=float(rms_raw) if rms_raw is not None else wake_rms_min,
        ack=_d.ack if ack_raw is None else str(ack_raw),
        notify_brain=bool(raw_bi.get("notify_brain", _d.notify_brain)),
        while_speaking=bool(raw_bi.get("while_speaking", _d.while_speaking)),
        beep=bool(raw_bi.get("beep", _d.beep)),
    )


def _parse_profile(name: str, raw: dict[str, Any]) -> Profile:
    """Baut aus dem rohen Profil-Dict ein Profile-Objekt.

    Unterstützt sowohl das *alte* flache Schema (device_index, playback_device, …
    direkt auf Profil-Ebene) als auch das neue geschachtelte Schema (mit
    `mode`, `local_audio`, `respeaker`, `leds`).
    """
    mode = str(raw.get("mode", "local")).lower()
    if mode not in ("local", "respeaker"):
        print(f"⚠️  Unknown mode '{mode}' in profile '{name}' → using 'local'")
        mode = "local"

    # --- Local-Audio: neues Schema hat Vorrang, altes ist Fallback ---
    local_raw = raw.get("local_audio") or raw.get("alsa") or {}
    local_audio = LocalAudio(
        device_index=int(local_raw.get("device_index", raw.get("device_index", 0))),
        playback_device=local_raw.get("playback_device", raw.get("playback_device")),
        rate_in=int(local_raw.get("rate_in", raw.get("rate_in", 16000))),
        resample=bool(local_raw.get("resample", raw.get("resample", False))),
    )

    # --- Respeaker ---
    resp_raw = raw.get("respeaker") or {}
    respeaker = RespeakerAudio(
        host=str(resp_raw.get("host", "")),
        port=int(resp_raw.get("port", 6053)),
        encryption_key=str(resp_raw.get("encryption_key", "")),
        use_speaker=bool(resp_raw.get("use_speaker", True)),
        volume=float(resp_raw.get("volume", 0.8)),
        mitschnitt=bool(resp_raw.get("mitschnitt", False)),
        kanal2_quelle=str(resp_raw.get("kanal2_quelle", "") or ""),
    )

    satelliten = []
    for i, sat_raw in enumerate(raw.get("satelliten") or []):
        satelliten.append(SatellitConfig(
            name=str(sat_raw.get("name") or f"satellit{i + 1}"),
            host=str(sat_raw["host"]),
            port=int(sat_raw.get("port", 6053)),
            encryption_key=str(sat_raw.get("encryption_key", "") or ""),
            volume=float(sat_raw.get("volume", 1.0)),
            http_port=int(sat_raw.get("http_port", 18801 + i)),
            mikro_zu_ton=bool(sat_raw.get("mikro_zu_ton", True)),
            musik_raum=str(sat_raw.get("musik_raum", "") or ""),
            musik_stream=str(sat_raw.get("musik_stream", "") or ""),
        ))

    # --- LEDs: neues Schema + Rückwärtskompatibilität für wled_host ---
    leds_raw = raw.get("leds") or {}
    wled_raw = leds_raw.get("wled") or {}
    ring_raw = leds_raw.get("respeaker_ring") or {}
    wled_host = wled_raw.get("host") or raw.get("wled_host") or "wled.local"
    leds = LedsConfig(
        wled_enabled=bool(wled_raw.get("enabled", True)),
        wled_host=str(wled_host),
        respeaker_ring_enabled=bool(ring_raw.get("enabled", False)),
    )

    # --- Aktuator: neues Schema, analog zum leds-Block ---
    actuator_raw = raw.get("actuator") or {}
    _dact = ActuatorConfig()
    actuator = ActuatorConfig(
        enabled=bool(actuator_raw.get("enabled", _dact.enabled)),
        base_url=str(actuator_raw.get("base_url", _dact.base_url)),
        token_file=str(actuator_raw.get("token_file") or os.path.join(PROJECT_DIR, "voiceact-token.txt")),
        llm_url=str(actuator_raw.get("llm_url", _dact.llm_url)),
        llm_timeout=float(actuator_raw.get("llm_timeout", _dact.llm_timeout)),
        intent_timeout=float(actuator_raw.get("intent_timeout", _dact.intent_timeout)),
        mqtt_host=str(actuator_raw.get("mqtt_host", _dact.mqtt_host)),
        mqtt_port=int(actuator_raw.get("mqtt_port", _dact.mqtt_port)),
        refresh_poll_sec=int(actuator_raw.get("refresh_poll_sec", _dact.refresh_poll_sec)),
        system_prompt=str(actuator_raw.get("system_prompt") or _dact.system_prompt),
        gruppen_regel=str(actuator_raw.get("gruppen_regel") or _dact.gruppen_regel),
        beispiel_saetze=dict(actuator_raw.get("beispiel_saetze") or _dact.beispiel_saetze),
        beispiel_typen=list(actuator_raw.get("beispiel_typen") or _dact.beispiel_typen),
        tor_enabled=bool(actuator_raw.get("tor_enabled", _dact.tor_enabled)),
        tor_prompt=str(actuator_raw.get("tor_prompt") or _dact.tor_prompt),
        tor_gruppen_regel=str(actuator_raw.get("tor_gruppen_regel") or _dact.tor_gruppen_regel),
        # schatten_* sind die Namen vom 2026-09-29 (da war Laya nur Schatten)
        laya_url=str(actuator_raw.get("laya_url") or actuator_raw.get("schatten_url") or _dact.laya_url),
        laya_timeout=float(actuator_raw.get("laya_timeout", _dact.laya_timeout)),
        laya_schwelle=float(actuator_raw.get("laya_schwelle",
                                             actuator_raw.get("schatten_schwelle", _dact.laya_schwelle))),
        laya_rueckfrage=bool(actuator_raw.get("laya_rueckfrage", _dact.laya_rueckfrage)),
        klassifikator=str(actuator_raw.get("klassifikator") or _dact.klassifikator),
        schatten=bool(actuator_raw.get("schatten", _dact.schatten)),
    )
    if actuator.klassifikator not in ("gemma", "laya"):
        print(f"⚠️  actuator.klassifikator '{actuator.klassifikator}' unbekannt — Gemma entscheidet")
        actuator.klassifikator = "gemma"
    if actuator.klassifikator == "laya" and not actuator.laya_url:
        print("⚠️  actuator.klassifikator laya, aber laya_url leer — Gemma entscheidet")
        actuator.klassifikator = "gemma"

    # --- Überwacher: separater Block, analog zu actuator ---
    watcher_raw = raw.get("watcher") or {}
    _dw = WatcherConfig()
    watcher = WatcherConfig(
        enabled=bool(watcher_raw.get("enabled", _dw.enabled)),
        chat_id=str(watcher_raw.get("chat_id", _dw.chat_id)),
        # bot_token leer = Profil-Telegram-Token wird genutzt
        bot_token=str(watcher_raw.get("bot_token", _dw.bot_token)),
        poll_interval=int(watcher_raw.get("poll_interval", _dw.poll_interval)),
        quiet_start=int(watcher_raw.get("quiet_start", _dw.quiet_start)),
        quiet_end=int(watcher_raw.get("quiet_end", _dw.quiet_end)),
        llm_url=str(watcher_raw.get("llm_url", _dw.llm_url)),
        llm_model=str(watcher_raw.get("llm_model", _dw.llm_model)),
        llm_api_key=str(watcher_raw.get("llm_api_key", _dw.llm_api_key)),
        llm_timeout=float(watcher_raw.get("llm_timeout", _dw.llm_timeout)),
        haus_mcp_url=str(watcher_raw.get("haus_mcp_url", _dw.haus_mcp_url)),
        haus_mcp_token=str(watcher_raw.get("haus_mcp_token", _dw.haus_mcp_token)),
        fenster=int(watcher_raw.get("fenster", _dw.fenster)),
        tageszeit=int(watcher_raw.get("tageszeit", _dw.tageszeit)),
    )

    dw_raw = raw.get("dienstwaechter") or {}
    _ddw = DienstWaechterConfig()
    dienstwaechter = DienstWaechterConfig(
        enabled=bool(dw_raw.get("enabled", _ddw.enabled)),
        intervall=max(10.0, float(dw_raw.get("intervall", _ddw.intervall))),
        gnadenfrist=float(dw_raw.get("gnadenfrist", _ddw.gnadenfrist)),
        heilen=bool(dw_raw.get("heilen", _ddw.heilen)),
        max_heilversuche=int(dw_raw.get("max_heilversuche", _ddw.max_heilversuche)),
        heil_abstand=float(dw_raw.get("heil_abstand", _ddw.heil_abstand)),
        ruhe_units=tuple(str(u) for u in dw_raw.get("ruhe_units") or ()),
        dienste=tuple((str(d["name"]), str(d["url"])) for d in dw_raw.get("dienste") or ()),
    )

    um_raw = raw.get("umgebung") or {}
    _dum = UmgebungConfig()
    umgebung = UmgebungConfig(
        enabled=bool(um_raw.get("enabled", _dum.enabled)),
        scharf=bool(um_raw.get("scharf", _dum.scharf)),
        followup_im_laerm=bool(um_raw.get("followup_im_laerm", _dum.followup_im_laerm)),
        laut_faktor=float(um_raw.get("laut_faktor", _dum.laut_faktor)),
        streng_min_hits=int(um_raw.get("streng_min_hits", _dum.streng_min_hits)),
        nah_faktor=float(um_raw.get("nah_faktor", _dum.nah_faktor)),
        gleit_sec=float(um_raw.get("gleit_sec", _dum.gleit_sec)),
        ruhe_stunden=float(um_raw.get("ruhe_stunden", _dum.ruhe_stunden)),
    )

    wp_raw = raw.get("wake_pruefung") or {}
    _dwp = WakePruefungConfig()
    wake_pruefung = WakePruefungConfig(
        enabled=bool(wp_raw.get("enabled", _dwp.enabled)),
        flaeche_grenze=float(wp_raw.get("flaeche_grenze", _dwp.flaeche_grenze)),
        anfang=str(wp_raw.get("anfang", _dwp.anfang) or ""),
        anfang_grenze=float(wp_raw.get("anfang_grenze", _dwp.anfang_grenze)),
        schranke=bool(wp_raw.get("schranke", _dwp.schranke)),
        frist_s=float(wp_raw.get("frist_s", _dwp.frist_s)),
        flaeche_durch=float(wp_raw.get("flaeche_durch", _dwp.flaeche_durch)),
    )

    md_raw = raw.get("musik_ducking") or {}
    _dmd = MusikDuckingConfig()
    musik_ducking = MusikDuckingConfig(
        enabled=bool(md_raw.get("enabled", _dmd.enabled)),
        url=str(md_raw.get("url", _dmd.url)),
        token_file=os.path.expanduser(str(md_raw.get("token_file", _dmd.token_file))),
        raum=str(md_raw.get("raum", _dmd.raum)),
        level=int(md_raw["level"]) if md_raw.get("level") is not None else None,
        lease_s=max(5.0, float(md_raw.get("lease_s", _dmd.lease_s))),
        erneuern_s=max(2.0, float(md_raw.get("erneuern_s", _dmd.erneuern_s))),
        befehle=bool(md_raw.get("befehle", _dmd.befehle)),
    )

    tm_raw = raw.get("timer") or {}
    _dtm = TimerConfig()
    timer = TimerConfig(
        enabled=bool(tm_raw.get("enabled", _dtm.enabled)),
        klingeln=max(1, int(tm_raw.get("klingeln", _dtm.klingeln))),
        klingel_abstand_s=max(1.0, float(tm_raw.get("klingel_abstand_s", _dtm.klingel_abstand_s))),
        nachlauf_max_s=max(0.0, float(tm_raw.get("nachlauf_max_s", _dtm.nachlauf_max_s))),
        nachlauf_min_s=max(0.0, float(tm_raw.get("nachlauf_min_s", _dtm.nachlauf_min_s))),
        nachlauf_faktor=max(0.0, float(tm_raw.get("nachlauf_faktor", _dtm.nachlauf_faktor))),
        ansage=bool(tm_raw.get("ansage", _dtm.ansage)),
        lautsprecher_rueckfall=bool(tm_raw.get("lautsprecher_rueckfall",
                                               _dtm.lautsprecher_rueckfall)),
        senken=tuple(TimerSenkeConfig(str(s["name"]), str(s["url"]), str(s.get("token") or ""))
                     for s in tm_raw.get("senken") or ()),
    )

    as_raw = raw.get("aussprache") or {}
    _das = AusspracheConfig()
    aussprache = AusspracheConfig(
        enabled=bool(as_raw.get("enabled", _das.enabled)),
        sprache=str(as_raw.get("sprache", _das.sprache)),
        llm_url=str(as_raw.get("llm_url", _das.llm_url)),
        llm_model=str(as_raw.get("llm_model", _das.llm_model)),
        llm_api_key=str(as_raw.get("llm_api_key", _das.llm_api_key)),
        min_faelle=int(as_raw.get("min_faelle", _das.min_faelle)),
        englisch=bool(as_raw.get("englisch", _das.englisch)),
    )

    rewind_raw = raw.get("rewind") or {}
    _drw = RewindConfig()
    rewind = RewindConfig(
        enabled=bool(rewind_raw.get("enabled", _drw.enabled)),
        seconds=float(rewind_raw.get("seconds", _drw.seconds)),
        before_trigger_seconds=float(
            rewind_raw.get("before_trigger_seconds", _drw.before_trigger_seconds)
        ),
        marker_mqtt_host=str(rewind_raw.get("marker_mqtt_host") or _drw.marker_mqtt_host),
        marker_mqtt_port=int(rewind_raw.get("marker_mqtt_port", _drw.marker_mqtt_port)),
        marker_topic=str(rewind_raw.get("marker_topic") or _drw.marker_topic),
    )

    mk_raw = raw.get("mikro") or {}
    _dmk = MikroConfig()
    mikro = MikroConfig(
        enabled=bool(mk_raw.get("enabled", _dmk.enabled)),
        standard_minuten=max(1.0, float(mk_raw.get("standard_minuten", _dmk.standard_minuten))),
        mqtt_host=str(mk_raw.get("mqtt_host") or _dmk.mqtt_host),
        mqtt_port=int(mk_raw.get("mqtt_port", _dmk.mqtt_port)),
        mqtt_topic=str(mk_raw.get("mqtt_topic") or _dmk.mqtt_topic),
    )

    gw_raw = raw.get("gewohnheiten") or {}
    _dgw = GewohnheitenConfig()
    gewohnheiten = GewohnheitenConfig(
        enabled=bool(gw_raw.get("enabled", _dgw.enabled)),
        datei=os.path.expanduser(str(gw_raw.get("datei") or _dgw.datei)),
        max_alter_tage=float(gw_raw.get("max_alter_tage", _dgw.max_alter_tage)),
        min_konfidenz=float(gw_raw.get("min_konfidenz", _dgw.min_konfidenz)),
        min_tage=int(gw_raw.get("min_tage", _dgw.min_tage)),
        geraete={str(k): [str(w) for w in v]
                 for k, v in (gw_raw.get("geraete") or _dgw.geraete).items()},
    )

    locale_raw = raw.get("locale") or {}
    _dloc = LocaleConfig()
    locale = LocaleConfig(
        wakeword_ack=str(locale_raw.get("wakeword_ack", _dloc.wakeword_ack)),
        confirmation_prefix=str(locale_raw.get("confirmation_prefix", _dloc.confirmation_prefix)),
        no_reply_fallback=str(locale_raw.get("no_reply_fallback", _dloc.no_reply_fallback)),
        brain_fehler=str(locale_raw.get("brain_fehler", _dloc.brain_fehler)),
        brain_weg=str(locale_raw.get("brain_weg", _dloc.brain_weg)),
        no_reply_vermerk=str(locale_raw.get("no_reply_vermerk", _dloc.no_reply_vermerk)),
        openclaw_voice_instruction=str(locale_raw.get("openclaw_voice_instruction", _dloc.openclaw_voice_instruction)),
        openclaw_marken_regel=str(locale_raw.get("openclaw_marken_regel", _dloc.openclaw_marken_regel)),
        openclaw_voice_erinnerung=str(locale_raw.get("openclaw_voice_erinnerung", _dloc.openclaw_voice_erinnerung)),
        anrede_hinweis=str(locale_raw.get("anrede_hinweis", _dloc.anrede_hinweis)),
        satellit_hinweis=str(locale_raw.get("satellit_hinweis", _dloc.satellit_hinweis)),
        satellit_musik_hinweis=str(locale_raw.get("satellit_musik_hinweis", _dloc.satellit_musik_hinweis)),
        unklar_hinweis=str(locale_raw.get("unklar_hinweis", _dloc.unklar_hinweis)),
        satellit_unklar_hinweis=str(locale_raw.get("satellit_unklar_hinweis",
                                                   _dloc.satellit_unklar_hinweis)),
        gewohnheit_hinweis=str(locale_raw.get("gewohnheit_hinweis", _dloc.gewohnheit_hinweis)),
        timer_hinweis=str(locale_raw.get("timer_hinweis", _dloc.timer_hinweis)),
        thinking_phrases=list(locale_raw.get("thinking_phrases", _dloc.thinking_phrases)),
    )

    wakewords = _parse_wakewords(
        raw,
        openclaw_session=str(raw.get("openclaw_session", "")),
        speaches_tts_voice=str(raw.get("speaches_tts_voice", "")),
        wakeword_ack=locale.wakeword_ack,
    )
    barge_in = _parse_barge_in(
        raw,
        profile_wakewords=wakewords,
        wake_rms_min=float(raw.get("wake_rms_min", 0.0)),
        openclaw_session=str(raw.get("openclaw_session", "")),
        speaches_tts_voice=str(raw.get("speaches_tts_voice", "")),
        wakeword_ack=locale.wakeword_ack,
    )

    return Profile(
        name=name,
        mode=mode,
        local_audio=local_audio,
        respeaker=respeaker,
        leds=leds,
        speaches_base=str(raw.get("speaches_base", "")),
        speaches_stt_model=str(raw.get("speaches_stt_model", "")),
        stt_onnx_model=str(raw.get("stt_onnx_model", "") or ""),
        stt_onnx_threads=int(raw.get("stt_onnx_threads", 8)),
        stt_llamacpp_url=str(raw.get("stt_llamacpp_url", "") or ""),
        stt_llamacpp_kontext=bool(raw.get("stt_llamacpp_kontext", True)),
        stt_llamacpp_sprache=str(raw.get("stt_llamacpp_sprache", "") or ""),
        sprecher_verifikation=bool(raw.get("sprecher_verifikation", False)),
        sprecher_schwelle=float(raw.get("sprecher_schwelle", 0.40)),
        sprecher_abstand=float(raw.get("sprecher_abstand", 0.15)),
        sprecher_schwelle_sicher=float(raw.get("sprecher_schwelle_sicher", 0.0) or 0.0),
        sprecher_verifikation_url=str(raw.get("sprecher_verifikation_url", "") or ""),
        speaches_tts_model=str(raw.get("speaches_tts_model", "")),
        speaches_tts_voice=str(raw.get("speaches_tts_voice", "")),
        openclaw_token=str(raw.get("openclaw_token", "")),
        openclaw_session=str(raw.get("openclaw_session", "")),
        openclaw_stream=bool(raw.get("openclaw_stream", True)),
        openclaw_instructions=bool(raw.get("openclaw_instructions", True)),
        anrede_hinweis=bool(raw.get("anrede_hinweis", False)),
        tts_strom=bool(raw.get("tts_strom", False)),
        antwort_tts_url=str(raw.get("antwort_tts_url", "")),
        antwort_tts_model=str(raw.get("antwort_tts_model", "")),
        antwort_tts_voice=str(raw.get("antwort_tts_voice", "")),
        antwort_tts_stimmen=str(raw.get("antwort_tts_stimmen", "")),
        antwort_tts_namensraum=str(raw.get("antwort_tts_namensraum", "")),
        antwort_tts_timeout=float(raw.get("antwort_tts_timeout", 8.0)),
        satz_planer=bool(raw.get("satz_planer", False)),
        satz_pause_s=float(raw.get("satz_pause_s", 0.35)),
        antwort_tempo=float(raw.get("antwort_tempo", 1.0)),
        satz_planer_voraus=bool(raw.get("satz_planer_voraus", True)),
        satz_planer_bremse=float(raw.get("satz_planer_bremse", 0.0)),
        tts_marken=bool(raw.get("tts_marken", False)),
        telegram_bot_token=str(raw.get("telegram_bot_token", "")),
        telegram_chat_id=str(raw.get("telegram_chat_id", "")),
        tts_prefix=str(raw.get("tts_prefix", "")),
        vad_aggressiveness=int(raw.get("vad_aggressiveness", 3)),
        vad_voice_rms_min=float(raw.get("vad_voice_rms_min", 0.0)),
        vad_silero=bool(raw.get("vad_silero", False)),
        vad_silero_schwelle=float(raw.get("vad_silero_schwelle", 0.3)),
        vad_silero_faktor=float(raw.get("vad_silero_faktor", 2.0)),
        followup_archivieren=bool(raw.get("followup_archivieren", False)),
        wake_rms_min=float(raw.get("wake_rms_min", 0.0)),
        nearmiss_shadow=bool(raw.get("nearmiss_shadow", False)),
        silence_seconds=float(raw.get("silence_seconds", 2.0)),
        silence_chunks_limit=int(raw.get("silence_chunks_limit", 0)),
        command_silence_seconds=float(raw.get("command_silence_seconds", 1.0)),
        command_max_seconds=float(raw.get("command_max_seconds", 8.0)),
        locale=locale,
        actuator=actuator,
        watcher=watcher,
        dienstwaechter=dienstwaechter,
        umgebung=umgebung,
        wake_pruefung=wake_pruefung,
        musik_ducking=musik_ducking,
        timer=timer,
        aussprache=aussprache,
        rewind=rewind,
        mikro=mikro,
        gewohnheiten=gewohnheiten,
        wakewords=wakewords,
        barge_in=barge_in,
        satelliten=satelliten,
    )


def load_profile() -> Profile:
    cfg = _load_yaml()
    name = _detect_profile_name(cfg)
    raw = cfg["profiles"][name]
    profile = _parse_profile(name, raw)
    print(f"🖥️  Profile: {name} (hostname: {socket.gethostname()}, mode: {profile.mode})")
    return profile


# --- Konstanten, die profil-unabhängig sind ---
_HOME = os.path.expanduser("~")
WORKSPACE = os.path.join(_HOME, ".openclaw", "workspace")
PIPER_MODEL_EMO = os.path.join(_HOME, "openclaw_voice_assist", "models", "piper", "de_DE-thorsten_emotional-medium.onnx")
PIPER_MODEL = os.path.join(_HOME, "openclaw_voice_assist", "models", "piper", "de_DE-thorsten-low.onnx")
PIPER_OUT = os.path.join(WORKSPACE, "ja.wav")
WHISPER_MODEL = "small"
WHISPER_LANGUAGE = "de"

OPENCLAW_RESPONSES_URL = "http://127.0.0.1:18789/v1/responses"
OPENCLAW_TIMEOUT = 300
# SSE-Stream: während langer Tool-Phasen kommen minutenlang keine Bytes —
# der Read-Timeout muss den kompletten Agentic-Loop überleben, sonst reißt
# die Verbindung kurz vor der fertigen Antwort ab (Vorfall 2026-07-02).
OPENCLAW_STREAM_TIMEOUT = 600
# Hauptschleife wartet maximal so lange auf reply_done_event; deckt den
# Stream-Timeout plus Rest ab. Verspätete Antworten werden trotzdem noch
# gesprochen (Worker-Thread läuft weiter, LED-Reset übernimmt der Worker).
OPENCLAW_OVERALL_TIMEOUT = OPENCLAW_STREAM_TIMEOUT + 60

# Aus der (gitignorierten) config.yaml statt als Konstante im Repo — sonst
# stünde eine echte interne Adresse öffentlich. Leer = Stimmungsanalyse aus.
VOICE_ANALYSIS_BASE = str(_load_yaml().get("voice_analysis_base", ""))

SPEACHES_TIMEOUT = 15
SPEACHES_RETRY_COOLDOWN = 60

# Wakeword-Bundles (Wakeword-Studio, Teil 1 der Spec): models/wakewords/<name>/
# mit manifest.yaml + .tflite. Existiert kein Bundle-Verzeichnis für einen
# konfigurierten Namen, wird er als eingebauter openwakeword-Modellname
# durchgereicht (z.B. 'hey_jarvis', 'alexa').
WAKEWORDS_DIR = os.path.join(PROJECT_DIR, "models", "wakewords")

# Audio-Parameter (Wakeword läuft immer auf 16 kHz mono int16)
RATE_OW = 16000
CHUNK_SIZE = 1280
CHANNELS = 1
VAD_FRAME_SIZE = int(RATE_OW * 20 / 1000)
SILENCE_CHUNKS_LIMIT = 25
MIN_SPEECH_CHUNKS = 4

MAX_FOLLOWUP_ROUNDS = 3
# Wie oft der Aktuator bei VERDICT_UNKLAR nachfragt, bevor er aufgibt. Eins:
# eine zweite Rückfrage zum selben verhörten Wort bringt nichts, die STT hört
# es wieder gleich falsch — sie nervt nur.
MAX_UNKLAR_ROUNDS = 1
FOLLOWUP_BEEP_PATH = os.path.join(WORKSPACE, "followup_beep.wav")
# Abbruch-Signal (Barge-in): zwei kurze FALLENDE Toene, damit es sich vom
# steigenden Follow-up-Beep hoerbar unterscheidet — "ich habe aufgehoert"
# gegen "ich hoere jetzt zu".
ABORT_BEEP_PATH = os.path.join(WORKSPACE, "abort_beep.wav")
# Satelliten ohne Ring (Ava): "Mikrofon ist zu", ein einzelner fallender Gleitton
MIKRO_ZU_BEEP_PATH = os.path.join(WORKSPACE, "mikro_zu_beep.wav")
# Küchentimer: Zustand (überlebt Neustarts) und Klingelton für den Lautsprecher
TIMER_STATE_PATH = os.path.join(WORKSPACE, "timer.json")
TIMER_KLINGEL_PATH = os.path.join(WORKSPACE, "timer_klingel.wav")
# Timer-Befehle, die der Schnellweg selbst erledigt hat (der Brain sieht sie nicht)
TIMER_LOG_PATH = os.path.join(WORKSPACE, "timer_turns.log")
MUSIK_LOG_PATH = os.path.join(WORKSPACE, "musik_turns.log")
LAST_REPLY_WAV = os.path.join(WORKSPACE, "last_reply.wav")
LAST_REPLY_TXT = os.path.join(WORKSPACE, "last_reply.txt")

# Endpointing-Telemetrie: eine JSONL-Zeile pro Aufnahme/Follow-up zum
# empirischen Tunen von silence_seconds (Pausen-Verhalten je Sprecher).
ENDPOINT_LOG_PATH = os.path.join(WORKSPACE, "endpoint.log")
# Eine JSONL-Zeile je Wakeword-Entscheidung (Trigger + Near-Miss) — Datenbasis
# fürs Sweepen der Gate-Parameter und fürs Wakeword-Nachtraining.
WAKE_LOG_PATH = os.path.join(WORKSPACE, "wake_events.log")
# Spiegel-Kanal des Aktuators: eine JSONL-Zeile je Schalt-Turn, den der
# Aktuator selbst erledigt hat (der Brain sieht diese Turns nicht). Bewusst
# ein EIGENER lokaler Log statt Haus-Session oder Telegram — Schaltvorgänge
# sollen weder die Gesprächs-Session zumüllen noch im Chat auftauchen.
# Das ist das Rohmaterial für den späteren Aktuator-Überwacher.
ACTUATOR_LOG_PATH = os.path.join(WORKSPACE, "actuator_turns.log")
# Jede Entscheidung der Torfrage (ja UND nein) — Rohmaterial zum Nachtunen.
# Bewusst NICHT in actuator_turns.log: der Überwacher meldet dort jede Zeile,
# deren Status nicht "ausgefuehrt" ist, und die Nein-Zeilen sind die Mehrheit.
ACTUATOR_TOR_LOG_PATH = os.path.join(WORKSPACE, "actuator_tor.log")
# Schattenbetrieb (actuator.schatten_url): je Satz die echte Entscheidung und
# die des Schatten-Klassifikators nebeneinander. Auswertung:
# tools/aktuator_vergleich.py --schatten
ACTUATOR_SCHATTEN_LOG_PATH = os.path.join(WORKSPACE, "actuator_schatten.log")
# Doppelbefehle mit „und“ (services/aktuator_und.py): je zerlegtem Satz die
# Teile, ihre Ausgaenge und ob geschaltet wurde oder der Brain dran ist.
# Eigene Datei aus demselben Grund wie actuator_tor.log.
ACTUATOR_UND_LOG_PATH = os.path.join(WORKSPACE, "actuator_und.log")
# Mikro stumm (services/mikro_stumm.py): Zustand über Neustarts, und jede
# Schaltung samt Quelle (sprache, mqtt, brain, zeit, Knopf am Gerät).
MIKRO_STATE_PATH = os.path.join(WORKSPACE, "mikro.json")
MIKRO_LOG_PATH = os.path.join(WORKSPACE, "mikro.log")

# Aufnahme-Hard-Cap (Silence-Detection beendet normal früher).
# 30 s erlaubt einen längeren Enrolment-Satz: "lerne meine Stimme, ich bin Jochen,
# und erzähle dir jetzt eine kleine Geschichte ..."
RECORDING_MAX_SEC = 30.0

# Voice-Workspace: Live-Aufnahme + Sprecher-Referenzen
VOICE_DIR = os.path.join(WORKSPACE, "voice")
LAST_RECORDING_PATH = os.path.join(VOICE_DIR, "last_recording.wav")
# Trigger-Audio-Archiv: pro Wakeword-Trigger der Mic-Mitschnitt rund ums
# Wakeword (Ringpuffer, ~3 s vor Trigger) + die anschließende Aufnahme.
# Zweck: False-Positive-Analyse und Retraining mit echten FP-Clips als
# adversarial negatives (Wakeword-Studio auf ai-stack) — die starken FPs
# (Peaks 0.94-0.98, Logs 2026-07-08..13) sind score-seitig nicht filterbar.
TRIGGER_AUDIO_DIR = os.path.join(VOICE_DIR, "triggers")
TRIGGER_AUDIO_MAX_AGE_DAYS = 30
# Dauerhafter Korpus: das Archiv oben löscht sich nach 30 Tagen selbst, die
# LABELS dazu (wake_review.jsonl, per Ohr gefällt) leben unbegrenzt weiter.
# Am 2026-08-22 hat ein Service-Neustart 56 Dateien aufgeräumt, darunter das
# Audio zu 6 Ohr-Urteilen — die Messbasis von tools/wake_rms_replay.py schrumpfte
# still von 26 auf 20 belegte Fehltrigger. Gelabelte Clips gehören deshalb aus
# dem selbstlöschenden Verzeichnis heraus: tools/wake_corpus.py sichert sie
# hierher, und _cleanup_trigger_audio verschont ungesicherte Ohr-Urteile.
WAKE_CORPUS_DIR = os.path.join(VOICE_DIR, "corpus")
# Ohr-Urteile (tools/review_audio.py). Hier, weil auch der Laufzeit-Cleanup sie
# kennen muss — nicht nur die Werkzeuge.
WAKE_REVIEW_PATH = os.path.join(WORKSPACE, "wake_review.jsonl")
SPEAKERS_DIR = os.path.join(VOICE_DIR, "speakers")
SPEAKER_ORIGINALS_DIR = os.path.join(VOICE_DIR, "originals")
SPEAKER_VOICES_PATH = os.path.join(VOICE_DIR, "speaker_voices.json")
# Eigene Stimmen des Antwort-Dienstes (services/stimmen.py), privat.
STIMMEN_DIR = os.path.join(VOICE_DIR, "stimmen")
# Gerechnete feste Sätze je Stimme („Ja?“, Denk-Phrasen), abgeleitet, nicht privat.
STIMMEN_CACHE_DIR = os.path.join(VOICE_DIR, "stimmen_cache")
# Satz-Planer (services/satz_planer.py): gelernter Stand und Protokoll je Satz.
SATZ_PLANER_ZUSTAND = os.path.join(VOICE_DIR, "satz_planer_zustand.json")
SATZ_PLANER_PROTOKOLL = os.path.join(VOICE_DIR, "satz_planer.jsonl")
# Eingereichte Proben in Arbeit (services/stimmen_eingang.py), privat.
STIMMEN_EINGANG_DIR = os.path.join(VOICE_DIR, "stimmen_eingang")
# Wo OpenClaw Telegram-Dateien ablegt; nur von dort nimmt der Eingang Proben.
OPENCLAW_MEDIA_DIRS = [os.path.join(_HOME, ".openclaw", "media"),
                       os.path.join(WORKSPACE, "media")]

# Wer zuletzt per Stimme gesprochen hat — geschrieben nach JEDEM Voice-Turn,
# gelesen von Werkzeugen AUSSERHALB dieses Repos (siehe SPEAKER_STATE.md), die
# vor einer folgenreichen Aktion wissen müssen, ob gerade ein bekannter Sprecher
# am Mikrofon war. Bewusst eine Datei und kein Prompt-Hinweis: das Sprachmodell
# soll daran nicht vorbeireden können.
CURRENT_SPEAKER_PATH = os.path.join(VOICE_DIR, "current_speaker.json")

# Schwellwert für „lange Pause" (Sekunden): Eine temporäre, besitzergebundene
# Stimme (per voice_set_voice ohne for_speaker gesetzt) bleibt nur erhalten,
# solange derselbe Sprecher innerhalb dieser Zeit weiterspricht. Vergeht mehr
# Zeit, fällt apply_speaker_default auf den Profil-Default (Thorsten) zurück.
VOICE_RESET_PAUSE_SEC = 180

# Lokaler Enrolment-HTTP-Server (von OpenClaw-Tool angesprochen)
ENROLL_SERVER_HOST = "127.0.0.1"
ENROLL_SERVER_PORT = 18791

# Lokaler Speak-HTTP-Server (OpenClaw kann Text vorlesen lassen)
SPEAK_SERVER_HOST = "127.0.0.1"
SPEAK_SERVER_PORT = 18792

DIARIZATION_TIMEOUT = 15
# Maximale Wartezeit auf Diarization-Ergebnis nach STT-Fertigstellung
DIARIZATION_JOIN_TIMEOUT = 2.0

"""Hauptloop und State-Machine."""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime

import numpy as np
import webrtcvad

from voice_assistant.audio.alsa import AlsaSink, AlsaSource
from voice_assistant.audio.respeaker import RespeakerSink, RespeakerSource
from voice_assistant.audio.satellit import hinweis_fuer, mit_satelliten
from voice_assistant.config import (
    ACTUATOR_LOG_PATH,
    ACTUATOR_TOR_LOG_PATH,
    ACTUATOR_UND_LOG_PATH,
    DIARIZATION_JOIN_TIMEOUT,
    ABORT_BEEP_PATH,
    TIMER_KLINGEL_PATH,
    TIMER_LOG_PATH,
    TIMER_STATE_PATH,
    MUSIK_LOG_PATH,
    ENDPOINT_LOG_PATH,
    FOLLOWUP_BEEP_PATH,
    LAST_RECORDING_PATH,
    MAX_FOLLOWUP_ROUNDS,
    MAX_UNKLAR_ROUNDS,
    MIN_SPEECH_CHUNKS,
    OPENCLAW_OVERALL_TIMEOUT,
    PIPER_OUT,
    STIMMEN_DIR,
    STIMMEN_CACHE_DIR,
    SATZ_PLANER_PROTOKOLL,
    SATZ_PLANER_ZUSTAND,
    STIMMEN_EINGANG_DIR,
    OPENCLAW_MEDIA_DIRS,
    RATE_OW,
    RECORDING_MAX_SEC,
    SILENCE_CHUNKS_LIMIT,
    TRIGGER_AUDIO_DIR,
    TRIGGER_AUDIO_MAX_AGE_DAYS,
    VAD_FRAME_SIZE,
    VOICE_ANALYSIS_BASE,
    VOICE_DIR,
    WAKE_CORPUS_DIR,
    WAKE_LOG_PATH,
    WAKE_REVIEW_PATH,
    WORKSPACE,
    Profile,
    WakewordConfig,
    load_profile,
)
from voice_assistant.services import aktuator_schatten, aktuator_und, gewohnheiten, telegram
from voice_assistant.services import speaches as speaches_mod
from voice_assistant.services.actuator import (
    Actuator,
    VERDICT_AUSFUEHRBAR,
    VERDICT_KEIN_KOMMANDO,
    VERDICT_UNKLAR,
)
from voice_assistant.services.diarization import (
    STATUS_AUSGEFALLEN,
    STATUS_BEKANNT,
    STATUS_UNBEKANNT,
    SpeachesDiarizer,
    SpeakerVerdict,
)
from voice_assistant.services.speaker_state import write_current_speaker
from voice_assistant.services.sprecher_verifikation import SprecherVerifikation
from voice_assistant.services.mood import MoodAnalyzer
from voice_assistant.services.enroll_server import start_enroll_server
from voice_assistant.services.speak_server import start_announce_worker, start_speak_server
from voice_assistant.services import mikro_parser, musik_parser, stotter_marke, timer_parser
from voice_assistant.services.kuechentimer import STOPP_NACHLAUF_S as TIMER_STOPP_NACHLAUF_S
from voice_assistant.services.kuechentimer import ist_stopp as ist_timer_stopp
from voice_assistant.services.voice_control import VoiceController
from voice_assistant.services.leds import (
    LED_BOOT, LED_IDLE, LED_WAKEWORD, LED_RECORDING,
    LED_STT, LED_CONFIRMATION, LED_ERROR, LED_NEAR_MISS, LED_FOLLOWUP, LED_END,
    LedDirector, RespeakerRing, WledLeds,
)
from voice_assistant.services.speaches import SpeachesState
from voice_assistant.services.stt import (
    LlamaCppAsrStt, LocalWhisperStt, OnnxAsrStt, SpeachesStt, SttPipeline, chunks_to_wav_bytes,
)
from voice_assistant.services.stimmen import (
    AntwortTts, StimmenLager, feste_saetze, stt_pruefer, wav_dauer,
)
from voice_assistant.services.stimmen_eingang import StimmenEingang
from voice_assistant.services.tts import (
    ReplySpeaker,
    prerender_abort_beep,
    SpeachesTts,
    ThinkingWorker,
    prerender_followup_beep,
    prerender_mikro_zu_beep,
    prerender_ja,
    rerender_ja_speaches,
)
from voice_assistant.state import (
    STATE_FOLLOWUP,
    STATE_LISTENING,
    STATE_PAUSE,
    STATE_PROCESSING,
    STATE_RECORDING,
    STATE_WAITING,
    announce_queue,
    ansage_wartet,
    current_state,
    pending_reply_text,
    reply_done_event,
    lebenszeichen,
    tts_lock,
    turn_control,
    voice_state,
)
from voice_assistant.wakeword.openwakeword_engine import OpenWakewordEngine
from voice_assistant.wakeword.respeaker import RespeakerWakeword
from voice_assistant.anrede import anrede_im_text
from voice_assistant.bargein import BargeInDetector, BargeInHit, BargeInMiss
from voice_assistant.nearmiss_shadow import NearMissShadow
from voice_assistant.wake_pruefung import (
    TIMEOUT_SEC as _PRUEF_TIMEOUT,
    VERWORFEN as _SCHRANKE_VERWORFEN, WARTEN as _SCHRANKE_WARTEN,
    WakePruefung, entscheid as _schranke_entscheid, woerter_nach_wakewort,
)
from voice_assistant.ack_echo import ohne_ack_echo
from voice_assistant.rewind import RewindBuffer
from voice_assistant.wake_gate import gate_passed as _gate_passed, required_peak as _required_peak
from voice_assistant.wake_rms import loudest_window_rms
from voice_assistant import umgebung as _umgebung
from voice_assistant import sprache_vad as _sprache_vad
from voice_assistant.workers import Workers


_STOP_CORE = r'(stopp?|halt|aus|abbrechen)'

# Ein-Satz-Kommando: nach dem Trigger wird das "Ja?" nicht sofort gespielt,
# sondern ACK_DELAY_SEC lang der VAD beobachtet. Wird weitergesprochen, kommt
# gar kein "Ja?" (LED-Ring reicht als Rückmeldung). Bleibt es still, wird
# "Ja?" gespielt wie bisher. Zusammen mit _PRE_ROLL_SEC ergibt das den
# Ein-Satz-Betrieb: die LED quittiert sofort, der Anfang geht nicht verloren.
# Follow-up: so lange darf nach dem Beep niemand sprechen, bevor das Fenster
# zugeht (siehe STATE_FOLLOWUP).
_FOLLOWUP_START_SEC = 10.0
# Sprachanteil, den eine Follow-up-Aufnahme fuer die STT braucht (echte
# Aeusserungen >= 50 %, Hintergrund ~14 %, der eigene Beep allein ~12 %).
_FOLLOWUP_MIN_VAD = 0.20
# Leise UND fremd: eine Follow-up-Aufnahme, deren Spitze (vor der
# STT-Normalisierung) darunter liegt und deren Sprecher `unbekannt` ist, geht
# nicht an den Brain. Gemessen 2026-10-21 ueber 83 Follow-ups mit
# Sprecher-Verifikation (Journal seit 2026-10-05, nach Text und Kontext
# beurteilt, nicht gehoert): die 7 mit Spitze < 2200 waren alle Fernseher,
# Hintergrund oder Halluzination ("Ich bin ein kleiner Junge." bei 622),
# Aehnlichkeit <= 0,23; die leisesten echten Antworten (2341-2783) alle
# `bekannt`. Die Verifikation allein taugt nicht: kurze echte Antworten
# liegen tief ("Dem Monitor ein", 9893, 0,10). Gain-abhaengig (ReSpeaker),
# nach Hardware-Wechsel neu messen. Satelliten sind ausgenommen (andere Skala).
_FOLLOWUP_LEISE_SPITZE = 2500
_ACK_DELAY_SEC = 0.4
# Verspätetes "Ja?" (2026-11-08): stehen in Qwens Text des Wake-Clips so viele
# Wörter hinter dem Wakewort, war der Befehl schon gesagt, als der Trigger
# feuerte — kein "Ja?", sondern Kommando-Nachlauf. Im Archiv 7 von 7 echten
# Rufen mit gespieltem "Ja?" und ≥ 2 Wörtern ("Gastor, gut Nacht.", "…
# schaltet das Tischlicht aus."). Braucht die Wake-Schranke (sonst kein Text
# rechtzeitig). Erfindet Qwen Wörter, fängt _ist_nur_wakewort den Turn.
_BEFEHL_IM_CLIP_WOERTER = 2
# Echo des eigenen "Ja?" (2026-11-08): die Echo-Unterdrückung lässt es durch,
# über 124 archivierte Aufnahmen endet der Pegelstoß im Median 0,76 s, p90
# 0,88 s nach dem Abspielbefehl. Qwen liest ihn mal "Ja.", mal "So. Da.",
# "Danke." — am Text nicht zu fassen. Deshalb zählt der VAD in diesem Fenster
# keine Sprache (das Audio bleibt). Kommt danach eine Dialog-Nachlauflänge
# lang keine Sprache, endet die Aufnahme als "keine Sprache" (so schnell wie
# vorher, als das Echo die Aufnahme beendete) und geht nicht an den Brain.
# Sicher, weil ein "Ja?" nur noch läuft, wenn im Wake-Clip höchstens ein Wort
# hinter dem Wakewort stand (_BEFEHL_IM_CLIP_WOERTER): ein Befehl im Pre-Roll
# bekommt kein "Ja?" mehr. Am Archiv: 13 von 14 solcher Befehle hätten kein
# "Ja?" bekommen, der 14. lag unter der Schranke. Verworfen, weil gemessen:
# das Echo aus dem Audio schneiden (Qwen erfindet dann Sätze, echte Befehle
# gingen kaputt) und nur 10 s warten (14 Befehle im Pre-Roll verloren).
_ACK_ECHO_SEC = 1.0
# Seit 2026-11-09 kann das "Ja?" aus dem Antwort-Dienst kommen und ist dann
# länger als Pipers 0,3 s. Das Fenster ist mindestens _ACK_ECHO_SEC und
# reicht bis Ende des "Ja?" plus diesen Nachhall (0,3 + 0,7 = die alte 1 s).
_ACK_ECHO_NACH_SEC = 0.7
# Sprache (Summe, nicht am Stück), die eine Aufnahme enthalten muss, bevor der
# straffe Kommando-Nachlauf greifen darf. Der Ausklang des Wakewords liefert
# typisch 1–2 Chunks (~0,16 s) — 0,5 s liegt sicher darüber und ist von jedem
# echten Kommando nach einem halben Wort erreicht.
_COMMAND_MIN_SPEECH_SEC = 0.5
# Für diese Sperre zählt nur Sprache, die mindestens diesen Anteil vom Pegel
# des Wakeworts erreicht (lautestes 300-ms-Fenster, wie beim Pegel-Gate).
# Anlass 2026-10-04 13:47 (20261004_134706): "Gaston", dann gewartet — eine
# leisere Stimme im Hintergrund (RMS 100–700 gegen 1430 beim Wakewort,
# Grundton 213 statt 127 Hz) erfüllte die 0,5 s, der Kommando-Modus wurde
# scharf und schnitt nach 1 s Stille: Transkript "Gaston.". Mit 0,25 wären
# dort 6 statt 25 Chunks gezählt worden. Nicht gegen das Archiv vermessen
# (Jochen, 2026-10-04: bewusst verzichtet) — der Fehlschlag ist gutmütig:
# ein leise gesprochenes Kommando bekommt den Dialog-Nachlauf (2 s statt 1 s).
_COMMAND_MIN_LEVEL_RATIO = 0.25

# Pre-Roll: so viel Audio VOR dem Trigger wird der Aufnahme vorangestellt.
#
# Der Trigger fällt rund 0,4 s nach dem Ende des gesprochenen Wakeworts (die
# openwakeword-Scores steigen erst am Wortende, dann muss der Streak noch
# auslaufen). Wer durchspricht, hat in dieser Zeit schon das erste Wort des
# Kommandos gesagt — es steckt im wake_ring, der bis 2026-07-28 verworfen
# wurde. Genau das war der abgeschnittene Anfang:
#   "Gaston Wohnzimmerrollo auf 70%"  → aufgenommen ab "…mmerrollo"
#                                     → STT "Manolo auf 70 Prozent" → alle_rollos
#
# Gemessen an vier archivierten Ein-Satz-Triggern (2026-07-27 20:42–20:44,
# wake+rec neu zusammengesetzt und gegen Speaches transkribiert):
#   Pre-Roll 0,0 s: "Manolo auf 70 Prozent" / "Rollo auf 70%"   (Ziel verfehlt)
#   Pre-Roll 0,4 s: "und Simarolo auf 70 Prozent"               (Schnitt im Wort)
#   Pre-Roll 1,2 s: "Gastau wohnt in Marallo auf 70%"           (Schnitt im "Gaston")
#   Pre-Roll 1,5 s: "Gastau, Wohnzimmerlollo auf 70%"           (vollständig)
# Ein Schnitt MITTEN im Wakewort ist schlechter als gar keiner — deshalb
# großzügig davor schneiden und das Wakewort mitschicken, statt es auf 100 ms
# genau treffen zu wollen. Dass "Gaston" (oder ein Verhörer davon) mit im
# Transkript steht, kostet nichts: gegen den echten Aktuator-Prompt gemessen
# (16 Fälle, 11 davon mit vorangestelltem "Gastau/Gastraum/Gastronom/…") —
# das Ziel wurde in allen Fällen richtig getroffen, eine eigene Anrede-Regel
# im Prompt war nicht nötig. Der Brain liest es ohnehin als Anrede.
_PRE_ROLL_SEC = 1.5

# Lesbare Zustandsnamen fuer den Rueckspul-Puffer (rewind.py) — dort stehen
# sie in der JSON neben dem Audio, und eine 3 sagt beim Anhoeren nichts.
_STATE_NAMEN = {
    STATE_LISTENING: "leerlauf",
    STATE_RECORDING: "aufnahme",
    STATE_PROCESSING: "stt",
    STATE_WAITING: "antwort",
    STATE_PAUSE: "pause",
    STATE_FOLLOWUP: "followup",
}
# 'bitte' war hier drin und hat jedes höfliche Schaltkommando verschluckt:
# "Schalt das Küchenlicht bitte aus" matchte über ANY(bitte)+CORE(aus) als
# Abbruch, die Anfrage starb wortlos (live beobachtet 2026-07-25 22:46).
# Eine Höflichkeitsfloskel steht in Abbrüchen wie in normalen Befehlen —
# sie trägt kein Signal und gehört deshalb nicht ins Muster.
_STOP_ANY = r'(stopp?|halt|aus|abbrechen|nein)'
# Im Follow-up reicht ein einzelnes "stop"/"stopp" — TV/Hintergrund-Wörter sollen nicht blockieren.
# Das optionale "gast…" davor: im Barge-in steckt das Wakewort im Pre-Roll, und
# die STT zieht "Gaston stopp" gern zu einem Wort zusammen. Am 2026-09-25 kam
# so "Gastostop." an, war kein Abbruch, ging als neuer Auftrag an den Brain —
# und der Nutzer hörte "Ich habe verstanden: Gastostop."
_STOP_PATTERN_FOLLOWUP = re.compile(r'\b(?:gast\w*?)?stopp?\b', re.IGNORECASE)
# Bei Erstanfrage muss eine 2-Wort-Kombi vorliegen, davon mind. eines ein Kern-Abbruchwort.
# Trenner ist \W+ (Whitespace ODER Satzzeichen), weil das STT die Wörter oft mit Kommas
# liefert ("Stopp, stopp, halt") — reiner \s+ würde das verfehlen.
_STOP_PATTERN_FIRST = re.compile(
    rf'\b{_STOP_CORE}\W+{_STOP_ANY}\b|\b{_STOP_ANY}\W+{_STOP_CORE}\b',
    re.IGNORECASE,
)


def _is_stop_command(text: str, followup_round: int) -> bool:
    if not text:
        return False
    if followup_round > 0:
        return bool(_STOP_PATTERN_FOLLOWUP.search(text))
    return bool(_STOP_PATTERN_FIRST.search(text))


# Ein Follow-up darf auch mit "Danke" enden statt mit "Stopp" — das ist die
# hoeflichere Form (Jochen, 2026-10-03). Vorher ging "Danke." als Auftrag an
# den Brain, der darauf antwortete und die naechste Follow-up-Runde oeffnete
# (Journal: "Danke." in Runde 2/3, "Danke, wunderbar." in Runde 3/3).
#
# Anders als "stopp" zaehlt "Danke" nur, wenn der GANZE Satz ein Dank ist:
# "Danke dir. Trag das gleich fuer morgen ein." (ebenfalls echt) ist ein
# Auftrag. Erlaubt sind neben dem Dank nur Fuellwoerter und die Anrede —
# "gast…" deckt die STT-Verhoerer des Wakeworts ab wie beim Stopp-Muster.
#
# Nur im echten Follow-up (siehe Aufruf), nicht im Barge-in: dort schreibt
# ein Stopp-Wort ein Fehltrigger-Label auf den abgebrochenen Clip, und ein
# "Danke" mitten in der Antwort sagt darueber nichts.
_DANK_FUELL = frozenset("""
    vielen herzlichen schön schoen sehr dir euch ihnen
    gut super wunderbar prima toll perfekt klasse spitze passt
    ok okay alles klar ja jo na
    das wars war's war s reicht erstmal erst mal soweit
    mister mr handy
""".split())


def _is_dank_abschluss(text: str) -> bool:
    woerter = re.findall(r"[\wäöüß']+", (text or "").lower())
    if not any(w.startswith("dank") for w in woerter):
        return False
    return all(w.startswith("dank") or w.startswith("gast") or w in _DANK_FUELL
               for w in woerter)


def _ist_nur_wakewort(text: str, bundle: str) -> bool:
    """Besteht das Transkript nur aus dem Wakewort (oder einem Verhörer davon)?

    Dann hat der Nutzer auf das "Ja?" gewartet, und die Aufnahme wurde zu früh
    beendet — etwa weil Hintergrundsprache die Ein-Satz-Einstufung auslöste
    (2026-10-04 13:47: "Ich habe verstanden: Gaston."). Das Transkript selbst
    ist der Beleg, unabhängig davon, warum der Schnitt kam.

    Verglichen wird ohne Leer- und Satzzeichen gegen den Bundle-Namen
    (``hey_jarvis`` → ``heyjarvis``). Verhörer: gleicher Anfang (4 Zeichen),
    Länge ±2 ("Gastro", "Gastón"). "Gastostop" fällt bewusst heraus — da steckt
    mehr drin als der Name.
    """
    t = re.sub(r"[^\wäöüß]|_", "", (text or "").lower())
    w = re.sub(r"[^\wäöüß]|_", "", (bundle or "").lower())
    if not t or len(w) < 4:
        return False
    return t == w or (t[:4] == w[:4] and abs(len(t) - len(w)) <= 2)


# Aktuator-Handshake: Ja/Nein-Antwort auf eine Rückfrage (z.B. "alle Rollos"
# bei kosten=hoch). Nein zuerst prüfen — bei Mehrdeutigkeit lieber sicher
# abbrechen als versehentlich schalten.
_YES_PATTERN = re.compile(r'\b(ja|jawohl|jo|joa|okay|ok|klar|genau|richtig|bestätige|bestätigt|sicher)\b', re.IGNORECASE)
_NO_PATTERN = re.compile(r'\b(nein|nee|ne|nicht|abbrechen|stopp?|halt|lass)\b', re.IGNORECASE)


def _is_no(text: str) -> bool:
    return bool(text) and bool(_NO_PATTERN.search(text))


def _is_yes(text: str) -> bool:
    return bool(text) and bool(_YES_PATTERN.search(text))


def _save_last_recording(audio_chunks: list) -> None:
    """Speichert die aktuelle Aufnahme als WAV unter LAST_RECORDING_PATH.

    Wird nach jeder Sprach-Aufnahme gerufen — der OpenClaw-Enrolment-Tool
    kopiert dieselbe Datei dann nach speakers/<name>.wav.
    """
    try:
        os.makedirs(VOICE_DIR, exist_ok=True)
        with open(LAST_RECORDING_PATH, "wb") as f:
            f.write(chunks_to_wav_bytes(audio_chunks))
    except Exception as e:
        print(f"⚠️  Failed to save last_recording.wav: {e}")


def _save_trigger_audio(audio_chunks: list, bundle: str, kind: str, trigger_id: str) -> None:
    """Archiviert Trigger-Audio unter TRIGGER_AUDIO_DIR (best-effort).

    kind='wake': Ringpuffer-Mitschnitt rund ums Wakeword (Retraining-Clip),
    kind='rec': die anschließende Aufnahme (Quell-Identifikation TV/Radio/…),
    kind='nearmiss': Streak, der das Gate NICHT passiert hat — der eigentlich
      interessante Fall fürs Nachtraining (echter Ruf, der nicht ankam) bzw.
      für die FP-Bewertung eines gelockerten Gates (Gerede, das fast durchkam).
      Nur mit diesen Clips lässt sich min_hits/min_peak messen statt raten.
    """
    if not audio_chunks:
        return
    try:
        os.makedirs(TRIGGER_AUDIO_DIR, exist_ok=True)
        path = os.path.join(TRIGGER_AUDIO_DIR, f"{trigger_id}_{bundle}_{kind}.wav")
        with open(path, "wb") as f:
            f.write(chunks_to_wav_bytes(list(audio_chunks)))
    except Exception as e:
        print(f"⚠️  Trigger-Audio ({kind}) nicht gespeichert: {e}")


# Kommando-Deckel verlängern, solange noch laut gesprochen wird: höchstens so
# lange darf der letzte laute Sprach-Chunk (≥ _COMMAND_MIN_LEVEL_RATIO des
# Wakewort-Pegels) zurückliegen. Anlass 2026-12-13 15:22: „Trag mal bitte in
# den Kalender ein … am Freitag und Samstag früh, aber“ — durchgesprochen,
# Ein-Satz, Kommando-Modus, nach 8 s abgeschnitten. Seit 2026-11-08 endeten
# 12 von 141 Kommando-Aufnahmen am Deckel, nach Transkript fast alle lange
# Aufträge (07.12., 12.12. ebenso abgeschnitten); seit der Anfangs-Schranke
# kommt kaum noch Fernsehen durch, gegen das der Deckel einst gedacht war.
# Ein leiser Fernseher dahinter hält die Aufnahme nicht offen (Pegelregel),
# der Nachlauf bleibt 1 s. Nicht gegen das Archiv vermessen (Jochen:
# „einfach und klar“).
_DECKEL_NOCH_LAUT_SEC = 1.0
# Und nur, wenn bis zum Deckel mindestens die Hälfte laut gesprochen wurde.
# Anlass 2026-12-19 17:39: „So, spiel die Musik weiter.“, danach 5 s fast
# Stille, ein lautes Geräusch bei ~9 s machte den Kommando-Modus erst am Deckel
# scharf, und die Regel oben verlängerte um 3,6 s (laut 0,84 s von 8). Über
# alle Deckel-Fälle im endpoint.log: die 19 abgeschnittenen echten Aufträge
# lagen bei 0,60–0,87, dieser Fall bei 0,10, der Fehltrigger 15:49 bei ~0,4.
_DECKEL_MIN_LAUT_ANTEIL = 0.5


def _deckel_verlaengern(
    turn_mode: str, schon_verlaengert: bool, bargein_round: int, seit_laut_s: float,
    laut_s: float = 0.0, aufnahme_s: float = 0.0,
) -> bool:
    """Kommando-Aufnahme am Deckel, aber der Sprecher diktiert noch: weiter.

    Einmal je Aufnahme, auf den Dialog-Deckel. Nicht beim Barge-in (der ist
    nur Abbruch, kein Auftrag). laut_s: laute Sprache seit dem Trigger,
    aufnahme_s: Aufnahmezeit seit dem Trigger (ohne Pre-Roll).
    """
    return (
        turn_mode == "kommando"
        and not schon_verlaengert
        and not bargein_round
        and seit_laut_s <= _DECKEL_NOCH_LAUT_SEC
        and aufnahme_s > 0
        and laut_s >= _DECKEL_MIN_LAUT_ANTEIL * aufnahme_s
    )


def _ist_stiller_abbruch(
    bargein_round: int, speech_detected: bool, chunks_seit_trigger: int, nachlauf_chunks: int
) -> bool:
    """Aufnahme nach einem Barge-in, in der nach dem Trigger nichts mehr kam.

    Begruendung an der Aufrufstelle in STATE_RECORDING. Nur nach einem
    Barge-in: nach einem normalen Ruf ist Schweigen das Warten auf das "Ja?".
    """
    return bool(bargein_round) and not speech_detected and chunks_seit_trigger >= nachlauf_chunks


def _pre_roll(ring: deque, seconds: float) -> list:
    """Die letzten `seconds` Sekunden des Ringpuffers als Chunk-Liste.

    Ganze Chunks, nicht sample-genau — die Granularität (40 ms ReSpeaker,
    27/80 ms ALSA) ist gegenüber _PRE_ROLL_SEC ohne Belang, und ein
    ungeteilter Chunk hält die Aufnahme lückenlos an das an, was der
    Hauptloop danach aus der Quelle liest.
    """
    want = int(RATE_OW * seconds)
    out: list = []
    have = 0
    for chunk in reversed(ring):
        out.append(chunk)
        have += len(chunk)
        if have >= want:
            break
    out.reverse()
    return out


def _log_wake_event(meta: dict) -> None:
    """Hängt eine JSONL-Zeile pro Wakeword-Entscheidung an (Trigger UND Near-Miss).

    Zweck: die Gate-Parameter (min_hits/min_peak/min_peak_short/threshold)
    offline gegen echte Daten sweepen zu können, statt sie live zu raten —
    und zusammen mit der `audio`-Datei einen beschrifteten Datensatz fürs
    Nachtraining aufzubauen. Der volle Score-Verlauf steht mit drin, damit
    sich ein alternatives Gate rein rechnerisch nachspielen lässt, ohne die
    WAVs erneut durchs Modell zu schicken. Best-effort.
    """
    try:
        meta = {"ts": datetime.now().isoformat(timespec="seconds"), **meta}
        with open(WAKE_LOG_PATH, "a") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    except Exception as exc:  # Logging darf den Loop nie crashen
        print(f"⚠️  wake-log: {exc}")


def _musik_bewerter(aktion: str, turn_spk_q, satellit: str | None) -> str | None:
    """Wer ein Lied bewertet (like/dislike → Jellyfin-Favorit dieses Namens).

    Der erkannte Sprecher, sonst der Besitzer des Handys (Satellit = Person,
    Jochen 2026-10-14), sonst None (die Bridge erbt den letzten Namen im Raum).
    Wartet höchstens DIARIZATION_JOIN_TIMEOUT auf die Sprecher-Erkennung (die
    Verifikation braucht ~50 ms) und legt das Urteil zurück in die Queue:
    _sprecher_nachtragen holt es danach noch einmal ab.
    """
    if aktion not in (musik_parser.LIKE, musik_parser.DISLIKE):
        return None
    name = None
    if turn_spk_q is not None:
        try:
            verdict = turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
        except queue.Empty:
            verdict = None
        if verdict is not None:
            turn_spk_q.put(verdict)
            if verdict.status == STATUS_BEKANNT:
                name = verdict.name
    return name or satellit


def _sprecher_nachtragen(turn_spk_q, turn_mood_q, wakeword: str | None, turn_epoch: float,
                         nachher) -> None:
    """Sprecher des Turns im Hintergrund abwarten, current_speaker.json
    schreiben, dann nachher(verdict) — fuer Logs und Ueberwacher.

    Fuer den Aktuator ist der Sprecher nur Protokoll: geschaltet und
    angesagt wird mit Node-REDs fertigem Satz, ohne Sprecher-Stimme. Bis
    2026-10-01 wartete der Aktuator trotzdem VOR dem Schalten auf die
    Diarization (bis DIARIZATION_JOIN_TIMEOUT) — unsichtbar, solange Gemma
    selbst ~0,5-1,8 s brauchte, seit Laya (80 ms) aber die groesste Zeile
    im Turn: STT -> Schalten median 1,27 s im August, 1,6 s mit Laya, davon
    ~1,5 s Sprecher (Jochen: "das war auch schon mal anders").

    Ein Timeout ist NICHT "ein Fremder", sondern `ausgefallen` — sonst waere
    die Sprecher-Schranke per Timeout aushebelbar (SPEAKER_STATE.md).
    """
    def lauf():
        try:
            verdict = turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
        except queue.Empty:
            verdict = SpeakerVerdict(None, STATUS_AUSGEFALLEN)
        write_current_speaker(verdict, wakeword, turn_epoch=turn_epoch)
        try:
            turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
        except queue.Empty:
            pass
        try:
            nachher(verdict)
        except Exception as exc:  # Protokoll darf den Assistenten nie stoeren
            print(f"⚠️  Sprecher-Nachtrag: {exc}")
    threading.Thread(target=lauf, daemon=True, name="sprecher-nachtrag").start()


def _log_tor(meta: dict) -> None:
    """Eine JSONL-Zeile je Torfrage (ja, nein, Ausfall) in actuator_tor.log.

    Rohmaterial zum Nachtunen: welche Sätze das Tor ablehnt, landen sonst
    nirgends als Aktuator-Entscheidung — nur als Brain-Turn. Eigene Datei,
    weil der Überwacher in actuator_turns.log jede Nicht-"ausgefuehrt"-Zeile
    meldet. Best-effort.
    """
    try:
        meta = {"ts": datetime.now().isoformat(timespec="seconds"), **meta}
        with open(ACTUATOR_TOR_LOG_PATH, "a") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    except Exception as exc:  # Logging darf den Loop nie crashen
        print(f"⚠️  tor-log: {exc}")


def _log_und(text: str, z) -> None:
    """Eine JSONL-Zeile je zerlegtem Satz (actuator_und.log): Teile, ihre
    Ausgaenge, und ob geschaltet wurde. Best-effort."""
    try:
        meta = {"ts": datetime.now().isoformat(timespec="seconds"), "transcript": text,
                "teile": [{"text": t, "ausgang": e.ausgang, "wer": e.wer, "ms": round(e.ms)}
                          for t, e in zip(z.teile, z.entscheidungen)],
                "ausfuehrbar": z.ausfuehrbar, "grund": z.grund}
        with open(ACTUATOR_UND_LOG_PATH, "a") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    except Exception as exc:
        print(f"⚠️  und-log: {exc}")


def _log_timer_turn(meta: dict) -> None:
    """Eine JSONL-Zeile je Timer-Befehl, den der Schnellweg selbst erledigt
    hat (timer_turns.log). Eigene Datei: der Überwacher meldet in
    actuator_turns.log jede Zeile, die kein Schaltbefehl ist. Best-effort."""
    try:
        meta = {"ts": datetime.now().isoformat(timespec="seconds"), **meta}
        with open(TIMER_LOG_PATH, "a") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    except Exception as exc:
        print(f"⚠️  timer-log: {exc}")


def _log_musik_turn(meta: dict) -> None:
    """Eine JSONL-Zeile je Musik-Befehl, den der Schnellweg selbst erledigt
    hat (musik_turns.log), aus demselben Grund getrennt wie timer_turns.log."""
    try:
        meta = {"ts": datetime.now().isoformat(timespec="seconds"), **meta}
        with open(MUSIK_LOG_PATH, "a") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    except Exception as exc:
        print(f"⚠️  musik-log: {exc}")


def _log_actuator_turn(meta: dict) -> None:
    """Spiegel-Kanal: eine JSONL-Zeile je Turn, den der Aktuator selbst erledigt hat.

    Diese Turns überspringen den Brain — ohne diesen Log gäbe es sie nirgends,
    und der geplante Überwacher könnte den einzigen Fall nicht sehen, der ihn
    interessiert: Transkript gegen tatsächlich Ausgeführtes. Das MQTT-Echo
    voiceact/executed allein reicht dafür nicht, es kennt den gesprochenen
    Satz nicht ("alle Lichter" steht nirgends drin).

    Bewusst NICHT in die Haus-Session und NICHT nach Telegram (Entscheidung
    Jochen, 2026-07-25): Schaltvorgänge sollen weder die Gesprächs-Session
    zumüllen noch im Chat auftauchen. Wer den Log konsumiert — Überwacher-Agent,
    Auswertung, etwas anderes — ist offen; deshalb erst mal nur schreiben.
    Best-effort.
    """
    try:
        meta = {"ts": datetime.now().isoformat(timespec="seconds"), **meta}
        with open(ACTUATOR_LOG_PATH, "a") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    except Exception as exc:  # Logging darf den Loop nie crashen
        print(f"⚠️  aktuator-log: {exc}")


def _geschuetzte_clips() -> set[str]:
    """Dateinamen, die der Cleanup NICHT löschen darf.

    Ein per Ohr gefälltes Urteil (wake_review.jsonl) ist das teuerste Label im
    ganzen Verfahren — es entsteht nur, indem ein Mensch den Clip anhört. Der
    Cleanup kannte diese Liste bis zum 2026-08-22 nicht und hat beim Neustart
    56 Dateien nach Alter gelöscht, darunter das Audio zu 6 Ohr-Urteilen. Die
    Labels blieben in wake_review.jsonl stehen, das Audio dazu war weg: die
    Messbasis von tools/wake_rms_replay.py fiel still von 26 auf 20 belegte
    Fehltrigger, und keine frühere Messung ist seither reproduzierbar.

    Geschützt wird nur, was noch NICHT in den Dauer-Korpus gesichert ist
    (tools/wake_corpus.py sichern). Ist die Kopie dort, darf das Original im
    selbstlöschenden Archiv verschwinden — sonst wüchse das Archiv unbegrenzt.
    """
    try:
        with open(WAKE_REVIEW_PATH, encoding="utf-8") as fh:
            gelabelt = {
                json.loads(z)["audio"] for z in fh if z.strip()
            }
    except FileNotFoundError:
        return set()
    except Exception as e:
        # Im Zweifel NICHTS löschen: ein voll laufendes Archiv ist reparabel,
        # ein gelöschtes Ohr-Urteil nicht.
        print(f"⚠️  Trigger-Archiv-Cleanup: Ohr-Labels unlesbar ({e}) — lösche nichts")
        return {"*"}
    gesichert = set()
    for unterordner in ("positiv", "negativ"):
        gesichert |= set(_listdir_safe(os.path.join(WAKE_CORPUS_DIR, unterordner)))
    return gelabelt - gesichert


def _listdir_safe(pfad: str) -> list[str]:
    try:
        return os.listdir(pfad)
    except OSError:
        return []


def _korpus_sichern() -> bool:
    """Gelabelte Wakeword-Clips in den Dauer-Korpus kopieren, BEVOR der Start
    das Archiv aufräumt (tools/wake_corpus.py sichern, harte Labels: Ohr und
    Selbst; die schwachen STT-Labels nicht).

    Bis 2026-10-01 war das ein Handgriff "vor jedem Neustart", festgehalten in
    der Übergabedatei — und wurde vergessen: bei mehreren Neustarts an einem
    Tag räumte der Start 43 Dateien ab, ohne dass vorher gesichert war. Diesmal
    traf es nur Clips mit STT-Labels; die 136 Selbst-Labels lagen zufällig noch
    im Archiv. Jochen: "mach das sichern beim start des dienstes".

    True = gesichert (oder nichts zu tun). False = Fehler: dann darf der
    Cleanup NICHTS löschen.
    """
    import argparse
    import contextlib
    import io
    try:
        from tools import wake_corpus
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            wake_corpus.run_sichern(argparse.Namespace(auch_stt=False, trocken=False))
        kopf = next((z for z in out.getvalue().splitlines() if z.startswith("GESICHERT")), "")
        print(f"🗄️  Wake-Korpus: {kopf or 'gesichert'}")
        return True
    except Exception as e:  # Im Zweifel: sichern fehlgeschlagen -> nichts löschen
        print(f"⚠️  Wake-Korpus sichern fehlgeschlagen ({e}) — Trigger-Archiv wird NICHT aufgeräumt")
        return False


def _cleanup_trigger_audio() -> None:
    """Löscht Trigger-Archiv-Dateien älter als TRIGGER_AUDIO_MAX_AGE_DAYS.

    Ausgenommen sind ungesicherte Ohr-Urteile, siehe _geschuetzte_clips(),
    und die Marker-Clips des Rückspul-Puffers (*_marker_rueckspul.wav).
    """
    try:
        if not os.path.isdir(TRIGGER_AUDIO_DIR):
            return
        geschuetzt = _geschuetzte_clips()
        if "*" in geschuetzt:
            return
        cutoff = time.time() - TRIGGER_AUDIO_MAX_AGE_DAYS * 86400
        removed = 0
        behalten = 0
        for name in os.listdir(TRIGGER_AUDIO_DIR):
            path = os.path.join(TRIGGER_AUDIO_DIR, name)
            if not name.endswith(".wav") or os.path.getmtime(path) >= cutoff:
                continue
            if name in geschuetzt or "_marker_rueckspul" in name:
                # Marker-Clips (Rückspul-Taster) sind selten, von einem Menschen
                # angefordert und die einzigen Belege für Rufe, die nicht einmal
                # ein Near-Miss wurden — Trainingsmaterial fürs Wakeword
                # (WAKEWORD_PROCESS.md, Nachtrag 2026-10-01). Nie automatisch löschen.
                behalten += 1
                continue
            os.remove(path)
            removed += 1
        if removed or behalten:
            zusatz = f", {behalten} behalten (Ohr-Urteil oder Marker)" if behalten else ""
            print(f"🧹 Trigger-Archiv: {removed} Datei(en) > {TRIGGER_AUDIO_MAX_AGE_DAYS} Tage gelöscht{zusatz}")
    except Exception as e:
        print(f"⚠️  Trigger-Archiv-Cleanup: {e}")


def _make_audio(profile: Profile):
    """Baut passende AudioSource + AudioSink je nach mode (plus Satelliten)."""
    if profile.mode == "respeaker":
        source = RespeakerSource(profile.respeaker)
        if profile.respeaker.use_speaker:
            sink = RespeakerSink(profile.respeaker)
        else:
            sink = AlsaSink(profile.local_audio.playback_device)
    else:  # mode == "local"
        source = AlsaSource(profile.local_audio)
        sink = AlsaSink(profile.local_audio.playback_device)
    return mit_satelliten(profile.satelliten, source, sink)


def _start_satellit_musik(profile: Profile, musik_ducker) -> None:
    """Je Satellit mit musik_raum + musik_stream: Gaston gibt dessen
    Medien-Player den Raum-Stream (audio/satellit_musik.py). Braucht die
    Bridge aus musik_ducking fuer den Raumzustand."""
    from voice_assistant.audio.respeaker import get_client
    from voice_assistant.audio.satellit import _respeaker_cfg
    from voice_assistant.audio.satellit_musik import SatellitMusik
    for sat in profile.satelliten:
        if not (sat.musik_raum and sat.musik_stream):
            continue
        if musik_ducker is None:
            print(f"⚠️  Satellit {sat.name}: musik_stream ohne musik_ducking (Bridge) — aus")
            continue
        SatellitMusik(sat.name, get_client(_respeaker_cfg(sat)), sat.musik_raum,
                      sat.musik_stream, musik_ducker.raum_zustand).start()
        print(f"📱 Satellit {sat.name}: Musik aus Raum {sat.musik_raum} über Avas Medien-Player")


def _make_wakeword(profile: Profile, wakewords: list | None = None):
    """Wakeword-Engine fuer ein Profil.

    wakewords: eigene Liste statt profile.wakewords — fuer die ZWEITE Instanz,
    die den Abbruch waehrend der eigenen Ansage erkennt (siehe bargein.py).
    Eine geteilte Instanz waere falsch: der Streak-Zaehler wuerde Zustand
    ueber den Wechsel zwischen Leerlauf und Ansage hinwegtragen.
    """
    ww = profile.wakewords if wakewords is None else wakewords
    if profile.mode == "respeaker":
        return RespeakerWakeword(profile.respeaker, ww)
    return OpenWakewordEngine(ww)


def _wakeword_ack_path(bundle: str, multi: bool) -> str:
    """Dateipfad der vorgerenderten Quittung ('Ja?') für ein Wakeword.

    Ist nur EIN Wakeword konfiguriert (Default- oder Rückwärtskompat-Fall):
    exakt PIPER_OUT (ja.wav) wie bisher. Bei mehreren Wakewords bekommt jedes
    seine eigene Datei, damit unterschiedliche Ack-Texte nebeneinander bestehen.
    """
    if not multi:
        return PIPER_OUT
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", bundle) or "wakeword"
    return os.path.join(WORKSPACE, f"ack_{safe}.wav")


def _sink_stop(audio_sink) -> None:
    """Laufende Wiedergabe abbrechen, falls die Senke das kann.

    getattr statt harter Aufruf: eine fremde/aeltere Senke ohne stop() soll
    keinen Absturz mitten im Abbruch verursachen — dann bleibt eben der
    angefangene Satz stehen, der Rest des Abbruchs greift trotzdem.
    """
    fn = getattr(audio_sink, "stop", None)
    if fn is None:
        return
    try:
        fn()
    except Exception as e:
        print(f"⚠️  Wiedergabe-Abbruch fehlgeschlagen: {e}")


def _sink_resume(audio_sink) -> None:
    """Abbruch-Marke der Senke loeschen (neuer Turn darf wieder sprechen)."""
    fn = getattr(audio_sink, "resume", None)
    if fn is None:
        return
    try:
        fn()
    except Exception as e:
        print(f"⚠️  Wiedergabe-Freigabe fehlgeschlagen: {e}")


def _make_leds(profile: Profile) -> LedDirector:
    sinks = []
    if profile.leds.wled_enabled:
        sinks.append(WledLeds(profile.leds.wled_host, enabled=True))
    if profile.leds.respeaker_ring_enabled and profile.mode == "respeaker":
        sinks.append(RespeakerRing(profile.respeaker, enabled=True))
    return LedDirector(*sinks)


def _chunk_speech_stats(
    vad: webrtcvad.Vad, audio_16: np.ndarray, min_rms: float = 0.0
) -> tuple[bool, float, int, int]:
    """(ist_sprache, rms, sprach-frames, frames_gesamt) für einen Chunk.

    Der Sprach-Entscheid verodert die 20-ms-VAD-Frames: EIN Frame von vier
    (bei 80-ms-Chunks) genügt. Das ist bewusst empfindlich — dass es in Lärm
    zu empfindlich ist, ist bekannt, lässt sich aber nur mit Zahlen ändern.
    Deshalb kommen Pegel und Frame-Anteil hier mit heraus und landen im
    endpoint.log: erst damit ist entscheidbar, ob ein Frame-Anteil-Gate
    (z.B. 3 von 4) oder eine Pegelschwelle die Fehlauslöser trennt, ohne
    echte Kommandos zu zerschneiden.
    """
    rms = float(np.sqrt(np.mean(audio_16.astype(np.float32) ** 2)))
    frames = 0
    speech_frames = 0
    for i in range(0, len(audio_16), VAD_FRAME_SIZE):
        frame = audio_16[i : i + VAD_FRAME_SIZE]
        if len(frame) == VAD_FRAME_SIZE:
            frames += 1
            speech_frames += vad.is_speech(frame.tobytes(), RATE_OW)
    if min_rms > 0.0 and rms < min_rms:
        return False, rms, speech_frames, frames
    return speech_frames > 0, rms, speech_frames, frames


def _is_speech_chunk(
    vad: webrtcvad.Vad, audio_16: np.ndarray, min_rms: float = 0.0
) -> bool:
    return _chunk_speech_stats(vad, audio_16, min_rms)[0]


# Endet ein Transkript "sauber" (Satzzeichen) oder offen (Konjunktion/Füllwort)?
# Ein offenes Ende ist ein starkes Indiz, dass die Aufnahme mitten im Satz
# abgeschnitten wurde — die wichtigste Metrik zum Beurteilen von Pause-Cuts.
_OPEN_TAIL = {
    "und", "oder", "aber", "weil", "dass", "wenn", "also", "dann", "noch",
    "ähm", "äh", "öh", "hm", "mit", "für", "auf", "in", "zu", "der", "die",
    "das", "ein", "eine", "ich", "wir", "ist", "war",
}


def _ends_clean(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if t[-1] in ".!?…":
        return True
    last = re.sub(r"[^\wäöüß]", "", t.split()[-1].lower())
    return last not in _OPEN_TAIL


def _followup_nur_blip(vad_speech: int, chunks: int) -> bool:
    """Endet ein Follow-up auf Stille, waere die Aufnahme aber zu sprachearm
    fuer die STT? Dann war die "Sprache" nur ein Blip (meist der eigene Beep)."""
    return chunks > 0 and vad_speech / chunks < _FOLLOWUP_MIN_VAD


def _spitze(chunks: list) -> int:
    """Groesster Betrag der Aufnahme — dieselbe Zahl wie "STT-Normalisierung: Peak"."""
    return max((int(np.abs(c.astype(np.int32)).max()) for c in chunks if c.size), default=0)


def _followup_leise_fremd(spitze: int, status: str | None) -> bool:
    """Follow-up verwerfen? Nur wenn leise UND gemessen fremd.

    `ausgefallen` zaehlt nicht: ein toter Dienst soll keine leisen Antworten
    verschlucken, er ist kein Hinweis auf den Fernseher.
    """
    return spitze < _FOLLOWUP_LEISE_SPITZE and status == STATUS_UNBEKANNT


def _signal_stats(rms: list[float], speech_frames: int, total_frames: int) -> dict:
    """Pegel- und VAD-Kennzahlen einer Aufnahme fürs endpoint.log.

    rms_p10 ist der Ruhepegel der Aufnahme (Grundrauschen bzw. Lücken zwischen
    den Sätzen einer Störquelle), rms_max der lauteste Moment — bei einem
    echten Ruf der Sprecher selbst. Das Verhältnis der beiden ist die Zahl,
    an der sich entscheiden lässt, ob eine Pegelschwelle den Fernseher vom
    Sprecher trennen kann. vad_frame_ratio zeigt, wie knapp der ODER-Entscheid
    über die 20-ms-Frames jeweils ausging.
    """
    if not rms:
        return {}
    s = sorted(rms)
    return {
        "rms_p10": round(s[len(s) // 10], 1),
        "rms_median": round(s[len(s) // 2], 1),
        "rms_max": round(s[-1], 1),
        "vad_frame_ratio": (
            round(speech_frames / total_frames, 3) if total_frames else None
        ),
    }


def _log_endpoint(meta: dict) -> None:
    """Hängt eine JSONL-Zeile mit Endpointing-Telemetrie an. Best-effort."""
    try:
        meta = {"ts": datetime.now().isoformat(timespec="seconds"), **meta}
        with open(ENDPOINT_LOG_PATH, "a") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    except Exception as exc:  # Logging darf den Loop nie crashen
        print(f"⚠️  endpoint-log: {exc}")


def _argus_weltmodell(wt):
    """Weltmodell-Quelle für Argus aus dem watcher-Block, oder None."""
    if not wt.haus_mcp_url:
        return None
    from voice_assistant.services.haus_mcp import HausMcp, Weltmodell
    return Weltmodell(HausMcp(wt.haus_mcp_url, wt.haus_mcp_token, client_name="argus"))


def _wake_level_rms(wake_ring: deque) -> float:
    """RMS des lautesten 300-ms-Fensters im wake_ring zum Trigger-Zeitpunkt.

    Identisch zur Offline-Rechnung in tools/wake_rms_replay.py — beide
    importieren loudest_window_rms aus voice_assistant/wake_rms.py. Sonst
    misst das Replay etwas anderes als das Gate tut.

    Der wake_ring liegt zum Trigger-Zeitpunkt bereits vor (er wird direkt
    danach für _save_trigger_audio benutzt) und ist 16-kHz mono int16. Er
    wird hier als zusammenhängender Sample-Strom betrachtet, unabhängig von
    der Chunk-Granularität der Quelle.
    """
    if not wake_ring:
        return 0.0
    samples = np.concatenate(list(wake_ring)) if len(wake_ring) > 1 else wake_ring[0]
    return loudest_window_rms(samples, rate=RATE_OW, window_ms=300)


def _level_gate_ok(wake_ring: deque, rms_min: float) -> tuple[bool, float]:
    """(pegel_reicht, gemessener_rms) fürs Pegel-Gate.

    rms_min <= 0.0 ⇒ Gate aus, immer (True, 0.0) — ein Profil ohne den
    Eintrag verhält sich exakt wie bisher. Der gemessene rms-Wert geht auch
    bei Bestehen ins Near-Miss-Log, damit ein später zu hoch gesetzter Wert
    anhand der geblockten echten Rufe sichtbar wird (failed_on: min_rms).
    """
    if rms_min <= 0.0:
        return True, 0.0
    rms = _wake_level_rms(wake_ring)
    return rms >= rms_min, rms


def _archive_level_blocked_nearmiss(
    wake_ring: deque,
    bundle: str,
    wake_hits: int,
    wake_peak: float,
    current_min_hits: int,
    current_min_peak: float,
    current_min_peak_short: float,
    current_min_peak_single: float,
    current_threshold: float,
    recent_scores: deque,
    beam,
    rms_measured: float,
) -> str:
    """Pegel-Block als Near-Miss archivieren + loggen (statt zu triggern).

    Der Score-Gate hat den Strecke bestanden, der Pegel aber nicht — der
    lauteste 300-ms-Abschnitt im wake_ring blieb unter wake_rms_min. Genau
    dieser Fall (leise Fehltrigger, die am Score-Gate vorbeikommen) ist der
    Beobachtungsgegenstand; ließe man ihn still fallen, wäre ein zu hoch
    gesetzter Schwellwert unsichtbar. failed_on="min_rms" + der gemessene
    rms-Wert machen ihn im wake_events.log und im Archiv greifbar.

    wake_ring wird (wie beim score-bedienten Near-Miss) NICHT geleert —
    folgt kurz darauf der echte Ruf, behält der seinen 3-Sekunden-Kontext.
    Gibt die geloggte Zeile zurück (für die Schatten-Aufnahme).
    """
    nm_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    _save_trigger_audio(list(wake_ring), bundle, "nearmiss", nm_id)
    event = {
        "result": "nearmiss",
        "bundle": bundle,
        "hits": wake_hits,
        "peak": round(wake_peak, 3),
        "required_peak": round(
            _required_peak(wake_hits, current_min_peak, current_min_peak_short,
                           current_min_peak_single), 3
        ),
        "min_hits": current_min_hits,
        "threshold": current_threshold,
        "failed_on": "min_rms",
        "rms": round(rms_measured, 1),
        "scores": [round(s, 3) for s in recent_scores],
        "beam": float(beam) if beam is not None else None,
        "audio": f"{nm_id}_{bundle}_nearmiss.wav",
    }
    _log_wake_event(event)
    return event


def _format_wake_scores(scores: deque, threshold: float) -> str:
    """Formatiert den Score-Verlauf eines Wakeword-Events als Einzeiler.

    Anker ist der letzte Frame >= Threshold; von dort läuft die
    Rückwärts-Suche mit derselben 1-Frame-Gap-Toleranz wie der Live-Streak.
    Trailing-Frames (tolerierter Gap + Trigger-Frame) dürfen daher beliebig
    tief abfallen, ohne das Event auf '(leer)' zu schrumpfen.
    | markiert die Threshold-Kreuzungen (Anstieg und Abfall) — mit dem
    Threshold des Wakeword, das den Streak ausgelöst hat, sonst werden
    schwache Trigger (alle Frames unter 0.65) als '(leer)' unsichtbar.
    """
    seq = list(scores)
    last_hit = next(
        (i for i in range(len(seq) - 1, -1, -1) if seq[i] >= threshold), None
    )
    if last_hit is None:
        return "(leer)"
    start = last_hit
    gap_used = False
    for i in range(last_hit - 1, -1, -1):
        if seq[i] < 0.05:
            if gap_used:
                break
            gap_used = True
        start = i
    # führende Fast-Null-Frames (z.B. der Gap, an dem die Suche endete) kappen
    while start < last_hit and seq[start] < 0.05:
        start += 1
    event = seq[start:]  # schließt Gap-/Trigger-Frames am Ende ein
    parts: list[str] = []
    prev_above = event[0] >= threshold
    for s in event:
        above = s >= threshold
        if above != prev_above:
            parts.append("|")
            prev_above = above
        parts.append(f"{s:.2f}")
    return " ".join(parts)


def _start_musik_ducking(profile: Profile):
    """Musik-Ducking starten (services/musik_ducking.py); Fehler starten ohne."""
    cfg = profile.musik_ducking
    if not cfg.enabled:
        return None
    if not (cfg.url and cfg.raum and cfg.token_file):
        print("⚠️  musik_ducking: url, raum oder token_file fehlt — aus")
        return None
    try:
        with open(cfg.token_file) as f:
            token = f.read().strip()
    except OSError as e:
        print(f"⚠️  musik_ducking: Token nicht lesbar ({e}) — aus")
        return None
    from voice_assistant.services.musik_ducking import MusikDucker
    ducker = MusikDucker(cfg.url, token, cfg.raum, level=cfg.level,
                         lease_s=cfg.lease_s, erneuern_s=cfg.erneuern_s)
    ducker.start()
    print(f"🎵 Musik-Ducking: Raum {cfg.raum} während eines Turns leiser")
    if cfg.befehle:
        from voice_assistant.services.musik_befehle import MusikBefehle
        ducker.befehle = MusikBefehle(cfg.url, token, cfg.raum)
        print("🎵 Musik-Befehle: stopp/Pause/weiter/nächstes/lauter/leiser ohne Brain")
    return ducker


def _start_mikro(profile: Profile):
    """Mikro stumm schalten (services/mikro_stumm.py). Nur mit ReSpeaker:
    der Mute-Schalter sitzt im XVF3800."""
    cfg = profile.mikro
    if not cfg.enabled:
        return None
    if profile.mode != "respeaker":
        print("⚠️  mikro: braucht mode respeaker — aus")
        return None
    from voice_assistant.audio.respeaker import get_client
    from voice_assistant.config import MIKRO_LOG_PATH, MIKRO_STATE_PATH
    from voice_assistant.services.mikro_stumm import MikroSchalter
    schalter = MikroSchalter(
        get_client(profile.respeaker), cfg.standard_minuten, MIKRO_STATE_PATH, MIKRO_LOG_PATH,
        ansagen=lambda text: announce_queue.put((text, False)))
    if cfg.mqtt_host and cfg.mqtt_topic:
        schalter.mqtt_starten(cfg.mqtt_host, cfg.mqtt_port, cfg.mqtt_topic)
    print(f"🔇 Mikro: stumm schalten aktiv (Standard {cfg.standard_minuten:.0f} min, "
          f"MQTT: {cfg.mqtt_topic or 'keins'})")
    return schalter


def _start_kuechentimer(profile: Profile, audio_sink):
    """Küchentimer starten (services/kuechentimer.py). Fehler dürfen den
    Start nie verhindern — ohne Timer gehen Timer-Sätze an den Brain."""
    tc = profile.timer
    if not tc.enabled:
        return None
    try:
        from voice_assistant.services.kuechentimer import KuechenTimer, Senke, klingel_wav

        klingel_wav(TIMER_KLINGEL_PATH)

        def lautsprecher_klingeln(anzahl: int, still) -> None:
            # Je Folge kurz den tts_lock nehmen: eine laufende Antwort wird
            # nicht überfahren, sie verzögert das Klingeln nur.
            for _ in range(anzahl):
                if still():
                    return
                start = time.monotonic()
                with tts_lock:
                    if still():
                        return
                    audio_sink.play_wav(TIMER_KLINGEL_PATH)
                time.sleep(max(0.0, tc.klingel_abstand_s - (time.monotonic() - start)))

        kt = KuechenTimer(
            TIMER_STATE_PATH,
            [Senke(s.name, s.url, s.token) for s in tc.senken],
            klingeln=tc.klingeln,
            klingel_abstand_s=tc.klingel_abstand_s,
            nachlauf_max_s=tc.nachlauf_max_s,
            nachlauf_min_s=tc.nachlauf_min_s,
            nachlauf_faktor=tc.nachlauf_faktor,
            # (text, nicht spiegeln, Musik nicht daempfen — Jochen 2026-10-13)
            ansage=(lambda text: announce_queue.put((text, False, False))) if tc.ansage else None,
            lautsprecher_klingeln=lautsprecher_klingeln if tc.lautsprecher_rueckfall else None,
        )
        kt.start()
        print(f"⏲️  Küchentimer aktiv, Senken: "
              f"{', '.join(s.name for s in tc.senken) or '(keine, nur Lautsprecher)'}")
        return kt
    except Exception as e:
        print(f"⚠️  Küchentimer nicht gestartet: {e}")
        return None


def run() -> None:
    profile = load_profile()

    # --- LEDs — Boot-Sequenz startet ---
    leds = _make_leds(profile)
    leds.set_phase(LED_BOOT)
    leds.set_boot_step(0)

    # --- Speaches-Zustand + Service-Wrapper ---
    speaches = SpeachesState()
    speaches_stt = SpeachesStt(
        speaches, profile.speaches_base, profile.speaches_stt_model
    )
    speaches_tts = SpeachesTts(
        speaches,
        profile.speaches_base,
        profile.speaches_tts_model,
        profile.speaches_tts_voice,
    )

    # --- VoiceController + voice_state mit Profil-Defaults initialisieren ---
    # Callback: bei jedem erfolgreichen Stimmwechsel die "Ja?"-Quittung
    # (PIPER_OUT) in der nun aktiven Stimme neu rendern. Minimale Kopplung —
    # Quittungstext + SpeachesTts stecken hier im Closure, nicht im Controller.
    # Antwort-Dienst (CosyVoice), weiter unten gesetzt; hier ein Halter, weil
    # der Stimmwechsel-Hook schon vorher gebaut wird.
    _antwort = {"tts": None}

    def _feste_saetze() -> list[str]:
        return feste_saetze(profile)

    def _rerender_ack() -> None:
        rerender_ja_speaches(speaches_tts, profile.locale.wakeword_ack)
        if _antwort["tts"] is not None:
            _antwort["tts"].vorbereiten(_feste_saetze())

    # Eigene Stimmen des Antwort-Dienstes (services/stimmen.py): nur, wenn die
    # Standard-Stimme des Profils dort liegt — sonst alter Weg (Stimme beim Dienst).
    stimmen_lager = None
    if profile.tts_strom and profile.antwort_tts_url:
        _lager = StimmenLager(
            profile.antwort_tts_stimmen or STIMMEN_DIR,
            profile.antwort_tts_namensraum or profile.name,
            profile.antwort_tts_url, profile.antwort_tts_model, profile.antwort_tts_voice,
        )
        if _lager.hat(profile.antwort_tts_voice):
            stimmen_lager = _lager
            print(f"🗣️  Eigene Stimmen ({_lager.ordner}): {', '.join(_lager.namen())}")
    voice_controller = VoiceController(
        base=profile.speaches_base,
        default_model=profile.speaches_tts_model,
        default_voice=profile.speaches_tts_voice,
        on_voice_changed=_rerender_ack,
        stimmen=stimmen_lager,
    )
    voice_state.set(
        model=profile.speaches_tts_model,
        voice=profile.speaches_tts_voice,
        speed=1.0,
    )

    # --- Audio (Source + Sink) baut und startet ---
    audio_source, audio_sink = _make_audio(profile)
    audio_source.start()
    leds.set_boot_step(4)   # Audio-Source gestartet (ESP-Verbindung läuft an)

    # --- Lokale STT + TTS-Hilfen ---
    local_stt = LocalWhisperStt()
    speaches_mod.check_at_startup(
        speaches,
        profile.speaches_base,
        profile.speaches_stt_model,
        profile.speaches_tts_model,
    )
    leds.set_boot_step(8)   # Speaches-Check abgeschlossen

    # Wakeword-Quittungen: bei genau einem Wakeword (Default/Rückwärtskompat)
    # exakt wie bisher eine Datei (PIPER_OUT); bei mehreren je Wakeword eine
    # eigene, damit unterschiedliche Ack-Texte möglich sind.
    _multi_wakewords = len(profile.wakewords) > 1
    ack_paths: dict[str, str] = {}
    for _ww in profile.wakewords:
        _path = _wakeword_ack_path(_ww.bundle, _multi_wakewords)
        ack_paths[_ww.bundle] = _path
        prerender_ja(_ww.ack, out_path=_path)
    prerender_followup_beep()
    if profile.barge_in.enabled and profile.barge_in.beep:
        prerender_abort_beep()
    if any(_sat.mikro_zu_ton for _sat in profile.satelliten):
        prerender_mikro_zu_beep()

    # --- Wakeword + VAD ---
    wakeword = _make_wakeword(profile)
    wakeword_by_name: dict[str, WakewordConfig] = {w.bundle: w for w in profile.wakewords}
    # Aktuell "aktives" Wakeword — bestimmt Session/Stimme des laufenden
    # Dialogs. Bleibt bei Kurz-Follow-ups (kein neues Wakeword) unverändert
    # bis zum nächsten Trigger.
    current_wakeword: WakewordConfig = profile.wakewords[0]
    print("🔧 Initialising WebRTC VAD...")
    vad = webrtcvad.Vad(profile.vad_aggressiveness)
    _vad_rms_min = profile.vad_voice_rms_min
    # Silero als Einspruch im Raumpegel (sprache_vad.py). Ohne Modell oder
    # ohne Umgebungspegel bleibt es bei WebRTC allein — still, aber geloggt.
    _silero = None
    if profile.vad_silero:
        try:
            _silero = _sprache_vad.SileroVad()
            print(f"✅ Silero-VAD als Einspruch: unter {profile.vad_silero_faktor:g}× Raumpegel "
                  f"zählt WebRTC-Sprache nur ab Silero {profile.vad_silero_schwelle:g}"
                  f"{'' if profile.umgebung.enabled else ' — UNWIRKSAM: Umgebungspegel aus'}")
        except Exception as e:
            print(f"⚠️  Silero-VAD nicht geladen, WebRTC allein: {e}")
    sprach_vad = _sprache_vad.SprachEntscheider(
        _chunk_speech_stats, vad, _vad_rms_min, _silero,
        schwelle=profile.vad_silero_schwelle, faktor=profile.vad_silero_faktor)
    _vad_turn = None        # (state, state_start) der Aufnahme, die sprach_vad gerade misst
    _umg_zeit = 0.0         # letzter Leerlauf-Chunk, den der Umgebungspegel gesehen hat
    # Pegel-Gate fürs Wakeword (0 = aus). Eigener Parameter, nicht
    # _vad_rms_min wiederverwendet — siehe config.Profile.wake_rms_min.
    _wake_rms_min = profile.wake_rms_min
    # Endpointing zeitbasiert: silence_seconds gilt auf jedem Profil gleich.
    # Die reale Chunk-Länge variiert je Quelle (ALSA-16k=80ms, 48k-resample≈27ms,
    # ReSpeaker=40ms), darum wird das Chunk-Limit erst beim ersten Audio aufgelöst.
    _silence_seconds = profile.silence_seconds
    _silence_override = profile.silence_chunks_limit  # > 0 = explizit in Chunks
    _chunk_sec = 0.0                                  # beim ersten Chunk gemessen
    _silence_limit = _silence_override or SILENCE_CHUNKS_LIMIT  # Fallback bis Messung
    # Kommando-Modus (Ein-Satz): eigener, deutlich kürzerer Nachlauf. Wird wie
    # _silence_limit erst beim ersten Chunk in Chunks aufgelöst.
    _command_silence_limit = _silence_limit
    # So viel Sprache muss in der Aufnahme stecken, bevor der straffe
    # Kommando-Nachlauf greifen darf (Sperre gegen den Wakeword-Ausklang).
    _command_min_speech_chunks = 1
    print(
        f"✅ WebRTC VAD ready "
        f"(aggressiveness={profile.vad_aggressiveness}, "
        f"rms_min={_vad_rms_min:.0f}, "
        f"silence_seconds={_silence_seconds:.2f}"
        f"{f', override={_silence_override} chunks' if _silence_override else ''}, "
        f"kommando={profile.command_silence_seconds:.2f}s/{profile.command_max_seconds:.0f}s)"
    )
    # Pegel-Gate beim Start ausweisen. Ein stiller Filter, der Rufe verwirft,
    # gehört ins Log — sonst rätselt man bei einem verlorenen Ruf, ob das Gate
    # an war. (rms_min oben ist der VAD-Wert fürs Endpointing, nicht dieser.)
    if _wake_rms_min > 0:
        print(f"🔊 Pegel-Gate aktiv: wake_rms_min={_wake_rms_min:.0f} "
              f"(lautestes 300-ms-Fenster; darunter Near-Miss statt Trigger, "
              f"failed_on=min_rms)")
    else:
        print("🔊 Pegel-Gate aus (wake_rms_min=0)")
    # Umgebungspegel (umgebung.py): im Lärm strenger. Ohne Block: None.
    _um_cfg = profile.umgebung
    umgebung_pegel = None
    if _um_cfg.enabled:
        from voice_assistant.config import WORKSPACE as _WS
        umgebung_pegel = _umgebung.Umgebungspegel(
            gleit_sec=_um_cfg.gleit_sec, ruhe_stunden=_um_cfg.ruhe_stunden,
            zustand_datei=os.path.join(_WS, "umgebung.json"), rate=RATE_OW,
        )
        print(f"🔊 Umgebungspegel {'scharf' if _um_cfg.scharf else 'nur messen'}: "
              f"laut ab {_um_cfg.laut_faktor:g}× Ruhe → ≥{_um_cfg.streng_min_hits} Frames, "
              f"außer Wakewort ≥{_um_cfg.nah_faktor:g}× Raum "
              f"(Ruhe bisher: {umgebung_pegel.ruhe() or 'noch nicht gelernt'})"
              f"{'' if _um_cfg.followup_im_laerm else '; im Lärm kein Follow-up'}")

    def _vad_raum() -> float | None:
        """Raumpegel vor dem Ruf (bzw. vor dem letzten Leerlauf) für sprach_vad."""
        if umgebung_pegel is None or not _umg_zeit:
            return None
        return umgebung_pegel.gleitend(_umg_zeit)

    def _dsp_sprachenergie(seit: float) -> dict:
        """Sprachenergie des XVF3800 (2-s-Maxima, dB) während der Aufnahme —
        nur Log, entscheidet nichts. Fehlt bei Satelliten und alter Firmware."""
        fn = getattr(audio_source, "sprachenergie_seit", None)
        werte = fn(seit) if fn else []
        return {"dsp_sprachenergie": werte} if werte else {}

    def _umgebung_urteil(hits: int, wake_rms: float, now: float):
        if umgebung_pegel is None:
            return None
        return _umgebung.entscheide(
            hits, wake_rms, umgebung_pegel.gleitend(now), umgebung_pegel.ruhe(),
            _um_cfg.laut_faktor, _um_cfg.streng_min_hits, _um_cfg.nah_faktor,
            scharf=_um_cfg.scharf,
        )

    # --- Barge-in ("Stopp Gaston"): zweite Wakeword-Instanz fuers Fenster,
    # in dem der Assistent selbst dran ist (Bestaetigung, Denken, Vorlesen).
    # Ohne den Profil-Block barge_in: bleibt alles wie vorher. Siehe bargein.py
    _barge_cfg = profile.barge_in
    bargein: BargeInDetector | None = None
    if _barge_cfg.enabled:
        _barge_rms = _barge_cfg.rms_min if _barge_cfg.rms_min is not None else _wake_rms_min
        bargein = BargeInDetector(
            _make_wakeword(profile, _barge_cfg.wakewords),
            rms_min=_barge_rms,
        )
        print(
            "🛑 Barge-in aktiv: "
            f"{', '.join(w.bundle for w in _barge_cfg.wakewords)} "
            f"(Pegel-Gate {_barge_rms:.0f}, "
            f"waehrend eigener Ansage: "
            f"{'JA' if _barge_cfg.while_speaking else 'nein — nur in den Luecken'}, "
            f"Vermerk an den Brain: {'ja' if _barge_cfg.notify_brain else 'nein'})"
        )
    else:
        print("🛑 Barge-in aus (kein barge_in-Block im Profil)")

    leds.set_boot_step(12)  # Wakeword-Modell geladen

    # --- Services zusammenstecken ---
    onnx_stt = None
    if profile.stt_onnx_model:
        try:
            onnx_stt = OnnxAsrStt(profile.stt_onnx_model, profile.stt_onnx_threads)
        except Exception as e:
            # Ohne das Modell läuft alles wie vorher über Speaches — kein Grund,
            # den Assistenten nicht zu starten.
            print(f"⚠️  {profile.stt_onnx_model} nicht ladbar ({e}) → Speaches zuerst")
    llamacpp_stt = None
    if profile.stt_llamacpp_url:
        def _stt_kontext() -> str | None:
            # Wakewort + je Ziel der erste Name, in Digest-Reihenfolge — genau
            # die Form, mit der gemessen wurde (tools/stt_vergleich.py). Liest
            # den Aktuator beim Aufruf: er entsteht erst weiter unten, und die
            # Ziele ändern sich mit jedem capabilities-Refresh.
            try:
                if actuator is None or not actuator.ziele:
                    return None
            except NameError:               # vor dem Anlegen des Aktuators
                return None
            namen: list[str] = []
            for z in actuator.ziele:
                n = (z.get("namen") or [None])[0]
                if n and n not in namen:
                    namen.append(n)
            wort = profile.wakewords[0].bundle.replace("_", " ").title()
            return f"{wort}, " + ", ".join(namen) + "."
        llamacpp_stt = LlamaCppAsrStt(
            profile.stt_llamacpp_url,
            kontext=_stt_kontext if profile.stt_llamacpp_kontext else None,
            sprache=profile.stt_llamacpp_sprache or None,
        )
        print(f"✅ STT über llama.cpp: {profile.stt_llamacpp_url}"
              + (" (mit Gerätenamen als Kontext)" if profile.stt_llamacpp_kontext else "")
              + (f", Sprache fest: {profile.stt_llamacpp_sprache}"
                 if profile.stt_llamacpp_sprache else ""))
    stt_pipeline = SttPipeline(speaches_stt, local_stt, onnx_stt, llamacpp_stt)
    antwort_tts = None
    if profile.tts_strom and profile.antwort_tts_url:
        if stimmen_lager is not None:
            antwort_tts = AntwortTts(
                stimmen_lager, SpeachesState(), timeout=profile.antwort_tts_timeout, cache=STIMMEN_CACHE_DIR,
                # feste Sätze nur, wenn Qwen-ASR sie als diesen Text hört
                pruefen=stt_pruefer(LlamaCppAsrStt(profile.stt_llamacpp_url, timeout=15,
                                                   sprache="German"))
                if profile.stt_llamacpp_url else None)
            _antwort["tts"] = antwort_tts
            # Hochladen und die festen Sätze rechnen, beides im Hintergrund
            # (vorbereiten lädt beim ersten 404 selbst hoch).
            antwort_tts.vorbereiten(_feste_saetze())
        else:
            # Stimme liegt nur beim Dienst (alter Weg, vor dem Lager)
            antwort_tts = SpeachesTts(
                SpeachesState(), profile.antwort_tts_url,
                profile.antwort_tts_model, profile.antwort_tts_voice,
                fest=True, timeout=profile.antwort_tts_timeout,
            )
    if antwort_tts is not None:
        antwort_tts.marken = profile.tts_marken
    speaker = ReplySpeaker(
        speaches_tts, audio_sink.play_wav, leds, profile.tts_prefix,
        strom_oeffnen=getattr(audio_sink, "strom_oeffnen", None) if profile.tts_strom else None,
        antwort_tts=antwort_tts,
        satz_planer=profile.satz_planer,
        satz_pause_s=profile.satz_pause_s,
        antwort_tempo=profile.antwort_tempo,
        satz_planer_voraus=profile.satz_planer_voraus,
        satz_planer_bremse=profile.satz_planer_bremse,
        planer_zustand=SATZ_PLANER_ZUSTAND,
        planer_protokoll=SATZ_PLANER_PROTOKOLL,
    )
    if profile.tts_strom:
        print("🔊 TTS als Strom: " + ("an" if speaker.strom_oeffnen else "Senke kann keinen Strom, Dateien wie bisher")
              + (f", Antworten über {profile.antwort_tts_url} ({profile.antwort_tts_voice})" if antwort_tts else "")
              + (f", Satz-Planer an (Pause {profile.satz_pause_s:.2f} s, Tempo-Start {profile.antwort_tempo:.2f})"
                 if profile.satz_planer and speaker.strom_oeffnen else "")
              + (", Klang-Marken an" if antwort_tts is not None and profile.tts_marken else ""))
    def _fest(text: str) -> str | None:
        """Gespeicherte Fassung in der Stimme des Antwort-Dienstes, solange der
        dran ist (sonst None → Piper wie bisher)."""
        if antwort_tts is not None and antwort_tts in speaker.strom_kandidaten():
            return antwort_tts.feste_datei(text, nur_vorhanden=True)
        return None

    def _ack_wahl(ww) -> str:
        return _fest(ww.ack) or ack_paths.get(ww.bundle, PIPER_OUT)

    thinking = ThinkingWorker(
        audio_sink.play_wav, profile.locale.thinking_phrases, speaches=speaches_tts,
        fest=_fest,
    )
    diarizer = SpeachesDiarizer(profile.speaches_base) if profile.speaches_base else None
    if profile.sprecher_verifikation:
        try:
            _sicher = profile.sprecher_schwelle_sicher
            diarizer = SprecherVerifikation(
                profile.sprecher_schwelle, profile.sprecher_abstand,
                url=profile.sprecher_verifikation_url,
                schwelle_sicher=_sicher,
                grenzfall_dir=os.path.join(VOICE_DIR, "sprecher_grenzfaelle") if _sicher > 0 else "",
            )
            wo = profile.sprecher_verifikation_url or "CPU"
            print(f"✅ Sprecher-Verifikation ({wo}): Schwelle {profile.sprecher_schwelle:.2f}, "
                  f"Abstand {profile.sprecher_abstand:.2f}"
                  + (f", sicher ab {_sicher:.2f}" if _sicher > 0 else ""))
        except Exception as e:
            # Ohne Modell bleibt die Diarization — kein Grund, nicht zu starten.
            print(f"⚠️  Sprecher-Verifikation nicht ladbar ({e}) → Diarization über Speaches")
    if not VOICE_ANALYSIS_BASE:
        # Bis 2026-07 war das eine Konstante im Code. Wer von einer älteren
        # Fassung aktualisiert, verliert die Analyse sonst wortlos.
        print("ℹ️  Stimmungsanalyse aus (voice_analysis_base nicht in config.yaml gesetzt)")
    mood_analyzer = MoodAnalyzer(VOICE_ANALYSIS_BASE) if VOICE_ANALYSIS_BASE else None
    workers = Workers(
        stt=stt_pipeline,
        speaker=speaker,
        thinking=thinking,
        openclaw_token=profile.openclaw_token,
        openclaw_session=profile.openclaw_session,
        telegram_bot_token=profile.telegram_bot_token,
        telegram_chat_id=profile.telegram_chat_id,
        confirmation_prefix=profile.locale.confirmation_prefix,
        no_reply_fallback=profile.locale.no_reply_fallback,
        brain_fehler=profile.locale.brain_fehler,
        brain_weg=profile.locale.brain_weg,
        no_reply_vermerk=profile.locale.no_reply_vermerk,
        voice_instruction=profile.locale.openclaw_voice_instruction
        + (" " + profile.locale.openclaw_marken_regel
           if profile.tts_marken and antwort_tts is not None else ""),
        instructions_feld=profile.openclaw_instructions,
        voice_erinnerung=profile.locale.openclaw_voice_erinnerung,
        diarizer=diarizer,
        mood_analyzer=mood_analyzer,
        use_stream=profile.openclaw_stream,
        abort_notify_brain=_barge_cfg.enabled and _barge_cfg.notify_brain,
        voice_controller=voice_controller,
    )

    # --- Küchentimer (Zustand hier, Anzeige/Klingeln auf Senken) ---
    kuechentimer = _start_kuechentimer(profile, audio_sink)
    musik_ducker = _start_musik_ducking(profile)
    _start_satellit_musik(profile, musik_ducker)
    mikro = _start_mikro(profile)

    # Lokale HTTP-Server (von OpenClaw-Tools angesprochen)
    # Anlernen/Löschen meldet der Dienst selbst in den Kanal (seit 2026-11-11)
    start_enroll_server(
        melden=(lambda text: telegram.send(profile.telegram_bot_token, profile.telegram_chat_id, text))
        if profile.telegram_bot_token and profile.telegram_chat_id else None)
    # Neue Stimmen per Telegram (Schritt 3): braucht Lager, Qwen und den Chat
    stimmen_eingang = None
    if isinstance(antwort_tts, AntwortTts) and profile.stt_llamacpp_url:
        _tg = (profile.telegram_bot_token, profile.telegram_chat_id)
        stimmen_eingang = StimmenEingang(
            stimmen_lager,
            LlamaCppAsrStt(profile.stt_llamacpp_url, timeout=30, sprache="German"),
            melden=lambda text: telegram.send(*_tg, text),
            melden_audio=lambda ogg, unterschrift: telegram.send_audio(*_tg, ogg, unterschrift),
            ordner=STIMMEN_EINGANG_DIR, erlaubt=OPENCLAW_MEDIA_DIRS,
            vorbereiten=lambda name: antwort_tts.vorbereiten(_feste_saetze(), name=name),
            # Kurze feste Sätze wählt das Ohr (Denk-Phrasen: nur Nuancen, Jochen)
            antwort=antwort_tts,
            kurze_saetze=[t for t in _feste_saetze() if t not in set(profile.locale.thinking_phrases)],
        )
    start_speak_server(voice_controller=voice_controller, kuechentimer=kuechentimer,
                       mikro=mikro, stimmen_eingang=stimmen_eingang)

    def _ansage_daempfen():
        # Geht die Ansage ans Handy (audio/satellit.py, ziel), bleibt die Musik
        # im Raum des Haupt-Mikrofons, wie sie ist.
        if musik_ducker is None or getattr(audio_source, "ziel", None) is not None:
            return None
        return musik_ducker.ansage()

    start_announce_worker(
        speaker,
        telegram_bot_token=profile.telegram_bot_token,
        telegram_chat_id=profile.telegram_chat_id,
        daempfen=_ansage_daempfen,
    )

    # --- Voice-Aktuator v1 (schneller lokaler Schalt-Pfad, siehe
    # ACTUATOR_V1_PLAN.md) — fehlt/schlägt fehl: Assistant läuft unverändert
    # weiter (Brain-Pfad wie vor diesem Umbau), Fehler dürfen den Start nie
    # verhindern.
    actuator: Actuator | None = None
    if profile.actuator.enabled and not profile.actuator.base_url:
        # Früher stand hier ein echter Host als Default; seit das Repo
        # öffentlich ist, ist er leer. Ohne diese Meldung liefe der Aktuator
        # gegen "/capabilities" und schwiege sich über den Grund aus.
        print("⚠️  Aktuator aktiviert, aber actuator.base_url ist leer — "
              "bitte im Profil setzen (siehe ACTUATOR_INTERFACE.md). Aktuator bleibt aus.")
    elif profile.actuator.enabled:
        try:
            actuator = Actuator(profile.actuator)
            actuator.start()
            if actuator.ready:
                n_ziele = len(actuator.digest or {})
                print(f"🔌 Aktuator aktiv — {n_ziele} Ziele, Version {actuator.version}")
                if profile.actuator.laya_url:
                    # Passt der Checkpoint nicht zu den capabilities, geht das
                    # an die Argus-Gruppe — dort landet, was am Aktuator schief ist.
                    wt = profile.watcher
                    melden = None
                    if wt.chat_id:
                        bot_tok = wt.bot_token or profile.telegram_bot_token
                        melden = lambda text: telegram.send(bot_tok, wt.chat_id, text)  # noqa: E731
                    aktuator_schatten.aufwaermen(actuator, melden)
                    actuator.nach_refresh.append(
                        lambda: aktuator_schatten.pruefe_checkpoint(actuator, melden))
            else:
                print("⚠️  Aktuator aktiviert, aber initialer refresh() fehlgeschlagen — startet ohne Ziel-Vokabular, Poll/MQTT versuchen es weiter")
        except Exception as e:
            print(f"⚠️  Aktuator-Start fehlgeschlagen: {e}")
            actuator = None

    # --- Überwacher (semantische Prüfung jedes Aktuator-Turns via LLM) ---
    # Fehlt der `watcher:`-Block oder enabled=false: kein Overseer. Der
    # Overseer braucht den Aktuator (er prüft dessen Turns), also nur starten
    # wenn auch der Aktuator aktiv ist.
    overseer = None
    if profile.watcher.enabled and profile.watcher.chat_id and actuator is not None:
        try:
            from voice_assistant.services.watcher import Overseer
            wt = profile.watcher
            bot_tok = wt.bot_token or profile.telegram_bot_token

            def _argus_stand(actuator=actuator):
                # Checkpoint@capabilities: ändert sich eins, prüft Argus die
                # nächsten Turns sofort (automatisches Nachtraining).
                ck = (aktuator_schatten.laya_checkpoint(actuator.cfg.laya_url)
                      if actuator.cfg.laya_url else None) or {}
                if actuator.cfg.laya_url and not ck.get("name"):
                    return None          # Laya nicht abfragbar: Fenster nicht neu setzen
                return f"{ck.get('name') or actuator.cfg.klassifikator}@{actuator.version}"

            overseer = Overseer(
                chat_id=wt.chat_id,
                bot_token=bot_tok,
                quiet_start=wt.quiet_start,
                quiet_end=wt.quiet_end,
                llm_url=wt.llm_url,
                llm_model=wt.llm_model,
                llm_api_key=wt.llm_api_key,
                llm_timeout=wt.llm_timeout,
                weltmodell=_argus_weltmodell(wt),
                schatten_uneinig=aktuator_schatten.schatten_uneinig,
                checkpoint=_argus_stand,
                fenster=wt.fenster,
                tageszeit=wt.tageszeit,
            )
            overseer.start()
            llm_info = f", Modell {wt.llm_model}" if wt.llm_model else ""
            if wt.haus_mcp_url:
                llm_info += ", mit Weltmodell"
            if not profile.actuator.schatten and profile.actuator.klassifikator == "laya":
                llm_info += ", OHNE Schatten (nichts sofort bei Uneinigkeit)"
            print(f"👁️  Überwacher aktiv{llm_info}, meldet an Chat {wt.chat_id}, "
                  f"sofort bei Uneinigkeit und {wt.fenster} Turns nach Checkpoint-Wechsel, "
                  f"Rest um {wt.tageszeit} Uhr, still {wt.quiet_start:02d}–{wt.quiet_end:02d} Uhr")
        except Exception as e:
            print(f"⚠️  Überwacher-Start fehlgeschlagen: {e}")
    elif profile.watcher.enabled and not profile.watcher.chat_id:
        print("⚠️  Überwacher aktiviert, aber watcher.chat_id ist leer — "
              "kein Ziel für Meldungen. Überwacher bleibt aus.")

    # --- Aussprache-Liste (Problemwoerter als Phoneme an Piper) ---
    if profile.aussprache.enabled:
        try:
            from voice_assistant.services import aussprache as aussprache_mod
            _as = aussprache_mod.fuer_sprache(profile.aussprache.sprache,
                                              englisch=profile.aussprache.englisch)
            aussprache_mod.einrichten(_as)
            print(f"🗣️  Aussprache-Liste ({profile.aussprache.sprache}): "
                  f"{len(_as._lexikon)} Einträge, Fälle → {_as.faelle_pfad}"
                  + (", englische Stellen englisch" if _as.englisch else ""))
            if _as.englisch:
                # Wortlisten jetzt laden, nicht im ersten gesprochenen Satz.
                from voice_assistant.services.englisch import listen as _wortlisten
                _en, _de = _wortlisten()
                if not (_en and _de):
                    print("⚠️  Englische Stellen: Wortlisten fehlen (/usr/share/dict) — bleibt deutsch")
        except Exception as e:
            print(f"⚠️  Aussprache-Liste nicht geladen: {e}")

    # --- Dienst-Waechter (Ausfall melden + lokale Container neu starten) ---
    # Meldet an dieselbe Gruppe wie der Ueberwacher. Ohne chat_id laeuft er
    # trotzdem: dann steht es nur im Journal, und geheilt wird auch.
    if profile.dienstwaechter.enabled:
        try:
            from voice_assistant.services.dienstwaechter import (
                DienstWaechter, dienste_aus_profil,
            )
            dwc, wt = profile.dienstwaechter, profile.watcher
            dw_bot = wt.bot_token or profile.telegram_bot_token
            dw_dienste = dienste_aus_profil(profile)
            DienstWaechter(
                dw_dienste,
                melden=lambda text: telegram.send(dw_bot, wt.chat_id, text),
                intervall=dwc.intervall,
                gnadenfrist=dwc.gnadenfrist,
                heilen=dwc.heilen,
                ruhe_units=dwc.ruhe_units,
                quiet_start=wt.quiet_start,
                quiet_end=wt.quiet_end,
                max_heilversuche=dwc.max_heilversuche,
                heil_abstand=dwc.heil_abstand,
            ).start()
            print(f"🩺 Dienst-Wächter aktiv: {', '.join(d.name for d in dw_dienste)}"
                  f" (alle {dwc.intervall:.0f} s, Frist {dwc.gnadenfrist:.0f} s,"
                  f" heilen: {'ja' if dwc.heilen else 'nein'}"
                  + (f", Ruhe bei {', '.join(dwc.ruhe_units)}" if dwc.ruhe_units else "")
                  + ")")
        except Exception as e:
            print(f"⚠️  Dienst-Wächter-Start fehlgeschlagen: {e}")

    # --- State-Machine ---
    state = STATE_LISTENING
    state_start = time.time()
    recorded_chunks: list = []
    # Turn-eigene Ergebnis-Queues: pro Aufnahme frisch erzeugt und an die
    # Worker übergeben. Bricht die State-Machine einen Turn ab (STT-Timeout,
    # Diarization-Join-Timeout), schreiben die verwaisten Worker in diese –
    # dann nicht mehr referenzierten – Objekte, statt ein Ergebnis in einen
    # späteren Turn durchsickern zu lassen (früher: prozessweite FIFOs, die
    # sich nach einem einzigen verpassten Ergebnis dauerhaft um eins versetzten).
    turn_stt_q: queue.Queue | None = None
    turn_spk_q: queue.Queue | None = None
    turn_mood_q: queue.Queue | None = None
    silence_counter = 0
    max_internal_pause = 0                  # längste Pause, die durch Sprache wieder aufging
    speech_detected = False
    endpoint_meta: dict = {}                # Endpointing-Telemetrie der aktuellen Aufnahme
    # Endpointing-Parameter des LAUFENDEN Turns. Start immer im Dialog-Modus;
    # die Ein-Satz-Entscheidung nach _ACK_DELAY_SEC schaltet ggf. auf Kommando.
    turn_mode = "dialog"
    turn_silence_limit = _silence_limit
    turn_max_sec = RECORDING_MAX_SEC
    turn_ein_satz = False                   # Ein-Satz erkannt → Kommando-Modus scharf machen
    turn_speech_chunks = 0                  # Chunks mit Sprache seit Aufnahmebeginn
    turn_loud_chunks = 0                    # davon nah am Wakewort-Pegel (_COMMAND_MIN_LEVEL_RATIO)
    turn_laut_zuletzt = 0                   # len(recorded_chunks) beim letzten lauten Sprach-Chunk
    turn_deckel_verlaengert = False         # Kommando-Deckel auf Dialog-Deckel verlängert
    turn_wake_rms = 0.0                     # Pegel des Wakeworts dieses Turns (0 = kein Vergleich)
    # Der Turn ist die Dialog-Aufnahme nach einem Transkript, das nur das
    # Wakewort enthielt (siehe _ist_nur_wakewort). Verhindert eine Schleife,
    # falls auch die zweite Aufnahme nur "Gaston" ergibt.
    nur_wakewort_runde = False
    # Spitze der letzten Follow-up-Aufnahme; leise → Sprecher abwarten
    # (_FOLLOWUP_LEISE_SPITZE).
    followup_spitze = 0
    followup_leise = False
    # Pegel/VAD-Verlauf der laufenden Aufnahme (Rohstoff fürs Nachtunen).
    turn_rms: list[float] = []
    turn_frames_speech = 0
    turn_frames_total = 0
    wake_hits = 0                           # aufeinanderfolgende Frames über Threshold
    # Ein einzelner Frame unter Threshold beendet den Streak NICHT (echte
    # "Gaston"-Rufe tauchen mitten im Wort kurz ab und wurden als 2+1-Near-Miss
    # gespalten). FP-geprüft: 3 Hits mit 1-Frame-Lücke = 0.00 FP/h und
    # 2 Hits mit 1-Frame-Lücke = 0.09 FP/h auf 10.7h Validierungs-Audio
    # (eval_gap.py, 2026-07-05/06).
    wake_gap_used = False
    # Bester Score des aktuellen Streaks — echte Rufe peaken deutlich über
    # dem Threshold (gaston: 0.92-0.99 auf Test-Set + Live-Logs), FPs aus
    # Gesprächsfetzen bleiben flach (FP 2026-07-07: 0.41/0.68). min_peak 0.7
    # eliminiert beide gemessenen FPs (eval_peak.py: 0.00 FP/h auf 10.7h)
    # und kostet nur 1 von 11 triggernden Test-Takes (Peak 0.50).
    wake_peak = 0.0
    wake_announced = False                 # 🟢-Meldung/LED dieses Streaks schon raus?
    # Benötigte Streak-Länge des aktuellen Streaks — kommt pro Wakeword aus
    # manifest.yaml/Config (kurze Wörter erreichen kürzere Streaks).
    current_min_hits = 3
    current_min_peak = 0.0
    current_min_peak_short = 0.0
    current_min_peak_single = 0.0
    current_threshold = 0.65               # Threshold des aktiven Streaks (fürs Score-Log)
    near_miss_until = 0.0                  # Timestamp bis Near-Miss-LED zurückgesetzt wird
    recent_scores: deque[float] = deque(maxlen=30)  # ~1.2s Rolling-Window aller Scores
    # Ringpuffer der letzten ~3s Mic-Audio im LISTENING — enthält beim Trigger
    # das Wakeword selbst (der Trigger fällt 1-2 Frames nach Wortende) und
    # wird als Retraining-/Analyse-Clip archiviert (siehe TRIGGER_AUDIO_DIR).
    wake_ring: deque = deque()
    wake_ring_samples = 0
    # Mitschnitt nach jedem Near-Miss (profile.nearmiss_shadow): was wurde nach
    # dem Fast-Ruf gesagt? STT + Torfrage nur ins Log, nie ausgefuehrt, kein
    # Label — siehe voice_assistant/nearmiss_shadow.py.
    nearmiss_shadow = None
    if profile.nearmiss_shadow:
        nearmiss_shadow = NearMissShadow(
            stt=speaches_stt if profile.speaches_base else None,
            actuator=actuator,
            archive_dir=TRIGGER_AUDIO_DIR,
            log_path=os.path.join(WORKSPACE, "nearmiss_shadow.jsonl"),
            turn_laeuft=lambda: current_state[0] != STATE_LISTENING,
        )
        print("👥 Near-Miss-Schatten aktiv (6 s Mitschnitt, nur Log)")
    # Prüfung nach dem Trigger (profile.wake_pruefung): Fläche der Score-Kurve
    # + Qwen auf dem Wake-Clip, NUR ins Log (voice_assistant/wake_pruefung.py).
    wake_pruefung = None
    if profile.wake_pruefung.enabled:
        wake_pruefung = WakePruefung(
            stt=(LlamaCppAsrStt(profile.stt_llamacpp_url, timeout=_PRUEF_TIMEOUT,
                                sprache=profile.stt_llamacpp_sprache or None)
                 if profile.stt_llamacpp_url else None),
            log_path=os.path.join(WORKSPACE, "wake_pruefung.jsonl"),
            flaeche_grenze=profile.wake_pruefung.flaeche_grenze,
            anfang=profile.wake_pruefung.anfang,
            anfang_grenze=profile.wake_pruefung.anfang_grenze,
            schranke=profile.wake_pruefung.schranke,
            flaeche_durch=profile.wake_pruefung.flaeche_durch,
        )
        _anfaenge = ", ".join(
            f"{w.bundle} „{wake_pruefung.anfang_fuer(w.bundle) or '–'}“"
            for w in profile.wakewords) or profile.wake_pruefung.anfang
        if wake_pruefung.schranke:
            print(f"🚧 Wake-Schranke aktiv: Anfang {_anfaenge} "
                  f"≥ {profile.wake_pruefung.anfang_grenze}, sonst Near-Miss "
                  f"(Ausfall/Frist {profile.wake_pruefung.frist_s:g} s → durch)")
        else:
            print(f"🔎 Wake-Prüfung im Schatten aktiv (Fläche ≥ {profile.wake_pruefung.flaeche_grenze}"
                  " oder Qwen hört das Wort"
                  + (f"; Anfang {_anfaenge} ≥ {profile.wake_pruefung.anfang_grenze}"
                     if profile.wake_pruefung.anfang else "") + ", nur Log)")
    # Rückspul-Puffer (profile.rewind): letzte Minuten Mikro + Score-Verlauf im
    # RAM; gesichert nur bei Trigger (Vorlauf) und manuellem Marker.
    _rewind_cfg = profile.rewind
    rewind = None
    if _rewind_cfg.enabled:
        rewind = RewindBuffer(
            _rewind_cfg.seconds, TRIGGER_AUDIO_DIR,
            os.path.join(WORKSPACE, "rueckspul.jsonl"),
        )
        if _rewind_cfg.marker_mqtt_host and _rewind_cfg.marker_topic:
            rewind.marker_starten(
                _rewind_cfg.marker_mqtt_host, _rewind_cfg.marker_mqtt_port,
                _rewind_cfg.marker_topic,
            )
        print(f"⏪ Rückspul-Puffer aktiv ({_rewind_cfg.seconds:.0f} s, "
              f"Vorlauf je Trigger {_rewind_cfg.before_trigger_seconds:.0f} s, "
              f"Marker: {_rewind_cfg.marker_topic or 'keiner'})")
    _wake_ring_max = int(RATE_OW * 3.0)
    trigger_audio_id: str | None = None    # verbindet wake- und rec-Clip eines Triggers
    # Wake-Schranke (wake_pruefung.schranke): Urteil der laufenden Prüfung. Bis
    # es da ist, läuft die Aufnahme, aber Trigger-Zeile und Wake-Clip sind noch
    # nicht geschrieben — verworfen wird daraus ein Near-Miss.
    schranke_urteil = None
    schranke_frist = 0.0
    schranke_t0 = 0.0
    schranke_event: dict = {}
    schranke_chunks: list = []
    turn_wake_nach: int | None = None   # Wörter hinter dem Wakewort im Wake-Clip
    ack_gespielt = False                # "Ja?" lief in der laufenden Aufnahme
    aufnahme_ack_echo = False           # ... in der Aufnahme, deren STT gerade läuft
    ack_idx = 0                         # Chunk-Index der Aufnahme beim "Ja?"
    ack_echo_s = _ACK_ECHO_SEC          # Echo-Fenster des laufenden "Ja?" (Länge + Nachhall)
    # Wake-Clip des laufenden Turns — bleibt über das Ende der Aufnahme hinaus
    # stehen (anders als trigger_audio_id), damit der AUSGANG des Turns noch auf
    # den Trigger bezogen protokolliert werden kann. Siehe _log_outcome().
    turn_audio: str | None = None
    # Wie turn_audio, aber NICHT von _log_outcome geleert: der Wake-Clip des
    # laufenden Turns muss beim Abbruch noch greifbar sein. Ein per Stopp-Wort
    # abgebrochener Turn ist der haerteste Fehltrigger-Beleg, den es gibt (die
    # Selbst-Label-Regel aus tools/wake_triage.py) — und genau der ginge sonst
    # verloren, weil der Turn seine Outcome-Zeile schon geschrieben hat.
    turn_wake_audio: str | None = None
    # Wake-Clip des Turns, den ein Barge-in gerade abgebrochen hat. Wird in
    # STATE_PROCESSING verbraucht: war es ein Stopp-Wort, bekommt DIESER Clip
    # das Fehltrigger-Label — nicht der Clip des Abbruchs selbst.
    bargein_abgebrochen_audio: str | None = None
    trigger_audio_bundle = ""
    followup_round = 0                     # aktuelle Follow-up-Runde (0 = kein Follow-up aktiv)
    followup_rms_sum = 0.0
    followup_rms_count = 0
    followup_vad_speech = 0
    followup_sprache_ab = 0.0
    # Hält beim Aktuator-Handshake {"intent":..., "request_id":...} zwischen
    # Rückfrage und der ja/nein-Antwort im nächsten Turn. Muss überall, wo ein
    # Handshake ins Leere läuft, wieder auf None zurückgesetzt werden — sonst
    # sickert er in einen späteren Turn durch.
    pending_confirm: dict | None = None
    # Küchentimer: Befehl, zu dem gerade "Welchen Timer?" gefragt wurde. Wird
    # an denselben Stellen zurückgesetzt wie pending_confirm.
    pending_timer = None
    # Wie oft in diesem Wake-Zyklus schon wegen VERDICT_UNKLAR nachgefragt
    # wurde. Deckelt die Klärungsschleife (siehe MAX_UNKLAR_ROUNDS).
    unklar_round = 0
    # Satz vor dieser Rückfrage — geht mit, wenn auch die Antwort unklar ist
    # und der Brain entscheidet.
    unklar_erst_text = ""
    unklar_erst_grund = None

    # Ein-Satz-Kommando: "Ja?" wird verzögert gespielt. ack_pending=True nach
    # dem Trigger, ack_deadline = Triggerzeit + _ACK_DELAY_SEC. Im
    # STATE_RECORDING wird nach Ablauf entschieden: Sprache erkannt → kein
    # "Ja?", Still → "Ja?" spielen. ack_path wird vom Trigger-Pfad gesetzt.
    ack_pending = False
    ack_deadline = 0.0
    ack_path = ""
    # Barge-in unterdrueckt das "Ja?": der Nutzer hat gerade hineingesprochen
    # (und im Abbruch-Fall ausdruecklich um Ruhe gebeten) — da ist eine
    # Rueckfrage die falsche Antwort. Die Ein-Satz-Entscheidung selbst bleibt,
    # weil davon der straffe Nachlauf haengt.
    ack_suppress = False
    # Turn, der aus einem Barge-in entstand. Traegt zwei Dinge: das Stopp-Wort
    # darf dann als EINZELNES Wort gelten (das Mikro war ohne Wakewort offen —
    # gleiche Ueberlegung wie bei followup_round/unklar_round), und die Quittung
    # nach dem Abbruch wird nur hier gesprochen.
    bargein_round = 0
    # Die Aufnahme nach einem Barge-in endete, weil nach dem Trigger nichts
    # mehr kam (reiner Abbruch, siehe STATE_RECORDING). Dann geht der Turn nie
    # an den Brain — egal, was die STT aus dem kurzen Stueck macht.
    bargein_still = False
    # Barge-in ist gerade stummgeschaltet, weil der Assistent selbst spricht
    # (nur bei while_speaking=False). Merker, damit der Ring genau EINMAL beim
    # Uebergang geleert wird und nicht bei jedem Chunk.
    barge_muted = False
    # Nummer des laufenden Turns in state.turn_control. Wird in STATE_PROCESSING
    # vergeben, bevor irgendetwas gesprochen oder an OpenClaw geschickt wird.
    turn_nr = 0
    # Wie viele der recorded_chunks aus dem Pre-Roll stammen (also VOR dem
    # Trigger aufgenommen wurden) — die haben den VAD nie gesehen und dürfen
    # bei den Sprach-Gates nicht mitzählen.
    pre_roll_chunks = 0
    # Satelliten (audio/satellit.py): die Quelle bekommt jeden Zustand mit und
    # weiss, welchem Geraet der laufende Turn gehoert (audio_source.aktiv,
    # None = Haupt-Mikrofon). Ein Satellit erkennt sein Wakeword selbst — im
    # Transkript steht es nie, und es gibt keinen Wake-Clip.
    _satellit_zustand = getattr(audio_source, "zustand", None)

    # Musik-Raum je Satellit (satelliten[].musik_raum): den daempft dessen Turn.
    _sat_musik_raum = {s.name: s.musik_raum for s in profile.satelliten if s.musik_raum}

    def _satelliten_turn() -> bool:
        return getattr(audio_source, "aktiv", None) is not None

    def _log_outcome(ausgang: str, **extra) -> None:
        """Protokolliert, was aus einem Trigger geworden ist — einmal je Trigger.

        Das ist der Rohstoff für die selbstlabelnde Triage (tools/wake_triage.py):
        ein Trigger, aus dem ein ausgeführtes Schaltkommando wurde, war
        garantiert ein echter Ruf; einer, den der Nutzer mit einem Stopp-Wort
        abgebrochen hat, garantiert ein Fehltrigger. Beides steht sonst nirgends
        in einer Form, die sich auf den Wake-Clip beziehen lässt — der
        Aktuator-Log kennt die Audio-Datei nicht, und das Journal ist kein
        Datenformat.

        Nur der erste Turn nach dem Wakeword zählt (Follow-ups haben keinen
        eigenen Trigger), und nur einmal: turn_audio wird danach geleert.
        """
        nonlocal turn_audio
        if turn_audio is None:
            return
        _log_wake_event({"result": "outcome", "audio": turn_audio,
                         "ausgang": ausgang, **extra})
        turn_audio = None

    def _flush_endpoint(transcript: str | None = None, **extra) -> None:
        """Schreibt die Endpointing-Telemetrie des Turns — auf JEDEM Ausgang.

        Vorher hing das am normalen Pfad: ein mit Stopp-Wort abgebrochener
        oder als "keine Sprache" verworfener Turn schrieb gar keine Zeile.
        Damit fehlten ausgerechnet die kaputten Aufnahmen im endpoint.log —
        der Fernseh-Vorfall vom 2026-08-01 stand nirgends darin, obwohl er
        21,9 s lief. Genau die sind aber die Fälle, gegen die getunt wird.
        """
        nonlocal endpoint_meta
        if not endpoint_meta:
            return
        if transcript is not None:
            extra.setdefault("transcript", transcript)
            extra.setdefault("ends_clean", _ends_clean(transcript))
        endpoint_meta.update(extra)
        _log_endpoint(endpoint_meta)
        endpoint_meta = {}

    if _korpus_sichern():
        _cleanup_trigger_audio()

    leds.set_phase(LED_IDLE)
    print("\n🎤 Ready – waiting for wakeword...\n")

    try:
        while True:
            if _satellit_zustand is not None:
                _satellit_zustand(state)
            audio_16 = audio_source.read_chunk()
            if musik_ducker is not None:
                # Nach read_chunk: erst dort steht fest, ob ein Satellit den
                # Turn eroeffnet hat. tts_lock: wir sprechen (Denkpause sonst);
                # ein Lebenszeichen zaehlt nicht, das darf in die Musik.
                musik_ducker.zustand(state, _satelliten_turn(),
                                     tts_lock.locked() and not lebenszeichen.is_set(),
                                     raum=_sat_musik_raum.get(getattr(audio_source, "aktiv", None)))
            now = time.time()
            current_state[0] = state
            if rewind is not None:
                rewind.feed(now, _STATE_NAMEN.get(state, str(state)), audio_16)
                for marker in rewind.marker_abholen():
                    # Manueller Marker (Taster): "eben hat er nicht reagiert".
                    stamm = datetime.now().strftime("%Y%m%d_%H%M%S") + "_marker_rueckspul"
                    rewind.sichern("marker", stamm, extra=marker)
                    print(f"[{now:.1f}s] ⏪ Marker ({marker['action']}) — Rückspul wird gesichert")
                    if state == STATE_LISTENING:
                        # Quittung: kurzes Aufleuchten wie beim Near-Miss —
                        # nur im Leerlauf, sonst gehört der Ring dem Turn.
                        leds.set_phase(LED_NEAR_MISS)
                        near_miss_until = now + 0.6

            # Reale Chunk-Länge einmalig messen → zeitbasiertes Endpointing auflösen
            if _chunk_sec == 0.0 and len(audio_16) > 0:
                _chunk_sec = len(audio_16) / RATE_OW
                if not _silence_override:
                    _silence_limit = max(1, round(_silence_seconds / _chunk_sec))
                # Nie geduldiger als der Dialog-Modus: wer silence_chunks_limit
                # (Legacy, in Chunks) kurz stellt, würde sonst mit einem
                # Kommando LÄNGER warten als mit einer normalen Anfrage.
                _command_silence_limit = min(
                    _silence_limit,
                    max(1, round(profile.command_silence_seconds / _chunk_sec)),
                )
                _command_min_speech_chunks = max(
                    1, round(_COMMAND_MIN_SPEECH_SEC / _chunk_sec)
                )
                print(
                    f"📏 Endpointing: chunk={_chunk_sec * 1000:.0f}ms, "
                    f"silence_limit={_silence_limit} chunks "
                    f"≈ {_silence_limit * _chunk_sec:.2f}s, "
                    f"kommando={_command_silence_limit} chunks "
                    f"≈ {_command_silence_limit * _chunk_sec:.2f}s"
                )

            # Schatten-Aufnahme: Leerlauf verlassen (Trigger) → mit dem
            # Bisherigen abschliessen; im Leerlauf jeden Chunk mitnehmen.
            if nearmiss_shadow is not None and nearmiss_shadow.aktiv:
                if state == STATE_LISTENING:
                    nearmiss_shadow.feed(audio_16)
                else:
                    nearmiss_shadow.abbrechen("Trigger")

            # --- LISTENING ---
            if state == STATE_LISTENING:
                # Eigene Ansagen (voice_speak_text, Timer) sind kein Raum.
                if umgebung_pegel is not None and len(audio_16) > 0:
                    if tts_lock.locked():
                        umgebung_pegel.luecke()
                    else:
                        umgebung_pegel.feed(now, audio_16)
                        _umg_zeit = now
                if len(audio_16) > 0:
                    wake_ring.append(audio_16.copy())
                    wake_ring_samples += len(audio_16)
                    while wake_ring_samples > _wake_ring_max and len(wake_ring) > 1:
                        wake_ring_samples -= len(wake_ring.popleft())

                if near_miss_until > 0.0 and now >= near_miss_until:
                    leds.set_phase(LED_IDLE)
                    near_miss_until = 0.0

                sat = (audio_source.satellit_trigger()
                       if _satellit_zustand is not None else None)
                if sat is not None:
                    # Satellit (Handy mit Ava): das Geraet hat sein Wakeword
                    # selbst erkannt und eine Session geoeffnet. Kein Score,
                    # kein Gate, kein Wake-Clip — direkt in die Aufnahme. Der
                    # aktuelle Chunk ist schon Sprache nach dem Wakeword.
                    sat_name, sat_phrase = sat
                    print(f"[{now:.1f}s] 📱 Satellit {sat_name}: "
                          f"{sat_phrase or 'ohne Wakeword'} → Aufnahme")
                    # Eigenes result: die Wake-Werkzeuge (wake_triage,
                    # wake_corpus) zaehlen nur trigger/nearmiss mit Clip.
                    _log_wake_event({"result": "satellit", "satellit": sat_name,
                                     "wakeword": sat_phrase})
                    trigger_audio_id = None
                    turn_audio = None
                    turn_wake_audio = None
                    unklar_round = 0
                    current_wakeword = profile.wakewords[0]
                    turn_wake_rms = 0.0
                    wake_ring.clear()
                    wake_ring_samples = 0
                    wakeword.reset()
                    wake_hits = 0
                    wake_peak = 0.0
                    wake_announced = False
                    wake_gap_used = False
                    leds.set_phase(LED_RECORDING)
                    voice_controller.set_default_voice(current_wakeword.tts_voice)
                    near_miss_until = 0.0
                    state = STATE_RECORDING
                    state_start = time.time()
                    recorded_chunks = [audio_16.copy()]
                    pre_roll_chunks = 0
                    silence_counter = 0
                    max_internal_pause = 0
                    speech_detected = False
                    turn_mode = "dialog"
                    turn_silence_limit = _silence_limit
                    turn_max_sec = RECORDING_MAX_SEC
                    turn_ein_satz = False
                    turn_speech_chunks = 0
                    turn_loud_chunks = 0
                    turn_laut_zuletzt = 0
                    turn_deckel_verlaengert = False
                    nur_wakewort_runde = False
                    bargein_round = 0
                    turn_rms = []
                    turn_frames_speech = 0
                    turn_frames_total = 0
                    # Kein "Ja?" und keine Ein-Satz-Entscheidung, also immer
                    # Dialog-Nachlauf (2 s statt 1 s). Der Satellit spielt nach
                    # dem Wakeword seinen eigenen Weck-Ton, und das Wakeword
                    # steckt nicht in der Aufnahme: jede Aufnahme sah deshalb
                    # "durchgesprochen" aus. Wer den Ton abwartete, wurde nach
                    # 1 s abgeschnitten (2026-10-13 07:21:52, "Ich sage." statt
                    # eines Schaltbefehls). Kostet bei Kommandos 1 s.
                    ack_pending = False
                    ack_path = ""
                    ack_suppress = True
                    continue

                hit = wakeword.feed(audio_16)
                if hit is not None:
                    recent_scores.append(hit.score)
                    if rewind is not None:
                        rewind.score(hit.score, "leerlauf")
                if hit is None:
                    pass  # noch 1280 Samples sammeln bevor neue Prediction
                elif hit.score > hit.threshold:
                    wake_hits += 1
                    wake_peak = max(wake_peak, hit.score)
                    # Best-scorender Kandidat dieses Frames wird zum aktiven
                    # Wakeword — bleibt stehen, bis der Streak endet (unten).
                    current_wakeword = wakeword_by_name.get(hit.name, current_wakeword)
                    current_min_hits = hit.min_hits
                    current_min_peak = hit.min_peak
                    current_min_peak_short = hit.min_peak_short
                    current_min_peak_single = hit.min_peak_single
                    current_threshold = hit.threshold
                    if not wake_announced and _gate_passed(
                        wake_hits, wake_peak, current_min_hits,
                        current_min_peak, current_min_peak_short, current_min_peak_single,
                    ):
                        wake_announced = True
                        leds.set_phase(LED_WAKEWORD)
                        print(f"[{now:.1f}s] 🟢 Wakeword detected: {current_wakeword.bundle}")
                        if musik_ducker is not None:
                            musik_ducker.vorab()
                elif wake_hits >= current_min_hits and not wake_gap_used:
                    # erste Lücke im Streak tolerieren (zählt nicht als Hit) —
                    # aber erst ab min_hits echten Hits, sonst näht die Toleranz
                    # zwei unabhängige Noise-Bursts zu einem Trigger zusammen
                    wake_gap_used = True
                else:
                    beam = getattr(audio_source, "beam_angle", None)
                    beam_str = f"  LED {beam:.0f} ({beam * 30:.0f}°)" if beam is not None else ""
                    if _gate_passed(
                        wake_hits, wake_peak, current_min_hits,
                        current_min_peak, current_min_peak_short, current_min_peak_single,
                    ):
                        # Pegel-Gate (wake_rms_min): ZUSTÄTZLICHE Bedingung, die
                        # Score-Logik bleibt unberührt. 0.0 = aus (Default), dann
                        # verhält sich das Profil exakt wie bisher. Bestand der
                        # Streak das Score-Gate, nicht aber den Pegel, feuert der
                        # Trigger NICHT — stattdessen Near-Miss mit
                        # failed_on="min_rms" + gemessenem rms (siehe
                        # _archive_level_blocked_nearmiss). Rechnung identisch zum
                        # Replay (tools/wake_rms_replay.py) via voice_assistant.wake_rms.
                        _level_ok, _lvl_rms = _level_gate_ok(wake_ring, _wake_rms_min)
                        _um = _umgebung_urteil(wake_hits, _wake_level_rms(wake_ring), now)
                        if _level_ok and _um is not None and not _um.ok:
                            # Laut, zu kurzer Streak, Rufer nicht nah: Near-Miss.
                            nm_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                            _save_trigger_audio(list(wake_ring), current_wakeword.bundle, "nearmiss", nm_id)
                            nm_event = {
                                "result": "nearmiss",
                                "bundle": current_wakeword.bundle,
                                "hits": wake_hits,
                                "peak": round(wake_peak, 3),
                                "min_hits": current_min_hits,
                                "threshold": current_threshold,
                                "failed_on": "umgebung",
                                "umgebung": _um.als_log(),
                                "scores": [round(s, 3) for s in recent_scores],
                                "beam": float(beam) if beam is not None else None,
                                "audio": f"{nm_id}_{current_wakeword.bundle}_nearmiss.wav",
                            }
                            _log_wake_event(nm_event)
                            if nearmiss_shadow is not None:
                                nearmiss_shadow.start(nm_event, _pre_roll(wake_ring, _PRE_ROLL_SEC))
                            print(f"[{now:.1f}s] ⚡ Near-Miss [{current_wakeword.bundle}] "
                                  f"(laut: Raum {_um.gleitend:.0f}, Ruhe {_um.ruhe:.0f}, "
                                  f"{wake_hits} Frames < {_um_cfg.streng_min_hits}, "
                                  f"Wakewort {_um.wake_rms:.0f} nicht nah){beam_str}")
                            leds.set_phase(LED_NEAR_MISS)
                            near_miss_until = now + 0.6
                            if musik_ducker is not None:
                                musik_ducker.verworfen()
                        elif not _level_ok:
                            nm_event = _archive_level_blocked_nearmiss(
                                wake_ring, current_wakeword.bundle,
                                wake_hits, wake_peak,
                                current_min_hits, current_min_peak,
                                current_min_peak_short, current_min_peak_single,
                                current_threshold, recent_scores, beam, _lvl_rms,
                            )
                            if nearmiss_shadow is not None:
                                nearmiss_shadow.start(nm_event, _pre_roll(wake_ring, _PRE_ROLL_SEC))
                            print(f"[{now:.1f}s] ⚡ Near-Miss [{current_wakeword.bundle}] "
                                  f"(Pegel {round(_lvl_rms):.0f} < {_wake_rms_min:.0f})"
                                  f"{beam_str}")
                            leds.set_phase(LED_NEAR_MISS)
                            near_miss_until = now + 0.6
                            if musik_ducker is not None:
                                musik_ducker.verworfen()
                        else:
                            print(f"[{now:.1f}s] 📊 [{current_wakeword.bundle}] {_format_wake_scores(recent_scores, current_threshold)}{beam_str}")
                            trigger_audio_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                            trigger_audio_bundle = current_wakeword.bundle
                            # Klärungs-Rückfragen gelten je Wake-Zyklus. Hier und
                            # nur hier zurücksetzen: die Rückfrage selbst geht über
                            # FOLLOWUP (ohne neuen Trigger), der Zähler muss sie
                            # also überleben.
                            unklar_round = 0
                            if not (wake_pruefung is not None and wake_pruefung.schranke):
                                _save_trigger_audio(list(wake_ring), trigger_audio_bundle, "wake", trigger_audio_id)
                            turn_audio = f"{trigger_audio_id}_{trigger_audio_bundle}_wake.wav"
                            turn_wake_audio = turn_audio
                            # Die Sekunden VOR dem Trigger sichern: vergebliche Versuche
                            # davor hinterlassen sonst nichts (rewind.py).
                            if rewind is not None and _rewind_cfg.before_trigger_seconds > 0:
                                rewind.sichern(
                                    "trigger", f"{trigger_audio_id}_{trigger_audio_bundle}_vorlauf",
                                    seconds=_rewind_cfg.before_trigger_seconds,
                                    extra={"wake_audio": turn_audio},
                                )
                            # Trigger genauso protokollieren wie den Near-Miss —
                            # ein Sweep braucht beide Klassen im selben Log.
                            trigger_event = {
                                "ts": datetime.now().isoformat(timespec="seconds"),
                                "result": "trigger",
                                **({"umgebung": _um.als_log()} if _um is not None else {}),
                                "bundle": trigger_audio_bundle,
                                "hits": wake_hits,
                                "peak": round(wake_peak, 3),
                                "required_peak": round(
                                    _required_peak(wake_hits, current_min_peak, current_min_peak_short, current_min_peak_single), 3
                                ),
                                "min_hits": current_min_hits,
                                "threshold": current_threshold,
                                "scores": [round(s, 3) for s in recent_scores],
                                "beam": float(beam) if beam is not None else None,
                                "audio": f"{trigger_audio_id}_{trigger_audio_bundle}_wake.wav",
                            }
                            if wake_pruefung is not None and wake_pruefung.schranke:
                                schranke_urteil = wake_pruefung.start(trigger_event, list(wake_ring))
                                schranke_t0 = now
                                schranke_frist = now + profile.wake_pruefung.frist_s
                                schranke_event = trigger_event
                                schranke_chunks = list(wake_ring)
                            else:
                                _log_wake_event(trigger_event)
                                if wake_pruefung is not None:
                                    wake_pruefung.start(trigger_event, list(wake_ring))
                            # Ein-Satz-Kommando: LED SOFORT, kein play_wav.
                            # Pre-Roll aus dem Ring VOR dem clear() abgreifen — er
                            # trägt den Anfang eines durchgesprochenen Kommandos
                            # (siehe _PRE_ROLL_SEC). Und KEIN flush: was seit dem
                            # letzten gelesenen Chunk in der Quelle liegt, schließt
                            # die Lücke zwischen Pre-Roll und Aufnahme.
                            # "Ja?" kommt verzögert (siehe STATE_RECORDING, ack_pending).
                            pre_roll = _pre_roll(wake_ring, _PRE_ROLL_SEC)
                            turn_wake_rms = _wake_level_rms(wake_ring)
                            wake_ring.clear()
                            wake_ring_samples = 0
                            leds.set_phase(LED_RECORDING)
                            voice_controller.set_default_voice(current_wakeword.tts_voice)
                            near_miss_until = 0.0
                            wakeword.reset()
                            state = STATE_RECORDING
                            state_start = time.time()
                            recorded_chunks = list(pre_roll)
                            pre_roll_chunks = len(pre_roll)
                            silence_counter = 0
                            max_internal_pause = 0
                            speech_detected = False
                            turn_mode = "dialog"
                            turn_silence_limit = _silence_limit
                            turn_max_sec = RECORDING_MAX_SEC
                            turn_ein_satz = False
                            turn_speech_chunks = 0
                            turn_loud_chunks = 0
                            turn_laut_zuletzt = 0
                            turn_deckel_verlaengert = False
                            nur_wakewort_runde = False
                            bargein_round = 0   # frischer Ruf, kein Barge-in (s. "keine Sprache" unten)
                            turn_rms = []
                            turn_frames_speech = 0
                            turn_frames_total = 0
                            ack_pending = True
                            ack_gespielt = False
                            turn_wake_nach = None
                            ack_deadline = now + _ACK_DELAY_SEC
                            ack_path = _ack_wahl(current_wakeword)
                            ack_suppress = False
                    elif wake_hits >= 1:
                        # Wakeword-Name mitloggen: current_wakeword wurde von den
                        # Frames dieses Streaks gesetzt → erlaubt False-Positive-
                        # Zuordnung pro Modell.
                        last_scores = " ".join(f"{s:.2f}" for s in list(recent_scores)[-5:])
                        peak_str = (
                            f", Peak {wake_peak:.2f} < {_required_peak(wake_hits, current_min_peak, current_min_peak_short, current_min_peak_single):.2f}"
                            if wake_hits >= current_min_hits or wake_hits == 1
                            else ""
                        )
                        print(f"[{now:.1f}s] ⚡ Near-Miss [{current_wakeword.bundle}] ({wake_hits} Frame{'s' if wake_hits > 1 else ''}: {last_scores}{peak_str}){beam_str}")
                        # Near-Miss-Clip + Event archivieren: das ist der Fall,
                        # den wir zum Nachjustieren von min_hits/min_peak (und
                        # fürs Nachtraining) brauchen — bislang fiel er weg.
                        # wake_ring wird bewusst NICHT geleert: folgt kurz
                        # darauf der echte Ruf, behält der seinen vollen
                        # 3-Sekunden-Kontext.
                        nm_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                        _save_trigger_audio(
                            list(wake_ring), current_wakeword.bundle, "nearmiss", nm_id
                        )
                        nm_event = {
                            "result": "nearmiss",
                            "bundle": current_wakeword.bundle,
                            "hits": wake_hits,
                            "peak": round(wake_peak, 3),
                            "required_peak": round(
                                _required_peak(wake_hits, current_min_peak, current_min_peak_short, current_min_peak_single), 3
                            ),
                            "min_hits": current_min_hits,
                            "threshold": current_threshold,
                            "failed_on": "min_hits" if wake_hits < current_min_hits else "min_peak",
                            **({"umgebung": _umgebung_urteil(wake_hits, _wake_level_rms(wake_ring), now).als_log()}
                               if umgebung_pegel is not None else {}),
                            "scores": [round(s, 3) for s in recent_scores],
                            "beam": float(beam) if beam is not None else None,
                            "audio": f"{nm_id}_{current_wakeword.bundle}_nearmiss.wav",
                        }
                        _log_wake_event(nm_event)
                        if nearmiss_shadow is not None:
                            nearmiss_shadow.start(nm_event, _pre_roll(wake_ring, _PRE_ROLL_SEC))
                        leds.set_phase(LED_NEAR_MISS)
                        near_miss_until = now + 0.6
                    wake_hits = 0
                    wake_peak = 0.0
                    wake_announced = False
                    wake_gap_used = False

                # Sicherheits-Timeout: nicht länger als 1s auf Streak-Ende warten
                # (Peak-Bedingung gilt auch hier — echte Rufe peaken früh)
                if wake_hits >= 25 and wake_peak >= current_min_peak:
                    beam = getattr(audio_source, "beam_angle", None)
                    beam_str = f"  LED {beam:.0f} ({beam * 30:.0f}°)" if beam is not None else ""
                    # Pegel-Gate auch hier (siehe Streak-Ende-Pfad oben): ein
                    # Timeout-Trigger ist score-seitig bestanden, kann aber am
                    # Pegel scheitern. Gleiche Behandlung — Near-Miss statt Trigger.
                    # Dieser zweite Weg darf nicht vergessen werden: ein Streak
                    # von 25 Frames (~2 s) entsteht eher am Fernseher als an
                    # einem gesprochenen Wakewort — ohne die Prüfung hätte das
                    # Gate ein Loch, das ausgerechnet Dauergeräusch nutzt.
                    # Der Reset (wake_hits/wake_peak/…) steht gemeinsam am Ende
                    # dieses Blocks und gilt für beide Zweige.
                    _level_ok, _lvl_rms = _level_gate_ok(wake_ring, _wake_rms_min)
                    if not _level_ok:
                        nm_event = _archive_level_blocked_nearmiss(
                            wake_ring, current_wakeword.bundle,
                            wake_hits, wake_peak,
                            current_min_hits, current_min_peak,
                            current_min_peak_short, current_min_peak_single,
                            current_threshold, recent_scores, beam, _lvl_rms,
                        )
                        if nearmiss_shadow is not None:
                            nearmiss_shadow.start(nm_event, _pre_roll(wake_ring, _PRE_ROLL_SEC))
                        print(f"[{now:.1f}s] ⚡ Near-Miss [{current_wakeword.bundle}] "
                              f"(Timeout, Pegel {round(_lvl_rms):.0f} < {_wake_rms_min:.0f})"
                              f"{beam_str}")
                        leds.set_phase(LED_NEAR_MISS)
                        near_miss_until = now + 0.6
                    else:
                        print(f"[{now:.1f}s] 📊 [{current_wakeword.bundle}] {_format_wake_scores(recent_scores, current_threshold)} (Timeout){beam_str}")
                        trigger_audio_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                        trigger_audio_bundle = current_wakeword.bundle
                        if not (wake_pruefung is not None and wake_pruefung.schranke):
                            _save_trigger_audio(list(wake_ring), trigger_audio_bundle, "wake", trigger_audio_id)
                        turn_audio = f"{trigger_audio_id}_{trigger_audio_bundle}_wake.wav"
                        turn_wake_audio = turn_audio
                        # Die Sekunden VOR dem Trigger sichern: vergebliche Versuche
                        # davor hinterlassen sonst nichts (rewind.py).
                        if rewind is not None and _rewind_cfg.before_trigger_seconds > 0:
                            rewind.sichern(
                                "trigger", f"{trigger_audio_id}_{trigger_audio_bundle}_vorlauf",
                                seconds=_rewind_cfg.before_trigger_seconds,
                                extra={"wake_audio": turn_audio},
                            )
                        _um = _umgebung_urteil(wake_hits, _wake_level_rms(wake_ring), now)
                        trigger_event = {
                            "ts": datetime.now().isoformat(timespec="seconds"),
                            "result": "trigger",
                            "via": "timeout",
                            **({"umgebung": _um.als_log()} if _um is not None else {}),
                            "bundle": trigger_audio_bundle,
                            "hits": wake_hits,
                            "peak": round(wake_peak, 3),
                            "required_peak": round(current_min_peak, 3),
                            "min_hits": current_min_hits,
                            "threshold": current_threshold,
                            "scores": [round(s, 3) for s in recent_scores],
                            "beam": float(beam) if beam is not None else None,
                            "audio": f"{trigger_audio_id}_{trigger_audio_bundle}_wake.wav",
                        }
                        # Prüfung wie in Pfad 1 (bis 2026-11-08 lief sie hier nicht).
                        if wake_pruefung is not None and wake_pruefung.schranke:
                            schranke_urteil = wake_pruefung.start(trigger_event, list(wake_ring))
                            schranke_t0 = now
                            schranke_frist = now + profile.wake_pruefung.frist_s
                            schranke_event = trigger_event
                            schranke_chunks = list(wake_ring)
                        else:
                            _log_wake_event(trigger_event)
                            if wake_pruefung is not None:
                                wake_pruefung.start(trigger_event, list(wake_ring))
                        # Ein-Satz-Kommando: identisch zu Trigger-Pfad 1 — LED sofort,
                        # kein play_wav, Pre-Roll statt flush, "Ja?" verzögert.
                        pre_roll = _pre_roll(wake_ring, _PRE_ROLL_SEC)
                        turn_wake_rms = _wake_level_rms(wake_ring)
                        wake_ring.clear()
                        wake_ring_samples = 0
                        leds.set_phase(LED_RECORDING)
                        voice_controller.set_default_voice(current_wakeword.tts_voice)
                        near_miss_until = 0.0
                        wakeword.reset()
                        state = STATE_RECORDING
                        state_start = time.time()
                        recorded_chunks = list(pre_roll)
                        pre_roll_chunks = len(pre_roll)
                        silence_counter = 0
                        max_internal_pause = 0
                        speech_detected = False
                        turn_mode = "dialog"
                        turn_silence_limit = _silence_limit
                        turn_max_sec = RECORDING_MAX_SEC
                        turn_ein_satz = False
                        turn_speech_chunks = 0
                        turn_loud_chunks = 0
                        turn_laut_zuletzt = 0
                        turn_deckel_verlaengert = False
                        nur_wakewort_runde = False
                        bargein_round = 0   # frischer Ruf, kein Barge-in (s. "keine Sprache" unten)
                        turn_rms = []
                        turn_frames_speech = 0
                        turn_frames_total = 0
                        ack_pending = True
                        ack_gespielt = False
                        turn_wake_nach = None
                        ack_deadline = now + _ACK_DELAY_SEC
                        ack_path = _ack_wahl(current_wakeword)
                        ack_suppress = False
                    wake_hits = 0
                    wake_peak = 0.0
                    wake_announced = False
                    wake_gap_used = False

            # --- RECORDING ---
            elif state == STATE_RECORDING:
                recorded_chunks.append(audio_16.copy())
                if _vad_turn != (state, state_start):
                    _vad_turn = (state, state_start)
                    sprach_vad.neuer_turn(_vad_raum(), aktiv=not _satelliten_turn())
                _is_speech, _rms, _sf, _tf = sprach_vad.chunk(audio_16, turn_silence_limit)
                # Echo des eigenen "Ja?" ist keine Sprache (_ACK_ECHO_SEC).
                if ack_gespielt and (len(recorded_chunks) - ack_idx) * _chunk_sec <= ack_echo_s:
                    _is_speech = False
                turn_rms.append(_rms)
                turn_frames_speech += _sf
                turn_frames_total += _tf
                if _is_speech:
                    if speech_detected:
                        max_internal_pause = max(max_internal_pause, silence_counter)
                    speech_detected = True
                    silence_counter = 0
                    turn_speech_chunks += 1
                    if _rms >= _COMMAND_MIN_LEVEL_RATIO * turn_wake_rms:
                        turn_loud_chunks += 1
                        turn_laut_zuletzt = len(recorded_chunks)
                elif speech_detected:
                    silence_counter += 1

                # Wake-Schranke: bis das Urteil da ist, läuft nur die Aufnahme
                # weiter; "Ja?" und das Aufnahme-Ende warten.
                schranke_wartet = False
                if schranke_urteil is not None:
                    _se = _schranke_entscheid(schranke_urteil, now >= schranke_frist)
                    if _se == _SCHRANKE_WARTEN:
                        schranke_wartet = True
                    else:
                        _sj = schranke_urteil.job
                        _sinfo = {
                            "ergebnis": _se,
                            "anfang_lp": _sj.get("anfang_lp"),
                            "anfang_grenze": _sj.get("anfang_grenze"),
                            "text": _sj.get("text"),
                            "wartezeit_s": round(now - schranke_t0, 2),
                        }
                        schranke_urteil = None
                        turn_wake_nach = woerter_nach_wakewort(_sj)
                        _sid, _sb = trigger_audio_id, trigger_audio_bundle
                        if _se == _SCHRANKE_VERWORFEN:
                            nm_event = {
                                **schranke_event,
                                "result": "nearmiss",
                                "failed_on": "anfang",
                                "schranke": _sinfo,
                                "audio": f"{_sid}_{_sb}_nearmiss.wav",
                            }
                            _save_trigger_audio(schranke_chunks, _sb, "nearmiss", _sid)
                            _log_wake_event(nm_event)
                            print(f"[{now:.1f}s] ⚡ Near-Miss [{_sb}] (Schranke: Anfang "
                                  f"{_sinfo['anfang_lp']} < {_sinfo['anfang_grenze']}, "
                                  f"„{_sinfo['text']}“, nach {_sinfo['wartezeit_s']:.2f} s)")
                            if nearmiss_shadow is not None:
                                # Was seit dem Trigger aufgenommen wurde, ist der
                                # Anfang des Mitschnitts danach.
                                nearmiss_shadow.start(nm_event, recorded_chunks)
                            leds.set_phase(LED_NEAR_MISS)
                            near_miss_until = now + 0.6
                            if musik_ducker is not None:
                                musik_ducker.verworfen()
                            trigger_audio_id = None
                            turn_audio = None
                            turn_wake_audio = None
                            ack_pending = False
                            schranke_event, schranke_chunks = {}, []
                            state = STATE_LISTENING
                            continue
                        _save_trigger_audio(schranke_chunks, _sb, "wake", _sid)
                        _log_wake_event({**schranke_event, "schranke": _sinfo})
                        schranke_event, schranke_chunks = {}, []
                        if _se != "durch":
                            print(f"[{now:.1f}s] 🚧 Schranke ohne Urteil ({_se}) → durch")

                # Ein-Satz-Kommando: "Ja?" verzögert spielen. Nach _ACK_DELAY_SEC
                # entscheiden: Sprache erkannt → User spricht weiter → kein "Ja?"
                # (LED-Ring reicht). Still → "Ja?" spielen wie bisher.
                # play_wav blockiert ~0,6s — währenddessen läuft Audio weiter in
                # den Puffer, der nächste Loop-Durchlauf holt es ab. KEIN flush.
                if ack_pending and now >= ack_deadline and not schranke_wartet:
                    ack_pending = False
                    befehl_im_clip = (not speech_detected and not ack_suppress
                                      and turn_wake_nach is not None
                                      and turn_wake_nach >= _BEFEHL_IM_CLIP_WOERTER)
                    # Diese Entscheidung ist die einzige verlässliche Auskunft
                    # darüber, ob durchgesprochen wurde — aus dem Wake-Clip
                    # allein ist sie NICHT rekonstruierbar (er endet, bevor das
                    # nächste Wort beginnt; eine Tail-RMS-Heuristik traf gegen
                    # diese Wahrheit nur 6 von 9). Deshalb mitschreiben: erst
                    # damit lässt sich messen, ob Ein-Satz-Rufe schlechter
                    # triggern als Rufe mit Pause (tools/wake_triage.py).
                    _log_wake_event({
                        "result": "ack",
                        "bundle": current_wakeword.bundle,
                        "ein_satz": speech_detected or befehl_im_clip,
                        **({"befehl_im_wakeclip": turn_wake_nach} if befehl_im_clip else {}),
                        "audio": (f"{trigger_audio_id}_{trigger_audio_bundle}_wake.wav"
                                  if trigger_audio_id else None),
                    })
                    if speech_detected:
                        # Ein-Satz heißt in der Praxis: kurzer, knapper
                        # Schaltbefehl, der bewusst am Brain vorbeigeht — da
                        # zählt Tempo, und Denkpausen kommen nicht vor. Der
                        # straffe Nachlauf greift aber erst, wenn genug
                        # Sprache da war (siehe Sperre oben). Er begrenzt
                        # zugleich den Schaden, wenn die Einstufung von
                        # Störgeräusch kam (Fernseher, Vorfall 2026-08-01):
                        # so ein Turn endet nach Sekunden statt am Deckel.
                        turn_ein_satz = True
                        print(f"[{now:.1f}s] ⚡ Ein-Satz erkannt — kein Ja?")
                    elif befehl_im_clip:
                        # Der Befehl steckt im Pre-Roll, danach kommt nichts
                        # mehr. Ohne "Ja?" gäbe es keine Sprache für den VAD,
                        # die Aufnahme liefe bis zum Deckel: deshalb zählt der
                        # Pre-Roll hier als Sprache, und es gilt der
                        # Kommando-Nachlauf. Spricht der Nutzer weiter, hält
                        # der VAD die Aufnahme wie gewohnt offen.
                        turn_ein_satz = True
                        speech_detected = True
                        silence_counter = 0
                        turn_mode = "kommando"
                        turn_silence_limit = _command_silence_limit
                        turn_max_sec = profile.command_max_seconds
                        print(f"[{now:.1f}s] ⚡ Befehl schon im Wake-Clip "
                              f"({turn_wake_nach} Wörter nach dem Wakewort) — kein Ja?")
                    elif ack_suppress:
                        print(f"[{now:.1f}s] 🔇 Barge-in — kein Ja?")
                    elif os.path.exists(ack_path):
                        print(f"[{now:.1f}s] 🔊 Playing acknowledgement...")
                        ack_idx = len(recorded_chunks)
                        try:
                            ack_echo_s = max(_ACK_ECHO_SEC, wav_dauer(ack_path) + _ACK_ECHO_NACH_SEC)
                        except Exception:
                            ack_echo_s = _ACK_ECHO_SEC
                        audio_sink.play_wav(ack_path)
                        ack_gespielt = True

                # Kommando-Modus wird NICHT schon von der Ein-Satz-Einstufung
                # scharf, sondern erst, wenn wirklich gesprochen wurde. Grund:
                # der Ein-Satz-Entscheid springt auch auf den Ausklang des
                # Wakewords an (belegt an 20260730_181211: "Gaston", 2,0 s
                # Pause, dann erst das Kommando — trotzdem ein_satz=true; 30
                # von 37 protokollierten Entscheidungen lauten "Ein-Satz").
                # Ohne diese Sperre stirbt so eine Aufnahme mitten in der
                # Pause und das Kommando ist komplett weg. Mit ihr verhält
                # sich der Fall wie bisher, bis genug Sprache da war.
                # Gezählt wird nur Sprache nahe am Wakewort-Pegel: eine
                # leisere Stimme im Hintergrund füllt die Sperre sonst
                # ebenso (siehe _COMMAND_MIN_LEVEL_RATIO).
                if (
                    turn_ein_satz
                    and turn_mode == "dialog"
                    and turn_loud_chunks >= _command_min_speech_chunks
                ):
                    turn_mode = "kommando"
                    turn_silence_limit = _command_silence_limit
                    turn_max_sec = profile.command_max_seconds
                    print(
                        f"[{now:.1f}s] ⚡ Kommando-Modus: "
                        f"{turn_silence_limit * _chunk_sec:.1f}s Nachlauf, "
                        f"max {turn_max_sec:.0f}s"
                    )

                timeout = (now - state_start) > turn_max_sec
                if timeout and _deckel_verlaengern(
                    turn_mode, turn_deckel_verlaengert, bargein_round,
                    (len(recorded_chunks) - turn_laut_zuletzt) * _chunk_sec,
                    turn_loud_chunks * _chunk_sec,
                    (len(recorded_chunks) - pre_roll_chunks) * _chunk_sec,
                ):
                    turn_deckel_verlaengert = True
                    turn_max_sec = RECORDING_MAX_SEC
                    timeout = False
                    print(f"[{now:.1f}s] ⏩ Kommando-Deckel erreicht, es wird noch "
                          f"gesprochen — Deckel {turn_max_sec:.0f}s")
                # Nach dem "Ja?" nichts gesagt (das Echo zählt nicht, siehe
                # _ACK_ECHO_SEC): nach einer Nachlauflänge Schluss.
                kein_start = (ack_gespielt and not speech_detected
                              and (len(recorded_chunks) - ack_idx) * _chunk_sec
                              > ack_echo_s + turn_silence_limit * _chunk_sec)
                timeout = timeout or kein_start
                stop = speech_detected and silence_counter >= turn_silence_limit
                # Reiner Abbruch: nach einem Barge-in kommt eine Nachlauf-Laenge
                # lang keine Sprache. Das Stopp-Wort steckt dann ganz im
                # Pre-Roll ("Gaston stopp" ist gesagt, bevor der Trigger
                # feuert), und den sieht der VAD nie — ohne diese Regel wartete
                # die Aufnahme auf Sprache, die nicht kommt, bis der Nutzer bei
                # offener Aufnahme (Ring rot) noch einmal "Stopp" sagte. So bei
                # allen drei Abbruechen im Archiv (2026-09-23, -10-05, -10-06).
                # Gezaehlt in Chunks, nicht in Uhrzeit: nach dem Abbruch-Beep
                # kommt ein Rueckstau auf einmal (wie tools/endpoint_replay.py
                # --bargein). Warum nicht einfach den Pre-Roll als Sprache
                # zaehlen: dann endete die Aufnahme genauso frueh, aber die
                # STT muesste aus dem kurzen Stueck das Stopp-Wort lesen — bei
                # Qwen klappte das in 2 von 3 Faellen ("Gastvorstellung."), und
                # was sie nicht erkennt, ginge als neuer Auftrag an den Brain.
                still_abbruch = _ist_stiller_abbruch(
                    bargein_round, speech_detected,
                    len(recorded_chunks) - pre_roll_chunks, turn_silence_limit,
                )

                if (stop or timeout or still_abbruch) and not schranke_wartet:
                    reason = ("silence" if stop
                              else "bargein_still" if still_abbruch
                              else "kein_start_nach_ja" if kein_start else "timeout")
                    pre_roll_sec = pre_roll_chunks * _chunk_sec
                    dur = len(recorded_chunks) * _chunk_sec
                    print(
                        f"[{now:.1f}s] ⏹  Recording stopped ({reason}), "
                        f"{dur:.1f}s audio (davon {pre_roll_sec:.1f}s Pre-Roll)"
                    )
                    ack_pending = False  # egal ob gespielt oder nicht — Turn ist vorbei
                    aufnahme_ack_echo, ack_gespielt = ack_gespielt, False
                    endpoint_meta = {
                        "phase": "recording",
                        "reason": reason,
                        "dur_s": round(dur, 2),
                        "pre_roll_s": round(pre_roll_sec, 2),
                        "mode": turn_mode,
                        "silence_limit": turn_silence_limit,
                        "silence_seconds": round(turn_silence_limit * _chunk_sec, 2),
                        "max_seconds": turn_max_sec,
                        "max_internal_pause_s": round(max_internal_pause * _chunk_sec, 2),
                        "followup_round": followup_round,
                        "wake_rms": round(turn_wake_rms, 1),
                        "laute_sprache_s": round(turn_loud_chunks * _chunk_sec, 2),
                        "deckel_verlaengert": turn_deckel_verlaengert,
                        **_signal_stats(turn_rms, turn_frames_speech, turn_frames_total),
                        **sprach_vad.als_log(_chunk_sec),
                        **_dsp_sprachenergie(state_start),
                    }
                    if trigger_audio_id is not None:
                        _save_trigger_audio(recorded_chunks, trigger_audio_bundle, "rec", trigger_audio_id)
                        # Zweiter Kanal derselben Aufnahme (ReSpeaker-Firmware mit
                        # zweitem Audiokanal): die letzten len(recorded_chunks)
                        # gelieferten Chunks — die Aufnahme besteht aus genau
                        # diesen, Pre-Roll eingeschlossen. Fuer den STT-Vergleich
                        # Kanal 0 gegen Kanal 1 (tools/stt_vergleich.py --kanaele).
                        # Endet auf _kanal2.wav, nicht _rec.wav: die Werkzeuge,
                        # die *_rec.wav suchen, sehen die Datei nicht.
                        if hasattr(audio_source, "kanal2_letzte"):
                            _save_trigger_audio(
                                audio_source.kanal2_letzte(len(recorded_chunks)),
                                trigger_audio_bundle, "rec_kanal2", trigger_audio_id,
                            )
                        trigger_audio_id = None
                    # Der Pre-Roll zählt für MIN_SPEECH_CHUNKS nicht mit — sonst
                    # wäre das Gate allein durch ihn immer erfüllt.
                    # Der reine Abbruch geht trotzdem durch die STT: sein
                    # Stopp-Wort im Pre-Roll ist der Beleg fuer das
                    # Fehltrigger-Label und die Quittung.
                    bargein_still = still_abbruch
                    if still_abbruch or (
                        speech_detected and (len(recorded_chunks) - pre_roll_chunks) >= MIN_SPEECH_CHUNKS
                    ):
                        leds.set_phase(LED_STT)
                        state = STATE_PROCESSING
                        turn_stt_q = queue.Queue()
                        turn_spk_q = queue.Queue()
                        turn_mood_q = queue.Queue()
                        workers.start_stt(recorded_chunks.copy(), turn_stt_q)
                        workers.start_diarization(recorded_chunks.copy(), turn_spk_q)
                        workers.start_mood(recorded_chunks.copy(), turn_mood_q)
                    else:
                        print(f"[{now:.1f}s] ⚠️  No speech detected")
                        _log_outcome("keine_sprache")
                        _flush_endpoint(ausgang="keine_sprache")
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        # Sonst bliebe ein Barge-in ohne Sprache markiert, und der
                        # NAECHSTE normale Ruf liefe als Barge-in — Aktuator
                        # gesperrt (2026-10-05 16:59: "Tischlicht aus" -> Brain).
                        bargein_round = 0
                        state = STATE_LISTENING

            # --- PROCESSING (STT running) ---
            elif state == STATE_PROCESSING:
                try:
                    text = turn_stt_q.get_nowait()
                    # Ab hier beginnt die folgenreiche Haelfte des Turns
                    # (Sprechen, Schalten, OpenClaw). Sie bekommt eine Nummer,
                    # damit ein Barge-in genau DIESEN Turn abbrechen kann und
                    # ein verwaister Worker des VORIGEN nicht in ihn
                    # hineinspricht. Und die Senke wird freigegeben: ein
                    # vorangegangener Abbruch hat sie stumm geschaltet.
                    turn_nr = turn_control.begin()
                    _sink_resume(audio_sink)
                    # Barge-in-Fenster wird gleich betreten — der Ringpuffer
                    # darf die eben beendete Aufnahme nicht mitbringen, sonst
                    # steckt sie im Pre-Roll eines Abbruchs.
                    if bargein is not None:
                        bargein.reset()
                    war_bargein = bargein_round
                    bargein_round = 0
                    war_bargein_still = bargein_still
                    bargein_still = False
                    # Eigenes "Ja?" im Transkript (voice_assistant/ack_echo.py):
                    # nur Erst-Turn, nur wenn es in dieser Aufnahme lief.
                    ack_echo_vorher = None
                    if (aufnahme_ack_echo and followup_round == 0 and not unklar_round
                            and not war_bargein and pending_confirm is None
                            and pending_timer is None):
                        _ohne = ohne_ack_echo(text)
                        if _ohne != text:
                            print(f"[{now:.1f}s] 🔁 Eigenes Ja? im Transkript: '{text}' → '{_ohne}'")
                            _log_wake_event({"result": "ack_echo", "audio": turn_wake_audio,
                                             "vorher": text, "nachher": _ohne})
                            ack_echo_vorher, text = text, _ohne
                    aufnahme_ack_echo = False
                    leise_verdict = None
                    if followup_leise:
                        # Nur bei leiser Aufnahme auf den Sprecher warten (~50 ms),
                        # und das Urteil zuruecklegen: die Zweige unten holen es
                        # sich selbst.
                        followup_leise = False
                        try:
                            leise_verdict = turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                            turn_spk_q.put(leise_verdict)
                        except queue.Empty:
                            pass
                    if leise_verdict is not None and _followup_leise_fremd(
                            followup_spitze, leise_verdict.status):
                        # Fernseher oder Halluzination auf Rauschen statt einer
                        # Antwort (2026-10-21 21:39 "Ich bin ein kleiner Junge.").
                        print(f"[{now:.1f}s] 🔇 Follow-up leise ({followup_spitze}) und "
                              f"fremd → verworfen: '{text}'")
                        write_current_speaker(leise_verdict, current_wakeword.bundle)
                        _flush_endpoint(text, ausgang="followup_leise_fremd")
                        if nur_wakewort_runde:
                            _log_outcome("nur_wakewort")
                        leds.set_phase(LED_IDLE)
                        pending_confirm = None
                        pending_timer = None
                        pending_reply_text[0] = None
                        followup_round = 0
                        state = STATE_LISTENING
                        print(f"[{now:.1f}s] 🎤 Ready – waiting for wakeword...")
                    elif ack_echo_vorher is not None and not text:
                        # Nur das eigene "Ja?" gehört: nichts an den Brain.
                        # Wer gerufen hat und schweigt, ruft noch einmal.
                        print(f"[{now:.1f}s] 🔁 Nur das eigene Ja? gehört → nichts an den Brain")
                        _log_outcome("nur_ack_echo", transcript=ack_echo_vorher)
                        _flush_endpoint(ack_echo_vorher, ausgang="nur_ack_echo")
                        try:
                            turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        try:
                            turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        state = STATE_LISTENING
                    elif pending_confirm is not None:
                        # Ja/Nein-Antwort auf eine Aktuator-Rückfrage (Handshake).
                        try:
                            turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        try:
                            turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        _flush_endpoint(text, ausgang="handshake")
                        confirm_intent = pending_confirm["intent"]
                        confirm_request_id = pending_confirm["request_id"]
                        confirm_resp = None
                        if _is_no(text):
                            print(f"[{now:.1f}s] 🔌 Aktuator: Rückfrage verneint ('{text}') → abgebrochen")
                            speaker.speak("Okay, dann nicht.")
                            antwort = "nein"
                        elif _is_yes(text):
                            antwort = "ja"
                            confirm_resp = actuator.execute(confirm_intent, confirm_request_id, bestaetigt=True)
                            if confirm_resp is None:
                                print(f"[{now:.1f}s] 🔌 Aktuator: Bestätigung — Haussteuerung antwortet nicht")
                                speaker.speak("Die Haussteuerung antwortet nicht.")
                            else:
                                status = confirm_resp.get("status")
                                print(f"[{now:.1f}s] 🔌 Aktuator: Bestätigung ('{text}') → {status}")
                                speaker.speak(confirm_resp.get("gesprochen") or "Erledigt.")
                        else:
                            print(f"[{now:.1f}s] 🔌 Aktuator: Rückfrage-Antwort unverständlich ('{text}') → abgebrochen")
                            speaker.speak("Ich habe das nicht verstanden. Abgebrochen.")
                            antwort = "unverstanden"
                        # Zweite Zeile zum selben request_id: der Überwacher
                        # sieht so, ob eine Rückfrage bestätigt oder verworfen
                        # wurde — sonst endete die Spur bei "zurueckgestellt".
                        _log_actuator_turn({
                            "phase": "handshake",
                            "request_id": confirm_request_id,
                            "transcript": pending_confirm.get("transcript"),
                            "speaker": pending_confirm.get("speaker"),
                            "antwort_transcript": text,
                            "antwort": antwort,
                            "intent": confirm_intent,
                            "status": (confirm_resp or {}).get(
                                "status", "abgebrochen" if antwort != "ja" else "keine_antwort"
                            ),
                            "ausgefuehrt": (confirm_resp or {}).get("ausgefuehrt"),
                            "gesprochen": (confirm_resp or {}).get("gesprochen"),
                        })
                        pending_confirm = None
                        pending_timer = None
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        # Über PAUSE zurück: speaker.speak() blockiert die
                        # Hauptschleife, das Mikro puffert derweil die eigene
                        # Ansage mit. PAUSE macht audio_source.flush() +
                        # wakeword.reset(), sonst läuft der TTS-Nachhall in die
                        # Wakeword-Erkennung. pending_reply_text leeren, damit
                        # PAUSE keine Follow-up-Runde startet.
                        pending_reply_text[0] = None
                        state = STATE_PAUSE
                        state_start = time.time()
                    elif (kuechentimer is not None and ist_timer_stopp(text)
                          and kuechentimer.klingeln_aus(nachlauf_s=TIMER_STOPP_NACHLAUF_S)):
                        # "Gaston, stopp" während ein Timer klingelt (oder kurz
                        # danach): beendet NUR das Klingeln, der Timer bleibt
                        # sichtbar (Jochen 2026-10-10). Vor dem allgemeinen
                        # Stopp-Muster, das im Erst-Turn zwei Wörter verlangt.
                        print(f"[{now:.1f}s] ⏰ Timer: Klingeln beendet ('{text}')")
                        _log_outcome("timer", aktion="klingeln_aus", transcript=text)
                        _flush_endpoint(text, ausgang="timer_stopp")
                        _sprecher_nachtragen(
                            turn_spk_q, turn_mood_q, current_wakeword.bundle, time.time(),
                            lambda v, text=text: _log_timer_turn({
                                "transcript": text, "aktion": "klingeln_aus",
                                "speaker": v.name, "speaker_status": v.status}))
                        speaker.speak("Okay.")
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        unklar_round = 0
                        pending_reply_text[0] = None
                        state = STATE_PAUSE
                        state_start = time.time()
                    elif (not war_bargein and pending_timer is None
                          and stotter_marke.erkannt(text)):
                        # --- „Gaston, halte fest, da war ein Stotterer“ ---
                        # (services/stotter_marke.py, Jochen 2026-12-19):
                        # sichert die letzte Antwort-Aufnahme und die
                        # Planer-Zeilen, bevor eine neue Antwort sie
                        # überschreibt. Auch im Follow-up, nicht per Barge-in.
                        bargein_abgebrochen_audio = None
                        _flush_endpoint(text, ausgang="stotterer")
                        try:
                            from voice_assistant import config as _cfg
                            marke = stotter_marke.festhalten(
                                text, workspace=WORKSPACE, antwort_wav=_cfg.LAST_REPLY_WAV,
                                antwort_txt=_cfg.LAST_REPLY_TXT,
                                planer_log=_cfg.SATZ_PLANER_PROTOKOLL,
                                followup_round=followup_round, satellit=_satelliten_turn())
                            print(f"[{now:.1f}s] 📌 Stotterer festgehalten: "
                                  f"{marke.get('antwort_wav')} "
                                  f"(Antwort {marke.get('antwort_alter_s')} s alt, "
                                  f"{len(marke['saetze'])} Planer-Zeilen)")
                            quittung = "Notiert."
                        except Exception as exc:
                            print(f"[{now:.1f}s] ⚠️  Stotterer festhalten: {exc}")
                            quittung = "Das konnte ich nicht festhalten."
                        _log_outcome("stotterer", transcript=text)
                        _sprecher_nachtragen(turn_spk_q, turn_mood_q, current_wakeword.bundle,
                                             time.time(), lambda v: None)
                        speaker.speak(quittung)
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        unklar_round = 0
                        pending_reply_text[0] = None
                        state = STATE_PAUSE
                        state_start = time.time()
                    elif (not war_bargein
                          and pending_timer is None and mikro is not None
                          and (mikro_befehl := mikro_parser.parse(text)) is not None):
                        # --- „Gaston, stell dich taub“ (services/mikro_stumm.py) ---
                        # Auch am Satelliten: nur von dort geht „hör wieder
                        # zu“, das stumme Haupt-Mikrofon hört den Satz nicht.
                        # Auch im Follow-up und nach der Rückfrage (seit
                        # 2026-11-22): „stell dich taub“ wurde als „stelle ich
                        # für zehn Minuten auf“ verhört, die Klarstellung im
                        # Follow-up ging an den Brain, der antwortete „das
                        # machst du selbst“.
                        bargein_abgebrochen_audio = None
                        _flush_endpoint(text, ausgang="mikro")
                        if mikro_befehl.stumm:
                            mikro_erg = mikro.stumm(mikro_befehl.sekunden, mikro_befehl.unbegrenzt,
                                                    quelle="sprache")
                        else:
                            mikro_erg = mikro.an(quelle="sprache")
                        print(f"[{now:.1f}s] 🔇 Mikro: {mikro_befehl} → {mikro_erg.text}")
                        _log_outcome("mikro", stumm=mikro_befehl.stumm, transcript=text)
                        _sprecher_nachtragen(
                            turn_spk_q, turn_mood_q, current_wakeword.bundle, time.time(),
                            lambda v, text=text, erg=mikro_erg, sat=_satelliten_turn():
                            mikro.protokoll(
                                transcript=text, ok=erg.ok, stumm=erg.stumm, bis=erg.bis,
                                satellit=sat,
                                speaker=v.name, speaker_status=v.status))
                        speaker.speak(mikro_erg.text)
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        unklar_round = 0
                        pending_reply_text[0] = None
                        state = STATE_PAUSE
                        state_start = time.time()
                    elif (followup_round == 0 and not unklar_round and not war_bargein
                          and pending_timer is None
                          and musik_ducker is not None and musik_ducker.befehle is not None
                          and (not _satelliten_turn()
                               or audio_source.aktiv in _sat_musik_raum)
                          and (musik_befehl := musik_parser.parse(text)) is not None
                          and (musik_erg := musik_ducker.befehle.ausfuehren(
                              musik_befehl,
                              _sat_musik_raum.get(audio_source.aktiv)
                              if _satelliten_turn() else None,
                              _musik_bewerter(
                                  musik_befehl.aktion, turn_spk_q,
                                  audio_source.aktiv if _satelliten_turn() else None)))
                          is not None):
                        # --- Musik-Schnellweg: fester Erkenner, kein Modell ---
                        # Die Bedingung FUEHRT den Befehl schon aus: lehnt die
                        # Bridge ab (mehrere Raeume, nichts zum Fortsetzen …),
                        # ist sie False und der Satz geht weiter an den Brain.
                        # Vor dem Stopp-Muster: "Gaston, stopp, stopp die Musik
                        # bitte wieder." (Journal) ist dort ein Abbruch. Nur im
                        # Erst-Turn, wie Timer und Aktuator. Ein Handy-Turn nur
                        # mit musik_raum, und ohne gesagten Raum gilt der
                        # (2026-11-15: "mach etwas lauter" am Handy ging an den
                        # Schalt-Klassifikator und wurde eine Rueckfrage).
                        bargein_abgebrochen_audio = None
                        _save_last_recording(recorded_chunks)
                        _flush_endpoint(text, ausgang="musik")
                        print(f"[{now:.1f}s] 🎵 Musik: {musik_befehl} → {musik_erg.raum} "
                              f"({musik_erg.ms:.0f} ms): {musik_erg.text}")
                        _log_outcome("musik", aktion=musik_befehl.aktion, transcript=text)
                        musik_log = {
                            "transcript": text,
                            "wakeword": current_wakeword.bundle,
                            "aktion": musik_befehl.aktion,
                            "raum_gesprochen": musik_befehl.raum,
                            "raum": musik_erg.raum,
                            "ms": round(musik_erg.ms),
                            "antwort": musik_erg.antwort,
                            "gesprochen": musik_erg.text,
                        }
                        _sprecher_nachtragen(
                            turn_spk_q, turn_mood_q, current_wakeword.bundle, time.time(),
                            lambda v, musik_log=musik_log: _log_musik_turn(
                                {**musik_log, "speaker": v.name, "speaker_status": v.status}))
                        speaker.speak(musik_erg.text)
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        pending_reply_text[0] = None
                        state = STATE_PAUSE
                        state_start = time.time()
                    elif pending_timer is not None:
                        # Antwort auf "Welchen Timer? Nudel oder Pizza?"
                        timer_befehl, pending_timer = pending_timer, None
                        _flush_endpoint(text, ausgang="timer_rueckfrage")
                        if _is_stop_command(text, 1):
                            antwort = "Okay, dann nicht."
                        else:
                            antwort = kuechentimer.antwort_auf_rueckfrage(timer_befehl, text).text
                        print(f"[{now:.1f}s] ⏰ Timer-Rückfrage: '{text}' → {antwort}")
                        _sprecher_nachtragen(
                            turn_spk_q, turn_mood_q, current_wakeword.bundle, time.time(),
                            lambda v, text=text, antwort=antwort, b=timer_befehl: _log_timer_turn({
                                "phase": "rueckfrage", "transcript": text, "aktion": b.aktion,
                                "gesprochen": antwort,
                                "speaker": v.name, "speaker_status": v.status}))
                        speaker.speak(antwort)
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        pending_reply_text[0] = None
                        state = STATE_PAUSE
                        state_start = time.time()
                    # unklar_round zählt hier wie eine Follow-up-Runde: das Mikro
                    # ist ohne Wakewort offen, also muss ein einzelnes "Stopp"
                    # reichen (das strengere Erst-Muster verlangt zwei Wörter).
                    # dank_abschluss zuerst auswerten: hinter einem "or" bliebe
                    # die Variable ungesetzt, sobald schon das Stopp-Muster trifft.
                    elif (dank_abschluss := (followup_round > 0 and not war_bargein
                                             and _is_dank_abschluss(text))) or \
                            _is_stop_command(text, followup_round or unklar_round or war_bargein):
                        if dank_abschluss:
                            print(f"[{now:.1f}s] 🙏 Dank beendet das Gespräch: '{text}'")
                        else:
                            print(f"[{now:.1f}s] 🛑 Stop word detected: '{text}'")
                        _log_outcome(
                            "dank" if dank_abschluss else "stopwort", transcript=text,
                            via="bargein" if war_bargein else None,
                        )
                        _flush_endpoint(
                            text, ausgang="dank" if dank_abschluss else "stopwort",
                            via="bargein" if war_bargein else None,
                        )
                        # Diarization- und Mood-Resultat verwerfen damit Queues nicht überlaufen
                        try:
                            turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        try:
                            turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        # Der abgebrochene Turn war ein Fehltrigger — und das
                        # ist kein Schluss, sondern eine Handlung des Nutzers:
                        # er hat mitten in der Antwort "Stopp" gesagt. Dieselbe
                        # Beweiskraft wie ein Stopp-Wort in der Aufnahme, nur
                        # einen Turn spaeter. Eigene Zeile auf den Clip des
                        # abgebrochenen Turns, damit tools/wake_triage.py das
                        # Label findet (dort sticht die spaetere Zeile die
                        # fruehere "brain"-Zeile, die kein Label ergibt).
                        if war_bargein and bargein_abgebrochen_audio:
                            _log_wake_event({
                                "result": "outcome",
                                "audio": bargein_abgebrochen_audio,
                                "ausgang": "stopwort",
                                "via": "bargein",
                                "transcript": text,
                            })
                        bargein_abgebrochen_audio = None
                        # Quittung nur nach einem Barge-in: dort hat der
                        # Nutzer in eine laufende Ansage hineingesprochen und
                        # braucht die Auskunft, dass der Abbruch ankam (die LED
                        # allein sieht er womoeglich nicht). Ein Stopp-Wort in
                        # der normalen Aufnahme quittiert weiterhin stumm.
                        if war_bargein and _barge_cfg.ack:
                            speaker.speak(_barge_cfg.ack, turn=turn_nr)
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        state = STATE_LISTENING
                    elif (
                        followup_round == 0
                        and not unklar_round
                        and not war_bargein
                        and not nur_wakewort_runde
                        and not _satelliten_turn()
                        and _ist_nur_wakewort(text, current_wakeword.bundle)
                    ):
                        # Nur "Gaston" im Transkript: der Nutzer hat auf das
                        # "Ja?" gewartet, die Aufnahme endete zu früh. Statt
                        # "Gaston." an den Brain zu schicken, das "Ja?"
                        # nachholen und eine Dialog-Aufnahme öffnen. Kein
                        # _log_outcome: der Trigger war echt, sein Ausgang
                        # ist der des nächsten Turns. Der Aktuator bleibt
                        # dort erlaubt (followup_round bleibt 0) — es ist
                        # weiterhin die Erstansprache.
                        print(f"[{now:.1f}s] 🙋 Nur das Wakewort ('{text}') → Ja? und zuhören")
                        _flush_endpoint(text, ausgang="nur_wakewort")
                        try:
                            turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        try:
                            turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        nur_wakewort_runde = True
                        audio_source.flush()
                        wakeword.reset()
                        if ack_path and os.path.exists(ack_path):
                            audio_sink.play_wav(ack_path)
                        elif os.path.exists(FOLLOWUP_BEEP_PATH):
                            audio_sink.play_wav(FOLLOWUP_BEEP_PATH)
                        audio_source.flush()
                        leds.set_phase(LED_RECORDING)
                        state = STATE_FOLLOWUP
                        state_start = time.time()
                        recorded_chunks = []
                        pre_roll_chunks = 0
                        silence_counter = 0
                        max_internal_pause = 0
                        speech_detected = False
                        turn_mode = "dialog"
                        turn_silence_limit = _silence_limit
                        turn_max_sec = RECORDING_MAX_SEC
                        turn_ein_satz = False
                        turn_speech_chunks = 0
                        turn_loud_chunks = 0
                        turn_laut_zuletzt = 0
                        turn_deckel_verlaengert = False
                        turn_rms = []
                        turn_frames_speech = 0
                        turn_frames_total = 0
                        followup_rms_sum = 0.0
                        followup_rms_count = 0
                        followup_vad_speech = 0
                    elif war_bargein:
                        # Ein Barge-in bricht nur ab, er ist nie ein neuer
                        # Auftrag (Jochen 2026-10-21: "nach einem stop gaston
                        # einfach nur schluss"). Bis dahin ging ein Barge-in
                        # ohne erkanntes Stopp-Wort an den Brain. Am
                        # 2026-10-21 18:19-18:21 las die STT das "Stopp
                        # Gaston" viermal nicht ("Staubgastur. Kannst immer
                        # alle probieren.", "Gast hoch.", ein Satz an jemand
                        # anderen, "Gaston.") — jeder wurde ein neuer Turn,
                        # der wieder abgebrochen werden musste, der letzte
                        # mit Antwort und Follow-up. Unter 25 Barge-ins im
                        # Journal war kein echter neuer Auftrag; wer einen
                        # hat, ruft nach dem Abbruch-Ton noch einmal.
                        # Ohne Stopp-Wort kein Fehltrigger-Label und keine
                        # Quittung: der Beep hat den Abbruch schon angezeigt,
                        # das "Okay" sagt "Stopp verstanden".
                        ausgang = "bargein_still" if war_bargein_still else "bargein_ohne_stopp"
                        print(f"[{now:.1f}s] 🛑 Abbruch ohne weiteren Auftrag: '{text}'")
                        _log_outcome(ausgang, transcript=text, via="bargein")
                        _flush_endpoint(text, ausgang=ausgang, via="bargein")
                        try:
                            turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        try:
                            turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        bargein_abgebrochen_audio = None
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        state = STATE_LISTENING
                    elif (kuechentimer is not None and text and followup_round == 0
                          and not war_bargein
                          and (timer_befehl := timer_parser.parse(text)) is not None):
                        # --- Küchentimer-Schnellweg: fester Parser, kein Modell ---
                        # Vor dem Aktuator und mit denselben Sperren (nur
                        # Erstansprache oder Antwort auf eine eigene Rückfrage,
                        # nie Follow-up, nie Barge-in). Was der Parser nicht
                        # eindeutig liest, geht unverändert weiter und landet
                        # beim Brain, der ein Timer-Werkzeug hat.
                        bargein_abgebrochen_audio = None
                        turn_epoch = time.time()
                        _save_last_recording(recorded_chunks)
                        _flush_endpoint(text, ausgang="timer")
                        erg = kuechentimer.ausfuehren(timer_befehl)
                        print(f"[{now:.1f}s] ⏰ Timer: {timer_befehl} → {erg.text}")
                        _log_outcome("timer", aktion=timer_befehl.aktion, transcript=text)
                        timer_log = {
                            "transcript": text,
                            "wakeword": current_wakeword.bundle,
                            "aktion": timer_befehl.aktion,
                            "name": timer_befehl.name,
                            "dauer_s": timer_befehl.dauer_s,
                            "klingeln": timer_befehl.klingeln,
                            "ok": erg.ok,
                            "rueckfrage": erg.rueckfrage,
                            "gesprochen": erg.text,
                        }
                        _sprecher_nachtragen(
                            turn_spk_q, turn_mood_q, current_wakeword.bundle, turn_epoch,
                            lambda v, timer_log=timer_log: _log_timer_turn(
                                {**timer_log, "speaker": v.name, "speaker_status": v.status}))
                        unklar_round = 0
                        speaker.speak(erg.text)
                        if erg.rueckfrage and timer_befehl.name is None:
                            pending_timer = timer_befehl
                            audio_source.flush()
                            wakeword.reset()
                            if os.path.exists(FOLLOWUP_BEEP_PATH):
                                audio_sink.play_wav(FOLLOWUP_BEEP_PATH)
                            audio_source.flush()
                            leds.set_phase(LED_FOLLOWUP)
                            state = STATE_FOLLOWUP
                            state_start = time.time()
                            recorded_chunks = []
                            pre_roll_chunks = 0
                            silence_counter = 0
                            max_internal_pause = 0
                            speech_detected = False
                            followup_rms_sum = 0.0
                            followup_rms_count = 0
                            followup_vad_speech = 0
                        else:
                            leds.set_phase(LED_IDLE)
                            followup_round = 0
                            pending_reply_text[0] = None
                            state = STATE_PAUSE
                            state_start = time.time()
                    elif text:
                        bargein_abgebrochen_audio = None
                        # --- Aktuator-Vorlauf: Schaltkommando? Dann Brain überspringen. ---
                        # Nur bei direkter Erstansprache per Wakewort oder als
                        # Antwort auf die eigene Rückfrage des Aktuators
                        # (unklar_round, followup_round bleibt dabei 0).
                        # Eine Follow-up-Runde nach einer Brain-Antwort ist
                        # Dialog mit dem Brain: am 2026-09-23 12:27 wurde dort
                        # "…den gesamten Kalender bitte komplett sperren"
                        # (STT: "Callsender") als rollostop/starten
                        # ausgeführt. Ein Barge-in ist zum Abbrechen da, nicht
                        # zum Schalten (Jochen, 2026-09-23).
                        intent = None
                        verdict, unklar_grund = VERDICT_KEIN_KOMMANDO, None
                        unklar_an_brain = None   # Hinweis-Block, wenn die Rückfrage-Antwort zum Brain geht
                        unklar_brain_log = None  # ihre actuator_turns-Zeile, mit Sprecher nachgetragen
                        gewohnheit = None        # passende Gewohnheit, wenn ein Satz ohne Ziel zum Brain geht
                        aktuator_gesperrt = followup_round > 0 or bool(war_bargein)
                        # Erst-Turn: diese Aufnahme beginnt mit dem Wakewort im
                        # Pre-Roll (auch ein Barge-in). Nach "Ja?", in Follow-ups
                        # und nach einer Rückfrage fehlt es zu Recht. Hier
                        # festgehalten, weil die Zähler unten zurückgesetzt werden.
                        erst_turn = followup_round == 0 and not unklar_round and not nur_wakewort_runde
                        # Klassifikation: entscheidet Gemma (Torfrage + classify)
                        # oder Laya (mit Gemma als Rueckfall), siehe
                        # actuator.klassifikator und services/aktuator_schatten.py.
                        # Gemmas Torfrage landet weiter in actuator_tor.log.
                        tor_urteil = None
                        akt_wer, akt_ms = "gemma", 0.0
                        # Doppelbefehl („…ein und mach … zu“): jeder Teil
                        # einzeln, geschaltet nur, wenn alle ausfuehrbar sind,
                        # sonst geht der ganze Satz an den Brain — nie als ein
                        # Satz an den Klassifikator, der mischte Ziel und
                        # Aktion der Haelften (services/aktuator_und.py).
                        zerlegung = None
                        if actuator is not None and actuator.ready and not aktuator_gesperrt:
                            zerlegung = aktuator_und.entscheiden(actuator, text)
                            if zerlegung is not None:
                                _log_und(text, zerlegung)
                                akt_ms = zerlegung.ms
                                if zerlegung.ausfuehrbar:
                                    verdict = VERDICT_AUSFUEHRBAR
                        if (actuator is not None and actuator.ready and not aktuator_gesperrt
                                and zerlegung is None):
                            entscheidung = aktuator_schatten.entscheiden(actuator, text)
                            intent, verdict, unklar_grund = (entscheidung.intent, entscheidung.verdict,
                                                             entscheidung.grund)
                            tor_urteil = entscheidung.tor_urteil
                            akt_wer, akt_ms = entscheidung.wer, entscheidung.ms
                            if tor_urteil is not None:
                                _log_tor({
                                    "transcript": text,
                                    "wakeword": current_wakeword.bundle,
                                    "tor": {True: "ja", False: "nein"}.get(tor_urteil.ja, "ausfall"),
                                    "p_ja": None if tor_urteil.p_ja is None else round(tor_urteil.p_ja, 4),
                                    "tor_ms": round(tor_urteil.ms),
                                    "fehler": tor_urteil.fehler,
                                    "intent": intent if tor_urteil.ja else None,
                                    "verdict": verdict if tor_urteil.ja else None,
                                    "classify_ms": round(actuator.last_latency_ms) if tor_urteil.ja else None,
                                })
                            # Die andere Kette urteilt mit, NACH der echten
                            # Entscheidung und im eigenen Thread — schaltet nie.
                            aktuator_schatten.schatten_starten(actuator, text, current_wakeword.bundle,
                                                               entscheidung)
                        if zerlegung is not None and zerlegung.ausfuehrbar:
                            # Alle Teile ausfuehrbar: nacheinander schalten, die
                            # Antworten der Gegenstelle zu einer Ansage. Jeder
                            # Teil bekommt seine Zeile in actuator_turns.log (mit
                            # dem Teil als transcript, der ganze Satz in "satz").
                            # Will die Gegenstelle bei einem Teil eine
                            # Bestaetigung, kommt die Rueckfrage am Ende, wie
                            # beim einzelnen Befehl; ein zweiter solcher Teil
                            # wird nicht geschaltet, sondern zurueckgewiesen.
                            turn_epoch = time.time()
                            _save_last_recording(recorded_chunks)
                            _flush_endpoint(text, ausgang="aktuator")
                            n_teile = len(zerlegung.teile)
                            teil_logs, gesagt = [], []
                            handshake, rueckfrage = None, None
                            for nr, (teil, e) in enumerate(
                                    zip(zerlegung.teile, zerlegung.entscheidungen), 1):
                                request_id = str(uuid.uuid4())
                                resp = actuator.execute(e.intent, request_id)
                                status = (resp or {}).get("status", "keine_antwort")
                                print(
                                    f"[{now:.1f}s] 🔌 Aktuator {nr}/{n_teile}: "
                                    f"{e.intent.get('ziel')}/{e.intent.get('aktion')} "
                                    f"({e.wer} {e.ms:.0f} ms) → {status}"
                                )
                                teil_logs.append({
                                    "phase": "intent",
                                    "request_id": request_id,
                                    "transcript": teil,
                                    "satz": text,
                                    "teil": f"{nr}/{n_teile}",
                                    "wakeword": current_wakeword.bundle,
                                    "intent": e.intent,
                                    "klassifikator": e.wer,
                                    "latency_ms": round(e.ms),
                                    "status": status,
                                    "ausgefuehrt": (resp or {}).get("ausgefuehrt"),
                                    "grund": (resp or {}).get("grund"),
                                    "gesprochen": (resp or {}).get("gesprochen"),
                                    "vorher": (resp or {}).get("vorher"),
                                    "unklar_round": unklar_round,
                                })
                                if resp is None:
                                    gesagt.append(f"Bei „{teil}“ antwortet die Haussteuerung nicht.")
                                elif status == "zurueckgestellt" and handshake is None:
                                    handshake = {"intent": e.intent, "request_id": request_id,
                                                 "transcript": teil, "speaker": None,
                                                 "speaker_status": "ausstehend"}
                                    rueckfrage = resp.get("gesprochen") or "Bist du sicher?"
                                elif status == "zurueckgestellt":
                                    gesagt.append(f"„{teil}“ sag bitte noch einmal einzeln.")
                                else:
                                    gesagt.append(resp.get("gesprochen") or "")
                            _log_outcome(
                                "aktuator",
                                status=",".join(z["status"] for z in teil_logs),
                                ziel=",".join(str(z["intent"].get("ziel")) for z in teil_logs),
                                aktion=",".join(str(z["intent"].get("aktion")) for z in teil_logs),
                                transcript=text,
                            )

                            def _und_nachtrag(v, teil_logs=teil_logs, handshake=handshake):
                                for z in teil_logs:
                                    _log_actuator_turn({**z, "speaker": v.name,
                                                        "speaker_status": v.status})
                                    if overseer is not None:
                                        overseer.check_turn({
                                            "ts": datetime.now().isoformat(timespec="seconds"),
                                            "request_id": z["request_id"],
                                            "transcript": z["transcript"],
                                            "speaker": v.name,
                                            "speaker_status": v.status,
                                            "intent": z["intent"],
                                            "status": z["status"],
                                            "ausgefuehrt": z["ausgefuehrt"],
                                            "gesprochen": z["gesprochen"],
                                            "unklar_round": z["unklar_round"],
                                        })
                                if handshake is not None:
                                    handshake["speaker"] = v.name
                                    handshake["speaker_status"] = v.status
                            _sprecher_nachtragen(turn_spk_q, turn_mood_q, current_wakeword.bundle,
                                                 turn_epoch, _und_nachtrag)
                            ansage = " ".join(t for t in gesagt if t)
                            if ansage:
                                speaker.speak(ansage)
                            if handshake is not None:
                                speaker.speak(rueckfrage)
                                pending_confirm = handshake
                                audio_source.flush()
                                wakeword.reset()
                                if os.path.exists(FOLLOWUP_BEEP_PATH):
                                    audio_sink.play_wav(FOLLOWUP_BEEP_PATH)
                                audio_source.flush()
                                leds.set_phase(LED_FOLLOWUP)
                                state = STATE_FOLLOWUP
                                state_start = time.time()
                                recorded_chunks = []
                                pre_roll_chunks = 0
                                silence_counter = 0
                                max_internal_pause = 0
                                speech_detected = False
                                followup_rms_sum = 0.0
                                followup_rms_count = 0
                                followup_vad_speech = 0
                            else:
                                leds.set_phase(LED_IDLE if all(z["status"] != "keine_antwort"
                                                               for z in teil_logs) else LED_ERROR)
                                followup_round = 0
                                pending_reply_text[0] = None
                                state = STATE_PAUSE
                                state_start = time.time()
                        elif verdict == VERDICT_AUSFUEHRBAR:
                            # Erst schalten und ansagen, den Sprecher danach im
                            # Hintergrund ermitteln und protokollieren — er wird
                            # nur MITGESCHRIEBEN (Node-RED liefert den fertigen
                            # Satz, eine Sprecher-Stimme braucht es nicht).
                            # Begruendung und Messung: _sprecher_nachtragen().
                            turn_epoch = time.time()
                            _save_last_recording(recorded_chunks)
                            _flush_endpoint(text, ausgang="aktuator")
                            request_id = str(uuid.uuid4())
                            resp = actuator.execute(intent, request_id)
                            ziel = intent.get("ziel")
                            aktion = intent.get("aktion")
                            akt_log = {
                                "phase": "intent",
                                "request_id": request_id,
                                "transcript": text,
                                "wakeword": current_wakeword.bundle,
                                "intent": intent,
                                "klassifikator": akt_wer,
                                "latency_ms": round(akt_ms),
                                "tor_p_ja": None if tor_urteil is None or tor_urteil.p_ja is None else round(tor_urteil.p_ja, 4),
                                "tor_ms": None if tor_urteil is None else round(tor_urteil.ms),
                                "status": (resp or {}).get("status", "keine_antwort"),
                                "ausgefuehrt": (resp or {}).get("ausgefuehrt"),
                                "grund": (resp or {}).get("grund"),
                                "gesprochen": (resp or {}).get("gesprochen"),
                                # Zustand vor dem Schalten, wenn die Gegenstelle ihn
                                # mitliefert (ACTUATOR_INTERFACE.md, "vorher"/"bereits").
                                "vorher": (resp or {}).get("vorher"),
                                "unklar_round": unklar_round,
                            }
                            # Ein ausgefuehrtes Schaltkommando ist der stärkste
                            # freie Beleg, dass der Trigger ein echter Ruf war —
                            # ein Fehltrigger erzeugt so gut wie nie ein gültiges
                            # Intent, das die Haussteuerung auch ausführt.
                            _log_outcome(
                                "aktuator",
                                status=(resp or {}).get("status", "keine_antwort"),
                                ziel=ziel, aktion=aktion, transcript=text,
                            )
                            # Handshake: die Rückfrage-Spur braucht den Sprecher
                            # später; der Nachtrag füllt ihn in dasselbe Dict.
                            handshake = None
                            if resp is not None and resp.get("status") == "zurueckgestellt":
                                handshake = {
                                    "intent": intent,
                                    "request_id": request_id,
                                    "transcript": text,
                                    "speaker": None,
                                    "speaker_status": "ausstehend",
                                }

                            unklar_runde = unklar_round  # Wert dieses Turns, nicht des Nachtrag-Zeitpunkts
                            def _aktuator_nachtrag(v, akt_log=akt_log, handshake=handshake,
                                                   unklar_runde=unklar_runde,
                                                   request_id=request_id, text=text,
                                                   intent=intent, resp=resp):
                                _log_actuator_turn({**akt_log, "speaker": v.name,
                                                    "speaker_status": v.status})
                                if handshake is not None:
                                    handshake["speaker"] = v.name
                                    handshake["speaker_status"] = v.status
                                if overseer is not None:
                                    overseer.check_turn({
                                        "ts": datetime.now().isoformat(timespec="seconds"),
                                        "request_id": request_id,
                                        "transcript": text,
                                        "speaker": v.name,
                                        "speaker_status": v.status,
                                        "intent": intent,
                                        "status": (resp or {}).get("status", "keine_antwort"),
                                        "ausgefuehrt": (resp or {}).get("ausgefuehrt"),
                                        "gesprochen": (resp or {}).get("gesprochen"),
                                        "unklar_round": unklar_runde,
                                    })
                            _sprecher_nachtragen(turn_spk_q, turn_mood_q, current_wakeword.bundle,
                                                 turn_epoch, _aktuator_nachtrag)
                            if resp is None:
                                print(
                                    f"[{now:.1f}s] 🔌 Aktuator: {ziel}/{aktion} "
                                    f"({akt_wer} {akt_ms:.0f} ms) → keine Antwort"
                                )
                                speaker.speak("Die Haussteuerung antwortet nicht.")
                                leds.set_phase(LED_ERROR)
                                followup_round = 0
                                pending_reply_text[0] = None
                                state = STATE_PAUSE
                                state_start = time.time()
                            else:
                                status = resp.get("status")
                                tor_info = (f" + Tor {tor_urteil.ms:.0f} ms"
                                            if tor_urteil is not None else "")
                                print(
                                    f"[{now:.1f}s] 🔌 Aktuator: {ziel}/{aktion} "
                                    f"({akt_wer} {akt_ms:.0f} ms{tor_info}) → {status}"
                                )
                                if status == "zurueckgestellt":
                                    # Handshake: Rückfrage sprechen, direkt in
                                    # FOLLOWUP wechseln (nicht über PAUSE).
                                    speaker.speak(resp.get("gesprochen") or "Bist du sicher?")
                                    pending_confirm = handshake
                                    audio_source.flush()
                                    wakeword.reset()
                                    if os.path.exists(FOLLOWUP_BEEP_PATH):
                                        audio_sink.play_wav(FOLLOWUP_BEEP_PATH)
                                    audio_source.flush()
                                    leds.set_phase(LED_FOLLOWUP)
                                    state = STATE_FOLLOWUP
                                    state_start = time.time()
                                    recorded_chunks = []
                                    pre_roll_chunks = 0
                                    silence_counter = 0
                                    max_internal_pause = 0
                                    speech_detected = False
                                    followup_rms_sum = 0.0
                                    followup_rms_count = 0
                                    followup_vad_speech = 0
                                else:
                                    # ausgefuehrt | abgelehnt | unbekanntes_ziel:
                                    # Node-RED liefert 'gesprochen' fertig formuliert.
                                    speaker.speak(resp.get("gesprochen") or "")
                                    leds.set_phase(LED_IDLE)
                                    followup_round = 0
                                    pending_reply_text[0] = None
                                    state = STATE_PAUSE
                                    state_start = time.time()
                        elif verdict == VERDICT_UNKLAR:
                            # Schaltbefehl erkannt, aber nicht sicher ausführbar.
                            # Nicht ausführen — nachfragen, und ist auch die
                            # Antwort unklar, entscheidet der Brain.
                            # Begründung: actuator.verdict(). Sprecher wie
                            # beim Schalten erst danach, im Hintergrund — die
                            # Rückfrage soll nicht warten.
                            # Rollo-Befehl ohne Ziel, aber mit Gewohnheit:
                            # keine Rückfrage, der Brain schaltet die gewohnte
                            # Gruppe und sagt sie an (services/gewohnheiten.py,
                            # Jochen 2026-10-31). Nur im Erst-Turn.
                            if profile.gewohnheiten.enabled and erst_turn and not unklar_round:
                                gewohnheit, gw_grund = gewohnheiten.finden(
                                    profile.gewohnheiten, text, intent)
                                if gw_grund != "kein Gerätewort":
                                    print(f"[{now:.1f}s] 📅 Gewohnheit: "
                                          + (f"{gewohnheit.gruppe} ({gewohnheit.treffer}/"
                                             f"{gewohnheit.tage} Tage)" if gewohnheit else
                                             f"keine — {gw_grund}"))
                            # Am Handy keine Rückfrage, gleich der Brain: dort
                            # ist oft die Musik auf dem Handy gemeint („mach
                            # etwas lauter“), die der Schaltweg nicht kennt
                            # (Jochen 2026-11-15).
                            zum_brain = (unklar_round >= MAX_UNKLAR_ROUNDS or gewohnheit is not None
                                         or _satelliten_turn())
                            turn_epoch = time.time()
                            if not zum_brain:   # der Brain-Weg macht beides selbst
                                _save_last_recording(recorded_chunks)
                                _flush_endpoint(text, ausgang="unklar")
                            print(
                                f"[{now:.1f}s] 🔌 Aktuator: unklar "
                                f"({akt_wer} {akt_ms:.0f} ms) — {unklar_grund} "
                                + ("→ Brain" if zum_brain else "→ Rückfrage")
                            )
                            unklar_log = {
                                "phase": "abgewiesen",
                                "request_id": str(uuid.uuid4()),
                                "transcript": text,
                                "wakeword": current_wakeword.bundle,
                                "intent": intent,
                                "klassifikator": akt_wer,
                                "latency_ms": round(akt_ms),
                                "tor_p_ja": None if tor_urteil is None or tor_urteil.p_ja is None else round(tor_urteil.p_ja, 4),
                                "tor_ms": None if tor_urteil is None else round(tor_urteil.ms),
                                "status": "unklar",
                                "grund": unklar_grund,
                                "runde": unklar_round,
                            }
                            if gewohnheit is not None:
                                unklar_log["gewohnheit"] = gewohnheit.id
                            if zum_brain:
                                # Den Sprecher wartet der Brain-Weg ab (die Queue
                                # gibt ihn nur einmal her) — die Zeile kommt dort.
                                unklar_log["ausgang"] = "brain"
                                unklar_brain_log = unklar_log
                            else:
                                _sprecher_nachtragen(
                                    turn_spk_q, turn_mood_q, current_wakeword.bundle, turn_epoch,
                                    lambda v, unklar_log=unklar_log: _log_actuator_turn(
                                        {**unklar_log, "speaker": v.name, "speaker_status": v.status}))
                                _log_outcome("unklar", transcript=text, grund=unklar_grund)
                            if not zum_brain:
                                # Eine Rückfrage, dann der Brain. Zweimal nach
                                # demselben verhörten Wort zu fragen hilft
                                # nicht — die STT hört es wieder gleich falsch.
                                unklar_erst_text, unklar_erst_grund = text, unklar_grund
                                unklar_round += 1
                                speaker.speak(
                                    "Das habe ich nicht sicher verstanden. "
                                    "Sag noch einmal, was ich schalten soll."
                                )
                                audio_source.flush()
                                wakeword.reset()
                                if os.path.exists(FOLLOWUP_BEEP_PATH):
                                    audio_sink.play_wav(FOLLOWUP_BEEP_PATH)
                                audio_source.flush()
                                leds.set_phase(LED_FOLLOWUP)
                                state = STATE_FOLLOWUP
                                state_start = time.time()
                                recorded_chunks = []
                                pre_roll_chunks = 0
                                silence_counter = 0
                                max_internal_pause = 0
                                speech_detected = False
                                followup_rms_sum = 0.0
                                followup_rms_count = 0
                                followup_vad_speech = 0
                            elif gewohnheit is not None:
                                digest = actuator.digest or {}
                                namen = (digest.get(gewohnheit.gruppe) or {}).get("namen") or []
                                unklar_an_brain = profile.locale.gewohnheit_hinweis_fuer(
                                    gewohnheit, namen[0] if namen else gewohnheit.gruppe)
                            elif _satelliten_turn() and not unklar_erst_text:
                                unklar_an_brain = profile.locale.satellit_unklar_hinweis_fuer(
                                    unklar_grund)
                            else:
                                # Auch die Antwort auf die Rückfrage ist unklar:
                                # der Brain entscheidet, mit beiden Sätzen und
                                # dem Grund (Jochen 2026-10-10 — vorher endete
                                # es mit "wieder nicht verstanden", und der
                                # Nutzer begann mit dem Wakewort von vorn).
                                # Die Antwort ist bewusst gesprochen, kein
                                # Fehltrigger; Regel A schützt den SCHNELLEN
                                # Weg vor dem Raten, der Brain urteilt selbst.
                                unklar_an_brain = profile.locale.unklar_hinweis_fuer(
                                    unklar_erst_text, unklar_erst_grund)
                                unklar_round = 0
                                unklar_erst_text = ""
                        elif (unklar_round and verdict == VERDICT_KEIN_KOMMANDO
                                and not aktuator_gesperrt and unklar_erst_text):
                            # Die Antwort auf die Rückfrage ist für den
                            # Klassifikator gar kein Befehl (am 2026-10-10:
                            # "Die Küche nur mal los auf siebzig Prozent") —
                            # sie ging schon immer an den Brain, aber ohne den
                            # ersten Satz, der zeigt, was gemeint war.
                            unklar_an_brain = profile.locale.unklar_hinweis_fuer(
                                unklar_erst_text, unklar_erst_grund)
                            unklar_round = 0
                            unklar_erst_text = ""
                        if verdict != VERDICT_AUSFUEHRBAR and (
                                verdict != VERDICT_UNKLAR or unklar_an_brain):
                            if gewohnheit is not None:
                                print(f"[{now:.1f}s] 🔌 Aktuator: ohne Ziel, Gewohnheit {gewohnheit.id} → Brain (mit Hinweis)")
                            elif unklar_an_brain and _satelliten_turn() and verdict == VERDICT_UNKLAR:
                                print(f"[{now:.1f}s] 🔌 Aktuator: unklar am Handy → Brain (ohne Rückfrage)")
                            elif unklar_an_brain:
                                print(f"[{now:.1f}s] 🔌 Aktuator: Rückfrage-Antwort ohne sicheren Befehl → Brain (mit erstem Satz)")
                            elif actuator is not None and actuator.ready and aktuator_gesperrt:
                                print(
                                    f"[{now:.1f}s] 🔌 Aktuator übersprungen ("
                                    + ("Barge-in" if war_bargein else f"Follow-up-Runde {followup_round}")
                                    + ") → Brain"
                                )
                            elif zerlegung is not None:
                                print(
                                    f"[{now:.1f}s] 🔌 Aktuator: Doppelbefehl "
                                    f"{' + '.join(zerlegung.teile)!r} nicht sicher "
                                    f"({zerlegung.grund}, {akt_ms:.0f} ms) → Brain"
                                )
                            elif tor_urteil is not None and not tor_urteil.ja:
                                p = "?" if tor_urteil.p_ja is None else f"{tor_urteil.p_ja:.3f}"
                                grund = "nein" if tor_urteil.ja is False else f"Ausfall: {tor_urteil.fehler}"
                                print(
                                    f"[{now:.1f}s] 🔌 Aktuator-Tor: {grund} "
                                    f"(P(ja)={p}, {tor_urteil.ms:.0f} ms) → Brain"
                                )
                            elif actuator is not None and actuator.ready:
                                tor_info = (f", Tor ja {tor_urteil.ms:.0f} ms"
                                            if tor_urteil is not None else "")
                                print(
                                    f"[{now:.1f}s] 🔌 Aktuator: kein Kommando "
                                    f"({akt_wer} {akt_ms:.0f} ms{tor_info}) → Brain"
                                )
                            # --- Brain-Pfad wie bisher (unverändert) ---
                            _save_last_recording(recorded_chunks)
                            try:
                                spk_verdict = turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                            except queue.Empty:
                                print(f"[{now:.1f}s] ⚠️  Diarization timeout — Erkennung ausgefallen")
                                spk_verdict = SpeakerVerdict(None, STATUS_AUSGEFALLEN)
                            write_current_speaker(spk_verdict, current_wakeword.bundle)
                            if unklar_brain_log is not None:
                                _log_actuator_turn({**unklar_brain_log, "speaker": spk_verdict.name,
                                                    "speaker_status": spk_verdict.status})
                            spk = spk_verdict.name
                            try:
                                mood = turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                            except queue.Empty:
                                print(f"[{now:.1f}s] ⚠️  Mood timeout — Stimmung unbekannt")
                                mood = None
                            spk_label = spk_verdict.label
                            if isinstance(mood, dict):
                                mood_label = f"a{mood.get('arousal', 0):.2f} v{mood.get('valence', 0):.2f} d{mood.get('dominance', 0):.2f}"
                            else:
                                mood_label = ""
                            _flush_endpoint(text, speaker=spk_label, ausgang="brain")
                            print(f"[{now:.1f}s] 📤 Sending to OpenClaw [{spk_label}{' | ' + mood_label if mood_label else ''}]: '{text}'")
                            # Fehltrigger-Hinweis (voice_assistant/anrede.py): kein
                            # Filter, nur ein Beleg für den Brain, der am Inhalt
                            # entscheidet, ob er gemeint ist.
                            hinweis = unklar_an_brain
                            if (hinweis is None and profile.anrede_hinweis and erst_turn
                                    and spk_verdict.status != STATUS_BEKANNT
                                    and not _satelliten_turn()
                                    and not anrede_im_text(text, current_wakeword.bundle)):
                                hinweis = profile.locale.anrede_hinweis
                                print(f"[{now:.1f}s] 🗯️  Wakewort fehlt im Transkript, Sprecher "
                                      f"{spk_label} → Hinweis an den Brain")
                            geraet = (hinweis_fuer(audio_source.aktiv, profile.satelliten,
                                                   profile.locale)
                                      if _satelliten_turn() else "")
                            anrede_gegeben = bool(hinweis) and unklar_an_brain is None
                            if geraet:
                                hinweis = f"{hinweis}\n\n{geraet}" if hinweis else geraet
                            # Küchentimer-Hinweis (locale.timer_hinweis): nur
                            # Sprache, auch Follow-up und Handy; im Chat nicht.
                            timer_hw = (kuechentimer is not None
                                        and bool(profile.locale.timer_hinweis)
                                        and timer_parser.timer_hinweis(text))
                            if timer_hw:
                                hinweis = (f"{hinweis}\n\n{profile.locale.timer_hinweis}"
                                           if hinweis else profile.locale.timer_hinweis)
                                print(f"[{now:.1f}s] ⏲️  Klingt nach Timer → Küchentimer-Hinweis an den Brain")
                            _log_outcome("brain", transcript=text,
                                         **({"gewohnheit": gewohnheit.id} if gewohnheit is not None
                                            else {"unklar_an_brain": True} if unklar_an_brain
                                            else {"anrede_hinweis": True} if anrede_gegeben else {}),
                                         **({"timer_hinweis": True} if timer_hw else {}))
                            # Sprecher-Stimme sofort setzen (async Laden im Hintergrund).
                            # last_speaker nur bei positiver ID überschreiben — ein
                            # nicht zuordenbarer Kurz-Follow-up (spk=None) soll den
                            # zuletzt erkannten Sprecher (= Besitzer einer manuell
                            # gesetzten Stimme) nicht verlieren.
                            if spk:
                                voice_state.set_last_speaker(spk)
                            voice_controller.apply_speaker_default(spk)
                            leds.set_phase(LED_CONFIRMATION)
                            workers.start_confirmation(text, turn=turn_nr)
                            reply_done_event.clear()
                            pending_reply_text[0] = None
                            thinking.start()
                            workers.start_openclaw_turn(
                                text, speaker=spk_verdict, mood=mood,
                                session=current_wakeword.session, turn=turn_nr,
                                hinweis=hinweis,
                            )
                            state = STATE_WAITING
                            state_start = now
                            print(
                                f"[{now:.1f}s] ⏳ Waiting for reply (max {OPENCLAW_OVERALL_TIMEOUT}s)..."
                            )
                    else:
                        print(f"[{now:.1f}s] ⚠️  Empty transcription")
                        _log_outcome("leer")
                        _flush_endpoint(ausgang="leer")
                        try:
                            turn_spk_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        try:
                            turn_mood_q.get(timeout=DIARIZATION_JOIN_TIMEOUT)
                        except queue.Empty:
                            pass
                        leds.set_phase(LED_IDLE)
                        followup_round = 0
                        state = STATE_LISTENING
                except queue.Empty:
                    if now - state_start > 60.0:
                        print("⚠️  STT timeout!")
                        leds.set_phase(LED_ERROR)
                        # Turn abgebrochen: verwaiste Worker schreiben in diese
                        # (nun dereferenzierten) Queues — nichts sickert durch.
                        turn_stt_q = turn_spk_q = turn_mood_q = None
                        pending_confirm = None
                        pending_timer = None
                        followup_round = 0
                        state = STATE_LISTENING

            # --- WAITING (for OpenClaw reply + TTS) ---
            elif state == STATE_WAITING:
                # Barge-in: in genau diesem Fenster ist der Assistent selbst
                # dran (Bestaetigung, Denk-Phrasen, Vorlesen) — und bis hierher
                # wurde das Mikrofon dabei gelesen und weggeworfen. Jetzt laeuft
                # dieselbe Wakeword-Erkennung darueber wie im Leerlauf.
                # Waehrend der EIGENEN Ansage nur lauschen, wenn das Profil es
                # ausdruecklich erlaubt: das Wakeword-Modell erkennt Gastons
                # eigene Stimme (gemessen, siehe BargeInConfig.while_speaking),
                # und ein Selbst-Abbruch wuerde jede Antwort zerhacken.
                # tts_lock ist dabei die verlaessliche Auskunft "es spricht
                # gerade jemand von uns" — er wird von JEDER Ausgabe gehalten
                # (Bestaetigung, Denk-Phrase, Antwortsatz, Ansage von aussen).
                barge_res = None
                if bargein is not None:
                    spricht_selbst = tts_lock.locked() and not _barge_cfg.while_speaking
                    if spricht_selbst:
                        if not barge_muted:
                            # Eigene Ansage beginnt: Zaehler und Ring leeren.
                            # Sonst wuerde ein halber Streak von vorher nach der
                            # Ansage fertig gezaehlt, und die eigene Stimme
                            # landete im Pre-Roll eines spaeteren Abbruchs.
                            barge_muted = True
                            bargein.reset()
                    else:
                        if barge_muted:
                            # Eigene Ansage ist GERADE zu Ende. Hier reicht es
                            # nicht, einfach weiterzuhoeren: openwakeword
                            # entscheidet aus einem Fenster von rund 1,4 s, und
                            # die gepufferten Chunks der Quelle liegen auch noch
                            # da — die ersten Predictions wuerden also ueber
                            # Gastons eigene Stimme laufen. Und die erkennt das
                            # Modell zuverlaessig: gemessen 5 Selbst-Trigger auf
                            # 40 TTS-Renderings (tools/bargein_echo_test.py,
                            # 2026-09-20), einer davon auf eine Denk-Phrase ohne
                            # Wakewort darin. Also Quelle leeren und den
                            # Modell-Kontext verwerfen.
                            barge_muted = False
                            audio_source.flush()
                            bargein.reset()
                        barge_res = bargein.feed(audio_16, speaking=tts_lock.locked())
                        if rewind is not None and bargein.last_score is not None:
                            rewind.score(bargein.last_score, "bargein")

                    if isinstance(barge_res, BargeInMiss):
                        # Nicht durchgekommener Abbruch — der Fall, den man
                        # messen muss. Clip + Zeile, aber kein Eingriff.
                        nm_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                        _save_trigger_audio(
                            list(bargein.ring), barge_res.bundle, "bargein_nearmiss", nm_id
                        )
                        _log_wake_event({
                            "result": "bargein_nearmiss",
                            "bundle": barge_res.bundle,
                            "hits": barge_res.hits,
                            "peak": round(barge_res.peak, 3),
                            "min_hits": barge_res.min_hits,
                            "threshold": barge_res.threshold,
                            "failed_on": barge_res.failed_on,
                            "rms": round(barge_res.rms),
                            "scores": barge_res.scores,
                            "audio": f"{nm_id}_{barge_res.bundle}_bargein_nearmiss.wav",
                        })
                        print(f"[{now:.1f}s] ⚡ Barge-in Near-Miss [{barge_res.bundle}] "
                              f"({barge_res.hits} Frames, Peak {barge_res.peak:.2f}, "
                              f"{barge_res.failed_on})")
                    elif isinstance(barge_res, BargeInHit):
                        # Ab hier wird der laufende Turn abgebrochen: Wiedergabe
                        # aus, Denk-Phrasen aus, SSE-Verbindung zu OpenClaw zu
                        # (das bricht den Agent-Run serverseitig ab). Ob es ein
                        # ABBRUCH oder ein neuer Auftrag war, entscheidet erst
                        # das Transkript in STATE_PROCESSING — der laufende Turn
                        # ist in beiden Faellen hinfaellig.
                        print(f"[{now:.1f}s] 🛑 Barge-in [{barge_res.bundle}] "
                              f"(Peak {barge_res.peak:.2f}, {barge_res.hits} Frames, "
                              f"Pegel {barge_res.rms:.0f}) — Turn wird abgebrochen")
                        thinking.stop()
                        _sink_stop(audio_sink)
                        abgebrochen = turn_control.cancel("barge_in")
                        _sink_resume(audio_sink)
                        # Signal SOFORT, nicht erst wenn die STT den Abbruch
                        # bestaetigt: bis dahin vergehen Sekunden, und bis zum
                        # 2026-09-20 war der Abbruch in dieser Zeit an nichts zu
                        # erkennen — ausser daran, dass die Stimme aufhoerte.
                        # Die rote Haelfte steht, solange der Beep laeuft
                        # (~0,2 s Datei, mit Uebertragung knapp unter 1 s), und
                        # geht dann in das Aufnahme-Gruen ueber. Bewusst ohne
                        # eigene LED-Phase: alle zwoelf sind belegt, eine
                        # dreizehnte braeuchte einen Flash des ESP.
                        if _barge_cfg.beep and os.path.exists(ABORT_BEEP_PATH):
                            leds.set_phase(LED_ERROR)
                            audio_sink.play_wav(ABORT_BEEP_PATH)
                        trigger_audio_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                        trigger_audio_bundle = barge_res.bundle
                        _save_trigger_audio(
                            list(bargein.ring), trigger_audio_bundle, "bargein", trigger_audio_id
                        )
                        # Clip des ABGEBROCHENEN Turns festhalten, bevor
                        # turn_wake_audio auf den Abbruch-Clip umspringt.
                        bargein_abgebrochen_audio = turn_wake_audio
                        turn_audio = f"{trigger_audio_id}_{trigger_audio_bundle}_bargein.wav"
                        turn_wake_audio = turn_audio
                        _log_wake_event({
                            "result": "bargein",
                            "bundle": trigger_audio_bundle,
                            "hits": barge_res.hits,
                            "peak": round(barge_res.peak, 3),
                            "min_hits": barge_res.min_hits,
                            "threshold": barge_res.threshold,
                            "rms": round(barge_res.rms),
                            "scores": barge_res.scores,
                            "cancelled_turn": turn_nr if abgebrochen else None,
                            "audio": turn_audio,
                        })
                        # Aufnahme wie nach einem normalen Trigger, inkl.
                        # Pre-Roll: das "Stopp" wurde VOR "Gaston" gesprochen
                        # und steckt genau dort (siehe _PRE_ROLL_SEC).
                        pre_roll = _pre_roll(bargein.ring, _PRE_ROLL_SEC)
                        bargein.reset()
                        reply_done_event.clear()
                        pending_reply_text[0] = None
                        pending_confirm = None
                        pending_timer = None
                        leds.set_phase(LED_RECORDING)
                        state = STATE_RECORDING
                        state_start = time.time()
                        recorded_chunks = list(pre_roll)
                        pre_roll_chunks = len(pre_roll)
                        silence_counter = 0
                        max_internal_pause = 0
                        speech_detected = False
                        # Kommando-Endpointing SOFORT, nicht Dialog. Ein
                        # Barge-in ist eine Unterbrechung, die in einem Atemzug
                        # gesagt wird ("Stopp Gaston" oder ein kurzer neuer
                        # Auftrag) — niemand haelt hier eine Denkpause. Die
                        # Dialog-Parameter (2 s Nachlauf, 30 s Deckel) haben am
                        # 2026-09-20 genau den beobachteten Schaden angerichtet:
                        # die Abbruch-Aufnahme lief 18,2 s, der Ring blieb die
                        # ganze Zeit gruen, und sie sammelte die Frage einer
                        # ZWEITEN Person ein ("hat das jetzt funktioniert?"),
                        # die dann als neuer Auftrag beantwortet wurde.
                        # Anders als beim durchgesprochenen Kommando gibt es
                        # hier keine _COMMAND_MIN_SPEECH_SEC-Sperre: die ist
                        # gegen den Ausklang des Wakeworts gerichtet, und dass
                        # hier gerade gesprochen wurde, ist nicht geraten,
                        # sondern der Anlass. Steht im endpoint.log als
                        # mode=kommando mit followup_round=0 — damit ist ein
                        # spaeteres Nachjustieren messbar.
                        turn_mode = "kommando"
                        turn_silence_limit = _command_silence_limit
                        turn_max_sec = profile.command_max_seconds
                        turn_ein_satz = True
                        turn_speech_chunks = 0
                        turn_loud_chunks = 0
                        turn_laut_zuletzt = 0
                        turn_deckel_verlaengert = False
                        turn_wake_rms = 0.0
                        nur_wakewort_runde = False
                        turn_rms = []
                        turn_frames_speech = 0
                        turn_frames_total = 0
                        followup_round = 0
                        unklar_round = 0
                        bargein_round = 1
                        ack_pending = True
                        ack_gespielt = False
                        turn_wake_nach = None
                        ack_deadline = now + _ACK_DELAY_SEC
                        ack_path = ""
                        ack_suppress = True
                        continue

                if now - state_start > OPENCLAW_OVERALL_TIMEOUT:
                    print(f"[{now:.1f}s] ⚠️  Overall timeout exceeded")
                    thinking.stop()
                    leds.set_phase(LED_ERROR)
                    state = STATE_LISTENING
                elif reply_done_event.is_set():
                    reply_done_event.clear()
                    if bargein is not None:
                        # Messpunkt: hoert das Fenster waehrend der eigenen
                        # Ansage ueberhaupt etwas? Siehe BargeInDetector.feed.
                        print(f"[{now:.1f}s] 🎧 Barge-in-Fenster: Score max "
                              f"{bargein.max_score_speaking:.2f} bei eigener Ansage "
                              f"({bargein.frames_speaking} Frames), "
                              f"{bargein.max_score_quiet:.2f} sonst "
                              f"({bargein.frames_quiet} Frames)")
                    state = STATE_PAUSE
                    state_start = now

            # --- PAUSE ---
            elif state == STATE_PAUSE:
                if now - state_start > 1.0:
                    audio_source.flush()
                    wakeword.reset()
                    print(f"[{now:.1f}s] ⏸  PAUSE done, followup_round={followup_round}/{MAX_FOLLOWUP_ROUNDS}")
                    if (pending_reply_text[0] is not None and musik_ducker is not None
                            and musik_ducker.musik_gestartet()):
                        # Der Turn hat Musik gestartet: kein Follow-up-Fenster
                        # in die Musik hinein (Jochen 2026-10-15). Wer noch
                        # etwas will, ruft das Wakewort, das daempft sofort.
                        print(f"[{now:.1f}s] 🎵 Musik in diesem Turn gestartet — kein Follow-up")
                        pending_reply_text[0] = None
                    if pending_reply_text[0] is not None and ansage_wartet():
                        # Der Brain hat waehrend des Turns per voice_speak_text
                        # etwas angesagt, das noch nicht gesprochen ist ("das
                        # Ergebnis sage ich dir gleich"). Erst die Ansage, kein
                        # Mikro-Fenster davor: 2026-10-21 21:39 hoerte so ein
                        # Follow-up nur Rauschen, Qwen machte daraus "Ich bin
                        # ein kleiner Junge.", und die Ansage kam danach.
                        print(f"[{now:.1f}s] 📢 Ansage steht aus — kein Follow-up")
                        pending_reply_text[0] = None
                    if (pending_reply_text[0] is not None and umgebung_pegel is not None
                            and not _um_cfg.followup_im_laerm and not _satelliten_turn()
                            and _umgebung.ist_laut(_vad_raum(), umgebung_pegel.ruhe(),
                                                   _um_cfg.laut_faktor)):
                        # Lauter Raum (Fablab 2026-11-27, Raum 960–4026 bei
                        # Ruhe 87): das Fenster nahm Gerede auf, der Brain
                        # bekam "Kein Anschluss unter diesen Nummern". Wer
                        # noch etwas will, ruft das Wakewort (Jochen).
                        print(f"[{now:.1f}s] 🔊 Raum laut ({_vad_raum():.0f}, Ruhe "
                              f"{umgebung_pegel.ruhe():.0f}) — kein Follow-up")
                        pending_reply_text[0] = None
                    if followup_round < MAX_FOLLOWUP_ROUNDS and pending_reply_text[0] is not None:
                        followup_round += 1
                        print(f"[{now:.1f}s] 🔄 Follow-up round {followup_round}/{MAX_FOLLOWUP_ROUNDS}")
                        if os.path.exists(FOLLOWUP_BEEP_PATH):
                            audio_sink.play_wav(FOLLOWUP_BEEP_PATH)
                        audio_source.flush()
                        leds.set_phase(LED_FOLLOWUP)
                        state = STATE_FOLLOWUP
                        state_start = time.time()
                        recorded_chunks = []
                        pre_roll_chunks = 0
                        silence_counter = 0
                        max_internal_pause = 0
                        speech_detected = False
                        # Follow-ups sind Dialog, kein Kommando: der Nutzer
                        # antwortet auf eine Rückfrage und darf überlegen.
                        # Explizit zurücksetzen — sonst schleppt ein
                        # vorangegangener Ein-Satz-Turn seinen straffen
                        # Nachlauf in die Folgerunde.
                        turn_mode = "dialog"
                        turn_silence_limit = _silence_limit
                        turn_max_sec = RECORDING_MAX_SEC
                        turn_ein_satz = False
                        turn_speech_chunks = 0
                        turn_loud_chunks = 0
                        turn_laut_zuletzt = 0
                        turn_deckel_verlaengert = False
                        turn_rms = []
                        turn_frames_speech = 0
                        turn_frames_total = 0
                        followup_rms_sum = 0.0
                        followup_rms_count = 0
                        followup_vad_speech = 0
                    else:
                        followup_round = 0
                        leds.set_phase(LED_IDLE)
                        state = STATE_LISTENING
                        print(f"[{now:.1f}s] 🎤 Ready – waiting for wakeword...")

            # --- FOLLOWUP (nach Antwort automatisch zuhören) ---
            elif state == STATE_FOLLOWUP:
                recorded_chunks.append(audio_16.copy())
                rms = float(np.sqrt(np.mean((audio_16.astype(np.float32) / 32768.0) ** 2)))
                followup_rms_sum += rms
                followup_rms_count += 1
                if _vad_turn != (state, state_start):
                    _vad_turn = (state, state_start)
                    sprach_vad.neuer_turn(_vad_raum(), aktiv=not _satelliten_turn())
                _is_speech, _rms_abs, _sf, _tf = sprach_vad.chunk(audio_16, turn_silence_limit)
                turn_rms.append(_rms_abs)
                turn_frames_speech += _sf
                turn_frames_total += _tf
                if _is_speech:
                    if speech_detected:
                        max_internal_pause = max(max_internal_pause, silence_counter)
                    else:
                        followup_sprache_ab = len(recorded_chunks) * _chunk_sec
                    speech_detected = True
                    silence_counter = 0
                    followup_vad_speech += 1
                elif speech_detected:
                    silence_counter += 1

                timeout = (now - state_start) > turn_max_sec
                stop = speech_detected and silence_counter >= turn_silence_limit
                if (stop and not timeout
                        and _followup_nur_blip(followup_vad_speech, followup_rms_count)):
                    # Die "Sprache" war nur der eigene Beep im Mikrofon
                    # (7 Chunks = 0,28 s, leise): das Fenster ging nach 2,2 s
                    # zu, bevor jemand antworten konnte (16 von 275
                    # Follow-ups, zuletzt 2026-10-15 09:49 bei einer
                    # Timer-Rueckfrage). Die Aufnahme waere am VAD-Gate unten
                    # ohnehin verworfen worden — also weiter zuhoeren, ohne
                    # den Blip, damit er den Sprachanteil nicht verduennt.
                    recorded_chunks = recorded_chunks[-int(0.4 / _chunk_sec):]  # Anlaut-Reserve
                    followup_rms_sum = 0.0
                    followup_rms_count = 0
                    followup_vad_speech = 0
                    speech_detected = False
                    silence_counter = 0
                    stop = False
                # Sagt nach dem Beep niemand etwas, wartete das Fenster bis zum
                # Deckel (30 s, Jochen 2026-10-15: "bleibt sehr lang aktiv").
                # Grenze grosszuegig: im endpoint.log lag der Einsatz (obere
                # Schranke) im Median bei 1,5 s, bei 9 von 200 ueber 10 s —
                # geschaetzt, weil Follow-up-Aufnahmen nicht archiviert werden.
                # Ab jetzt steht der Einsatz als sprache_ab_s im Log.
                still = (not speech_detected
                         and (now - state_start) > _FOLLOWUP_START_SEC)

                if stop or timeout or still:
                    avg_rms = followup_rms_sum / followup_rms_count if followup_rms_count else 0.0
                    vad_str = f"{followup_vad_speech}/{followup_rms_count}"
                    reason = "Stille" if stop else "keine Sprache" if still else "Timeout"
                    dur = len(recorded_chunks) * _chunk_sec
                    print(
                        f"[{now:.1f}s] ⏹  Follow-up beendet ({reason}), "
                        f"{dur:.1f}s, RMS={avg_rms:.4f}, VAD={vad_str}"
                    )
                    vad_ratio = (
                        followup_vad_speech / followup_rms_count
                        if followup_rms_count else 0.0
                    )
                    followup_spitze = _spitze(recorded_chunks)
                    endpoint_meta = {
                        "phase": "followup",
                        "reason": "silence" if stop else "no_speech" if still else "timeout",
                        "dur_s": round(dur, 2),
                        **({"sprache_ab_s": round(followup_sprache_ab, 2)} if speech_detected else {}),
                        "mode": turn_mode,
                        "silence_limit": turn_silence_limit,
                        "silence_seconds": round(turn_silence_limit * _chunk_sec, 2),
                        "max_seconds": turn_max_sec,
                        "max_internal_pause_s": round(max_internal_pause * _chunk_sec, 2),
                        "avg_rms": round(avg_rms, 4),
                        "vad_ratio": round(vad_ratio, 2),
                        "spitze": followup_spitze,
                        "followup_round": followup_round,
                        **({"nach_nur_wakewort": True} if nur_wakewort_runde and followup_round == 0 else {}),
                        **_signal_stats(turn_rms, turn_frames_speech, turn_frames_total),
                        **sprach_vad.als_log(_chunk_sec),
                        **_dsp_sprachenergie(state_start),
                    }
                    if profile.followup_archivieren and recorded_chunks:
                        # Follow-ups hatten kein Archiv: die meisten Deckel-
                        # Aufnahmen im Lärm (Fablab 2026-11-04) waren nicht
                        # nachrechenbar. Ohne Pre-Roll, daher nicht *_rec.wav.
                        _fu_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                        _fu_art = f"followup{followup_round}"
                        _save_trigger_audio(recorded_chunks, current_wakeword.bundle, _fu_art, _fu_id)
                        endpoint_meta["audio"] = f"{_fu_id}_{current_wakeword.bundle}_{_fu_art}.wav"
                    # VAD-Anteil-Gate: echte Äußerungen liegen bei >= 50 %
                    # Sprachanteil, Halluzinations-Aufnahmen (Hintergrund-
                    # geräusche) bei ~14 % — unter 20 % gar nicht erst zu STT
                    if (
                        speech_detected
                        and len(recorded_chunks) >= MIN_SPEECH_CHUNKS
                        and vad_ratio >= _FOLLOWUP_MIN_VAD
                    ):
                        leds.set_phase(LED_STT)
                        state = STATE_PROCESSING
                        followup_leise = (followup_spitze < _FOLLOWUP_LEISE_SPITZE
                                          and not _satelliten_turn())
                        turn_stt_q = queue.Queue()
                        turn_spk_q = queue.Queue()
                        turn_mood_q = queue.Queue()
                        workers.start_stt(recorded_chunks.copy(), turn_stt_q)
                        workers.start_diarization(recorded_chunks.copy(), turn_spk_q)
                        workers.start_mood(recorded_chunks.copy(), turn_mood_q)
                    else:
                        print(f"[{now:.1f}s] 🔇 Follow-up: insufficient speech (VAD {vad_ratio:.0%})")
                        _flush_endpoint(ausgang="followup_zu_wenig_sprache")
                        if nur_wakewort_runde:
                            # Ja? gespielt, danach kam nichts — Ausgang des
                            # Triggers, der sonst ohne Zeile bliebe.
                            _log_outcome("nur_wakewort")
                        leds.set_phase(LED_IDLE)
                        pending_confirm = None
                        pending_timer = None
                        followup_round = 0
                        state = STATE_LISTENING

            time.sleep(0.001)

    except KeyboardInterrupt:
        print("\n🛑 Shutting down...")
        leds.set_phase(LED_END)
        audio_source.close()

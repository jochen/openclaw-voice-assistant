"""Background threads: STT, OpenClaw turn."""

from __future__ import annotations

import queue
import threading

import numpy as np

from voice_assistant.services import aussprache
from voice_assistant.config import RATE_OW
from voice_assistant.services import openclaw, telegram
from voice_assistant.services.diarization import (
    STATUS_NICHT_EINGERICHTET,
    SpeachesDiarizer,
    SpeakerVerdict,
    run_diarization,
    verdict_from_speaker,
)
from voice_assistant.services.leds import LED_IDLE
from voice_assistant.services.mood import MoodAnalyzer, run_mood
from voice_assistant.services.stt import SttPipeline, chunks_to_wav_bytes
from voice_assistant.services.tts import ReplySpeaker, ThinkingWorker
from voice_assistant.state import (
    STATE_WAITING,
    current_state,
    pending_reply_text,
    reply_done_event,
    turn_ansagen,
    turn_control,
    turn_stopped,
)


# Stimmungsanalyse bekommt höchstens so viel vom Anfang der Aufnahme
# (siehe _mood_worker).
_MOOD_MAX_SEC = 10.0


def _fehler_grund(art: str, meldung: str) -> str:
    """Telegram-Zeile zu einem Turn ohne Antwort (openclaw.FEHLER_*)."""
    grund = {
        openclaw.FEHLER_GEMELDET: "OpenClaw meldet einen Fehler",
        openclaw.FEHLER_ABGELEHNT: "OpenClaw hat die Anfrage abgelehnt",
        openclaw.FEHLER_WEG: "OpenClaw nicht erreichbar",
        openclaw.FEHLER_ZEIT: "Zeitüberschreitung",
        openclaw.FEHLER_ABGERISSEN: "Verbindung abgerissen",
    }.get(art, "leere Antwort")
    return f"Keine Antwort ({grund}): {meldung}" if meldung else f"Keine Antwort ({grund})"


class Workers:
    def __init__(
        self,
        stt: SttPipeline,
        speaker: ReplySpeaker,
        thinking: ThinkingWorker,
        openclaw_token: str,
        openclaw_session: str,
        telegram_bot_token: str,
        telegram_chat_id: str,
        confirmation_prefix: str = "Ich habe verstanden: ",
        no_reply_fallback: str = "Entschuldigung, ich konnte keine Antwort erhalten.",
        brain_fehler: str = "Mein Sprachmodell hat einen Fehler gemeldet, ich kann gerade nicht antworten.",
        brain_weg: str = "Ich erreiche mein Sprachmodell gerade nicht.",
        no_reply_vermerk: str = "🔇 keine Antwort (nicht an mich gerichtet)",
        voice_instruction: str = "",
        instructions_feld: bool = True,
        voice_erinnerung: str = "",
        diarizer: SpeachesDiarizer | None = None,
        mood_analyzer: MoodAnalyzer | None = None,
        use_stream: bool = True,
        voice_controller=None,  # VoiceController | None — nur Halten/Durchreichen
        abort_notify_brain: bool = False,
    ) -> None:
        self.stt = stt
        self.speaker = speaker
        self.thinking = thinking
        self.openclaw_token = openclaw_token
        self.openclaw_session = openclaw_session
        self.telegram_bot_token = telegram_bot_token
        self.telegram_chat_id = telegram_chat_id
        self.confirmation_prefix = confirmation_prefix
        self.no_reply_fallback = no_reply_fallback
        self.brain_fehler = brain_fehler
        self.brain_weg = brain_weg
        self.no_reply_vermerk = no_reply_vermerk
        self.voice_instruction = voice_instruction
        self.instructions_feld = instructions_feld
        self.voice_erinnerung = voice_erinnerung
        self.diarizer = diarizer
        self.mood_analyzer = mood_analyzer
        self.use_stream = use_stream
        # Nach einem Abbruch eine Systemnachricht in dieselbe Session posten
        # (barge_in.notify_brain). Siehe openclaw.notify_abort.
        self.abort_notify_brain = abort_notify_brain
        # VoiceController wird in assistant.py verwendet (apply_speaker_default
        # vor start_confirmation/start_openclaw_turn). Workers hält die Referenz
        # für späteren Zugriff durch OpenClaw-Tools (HTTP-Endpoint), falls nötig.
        self.voice_controller = voice_controller

    def start_stt(self, audio_chunks: list, out_q: queue.Queue) -> threading.Thread:
        """STT im Hintergrund; Ergebnis landet in out_q.

        out_q ist eine turn-eigene Queue (assistant.py erzeugt sie pro Aufnahme).
        So kann das Ergebnis eines abgebrochenen Turns (z.B. STT-Timeout in der
        State-Machine) nie in einen späteren Turn durchsickern — der verwaiste
        Worker schreibt in eine nicht mehr referenzierte Queue.
        """
        t = threading.Thread(
            target=self.stt.run,
            args=(audio_chunks, out_q),
            daemon=True,
        )
        t.start()
        return t

    def start_diarization(
        self, audio_chunks: list, out_q: queue.Queue
    ) -> threading.Thread | None:
        """Diarization parallel zur STT. Ergebnis landet in out_q (turn-eigen).

        Wenn kein Diarizer konfiguriert ist, wird sofort ein Urteil
        "nicht eingerichtet" geschoben — die State-Machine kann sich darauf
        verlassen, immer ein Element abzuholen. Bewusst NICHT "unbekannt":
        ein Profil ohne Erkennung hat nichts gemessen und soll nicht so
        aussehen, als habe es jemanden nicht wiedererkannt.
        """
        if self.diarizer is None:
            out_q.put(SpeakerVerdict(None, STATUS_NICHT_EINGERICHTET))
            return None
        t = threading.Thread(
            target=self._diarize_worker,
            args=(audio_chunks, out_q),
            daemon=True,
        )
        t.start()
        return t

    def _diarize_worker(self, audio_chunks: list, out_q: queue.Queue) -> None:
        wav_bytes = chunks_to_wav_bytes(audio_chunks)
        run_diarization(self.diarizer, wav_bytes, out_q)

    def start_mood(
        self, audio_chunks: list, out_q: queue.Queue
    ) -> threading.Thread | None:
        """Stimmungsanalyse parallel zur STT. Ergebnis landet in out_q (turn-eigen).

        Wenn kein MoodAnalyzer konfiguriert ist, wird sofort None in die Queue
        geschoben — die State-Machine kann sich darauf verlassen, immer ein
        Element abzuholen.
        """
        if self.mood_analyzer is None:
            out_q.put(None)
            return None
        t = threading.Thread(
            target=self._mood_worker,
            args=(audio_chunks, out_q),
            daemon=True,
        )
        t.start()
        return t

    def _mood_worker(self, audio_chunks: list, out_q: queue.Queue) -> None:
        # Nur die ersten _MOOD_MAX_SEC: seit ser auf der CPU rechnet (2026-10-05)
        # waechst die Zeit linear mit der Laenge — 31,6 s Aufnahme 5,3 s, auf
        # 10 s gekuerzt 1,6 s, unter DIARIZATION_JOIN_TIMEOUT. Vorn spricht der
        # Rufende Gaston an; lange Aufnahmen sind meist Hintergrund, der die
        # Aufnahme bis zum Deckel offen hielt. 90 % der Aufnahmen sind kuerzer.
        audio = np.concatenate(audio_chunks)[: int(_MOOD_MAX_SEC * RATE_OW)]
        wav_bytes = chunks_to_wav_bytes([audio])
        run_mood(self.mood_analyzer, wav_bytes, out_q)

    def start_confirmation(self, recognized_text: str, turn: int | None = None) -> threading.Thread:
        t = threading.Thread(
            # Ohne Fall-Sammeln: das rohe Transkript enthaelt Verhoerer,
            # keine Aussprache-Faelle (services/aussprache.py).
            target=aussprache.ohne_sammeln(self.speaker.speak),
            args=(f"{self.confirmation_prefix}{recognized_text}",),
            kwargs={"restore_leds": False, "turn": turn},
            daemon=True,
        )
        t.start()
        return t

    def start_openclaw_turn(
        self,
        user_text: str,
        speaker: SpeakerVerdict | str | None = None,
        mood: dict | None = None,
        session: str | None = None,
        turn: int | None = None,
        hinweis: str | None = None,
    ) -> threading.Thread:
        """session: Routing-Ziel des getriggerten Wakewords (x-openclaw-session-key).
        None → Fallback auf self.openclaw_session (Profil-Default).

        speaker ist das Urteil der Diarization. Ein blosser Name (altes
        Aufruf-Schema) wird weiterhin angenommen und als "bekannt" gelesen."""
        if not isinstance(speaker, SpeakerVerdict):
            speaker = verdict_from_speaker(speaker)
        t = threading.Thread(
            target=self._openclaw_turn,
            args=(user_text, speaker, mood, session, turn, hinweis),
            daemon=True,
        )
        t.start()
        return t

    # --- internal workers ---
    def _openclaw_turn(
        self, user_text: str, speaker: SpeakerVerdict | None = None,
        mood: dict | None = None, session: str | None = None,
        turn: int | None = None, hinweis: str | None = None,
    ) -> None:
        try:
            self._run_openclaw_turn(user_text, speaker, mood, session, turn, hinweis)
        finally:
            # Hat die Hauptschleife den Turn per Overall-Timeout schon verlassen,
            # setzt niemand mehr die LED nach dem (verspäteten) Sprechen zurück —
            # der Ring bliebe sonst dauerhaft auf AUDIO_OUT (grün pulsierend).
            # Nach einem Abbruch laeuft die Hauptschleife bereits im naechsten
            # Turn (Aufnahme). Dann ist der Ring NICHT verwaist, und ein
            # LED_IDLE von hier wuerde die Aufnahme-Farbe ueberschreiben.
            if current_state[0] != STATE_WAITING and not turn_stopped(turn):
                try:
                    self.speaker.leds.set_phase(LED_IDLE)
                except Exception:
                    pass

    def _finish_cancelled(self, session_key: str) -> None:
        """Aufraeumen nach einem Abbruch (Barge-in).

        Kein Vorlesen, kein Telegram-Spiegel, kein Follow-up: der Nutzer hat
        den Turn gerade weggeworfen, da ist jede Ausgabe ein Widerspruch zur
        Anweisung. pending_reply_text=None haelt das Follow-up-Gate in
        assistant.py zu; reply_done_event wird trotzdem gesetzt, damit eine
        Hauptschleife, die noch in WAITING steht, nicht bis zum Overall-Timeout
        haengt.

        Der Vermerk an den Brain laeuft in einem eigenen Thread: er ist ein
        vollwertiger (wenn auch stummer) Turn und darf den Abschluss hier
        nicht aufhalten.
        """
        print("🛑 Turn abgebrochen — kein Vorlesen, kein Telegram, kein Follow-up")
        self.thinking.stop()
        pending_reply_text[0] = None
        reply_done_event.set()
        if self.abort_notify_brain:
            threading.Thread(
                target=openclaw.notify_abort,
                args=(self.openclaw_token, session_key),
                daemon=True,
            ).start()

    def _run_openclaw_turn(
        self, user_text: str, speaker: SpeakerVerdict | None = None,
        mood: dict | None = None, session: str | None = None,
        turn: int | None = None, hinweis: str | None = None,
    ) -> None:
        # Wakeword-Routing: session_key kommt vom getriggerten Wakeword
        # (assistant.py); None (z.B. altes Aufruf-Schema) fällt auf den
        # Profil-Default zurück. Eigener Name, weil "session" weiter unten
        # bereits für das ReplyStreamSession-Objekt vergeben ist.
        session_key = session or self.openclaw_session
        verdict = speaker if isinstance(speaker, SpeakerVerdict) else verdict_from_speaker(speaker)
        speaker_label = verdict.label

        # Die User-Eingabe geht sofort in den Chat, nicht erst mit dem ersten
        # Antwortsatz (so seit 2026-06-10, gegen Fernseh-Turns mit NO_REPLY im
        # Chat). Jochen 2026-12-29: der Text kam erst, als der Brain längst
        # arbeitete — Median 15,6 s, p90 135 s nach dem Senden (88 Turns seit
        # 02.12.), und NO_REPLY kam in der Zeit weder daheim noch im Fablab
        # (76 Turns) ein einziges Mal vor; die Wake-Schranke fängt solche
        # Rufe vorher ab. Gesendet wird im eigenen Faden, damit der Brain
        # nicht auf Telegram wartet; post_user_input() wartet nur noch auf
        # dieses Senden (höchstens 5 s), damit die Antwort im Chat nach der
        # Frage steht.
        gepostet = threading.Event()

        def _eingabe_senden() -> None:
            try:
                telegram.send(
                    self.telegram_bot_token,
                    self.telegram_chat_id,
                    user_text,
                    prefix=f"🎤 [{speaker_label}] ",
                )
            finally:
                gepostet.set()

        threading.Thread(target=_eingabe_senden, daemon=True,
                         name="telegram-eingabe").start()

        def post_user_input() -> None:
            # Auch der announce-worker ruft das (Ansage im Turn).
            gepostet.wait(5.0)

        turn_ansagen.eingabe(turn, post_user_input)

        def finish_no_reply(full_reply: str | None) -> None:
            # OpenClaw hat die Eingabe als nicht-adressiert erkannt: komplett
            # abbrechen — keine Audioausgabe, kein Telegram, kein Follow-up
            # (pending_reply_text=None ⇒ Gate in assistant.py bleibt zu).
            print(f"🔇 NO_REPLY → abgebrochen (kein Audio/Follow-up): '{full_reply}'")
            pending_reply_text[0] = None
            # Die Eingabe steht schon im Chat: kurz vermerken, warum nichts folgt.
            gepostet.wait(5.0)
            telegram.send(self.telegram_bot_token, self.telegram_chat_id,
                          self.no_reply_vermerk, leise=True)
            reply_done_event.set()

        # NO_FOLLOWUP in der Antwort (openclaw.ohne_followup): Gaston lässt
        # nichts offen, also kein Follow-up-Fenster (pending_reply_text=None).
        kein_followup = [False]

        def bereinigt(text: str | None) -> str | None:
            text, ohne = openclaw.ohne_followup(text)
            if ohne:
                kein_followup[0] = True
            return text

        def antwort_merken(text: str | None) -> None:
            if kein_followup[0]:
                print("🤐 NO_FOLLOWUP in der Antwort → kein Follow-up-Fenster")
                pending_reply_text[0] = None
            else:
                pending_reply_text[0] = text

        # Warum keine Antwort kam (openclaw.FEHLER_*), fuer Ansage und Telegram.
        fehler: dict = {}
        # Non-streaming nachschieben? Nur, wenn sicher kein Lauf begonnen hat.
        nachschieben = True

        # --- Streaming-Pfad: Sätze werden gesprochen, sobald sie generiert sind ---
        timed_out = False
        if self.use_stream:
            session = self.speaker.stream_session(restore_leds=True, turn=turn)

            def guarded_feed(sentence: str) -> None:
                # NO_REPLY-Sentinel niemals sprechen; vor dem ersten echten
                # Satz steht die User-Eingabe im Chat (post_user_input wartet).
                sentence, ohne = openclaw.ohne_followup(sentence)
                if ohne:
                    kein_followup[0] = True
                if not sentence or openclaw.is_no_reply(sentence):
                    return
                post_user_input()
                if turn_ansagen.schon_gesagt(turn, sentence):
                    print(f"🔁 Schon angesagt, entfällt: '{sentence}'")
                    return
                session.feed(sentence)

            full_reply, timed_out = openclaw.query_stream(
                user_text,
                token=self.openclaw_token,
                session=session_key,
                voice_instruction=self.voice_instruction,
                speaker=verdict.name,
                speaker_label=speaker_label,
                mood=mood,
                hinweis=hinweis,
                on_sentence=guarded_feed,
                on_first_text=self.thinking.stop,
                control=turn_control,
                instructions_feld=self.instructions_feld,
                erinnerung=self.voice_erinnerung,
                turn=turn,
                fehler=fehler,
            )
            spoke = session.end()
            full_reply = bereinigt(full_reply)

            if turn_stopped(turn):
                self._finish_cancelled(session_key)
                return

            if openclaw.is_no_reply(full_reply):
                finish_no_reply(full_reply)
                return

            # Was der Brain im Turn schon angesagt hat, kommt nicht noch einmal
            # (state.TurnAnsagen); antwort_merken behält die ganze Antwort.
            neu = turn_ansagen.ohne_wiederholung(turn, full_reply)

            if spoke or (full_reply and not neu):
                # Antwort wurde (zumindest teilweise) live gesprochen, oder sie
                # war schon ganz angesagt
                print(f"✅ OpenClaw stream complete: '{full_reply or ''}'")
                post_user_input()
                if neu:
                    telegram.send(
                        self.telegram_bot_token,
                        self.telegram_chat_id,
                        neu,
                        prefix="🔊 ",
                    )
                antwort_merken(full_reply)
                reply_done_event.set()
                return

            if full_reply:
                # Text kam, wurde aber nicht gesprochen (z.B. leer nach clean) → normal
                post_user_input()
                telegram.send(
                    self.telegram_bot_token,
                    self.telegram_chat_id,
                    neu,
                    prefix="🔊 ",
                )
                antwort_merken(full_reply)
                self.speaker.speak(neu, turn=turn)
                reply_done_event.set()
                return

            if timed_out:
                # Server arbeitet vermutlich noch am Turn: Auftrag NICHT erneut
                # posten (Doppel-Ausführung!), stattdessen Stand/Ergebnis abfragen.
                print("⚠️  Stream-Timeout → Status-Nachfrage statt erneutem Auftrag")
                full_reply = openclaw.query_status(
                    token=self.openclaw_token,
                    session=session_key,
                    on_done=self.thinking.stop,
                )
                nachschieben = False
            elif fehler.get("art") == openclaw.FEHLER_ABGELEHNT:
                print("⚠️  Stream abgelehnt → non-streaming Fallback")
                full_reply = None
            else:
                # Der Lauf hat begonnen (oder es ist unklar): ein zweiter
                # Auftrag fuehrte ihn ein zweites Mal aus. Bis 2026-10-31 ging
                # hier jeder Fehlschlag noch einmal non-streaming raus (Fablab
                # 2026-10-28: zwei Laeufe je Ruf, beide am selben Modellfehler).
                print(f"⚠️  Streaming ohne Ausgabe ({fehler.get('art', 'leer')}) "
                      "→ kein zweiter Auftrag")
                full_reply = None
                nachschieben = False
        else:
            full_reply = None

        # --- Non-streaming-Pfad (Flag aus ODER Stream abgelehnt) ---
        if full_reply is None and nachschieben:
            fehler.clear()
            full_reply = openclaw.query(
                user_text,
                token=self.openclaw_token,
                session=session_key,
                voice_instruction=self.voice_instruction,
                speaker=verdict.name,
                speaker_label=speaker_label,
                mood=mood,
                hinweis=hinweis,
                on_done=self.thinking.stop,
                instructions_feld=self.instructions_feld,
                erinnerung=self.voice_erinnerung,
                fehler=fehler,
            )
        full_reply = bereinigt(full_reply)

        if turn_stopped(turn):
            self._finish_cancelled(session_key)
            return

        if openclaw.is_no_reply(full_reply):
            finish_no_reply(full_reply)
            return

        if full_reply:
            print(f"✅ OpenClaw complete: '{full_reply}'")
            post_user_input()
            neu = turn_ansagen.ohne_wiederholung(turn, full_reply)
            if neu:
                telegram.send(
                    self.telegram_bot_token,
                    self.telegram_chat_id,
                    neu,
                    prefix="🔊 ",
                )
            antwort_merken(full_reply)
            if neu:
                self.speaker.speak(neu, turn=turn)
        else:
            # Echter Leerlauf/Fehler (kein Sentinel): Eingabe spiegeln, den
            # Grund dazu (sonst steht im Chat eine Frage ohne Antwort, das
            # sieht aus wie Schweigen) und je Art eine eigene Ansage.
            post_user_input()
            pending_reply_text[0] = None
            art = fehler.get("art", "")
            telegram.send(
                self.telegram_bot_token,
                self.telegram_chat_id,
                _fehler_grund(art, fehler.get("meldung", "")),
                prefix="⚠️ ",
            )
            ansage = {
                openclaw.FEHLER_GEMELDET: self.brain_fehler,
                openclaw.FEHLER_ABGELEHNT: self.brain_fehler,
                openclaw.FEHLER_WEG: self.brain_weg,
            }.get(art, self.no_reply_fallback)
            self.speaker.speak(ansage, turn=turn)

        reply_done_event.set()

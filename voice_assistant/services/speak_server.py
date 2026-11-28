"""Lokaler HTTP-Server: OpenClaw kann Text über den Lautsprecher ansagen lassen.

Endpoints:
  POST /speak         Body {"text": "..."} → legt Text in announce_queue
  GET  /status        → {"status": "ok"}
  GET  /analyze-last  → analysiert die zuletzt gesprochene Antwort (WAV + Text)
                         via VOICE_ANALYSIS_BASE/analyze, gibt Report zurück
  GET  /voices        → verfügbare/geladene TTS-Stimmen + aktiver Zustand
  POST /voice/set     → Stimme (optional Tempo / pro Sprecher merken) setzen
  POST /voice/speed   → nur Sprechtempo ändern
  POST /voice/unload  → ein TTS-Modell entladen
  GET  /aussprache?wort=X        → was gilt fuer X, woher, und wie espeak es spraeche
  POST /aussprache               → {wort, umschreibung | phoneme, beispielsatz?}
                                   eigene Korrektur setzen + Probe ansagen
  POST /aussprache/loeschen      → {wort} eigene Korrektur entfernen
  GET  /timer         → Zustand der Küchentimer (wie an die Senken, TIMER_INTERFACE.md)
  POST /timer         → {aktion, name?, dauer_s?, klingeln?} → {text, ok, rueckfrage}
                        aktion: stellen | verlaengern | noch | loeschen | abfragen | klingeln
                        name "*" = alle; der Text ist die Ansage, gesprochen wird nicht
  POST /timer/still   → Klingeln beenden ({"klingelte": bool})
  GET  /mikro         → {stumm, bis, bis_text, von_uns} (services/mikro_stumm.py)
  POST /mikro         → {stumm: true|false|"umschalten", minuten?, unbegrenzt?,
                        ansage?, quelle?} → {ok, text, stumm, bis}; gesprochen
                        wird nur mit ansage true (der Brain spricht selbst)
  POST /stimmen/einreichen → {datei, name, beschreibung?} neue Stimme aus einer
                        Telegram-Datei aufbereiten; Hörproben kommen per Telegram
  POST /stimmen/waehlen    → {stueck, name?, text?} Stück prüfen und anlegen
                        (services/stimmen_eingang.py)
  POST /stimmen/kurz_anhoeren → {name?} Fassungen von „Ja?“/„Okay.“ per Telegram
  POST /stimmen/kurz_waehlen  → {satz, fassung, name?} gehörte Fassung übernehmen
  POST /voice/set mit fuer_alle: true → Standard-Stimme für alle (dauerhaft)
"""

from __future__ import annotations

import contextlib
import json
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from voice_assistant.config import (
    LAST_REPLY_TXT,
    LAST_REPLY_WAV,
    SPEAK_SERVER_HOST,
    SPEAK_SERVER_PORT,
    VOICE_ANALYSIS_BASE,
)
from voice_assistant.state import (
    STATE_LISTENING,
    STATE_WAITING,
    announce_queue,
    current_state,
    turn_ansagen,
    turn_control,
)
from voice_assistant.services import aussprache, telegram
from voice_assistant.services.tts import ReplySpeaker

# Vom start_speak_server() gesetzt, damit der Request-Handler ihn erreicht
# (gleiches Muster wie der modul-globale announce_queue-Zustand).
_voice_controller = None
_kuechentimer = None
_stimmen_eingang = None
_mikro = None


def _resolve_model_for_voice(available: list[dict], voice: str) -> str | None:
    """Findet das Modell zu einer Stimme. Bevorzugt -medium, sonst erstes."""
    matches = [e for e in available if e.get("voice") == voice]
    if not matches:
        return None
    for e in matches:
        if "-medium" in (e.get("model") or ""):
            return e["model"]
    return matches[0].get("model")


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        print(f"[speak-server] {self.address_string()}: {format % args}")

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/status":
            self._send_json(200, {"status": "ok", "queue": announce_queue.qsize()})
            return
        if path == "/analyze-last":
            self._handle_analyze_last()
            return
        if path == "/aussprache":
            wort = (urllib.parse.parse_qs(parsed.query).get("wort", [""])[0]).strip()
            a = aussprache.aktiv()
            if a is None:
                self._send_json(503, {"error": "Aussprache-Liste ist nicht aktiv"})
            elif not wort:
                self._send_json(400, {"error": "wort fehlt"})
            else:
                self._send_json(200, a.auskunft(wort))
            return
        if path == "/timer":
            if _kuechentimer is None:
                self._send_json(503, {"error": "Küchentimer ist nicht aktiv"})
            else:
                self._send_json(200, _kuechentimer.schnappschuss())
            return
        if path == "/mikro":
            if _mikro is None:
                self._send_json(503, {"error": "Mikro-Schalter ist nicht aktiv"})
            else:
                self._send_json(200, _mikro.schnappschuss())
            return
        if path == "/voices":
            query = urllib.parse.parse_qs(parsed.query)
            lang = (query.get("lang", ["de"])[0] or "de").lower()
            self._handle_voices(lang)
            return
        self._send_json(404, {"error": "not found"})

    # ------------------------------------------------------------------
    # Voice-Control-Routen
    # ------------------------------------------------------------------

    def _active_state(self) -> dict:
        from voice_assistant.state import voice_state

        if _voice_controller is not None and hasattr(_voice_controller, "wirksam"):
            model, voice, speed = _voice_controller.wirksam()
        else:
            model, voice, speed = voice_state.get()
        return {"model": model, "voice": voice, "speed": speed}

    def _handle_stimmen(self, was: str) -> None:
        body = self._read_json_body()
        if _stimmen_eingang is None:
            self._send_json(503, {"error": "Eigene Stimmen sind hier nicht eingerichtet "
                                           "(kein Stimmen-Lager oder keine Qwen-STT)"})
            return
        try:
            if was == "einreichen":
                erg = _stimmen_eingang.einreichen(str(body.get("datei", "")), str(body.get("name", "")),
                                                  str(body.get("beschreibung", "") or ""))
            elif was == "waehlen":
                erg = _stimmen_eingang.waehlen(int(body.get("stueck", 0)), body.get("name") or None,
                                               body.get("text") or None)
            elif was == "kurz_anhoeren":
                erg = _stimmen_eingang.kurz_anhoeren(body.get("name") or None,
                                                     body.get("satz") or None)
            else:
                erg = _stimmen_eingang.kurz_waehlen(str(body.get("satz", "")), int(body.get("fassung", 0)),
                                                    body.get("name") or None)
        except (ValueError, RuntimeError, TypeError) as e:
            self._send_json(409, {"ok": False, "error": str(e)})
            return
        print(f"[speak-server] Stimmen {was}: {erg.get('text', '')}")
        self._send_json(202, erg)

    def _read_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            length = 0
        if length <= 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode() or "{}")
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def _handle_voices(self, lang: str = "de") -> None:
        from voice_assistant.state import voice_state

        if _voice_controller is None:
            self._send_json(503, {"error": "voice controller not available"})
            return
        # Unbekannte Werte werden wie "de" behandelt (list_available normalisiert
        # ebenfalls); hier den angewandten Filter für die Antwort bestimmen.
        applied_lang = lang if lang in ("de", "en", "all") else "de"
        try:
            available = _voice_controller.list_available(lang=applied_lang)
            loaded = sorted(_voice_controller.loaded_models())
        except Exception as e:
            self._send_json(502, {"error": f"voice controller error: {e}"})
            return
        self._send_json(200, {
            "available": available,
            "loaded": loaded,
            "active": self._active_state(),
            "last_speaker": voice_state.get_last_speaker(),
            "lang": applied_lang,
        })

    def _handle_voice_set(self) -> None:
        if _voice_controller is None:
            self._send_json(503, {"error": "voice controller not available"})
            return
        body = self._read_json_body()
        voice = str(body.get("voice", "")).strip()
        if not voice:
            self._send_json(400, {"error": "missing required field 'voice'"})
            return
        model = body.get("model")
        model = str(model).strip() if model else ""
        for_speaker = body.get("for_speaker")
        for_speaker = str(for_speaker).strip() if for_speaker else ""
        speed = body.get("speed")
        if speed is not None:
            try:
                speed = float(speed)
            except (TypeError, ValueError):
                self._send_json(400, {"error": "field 'speed' must be a number"})
                return

        if not model:
            try:
                available = _voice_controller.list_available()
            except Exception as e:
                self._send_json(502, {"error": f"voice controller error: {e}"})
                return
            model = _resolve_model_for_voice(available, voice)
            if not model:
                self._send_json(400, {
                    "error": f"no model found for voice '{voice}'",
                })
                return

        # Ohne for_speaker gilt eine Wahl für alle (Jochen 2026-11-27): die
        # alte vorübergehende Wahl „für den, der gerade spricht“ überlebte aus
        # Telegram keinen Sprach-Turn. Ohne eigenes Stimmen-Lager gibt es keinen
        # dauerhaften Standard, dort bleibt es bei der vorübergehenden Wahl.
        fuer_alle = body.get("fuer_alle") is True or (
            not for_speaker and getattr(_voice_controller, "stimmen", None) is not None)
        if fuer_alle:
            from voice_assistant.state import voice_state
            try:
                eigene = _voice_controller.set_standard(voice, voice_state.get_last_speaker())
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return
            except Exception as e:
                self._send_json(502, {"error": f"set voice failed: {e}"})
                return
            text = f"{voice} ist jetzt die Stimme für alle, auch nach einem Neustart."
            if eigene:
                text += (f" Die eigenen Stimmen von {', '.join(eigene)} gelten damit nicht mehr; "
                         "wer wieder eine eigene will, sagt es ausdrücklich für sich.")
            self._send_json(200, {"ok": True, "text": text, "eigene_stimme": eigene,
                                  "active": self._active_state()})
            return

        try:
            if for_speaker:
                ok = _voice_controller.set_for_speaker(for_speaker, model, voice, speed)
            else:
                ok = _voice_controller.set_active(model, voice, speed)
        except Exception as e:
            self._send_json(502, {"error": f"set voice failed: {e}"})
            return
        if not ok:
            self._send_json(502, {
                "error": f"could not load/activate model '{model}'",
            })
            return
        self._send_json(200, {"ok": True, "active": self._active_state()})

    def _handle_voice_speed(self) -> None:
        if _voice_controller is None:
            self._send_json(503, {"error": "voice controller not available"})
            return
        body = self._read_json_body()
        speed = body.get("speed")
        try:
            speed = float(speed)
        except (TypeError, ValueError):
            self._send_json(400, {"error": "field 'speed' must be a number"})
            return
        try:
            _voice_controller.set_speed(speed)
        except Exception as e:
            self._send_json(502, {"error": f"set speed failed: {e}"})
            return
        self._send_json(200, {"ok": True, "active": self._active_state()})

    def _handle_voice_unload(self) -> None:
        if _voice_controller is None:
            self._send_json(503, {"error": "voice controller not available"})
            return
        body = self._read_json_body()
        model = str(body.get("model", "")).strip()
        if not model:
            self._send_json(400, {"error": "missing required field 'model'"})
            return
        try:
            ok = _voice_controller.unload(model)
        except Exception as e:
            self._send_json(502, {"error": f"unload failed: {e}"})
            return
        self._send_json(200, {"ok": bool(ok), "model": model})

    def _handle_analyze_last(self) -> None:
        import os

        # Prüfen ob gepufferte Antwort vorliegt
        if not os.path.isfile(LAST_REPLY_WAV):
            self._send_json(404, {"error": "Noch keine gesprochene Antwort gepuffert."})
            return

        try:
            with open(LAST_REPLY_WAV, "rb") as fwav:
                wav_bytes = fwav.read()
        except OSError as e:
            self._send_json(500, {"error": f"WAV lesen fehlgeschlagen: {e}"})
            return

        intended = ""
        if os.path.isfile(LAST_REPLY_TXT):
            try:
                with open(LAST_REPLY_TXT, "r", encoding="utf-8") as ftxt:
                    intended = ftxt.read().strip()
            except OSError:
                pass

        # Multipart-POST an VOICE_ANALYSIS_BASE/analyze
        boundary = "----GastonAnalyzeBoundary"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="last_reply.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode() + wav_bytes + (
            f"\r\n--{boundary}\r\n"
            f'Content-Disposition: form-data; name="intended"\r\n\r\n'
            f"{intended}\r\n"
            f"--{boundary}--\r\n"
        ).encode()

        req = urllib.request.Request(
            f"{VOICE_ANALYSIS_BASE}/analyze",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                report = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            err_body = e.read().decode(errors="replace")
            print(f"[speak-server] Analyse HTTP {e.code}: {err_body[:200]}")
            self._send_json(502, {"error": f"Analyse-Dienst HTTP {e.code}: {err_body[:120]}"})
            return
        except Exception as e:
            print(f"[speak-server] Analyse-Fehler: {e}")
            self._send_json(502, {"error": f"Analyse-Dienst nicht erreichbar: {e}"})
            return

        # intended aus eigenem Puffer als Kontroll-Feld mitliefern
        report.setdefault("intended", intended)
        self._send_json(200, report)

    def _handle_aussprache_setzen(self) -> None:
        a = aussprache.aktiv()
        if a is None:
            self._send_json(503, {"error": "Aussprache-Liste ist nicht aktiv"})
            return
        body = self._read_json_body()
        wort = str(body.get("wort", "")).strip()
        umschreibung = str(body.get("umschreibung", "")).strip()
        roh = str(body.get("phoneme", "")).strip()
        if not wort or not (umschreibung or roh):
            self._send_json(400, {"error": "wort und umschreibung (oder phoneme) noetig"})
            return
        phoneme = aussprache.aus_umschreibung(umschreibung) if umschreibung else aussprache.piper_phoneme(roh)
        if not phoneme:
            self._send_json(400, {"error": "daraus entstehen keine Phoneme"})
            return
        a.eigen_setzen(wort, phoneme)
        satz = str(body.get("beispielsatz", "")).strip() or f"{wort}."
        announce_queue.put(satz)
        print(f"[speak-server] Aussprache: {wort} -> {phoneme} (Probe: '{satz[:60]}')")
        self._send_json(200, {"wort": wort, "phoneme": phoneme, "probe": satz})

    def _handle_aussprache_loeschen(self) -> None:
        a = aussprache.aktiv()
        wort = str(self._read_json_body().get("wort", "")).strip()
        if a is None or not wort:
            self._send_json(400, {"error": "Aussprache nicht aktiv oder wort fehlt"})
            return
        self._send_json(200, {"wort": wort, "geloescht": a.eigen_loeschen(wort)})

    def _handle_timer(self) -> None:
        from voice_assistant.services.timer_parser import TimerBefehl

        if _kuechentimer is None:
            self._send_json(503, {"error": "Küchentimer ist nicht aktiv"})
            return
        body = self._read_json_body()
        try:
            b = TimerBefehl(
                aktion=str(body.get("aktion", "")).strip(),
                name=(str(body["name"]).strip() or None) if body.get("name") else None,
                dauer_s=int(body["dauer_s"]) if body.get("dauer_s") is not None else None,
                klingeln=int(body["klingeln"]) if body.get("klingeln") is not None else None,
            )
        except (TypeError, ValueError) as e:
            self._send_json(400, {"error": f"bad request: {e}"})
            return
        e = _kuechentimer.ausfuehren(b)
        print(f"[speak-server] Timer {b}: {e.text}")
        self._send_json(200 if e.ok or e.rueckfrage else 409,
                        {"text": e.text, "ok": e.ok, "rueckfrage": e.rueckfrage,
                         "zustand": _kuechentimer.schnappschuss()})

    def do_POST(self) -> None:
        if self.path == "/timer":
            self._handle_timer()
            return
        if self.path == "/timer/still":
            if _kuechentimer is None:
                self._send_json(503, {"error": "Küchentimer ist nicht aktiv"})
            else:
                self._send_json(200, {"klingelte": _kuechentimer.klingeln_aus()})
            return
        if self.path in ("/stimmen/einreichen", "/stimmen/waehlen",
                         "/stimmen/kurz_anhoeren", "/stimmen/kurz_waehlen"):
            self._handle_stimmen(self.path.rsplit("/", 1)[1])
            return
        if self.path == "/mikro":
            body = self._read_json_body()
            if _mikro is None:
                self._send_json(503, {"error": "Mikro-Schalter ist nicht aktiv"})
            elif "stumm" not in body:
                self._send_json(400, {"error": "stumm fehlt (true, false oder \"umschalten\")"})
            else:
                erg = _mikro.nachricht(body, quelle=str(body.get("quelle") or "http"), ansage=False)
                print(f"[speak-server] Mikro {body}: {erg.text}")
                self._send_json(200 if erg.ok else 409, {"ok": erg.ok, "text": erg.text,
                                                         "stumm": erg.stumm, "bis": erg.bis})
            return
        if self.path == "/aussprache":
            self._handle_aussprache_setzen()
            return
        if self.path == "/aussprache/loeschen":
            self._handle_aussprache_loeschen()
            return
        if self.path == "/voice/set":
            self._handle_voice_set()
            return
        if self.path == "/voice/speed":
            self._handle_voice_speed()
            return
        if self.path == "/voice/unload":
            self._handle_voice_unload()
            return
        if self.path != "/speak":
            self._send_json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length).decode() or "{}")
            text = str(payload.get("text", "")).strip()
        except Exception as e:
            self._send_json(400, {"error": f"bad request: {e}"})
            return
        if not text:
            self._send_json(400, {"error": "missing or empty text"})
            return
        announce_queue.put(text)
        print(f"[speak-server] queued: '{text[:60]}{'...' if len(text) > 60 else ''}'")
        self._send_json(202, {"queued": True, "length": len(text)})


def start_speak_server(voice_controller=None, kuechentimer=None, mikro=None,
                       stimmen_eingang=None) -> threading.Thread:
    global _voice_controller, _kuechentimer, _mikro, _stimmen_eingang
    _voice_controller = voice_controller
    _stimmen_eingang = stimmen_eingang
    _kuechentimer = kuechentimer
    _mikro = mikro
    server = HTTPServer((SPEAK_SERVER_HOST, SPEAK_SERVER_PORT), _Handler)
    t = threading.Thread(target=server.serve_forever, name="speak-server", daemon=True)
    t.start()
    print(f"📢  Speak server listening on http://{SPEAK_SERVER_HOST}:{SPEAK_SERVER_PORT}")
    return t


def start_announce_worker(
    reply_speaker: ReplySpeaker,
    telegram_bot_token: str = "",
    telegram_chat_id: str = "",
    daempfen=None,
    warteschlange: "queue.Queue | None" = None,
) -> threading.Thread:
    """Drainiert announce_queue (Tests: eigene warteschlange), wenn der Voice Assistant im LISTENING-State ist.

    Ansagen des Brains (reiner Text, voice_speak_text) laufen auch schon in
    STATE_WAITING, also waehrend sein Turn noch laeuft: ein OpenClaw-Turn
    endet erst, wenn das Modell ohne Tool-Aufruf antwortet, und "im
    Hintergrund weiterarbeiten" hat der Brain kein Werkzeug (sessions_spawn
    ist fuer main gesperrt). Seine Zwischenmeldungen kamen deshalb erst nach
    dem Turn, 2026-10-21 bis zu fuenf Minuten veraltet. Im Turn haengen sie an
    dessen Nummer: ein Barge-in verwirft sie. Die Musik daempft dann die
    Turn-Logik von selbst (tts_lock), nicht daempfen().

    Ansagen werden zusätzlich in den Telegram-Chat gespiegelt, damit die
    geteilte Voice+Chat-Session vollständig bleibt.
    """
    from voice_assistant.services.leds import LED_IDLE, LED_OPENCLAW

    q = warteschlange or announce_queue

    def _run() -> None:
        while True:
            text = q.get()  # blockiert bis was da ist
            try:
                _ansagen(text)
            finally:
                # state.ansage_wartet() zählt bis hierher mit.
                q.task_done()

    def _ansagen(text) -> None:
        # (text, False): nicht nach Telegram spiegeln — z. B. "Der Timer
        # ist abgelaufen", das gehört in die Küche, nicht in den Chat.
        # (text, spiegeln, False): Musik nicht daempfen (Timer).
        spiegeln = musik = True
        vom_brain = not isinstance(text, tuple)
        if not vom_brain:
            text, spiegeln, *rest = text
            musik = rest[0] if rest else True
        # Warten bis wir im LISTENING-State sind (nicht aufnehmen, nicht
        # antworten) — Ansagen des Brains auch, waehrend er noch denkt.
        while True:
            zustand = current_state[0]
            if zustand == STATE_LISTENING or (vom_brain and zustand == STATE_WAITING):
                break
            time.sleep(0.25)
        im_turn = zustand == STATE_WAITING
        turn = turn_control.turn if im_turn else None
        print(f"📢  Announcing{' (im Turn)' if im_turn else ''}: "
              f"'{text[:80]}{'...' if len(text) > 80 else ''}'")
        # Im Turn: die Eingabe 🎤 zuerst, und die Schlussantwort soll diese
        # Sätze nicht noch einmal sagen (state.TurnAnsagen).
        turn_ansagen.angesagt(turn, text)
        if spiegeln and telegram_bot_token and telegram_chat_id:
            telegram.send(telegram_bot_token, telegram_chat_id, text, prefix="🔊 ")
        # daempfen(): Kontext, der die Musik leiser macht, oder None.
        kontext = daempfen() if musik and daempfen and not im_turn else None
        with kontext or contextlib.nullcontext():
            reply_speaker.speak(text, turn=turn)
        if current_state[0] == STATE_WAITING:
            reply_speaker.leds.set_phase(LED_OPENCLAW)
        elif current_state[0] == STATE_LISTENING:
            reply_speaker.leds.set_phase(LED_IDLE)

    t = threading.Thread(target=_run, name="announce-worker", daemon=True)
    t.start()
    return t

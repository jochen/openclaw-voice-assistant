/**
 * OpenClaw Voice Enrolment Plugin
 *
 * Registriert drei Tools, die das LLM auf Sprachbefehl aufrufen kann:
 *   - voice_enroll_speaker(name)  ← bei "lerne meine Stimme, ich bin X"
 *   - voice_list_speakers()       ← Listet bekannte Sprecher
 *   - voice_remove_speaker(name)  ← Entfernt eine Stimm-Referenz
 *
 * Die Tools sprechen einen lokalen HTTP-Server an, den der voice_assistant
 * auf 127.0.0.1:18791 startet (siehe voice_assistant/services/enroll_server.py).
 * Der Server kopiert dabei die jeweils letzte Aufnahme (last_recording.wav)
 * in den Speaker-Workspace.
 */
// @ts-ignore - resolved by openclaw runtime
import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";

const ENROLL_BASE = "http://127.0.0.1:18791";
const SPEAK_BASE = "http://127.0.0.1:18792";

/** Wirft bei nicht-OK-Status mit Server-Body als Message. */
async function callEnrollServer(method, path, body) {
  const init = { method, headers: {} };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const res = await fetch(`${ENROLL_BASE}${path}`, init);
  const text = await res.text();
  let parsed;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = { raw: text };
  }
  if (!res.ok) {
    const detail = parsed?.error ?? text ?? `HTTP ${res.status}`;
    throw new Error(`Enrolment-Server ${method} ${path}: ${detail}`);
  }
  return parsed;
}

function textResult(text, details = {}) {
  return { content: [{ type: "text", text }], details };
}

export default definePluginEntry({
  id: "voice-enrol",
  name: "Voice Enrolment & Speak",
  description:
    "Tools zum Speichern, Auflisten und Löschen von Stimm-Referenzen sowie zum Vorlesen von Text über den lokalen Lautsprecher.",
  register(api) {
    api.registerTool({
      name: "voice_speak_text",
      label: "Text vorlesen",
      description:
        "Spricht einen Text über den Lautsprecher des Voice Assistants aus. " +
        "Der Text wird in eine Warteschlange eingereiht und sobald der Voice Assistant " +
        "nicht gerade aufnimmt oder antwortet (d.h. im Bereit-Zustand ist) vorgelesen. " +
        "Verwenden wenn OpenClaw aufgefordert wird, etwas anzusagen, eine Warnung auszusprechen " +
        "oder eine Lautsprecherausgabe zu machen. " +
        "Kein Markdown, keine Listen — reiner gesprochener Text.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["text"],
        properties: {
          text: {
            type: "string",
            description: "Der vorzulesende Text. Maximal 500 Zeichen, kein Markdown.",
          },
        },
      },
      async execute(_toolCallId, params) {
        const text = String(params?.text ?? "").trim();
        if (!text) {
          return textResult("Fehler: Kein Text angegeben.", { ok: false });
        }
        if (text.length > 500) {
          return textResult("Fehler: Text zu lang (max. 500 Zeichen).", { ok: false });
        }
        try {
          const res = await fetch(`${SPEAK_BASE}/speak`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            throw new Error(data?.error ?? `HTTP ${res.status}`);
          }
          return textResult(
            `Text wurde zur Sprachausgabe eingereiht (${text.length} Zeichen).`,
            { ok: true, queued: true }
          );
        } catch (err) {
          return textResult(`Lautsprecherausgabe fehlgeschlagen: ${err.message}`, { ok: false });
        }
      },
    });

    api.registerTool({
      name: "voice_list_voices",
      label: "TTS-Stimmen auflisten",
      description:
        "Listet verfügbare TTS-Stimmen und die aktuell aktive. Standardmäßig nur DEUTSCHE Stimmen. " +
        "Mit language: 'englisch' englische bzw. language: 'alle' sämtliche Stimmen abrufen. " +
        "Vorher aufrufen, um zu wissen welche Stimmen es gibt, bevor du mit voice_set_voice wechselst.",
      parameters: {
        type: "object",
        additionalProperties: false,
        properties: {
          language: {
            type: "string",
            enum: ["deutsch", "englisch", "alle"],
            description: "Sprachfilter (Default 'deutsch'). 'englisch' = englische, 'alle' = alle Sprachen.",
          },
        },
      },
      async execute(_toolCallId, params) {
        const langMap = { deutsch: "de", englisch: "en", alle: "all" };
        const langChoice = params?.language ?? "deutsch";
        const lang = langMap[langChoice] ?? "de";
        let data;
        try {
          const res = await fetch(`${SPEAK_BASE}/voices?lang=${lang}`);
          const text = await res.text();
          try {
            data = text ? JSON.parse(text) : null;
          } catch {
            data = { raw: text };
          }
          if (!res.ok) {
            const msg = data?.error ?? `HTTP ${res.status}`;
            return textResult(`Konnte Stimmen nicht abrufen: ${msg}`, { ok: false });
          }
        } catch (err) {
          return textResult(`Voice-Dienst nicht erreichbar: ${err.message}`, { ok: false });
        }

        const available = data?.available ?? [];
        const loaded = data?.loaded ?? [];
        const active = data?.active ?? {};
        const lastSpeaker = data?.last_speaker ?? null;

        const appliedLang = data?.lang ?? lang;
        const langLabel = { de: "deutsch", en: "englisch", all: "alle Sprachen" }[appliedLang] ?? appliedLang;

        const lines = [];
        const eigene = available.some((v) => v.beschreibung !== undefined);
        // Eigene Stimmen sprechen jede Sprache, der Filter greift dort nicht.
        if (!eigene) lines.push(`Sprachfilter: ${langLabel}.`);
        if (available.length) {
          lines.push("Verfügbare Stimmen:");
          for (const v of available) {
            // Eigene Stimmen (CosyVoice) tragen eine Beschreibung, Piper-Stimmen nicht.
            lines.push(v.beschreibung
              ? `- ${v.voice}: ${v.beschreibung}`
              : `- ${v.voice} (Modell ${v.model}, Sprache ${v.language})`);
          }
        } else {
          lines.push("Keine Stimmen verfügbar.");
        }
        if (active?.voice) {
          lines.push(
            `Aktuell aktiv: ${active.voice} (Modell ${active.model}, Tempo ${active.speed ?? 1.0}).`
          );
        }
        if (lastSpeaker) {
          lines.push(`Zuletzt erkannter Sprecher: ${lastSpeaker}.`);
        }

        return textResult(lines.join("\n"), { ok: true, details: data });
      },
    });

    api.registerTool({
      name: "voice_set_voice",
      label: "TTS-Stimme wechseln",
      description:
        "Wechselt die Stimme, mit der der Voice-Assistant spricht (z.B. wenn der Nutzer eine andere/weibliche/lustige Stimme will). " +
        "voice ist der Stimmenname aus voice_list_voices; model optional für exakte Wahl. " +
        "speed optional (1.0 normal, >1 schneller). " +
        "for_speaker: wenn gesetzt, wird diese Stimme dauerhaft für diesen Sprecher gemerkt und künftig automatisch verwendet — nutze dafür den erkannten Sprechernamen. " +
        "fuer_alle: true, wenn die Stimme die Standard-Stimme für alle werden soll („für alle“, „als normale Stimme“); bleibt auch nach einem Neustart. " +
        "Ohne for_speaker und fuer_alle gilt die Wahl nur vorübergehend für den, der gerade spricht — sag dann nicht, sie gelte für alle oder dauerhaft.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["voice"],
        properties: {
          voice: { type: "string", description: "Stimmenname aus voice_list_voices (genau wie dort geschrieben)." },
          model: { type: "string", description: "Optional: exakte Modell-ID, falls eine Stimme in mehreren Modellen existiert." },
          speed: { type: "number", description: "Optional: Sprechtempo (1.0 normal, >1 schneller, <1 langsamer)." },
          for_speaker: { type: "string", description: "Optional: erkannter Sprechername, für den diese Stimme dauerhaft gemerkt werden soll." },
          fuer_alle: { type: "boolean", description: "Optional: true = dauerhafte Standard-Stimme für alle." },
        },
      },
      async execute(_toolCallId, params) {
        const voice = String(params?.voice ?? "").trim();
        if (!voice) {
          return textResult("Fehler: Keine Stimme angegeben.", { ok: false });
        }
        const payload = { voice };
        if (params?.model) payload.model = String(params.model).trim();
        if (params?.speed != null) payload.speed = Number(params.speed);
        if (params?.for_speaker) payload.for_speaker = String(params.for_speaker).trim();
        if (params?.fuer_alle === true) payload.fuer_alle = true;

        let data;
        try {
          const res = await fetch(`${SPEAK_BASE}/voice/set`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          const text = await res.text();
          try {
            data = text ? JSON.parse(text) : null;
          } catch {
            data = { raw: text };
          }
          if (!res.ok) {
            const msg = data?.error ?? `HTTP ${res.status}`;
            return textResult(`Konnte Stimme nicht wechseln: ${msg}`, { ok: false });
          }
        } catch (err) {
          return textResult(`Voice-Dienst nicht erreichbar: ${err.message}`, { ok: false });
        }

        if (payload.fuer_alle && data?.text) {
          return textResult(data.text, { ok: true, details: data });
        }
        const active = data?.active ?? {};
        const speedTxt = active.speed != null && active.speed !== 1.0 ? ` mit Tempo ${active.speed}` : "";
        const remembered = payload.for_speaker
          ? ` Ich merke mir das für ${payload.for_speaker}.`
          : " Das gilt vorübergehend für dich, nicht für alle.";
        return textResult(
          `Alles klar, ich spreche jetzt mit der Stimme ${active.voice ?? voice}${speedTxt}.${remembered}`,
          { ok: true, details: data }
        );
      },
    });

    api.registerTool({
      name: "voice_set_speed",
      label: "Sprechtempo ändern",
      description:
        "Ändert nur das Sprechtempo (1.0 normal, 1.3 zügiger, 0.8 langsamer).",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["speed"],
        properties: {
          speed: { type: "number", description: "Sprechtempo (1.0 normal, 1.3 zügiger, 0.8 langsamer)." },
        },
      },
      async execute(_toolCallId, params) {
        const speed = Number(params?.speed);
        if (!Number.isFinite(speed)) {
          return textResult("Fehler: Ungültiges Tempo.", { ok: false });
        }
        let data;
        try {
          const res = await fetch(`${SPEAK_BASE}/voice/speed`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ speed }),
          });
          const text = await res.text();
          try {
            data = text ? JSON.parse(text) : null;
          } catch {
            data = { raw: text };
          }
          if (!res.ok) {
            const msg = data?.error ?? `HTTP ${res.status}`;
            return textResult(`Konnte Tempo nicht ändern: ${msg}`, { ok: false });
          }
        } catch (err) {
          return textResult(`Voice-Dienst nicht erreichbar: ${err.message}`, { ok: false });
        }
        const active = data?.active ?? {};
        return textResult(`Sprechtempo ist jetzt ${active.speed ?? speed}.`, { ok: true, details: data });
      },
    });

    api.registerTool({
      name: "voice_analyze_last_output",
      label: "Letzte Sprachausgabe analysieren",
      description:
        "Analysiert die zuletzt vom Voice-Assistant gesprochene Antwort akustisch: " +
        "Texttreue (kam der Text sauber rüber — WER/CER), Sprechtempo und Pausen, " +
        "sowie Tonfall/Emotion der eigenen Ausgabe (arousal/valence/dominance via Speech Emotion Recognition). " +
        "Verwenden, wenn der Nutzer fragt wie etwas klang ('klang das holprig?', 'war das gelangweilt?', " +
        "'wie hast du das gesagt?'), oder wenn OpenClaw selbst prüfen will, wie seine letzte Ausgabe ankam. " +
        "Analysiert NUR die zuletzt gesprochene Antwort — nicht die aktuelle Eingabe.",
      parameters: { type: "object", additionalProperties: false, properties: {} },
      async execute() {
        let data;
        try {
          const res = await fetch(`${SPEAK_BASE}/analyze-last`);
          const text = await res.text();
          try {
            data = text ? JSON.parse(text) : null;
          } catch {
            data = { raw: text };
          }
          if (!res.ok) {
            const msg = data?.error ?? `HTTP ${res.status}`;
            return textResult(`Keine analysierbare Aufnahme vorhanden: ${msg}`, { ok: false });
          }
        } catch (err) {
          return textResult(`Analyse-Dienst nicht erreichbar: ${err.message}`, { ok: false });
        }

        // Kompakter Report für das LLM
        const intended = data.intended ?? "";
        const observed = data.observed ?? "";
        const fidelity = data.text_fidelity ?? {};
        const timing = data.timing ?? {};
        const ser = data.ser ?? data.mood_proxy ?? {};

        const lines = [];

        // Texttreue
        if (intended && observed && intended !== observed) {
          lines.push(`Beabsichtigt: "${intended}"`);
          lines.push(`Erkannt (Transkript): "${observed}"`);
        } else if (observed) {
          lines.push(`Transkript: "${observed}"`);
        }
        if (fidelity.wer != null) {
          const match = fidelity.match ? "✓ sauber" : "✗ Abweichung";
          lines.push(`Texttreue: WER ${fidelity.wer}%, CER ${fidelity.cer ?? "?"}% — ${match}`);
        }

        // Tempo & Pausen
        if (timing.words_per_sec != null) {
          const wps = timing.words_per_sec.toFixed(2);
          const dur = timing.duration_s != null ? `, Dauer ${timing.duration_s.toFixed(1)} s` : "";
          const pauseCount = (timing.pauses ?? []).length;
          const pauseTotal = timing.pause_total_s != null ? `, Pausenzeit ${timing.pause_total_s.toFixed(1)} s` : "";
          lines.push(`Tempo: ${wps} Wörter/s${dur}${pauseCount > 0 ? `, ${pauseCount} Pausen${pauseTotal}` : ""}`);
        }

        // Tonfall / SER
        const serLabel = ser.label ?? ser.hint ?? "";
        if (ser.arousal != null) {
          lines.push(
            `Tonfall: ${serLabel} | arousal=${ser.arousal.toFixed(2)}, valence=${(ser.valence ?? 0).toFixed(2)}, dominance=${(ser.dominance ?? 0).toFixed(2)}`
          );
        } else if (serLabel) {
          lines.push(`Tonfall: ${serLabel}`);
        }

        const summary = lines.join("\n");
        return textResult(summary || "Analyse abgeschlossen (keine Details verfügbar).", {
          ok: true,
          details: data,
        });
      },
    });

    api.registerTool({
      name: "voice_aussprache_setzen",
      label: "Aussprache korrigieren",
      description:
        "Korrigiert, wie der Voice Assistant ein Wort ausspricht — sofort und dauerhaft. " +
        "Verwenden, wenn der Nutzer sagt, ein Wort klinge falsch oder werde so und so ausgesprochen " +
        "(\"Sauce spricht man Sohße\", \"du sagst Headset falsch\"). " +
        "Bevorzugt `umschreibung`: die richtige Aussprache in DEUTSCHER Schreibung, so wie ein Deutscher " +
        "sie vorlesen würde — \"Sohße\" für Sauce, \"Hätt-ßett\" für Headset, \"Wehk on Länn\" für " +
        "Wake-on-LAN (nicht \"Weik\": ei liest Deutsch als ai), \"Ändru Dschäckßn\" für Andrew Jackson. " +
        "Nur wenn das nicht reicht, `phoneme` in IPA angeben. Danach wird `beispielsatz` (oder das Wort) " +
        "zur Probe vorgesprochen; frag den Nutzer, ob es jetzt passt, und versuche sonst eine andere " +
        "Umschreibung. Gilt nur für die Sprachausgabe, nicht für Text oder Telegram.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["wort"],
        properties: {
          wort: { type: "string", description: "Das Wort genau so geschrieben, wie es im Text vorkommt (z. B. \"Sauce\")." },
          umschreibung: { type: "string", description: "Aussprache in deutscher Schreibung (z. B. \"Sohße\")." },
          phoneme: { type: "string", description: "Alternativ: Aussprache in IPA (z. B. \"ˈzoːsə\")." },
          beispielsatz: { type: "string", description: "Kurzer Satz mit dem Wort für die Hörprobe." },
        },
      },
      async execute(_toolCallId, params) {
        try {
          const res = await fetch(`${SPEAK_BASE}/aussprache`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(params ?? {}),
          });
          const data = await res.json();
          if (!res.ok) return textResult(`Aussprache nicht gesetzt: ${data?.error ?? res.status}`, { ok: false });
          return textResult(`Aussprache für ${data.wort} gesetzt (${data.phoneme}); Probe wird vorgesprochen: \"${data.probe}\"`, { ok: true, ...data });
        } catch (err) {
          return textResult(`Aussprache nicht gesetzt: ${err.message}`, { ok: false });
        }
      },
    });

    api.registerTool({
      name: "voice_aussprache_zeigen",
      label: "Aussprache nachsehen",
      description:
        "Zeigt, wie ein Wort derzeit ausgesprochen wird: ob ein Eintrag gilt (quelle: eigen = vom Nutzer " +
        "korrigiert, ergaenzt = automatisch erzeugt, grundstock = aus Wiktionary) und wie es ohne " +
        "Eintrag klänge (espeak). Vor einer Korrektur aufrufen, wenn unklar ist, was gerade gilt.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["wort"],
        properties: { wort: { type: "string" } },
      },
      async execute(_toolCallId, params) {
        try {
          const res = await fetch(`${SPEAK_BASE}/aussprache?wort=${encodeURIComponent(String(params?.wort ?? ""))}`);
          const data = await res.json();
          if (!res.ok) return textResult(`Fehler: ${data?.error ?? res.status}`, { ok: false });
          const gilt = data.phoneme ? `${data.phoneme} (Quelle: ${data.quelle})` : "kein Eintrag";
          return textResult(`${data.wort}: ${gilt}; ohne Eintrag: ${data.espeak}`, { ok: true, ...data });
        } catch (err) {
          return textResult(`Fehler: ${err.message}`, { ok: false });
        }
      },
    });

    api.registerTool({
      name: "voice_aussprache_loeschen",
      label: "Aussprache-Korrektur entfernen",
      description: "Entfernt eine eigene Aussprache-Korrektur wieder (z. B. wenn sie schlechter klingt als vorher).",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["wort"],
        properties: { wort: { type: "string" } },
      },
      async execute(_toolCallId, params) {
        try {
          const res = await fetch(`${SPEAK_BASE}/aussprache/loeschen`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ wort: params?.wort }),
          });
          const data = await res.json();
          if (!res.ok) return textResult(`Fehler: ${data?.error ?? res.status}`, { ok: false });
          return textResult(data.geloescht ? `Korrektur für ${data.wort} entfernt.` : `Für ${data.wort} gab es keine eigene Korrektur.`, { ok: true, ...data });
        } catch (err) {
          return textResult(`Fehler: ${err.message}`, { ok: false });
        }
      },
    });

    /** POST an den Sprech-Server, Antwort als Werkzeug-Ergebnis. */
    async function stimmenAuftrag(pfad, payload) {
      try {
        const res = await fetch(`${SPEAK_BASE}${pfad}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const text = await res.text();
        let data;
        try {
          data = text ? JSON.parse(text) : null;
        } catch {
          data = { raw: text };
        }
        if (!res.ok) {
          return textResult(`Geht nicht: ${data?.error ?? `HTTP ${res.status}`}`, { ok: false });
        }
        return textResult(data?.text ?? "Läuft.", { ok: true, details: data });
      } catch (err) {
        return textResult(`Voice-Dienst nicht erreichbar: ${err.message}`, { ok: false });
      }
    }

    api.registerTool({
      name: "voice_stimme_einreichen",
      label: "Neue Stimme aus Audiodatei",
      description:
        "Legt aus einer Audiodatei (Sprachnachricht, mp3, ogg, wav), die der Nutzer im Chat geschickt hat, " +
        "eine neue Stimme an, mit der Gaston sprechen kann. Aufrufen, wenn jemand eine Datei schickt und sagt, " +
        "daraus solle eine Stimme werden; fehlt der Name, kurz nachfragen. datei ist der lokale Pfad der " +
        "empfangenen Datei (unter .openclaw/…/media/inbound/). Die Aufbereitung läuft im Hintergrund: " +
        "die Probe wird zerlegt, schlechte Stücke fliegen raus, die besten (höchstens fünf) kommen als " +
        "Sprachnachrichten mit Nummer in den Hauskanal. Danach wählt der Nutzer eine Nummer — dann " +
        "voice_stimme_waehlen. Du musst die Hörproben nicht selbst schicken. " +
        "Am besten taugen ruhige, ganze Sätze von einem Sprecher ohne Musik, 5–8 Sekunden je Satz. " +
        "Nur aus einer Datei im Chat: kommt die Bitte über das Mikrofon („lern meine Stimme und sprich " +
        "damit“), bitte um eine Sprachnachricht im Telegram-Chat (10–30 Sekunden, ganze Sätze, ruhiger " +
        "Raum) und ruf dieses Tool erst auf, wenn sie da ist. Zum Erkennen eines Sprechers ist " +
        "voice_enroll_speaker da, nicht dieses Tool. Die neue Stimme ist erst nach voice_stimme_waehlen " +
        "angelegt und erst nach voice_set_voice in Gebrauch — sag vorher nicht, Gaston spreche schon damit.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["datei", "name"],
        properties: {
          datei: { type: "string", description: "Lokaler Pfad der empfangenen Audiodatei." },
          name: { type: "string", description: "Name der neuen Stimme (ein Wort, z. B. 'opa' oder 'erzaehler')." },
          beschreibung: { type: "string", description: "Optional: kurze Beschreibung für voice_list_voices (z. B. 'tiefe, ruhige Männerstimme')." },
        },
      },
      async execute(_toolCallId, params) {
        return stimmenAuftrag("/stimmen/einreichen", {
          datei: String(params?.datei ?? "").trim(),
          name: String(params?.name ?? "").trim(),
          beschreibung: String(params?.beschreibung ?? "").trim(),
        });
      },
    });

    api.registerTool({
      name: "voice_stimme_kurz_anhoeren",
      label: "Ja/Okay einer Stimme anhören",
      description:
        "Rechnet einen der kurzen festen Sätze („Ja?“ oder „Okay.“) in einer Stimme in bis zu drei " +
        "Fassungen und schickt sie als nummerierte Audiodateien in den Hauskanal. Immer nur ein Satz " +
        "zur Zeit: ohne satz erst „Ja?“, nach der Wahl fragt der Dienst „Okay.“ von selbst ab; mit " +
        "satz nur dieser eine. Nach dem Anlegen einer neuen Stimme passiert das von selbst; dieses " +
        "Werkzeug nur, wenn der Nutzer die Fassungen einer vorhandenen Stimme hören oder neu wählen " +
        "will. name optional (Default: die Standard-Stimme). Die Audios nicht selbst schicken.",
      parameters: {
        type: "object",
        additionalProperties: false,
        properties: {
          name: { type: "string", description: "Optional: Name der Stimme aus voice_list_voices." },
          satz: { type: "string", description: "Optional: nur „Ja?“ oder nur „Okay.“. Ohne Angabe beide nacheinander." },
        },
      },
      async execute(_toolCallId, params) {
        const payload = {};
        if (params?.name) payload.name = String(params.name).trim();
        if (params?.satz) payload.satz = String(params.satz).trim();
        return stimmenAuftrag("/stimmen/kurz_anhoeren", payload);
      },
    });

    api.registerTool({
      name: "voice_stimme_kurz_waehlen",
      label: "Fassung von Ja/Okay wählen",
      description:
        "„Ja?“/„Okay.“ gehört und nennt eine Nummer („Ja 2“). " +
        "Je Satz ein Aufruf: satz ist der Satz („Ja?“ oder „Okay.“), fassung die Nummer. " +
        "Wirkt sofort; den nächsten Satz fragt der Dienst danach selbst ab. name nur, wenn mehrere Stimmen offen sind.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["satz", "fassung"],
        properties: {
          satz: { type: "string", description: "Der feste Satz, z. B. „Ja?“ oder „Okay.“." },
          fassung: { type: "number", description: "Nummer der Fassung aus den Sprachnachrichten." },
          name: { type: "string", description: "Optional: Name der Stimme (Default: zuletzt angehört)." },
        },
      },
      async execute(_toolCallId, params) {
        const payload = { satz: String(params?.satz ?? "").trim(), fassung: Number(params?.fassung) };
        if (params?.name) payload.name = String(params.name).trim();
        return stimmenAuftrag("/stimmen/kurz_waehlen", payload);
      },
    });

    api.registerTool({
      name: "voice_stimme_waehlen",
      label: "Stück für neue Stimme wählen",
      description:
        "Nach voice_stimme_einreichen: der Nutzer hat die Hörproben gehört und nennt eine Nummer " +
        "(„nimm Stück 2“). Das Stück wird auf abgeschnittene Sätze geprüft (drei bis vier Minuten); " +
        "besteht es, ist die Stimme angelegt, das Ergebnis kommt in den Hauskanal. Umschalten ist " +
        "danach ein eigener Schritt (voice_set_voice). Danach kommen von selbst Fassungen von „Ja?“/„Okay.“ zur Wahl (voice_stimme_kurz_waehlen). name nur angeben, wenn mehrere Stimmen offen sind. " +
        "text nur, wenn der Nutzer sagt, dass der Text unter dem Stück falsch ist: dann der richtige Wortlaut.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["stueck"],
        properties: {
          stueck: { type: "number", description: "Nummer des Stücks aus den Hörproben." },
          name: { type: "string", description: "Optional: Name der Stimme (Default: zuletzt eingereicht)." },
          text: { type: "string", description: "Optional: korrigierter Wortlaut des Stücks." },
        },
      },
      async execute(_toolCallId, params) {
        const payload = { stueck: Number(params?.stueck) };
        if (params?.name) payload.name = String(params.name).trim();
        if (params?.text) payload.text = String(params.text).trim();
        return stimmenAuftrag("/stimmen/waehlen", payload);
      },
    });

    api.registerTool({
      name: "voice_enroll_speaker",
      label: "Stimme anlernen",
      description:
        "Speichert die zuletzt aufgenommene Stimme als Stimm-Referenz für die Person <name>, " +
        "damit der Sprachassistent ERKENNT, wer spricht. Danach spricht Gaston NICHT mit dieser Stimme. " +
        "Will jemand, dass Gaston mit seiner (oder einer anderen) Stimme SPRICHT, ist das " +
        "voice_stimme_einreichen, und dafür braucht es eine Sprachnachricht oder Audiodatei im " +
        "Telegram-Chat; über das Mikrofon des Sprachassistenten geht das nicht. Ist unklar, was " +
        "gemeint ist (erkennen oder damit sprechen), frag kurz nach. Sag nach diesem Tool nie, " +
        "Gaston spreche jetzt mit der Stimme. " +
        "WICHTIG: Rufe dieses Tool NICHT sofort auf wenn der Nutzer Stimm-Lernen anfragt. " +
        "Bitte ihn stattdessen zuerst, folgenden Trainingssatz laut vorzulesen — " +
        "erst im nächsten Follow-up-Turn (wenn er den Satz gesprochen hat) wird das Tool aufgerufen. " +
        "So wird die Trainingssatz-Aufnahme enrolled, nicht der kurze Trigger-Satz. " +
        "Trainingssatz (laut vorlesen lassen, dann Tool aufrufen): " +
        "'Ich bin [Name] — bitte lerne jetzt meine Stimme. " +
        "Über die grünen Felder und durch die tiefen Wälder reite ich gerne. " +
        "Die süßen Äpfel und die reifen Birnen schmecken köstlich. " +
        "Heute früh schien die Sonne, jetzt zieht Regen auf.' " +
        "Dieser Satz deckt alle deutschen Vokale, Umlaute, Diphthonge und typische Konsonanten ab " +
        "und liefert ein deutlich besseres Stimm-Embedding als kurze Alltagssätze. " +
        "Einen NEUEN Namen darf auch ein Sprecher 'unbekannt' anlernen — so beginnt jedes Anlernen. " +
        "Eine BESTEHENDE Referenz erneuert nur ein erkannter Sprecher; das prüft der Server selbst " +
        "und lehnt sonst mit Begründung ab.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["name"],
        properties: {
          name: {
            type: "string",
            description: "Name der Person (Vorname genügt). Wird normalisiert (lower-case, ohne Sonderzeichen).",
          },
        },
      },
      async execute(_toolCallId, params) {
        const name = String(params?.name ?? "").trim();
        if (!name) {
          return textResult("Fehler: Kein Name angegeben.", { ok: false });
        }
        try {
          const res = await callEnrollServer("POST", "/enroll", { name });
          return textResult(`Stimme von ${res.name} gespeichert.`, {
            ok: true,
            name: res.name,
            saved: res.saved,
            original: res.original,
          });
        } catch (err) {
          return textResult(`Konnte Stimme nicht speichern: ${err.message}`, { ok: false });
        }
      },
    });

    api.registerTool({
      name: "voice_list_speakers",
      label: "Bekannte Stimmen auflisten",
      description: "Liefert die Liste aller bisher angelernten Stimm-Referenzen.",
      parameters: { type: "object", additionalProperties: false, properties: {} },
      async execute() {
        try {
          const res = await callEnrollServer("GET", "/speakers");
          const speakers = res?.speakers ?? [];
          const text = speakers.length
            ? `Bekannte Stimmen: ${speakers.join(", ")}.`
            : "Es sind noch keine Stimmen angelernt.";
          return textResult(text, { ok: true, speakers });
        } catch (err) {
          return textResult(`Konnte Stimmen nicht auflisten: ${err.message}`, { ok: false });
        }
      },
    });

    api.registerTool({
      name: "voice_remove_speaker",
      label: "Stimme löschen",
      description:
        "Entfernt eine Stimm-Referenz. Aufrufen, wenn der Nutzer sagt 'vergiss meine Stimme' " +
        "oder 'lösche die Stimme von <name>'.",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["name"],
        properties: {
          name: { type: "string", description: "Name der zu löschenden Person." },
        },
      },
      async execute(_toolCallId, params) {
        const name = String(params?.name ?? "").trim();
        if (!name) {
          return textResult("Fehler: Kein Name angegeben.", { ok: false });
        }
        try {
          const res = await callEnrollServer("DELETE", `/speakers/${encodeURIComponent(name)}`);
          return textResult(`Stimme von ${res.removed} entfernt.`, { ok: true, removed: res.removed });
        } catch (err) {
          return textResult(`Konnte Stimme nicht entfernen: ${err.message}`, { ok: false });
        }
      },
    });
  },
});

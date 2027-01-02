# openclaw-voice-assistant

> [Deutsche Version](README.de.md)

A voice front end for an [OpenClaw](https://github.com/openclaw/openclaw)
agent. You call it by name, say what you want, and your agent answers out
loud. Everything that needs no thinking (switching the lights, a kitchen
timer, stopping the music) is handled locally in about half a second,
without the agent. Speech recognition and synthesis run on your own
hardware ([Speaches](https://github.com/speaches-ai/speaches), local
models); only the agent's language model is wherever you run it.

## What it does

- **Your own wake word.** Train it with the bundled studio, with recordings
  of the people in your home, and measure it before it goes live.
- **Switching without waiting.** "Turn on the kitchen light" goes straight to
  your home automation (~0.5 s). Anything that is not a clear command goes to
  the agent instead, never a guess.
- **Knows who is speaking.** A voice fingerprint tells family members apart;
  actions with consequences can require a known speaker.
- **You can interrupt it.** "Stop" plus the wake word cuts off the answer and
  cancels the agent's run, mid-sentence.
- **Tells you when it takes longer.** Short answers come right away; long jobs
  get a short note, and the result is announced when it is ready.
- **Kitchen timer, music, microphone.** Timers with displays and ringing on
  other devices, music turned down while you talk, "stop the music" without
  the agent, "go deaf for an hour" for visitors.
- **Your phone as a second microphone.** In rooms without a microphone (the
  bathroom), an Android app makes the phone a satellite.
- **Follows household habits (experimental).** "Blinds up" in the morning
  means the blinds that are opened every morning, without a question back.
  The habits come from your own switching history.
- **Everything is visible.** Every exchange is mirrored to a Telegram group;
  every decision is logged in a form the measurement tools can replay.

Hardware: a Linux machine (tested: x86-64 with an 8 GB GPU, and a Raspberry
Pi 4/5 with the heavy models on another machine), a ReSpeaker XVF3800 array
with an ESP32-S3 or any ALSA microphone, and a speaker.

## Built to be set up with an agent

This project is not a product you install by clicking. It is meant to be
set up and adapted **together with a coding agent** (Claude Code or
similar): your rooms, devices, voices and language are different from ours,
and every piece that depends on them is a documented contract or a profile
setting, not hidden in the code.

- Every interface to the outside has its own document with a minimal
  implementation and an acceptance test, so your agent can build the
  other side for your home automation.
- Thresholds are not guessed. Each one has a tool that measures it against
  your own recordings, and the documents say which number to beat.
- Every optional feature is off unless its profile block is present. Start
  small and switch on one thing at a time.

### For agents: where to start

| What | Where |
|---|---|
| Entry point, main loop, state machine | `voice_assistant/__main__.py`, `voice_assistant/assistant.py` |
| All settings with defaults (the complete list) | `voice_assistant/config.py` (`*Config` dataclasses), example: `config.example.yaml` |
| Package layout, threading, the reasons behind each decision | `CLAUDE.md` (the maintainer's working notes, German, refers to this installation) |
| Switching contract for your home automation | `ACTUATOR_INTERFACE.md` |
| Speaker state file and the gate built on it | `SPEAKER_STATE.md` |
| Kitchen timer and its display/ringing sinks | `TIMER_INTERFACE.md` |
| Training and measuring a wake word | `WAKEWORD_TRAINING.md` (first model and retraining loop; an agent skill in `.claude/skills/wakeword-training/` guides through it), `WAKEWORD_PROCESS.md` (measurement log), `wakeword_studio/`, `models/wakewords/README.md` |
| Training the local classifier | `LAYA_TRAINING.md` |
| Agent-side voice tools (OpenClaw plugin, MCP server) | `openclaw-plugin/`, `voice_assistant/mcp_actuator.py` |
| Measurement and replay tools | `tools/` (section "Measurement tools" below) |
| Tests (offline, no network) | `tests/`, `ow-venv/bin/python -m unittest discover -s tests` |
| ReSpeaker firmware, systemd units | `esphome/`, `systemd/` |

The models, the classifier container and Speaches are deployed from a
separate repository,
[openclaw-voice-stack](https://github.com/jochen/openclaw-voice-stack).

## Pipeline

```
Audio front end (ReSpeaker XVF3800 via ESPHome, or ALSA; optional: phone app)
  → openWakeWord with your own wake word (default without one: "hey jarvis")
  → WebRTC VAD + recording (short for commands, longer for questions)
  → STT: [llama.cpp audio model →] [onnx-asr →] Speaches  (fallback: faster-whisper local)
  → Speaker (parallel): voice fingerprint against enrolled voices
  → Fixed recognisers: timer, music, microphone mute (no model)
  → Voice actuator (optional): a switching command? → run locally (~0.5 s), skip the rest
  → POST /v1/responses → OpenClaw  ("🎤 [Sprecher: name|unbekannt] {text}" + hints)
  → Reply TTS sentence by sentence while it streams: Speaches  (fallback: Piper local)
  → Mirror query + reply to Telegram
```

## Requirements

- Linux, **Python 3.11.9** (exact — `openwakeword` + `tflite-runtime` require
  this version on ARM64; the x86 installation uses the same)
- [OpenClaw](https://openclaw.dev) running locally on `http://127.0.0.1:18789`
- [Speaches](https://github.com/speaches-ai/speaches) GPU container reachable (default: `http://<speaches-host>:8000`)
- *(optional)* `voice-analysis` container (default: `http://<speaches-host>:8001`) — adds the acoustic mood signal and the `voice_analyze_last_output` tool; the assistant runs fine without it.

**Mode: local** — ALSA microphone + ALSA speaker + optional WLED LED strip

**Mode: respeaker** — ReSpeaker XVF3800 4-mic array + XIAO ESP32-S3, controlled via ESPHome Native API (`aioesphomeapi`). No Home Assistant required.

## Installation

### 1. Clone the repository

```bash
# Verzeichnisname bewusst mit Unterstrichen: die systemd-Unit erwartet
# %h/openclaw_voice_assist
git clone https://github.com/jochen/openclaw-voice-assistant.git openclaw_voice_assist
cd openclaw_voice_assist
```

### 2. Install Python 3.11.9 via pyenv

`openwakeword` and `tflite-runtime` are not available for newer Python versions on ARM64. **Exactly Python 3.11.9** is required.

```bash
curl https://pyenv.run | bash

# Add to ~/.bashrc or ~/.zshrc:
export PYENV_ROOT="$HOME/.pyenv"
export PATH="$PYENV_ROOT/bin:$PATH"
eval "$(pyenv init -)"

sudo apt install -y build-essential libssl-dev zlib1g-dev libbz2-dev \
  libreadline-dev libsqlite3-dev libffi-dev liblzma-dev

pyenv install 3.11.9
```

The repo includes a `.python-version` file — pyenv activates 3.11.9 automatically.

### 3. Create venv and install dependencies

```bash
python -m venv ~/openclaw_voice_assist/ow-venv
source ~/openclaw_voice_assist/ow-venv/bin/activate
pip install -r requirements.txt
```

### 4. Download openWakeWord models

```bash
python -c "
from openwakeword.model import Model
Model(wakeword_models=['hey_jarvis'], inference_framework='tflite')
"
```

Models are downloaded to `/tmp/ow_models_min`.

### 5. Create configuration

```bash
cp config.example.yaml config.yaml
```

Edit `config.yaml`. Common fields:

| Field | Description |
|---|---|
| `speaches_base` | URL of the Speaches container |
| `openclaw_token` | API token from the OpenClaw dashboard |
| `openclaw_session` | Session key (see below) |
| `telegram_bot_token` | Telegram bot token from @BotFather |
| `telegram_chat_id` | Telegram group ID (with `-` prefix) |

**Mode: local** — additional fields:

| Field | Description |
|---|---|
| `device_index` | ALSA microphone index (`arecord -l`) |
| `rate_in` | Microphone sample rate (48000 or 16000) |
| `wled_host` | Hostname or IP of the WLED controller (optional) |

**Mode: respeaker** — additional fields:

| Field | Description |
|---|---|
| `respeaker.host` | Hostname or IP of the ESP32-S3 (e.g. `respeaker-openclaw.local`) |
| `respeaker.volume` | Speaker volume 0.0–1.0 (set at connect, no OTA needed) |
| `respeaker.use_speaker` | `true` = TTS via ReSpeaker DAC; `false` = local ALSA speaker |

### 6. Download Piper TTS models (local fallback + wakeword ack)

`piper-tts` is in `requirements.txt`; the models are gitignored and loaded from hardcoded paths under `<project>/models/piper/`:

```bash
mkdir -p models/piper && cd models/piper
BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE
wget $BASE/thorsten/low/de_DE-thorsten-low.onnx
wget $BASE/thorsten/low/de_DE-thorsten-low.onnx.json
wget $BASE/thorsten_emotional/medium/de_DE-thorsten_emotional-medium.onnx
wget $BASE/thorsten_emotional/medium/de_DE-thorsten_emotional-medium.onnx.json
cd ../..
```

Each model needs both the `.onnx` and its `.onnx.json` sidecar. If the models already exist elsewhere (e.g. `~/.local/share/piper/`), symlinking them into `models/piper/` works too.

## Running

```bash
source ~/openclaw_voice_assist/ow-venv/bin/activate
python -m voice_assistant
```

The entry point re-execs itself inside the correct venv automatically.

Override profile: `GASTON_PROFILE=clawdpi_rs python -m voice_assistant`

## Autostart (systemd user service)

A unit template ships in [`systemd/openclaw-voice-assist.service`](systemd/openclaw-voice-assist.service):

```bash
mkdir -p ~/.config/systemd/user
cp systemd/openclaw-voice-assist.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now openclaw-voice-assist
loginctl enable-linger pi        # start without an active login session
```

The unit pins `PATH` to include `ow-venv/bin` so the service finds `piper` and `aplay` for its subprocess calls. Logs:

```bash
journalctl _SYSTEMD_USER_UNIT=openclaw-voice-assist.service -f
```

## Profiles

Profile is selected automatically by hostname, or set via `GASTON_PROFILE`:

| Profile | Hostname match | Mode | Notes |
|---|---|---|---|
| `clawdpi` | `clawdpi*` | local | Index 1, 48kHz (resampled), WLED |
| `openclaw` | `openclaw*` | local | Index 0, 16kHz native |
| `clawdpi_rs` | — | respeaker | ReSpeaker XVF3800 on `clawdpi` |

## ReSpeaker Setup (mode: respeaker)

The ESP32-S3 firmware is in `esphome/respeaker.yaml`. Flash via:

```bash
# Initial (USB):
esphome-venv/bin/esphome run esphome/respeaker.yaml --device /dev/ttyACM0

# OTA:
esphome-venv/bin/esphome run esphome/respeaker.yaml --device respeaker-openclaw.local
```

The ESPHome venv is separate from `ow-venv`:

```bash
python -m venv esphome-venv
esphome-venv/bin/pip install esphome
```

**How it works:** The Pi connects to the ESP via ESPHome Native API (port 6053, `aioesphomeapi`). Audio streams continuously via the `voice_assistant` component in API_AUDIO mode. TTS output is sent back as WAV — the Pi serves the WAV over HTTP (port 18800) and the ESP fetches and plays it.

Wakeword detection (`openwakeword`) runs on the Pi against the audio stream.

**Playback goes through the `media_player` entity, not the voice-assistant
announce API — and that is deliberate.** The announce API
(`send_voice_assistant_announcement_*`) ends the ESP's `voice_assistant`
session: `handle_stop` fires, the audio stream breaks off, and the session has
to be restarted afterwards. The consequence is easy to miss and hard to debug:
**the Pi is deaf for the entire duration of every spoken reply.** No wake word,
no interruption, nothing. Sending the URL to the `media_player` entity instead
(`media_player_command(media_url=…, announcement=True)`) leaves the session
untouched, so the microphone streams straight through playback — and unlike an
announcement, playback can be stopped mid-sentence. No firmware change is
needed for this; ESPHome's own `on_announce` performs exactly the same
media-player call internally.

Two things to know if you build on this:

- **An announcement reports itself as `PLAYING`, not `ANNOUNCING`.** Waiting for
  `MediaPlayerState.ANNOUNCING` to detect playback means waiting for something
  that never arrives — every sentence then runs into your start timeout. Accept
  both states (see `RespeakerClient._BUSY_STATES`). This cost us 5 seconds of
  added latency per sentence before we noticed.
- **Do not make the state event the *condition* for "playback finished" — make
  the file length the condition and the state merely an anchor.** ESPHome only
  reports state *changes*, so if the player stays in a playing state from one
  sentence to the next, no event arrives at all. Our first attempt waited for
  that event and ran into its timeout on every such sentence: measured overhangs
  of **+5.4 s and +5.5 s** between sentences of one spoken answer, which sounds
  exactly like the assistant stuttering. Using the WAV length as the primary
  measure (with a measured ~0.6 s fetch/decode assumption when the anchor is
  missing) brought it to +0.48…+0.54 s.
- **Give every announcement its own URL.** Ours reused one filename per worker
  thread, so all sentences of a reply were served under the same address — one
  more reason for a player not to report a change.
- **Have the sink report an unusual overhang itself.** When ours went wrong, the
  log held only two terse warnings; the gaps had to be computed by hand. A line
  that fires when playback takes more than ~2 s longer than the audio turns the
  next regression of this kind into something you read instead of something you
  hear.

**Replies as a stream (`tts_strom: true`, optional).** By default every
sentence is synthesised completely, written to a file and then played. With
a fast TTS (Piper, ~0.1 s per sentence) you do not notice; with a slower,
better one (CosyVoice and similar) the first sound waits for the whole first
sentence. With the switch on, a brain reply goes to the ReSpeaker as **one
growing WAV over HTTP**, sentence after sentence, while it is still being
synthesised (`voice_assistant/audio/strom.py`). Measured on the device
(ESPHome 2026.9.1), worth knowing if you build something similar:

- The media player plays a WAV that is still growing: placeholder lengths in
  the header, no `Content-Length`, closing the connection ends it. Gaps of 2 s
  and 8 s without data did not break anything; its reader gives up after 30 s.
- **Only 48 kHz stereo 16 bit.** A 24 kHz mono stream gave "Incompatible stream
  settings" and left the player in an error loop until the next command.
- It starts only once a start buffer is full: 1 s of audio, at most 3/4 of the
  media player's `buffer_size` (default 1 MB). `buffer_size: 128000` makes it
  0.5 s (both firmware files here).
- The stream fills its own gaps with silence, so the length sent is the length
  played and the end is computed exactly as for a file (the rule above). It
  closes itself after 1.5 s without a new sentence, so a long tool phase of the
  brain does not sit in the speaker as minutes of silence.

Listened to at home: no clicks, no gaps between sentences, barge-in in the
middle of a stream stops it at once. Only the main device streams; phone
satellites, confirmations and outside announcements keep using files.

**A separate service for replies, with your own voices (`antwort_tts_*`,
optional, needs `tts_strom`).** Replies can come from a voice-cloning TTS
(here CosyVoice3 behind a small Speaches-compatible service) while
confirmations and acks stay on Speaches/Piper. Order per sentence: reply
service → Speaches → local Piper — if the service is gone you hear the other
voice, which is how you notice. The voices are managed **by the assistant**,
not by the service: `<workspace>/voice/stimmen/<name>/` holds `probe.wav`
(the reference clip), `probe.txt` (what is said in it) and an optional
`meta.json` (`beschreibung`, `freigegeben`). When the service answers 404 for
a voice, the assistant uploads it (`POST /v1/voices`) and asks again; the id
carries a namespace per assistant and a hash of the clip, so two homes never
see each other's voices and a replaced clip is picked up by itself. With such
a store, the brain's voice tools (`voice_list_voices`, `voice_set_voice`)
offer these voices instead of the Piper list
(`voice_assistant/services/stimmen.py`). The chosen voice is used for
everything: confirmations and acks go through the same stream, files (phone
satellites) ask the service first, and fixed short phrases (the wake ack,
"Okay.", thinking phrases) are rendered once per voice and cached. A voice
clone is unreliable on such short texts (the ack came out 0.8–1.6 s long,
sometimes with a second of silence in front, against Piper's 0.3 s), so each
is rendered several times, silence is trimmed and the take closest to the
expected length is kept — listen to the result once. The echo window after
the ack grows with its length. Learned while choosing clips by ear:
the cloned voice copies **loudness, pace and mood of the clip**. An acted
scene sounded too emotional, and a clip at −31 LUFS came out 14 dB quieter
than the others — normalise clips (e.g. ffmpeg `loudnorm` to −18 LUFS).
And use **one sentence**: a two-sentence 12 s clip made the service cut 9 of
60 tricky replies short, each of its sentences on its own 0 of 60
(`tools/tts_abbruch_test.py`, a speech-to-text round trip). Every excerpt of
the same clip sounds different, and neither speech-emotion scores nor pitch
predicted which one a listener prefers, so choose by ear:
`tools/stimmprobe_zerlegen.py` cuts a clip at its pauses and serves a local
page with each piece and test sentences spoken with it.

**Pauses between sentences (`satz_planer: true`, optional, needs `tts_strom`).**
For a reply service that is slower than real time per sentence (a voice clone
on an older GPU), the stream would catch up with the synthesis in the middle
of a sentence and you would hear it stutter. The planner moves those gaps to
the sentence boundaries: `feed()` only queues a sentence and starts its
synthesis (at most one sentence ahead, so a request never waits too long at
a service that works through sentences one after another), and a writer puts
each sentence into the stream only once it can play through without running
dry — estimated from what is already buffered, how much is still playing
before it, the expected length (characters × seconds per character) and the
service's tempo (audio seconds per second, measured per sentence and averaged
across replies; `antwort_tempo` is the starting value). Services like
CosyVoice deliver a sentence in growing bursts (0.5, 1, 2, 4 s of audio at
once, nothing in between), so the planner groups arriving blocks into bursts,
learns how they grow and plays the missing ones through: before each
expected burst there must still be enough buffered audio. Until then the stream
fills with silence, as it always does, so the wait becomes a pause before the
sentence. There is always at least `satz_pause_s` (default 0.35 s) between
two sentences — in a listening test this was **clearer than speaking
straight through**, so it is worth having even with a fast service. A
service that synthesises concurrent requests as a pipeline is then faster
than real time over the whole reply even when single sentences are not.
`antwort_tts_timeout` (default 8 s) is how long a reply request may wait for
data; raise it for such a service. Each sentence logs how long it waited, the
measured tempo and whether the stream still had to fill a gap inside it. The safety margin per burst is learned: it grows by exactly what a
measured gap was short and shrinks slowly after clean sentences; together with
the tempo and speaking rate it survives restarts
(`<workspace>/voice/satz_planer_zustand.json`), and every sentence is logged to
`<workspace>/voice/satz_planer.jsonl` (`voice_assistant/services/satz_planer.py`),
with every single gap (position in the sentence, length) and the estimated
clock time the sentence was heard, so one long hole can be told apart from
many short stutters, and a stutter someone heard can be matched to a line.

**Sound marks (`tts_marken: true`, optional, needs a CosyVoice3 reply
service).** The brain may add a laugh, a breath or an emphasis to a sentence,
written as German marks: `[lachen]` laugh, `[atmen]` breath, `[luftholen]`
quick breath, `[seufzen]` sigh, `[husten]` cough, `[hm]` hum, `[psst]` hiss,
`[äh]` filler sound, `[schnalzen]` lip smack, `<lachend>…</lachend>` spoken
laughing, `**word**` emphasis. They survive the text clean-up and are turned
into CosyVoice3's own tags (`[laughter]`, `[breath]`, `<strong>`, …) only for
the reply service; every other voice (Piper, Speaches) gets them removed, so
nothing is read out literally. With the switch on, a short rule listing the
marks is appended to the voice instruction (`locale.openclaw_marken_regel`).
Chosen by ear: `[clucking]` and `[noise]` had no audible effect. CosyVoice's
own style instructions ("say it happily") were tried and dropped — with a
German sentence they brought a strong English accent
(`voice_assistant/services/tts_marken.py`).

**New voices from the chat (`voice_stimme_einreichen`,
`voice_stimme_waehlen`).** Send the assistant's chat an audio file or voice
message and say it should become a voice. The brain passes the received file
(only files from OpenClaw's inbound media folder are accepted) to the
assistant, which does the same in the background: cut at pauses, normalise,
transcribe; drop what can be measured as bad (a piece that ends mid-word —
the clone continues it, "Abbrauchst du…" — a test sentence with a foreign
word at the start, a missing end, or a length far off the others, which
means silence, breathing or hiss); then up to five pieces arrive in the chat
as voice messages, each the piece followed by a test sentence. Answer with a
number; that piece runs through the truncation test (60 sentences, about
four minutes) and only with 0 cut-offs it lands in the store, with its fixed
phrases rendered. An existing voice is never replaced; another piece needs a
new name. Right after that the short fixed phrases arrive in up to three takes
as audio files, one phrase at a time: first "Ja?", answer e.g. "Ja 2", then
"Okay." (`voice_stimme_kurz_waehlen`; `voice_stimme_kurz_anhoeren` does it
again for an existing voice, both phrases or just one). Three takes of the same
phrase compare well back to back, "Ja?" and "Okay." mixed do not; each take
ends in a short silence. The STT check is blind on single words, so the ear
decides, and no listening page is needed. Switching to the voice stays a
separate step: without further arguments it applies to everyone and persists
(stored next to the store, wins over the profile's default; per-person voices
are dropped), for one person only when asked explicitly, with `for_speaker`.
One job at a time (`voice_assistant/services/stimmen_eingang.py`).

## A phone as a satellite (`satelliten:`, optional)

One microphone doesn't cover the whole home. For rooms you rarely talk in
(the bathtub, the garden) you don't need a second ReSpeaker: an Android phone
running **[Ava](https://github.com/brownard/Ava)** presents itself on the
network as an ESPHome voice satellite and speaks the same Native API. List it
as a satellite in the profile:

```yaml
satelliten:
  - name: phone          # free-form; shows up in the log
    host: 192.168.1.50   # a DHCP reservation helps
    volume: 1.0
    http_port: 18801     # each device needs its own port to fetch replies from
    musik_raum: handy    # optional: music-control room of the player on the phone
```

While the app is not running nothing changes, and the assistant keeps quietly
retrying the connection. Once it is running, **the turn belongs to the device
that started it**: audio comes from the phone, the reply is played on the
phone, and the main microphone is ignored until the turn is over. Timers,
speaker recognition, the actuator and the brain stay shared, because it is
still one assistant, not two. Later announcements (`voice_speak_text`, a
ringing timer) also go to the phone, until a turn comes from the main
microphone again or the phone disconnects. The main device's LED ring follows
the turn as usual, which tells the room the assistant is busy.

How Ava differs from the ReSpeaker (measured, not assumed):

- **No continuous stream.** Ava has no start button. It detects its wake word
  on the phone (its own models, e.g. "Okay Nabu") and opens a session only
  then. The session takes the place of the trigger; your own wake word model
  never hears this audio. Upside: no near-misses on that path.
- **The session ends only when the client ends it.** Endpointing stays on the
  assistant's side, which then sends `STT_VAD_END` + `RUN_END`.
- **Use the announce API for replies, not the media player.** On Ava it reports
  the *end* of playback (≈0.2–0.5 s after the audio), and with
  `start_conversation` the phone opens its microphone by itself afterwards.
  Follow-ups and clarifying questions run on that, without a wake word.
- **Always use dialog endpointing (2 s), never the 1 s command endpointing.**
  The wake word is not part of the recording, so every recording looked
  "spoken in one breath". Anyone who waited for Ava's wake sound was cut off
  after a second.
- **No ring, so tones.** You hear Ava's wake sound when it starts listening,
  but not when the microphone closes again. So the assistant plays a short,
  hard, falling tone (a reversed plop) on the phone as soon as it closes the session: at the end of a
  recording and when a follow-up ends without speech (`mikro_zu_ton`, on by
  default). The reply arrives about half a second later because of it.
- Recording and playback keep working with the screen locked.
- The brain is told that the input came from the phone (`locale.satellit_hinweis`), so it can treat a personal phone as its owner, e.g. for a per-person play history. The `[Sprecher: …]` stays the measured result. With `musik_raum` it is also told that music for this input belongs on the phone (`locale.satellit_musik_hinweis`) unless another room is named. The player on the phone is a separate app (e.g. Squeezelite for LMS); the phone can pass the sound on over Bluetooth.

Not done yet: speaker recognition thresholds were measured on the ReSpeaker
only, and a phone microphone sounds different. Barge-in has no audio on this
path while the phone is speaking.

## Lower the music during a turn (`musik_ducking:`, optional)

If music plays in the room of the main microphone, it can be turned down while
a turn runs: from the wake word through the reply, follow-ups and clarifying
questions, until the assistant is idle again. The other side is a small REST
API of the music system with leases (here: a bridge in front of Lyrion Music
Server):

```
POST {url}/api/v1/rooms/{raum}/duck    {"source", "lease_id"?, "level"?, "timeout_s"?}
     -> {"ducked": true, "lease_id": "…", "renewed"?}  or  {"ducked": false, "reason": "…"}
POST {url}/api/v1/rooms/{raum}/unduck  {"source"}
```

```yaml
musik_ducking:
  enabled: true
  url: http://music-bridge.local:8765
  token_file: ~/music-bridge-token.txt   # Bearer token; not in config.yaml
  raum: livingroom                       # room of the main microphone
```

The calls run in their own thread and never hold up the voice pipeline; if
the bridge is unreachable, this is logged once. The music system restores the
volume by itself after `timeout_s` (30 s) without a new `duck`, so a longer
turn renews every 15 s, but only if the first `duck` actually lowered
something. Otherwise the assistant would duck music it has just started in
this very turn. A turn from a satellite (phone) ducks only the satellite's own
music room (`satelliten[].musik_raum`, e.g. a player app on the phone); without
one it ducks nothing. The phone's own audio ducking did not reach such a player
in our test, and recordings ran into the 30 s cap under the music.
If a turn started the music (nothing played when the wake word came, something plays now), no follow-up window opens: it would listen straight into the music. Anyone who wants more says the wake word, which ducks at once.
Announcements from outside a turn (`voice_speak_text`) duck the music while
they play, unless they go to the phone. Kitchen timers deliberately don't:
neither the ringing nor "the timer has expired".
Announcements the brain makes during its own turn (`voice_speak_text` while it
is still working) play right away instead of waiting for the turn to end, and
are ducked like the reply; a barge-in drops them along with the turn. System
announcements (timer, microphone) still wait until the assistant is idle.
While the brain is thinking and the assistant says nothing, the music comes
back up after 4 s and is ducked again for the next sentence of the answer:
ducking is only needed for the recording and for our own output. "One
moment" phrases while it thinks play over the music, undimmed. The price:
a "stop" during that pause has to compete with the music. Renewals carry the
assistant's own `lease_id`, and the release goes by `source`: a lost reply or
a restart of the bridge in the middle of a turn then leaves no orphaned lease
behind. A bridge should also keep its ducking state (previous volume, leases)
across a restart; otherwise the next renewal looks like a first `duck`, and
the ducked volume is "restored" at the end.

### Simple music commands without the brain (`musik_ducking.befehle`, optional)

"Stop the music", "pause", "music on", "next song", "louder", "quieter" are
read by a fixed recognizer (`services/musik_parser.py`, no model; German
patterns, replace them for another language) and sent straight to the
bridge: `POST {url}/api/v1/rooms/{raum}/control {"action", "source"}`. Over
the brain the same sentence took 13–29 s. The recognizer is strict: the word
"music"/"song" must be in the sentence (except a bare "pause"), exactly one
action, no negation, no question. Only in the first turn after the wake word,
never on a satellite. If nothing plays in the main microphone's room but music
plays in exactly one other room, "stop" and "pause" act there. Anything else
the bridge declines (several rooms playing, nothing to resume) goes to the
brain unchanged.
Measure changes with `tools/musik_parser_test.py` (FALSE must stay 0).

## Mute the microphone for a while (`mikro:`, optional)

For visitors, or while you play recordings at the computer that must not
trigger the assistant: "Gaston, stell dich taub" ("play deaf") switches the
XVF3800's mute (the `Microphone Mute` switch of the ESPHome firmware;
`mode: respeaker` only). **Always with a time limit unless asked otherwise**
(`standard_minuten`, default 120; "for half an hour" in the sentence changes
it, "until I switch you back on" removes it): a forgotten mute leaves the
assistant silently dead, and nobody notices until they need it. When the
limit runs out, the assistant says so and listens again. The state survives a
restart (`mikro.json`), because the mute sits in the device. The button on the
device is respected and only logged.

Ways in, all through one class (`services/mikro_stumm.py`):
- Voice, a fixed recognizer (`services/mikro_parser.py`, German patterns).
  Switching back on by voice only works from a satellite (phone), the muted
  main microphone cannot hear it.
- MQTT (`mqtt_host`, `mqtt_topic`): `{"action": ...}` toggles, so the topic
  of a zigbee2mqtt button works directly, or a home-automation flow sends
  `{"stumm": true|false|"umschalten", "minuten": n, "ansage": false}`.
- `POST /mikro` on the local speak server, and the brain's MCP tool `mikro`.

Every switch with its source is in `~/.openclaw/workspace/mikro.log`.

## Wake-word level gate (`wake_rms_min`)

Besides the score gate, there is an optional **level gate**: the RMS of the
loudest 300 ms window in the wake-ring buffer must clear a threshold, or the
trigger does not fire — even when the score says yes. Its purpose is to block
**soft false triggers** (TV, keyboard, distant talk) that slip past the score
gate because the model scores high on that particular sound.

- Off by default (`wake_rms_min: 0.0`). Leave the entry out and the profile
  behaves exactly as before. Deliberately a separate parameter, not
  `vad_voice_rms_min` (which is already in use for VAD/endpointing).
- The threshold belongs in the **profile**, not in the bundle's
  `manifest.yaml`: it depends on microphone and gain, not on the wake word.

**Finding your own value** (three steps, ~10 minutes):

```bash
# 1. Record guided takes — ALL styles, especially soft/distant/turned-away:
ow-venv/bin/python -m wakeword_studio record --speaker <name>
# 2. Get a threshold suggestion from those takes alone (no daily archive needed):
ow-venv/bin/python -m tools.wake_rms_replay --nur-studio
# 3. Put the suggested value in the profile, then restart the service:
#      wake_rms_min: <value>
systemctl --user restart openclaw-voice-assist.service
```

The `--nur-studio` mode proposes `round(lowest take × 0.7)` and warns if the
difficult styles (soft, distant, turned-away, casual) are missing — without
them every proposal comes out **too high** and costs you soft calls later. It
delivers a safe lower bound, **not** an effectiveness figure: without a daily
archive it cannot say how many false triggers the threshold blocks. Once you
have one, the full run is the better source:

```bash
ow-venv/bin/python -m tools.wake_rms_replay     # with archive: recall + precision
```

> **Example, not a preset.** Our installation runs at `wake_rms_min: 200`
> on a ReSpeaker mic with ×4 gain. It started at 300, was raised to 400 on
> evidence (88 genuine calls + 20 ear-checked false triggers, see below), and
> lowered to 200 once a second check after the trigger took over the false
> triggers: at 400 the gate then blocked mostly quiet genuine calls (8 in three
> weeks, against 2 non-calls the second check would have let through).
> `wake_rms_replay` does not model that second check. **Absolute RMS
> values are tied to your microphone and amplification.** Copy our number onto
> different hardware and you lose either every call (gain lower) or block
> nothing (gain higher). Measure your own.

**Signs the threshold is wrong:** calls blocked by the gate are archived as
near-misses with `failed_on: "min_rms"` in `~/.openclaw/workspace/wake_events.log`.
If intended calls pile up there, the threshold is too high for the current
gain. The same signal also flags a hardware/gain change — revisit the value.

**Re-check after a few weeks; that same log decides it.** If the gate has
blocked a good number of streaks and *none* of them was a call you meant,
while false triggers keep getting through, the threshold is too low for your
room — re-run the sweep and take the next step up. Ours went 300 → 400 that
way: 16 blocked streaks in 20 days, not one of them a genuine call. Two things
to stay honest about when you do this:

- **Name the price.** Above some value it starts costing real calls. For us 350
  and 400 cost the same single call, but 400 blocked twice as many false
  triggers, and 450 cost six — so 400 was the knee, not a preference.
- **An absolute threshold cannot fit both ends of the day.** Our loudest false
  trigger measured 1691, the genuine call we gave up measured 336. A level
  gate buys you the quiet false triggers and nothing more; the loud ones are a
  model problem, not a threshold problem.

**Keep your labelled clips — the archive deletes itself, your labels don't.**
`triggers/` is pruned after 30 days at service start, while the labels in
`wake_review.jsonl` live on. When the audio goes, those labels silently stop
counting and the sweep quietly measures a smaller set. It cost us six
ear-checked false triggers before we noticed:

```bash
ow-venv/bin/python -m tools.wake_corpus sichern   # copy labelled clips out of the pruned dir
ow-venv/bin/python -m tools.wake_corpus bilanz    # what is secured, and which labels lost their audio
ow-venv/bin/python -m tools.wake_corpus messen    # score the current bundle against that corpus
```

**Does the gate lose calls nobody repeats? (`nearmiss_shadow`, optional)**
A near-miss followed by a trigger within seconds is a lost call — the user
said it again. A user who doesn't repeat never shows up that way, and the
near-miss clip itself ends at the wake word: the STT gets one isolated word
and guesses. With `nearmiss_shadow: true` the assistant quietly keeps
recording for 6 s after every near-miss (`*_nearmiss_folge.wav` next to the
clip) and writes the STT result and the actuator's gate question to
`nearmiss_shadow.jsonl` — only while no turn is running, without touching the
Speaches cooldown, and without ever executing anything. **It is a provisional
estimate, not a label:** every line carries `"status": "vorlaeufig"`
(provisional), and `wake_triage` does not read the file. Whether STT plus
"does the speaker want to switch something?" recognises real calls (questions
meant for the brain slip through) still has to be measured against clips you
have listened to.

**And calls that never even became a near-miss? (`rewind`, optional)**
Near-miss and shadow recording only see calls where the model at least
brushed the threshold. A call nothing reacts to leaves no trace. The rewind
buffer therefore keeps the last minutes of microphone audio **and every
score** in RAM and saves them on two occasions: the seconds before every
trigger (if you get through after failed attempts, they are in there) and the
whole buffer on a manual marker — for us a Zigbee button via MQTT, pressed a
few seconds after "it didn't react". Next to each WAV sits a JSON file with
the score trace, states, level per second and gaps in the microphone stream.
It shows why the call failed: score near 0 (model), just below the threshold
(threshold), or a gap (the microphone was deaf — not a model problem). Again:
provisional, for listening, not a label. **Privacy:** the pre-trigger save
regularly stores room conversation; agree on it with the people who live
there.

## Stricter in a noisy room (`umgebung:`, optional)

A level gate can only block quiet false triggers. The expensive ones come from
a running TV or a full room: loud, and the model scores them just as high as a
real call (0.94–0.98). They differ in duration: a TV false trigger mostly
lasts 2–3 frames above the threshold, a real call 3–12. And people behave
differently in noise anyway: whoever wants to talk to the assistant mutes the
TV or asks for quiet first, just as with commercial speakers.

So in a loud room the trigger becomes stricter:

- **Quiet level, learned:** the lower tenth of the per-minute medians over the
  last 24 h (RMS of 300 ms windows while idle). One value per room and
  microphone, learned instead of configured, so it adapts to the gain. It
  survives restarts (`umgebung.json` in the workspace). Exact zeros (a muted
  microphone) do not count as quiet.
- **Room level, sliding:** median of the last 30 s, without the last 3 s
  (that is where the wake word itself is).
- **Loud** = room ≥ `laut_faktor` × quiet (4). Then a trigger needs at least
  `streng_min_hits` frames (4), **unless** the wake word is at least
  `nah_faktor` × the room (6): the caller standing next to the microphone gets
  through.

```yaml
    umgebung:
      enabled: true
      scharf: true          # false: measure and log only, never block
      laut_faktor: 4.0
      streng_min_hits: 4
      nah_faktor: 6.0
      followup_im_laerm: true   # false: no follow-up window when the room was loud
```

With `followup_im_laerm: false` the follow-up window is skipped whenever the
room was loud before the call (same rule). In a busy workshop the window
otherwise records the people talking around the microphone and sends that to
the brain; whoever still wants something says the wake word again. Phone
satellites are not affected (their own microphone). Leave it on in a living
room: at home the loud follow-ups we found were real answers.

Every trigger and near-miss carries the field `umgebung` in
`wake_events.log`; a blocked streak is a near-miss with
`failed_on: "umgebung"`. Because both levels are relative, the rule is far less
tied to your microphone gain than `wake_rms_min`.

> **Where the numbers come from, and what they did.** The factors were found
> on the same data they were first checked against (345 triggers, rough
> labels), so we ran the rule as a logged experiment. Eleven days later
> (2026-10-17 to 10-27): 18 streaks blocked in noise, 11 of them noise/TV,
> 3 genuine calls (2 of those came through when repeated a few seconds later),
> 4 unclear or unlabelled. 72 triggers in noise got through, 63 genuine. In
> daily use the TV practically stopped triggering; with music you have to call
> a bit louder. Example, not a preset: check the near-misses in your own log.

**Ending the recording in machine noise (`vad_silero`, optional, needs
`umgebung:`).** A recording ends after a pause in speech, and "speech" is
decided per chunk by WebRTC-VAD (plus `vad_voice_rms_min`). Steady broadband
noise at a high level — fans, a laser cutter, a workshop — fools it even on
its strictest setting: in our maker space 80–100 % of the chunks counted as
speech, the pause never came, and recordings ran to the 30 s ceiling. With
`vad_silero: true` WebRTC still decides, but Silero-VAD (small ONNX model,
`models/silero_vad/`, MIT) may object — **only** for chunks quieter than
`vad_silero_faktor` × the room level before the call (`umgebung`). Loud, close
speech is never overruled; Silero alone was too strict (it cut off a quiet
"stop, stop" and the end of a command at home). Without a room level the old
rule applies.

```yaml
    vad_silero: true
    vad_silero_schwelle: 0.3   # Silero probability below which it objects
    vad_silero_faktor: 2.0     # ... but only below this × room level
    followup_archivieren: true # also archive follow-up recordings (for replays)
```

`endpoint.log` then carries `vad_raum`, `silero_ueberstimmt_s` and
`vad_alt_ende_s` (when the old rule would have ended — `null` if not yet);
on a ReSpeaker with our firmware also `dsp_sprachenergie` (the XVF3800's own
speech energy, 2 s maxima, log only). Measured against the archive (dialog
endpointing, words compared via STT up to each cut): at home 12 of 483
recordings ended earlier, no word lost; in the maker space the two
laser-cutter recordings ended after 10.2 s and 3.8 s instead of 30 s, losing
only the room conversation after the question. Cost on a Raspberry Pi 4:
about 5 % of one core while recording. Example, not a preset — replay your own
archive (`tools/endpoint_replay.py --dialog --silero`).

**Checking after the trigger (`wake_pruefung:`, a gate since 2026-11)**
Retraining alone did not get the model reliably under our false-trigger
budget: two training runs on the same data differed by a factor of 2.5. The
idea: let the model hear generously and sort false triggers out afterwards,
in a second step. For every trigger the first STT stage (Qwen3-ASR) gets the
3-second wake clip **without context** (given the wake word as context, it
writes it even where nobody said it) and is asked how likely a word there
*starts* with the wake word's onset (`anfang`, e.g. "Gast" for "Gaston"): the
grammar forces the onset at every word boundary, the log probability before the
grammar is the measure. Only the onset, because the STT often hears a genuine
call as a different word with the same beginning. Below `anfang_grenze` the
trigger becomes a near-miss (`failed_on: "anfang"`) and the turn never starts;
the recording keeps running meanwhile, only "Yes?" and the end of the
recording wait for the verdict (median ~0.4 s). If the STT fails or takes
longer than 2 s, the trigger passes: a dead service must not cost calls.
Measured on two different wake words with the same threshold −6.5: genuine
calls were all ≥ −5.05 and −3.6, false triggers all ≤ −8.2 and −8.3. A
probability does not depend on the word, which is why the threshold carried
over. **`anfang: auto`** derives the onset per wake word from its bundle
manifest (`text_erkennung.anfang`, otherwise the first four letters of the
longest word of `display`); built-in openWakeWord models get no onset and are
not checked. What it cannot catch: someone actually saying the name in
conversation. Before switching it on for your own word, run the measure over
your archived wake clips and look for the gap. `schranke: false` logs only
(`wake_pruefung.jsonl`).

## Cancelling a turn while it runs (`barge_in`, optional)

A false wake-word trigger is not the expensive part. The expensive part is
what follows it: the assistant repeats what it thinks it heard, the language
model starts working, and whatever that model decides to do, it does. Until
now there was exactly one way out — a stop word **inside the recording**,
checked against the transcript. Once the recording had ended, the turn ran to
completion.

That gap got wider the moment the spoken acknowledgement ("Yes?") stopped
being played for single-sentence commands: without that audible cue, a false
trigger is often noticed only when the assistant is already answering.

With `barge_in` enabled, the wake word is also listened for **while the
assistant itself holds the floor**. Saying "stop <wake word>" then aborts the
running turn:

- playback stops mid-sentence,
- the heartbeat phrases stop,
- the HTTP connection to the backend is closed, which **cancels the agent run
  server-side** (documented behaviour of `/v1/responses`: disconnecting the
  client cancels the run),
- nothing is mirrored to the chat, no follow-up round is started,
- and optionally a short system note goes into the same session, so the model
  sees the abort in its history instead of treating the next turn as a
  continuation.

The stop word itself is **not** matched on the wake word event — it is matched
on the transcript afterwards. The trigger fires on the wake word, and the
"stop" you said just before it sits in the pre-roll buffer. That is why both
"stop <wake word>" and "<wake word>, stop" work. We first treated a barge-in
*without* a recognised stop word as a new request (the classic interruption).
In practice that backfired: on the short clip after the trigger the STT often
misses the stop word ("Staubgastur", "Gast hoch"), so each of those became a
new turn that had to be cancelled again — four times in a row, while people
kept saying "stop" and others in the room kept talking. Among 25 barge-ins in
our log not one was a genuine new request. So a barge-in now **only cancels**;
whoever wants something else calls the wake word again after the abort tone.
The transcript still decides whether there is a spoken "okay" and a
false-trigger label (only if a stop word is in it).

```yaml
profiles:
  yourprofile:
    barge_in:
      enabled: true
      # Listen while the assistant itself is speaking? See the warning below.
      while_speaking: false
      # Falling two-tone + brief red LED the moment the abort fires.
      beep: true
      # Level gate for the abort. Omit it and the profile's wake_rms_min applies.
      rms_min: 400
      # Short spoken confirmation after an abort. Empty string = silent.
      ack: "Okay."
      # Post a system note about the abort into the same session.
      notify_brain: true
      # Optional: a dedicated bundle for the abort. Omit it and the profile's
      # own wake words are used.
      wakewords:
        - bundle: stopp_gaston
          min_hits: 2
```

> **Measure whether your assistant recognises its own voice before setting
> `while_speaking: true`.** This is not a theoretical risk, and the two numbers
> below are far apart:
>
> ```bash
> ow-venv/bin/python -m tools.bargein_echo_test digital --wiederholungen 5
> ow-venv/bin/python -m tools.bargein_echo_test akustisch --wiederholungen 3
> ```
>
> | run | self-triggers | highest score |
> |---|---|---|
> | `digital` — pure TTS signal, no room, no echo cancellation | **5 of 40** | **0.97** |
> | `akustisch` — real speaker → echo cancellation → real mic | **0 of 24** | **0.07** |
>
> Digitally the finding is structural: a wake-word model trained on synthetic
> voices recognises the *synthetic voice your assistant speaks with* — that
> voice sits inside its training distribution. It hit all three gate paths and
> four different sentences, including a thinking phrase with no wake word in
> it at all. So it is not merely the confirmation repeating the transcript.
>
> Acoustically, the same material dropped to 0.07 on our hardware: echo
> cancellation takes away not just level but the wake-word character of the
> signal. That is why **the default is `while_speaking: false`** while our own
> installation runs `true` — the good number depends entirely on having echo
> cancellation in the audio path (for the ReSpeaker: only with
> `use_speaker: true`, where the XVF3800 has the loudspeaker reference). Route
> playback through a plain ALSA speaker instead and the digital number is the
> one that applies.
>
> With `while_speaking: false`, self-abortion is structurally impossible — it
> only listens while nothing is being said — and the abort still covers the
> thinking and waiting phase, the one that lasts seconds to minutes. Re-measure
> after changing voice, volume, model or audio hardware.

**Make the abort perceptible.** The only signal that an abort landed is
otherwise the voice stopping mid-sentence, and that is not enough: in our first
live test the following recording ran for 18 seconds with no further cue. Two
things fix that, and they acknowledge different facts:

- `beep` plays a short **falling two-tone** the moment the abort fires, plus a
  brief red LED. It says "I stopped mid-sentence and I am listening now", and it
  arrives immediately — no waiting for speech recognition, which takes about a
  second.
- `ack` is spoken afterwards and only when a stop word was actually found in
  the transcript. It says "I understood that as an abort".

Deliberately a beep and not speech for the first one: the moment the user is
waiting for an answer to "did that land?" is exactly the second your TTS needs.
Make it clearly different from whatever sound you use for "I'm listening" —
ours is a single *rising* tone, the abort is a *falling* pair.

**Keep the recording after an abort short.** A barge-in is said in one breath —
a stop word, or a brief new request; nobody pauses to think there. With our
normal dialog endpointing (2 s trailing silence, 30 s ceiling) the recording
after the abort stayed open for 18.2 seconds and picked up a *bystander's*
question, which was then answered as a new request. Command endpointing (1 s,
8 s) is the right setting for this state.

**And end it when nothing follows the trigger.** "Stop Gaston" and even a fast
"Gaston stop" are complete *before* the wake word fires, so the stop word sits
entirely in the pre-roll — which the VAD never sees. "End after silence that
follows speech" then waits for speech that never comes: in all three aborts in
our archive the recording stayed open (LED still showing "listening") until the
user said "stop" again. Our rule: after a barge-in, if one trailing-silence
length passes with no speech, the recording ends as a plain abort and is
**never** sent on as a request. Don't instead count the pre-roll as speech and
let STT decide: on such a short clip it missed the stop word in one of three
cases ("Gastvorstellung."), which would then have gone to the brain as a new
request. Measure it with `tools/endpoint_replay.py --bargein`.

**If you build something like this: re-check the abort flag after acquiring your
audio lock.** Our first live abort still spoke one sentence, because that
sentence had already passed the abort check and was then blocked on the playback
lock held by the confirmation still being read out. When the confirmation broke
off correctly, it released the lock — and the waiting sentence went ahead with a
stale check. The abort had not prevented the answer, only delayed it. One
sentence is enough to make the whole feature feel broken.

**What an abort cannot do:** a switching command handled by the voice actuator
is already executed about half a second after the recording ends. No spoken
"stop" beats that. Stopping the speech does not un-switch the light. Barge-in
protects you from the language model, not from a lamp.

Every abort and every near-miss is logged to `wake_events.log`
(`result: "bargein"` / `"bargein_nearmiss"`) with its own audio clip, so the
gate can be swept offline like the wake word itself.

## Voice actuator (optional)

Switching commands like "turn on the kitchen light" normally take the same road
as any other question: through the language model in the backend. That takes
seconds. The voice actuator intercepts them right after speech recognition and
runs them locally — measured at **about 0.5 seconds** instead of several.

```
STT text → small LLM forms ONE JSON intent → POST /intent to your home
           automation → its reply text is read out verbatim
```

If the sentence is not a switching command, everything continues to the backend
as before. Same if the small model is unavailable — the actuator is a shortcut,
never a bottleneck.

**Only a direct call reaches the actuator.** A sentence spoken after the wake
word or in answer to the actuator's own clarifying question may switch things.
A barge-in may not — it exists to cancel, not to switch. Neither may a
follow-up round after a backend reply —
the microphone is open without a wake word, the person is talking to the
backend, and the small model readily reads a misheard sentence as a command
("block the whole calendar" came out of speech recognition as gibberish and
was executed as "start the blind stop"). Those sentences go to the backend,
which can still switch through the MCP path below.

**One clarifying question, then the backend.** If a command is not safely
executable (unknown target, group not named in the sentence, …), the actuator
asks once. If the answer is not safe either, the backend decides — with both
sentences and the reason as a hint (`locale.unklar_hinweis`), instead of the
user starting over with the wake word. Reason: "set the right kitchen blind to
seventy percent" was rejected twice (the model picked the group of both
blinds, the group rule stopped it), while the backend later got even a garbled
version right. The cost is a few seconds in exactly these cases.

**Optional gate question (`actuator.tor_enabled`).** The classifier has to
commit to one target even when none is meant. With the gate on, the same small
model first answers only "does the speaker want to switch something? yes/no";
anything but yes goes to the backend. On our 182 test sentences (including
real turns) this took wrong switches from 3 to 0, at the cost of 16 of 86
commands taking the slow path through the backend. The model's probability
for "yes" is logged but does not decide — for a small LLM it is not
calibrated. The prompt is German and installation-specific
(`actuator.tor_prompt`); measure before you rely on it in your language.

**Optional second classifier: Laya (`actuator.laya_url`, `actuator.klassifikator`).**
[Laya](https://github.com/NandhaKishorM/laya) is an encoder with a decision
head (no text) that answers gate, target and action in one pass via
`laya-serve`; a simple parser reads the value from the sentence. Its result
goes through the same check (`verdict()`) as the small LLM's.
`klassifikator` sets who decides (`gemma`, the default, or `laya`); the other
one judges in the shadow, never switches, and is logged next to it in
`actuator_schatten.log` — so a candidate is measured on real sentences before
it is allowed to decide. If Laya decides and does not answer (service
stopped, timeout `laya_timeout`), the LLM decides in the same turn. With
`laya_rueckfrage` (on by default) the assistant asks back when Laya sees an
intent to switch but no device — instead of handing the sentence to a backend
that would have to guess. Laya is not usable without fine-tuning: it is
trained on sentences generated from your own capabilities
(`tools/tor_trainset.py`, `tools/laya_aktuator_train.py`, separate venv with
torch; procedure and pitfalls in `LAYA_TRAINING.md`). A checkpoint belongs to
exactly one target list; when targets change, retrain. Nothing fails when you
forget — Laya just answers worse. So the `laya-serve` wrapper reports the
checkpoint's capabilities version in `/health`, the assistant compares it with
the live version after every refresh and reports a mismatch (Telegram, the
watcher's chat), and `tools/laya_nachtraining.py` (systemd timer, nightly)
retrains on a mismatch: two seeds, measured against the test set next to the
running checkpoint, switched only if its wrong actions do no more harm and the
smoke test after the switch reproduces the numbers. Every wrong action counts
1 unless `testsets/schaden.json` assigns points per target, action or device
type (a TV switched off by mistake is worse than a wrong light; format in
`tools/laya_schaden.py`). The points only choose the model, they never affect
switching. The generator's
templates are German.

**Keep the model's output short.** The classifier answers in compact JSON,
enforced by a GBNF grammar. With a JSON schema alone the model was free to
indent — 52 tokens instead of 29, twice the latency, no extra information.
Generating tokens is where the time goes, so on slow hardware (we run the
classifier on an integrated GPU) this decides whether the shortcut is still
short.

**The assistant only contains the speech side.** You provide the executing side
yourself: two HTTP endpoints, `GET /capabilities` (what may be switched) and
`POST /intent` (do it). What you build them with is up to you — Node-RED, Home
Assistant, openHAB or a fifty-line script.

**→ [`ACTUATOR_INTERFACE.md`](ACTUATOR_INTERFACE.md)** (German) describes the
contract in full, including the reasoning behind every design decision, a
working minimal implementation in Flask and an acceptance check via `curl`.

The device vocabulary is **not** maintained in the assistant: schema and prompt
for the small model are generated at runtime from `/capabilities`. Adding a new
device there is enough — it becomes speakable immediately, without a restart and
without touching the prompt.

**Two commands in one sentence** ("turn on the evening light and close the
living-room blind"): the small model forms one intent per sentence and mixed
target and action of the two halves ("kitchen light off and the hall light
on" → hall light **off**). `services/aktuator_und.py` therefore splits such
sentences beforehand, rule-based without a model, at "und" (and), commas and
sentence ends, and classifies each part on its own. "table light and sofa
light off" becomes two parts with the same action. Switching happens only if
**all** parts are executable; otherwise the whole sentence goes to the brain
(also for "if", "not" or a time). The word lists are German; replace them for
another language. Measured with `tools/aktuator_und_test.py` (sentences glued
from your own labelled set plus hand-written ones); FALSE and "half" (only one
part switched) must stay 0.

### The same path for the brain (MCP)

The actuator only handles what it recognises as a switching command with
confidence. Everything else goes to the large model — including sentences that
*were* meant to switch something, just phrased in a way the actuator could not
place. Without a path of its own, the large model then reaches for the raw home
automation API: no target whitelist, no value check, no confirmation. That is
exactly how the 2026-08-01 incident behind this section happened — a misheard
device name was guessed at, and every shutter in the house moved.

`voice_assistant/mcp_actuator.py` is a stdio MCP server that gives the large
model the same guarded interface, with two tools:

| Tool | Effect |
|---|---|
| `haus_ziele()` | Every target with names, permitted actions, value range, `kosten`, `reversibel` — a **closed vocabulary** |
| `haus_schalten(ziel, aktion, …)` | `POST /intent`, response envelope passed through unchanged |

There is deliberately **no** free-text tool: the whole point is that a device
name absent from `haus_ziele()` does not exist — rather than being guessed at.

One rule belongs in the large model's tool instructions, because it will not
arrive on its own: **if an entry from `namen` appears verbatim in the
sentence, that is the target** — do not reinterpret it by word meaning as a
larger group. A large model reads meaning, not names. With an everyday group
"all shutters" (deliberately excluding the children's rooms) next to a group
"shutters in the whole house", it picks the complete set for "all shutters" —
literally, "all" does mean all. The confirmation prompt of the expensive
target does not catch this: it gets confirmed, and more moves than intended.
Seen in this installation five times in a row. The actuator's small model does
not have the problem; it matches names. And mind the examples in the
instructions themselves: a phrase like "confirmation for expensive targets,
e.g. all shutters" teaches exactly the wrong equation.

Requests carry their own `quelle`, so the executing side applies its gate just
as it does for the actuator, and reserving further `quelle` values for other
callers stays possible. Every call is appended to the same log file as the
actuator turns — otherwise the large model's switching would be invisible,
which is precisely why nobody noticed the incident.

The actuator is enabled per profile; without the block it stays off:

```yaml
    actuator:
      enabled: true
      base_url: "http://<home-automation>:1880/voiceact"
      llm_url:  "http://localhost:8090/v1/chat/completions"
      mqtt_host: ""          # optional: instant notification on changes;
                             # empty = polling every 10 min only
```

The local model is expected to be a small instruction-following LLM behind an
OpenAI-compatible API (tested: Gemma-4-E2B-Q4 via llama.cpp). The request
carries a GBNF grammar (llama.cpp's `grammar` field), generated from the target
list on every refresh: the model can only produce compact JSON with a known
target id, verb and unit. `response_format: json_schema` was used before; it
left the model free to indent, which doubled the tokens and the latency. The
grammar deliberately does *not* restrict the actions per target: for gibberish
the model often picks an invalid combination, which the verdict step catches.
The closed form of the intent is half the safety, the executing side checks
the other half.

The token for the endpoints lives in `voiceact-token.txt` in the project
directory (gitignored) and is sent as the `X-Actuator-Token` header.

**The classifier prompt is German by default — and replaceable.** It is the
only language-dependent part of this project. Set `actuator.system_prompt` in
your profile to run it in English (or any other language); the code itself
contains no fixed target id and no device word. Target list, contrast examples
and the rule for device plurals without a room are generated from
`/capabilities` on every refresh and substituted into the placeholders
`{ziel_liste}`, `{kontrast}` and `{gruppen_regel}`. See
`config.example.yaml` for the full set of keys.

**If you replace the prompt, measure it.** `tools/actuator_grammar_test.py`
runs a fixed suite against the real `classify()` path and prints the
capabilities version it was measured against — a score is only ever valid for
one version of your device list. Two findings from our own measurements that
appear to be language-independent: fewer few-shot examples beat more, and the
plural rule only takes effect when placed *after* the target list, never
before it. Translate the test sentences along with the prompt.

Turns handled by the actuator itself are never seen by the backend — they are
written as JSONL to `<workspace>/actuator_turns.log` instead.

### Habits instead of a clarifying question (`gewohnheiten:`, optional, experimental)

"Blinds up" without a room is ambiguous, and the actuator asks back. In the
morning, though, it usually means the same group every day. With a
`gewohnheiten:` block the assistant looks the sentence up in a habits file
before asking: if the classifier found a command without a target (or a group
the sentence does not name), a word *starts* with a device word ("blinds",
not "kitchen blinds"), the action matches and the time lies in the habit's
window, the question is skipped. The sentence goes to the backend with a hint
(`locale.gewohnheit_hinweis`): which group was meant on how many of the last
days. The backend switches exactly that group, says which one, and may still
ask if something speaks against it.

```yaml
gewohnheiten:
  enabled: true
  datei: ~/path/to/habits.json   # written by whoever computes the habits
  min_konfidenz: 0.8             # share of days on which this group was meant
  min_tage: 10                   # at least this many days of data
  max_alter_tage: 10             # older file = no hint, question as before
  geraete:                       # device type -> word beginnings in the sentence
    rollo: ["blind", "shutter"]
```

The file is not computed here. In our installation another agent derives it
from the switching history in the time-series database (schema
`hauswacht.gewohnheiten.v2`/`v3`, fields per habit: `geraetetyp`, `aktion`,
`gruppe`, `fenster_beginn`/`fenster_ende` with `fenster_tz`, `tage`,
`treffer`, `konfidenz`; see `voice_assistant/services/gewohnheiten.py`). Any
problem with the file (missing, broken, old, unknown schema) means no hint,
so the behaviour stays as before.

**A habit must not confirm itself.** When the backend switches because of a
hint, it sends `ziel_erschlossen: true` (target inferred, not spoken); the
executing side records it, and whoever computes the habits leaves those
switchings out of the group statistics (`ACTUATOR_INTERFACE.md`). The 0.8
threshold is an estimate, not a measurement: so far every habit we have seen
was at 1.0.

### Overseer (Stage 1 — read and report only)

Since the actuator bypasses the backend, nothing double-checks whether what
was said matches what was switched. The overseer closes that gap conservatively:
it checks each actuator turn and reports discrepancies — it does **not**
intervene, switch, or correct anything.

The semantic check uses an LLM (OpenAI-compatible API, like the actuator
itself). A short system prompt asks: does the transcript match the intent?
The LLM recognises subtler patterns that a regex heuristic would miss —
negations, restrictions, prepositions vs. actions („auf 10%" is a SET action,
not the OPEN action). See `voice_assistant/services/watcher.py`.

**House knowledge (optional, `haus_mcp_url`).** An overseer that does not
know the house invents it: ours "found" a room that does not exist and
explained misheard words with made-up meanings. If the home-automation side
offers an MCP server with a `haus_weltmodell` tool (people, rooms and what the
family calls them, which target is where, what house-specific targets mean),
the overseer fetches that world model and puts the whole of it into its
prompt — fetched by code, not by the model, because a model does not notice
that knowledge is missing. Before every check it asks only for the version
and reloads on change. Give the overseer its own token so the other side can
tell who is asking. Without `haus_mcp_url` the overseer behaves as before.
Measure prompt changes with `tools/argus_replay.py` (old vs. new prompt over
the logged turns; labels for past findings live in a private test set).

Additionally, a deterministic structural check runs without an LLM:

- **EXEC_DIFFERS** — the home automation executed a different target/action
  than the intent requested.
- **STATUS_PROBLEM** — the automation did not answer „ausgefuehrt" (rejected,
  unknown target, deferred). Archived but not sent to Telegram (too noisy).

**When it checks.** Not every turn immediately — once the classifier works
well, that mostly produces silence plus the occasional false alarm. Three
paths instead:

- **Immediately when the shadow disagrees**: if a second classifier runs in
  the shadow (`actuator.schatten`) and would have decided differently, the
  turn is checked right away. In our October data 5 of 7 overseer reports
  were on such turns, about 17 per month. Without a shadow this path is
  simply empty and everything goes to the daily run — so don't remove the
  shadow classifier just because the deciding one is good.
- **Immediately after a change of checkpoint or capabilities**, until
  `fenster` (default 20) executed turns are checked. If your classifier is
  retrained and switched automatically, this is the only place where
  someone looks at whether the new one behaves differently in real use.
- **Everything else once a day** at `tageszeit` (default 22:00), from a
  high-water mark in `actuator_turns.log`. A message only if something was
  found.

What this catches late: errors both classifiers share (a phrasing neither
was trained on). Those show up in the daily run.

On LLM errors (provider down, timeout) the turn stays open and the daily run
tries again; an outage is reported once a day, not once per turn. Timeout is
30s with one retry on network/timeout errors. Once a week (Sunday's daily
run) a short sign of life goes to the chat — otherwise silence means either
"all fine" or "the overseer is dead", and you can't tell which.

One-off CLI tool (reads the log, classifies, deduplicates):

```bash
ow-venv/bin/python -m tools.actuator_watch
ow-venv/bin/python -m tools.actuator_watch --seit 3   # last 3 days only
ow-venv/bin/python -m tools.actuator_watch --alles     # re-show seen ones
```

Background worker inside the assistant, reporting to a separate Telegram chat
(not the family voice chat):

```yaml
    watcher:
      enabled: true
      chat_id: "<telegram-chat-id>"   # separate group, not the voice mirror
      quiet_start: 1                   # no messages 01:00–07:00
      quiet_end: 7
      llm_url: "https://<provider>/v1/chat/completions"
      llm_model: "<model>"
      llm_api_key: "<api-key>"
      llm_timeout: 30
      haus_mcp_url: "http://<home-automation>/mcp"   # optional, world model
      haus_mcp_token: "<own-token>"                  # not the backend's token
      fenster: 20                     # turns checked at once after a model change
      tageszeit: 22                   # daily run, hour of day
```

Only `LLM_MISMATCH` and `EXEC_DIFFERS` are sent to Telegram; during quiet
hours nothing is checked immediately, the daily run picks those turns up. Stage 1 is deliberately conservative —
the most expensive mistake the overseer could make is a *hallucinated*
correction, physically in the house, possibly at night. Later stages
(group completion, proactive follow-up on objective signals) build on this
once stage 1 has proven reliable over weeks.

## Kitchen timer (optional, `timer:`)

"Gaston, Nudeltimer eight minutes": the assistant owns the timers
(`services/kuechentimer.py`, state in `~/.openclaw/workspace/timer.json`,
survives restarts). Displaying and ringing are done by **sinks**: any HTTP
endpoint that fulfils the contract in **`TIMER_INTERFACE.md`** (a wall
tablet, a kiosk monitor, an ESP display). If no sink confirms that it is
ringing, the assistant's own speaker rings.

```yaml
    timer:
      enabled: true
      klingeln: 3              # rings per expiry (default; per timer by voice)
      klingel_abstand_s: 5
      nachlauf_faktor: 2       # expired timers stay visible for runtime × factor,
      nachlauf_min_s: 300      #   at least this long
      nachlauf_max_s: 1800     #   at most this long
      ansage: true             # "Nudel-Timer ist abgelaufen." on the speaker
      lautsprecher_rueckfall: true
      senken:
        - name: kitchen
          url: "http://<host>:<port>/api/timer"
```

Deliberate differences from the usual smart-speaker timer:

- **It stops ringing by itself** after `klingeln` rings, like any kitchen
  timer. "Stop" only ends the ringing early, and the timer stays visible.
- **It keeps counting after expiry**, shown in a different colour
  ("Nudel −2:30"), for twice its runtime, clamped to 5–30 minutes (an egg
  timer does not need to stand there red for half an hour).
- A new unnamed timer replaces the old unnamed one. "Delete the timer"
  without a name asks back when several exist.

Two inputs: a **fixed parser** (`services/timer_parser.py`, no model) runs
before the actuator, with the same restrictions (first turn only, never a
follow-up or barge-in). What it cannot read unambiguously goes to the brain,
which has the MCP tool `kuechentimer` (same server as `haus_schalten`).
The parser is German, like the actuator prompt. Measure changes with
`tools/timer_parser_test.py`: FALSCH must stay 0. On recorded kitchen
sentences, 31 of 40 commands took the fast path, and all misses were STT
mishearing "Timer".

**Timer hint for the brain.** If the parser passes a spoken sentence on but it
mentions "Timer"/"Eieruhr" or a duration ("twelve minutes", not a time of
day), the assistant appends `locale.timer_hinweis` to it: if a kitchen timer
is meant, use `kuechentimer`; only that one rings in the house, a cron job
(OpenClaw's `automations`) only shows up in the chat. Applies to the first
turn, follow-ups and phone satellites; chat messages never get it, since
someone writing in the chat may be anywhere and a chat reminder is the right
thing there. Without the hint the brain picked `automations` for a timer
question or a "let me know" sentence every time, and still said "the timer is
running": `automations` is described in OpenClaw's system prompt, the kitchen
timer sits behind `tool_search`. Deliberately not a rule in `AGENTS.md`: it
would apply to the chat too. Measured with `tools/timer_werkzeug_test.py`: 6/12
without, 18/18 with the hint (non-cooking reminders stayed with `automations`).
Weak spot: an ambiguous duration ("…for ten minutes", a misheard mute command)
becomes a kitchen timer.

## OpenClaw Integration

### Pronunciation list (optional, `aussprache:`)

Piper sends every word through espeak-ng's rules for the voice's language, so
loanwords and names come out wrong ("Sauce" as *Sau-ke*, "Andrew Jackson" as
*Andreef Jakson*); switching voices doesn't help, they all share that front end.
Piper reads text in `[[ … ]]` as phonemes, so the assistant replaces known
problem words right before synthesis (Telegram and the brain still see plain text):

1. **Base list from Wiktionary** (`data/aussprache/de_wiktionary.tsv`, ~19 000
   words, CC BY-SA): the German Wiktionary gives loanwords their *usual German*
   pronunciation — in a blind test that version won 4 of 6. Only words where
   espeak differs noticeably are kept; homographs (incl. across case, "Seine"
   the river vs. "seine"), function words and words under 4 letters are left
   out — measured on what the assistant actually said, without these rules the
   two most frequent words ("der", "Die") got wrong entries. IPA is mapped onto
   the symbols espeak itself produces, because that's all the voice ever heard
   (Wiktionary's ʁ, ̯, ʔ never occur in espeak output).
   Build it: `tools/aussprache_grundstock.py <dewiktionary dump>`.
2. **Cases are collected automatically**: spoken words that are neither in the
   list nor in the Wiktionary vocabulary (names, new anglicisms).
3. **Once there are enough (`min_faelle`, 50)**, a timer runs
   `tools/aussprache_ergaenzen.py`: any OpenAI-compatible LLM (`llm_url`,
   `llm_model`) proposes a German respelling and an IPA per word; each is
   synthesised and run back through STT, and only a version that brings the
   word back is kept — no listening needed. If today's pronunciation already
   comes back, no entry is made.
4. **Direct correction via the brain** (`voice_aussprache_setzen`): the user
   says how it should sound in German spelling ("*Sohße*"), it applies at once
   and a sample is spoken.

Generated entries stay private; `tools/aussprache_veroeffentlichen.py` copies
the public ones into `data/aussprache/de_ergaenzt.tsv` (with hard filters for
speaker names and device-name parts — the LLM's own "public" flag wasn't
reliable). Only for Piper voices; for another language add its list and
set `sprache`.

**English passages (`englisch: true`).** Most song titles and artists are
English, and no list can hold them all. So a German answer is scanned word by
word against two word lists (Debian `wamerican` and `wngerman` under
`/usr/share/dict`, `services/englisch.py`): a run of words found only in the
English list is English, words in both lists right next to it join in
("*Wind* of Change"), unknown words (names, deliberate misspellings) take
English from an English neighbour unless a German word sits next to them.
German function words that are also English ("den", "in") join only when
enclosed. Such a passage goes through espeak's English rules and is mapped onto
the German voice's sounds — it sounds like a German speaking English, which
for song titles is exactly right. Entries from `eigen`/`ergaenzt` still win;
the Wiktionary base list doesn't, it reads English words the German way.
Measured against a blind-labelled sample of our own music library
(`tools/musik_sprache_test.py`, details in its docstring): about 77 % right,
no German title that sounded worse.

**Speaches with piper-tts 1.3.0 (e.g. `speaches 0.9.0-rc.3`) needs a patch.**
There, text after a `[[ … ]]` block becomes a sentence of its own; when the
word ends the sentence, an empty sentence is left over and the voice turns it
into a loud noise (a "*hiss*" after the word, inaudible mid-sentence).
piper-tts 1.4.1 fixed this; for older versions the fix is
`patches/piper_voice.py` in [openclaw-voice-stack](https://github.com/jochen/openclaw-voice-stack),
mounted over `piper/voice.py` in the container.

```yaml
    aussprache:
      enabled: true
      sprache: de
      llm_url: http://<llm-host>:<port>   # optional; without it cases are only collected
      llm_model: <model>
      min_faelle: 50
      englisch: true                     # optional; English passages in English (German only)
```

### Service watchdog (optional, `dienstwaechter:`)

The fallback chains (STT stage after stage, Gemma instead of Laya) have a
downside: a dead service becomes **invisible**. Ours lost Qwen-STT and Laya for
15 hours — the containers were healthy inside, but their host port forwarding
had died — and every turn quietly ran on the next stage. Nobody noticed.

The watchdog checks `/health` of every service URL the profile uses (Speaches,
llama.cpp STT, classification LLM, Laya — taken from the profile, nothing
hard-coded) once a minute. A service that stays down past a grace period is
reported to the overseer's chat, and if a **local Podman container** publishes
that port, it is stopped and started again (a limited number of times, with a
gap between attempts); the result goes into the same message. Recovery is
reported too. Quiet hours: it heals but collects the messages.

```yaml
    dienstwaechter:
      enabled: true
      ruhe_units: [laya-nachtraining.service]   # planned downtime: no alarm, no healing
      # gnadenfrist: 180   intervall: 60   heilen: true   max_heilversuche: 3
      # dienste: [{name: "My service", url: "http://127.0.0.1:9000/health"}]
```

**If you run rootless Podman: never start a container from inside a systemd
unit with a plain `podman start`.** The port forwarder (`rootlessport`) stays
in the caller's cgroup, and when that unit ends, systemd kills it — the
container keeps running, its port is dead. That is exactly what happened to
us. `voice_assistant/services/container.py` starts containers in their own
transient scope (`systemd-run --user --scope`); use that.

### Session Key

`openclaw_session` determines which session voice requests land in. For voice and Telegram chat to share context, this key must match the Telegram session key.

Find it in the OpenClaw dashboard under **Sessions** or in:
```
~/.openclaw/agents/main/sessions/sessions.json
```

Typical format: `agent:main:telegram:group:-1003XXXXXXXXX`

The script sets the HTTP header `x-openclaw-session-key`. Without it, OpenClaw creates a separate `openresponses-user:` namespace and voice turns are isolated from chat history.

### Voice instruction (`instructions`)

Every voice turn carries a standing rule for the voice channel (`locale.openclaw_voice_instruction`, default in `config.py`: spoken style, numbers written out, progress via `voice_speak_text`, `NO_FOLLOWUP`). It goes in the request's `instructions` field, which the gateway merges into the system prompt of that one turn. The `input` holds only what belongs to this recording: the transcript with `🎤 [Sprecher: …]`, the mood measurement and recording notes, plus a one-line reminder (`locale.openclaw_voice_erinnerung`, "will be read aloud: plain prose, no lists"). Without that reminder the rule in the system prompt alone was measurably weaker: the agent wrote numbered lists, which text-to-speech reads as "first … second …" (`tools/voice_instruction_test.py`).

Until 2026-10-24 the rule was appended to the transcript. To OpenClaw that is user text: it was stored in the session history with every voice message, indexed by memory search, and read by dreaming as conversation content. Example names from the rule then turned up as "lasting truths" in the dream diary. Turns on the shared Telegram session no longer see the voice rules either. If your gateway does not support `instructions`, set `openclaw_instructions: false` in the profile to get the old behaviour.

Keep examples in that rule generic and put the steps for a single tool in that tool's own description. OpenClaw loads tool descriptions on demand, though: the agent sees only the tool's name in its list. With the voice tools that was not enough. Without a pointer in the rule ("to enrol a voice, first read the description of `voice_enroll_speaker`") the agent never fetched the description and skipped the training sentence.

An unknown speaker may enrol a voice under a **new** name (whoever is enrolled for the first time is always unknown). Replacing an **existing** reference requires a recognised speaker, and the enrolment server checks that itself against `current_speaker.json`. Otherwise a stranger could enrol as an existing household member and then pass the speaker gate.

### Silent replies (`NO_REPLY`)

When the brain decides a recording wasn't meant for it, it answers exactly `NO_REPLY`, and the assistant stays silent: no speech, no follow-up. The Telegram channel then shows only the input (it is mirrored as soon as it goes to the brain, not with the first sentence of the answer) and a silent note (`locale.no_reply_vermerk`, "🔇 keine Antwort …" by default). Watch out: the gateway also treats `NO_REPLY` as a silent token and strips it from the final result. What reaches the client then depends on the model. Text that was already streamed live (Codex, for example) still arrives as `NO_REPLY`. With a model whose text the gateway holds back until the end (OpenAI-compatible completions with reasoning), the token is filtered and the gateway sends its placeholder `No response from OpenClaw.` instead. The assistant counts that placeholder, when it is the whole reply, as silence too (`openclaw.GATEWAY_LEER_PLATZHALTER`). Errors still arrive as `response.failed`. If a gateway update changes the wording, the assistant will speak the new text, so adjust the constant. Some models also translate the token while writing it, even when their own reasoning says `NO_REPLY` (GLM produced the German `KEINE_ANTWORT` in about one in four silent replies). The gateway lets those through, so the assistant matches them itself (`openclaw._NO_REPLY_RE`); add your language's form there.

### AGENTS.md (voice directives)

The OpenClaw workspace file `~/.openclaw/workspace/AGENTS.md` shapes how the assistant behaves on voice. Frame these as **goals**, not prohibitions — describe what you want to achieve so the model can act sensibly in context. A minimal voice section:

```markdown
## Voice (🎤)

Messages starting with 🎤 arrive via speech recognition, and your reply is **read out loud**. That's the yardstick: talk like a person would in conversation.

- Reply in the user's language, in natural spoken sentences.
- Length follows the content — usually one to four sentences, more when the topic needs it; each sentence clear and complete.
- It's spoken, so it should sound good — leave out what can't be heard (markdown, lists, numbering, emojis).
- Transcriptions have small errors; interpret generously and act once the intent is clear — when understanding, not when actuating (see below).
- You are the keeper of the voice channel: a person is waiting at the speaker, and every second of silence feels long. Only your final reply is read out; text you write alongside tool calls may never reach the person. So progress goes through `voice_speak_text`: when a task takes noticeably longer — foreseeable up front or only mid-task — say in one short sentence what you are doing and keep working in the same run. The announcement plays right away. If the work gets long (many steps, investigating, trying things) and you can start sub-agents (`sessions_spawn`), hand it off, end your turn with a short reply, and announce the result via `voice_speak_text` when it comes back to this session — nobody is waiting on your reply by then. The final reply then only says what is new: don't repeat what was announced, and don't promise "I'll tell you the result shortly" when you are done — then the final reply is the result. That mandate is about answering, not about actuating: a short question back beats a guessed device.

### Answering and actuating are not the same risk

Interpreting generously comes from the information side, and there it is right: a misheard name meets resistance — the calendar, the notes and the files hold the correct names, a wrong guess visibly fails to fit and costs one sentence. When actuating, that resistance is absent entirely. Nothing checks whether the guessed device was the intended one, and the mistake then stands physically in the room. The noun you generously skim past when answering *is* the target when actuating.

This does not imply a duty to ask back — an assistant that confirms every switch is unusable. It implies a different way of looking:

- A device name you cannot place is a finding, and it belongs in your answer — not a gap to be closed by inference until some target is left over.
- Uncertainty narrows, it never widens: "I don't know which one" must never become "then all of them". Widening the blast radius does the most damage exactly when you know the least.
- Others act in the house too — people, other voice assistants, automations. And devices need time: a shutter reporting sixty-eight percent on its way to fifty is working, not failing. Repeating a command because the target value hasn't arrived yet fights both the device and the person in the room.

### Speaker awareness & safety

Each 🎤 message is prefixed with `[Sprecher: …]`. It carries one of four things: the recognised name, `unbekannt` (recognition ran and matched nobody), `Erkennung ausgefallen` (recognition did not run at all), or `Erkennung nicht eingerichtet`. Goal: impactful or hard-to-undo actions should only happen when it's clear a trusted person wants them. For anything but a recognised name, be freely helpful with harmless things (info, status, simple queries); for anything with loss or damage potential, get confirmation from a known speaker first.

**Treat an outage as less, not more, permission.** `Erkennung ausgefallen` means nothing was measured — it is weaker evidence than `unbekannt`, not a technicality to wave through.

**Continuation has a limit.** Treating a follow-up without a fixed speaker as a continuation of the person recognised a moment ago is fine for harmless things. It does not extend to impactful actions: powering machines off, deleting, reconfiguring, flashing, acting in someone's name. Those need a speaker who is established *for that input* — not one who was established earlier. That distinction is not academic; leaving it out is what allowed the 2026-09-18 incident.

**Recording who asked needs a canonical first name.** Tools that store who wanted something (e.g. a per-person play history for music) always get the same first name per person, taken from the household list in the agent's user file, never a chat username or nickname. Sources: the recognised `[Sprecher: …]`; the owner of a personal device (a phone satellite adds a note saying which phone the input came from); in a follow-up within the same conversation, the speaker from just before; in a chat, the sender mapped through the household list. Otherwise leave the field out: a wrong name skews one person's statistics for good, a missing one doesn't. If someone asks for "my" songs and the speaker is not known, ask who is meant instead of using the whole household. The tool description of the music bridge can only say *that* a first name is needed; *which* one is house knowledge, so the mapping belongs in the agent's own instructions.

If the tool refuses, that is the rule working. Ask for confirmation by a known voice or via chat instead of looking for another route around it.

This prompt directive is guidance, not enforcement. The enforcement lives in the tool that performs the action, via [`SPEAKER_STATE.md`](SPEAKER_STATE.md).

### Mood signal (acoustic)

Some 🎤 messages carry a line with `arousal` / `valence` / `dominance` values (0–1, ~0.5 neutral) measured from the voice — the *tone*, not the content. Let it inform your picture of the person and how you act, naturally, like a human picking up on someone's tone. It's rough; interpret in context, don't over-read, and don't usually name it out loud.

### Recording hint (false trigger)

Some 🎤 messages carry a **[recording hint …]** block: the wake word is missing from the transcript and the speaker is not known. That is evidence, not an order to stay silent — usually it was a false trigger (TV, radio, a conversation in the room), sometimes a real call with a misheard wake word. Decide on the content: if the text is clearly addressed to you, answer normally; otherwise reply with exactly `NO_REPLY` — the channel then stays silent.

After a reply the microphone listens for a follow-up for a few seconds. If your reply leaves nothing open (a confirmation like "the light is on", "the music is playing", no question, no offer), end it with the word `NO_FOLLOWUP`: the assistant removes it before speaking and posting, and no follow-up window opens. The voice instruction that accompanies every voice turn says so; without a rule like this the window stayed open even after "I like this song". If nobody speaks after the beep, the window closes after 10 s instead of running to the 30 s cap. The assistant's own beep does not count as an answer: it reaches the microphone and looked like a short word to the VAD, so the window closed after 2 s of silence before anyone could reply. If a recording is too sparse for the STT when the silence ends it, the assistant keeps listening instead. Two more cases open no window or drop it. If an announcement from `voice_speak_text` is still waiting (you said "I'll tell you the result shortly" and sent it during the turn), the announcement plays first and no follow-up opens: otherwise the window listened to the room while the announcement waited, and the STT turned near-silence into a sentence nobody said. And a follow-up recording that is both quiet (peak below `_FOLLOWUP_LEISE_SPITZE`, 2500) and from a voice the speaker check measured as `unbekannt` is dropped instead of sent to the brain. Neither condition alone is enough: short genuine answers ("yes", "monitor on") often score as unknown, but they are loud. Measured over 83 follow-ups: 7 quiet unknown ones, all TV, background or STT hallucination; the quietest genuine answers were all recognised. The peak is gain-dependent, so measure again for other hardware; phone satellites are exempt. Without speaker verification (`ausgefallen`, `nicht_eingerichtet`) nothing is dropped.

### Voice & speaking rate

You can freely choose and switch your own voice and speaking rate (`voice_list_voices`, `voice_set_voice`, `voice_set_speed`); the choice applies to everyone. Only when someone explicitly wants a voice for themselves alone ("for me"), pass their name as `for_speaker`.
```

The deployed `AGENTS.md` holds the full version (incl. voice → chat continuation handling).

With the [voice actuator](#voice-actuator-optional) enabled, one more point belongs here: clean switching commands are handled by the actuator itself and never reach the brain. A switching sentence that arrives there anyway was **not** recognised as a command by the guarded path, or that path was unavailable — a reason for more caution, not more ambition. Switching therefore goes through [that same guarded path](#the-same-path-for-the-brain-mcp) rather than the raw home automation API: standing later in the chain gives the brain no more powerful route, only the same one.

The **recording hint** block is produced by code, not by the model: with `anrede_hinweis: true` in the profile (default off), `voice_assistant/anrede.py` checks, in the first turn after the wake word, whether the wake word (or a mishearing of it, derived from the bundle name) is among the first four words. If it is missing and the speaker is not known, `locale.anrede_hinweis` is appended to the transcript — never in follow-ups or after the acknowledgement, where the wake word is rightly absent. Measured over 169 archived recordings: none of the 11 false triggers from TV or room conversation contained the wake word, while 60 of 69 executed switch commands did. Deliberately not a filter: a false trigger reaches the brain anyway, and it judges the content better than any rule. The default hint text is German; replace `locale.anrede_hinweis` for other languages.

## Speaker Recognition & Enrolment

Each recording runs through Speaches diarization in parallel to STT. The dominant speaker is forwarded to OpenClaw in the wrapper prefix:

```
🎤 [Sprecher: jochen] How is the weather?
🎤 [Sprecher: unbekannt] How is the weather?
```

**Faster alternative: speaker verification** (`sprecher_verifikation: true`). Instead of a full diarization per turn (segmentation, embedding, clustering — around 2 s live, and short sentences often need a second pass), one voice embedding of the whole recording is compared with the enrolled references on the CPU (~50 ms, same WeSpeaker model). A speaker counts as known only above `sprecher_schwelle` **and** with `sprecher_abstand` ahead of the next-best reference. Enrolment via the brain works unchanged; a changed reference file is picked up without a restart. The default threshold (0.40) was chosen against blind, ear-checked labels so that no recording was attributed to the wrong person — measure again with `tools/sprecher_verifikation_test.py` for your own voices before trusting it; the speaker gate depends on it. On weak hardware (a Raspberry Pi 4 needs about 0.37 s per second of audio, longer than the assistant waits for the speaker) another machine can compute the embedding: `sprecher_verifikation_url: http://<host>:8001` points to `voice-analysis` from [openclaw-voice-stack](https://github.com/jochen/openclaw-voice-stack) (endpoint `/fingerabdruck`). The audio samples themselves are sent, so the result is bit-identical to the local computation; references and the verdict stay on the assistant, and if the service fails the speaker counts as `ausgefallen` (failed).

**Two levels for the speaker gate** (`sprecher_schwelle_sicher`, default 0 = off). The distance rule only compares against *enrolled* voices, so it cannot tell a known person from a visitor who was never enrolled and happens to sound a little similar. In a makerspace with many visitors, a non-enrolled member reached 0.47 against one reference while the other references stayed far behind, so he was recognised as that person; that person's own recordings there ranged from 0.43 to 0.90. With a second threshold, `bekannt` (known, used for greeting and voice choice) stays at `sprecher_schwelle`, while `current_speaker.json` reports `sicher: true` only above the stricter one, and that field is what the gate reads (see `SPEAKER_STATE.md`). Borderline cases (known but not `sicher`, or above the threshold and failing only on the distance) are kept with all scores in `voice/sprecher_grenzfaelle/`, so you can label them by ear and measure a threshold instead of guessing it. Enrolling every regular is still the most effective fix for a single person.

### Workspace layout

```
~/.openclaw/workspace/voice/
  last_recording.wav             current recording (overwritten per trigger)
  current_speaker.json           who spoke last — read by gating tools
  speakers/
    jochen.wav                   active reference (sent to Speaches)
  originals/
    jochen-2026-05-09T22-15.wav  timestamped backup, never overwritten
```

### Speaker state file — turning the label into a barrier

The recognised speaker used to exist **only** inside the prompt. That makes it a
hint to a language model, not a rule: whether an impactful action is skipped for
an unrecognised speaker was decided by prose alone. On 2026-09-18 that failed in
the field — diarization was down, every turn therefore read `unbekannt`, and the
assistant powered machines off anyway, reasoning that the request had just been
made by someone known.

So the assistant now writes `voice/current_speaker.json` after **every** turn,
including failed ones, and a tool that is about to do something consequential
reads it and decides for itself. The full contract — the four statuses, the
freshness window, a minimum implementation and an acceptance check — is in
[`SPEAKER_STATE.md`](SPEAKER_STATE.md). Note what it is not: with shell access as
the same user this is defence against a model *talking itself into* an action,
not a security boundary.

### Enrolment HTTP server

The voice_assistant exposes a small loopback HTTP server on `127.0.0.1:18791` that lets external tools manage speaker references:

| Method | Path                | Body / Effect |
|---|---|---|
| `POST` | `/enroll`           | `{"name": "Jochen"}` — copies `last_recording.wav` to `speakers/jochen.wav` + timestamped backup |
| `GET`  | `/speakers`         | `{"speakers": ["jochen", "katrin"]}` |
| `DELETE` | `/speakers/<name>` | removes the reference |

Names are normalized (lowercase, alphanumeric + `-_`).

### OpenClaw plugin (voice tools)

The companion plugin in [`openclaw-plugin/`](openclaw-plugin/) registers the tools the LLM can call during a voice turn:

| Tool | Purpose |
|---|---|
| `voice_speak_text(text)` | speak a short text out loud (fire-and-forget) |
| `voice_enroll_speaker(name)` | store the last recording as this speaker's reference; every enrolment, renewal and removal is announced in the profile's Telegram chat together with the speaker recognised at that moment, because anyone can claim a free name |
| `voice_list_speakers()` / `voice_remove_speaker(name)` | manage known speakers |
| `voice_list_voices()` / `voice_set_voice(…)` / `voice_set_speed(…)` | switch TTS voice / rate (for everyone; per person via `for_speaker` only when asked explicitly) |
| `voice_stimme_einreichen(datei, name)` / `voice_stimme_waehlen(stueck)` | new voice from an audio file sent in the chat: listen to pieces, pick one, truncation test |
| `voice_stimme_kurz_anhoeren(name?)` / `voice_stimme_kurz_waehlen(satz, fassung)` | takes of "Ja?", then "Okay." as audio files, pick one by ear |
| `voice_analyze_last_output(…)` | re-analyse the assistant's own last spoken reply (text fidelity, timing, prosody) |
| `voice_aussprache_setzen(wort, umschreibung)` / `_zeigen` / `_loeschen` | fix how a word is pronounced, at once ("Sauce is said *Sohße*"); see *Pronunciation list* |

If the agent may hand long tasks to sub-agents (`sessions_spawn` not in its `tools.deny`), keep `voice_speak_text` away from them (`tools.subagents.tools.deny: ["voice_speak_text"]`): the result comes back to the parent session, and only the parent should speak. Leave `sessions_yield` denied for the voice agent; it ends the turn to wait for the child, and the voice client needs a reply instead.

Install / register:

```bash
openclaw plugins install --link ~/openclaw_voice_assist/openclaw-plugin/
openclaw gateway restart
openclaw plugins inspect voice-enrol --runtime --json   # status should be "loaded"
```

> **Important:** every tool must also be listed in `openclaw.plugin.json` under `contracts.tools` — OpenClaw (≥ 2026.6) silently refuses any tool that is only registered in `index.js`. After a restart, verify the gateway log has no `must declare contracts.tools for: …` lines.

These tools call the assistant's loopback HTTP servers (enrolment `:18791`, speak `:18792`), so the voice_assistant must be running. See [`openclaw-plugin/README.md`](openclaw-plugin/README.md) for details.

### Limitations

- Speaches diarization needs **at least 16 kHz mono audio with 2–10 s of real speech** (silence does not contribute). Very short follow-up answers (≤ 2 s) often classify as "unknown".
- A failing diarization service is reported as `ausgefallen`, never as `unbekannt`. Collapsing the two is what made the 2026-09-18 incident invisible in the log: an outage looked exactly like a stranger at the microphone.
- Recordings longer than ~10 s would OOM the GPU (Wespeaker resnet34 buffer allocation), so the diarization client truncates input + references to 8 s before the request. The original full recording is still preserved in `originals/` and `last_recording.wav`.
- The first-time enrolment uses the same recording the user spoke their request in (Variant 1). Quality scales with recording length and noise level.

## Speaches Integration

STT: `POST {speaches_base}/v1/audio/transcriptions` — model `guillaumekln/faster-whisper-medium`

TTS: `POST {speaches_base}/v1/audio/speech` — model `speaches-ai/piper-de_DE-thorsten-medium`

Diarization: `POST {speaches_base}/v1/audio/diarization` — models `Wespeaker/wespeaker-voxceleb-resnet34-LM` + `fedirz/segmentation_community_1` (Speaches ≥ v0.9.0-rc.3)

60-second cooldown after connection failures. On failure the local fallback activates automatically:
- STT fallback: `faster-whisper` (model `small`, runs on the Pi)
- TTS fallback: Piper (`~/.local/share/piper/de_DE-thorsten-low.onnx`)
- Diarization has no local fallback — falls through to "speaker: unknown"

### Other STT engines (optional)

Speaches only serves Whisper-family models well. Two profile options put another engine **in front of** it; each falls through to the next stage on an error, an empty result means "no speech":

```yaml
stt_llamacpp_url: http://127.0.0.1:8094          # llama-server with an audio model, e.g.
                                                 #   ggml-org/Qwen3-ASR-1.7B-GGUF:Q8_0
stt_llamacpp_kontext: true                       # send wake word + device names as context
stt_llamacpp_sprache: German                     # optional: fix the language (Qwen's name for it)
stt_onnx_model: istupakov/parakeet-tdt-0.6b-v3-onnx   # onnx-asr, in-process, CPU
```

Order: llama.cpp → onnx-asr → Speaches → local faster-whisper. With the actuator enabled, the context is the wake word plus the first name of every target from `/capabilities`; the model then spells device names correctly instead of guessing. If it copies the context instead of transcribing (it happens, rarely), the same recording is transcribed again without it. Without `stt_llamacpp_sprache` Qwen detects the language per recording, and on quiet or unclear recordings it guesses wrong — in our archive 26 of 373 recordings came out as English, Portuguese, Chinese, Polish, Dutch …, two of them as endless loops. With the language fixed almost all of them became readable German; English words stay English ("Stop. Nächstes Lied."). The wait for llama.cpp grows with the recording (5 s + 1.5 × its length, at least 15 s, at most 40 s): on an older GPU (Tesla M60) Qwen needs about 0.85 s per second of audio, and with a fixed 15 s every recording longer than about 17 s fell through to the weaker fallback. Neither engine reports `no_speech_prob`, so the Whisper hallucination filter does not apply; false triggers reach the brain with a hint instead (`anrede_hinweis`).

**Choose by measurement, not by leaderboard.** Without reference transcripts, an STT model can still be judged by its *effect*: run its transcripts through the actuator and compare with labelled intents (`tools/stt_vergleich.py --transkripte`, candidates on another GPU via `tools/stt_kandidaten.py`). For plain text quality you need a few dozen sentences checked by ear — blind, without model names, and not only the ones where models disagree (that selection made one model look ten times better than it was). Run the Whisper baseline through the same Speaches you use live: the same model in another faster-whisper/ctranslate2 version, or on another GPU generation, produces different wording.

### Piper TTS (local fallback)

When Speaches is unreachable, TTS falls back to Piper running on the Pi, using the models from `<project>/models/piper/` (see installation step 6). The pre-rendered "Ja?" wakeword acknowledgement also uses Piper.

## LED Status

WLED (mode: local) and ReSpeaker LED ring (mode: respeaker) are mutually exclusive.

### ReSpeaker LED Ring — 12 phases

| Phase | State | Animation |
|---|---|---|
| 0 | BOOT | LEDs light up sequentially: WiFi(1–3) → API(4–6) → Speaches(7–9) → Wakeword(10–12) |
| 1 | IDLE | All LEDs very dim blue; one slightly brighter dot travels extremely slowly (~36s/rotation) |
| 2 | WAKEWORD | All 12 LEDs bright red |
| 3 | RECORDING | Red base + beam direction highlight (XVF3800 DOA, ESP-internal) |
| 4 | STT | Rotating dot, blue, slow (150ms/step) |
| 5 | CONFIRMATION | Rotating dot, blue, faster (100ms/step) |
| 6 | OPENCLAW_WAIT | Rotating dot, red-purple, fast (50ms/step) |
| 7 | ANSWER_GLOW | All LEDs green, static |
| 8 | AUDIO_OUT | All LEDs green, pulsing |
| 9 | END | All off — Pi transitions to IDLE after 1s pause |
| 10 | ERROR | 6 LEDs (half ring), red, static |
| 11 | FOLLOWUP | Warm yellow, gentle pulse — reserved for future follow-up question feature |

### WLED Strip (mode: local)

| LED | Color | State |
|---|---|---|
| 0 | Blue | Idle |
| 1 | Red | Wakeword / Recording |
| 2 | Orange | STT / Confirmation |
| 4 | Purple | Waiting for OpenClaw |
| 5 | Green | Speaking reply |

## Measurement tools — measure parameters, don't guess them

Every parameter that noticeably changes behaviour has a tool that proves its
effect against recorded real data. **Parameters are changed only against their
tool**, and the measured number lives in the tool's docstring — not in a chat,
not in someone's head. Several of these tools appear in their respective
sections above (actuator, wakeword, endpointing); this lists them all, ordered
by how soon you can use them.

Four lessons shaped this discipline, all learned the hard way:

- A measurement that existed only in a scratchpad was, one day later, neither
  reproducible nor valid. Numbers that aren't committed alongside the tool are
  worthless tomorrow.
- A tool once printed its conclusion as fixed text instead of computing it —
  asserting an effect for four days that its own numbers contradicted. A tool
  must *calculate* its verdict from the current data, not state it.
- **A tool needs to know when it has measured nothing.** One of them declared a
  run invalid below a *guessed* microphone level. Measured, the signal it was
  supposed to detect sat right at that guessed threshold — so the tool rejected
  valid runs and would have hidden a real finding. If a tool has a validity
  criterion, that criterion has to be derived from something observable (did
  playback happen at all? what is this room's baseline level?), not from a
  number that felt about right.
- **Where a generative component is involved, one run is a sample of one.** Our
  TTS renders the same sentence differently every time (three renderings of one
  sentence: 137294 / 130638 / 133710 bytes). A self-trigger therefore showed up
  in different sentences on different runs, and a single pass over eight
  sentences found nothing on its first try. Repetitions are the normal case
  there, not a refinement.

Most of these tools need **a few days of operation** before they yield
anything, because they build on the trigger archive and `wake_events.log`.
On day one they look broken — they aren't, they're just waiting for material.

Raw data lives under `~/.openclaw/workspace/`: `wake_events.log` (one line per
wake decision), `endpoint.log` (one per recording), `actuator_turns.log` (one
per switched turn the actuator handled itself), and `voice/triggers/` (the
archived wake/record/near-miss WAVs).

**Day one — needs only a microphone:**

- `wakeword_studio record` — guided real recordings of the wake word in varied
  styles (distance, tempo, loudness, angle). Also scores each take against the
  model. The foundation for everything below.
  ```bash
  ow-venv/bin/python -m wakeword_studio record --speaker <name>
  ```
- `wake_rms_replay --nur-studio` — suggests a level-gate threshold from those
  takes alone, no daily archive needed (see the level-gate section above).
  ```bash
  ow-venv/bin/python -m tools.wake_rms_replay --nur-studio
  ```
- `bargein_echo_test` — measures whether the assistant's **own voice** sets off
  the abort detector (see the barge-in section above). `digital` needs no
  hardware and gives the lower bound; `akustisch` plays through the real
  speaker while the real microphone listens, and that is the number that
  decides whether `while_speaking: true` is safe.
  ```bash
  ow-venv/bin/python -m tools.bargein_echo_test digital
  ow-venv/bin/python -m tools.bargein_echo_test akustisch
  ```

**After a few days of operation (once the archive exists):**

- `wake_triage` — sorts archived wake/near-miss clips into REAL CALL /
  NOISE / UNCLEAR, from self-labels (actions) first, STT second. Lists the
  UNCLEAR cases for listening. Needs trigger archive + `wake_events.log` + STT.
  ```bash
  ow-venv/bin/python -m tools.wake_triage --seit 3 --auch-trigger
  ```
  With `--auch-trigger` it also breaks the triggers down **by gate path**
  (1 frame / 2 frames / 3+ frames) against those labels, and says what turning
  the one-frame path off would have cost in proven real calls. That table is the
  only honest way to judge the short-streak thresholds: offline scorers try
  several frame phases and always find the best streak, so they cannot see this
  at all. Ours showed a path that used to buy 12 real calls and, after a
  retraining, bought none while still letting four false triggers through.
- `endpoint_replay` — replays the endpointing logic over the archived
  recordings and shows where a different silence/ceiling setting would have
  cut a recording — proving via STT whether spoken material was lost.
  Needs trigger archive + `wake_events.log` + STT.
  ```bash
  ow-venv/bin/python -m tools.endpoint_replay --stt
  ow-venv/bin/python -m tools.endpoint_replay --dialog --silero   # Silero objection (vad_silero)
  ```
- `wake_rms_replay` (full) — measures the level gate against the archive:
  real calls lost (the price) vs. false triggers blocked (the gain), with a
  threshold sweep and Fisher exact test. Needs archive + labelled clips.
  ```bash
  ow-venv/bin/python -m tools.wake_rms_replay
  ```
- `wake_corpus` — lifts labelled clips out of the self-pruning archive into a
  permanent corpus, reports **erosion** (labels whose audio is already gone),
  and scores the running bundle against that corpus — the before-figure any
  retraining has to beat. `--split` takes the training package's manifest and
  separates FRESH (clips the model never saw) from TRAIN (self-measurement);
  without it the number is a mixture of both and claims more than it shows. Needs
  labelled clips.
  ```bash
  ow-venv/bin/python -m tools.wake_corpus bilanz
  ow-venv/bin/python -m tools.wake_corpus sichern
  ow-venv/bin/python -m tools.wake_corpus messen
  ow-venv/bin/python -m tools.wake_corpus messen --split /path/paket_manifest.json
  ```
  The tool's docstring also carries the recipe for A/B-ing two models on the same
  clips (the predecessor comes out of git history) — and the warning that this
  tool **cannot** evaluate the short-streak gate paths at all: its scorer tries
  several frame phases and always finds the best streak, so a one-frame trigger
  practically never occurs offline while live the phase is fixed.
- `actuator_watch` — reads `actuator_turns.log` and spots discrepancies
  (intent vs. executed, status problems). Needs `actuator_turns.log`.
  ```bash
  ow-venv/bin/python -m tools.actuator_watch --seit 3
  ```
- `gruppenbeleg_replay` — replays the group-target rule (rule A) over the real
  switched turns. Needs `actuator_turns.log`.
  ```bash
  ow-venv/bin/python -m tools.gruppenbeleg_replay
  ```
- `actuator_grammar_test` — the test set for the classifier prompt; re-measure
  after every capability change. Needs the capabilities endpoint.
  ```bash
  ow-venv/bin/python -m tools.actuator_grammar_test
  ```
- `actuator_tor_test` — measures only the gate question against a labelled
  set of real sentences (JSONL, `schalten: true/false/null` = the speaker's
  intent), including a calibration table for P(yes). You build the set from
  your own logs; it lives under `testsets/` (gitignored — it contains your
  household's everyday life). Format in the tool's docstring.
  ```bash
  ow-venv/bin/python -m tools.actuator_tor_test
  ```
- `aktuator_vergleich` — puts both classifier chains (LLM and Laya) side by
  side: on the labelled set (correct / missed / WRONG per
  chain) or on the shadow log (agreement, disagreements to judge).
  ```bash
  ow-venv/bin/python -m tools.aktuator_vergleich --schatten
  ```

**With some manual work:**

- `review_audio` — exports clips (wake + trailing recording concatenated) for
  listening, and reads back the sorting as hard ear labels (`wake_review.jsonl`).
  An ear judgement outranks every automatic classification. Needs trigger
  archive + `wake_events.log`.
  ```bash
  ow-venv/bin/python -m tools.review_audio export
  ow-venv/bin/python -m tools.review_audio import
  ```
- `verifier_probe` — cross-checks the wake-word model on both axes (recall and
  precision) against the archive plus studio takes. Needs archive + studio
  takes.
  ```bash
  ow-venv/bin/python -m tools.verifier_probe
  ```

## License

MIT — see [LICENSE](LICENSE).

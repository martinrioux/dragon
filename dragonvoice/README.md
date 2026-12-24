# dragonvoice

The shared brain of the dragons: makes a dragon head say any sentence, with the jaw
following the voice and the head moving along. Text can come from the command line,
from fixed templates with varying words (Twitch chat, follows, subs...), or from
Claude answering live. Each dragon (v1, v2) has its own hardware profile in
`src/dragonvoice/robots/`, picked with `[rig] model` in the config.

```
text ──► [tags] parser ──► Piper TTS + sox "dragon" effects ──► wav ──► speakers (PC)
                                        │
                                        └► loudness curve ─► jaw
              mood / gestures / beats / gaze / blink ─────► Pose (same for every dragon)
                                                              │  robots/v1.py, robots/v2.py
                                                              ▼  50 frames/s over USB serial
                                                  the dragon's controller (hardware/dragon_v1/firmware, hardware/dragon_v2/firmware)
```

The PC does everything; the controller only clamps, speed-limits and drives the hardware.

## 1. Flash the dragon's controller

See [`../hardware/dragon_v1/README.md`](../hardware/dragon_v1/README.md) (dragon v1) or [`../hardware/dragon_v2/README.md`](../hardware/dragon_v2/README.md) (dragon v2).

## 2. Install on the PC

Needs Python ≥ 3.11, `sox` and `aplay`. Keep the virtualenv out of Dropbox (it is large).

```bash
python3 -m venv ~/.venvs/dragon
~/.venvs/dragon/bin/pip install -e /path/to/dragon/dragonvoice

# a French male voice (60 MB); other voices: https://github.com/OHF-Voice/piper1-gpl
mkdir -p ~/.local/share/dragonvoice/voices && cd ~/.local/share/dragonvoice/voices
~/.venvs/dragon/bin/python -m piper.download_voices fr_FR-tom-medium

cp dragon.example.toml dragon-v1.toml   # one config per dragon: [rig] model and port, voice, persona...
```

Pick the dragon with `-c`: `dragon -c dragon-v1.toml run`. A file named `dragon.toml` in the
current folder (or `~/.config/dragonvoice/dragon.toml`) is used when `-c` is not given.

## 3. Try it

```bash
dragon --dry-run say "Bonjour! Je suis un dragon."     # no hardware: just hear the voice
dragon --sim say "Bonjour!"                             # no hardware: hear it and watch the v1 simulator
                                                        # (start ../simulator/dragon_sim.py first)
dragon calibrate                                        # move one axis at a time
dragon say "[happy] Bonjour tout le monde! [nod]"
dragon event follow user=Bob                            # a template from dragon.toml
dragon act roar
dragon ask "Quel âge as-tu?"                            # needs ANTHROPIC_API_KEY
dragon run                                              # Twitch + HTTP + interactive prompt
```

Calibrate first: check that `pitch 1` looks up, `lean 1` / `turn 1` go the way you want
and `jaw 1` opens the mouth. On v1, fix directions and travel with the `[rig]` gains.
If the mouth is early or late compared to the sound, adjust `audio_latency_ms`.

## Tags

Write them in any text or template; they are never pronounced.

| Kind | Tags | Effect |
|---|---|---|
| Mood | `[neutral] [happy] [angry] [sad] [curious] [sleepy]` | posture, liveliness, eye colour and brightness, from that point on |
| Gesture | `[nod] [shake] [tilt] [lookleft] [lookright] [lookup] [lookdown] [bow]` | performed at that point of the sentence |
| Action | `[roar] [laugh] [smoke] [sleep] [wake]` | performed between sentences |

Without tags the dragon still moves: it nods on stressed syllables, tilts its head on
questions, shakes on "non", nods on "oui/merci", looks around and blinks when idle.
Gestures are plain keyframe tables in `src/dragonvoice/motion.py`.

Text coming from chat is cleaned before being read: links, emoji and tags are removed,
repeated characters collapsed, length capped (`[text]` section of the config).

## Twitch

Set `[twitch] channel`. Chat is read anonymously (no token). By default only
`!dragon <text>` is read aloud and `!ask <question>` is answered by Claude;
`read_all = true` reads everything. Subs and raids use the `sub` / `subgift` / `raid`
templates. Follows are not visible in chat: send them through the HTTP control from your
alert tool.

## Xbox controller

Plug in or pair an Xbox controller (USB, Bluetooth or the wireless adapter) while
`dragon run` is going; it is picked up automatically. Check it with `dragon pad`.

| Control | Default |
|---|---|
| Left stick | head left/right and up/down |
| Right stick ←→ | roll (tilt) the head |
| Right trigger | open the jaw |
| Left trigger | dim the eyes (fully pressed = off) |
| A / B / RB | nod / shake / tilt (immediately) |
| X / Y | laugh / roar, with sound |
| LB | puff of smoke |
| D-pad ↑ ↓ ← → | mood happy / sad / curious / angry (colour + posture); stick click = neutral |
| Right stick click | say "Bonjour tout le monde!" |
| Back | stop talking and drop everything queued |
| Start | go to sleep / wake up |

The sticks take over the head and give it back to the automatic motion 1.5 s after you let
go, so you can puppet it while it talks. Remap buttons in `[gamepad.buttons]`; actions are
`gesture:<name>`, `act:<name>`, `mood:<name>`, `say:<text>`, `event:<template> key=value`,
`smoke` or `smoke:<ms>`, `sleep`, `skip`.

If the controller is not seen over Bluetooth, the `xpadneo` driver usually fixes it.

## HTTP control

With `[http] port = 8765`:

```bash
curl -X POST localhost:8765/say   -d '{"text": "[curious] Qui est là?"}'
curl -X POST localhost:8765/event -d '{"template": "follow", "user": "Bob"}'
curl -X POST localhost:8765/ask   -d '{"user": "Bob", "text": "Tu craches du feu?"}'
curl -X POST localhost:8765/act   -d '{"name": "laugh"}'
curl -X POST localhost:8765/skip  -d '{}'          # stop talking, forget everything queued
```

## LLM

`dragon ask` and `!ask` stream the answer from Claude and start speaking as soon as the
first sentence is complete. Claude picks moods and gestures itself with the tags above.
Set `ANTHROPIC_API_KEY`; persona, language and model are in the `[llm]` section.

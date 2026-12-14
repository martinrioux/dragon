# Dragons

Animatronic dragon heads that talk (any sentence, Twitch chat, live LLM answers) and move
along with what they say. Two dragons share the same software:

| | Dragon v1 | Dragon v2 (in progress) |
|---|---|---|
| Neck | roll disc + two-servo differential joint | mechatronic tentacle (continuum) |
| Eyes | WS2812 LEDs (colour, brightness) | OLED screens (gaze, eyelids, expressions) |
| Hardware folder | [`v1_hardware/`](v1_hardware/README.md) | [`v2_hardware/`](v2_hardware/README.md) |
| Config | `[rig] model = "v1"` | `[rig] model = "v2"` |

```
dragon/
├── dragonvoice/   shared software: speech, motion, moods, LLM, Twitch, gamepad, HTTP
│   └── src/dragonvoice/robots/   one hardware profile per dragon (v1.py, v2.py)
├── simulator/     3D stand-in for a dragon's controller (v1 today)
├── v1_hardware/   dragon v1: firmware, Bottango project, legacy code
└── v2_hardware/   dragon v2: firmware and hardware notes
```

Everything above the hardware (what to say, moods, gestures, beats, blinking, where the
eyes look, the Xbox controller) is written once and produces the same `Pose` for every
dragon; each dragon's profile turns that pose into commands for its own mechanism.
Each controller identifies itself (`DRAGON v1`, `DRAGON v2`), so a config pointed at the
wrong dragon stops with a clear error.

Run a dragon with its own config file (port, voice, persona, Twitch channel...):

```bash
dragon -c dragon-v1.toml run
dragon -c dragon-v2.toml run
```

Setup and usage: [`dragonvoice/README.md`](dragonvoice/README.md).

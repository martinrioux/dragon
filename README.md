# Dragon table

A Dungeons & Dragons table with lights, smoke, screens, sound and an animatronic dragon, run as scenes.
Scenes start from the scene builder, a phrase said at the table, MQTT, or Twitch.

```
dragon/
├── stage/         the show: scene builder, lights, smoke, screens, sound, triggers
├── dragonvoice/   the dragon: speech, motion, moods, Twitch chat, live LLM answers, gamepad
├── simulator/     3D stand-in for the dragon (v1)
├── hardware/
│   ├── dragon_v1/ firmware, Bottango project, legacy code
│   └── dragon_v2/ parts list, cable winch, printed parts
└── docs/          hardware.md (table devices, wiring, what to buy), brief.md (original request)
```

`stage` and `dragonvoice` are two programs: the dragon still works alone, and restarting one does not stop the other.

```bash
dragon -c dragon-v1.toml run    # the dragon, with [http] port = 8765
stage run                       # the table, then open http://localhost:8800
```

On the table's PC, `./install.sh` installs everything (including the MQTT server) and starts it at every boot;
`./uninstall.sh` undoes it. In Claude Code: `/install` and `/uninstall`. Which display shows what is set in
`~/.config/dragon-table/screens.conf`.

Try it without any hardware: `dragon --dry-run run` and `stage run`.

- Scenes and triggers: [`stage/README.md`](stage/README.md)
- Connecting the table: [`docs/hardware.md`](docs/hardware.md)
- The dragon: [`dragonvoice/README.md`](dragonvoice/README.md)

## The dragons

The table works with either one. To switch, start `dragonvoice` with the other dragon's config; scenes, triggers and
`stage.toml` stay the same. v2 only runs with `--dry-run` until its neck profile and firmware are written.

| | Dragon v1 | Dragon v2 (in progress) |
|---|---|---|
| Neck | roll disc + two-servo differential joint | mechatronic tentacle (continuum) |
| Eyes | WS2812 LEDs (colour, brightness) | OLED screens (gaze, eyelids, expressions) |
| Hardware folder | [`hardware/dragon_v1/`](hardware/dragon_v1/README.md) | [`hardware/dragon_v2/`](hardware/dragon_v2/README.md) |
| Config | `[rig] model = "v1"` | `[rig] model = "v2"` |

Everything above the hardware (what to say, moods, gestures, beats, blinking, where the eyes look, the Xbox controller)
is written once and produces the same `Pose` for every dragon; each dragon's profile turns that pose into commands for
its own mechanism. Each controller identifies itself, so a config pointed at the wrong dragon stops with a clear error.

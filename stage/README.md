# stage

Runs the table: spots, Hue, LED strip, smoke, TV, projector, sound and the dragon, all from one
scene builder in the browser. Without any hardware it is a full demo: the plan shows what the lights would do.

```
voice cue ─┐                          ┌─► DMX USB ─► 9 spots, room smoke machine
MQTT ──────┤                          ├─► Hue bridge ─► 8 lights
Twitch ────┼─► show.py (scene, 40 Hz) ┼─► WLED ─► LED strip around the TV
builder ───┘                          ├─► MQTT ─► table mist (smart plug / relay)
                                      ├─► Broadlink hub ─► infrared candles
                                      ├─► web pages ─► TV and projector
                                      ├─► PC audio ─► speaker
                                      └─► dragonvoice (HTTP) ─► the dragon
```

## Start

```bash
~/.venvs/dragon/bin/pip install -e "/path/to/dragon/stage[voice]"
stage run                       # demo; then open http://localhost:8800
```

For the real table: `cp stage.example.toml stage.toml`, fill in what you have (each section is off until
then) and restart. `stage check` verifies the config and all scenes. What to buy and how to wire each
device: [`../docs/hardware.md`](../docs/hardware.md).

Screens, one browser window each, dragged to the right display (F11):

```bash
google-chrome --app=http://localhost:8800/screen/tv        --user-data-dir=$HOME/.cache/stage-tv
google-chrome --app=http://localhost:8800/screen/projector --user-data-dir=$HOME/.cache/stage-projector
```

## Scenes and moments

A **scene** replaces the current one, with a fade. A **moment** plays on top for a few seconds, then the scene
comes back: a roar, a lightning strike, a puff of smoke, one line from the dragon.

Each is a JSON file in `scenes/`, written by the builder. It can hold colours (all lights, a group, or a single light;
the most specific wins), light effects (`flicker breathe wave sparkle lightning`), a background and weather
per screen, sounds, a smoke rhythm, infrared buttons (candle colours), text for the dragon (with dragonvoice tags such as `[roar]`) and its triggers.
Lightning flashes the lights and screens together, followed by thunder.

Your own videos, images and sounds go in `media/`. Rain, wind, fire and thunder sounds are built in.

## Triggers

| From | How |
|---|---|
| Voice | Type phrases in the scene. Runs offline with [Vosk](https://alphacephei.com/vosk/models): unzip `vosk-model-small-fr-0.22` in `~/.local/share/dragonstage/` and set `[voice] model`. Use phrases of three words or more that you would not say by accident, and a microphone worn by the game master, so that players and the dragon do not set off cues. |
| MQTT | Publish the scene id to `stage/go`; also `stage/stop`, `stage/say`. The current scene is in `stage/state`. |
| Twitch | In the scene: `reward:<title>`, `sub`, `gift`, `cheer`, `raid`, `follow`. |
| HTTP | `curl -X POST localhost:8800/api/go/storm` (Stream Deck, scripts) |

The Voice and Twitch switches at the top of the builder disarm them. **Stop everything** cuts smoke, sound and
the dragon, and puts the house lights on.

### Twitch

1. On <https://dev.twitch.tv/console/apps> register an application, client type **Public**, redirect URL
   `http://localhost`. Put its client id in `[twitch] client_id`. There is no secret to store.
2. `stage twitch-login`, and approve with the streamer's account.
3. For viewers to make the dragon talk, create a channel points reward that asks for text, with the title in `speak_reward`.

Who does what: dragonvoice reads the chat (`!dragon`, `!ask`) and thanks subs and raids aloud; stage handles channel
points and follows, and starts scenes. So leave the dragon's text empty in scenes triggered by `sub` or `raid`, or it
will speak twice. What viewers type goes through dragonvoice's cleaning (links, tags, blocked words).

## Safety

- **Smoke**: `max_on_s` and `min_off_s` apply whatever a scene or viewer asks for. Smoke goes off when stage exits, when
  the show freezes, and (mist, through MQTT) when the PC dies. If the PC loses power, the DMX machine is on its own: check
  what yours does when the DMX cable is unplugged, and do not leave it armed unattended.
- **Lightning** stays under three flashes per second, but warn guests and viewers who are photosensitive.
- The web page has no password. It only listens on this PC unless you change `[http] host`.

## Development

```bash
pip install -e ".[voice,test]" && pytest
```

`show.py` is the core. An output is an object with `update(frame, smoke)` in `outputs/`; a trigger calls `show.go(scene_id)`.

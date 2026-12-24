# Dragon v2

Same features as v1, with two big changes:

- **OLED screens instead of LED eyes**: the eyes can look around, blink with eyelids and
  change shape with the mood.
- **A mechatronic tentacle instead of pivots** for the neck, for more fluid motion.

## Decisions so far

- Controller: **ESP32-S3** (DevKitC-1 N16R8: PSRAM for double-buffered eyes).
- Motors: **12 V serial bus servos**, Waveshare ST3215 / Feetech STS3215, daisy-chained.
  Each tentacle cable pair is driven by one servo through a
  [cable winch](hardware/cable_winch/README.md).
- Eyes: two GC9A01 1.28" round 240×240 SPI displays (shared bus, one CS each).

## Status

The shared software is ready for it: the motion engine already produces, for every dragon,
where the head points (`turn`, `pitch`, `lean`), the jaw, eye brightness, **eyelids
(`blink`) and gaze (`gaze_x`, `gaze_y`)** — the eyes move to a new target before the head
catches up — plus mood changes. Dragon v1 ignores gaze; v2 will draw it on the OLEDs.

`dragon -c dragon-v2.toml --dry-run run` already works with `[rig] model = "v2"`: voice, moods, Twitch and the scenes of
[`stage`](../../stage/README.md), without a neck.

Still to write once the hardware is known:

- `../../dragonvoice/src/dragonvoice/robots/v2.py`: head pose → tentacle actuator positions
  (constant-curvature kinematics), eye parameters for the OLEDs.
- `firmware/`: the controller sketch (actuators, OLED eye drawing, jaw, smoke...).
- a v2 model in `../../simulator/`, to develop motion before the tentacle is built.

## Hardware details needed

1. **Tentacle**: how many segments, and how is each bent? (number of cables per segment,
   3 or 4; antagonistic pairs or not; springs/backbone; segment length and cable distance
   from the centre)
2. **Actuators**: servos (which, pulse range) or steppers (driver, steps/mm), and how many?
   Is there still a base rotation, and can the head roll at all?
3. **OLEDs**: model and resolution (e.g. SSD1306 128×64, SH1106, round GC9A01 240×240),
   one per eye or one shared, I2C or SPI.
4. **Kept from v1?** jaw servo, smoke pump, flame LEDs.
5. **Controller**: one ESP32 again, or something else (ESP32-S3 for faster screens)?

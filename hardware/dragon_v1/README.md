# Dragon v1

A roll disc on a back plate (ROT_MOTOR), a two-servo differential neck joint (head up/down and left/right), a jaw,
WS2812 LED eyes, flame LEDs in the mouth and a smoke pump, all driven by one ESP32.
The software is the shared [`dragonvoice`](../../dragonvoice/README.md) with `[rig] model = "v1"`;
the [simulator](../../simulator/README.md) stands in for this dragon when it is not plugged in.

| Folder | What |
|---|---|
| `firmware/dragon_esp32/` | current firmware (ESP32), driven by dragonvoice |
| `bottango/twitch_dragon_v2_autosave4.btngo` | the original Bottango project (servo ranges and animations come from it; the "v2" in the file name predates dragon v2) |
| `legacy/` | the old setup, kept for reference: Bottango Arduino driver, LED/pump Arduino, `pydragon` |

## Flash the ESP32

Open `firmware/dragon_esp32/dragon_esp32.ino` in the Arduino IDE (board: *ESP32 Dev Module*,
libraries: *ESP32Servo* and *Adafruit NeoPixel*). **Set the `PIN_*` defines at the top to
match your wiring.** Servo pulse ranges were copied from the Bottango project:

| Output | GPIO | Was | Details |
|---|---|---|---|
| ROT_MOTOR | 25 | servo Arduino pin 3 | head roll (disc), 1000–2000 µs |
| SM1 | 26 | servo Arduino pin 5 | differential: up/down + left/right, 850–1850 µs |
| SM2 | 19 | servo Arduino pin 6 | differential: up/down + left/right, 1100–2050 µs |
| JAW_MOTOR | 32 | servo Arduino pin 10 | jaw, 1100–1600 µs |
| WS2812 LEDs | 33 | LED Arduino pin 3 | 6 LEDs: 0–3 eyes, 4–5 flame |
| Smoke pump relay | 23 | LED Arduino pin 4 | active-low (`PUMP_ON`), capped at 1 s per puff |

The flame LEDs light up by themselves with each smoke puff and fade out 3 s later. The ESP32
outputs 3.3 V logic: servos and most relay boards accept it, but a WS2812 strip powered at
5 V may need a level shifter on its data line if the LEDs flicker.

If you change pulse ranges or speeds here, update `CHANNELS` in `../../simulator/dragon_sim.py` too.

## Protocol (115200 baud, one command per line)

| Command | Meaning |
|---|---|
| `P <rot> <sm1> <sm2> <jaw> <eyes>` | targets, 0..1000 each |
| `C <r> <g> <b> <r> <g> <b>` | eye colour, then flame colour |
| `S <ms>` | smoke pump for `ms` (max 1000) |
| `?` | identify → `DRAGON v1` |

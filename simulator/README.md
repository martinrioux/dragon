# Dragon simulator

Currently simulates **dragon v1** (a v2 model will be added with the v2 hardware profile).

A stand-in for the ESP32 that draws the dragon instead of moving it. It speaks the same
protocol as `hardware/dragon_v1/firmware/dragon_esp32/dragon_esp32.ino` over a local TCP socket and copies its behaviour: pulse
ranges, speed limits, rest pose after 2.5 s of silence, pump capped at 1 s, and the flame
LEDs that light up with the smoke. The model follows the Bottango project: the head sticks
out of a vertical back plate, ROT_MOTOR rolls it (±45°), SM1/SM2 tilt it up/down (±20°) and turn
it left/right (±40°), jaw 17°.

```bash
~/.venvs/dragon/bin/python dragon_sim.py        # opens the window, waits on localhost:7777
dragon --sim run                                # in another terminal: speech, Twitch, gamepad...
dragon --sim say "[happy] Bonjour! [nod]"
```

Instead of `--sim` you can put `port = "socket://localhost:7777"` in `[rig]`.
Audio still plays on the PC, so you get the full show without the dragon.

In the window: drag to orbit, wheel to zoom, `F` front view, `S` side view, `R` reset,
`D` demo (moves by itself, no dragonvoice needed), `Esc` quit. The right panel shows each
servo's pulse (bar) and target (white tick), the LED colours and the pump.

Other options: `--port`, `--host 0.0.0.0` (drive it from another machine), `--size 1400x900`,
`--snapshot out.png --after 3` (save one frame without a window).

If you change pulse ranges or speeds in the firmware, update `CHANNELS` at the top of
`dragon_sim.py` too.

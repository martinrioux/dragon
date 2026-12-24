# Table hardware

| Device | Controlled by | Extra hardware needed |
|---|---|---|
| 9 DMX spots | USB DMX cable | DMX cables, one 120 Ω terminator on the last fixture |
| Room smoke machine | same DMX line | none |
| 8 Hue lights | Hue bridge, local network | the bridge (Bluetooth alone is not enough) |
| LED strip around the TV | [WLED](https://kno.wled.ge) on an ESP32 | ESP32, 5 V or 12 V supply, addressable strip |
| Table mist | MQTT | smart plug (Shelly, Tasmota) or an ESP32 with a relay |
| Infrared candles | Broadlink RM4 Mini, local network | none |
| TV, projector | browser windows | HDMI outputs on the PC |
| Speaker | PC audio | none |
| Buttons (optional) | MQTT | ESP32 with [ESPHome](https://esphome.io), or a Zigbee button |

No lighting desk software is needed. [QLC+](https://www.qlcplus.org) is handy for one thing: finding out which channel of
a spot does what. Close it before starting stage, since only one program can use the DMX cable.

## DMX

1. Plug in the cable and run `lsusb`. `0403:6001` is an FTDI chip: try `driver = "open"` first. An Enttec **Pro** or a clone
   that says so uses `"pro"`. Any other id needs a new driver in `stage/src/dragonstage/outputs/dmx.py`.
2. Use the stable name from `ls /dev/serial/by-id/` as the port. The dragon's ESP32 is a serial port too, so `ttyUSB0`
   can be either one. If access is denied: `sudo usermod -aG dialout $USER`, then log in again.
3. Set each spot to DMX mode and give it the address in `stage.toml` (1, 11, 21... in the example).
4. Set `channels` from the spot's manual, for example `"drgb000"` for dimmer, red, green, blue, strobe, mode, speed.

"Open" cables rely on the PC for timing. If lights flicker, lower `[dmx] fps`; if that is not enough, an Enttec DMX USB
Pro (or compatible) does the timing itself and only needs `driver = "pro"`.

The 9 spots: 1 on the game master, 6 on the players, and 2 on the dragon (group `dragon` in the scene builder).

## Smoke

- **Room**: only through DMX. Do not switch its power: the heater needs minutes to warm up.
- **Mist**: a smart plug works only if the machine starts by itself when power comes back. Test: switch it on, unplug it, plug
  it back in. If it stays off (soft-touch button), use an ESP32 with a relay or optocoupler across that button.
  Also set an auto-off timer in the plug itself (Shelly and Tasmota both have one) as a second safety.
- For a Shelly plug (Gen2 or later), set its MQTT prefix to `shelly-mist`; the topic is then
  `shelly-mist/command/switch:0` ([documentation](https://shelly-api-docs.shelly.cloud/gen2/Components/FunctionalComponents/Switch)).

## Hue

Press the button on the bridge, then `stage hue-pair <bridge ip>`. It prints the key and the id of each light. The bridge takes about 10
commands per second for all lights together, so Hue does the slow ambience and the DMX spots do the fast effects.

## Infrared candles

The Broadlink RM4 Mini repeats the candle remote's buttons. It needs 2.4 GHz WiFi and a clear line of sight to the candles.

1. Add the hub to WiFi with the Broadlink app, and turn off **Lock device** in its settings there.
2. `stage ir-find` prints its IP: put it in `[infrared] host`, and reserve that address in the router.
3. Learn the buttons, pressing each one on the remote when asked. For our remote (ON, OFF, then the colours used by the
   starter scenes):

   ```bash
   stage ir-learn candles-on candles-off candles-red candles-orange candles-blue candles-purple
   ```

   Blue is top right, orange is under red, purple is right of the light blue in the third row. Add the other colours the
   same way, with any names. Skip the timers, Mode and Multi Color: they make the candles change by themselves.
4. `stage ir-press candles-red` to test. Reload the scene builder, and add buttons to scenes under "Candles".

The candles never answer: a missed command goes unnoticed, and a scene cannot fade them. Scenes press ON before the
colour, in case the candles are off. All candles change together. A scene without candle buttons leaves them as they are, and so does **Stop everything**.

## LED strip

Install WLED from its web page, set the number of LEDs, and put its IP in `[wled] host`. The example splits 120 LEDs into
the four sides of the TV; adjust `start` and `count`.

## Better voice for the dragon

dragonvoice already accepts any program that writes a wav file: `[voice] engine = "command"` and `command = [...]` in the dragon's
config. A paid service then only needs a small script; the dragon effects and the jaw movement stay the same.

# Dragon v2 — bill of materials

For one head: 4 tentacle winches (2 segments × 2 cable pairs), the jaw, and one spare or
base-rotation servo. Prices as listed on 2026-11-23; "—" = not checked.

## Electronics

| Qty | Part | Why | Link | ≈ Price |
|---|---|---|---|---|
| 1 | ESP32-S3-DevKitC-1-N16R8 (Mouser 356-ESP32S3DKC1N16R8) | controller, 8 MB PSRAM for the eyes | [Walmart listings](https://www.walmart.com/c/kp/esp32-s3-devkitc-1) · [Zaitronics](https://zaitronics.com.au/products/esp32-s3-devkitc-1-n16r8) | $12–16 |
| 6 | Waveshare ST3215 servo, **12 V version** (SKU 22414, 30 kg·cm) | 4 winches + jaw + spare/base | [Waveshare](https://www.waveshare.com/st3215-servo.htm?sku=22414) · [DFRobot](https://www.dfrobot.com/product-2962.html) | $20–22 each |
| 1 | Waveshare Bus Servo Adapter (A) | ESP32 UART ↔ servo bus, 12 V to the servos | [Waveshare](https://www.waveshare.com/product/modules/bus-servo-adapter-a.htm) · [docs](https://docs.waveshare.com/Bus_Servo_Adapter_A) | $5 |
| 2 | GC9A01 1.28" round 240×240 SPI display, Waveshare module | eyes | [Waveshare](https://www.waveshare.com/1.28inch-lcd-module.htm) | — |
|  | *or* Adafruit #6178 (EYESPI; needs breakout + cable per eye) |  | [Jameco](https://www.jameco.com/z/6178-Adafruit-Industries-Adafruit-1-28-Inch-240x240-Round-TFT-LCD-Display-with-MicroSD_2883815.html) | $23 each |
| 1 | Mean Well LRS-100-12 (12 V 8.5 A) — enclose the mains terminals, or use a ≥8 A 12 V brick | servo power | [Parts Express](https://parts-express.com/Mean-Well-MW-LRS-100-12-12-VDC-8.5A-100W-Regulated-Switching-Power-Supply-320-3161) | — |
| 1 | Pololu D36V28F5 (12 V → 5 V, 3.2 A) | ESP32 + screens | [Pololu](https://www.pololu.com/product/3782) | $22 |
| — | Smoke pump relay, WS2812 flame LEDs | reused from v1 | — | — |

## Mechanics

| Qty | Part | Why | Link | ≈ Price |
|---|---|---|---|---|
| 10 | 623ZZ bearings 3×10×4 | 1 per winch | [VXB 10-pack](https://vxb.com/de/products/623zz-10-bearing-shielded-3x10x4-miniature) | $7–9 |
| 3 m | PTFE tube 4 mm OD / 2 mm ID | Bowden housings | [Capricorn TL](https://www.digitmakers.ca/products/capricorn-tl-series-ptfe-bowden-tube) · [Partsbuilt](https://www.partsbuilt.com/ptfe-tube-standard-white-od-4mm-id-2mm/) | $15.50/m |
| 1 | Braided Dyneema line 50 lb (~0.36 mm) | tentacle cables (Palomar/uni knots) | [SpiderWire Stealth](https://www.walmart.com/ip/SpiderWire-Stealth-Superline-Moss-Green-50lb-22-6kg-Fishing-Line/43926723) | — |
| 1 | M2/M3 stainless hex screw kit with nuts | servo and winch screws | [Vigrue kit](https://www.walmart.com/ip/743528976) | $30 |
| 4 | 35 mm clear glass cabochons | domed lenses over the eyes | [Fire Mountain Gems](https://www.firemountaingems.com/3511CB.html) | — |
| ~1 kg | PETG filament | winches, tentacle | — | — |

Rough total (electronics + winches): $250–300, mostly the six servos.

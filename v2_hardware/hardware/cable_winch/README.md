# ST3215 cable winch

One serial bus servo (Waveshare ST3215 / Feetech STS3215) driving one **antagonistic cable
pair** of the tentacle neck: a double-groove pulley on the horn with one cable wound each way,
so turning the servo pulls one cable in and pays the other out by the same length.
A 623 bearing in the pulley, held by a bridge, takes the cable tension off the servo shaft.

![assembly](assembly.png)

| File | |
|---|---|
| `st3215_cable_winch.scad` | parametric source (OpenSCAD); all sizes at the top |
| `stl/st3215_winch_plate.stl` | base + U frame + cable wall with Bowden sockets |
| `stl/st3215_winch_pulley.stl` | double-groove pulley |
| `stl/st3215_winch_bridge.stl` | bearing bridge (already flipped for printing) |

Re-export after changing parameters:
`for p in plate pulley bridge; do openscad -o stl/st3215_winch_$p.stl -D "part=\"$p\"" st3215_cable_winch.scad; done`
(`-D count=4` on the plate puts four winches side by side on one plate.)

## Before printing: check with calipers

Servo sizes come from Waveshare's drawing. These were **measured off the drawing's side view**
and are worth checking on a real servo (all from the servo's flat bottom face):

- `horn_face_z` = 35.1 mm, top face of the horn disc
- `servo_top_z` = 33.2 mm, highest point of the case
- `underside_protrusion` = 2.8 mm, idler disc / connector below the bottom face

Also check the horn's 4 holes: the drawing shows Ø2.5 (tap size for M3). `horn_screw_d` is
3.2 mm, which passes M3 or M2.5 screws.

## Hardware per winch

- 4× M2×8 screws: servo to plate, from below (the servo's bottom face has M2 threads)
- 4× M3×8 screws: pulley to horn (heads sink into the pulley, screws end inside the horn disc)
- 1× 623ZZ bearing (3×10×4), pressed into the top of the pulley
- 1× M3×16 screw as the bearing axle, self-tapped into the bridge (+ a nut on top to lock it)
- 2× M3×10 screws: bridge to the frame (self-tapping into the posts)
- 4 mm OD / 2 mm ID PTFE tube as Bowden housing, and braided line (Dyneema/PE, 0.5–0.8 mm)
  or 1 mm steel cable

## Assembly

1. Set the servo to its middle position (2047) before fitting the pulley.
2. Drop the servo into the frame, horn up, and screw it from below (4× M2).
3. Screw the pulley onto the horn (4× M3).
4. Cables: thread each one from a groove root through its anchor hole and knot it on top of
   the hub. Wind the **lower groove's cable clockwise** and the **upper one anticlockwise**
   (seen from above), about half a turn each, so they leave towards the cable wall on opposite
   sides of the pulley, each straight into its socket.
5. Press the 623 bearing into the pulley, fit the bridge (2× M3), and screw the axle in from
   the top through the bridge into the bearing.
6. Push the PTFE tubes into the sockets. The tubes run to the tentacle base; the housing takes
   the compression, so the cable tension does not pull on the frame.

## Print settings

PETG or PLA+, 0.2 mm layers, 4 perimeters, 40% infill. Pulley flat on its bottom face;
plate on its base; bridge as exported (upside down). If the bearing is loose or too tight,
adjust `press_fit`.

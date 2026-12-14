// Cable winch for one ST3215 / STS3215 serial bus servo (dragon v2 tentacle).
//
// One servo drives one antagonistic cable pair: a double-groove pulley on the horn,
// one cable wound each way, so turning the servo pulls one cable in and pays the other out.
// Both cables leave towards -X through Bowden tube sockets in the cable wall.
// A bridge over the pulley carries a 623 bearing, so the cable tension loads the
// bearing instead of the servo's output shaft.
//
// Parts (set `part` or use the export script):
//   "plate"    base plate + posts + cable wall, holds the servo from below
//   "pulley"   double-groove pulley, bolts onto the servo horn
//   "bridge"   bearing bridge, screws onto the posts
//   "assembly" everything with a dummy servo, for checking only
//
// Servo dimensions are from Waveshare's ST3215 drawing (ST3215-2D.zip, 2022-06-08).
// Heights marked (*) were measured from the drawing's side view: check them with
// calipers on your servo before printing.
//
// Hardware per winch:
//   4x M2 x 8  servo to plate (from below)      4x M3 x 8  pulley to horn
//   1x 623ZZ bearing (3x10x4) in the pulley     1x M3 x 16 bearing axle (+ nut on top)
//   2x M3 x 10 bridge to posts                  4 mm OD PTFE tube (2 mm ID) as Bowden housing

part = "assembly";  // [assembly, plate, pulley, bridge]
count = 1;          // winches side by side on one plate (plate only)

$fn = 64;
eps = 0.01;

// ---------------------------------------------------------------- servo (ST3215)
// Origin: output axis, on the servo's bottom face. Body extends towards +X.
servo_len = 45.22;
servo_wid = 24.72;
servo_axis_to_end = 10.11;          // axis to the near end
horn_d = 19.2;
horn_bolt_circle = 14;              // 4 holes, 90 degrees apart
horn_face_z = 35.1;                 // (*) horn top face above the servo bottom face
horn_disc_t = 2.3;                  // (*)
servo_top_z = 33.2;                 // (*) highest case point under the pulley
underside_protrusion = 2.8;         // (*) idler disc / connector below the bottom face
bottom_holes = [[8.3, 10.25], [8.3, -10.25], [29.0, 10.25], [29.0, -10.25]];  // M2, bottom face

// ---------------------------------------------------------------- choices
cable_r = 12;            // groove root radius: 1 servo turn = 2*pi*12 = 75 mm of cable
flange_r = 15;
groove_w = 3;            // fits ~0.5-1 mm braided line or cable, several turns
flange_t = 1.5;
mid_flange_t = 2;
horn_recess = 0.8;       // centring recess for the horn disc
hub_h = 3.2;             // hub above the grooves: puts the bearing above the screw heads
hub_r = 11;
horn_screw_d = 3.2;      // clearance for M3 (also fits M2.5) -- check your horn's thread
horn_screw_len = 8;
horn_screw_head_d = 6;
center_screw_head_d = 7; // the horn's own centre screw stays in place
center_screw_head_h = 2.5;
bearing_d = 10;          // 623ZZ: 3 x 10 x 4
bearing_t = 4;
press_fit = 0.05;        // add to bearing_d if your printer prints holes small

plate_t = 4;
standoff_h = underside_protrusion + 0.7;
standoff_d = 6;
post_gap = 2.5;          // pulley flange to post
post_t = 5;
post_w = 10;             // along X
wall_x = -26;            // inside face of the cable wall
wall_t = 6;
tube_od = 4.2;           // PTFE Bowden tube socket
tube_depth = 6;
cable_hole_d = 2;
module_wid = 2 * (flange_r + post_gap + post_t);   // plate width per winch
plate_end_x = servo_len - servo_axis_to_end + 4;

// derived heights (z = 0 on the plate's top face)
servo_z = standoff_h;                          // servo bottom face
horn_z = servo_z + horn_face_z;
pulley_z0 = horn_z - horn_recess;              // pulley bottom face
groove_h = 2 * flange_t + 2 * groove_w + mid_flange_t;
pulley_h = groove_h + hub_h;
pulley_z1 = pulley_z0 + pulley_h;              // pulley top face
groove1_z = pulley_z0 + flange_t + groove_w / 2;                           // cable leaving at +Y
groove2_z = pulley_z0 + flange_t + groove_w + mid_flange_t + groove_w / 2; // cable leaving at -Y
bridge_gap = 0.5;
bridge_z0 = pulley_z1 + bridge_gap;
bridge_t = 6;
post_top_z = bridge_z0;

assert(pulley_z0 - servo_z > servo_top_z + 0.5, "pulley would rub on the servo case");
// screw heads (3 mm tall) must end below the bearing seat
assert(horn_recess + horn_screw_len - (horn_disc_t - 0.3) + 3 <= pulley_h - bearing_t - 0.2,
       "bearing would sit on the horn screw heads");

// ---------------------------------------------------------------- pulley
module pulley() {
    difference() {
        rotate_extrude() polygon([
            [0, 0], [flange_r, 0],
            [flange_r, flange_t], [cable_r, flange_t + 0.6],
            [cable_r, flange_t + groove_w - 0.6], [flange_r, flange_t + groove_w],
            [flange_r, flange_t + groove_w + mid_flange_t],
            [cable_r, flange_t + groove_w + mid_flange_t + 0.6],
            [cable_r, flange_t + 2 * groove_w + mid_flange_t - 0.6],
            [flange_r, flange_t + 2 * groove_w + mid_flange_t],
            [flange_r, groove_h], [hub_r, groove_h], [hub_r, pulley_h], [0, pulley_h],
        ]);
        // sits on the horn disc
        translate([0, 0, -eps]) cylinder(d = horn_d + 0.4, h = horn_recess + eps);
        translate([0, 0, -eps]) cylinder(d = center_screw_head_d, h = horn_recess + center_screw_head_h);
        // 4 screws into the horn, heads sunk so the screws end inside the horn disc
        head_floor = horn_recess + horn_screw_len - (horn_disc_t - 0.3);
        for (a = [0 : 90 : 270]) rotate(a) translate([horn_bolt_circle / 2, 0, 0]) {
            translate([0, 0, -eps]) cylinder(d = horn_screw_d, h = pulley_h + 1);
            translate([0, 0, head_floor]) cylinder(d = horn_screw_head_d, h = pulley_h);
        }
        // bearing in the top, axle clearance below it
        translate([0, 0, pulley_h - bearing_t]) cylinder(d = bearing_d + press_fit, h = bearing_t + eps);
        translate([0, 0, -eps]) cylinder(d = 4, h = pulley_h);
        // cable anchors: from each groove root to a knot pocket in the top face
        for (g = [[0, flange_t + groove_w / 2], [180, flange_t + groove_w + mid_flange_t + groove_w / 2]])
            rotate(g[0] + 45) {
                translate([cable_r - 3.5, 0, g[1]]) rotate([0, 90, 0]) cylinder(d = 1.6, h = 4, $fn = 16);
                translate([cable_r - 3, 0, g[1]]) cylinder(d = 2.4, h = pulley_h, $fn = 16);
            }
    }
}

// ---------------------------------------------------------------- plate
module winch_plate() {
    difference() {
        union() {
            // base
            translate([wall_x - wall_t, -module_wid / 2, -plate_t])
                cube([plate_end_x - wall_x + wall_t, module_wid, plate_t]);
            // servo standoffs
            for (h = bottom_holes) translate([h[0], h[1], -eps]) cylinder(d = standoff_d, h = standoff_h + eps);
            // side walls from the cable wall to the posts carrying the bridge (a stiff U frame)
            for (s = [-1, 1]) translate([wall_x - eps, s > 0 ? flange_r + post_gap : -module_wid / 2, -eps])
                cube([post_w / 2 - wall_x + eps, post_t, post_top_z + eps]);
            // cable wall
            translate([wall_x - wall_t, -module_wid / 2, -eps]) cube([wall_t, module_wid, groove2_z + 6]);
        }
        // M2 screws from below, heads sunk in the plate
        for (h = bottom_holes) translate([h[0], h[1], -plate_t - eps]) {
            cylinder(d = 2.3, h = plate_t + standoff_h + 1, $fn = 20);
            cylinder(d = 4.2, h = 2, $fn = 24);
        }
        // room for the servo's plug and cable
        translate([14, -8.5, -plate_t - 1]) cube([plate_end_x, 17, plate_t + 2]);
        // bridge screws (M3 self-tapping into the posts)
        for (s = [-1, 1]) translate([0, s * (flange_r + post_gap + post_t / 2), post_top_z - 12])
            cylinder(d = 2.6, h = 13, $fn = 20);
        // Bowden tube sockets, each in line with its groove and tangent point
        for (c = [[cable_r, groove1_z], [-cable_r, groove2_z]]) translate([wall_x + eps, c[0], c[1]])
            rotate([0, -90, 0]) {
                cylinder(d = cable_hole_d, h = wall_t + 1, $fn = 20);
                translate([0, 0, wall_t - tube_depth]) cylinder(d = tube_od, h = tube_depth + 1, $fn = 24);
            }
        // mounting holes (M3) in the plate corners
        for (x = [wall_x - wall_t + 4, plate_end_x - 4], y = [-1, 1])
            translate([x, y * (module_wid / 2 - 4), -plate_t - 1]) cylinder(d = 3.4, h = plate_t + 2, $fn = 20);
    }
}

// ---------------------------------------------------------------- bridge
module bridge() {
    difference() {
        union() {
            translate([-post_w / 2, -module_wid / 2, 0]) cube([post_w, module_wid, bridge_t]);
            // touches only the bearing's inner ring
            translate([0, 0, -bridge_gap + 0.2]) cylinder(d = 4.6, h = bridge_gap - 0.2 + eps);
        }
        translate([0, 0, -1]) cylinder(d = 2.6, h = bridge_t + 2, $fn = 20);   // M3 axle, self-tapping
        for (s = [-1, 1]) translate([0, s * (flange_r + post_gap + post_t / 2), -1]) {
            cylinder(d = 3.4, h = bridge_t + 2, $fn = 20);
            translate([0, 0, bridge_t - 2.5 + 1]) cylinder(d = 6, h = 3, $fn = 24);
        }
    }
}

// ---------------------------------------------------------------- dummy servo (checking only)
module dummy_servo() {
    color("#333") translate([-servo_axis_to_end, -servo_wid / 2, 0]) cube([servo_len, servo_wid, servo_top_z]);
    color("#999") translate([0, 0, horn_face_z - horn_disc_t]) cylinder(d = horn_d, h = horn_disc_t);
    color("#999") translate([0, 0, -2.1]) cylinder(d = horn_d, h = 2.1);
}

module cable_paths() {
    color("red") for (c = [[cable_r, groove1_z], [-cable_r, groove2_z]])
        translate([wall_x - wall_t - 20, c[0], c[1]]) rotate([0, 90, 0]) cylinder(d = 0.8, h = 20 + wall_t - wall_x, $fn = 8);
}

if (part == "plate") {
    for (i = [0 : count - 1]) translate([0, i * module_wid, 0]) winch_plate();
} else if (part == "pulley") {
    pulley();
} else if (part == "bridge") {
    translate([0, 0, bridge_t]) rotate([180, 0, 0]) bridge();   // print upside down
} else {
    color("#5a8") winch_plate();
    translate([0, 0, servo_z]) dummy_servo();
    color("#e9b44c") translate([0, 0, pulley_z0]) pulley();
    color("#7ab") translate([0, 0, bridge_z0]) bridge();
    cable_paths();
}

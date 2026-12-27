# Upper lid with two 2.4" screens

`upper_lid_twin_screens.stl` replaces `upper_lid_5inch.stl`. The 5" window that stood on its
end is gone. In its place, two openings take the glass of **two Waveshare 2.4inch LCD
Modules** (240x320, ILI9341, SPI), standing upright, **each centred in its own half of the
face**: split the 109.6 mm face down the middle and each screen sits in the middle of its half.
The boards are 11.5 mm apart and 5.75 mm in from each end. The plate between them is a bezel:
print or paint it black and the band reads as one wide screen, like the film's. The glass sits
**flush with the face**. The lid's middle panel line runs down the centre of that bezel.

Placement follows the film: measured from a film still against the width of the centre slab,
the screens start 0.54 widths below the top and are 0.53 widths tall, so on this 109.6 mm lid
the glass starts 59 mm down and is 60 mm tall. Paint the body and mask a full-width band at
the glass height: the black PETG then runs edge to edge like the film's screens.

![compared with the film](front_vs_film.png)

## Sensors, above the screens

The distance and tilt sensors are built into this lid too, in the free plate above the
glass (the lower lid is where the battery straps on, so they moved up here). From the
front, two small windows sit side by side above the screens, centred as a pair:

| Cradle | Board | What it does |
|---|---|---|
| Window pair, left (from the front, right) | VL53L0X "floor", tilted 60° down | looks at the floor about 12 cm in front of him, for table edges and stairs. Near the middle so it doesn't see his legs. A closed hood behind its window means you never see into the body through it. |
| Window pair, right | VL53L0X "ahead", flat | looks straight out, for obstacles |
| Off to the side, above them, no window | MPU-6050 (GY-521) | tilt: knows when he's tipped over |

The floor angle is set for windows about 210 mm off the floor (the top of the screens is
about 185 mm up, Gabe's estimate). If he ends up much taller or shorter, change
`FLOOR_DOWN_DEG` and regenerate. Boards drop in from behind; a dab of hot glue holds each.
Run **Recalibrate sensors** in the tray once it's all in place.

![inside and front](upper_lid_sensors.png)

## Screen fit (Dec 27, with the screens in hand)

![front and back](screen_mount.png)

- **Screens go in flipped:** wires come in at the bottom, so the panel's dead strip (the flex
  end) is at the top.
- **The face covers what isn't picture:** a 0.6 mm lip in front of the glass, with the window
  8 mm in at the top (the dead strip) and 2 mm in at the bottom and both sides (the white rim).
  The window is 38.7 x 51.0 mm per screen. The boards sit 0.6 mm further back to make room.
- **No screws through the face** (it's too thin). Each board's inner long edge slides under the
  lip of the rail down the middle (1.5 mm over the board). The outer edge is held by a printed
  strap (`screen_strap.stl`, print two, flat) screwed at both ends into posts beside the board.

## Parts
- 2 x Waveshare 2.4inch LCD Module (240x320, ILI9341, SPI), board 70.5 x 43.3 mm
- 2 x `screen_strap.stl` and 4 x M2.5 screws, **5 or 6 mm long** (longer ones could reach the
  face: the post holes stop 1.2 mm short of it)
- 2 x VL53L0X (GY-VL53L0XV2, 25 x 10.7 mm) and 1 x MPU-6050 (GY-521): measure yours, the sizes are at the top of `cad/sensors/make_sensor_lid.py`

## Print
Face down, as it comes, like the original lid. PETG, no supports (the rail's lip is a short
1.5 mm overhang). Straps flat.

## Fit
0. **Laser boards go in pins up.** The chip sits 1.8 mm below the middle of the board (toward
   the edge away from the pins), and both windows are placed for that.
1. Each screen, wires toward the bottom of the lid: tilt the board, slide its inner long edge
   under the middle rail's lip, then lay it flat into its pocket, glass into the window.
2. Lay a strap over its outer edge and screw both ends into the posts (M2.5 x 5-6, snug, don't
   crank it: it's self-tapping into PETG).
3. If any white still shows at the edge of a window, a black marker hides it, or say so and the
   insets change (`VIEW_IN_*` in `make_screen_lid.py`).

## Test caps (no glue)
`make_sensor_caps.py` makes three press-fit caps that hold the sensor boards in their cradles
while you test, so nothing has to be glued yet: `cap_ahead_laser.stl`, `cap_floor_laser.stl`
(a plug for the back of the 60° hood) and `cap_tilt_mpu.stl`. Each has a channel at the pin
edge for the wires and only presses on the board's ends or edges. They're laid flat, no
supports. If one is too tight, scale it to 99% across (X/Y) in the slicer.

## Credit
A remix of the TARS-AI V3 upper lid by the TARS-AI community, under the same licence as the
original (CC BY-NC-SA: credit, non-commercial, share alike). Regenerate with
`python3 make_screen_lid.py`.

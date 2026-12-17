# Sensor mounts

Two small prints for TARS's distance and tilt sensors. They're our own add-ons. The TARS
parts aren't changed, so nothing here touches the community files in `cad/tars`.

![The parts](sensor_mounts.png)

| File | What it holds | Size | PETG |
|---|---|---|---|
| `sensor_pod.stl` | both VL53L0X distance sensors | 31 × 16 × 42 mm | about 6.5 g |
| `tilt_sensor_tray.stl` | the MPU-6050 tilt sensor | 40 × 21 × 6 mm | about 2 g |

Sized for the usual Amazon boards: **GY-VL53L0XV2** (25 × 10.7 mm) and **GY-521** (21 × 16 mm).
Measure yours first. If they're different, change `BOARD_VL53` / `BOARD_MPU` at the top of
`make_sensor_mounts.py` and run it again (needs Python with numpy and scikit-image).

## Printing

- **Pod:** print it **open back down** on the bed, as the file comes. No supports: the slanted
  face is 45°, and the two window tops are short bridges. 3 walls, 20% infill, no brim.
- **Tray:** flat side down, as it comes. No supports.

## How it works

- **Pod, top window:** the "ahead" sensor looks straight out of his front, for obstacles.
- **Pod, slanted window:** the "floor" sensor looks forward and down at 45°, at the floor just
  in front of him, so it sees a table edge or a stair before he steps off it.
- The boards drop in **from the open back**, chip facing the window. Each sits on two small
  ribs at its ends, so nothing on the front of the board touches the plastic. They're loose
  on purpose; no exact fit needed. **A dab of hot glue at each end** holds them.
- The pod's open back goes flat against the **front of the lower lid**. The lid closes it.

## Fitting

1. **Solder wires straight to the boards** (or pins pointing backwards, cut short). You need
   VIN (3.3 V), GND, SCL and SDA on all three boards, plus XSHUT on the **floor** sensor
   (to GPIO 17; see `pi/README.md`). Join the matching wires inside the pod, so only five
   wires go into the body: 3.3 V, GND, SCL, SDA, XSHUT.
2. Glue both laser boards into the pod.
3. **Where it goes:** bottom middle of the lower lid's front, as low as it can sit. Put the
   pod there and check the inside of the lid behind it before drilling: miss the battery
   and its strap slots.
4. Mark and drill through the lid: **two 3.2 mm holes** at the pod's two screw bosses, and
   **one 8 mm hole** in the middle of the pod's outline for the wires.
5. Feed the wires through the big hole, then fix the pod with **two M3x12 screws** from
   inside the lid into the bosses (they cut their own thread in the 2.7 mm holes; don't
   overtighten). A strip of VHB tape on the back rim is optional.
6. **Tilt tray:** glue the MPU-6050 in (pin row on the open side) and fix the tray inside
   the lid, near the wire hole: two M3 screws in the slots, or VHB tape. Any spot that's
   fixed to the body works, since he learns which way is up when calibrated.
7. Run the wires to the Pi's I2C pins and power, then calibrate on the floor:
   `python3 -m tars.calibrate sensors` on the Pi (see `pi/README.md`), and set `sensors_enabled` to
   true.

The floor sensor ends up about 4 cm from the floor it's looking at, inside the VL53L0X's range.
The calibration records the real distance, so the exact height doesn't matter.

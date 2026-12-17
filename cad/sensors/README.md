# Sensor lid

`lower_lid_sensors.stl` is a reprint of TARS's **lower lid** with all three sensors built in
behind it. From the front you only see two small windows in the middle panel; nothing sticks
out, so he keeps the clean TARS look. It replaces `lower_lid.stl`.

![The sensor lid](sensor_lid.png)

Inside the lid, above the sound card frame:

| Cradle | Board | What it does |
|---|---|---|
| Top | MPU-6050 (GY-521) | tilt: knows when he's tipped over |
| Middle | VL53L0X "ahead" | looks straight out the upper window, for obstacles |
| Lower, at 45° | VL53L0X "floor" | looks out and down through the lower window at the floor about 6–7 cm ahead, for table edges and stairs |

Sized for the usual Amazon boards: **GY-VL53L0XV2** (25 × 10.7 mm) and **GY-521** (21 × 16 mm).
Measure yours first; if they differ, change `VL53` / `MPU` at the top of `make_sensor_lid.py`
and run it again (`pip install manifold3d trimesh`).

## Printing

Same as the original lid: front face down, as the file comes, 3 walls, 20% infill. The
windows are short bridges and the 45° cradle prints without supports. Keep supports
(tree) out of the cradles if your slicer adds them; they're open to the top.

## Fitting

1. **Solder wires straight to the boards** (or pins pointing away from the chip side, cut
   short). All three need VIN (3.3 V), GND, SCL and SDA; the **floor** sensor also needs XSHUT
   (to GPIO 17, see `pi/README.md`). Join the matching wires inside the lid, so only five run
   to the Pi: 3.3 V, GND, SCL, SDA, XSHUT.
2. Drop each laser board into its cradle **chip side toward the window**. It sits on small
   ribs at its ends, so nothing on the board touches the plastic. The 45° one slides in from
   above and behind. A **dab of hot glue** at each end holds it; no exact fit needed.
3. Tilt sensor: board on the ledge in the top cradle, pin row on the open side, a dab of glue.
4. Fit the lid as usual (2 × M3x12, same as the original).
5. Set `"sensors_enabled": true` in `tars.json` on the Pi, stand him upright on a flat floor
   and run `python3 -m tars.calibrate sensors`, then `sudo systemctl restart claude-tars`.

## License

This is a modified version of the TARS-AI Community's `lower_lid.stl`, so it carries the
same CC-BY-NC 4.0 license and credit as the files in `cad/tars` (see
`cad/tars/ATTRIBUTION.md`). Free for personal, non-commercial use.

"""Builds three slip-in caps for the sensor cradles on upper_lid_twin_screens.stl, so the
boards can be held in for testing without glue:
  cap_ahead_laser.stl   presses the ahead VL53L0X onto its ribs
  cap_floor_laser.stl   plugs the open back of the 60-degree floor sensor's hood
  cap_tilt_mpu.stl      holds the MPU-6050 down on its ledge
Each is a press fit in its cradle and has a channel along the pin edge for the wires.
They only press on the board's ends or edges, never on the parts in the middle.
  python make_sensor_caps.py        (needs: pip install manifold3d trimesh)
Every cap is laid flat for printing, no supports.
"""
import math
import os
import sys

import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_screen_lid as L  # noqa: E402

s = L.s
box = s.box
FIT = 0.1          # each side: a press fit in PETG. Too tight: scale the cap 99% across in the slicer
PLATE = 1.6        # the cap's top plate, sitting on the cradle walls
NOTCH = 17.0       # width of the wire channel (six pins at 2.54 mm, with room for the solder)
NOTCH_IN = 3.5     # how far in from the pin edge the channel reaches


def save(m, name):
    mesh = m.to_mesh()
    tm = trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=True)
    tm.apply_translation(-tm.bounds[0])
    path = os.path.join(HERE, name)
    tm.export(path)
    return path, tm


def flip(m):
    """Plate down on the bed."""
    return m.rotate([180, 0, 0])


def ahead_cap():
    tp = L.SENSOR_TP
    ix, iy = s.VL53[0] / 2 + 0.8, s.VL53[1] / 2 + s.FIT          # the cradle's pocket
    z_board = tp + s.STANDOFF + 1.6                                # back of the board
    z_top = z_board + 1.2                                          # top of the cradle walls
    plate = box((-ix - s.WALL, -iy - s.WALL, z_top), (ix + s.WALL, iy + s.WALL, z_top + PLATE))
    plug = box((-ix + FIT, -iy + FIT, z_board), (ix - FIT, iy - FIT, z_top + 0.1))
    # touch the board only at its ends (over the ribs); the middle stays 0.6 mm clear
    plug -= box((-11.5, -iy, z_board - 1), (11.5, iy, z_board + 0.6))
    # wires: pins up, so the pin edge is +b
    notch = box((-NOTCH / 2, iy - NOTCH_IN, z_board - 1), (NOTCH / 2, iy + s.WALL + 1, z_top + PLATE + 1))
    return flip(plate + plug - notch)


def mpu_cap():
    tp = 5.0                                                       # as in make_screen_lid
    ix, iy = s.MPU[0] / 2 + 0.6, s.MPU[1] / 2 + 0.6
    z_board = tp + 2.0 + 1.6
    z_top = tp + 2.0 + 1.6 + 1.0
    open_b = iy - 3.2                                              # the cradle is open past here (pin row)
    plate = box((-ix - s.WALL, -iy - s.WALL, z_top), (ix + s.WALL, open_b, z_top + PLATE))
    ring = box((-ix + FIT, -iy + FIT, z_board), (ix - FIT, open_b, z_top + 0.1))
    ring -= box((-ix + 1.3, -iy + 1.3, z_board - 1), (ix - 1.3, open_b + 1, z_top))   # edges only
    return flip(plate + ring)


def floor_cap():
    tp = L.SENSOR_TP
    oz = tp + 4.5
    deg = L.FLOOR_DOWN_DEG
    f_solid, _, f_void = s.floor_cradle(oy=0.0, oz=oz, tp=tp, down_deg=deg, depth=14.8,
                                        start=(4.0, 3.0), flare_deg=13.0, voids=True)
    drop = oz * math.tan(math.radians(deg))
    hw = s.VL53[0] / 2 + 0.8 + s.WALL
    hood_lo = 108.5 - (L.WIN_X + drop + L.FLOOR_LIFT)
    cradle = f_solid + (box((-hw, hood_lo, tp - 0.2), (hw, 4.0, oz + 2.0)) - f_void)
    top_b, top_z = cradle.bounding_box()[4], cradle.bounding_box()[5]

    ix, iv = s.VL53[0] / 2 + 0.8, s.VL53[1] / 2 + s.FIT
    # in the board's frame: x across, v up the board (pins at -v), w out of its face.
    # The board's back is at w = -1.6; the plug fills the slot behind it.
    plug = box((-ix + FIT, -iv + FIT, -60), (ix - FIT, iv - FIT, -1.6))
    plug -= box((-11.5, -iv, -1.6 - 0.6), (11.5, iv, 0))                    # ends only
    plug -= box((-NOTCH / 2, -iv - 1, -61), (NOTCH / 2, -iv + NOTCH_IN, 0))  # wire channel, pin edge

    def place(m):
        return m.rotate([180 - deg, 0, 0]).translate([0, 0, oz])

    # keep what's inside the hood, plus 1.5 mm proud of its opening to pull it out by
    keep = box((-20, -40, 0), (20, top_b + 1.5, top_z + 1.5))
    p = (place(plug) ^ keep) - cradle
    # back to the board frame, board end down on the bed
    p = p.translate([0, 0, -oz]).rotate([-(180 - deg), 0, 0]).rotate([180, 0, 0])
    return p


if __name__ == "__main__":
    for name, m in (("cap_ahead_laser.stl", ahead_cap()), ("cap_floor_laser.stl", floor_cap()),
                    ("cap_tilt_mpu.stl", mpu_cap())):
        path, tm = save(m, name)
        print(f"{name}: watertight={tm.is_watertight} size={[round(v, 1) for v in tm.extents]}")

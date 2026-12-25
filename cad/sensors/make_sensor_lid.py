"""Builds lower_lid_sensors.stl: TARS's lower lid with the distance and tilt sensors built in
behind it. From the front, only two small windows show, in the middle panel.

  python make_sensor_lid.py        (needs: pip install manifold3d trimesh)

It starts from the community lower_lid.stl (CC-BY-NC 4.0, see cad/tars/ATTRIBUTION.md; this
modified version carries the same license) and adds:
  - a cradle for the "ahead" VL53L0X, flat behind a window, looking straight out
  - a cradle for the "floor" VL53L0X, tilted 45 degrees, looking out and down at the floor
  - a cradle for the MPU-6050 tilt sensor
all above the sound card frame, so nothing collides with what's already on the lid.
Boards drop in from the inside; a dab of hot glue holds each one.

Lid frame used here: x up TARS (toward the screw-hole edge; the hook-tab edge is at the
bottom), y across, z into the body (z = 0 is the front face). The cradles are drawn in their
own frame (a across, b up, centred on a = 0) and turned into place by place_all().
"""
import os

import manifold3d as mf
import numpy as np
import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
LID = os.path.join(HERE, "..", "tars", "A. Required", "B. Torso", "lower_lid.stl")
OUT = os.path.join(HERE, "lower_lid_sensors.stl")

VL53 = (25.0, 10.7)        # GY-VL53L0XV2 board, measure yours
MPU = (21.2, 16.4)         # GY-521 board
TP = 0.95                  # the lid's plate is this thick above the sound card frame
CX = 0.0                   # cradles are drawn centred on a = 0, then moved
ACROSS = 72.0              # middle of the free plate, across TARS (lid y)
UP_SHIFT = -26.5           # cradle b positions + this = height on the lid (lid x)
WALL = 1.6
STANDOFF = 1.8             # board sits this far behind its window wall, on ribs at its ends
WIN = (7.0, 4.4)           # window in front of each laser chip: just what its 25-degree view
                           # needs, so only the black chip shows through, not the board
CHIP_OFF = 1.8             # the laser chip isn't in the middle of the board: it sits this far
                           # toward the bottom edge (the one away from the pins), off Gabe's photo
FIT = 0.3                  # clearance each side across the board's short side (0.6 mm in all:
                           # a sliding fit in PETG), so the chip lines up with its window


def box(lo, hi):
    lo, hi = np.array(lo, float), np.array(hi, float)
    return mf.Manifold.cube(list(hi - lo)).translate(list(lo))


def to_manifold(mesh):
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(mesh.vertices, np.float32),
                               tri_verts=np.asarray(mesh.faces, np.uint32)))


def lid_in_frame():
    m = trimesh.load(LID)
    m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(45), [0, 0, 1]))
    shift = -m.bounds[0]
    m.apply_translation(shift)
    return m, shift


def ahead_cradle(cy=72.0, tp=None):
    """Board flat against the plate, chip facing out through a window. tp: plate thickness
    in front of it (defaults to this lid's TP)."""
    TP_ = TP if tp is None else tp
    ix, iy = VL53[0] / 2 + 0.8, VL53[1] / 2 + FIT           # loose along, a sliding fit across
    top = TP_ + STANDOFF + 1.6 + 1.2
    walls = box((CX - ix - WALL, cy - iy - WALL, TP_ - 0.2), (CX + ix + WALL, cy + iy + WALL, top))
    walls -= box((CX - ix, cy - iy, TP_), (CX + ix, cy + iy, top + 1))
    ribs = (box((CX - ix, cy - iy, TP_ - 0.2), (CX - 11.8, cy + iy, TP_ + STANDOFF))
            + box((CX + 11.8, cy - iy, TP_ - 0.2), (CX + ix, cy + iy, TP_ + STANDOFF)))
    wy = cy - CHIP_OFF                                          # pins up, chip low on the board
    window = box((CX - WIN[0] / 2, wy - WIN[1] / 2, -1), (CX + WIN[0] / 2, wy + WIN[1] / 2, TP_ + 0.5))
    return walls + ribs, window


def floor_cradle(oy=54.0, oz=None, tp=None, down_deg=45.0, depth=14.5, start=WIN, flare_deg=14.0,
                 voids=False):
    """Board tilted down_deg below straight ahead: its face points out of the lid and down at
    the floor. Built in the board's own frame (x across, v up the board, w out of its face),
    then turned. tp: plate thickness in front; depth: how deep behind the face it may go."""
    TP = globals()["TP"] if tp is None else tp  # noqa: N806
    oz = TP + 4.5 if oz is None else oz
    ix, iv = VL53[0] / 2 + 0.8, VL53[1] / 2 + FIT
    # in board frame: w = 0 is the board's front face; the window wall is in front of it
    block = box((-ix - WALL, -iv - WALL, -6), (ix + WALL, iv + WALL, STANDOFF + 8))
    slot = box((-ix, -iv, -30), (ix, iv, 0))                         # the board, open behind
    gap = box((-11.8, -iv, -0.1), (11.8, iv, STANDOFF))               # room for the chip
    # line of sight: flared to follow the sensor's 25-degree view (it widens as it goes out)
    import math
    g = math.tan(math.radians(flare_deg)) * 30
    # v + CHIP_OFF: the chip sits toward the board's lower edge (pins up)
    corners = [(sx * (start[0] / 2 + d), CHIP_OFF + sy * (start[1] / 2 + d), w)
               for w, d in ((0.0, 0.0), (30.0, g)) for sx in (-1, 1) for sy in (-1, 1)]
    chan = mf.Manifold.hull_points(corners)                 # a smooth taper
    # turn about the across axis by 180 - down_deg: w (out of the board's face) -> out of the
    # lid and down_deg below straight ahead (at 45: w -> (0,-1,-1)/sqrt2)
    def place(m):
        return m.rotate([180 - down_deg, 0, 0]).translate([CX, oy, oz])
    solid = place(block - slot - gap)
    cut = place(chan)
    # keep the block behind the plate only (nothing sticks out the front)
    solid = solid ^ box((CX - 20, oy - 14, TP - 0.2), (CX + 20, oy + 16, depth))   # no deeper than the lid's own clips
    if voids:                                   # the board's space, for callers that add a hood
        return solid, cut, place(slot + gap)
    return solid, cut


def mpu_cradle(cy=91.0, tp=None):
    TP = globals()["TP"] if tp is None else tp  # noqa: N806
    ix, iy = MPU[0] / 2 + 0.6, MPU[1] / 2 + 0.6
    top = TP + 2.0 + 1.6 + 1.0
    walls = box((CX - ix - WALL, cy - iy - WALL, TP - 0.2), (CX + ix + WALL, cy + iy + WALL, top))
    walls -= box((CX - ix, cy - iy, TP + 2.0), (CX + ix, cy + iy, top + 1))      # board sits on a ledge
    walls -= box((CX - ix + 1.2, cy - iy + 1.2, TP), (CX + ix - 1.2, cy + iy - 1.2, top + 1))
    walls -= box((CX - ix, cy + iy - 3.2, TP), (CX + ix, cy + iy + WALL + 1, top + 1))   # pin row side open
    return walls


def place_all(m):
    """Cradle frame (a across, b up) -> lid frame (x up, y across): b becomes x, a becomes -y."""
    return m.rotate([0, 0, -90]).translate([UP_SHIFT, ACROSS, 0])


def build():
    lid_mesh, _ = lid_in_frame()
    lid = to_manifold(lid_mesh)
    a_solid, a_cut = ahead_cradle()
    f_solid, f_cut = floor_cradle()
    added = place_all(a_solid + f_solid + mpu_cradle())
    cuts = place_all(a_cut + f_cut)
    out = (lid + added) - cuts
    # back to the file's original placement and orientation, so it slices like the original
    m = out.to_mesh()
    tm = trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts, process=True)
    return tm, lid_mesh


if __name__ == "__main__":
    tm, lid = build()
    tm.export(OUT)
    print(os.path.basename(OUT), len(tm.faces), "triangles, watertight:", tm.is_watertight,
          "size", np.round(tm.extents, 1), "added volume cm3:", round((tm.volume - lid.volume) / 1000, 2))

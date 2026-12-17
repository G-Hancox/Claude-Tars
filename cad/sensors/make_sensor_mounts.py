"""Builds the sensor mount STLs for TARS (no CAD program needed: numpy + scikit-image).

  python make_sensor_mounts.py          writes sensor_pod.stl and tilt_sensor_tray.stl here

Parts are modelled as signed distance fields and meshed with marching cubes. All sizes in mm.
Change the numbers in BOARD_* if your boards measure differently, and run it again.
"""
import os
import struct
import numpy as np
from skimage.measure import marching_cubes

HERE = os.path.dirname(os.path.abspath(__file__))
RES = 0.2                       # mesh step: a 0.2 mm layer can't show anything finer

# The boards (the common Amazon "GY-VL53L0XV2" and "GY-521" modules). Measure yours with calipers.
BOARD_VL53 = (25.0, 10.7, 1.6)  # long side, short side, thickness
BOARD_MPU = (21.2, 16.4, 1.6)
WALL = 1.6
STANDOFF = 1.8                  # board sits this far behind the window wall (room for the chip and parts)
WINDOW = (12.0, 7.0)            # opening in front of each laser chip: generous, so it needn't be exact


# ---- signed distance helpers (negative = inside) ------------------------------------------
def box(p, lo, hi):
    c = (np.array(lo) + hi) / 2
    h = (np.array(hi) - lo) / 2
    q = np.abs(p - c) - h
    return np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0)


def rbox(p, lo, hi, r):
    lo, hi = np.array(lo, float) + r, np.array(hi, float) - r
    return box(p, lo, hi) - r


def cyl(p, center, axis, r, lo, hi):
    """Cylinder along axis (0,1,2) through center (other two coords), from lo to hi."""
    o = [i for i in range(3) if i != axis]
    d = np.hypot(p[..., o[0]] - center[0], p[..., o[1]] - center[1]) - r
    e = np.maximum(lo - p[..., axis], p[..., axis] - hi)
    return np.maximum(d, e)


U = lambda *a: np.minimum.reduce(a)      # union
I = lambda *a: np.maximum.reduce(a)      # intersection
D = lambda a, *b: np.maximum(a, -U(*b)) if len(b) > 1 else np.maximum(a, -b[0])   # difference


def mesh(sdf_fn, lo, hi, name):
    lo, hi = np.array(lo, float) - 1 + RES * np.array([0.37, 0.29, 0.13]), np.array(hi, float) + 1   # off-grid: no slivers
    axes = [np.arange(a, b + RES, RES) for a, b in zip(lo, hi)]
    g = np.stack(np.meshgrid(*axes, indexing="ij"), -1).astype(np.float32)
    f = sdf_fn(g)
    verts, faces, _, _ = marching_cubes(f, 0.0, spacing=(RES,) * 3)
    verts += lo
    tris = verts[faces]
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tris
    path = os.path.join(HERE, name)
    with open(path, "wb") as fh:
        fh.write(b"TARS sensor mount".ljust(80, b" "))
        fh.write(struct.pack("<I", len(tris)))
        fh.write(rec.tobytes())
    return path, tris


# ---- the sensor pod: both distance sensors, stuck/screwed to the front of the lower lid ----
# x across TARS, y out of his front (0 = the lid's face; printed with that face on the bed),
# z up (0 = bottom of the pod).
POD_W, POD_D, POD_H = 31.0, 16.0, 42.0
CH = 3.0                         # bottom: flat for this much (y), then 45 degrees up to the front
S2 = np.sqrt(2)


def pod(p):
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    hw = POD_W / 2
    outer = I(rbox(p, (-hw, -10, 0), (hw, POD_D, POD_H), 2.0), -y, (y - z) / S2 - CH / S2)
    # hollow, open at the back so the boards drop in from behind
    inner = I(box(p, (-hw + WALL, -5, WALL), (hw - WALL, POD_D - WALL, POD_H - WALL)),
              (y - z) / S2 - (CH / S2 - WALL))
    back_open = box(p, (-13.4, -5, WALL), (13.4, 3.0, POD_H - WALL))   # 26.8 mm: the 25 mm boards pass
    body = D(outer, U(inner, back_open))

    # two screw bosses at the top corners (M3 screws from inside the lid, 2.7 mm pilot holes)
    bx, bz = 10.9, POD_H - 3.4
    bosses = U(cyl(p, (bx, bz), 1, 3.2, 0, POD_D - 1), cyl(p, (-bx, bz), 1, 3.2, 0, POD_D - 1))
    body = U(body, I(bosses, outer))
    body = D(body, cyl(p, (bx, bz), 1, 1.35, -1, 12), cyl(p, (-bx, bz), 1, 1.35, -1, 12))

    # ahead sensor: faces straight out of the front, centred at z = 27
    za = 27.0
    yin = POD_D - WALL
    ribs_a = U(box(p, (11.8, yin - STANDOFF, za - 6.5), (hw - WALL + 0.1, yin + 0.1, za + 6.5)),
               box(p, (-hw + WALL - 0.1, yin - STANDOFF, za - 6.5), (-11.8, yin + 0.1, za + 6.5)))
    win_a = box(p, (-WINDOW[0] / 2, yin - 1, za - WINDOW[1] / 2), (WINDOW[0] / 2, POD_D + 2, za + WINDOW[1] / 2))
    body = D(U(body, ribs_a), win_a)

    # floor sensor: on the 45 degree face, looking forward and down at the floor
    n = (y - z) / S2                 # out through the slanted face
    s = (y + z) / S2                 # along the slanted face
    nin = CH / S2 - WALL
    sc = 11.3                        # middle of the slanted face, inside
    rib_f = I(np.maximum(nin - STANDOFF - n, n - nin - 0.1),
              np.maximum(sc - 6.5 - s, s - sc - 6.5))
    ribs_f = U(I(rib_f, np.maximum(11.8 - x, x - (hw - WALL + 0.1))),
               I(rib_f, np.maximum(-(hw - WALL + 0.1) - x, x + 11.8)))
    win_f = I(np.maximum(-WINDOW[0] / 2 - x, x - WINDOW[0] / 2),
              np.maximum(sc - WINDOW[1] / 2 - s, s - sc - WINDOW[1] / 2),
              nin - 1 - n)
    body = D(U(body, I(ribs_f, outer)), win_f)
    return body


# ---- the tilt sensor tray: holds the MPU-6050 flat; sticks inside the lid behind the pod -----
TW, TL = BOARD_MPU[0] + 1.2 + 2 * WALL, BOARD_MPU[1] + 1.2 + 2 * WALL
TH = 1.6 + 2.0 + BOARD_MPU[2] + 0.8


def tray(p):
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    hx, hy = TW / 2, TL / 2
    px, py = BOARD_MPU[0] / 2 + 0.6, BOARD_MPU[1] / 2 + 0.6
    body = rbox(p, (-hx, -hy, 0), (hx, hy, TH), 1.5)
    tabs = rbox(p, (-hx - 7, -4, 0), (hx + 7, 4, 2.4), 1.5)          # screw tabs at the ends
    body = U(body, tabs)
    pocket = box(p, (-px, -py, 1.6 + 2.0), (px, py, TH + 1))          # where the board lies
    under = box(p, (-px + 1.2, -py + 1.2, 1.6), (px - 1.2, py - 1.2, TH + 1))   # room under it
    pins = box(p, (-px, py - 3.2, 1.6), (px, hy + 1, TH + 1))          # the pin row: open side
    slots = U(rbox(p, (hx + 1.8, -1.7, -1), (hx + 5.2, 1.7, 3.4), 1.7),
              rbox(p, (-hx - 5.2, -1.7, -1), (-hx - 1.8, 1.7, 3.4), 1.7))   # M3 slots
    return D(body, U(pocket, under, pins, slots))


if __name__ == "__main__":
    a, ta = mesh(pod, (-POD_W / 2, 0, 0), (POD_W / 2, POD_D, POD_H), "sensor_pod.stl")
    b, tb = mesh(tray, (-TW / 2 - 8, -TL / 2, 0), (TW / 2 + 8, TL / 2, TH), "tilt_sensor_tray.stl")
    for path, t in ((a, ta), (b, tb)):
        v = t.reshape(-1, 3)
        print(os.path.basename(path), len(t), "triangles,", np.round(v.max(0) - v.min(0), 1), "mm")

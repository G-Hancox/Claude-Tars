"""CASE's body, widened from the centre: the TARS-AI V3 upper and lower chassis, outer walls
110 -> 130 mm across (bounding box 124 -> 144), so the body is exactly two legs wide, like the film.
  python make_case_chassis.py [folder with upper_chassis.stl and lower_chassis.stl]
(default: ../tars/A. Required/B. Torso). Needs: pip install trimesh manifold3d

How (Gabe's way, as in Tinkercad): lift out the few things that have to stay in the centre,
cut each chassis in half down the middle, move each half out 10 mm (the walls and floor across
the cut stretch to fill), then drop those things back in exactly where they sat. The floor
around each one is rebuilt as it was at its edge, so pockets and holes keep their shape.
Stays in the centre:
  upper: the centre plate with its 4 screw bosses ("C"), and the two screw holes for the
         middle chassis connector ("E"), so the stock connector still fits
  lower: everything inside the walls (Gabe: the pocket A, the opening B, the boss C, the
         blind hole D, the connector holes E and the 4 corner screw holes F); only the side
         walls move out, the floor growing between them and F
Everything else (leg servo mounts, blocks, posts, holes) moves out with its wall, so the leg
geometry is unchanged.
"""
import os
import sys

import manifold3d as mf
import numpy as np
import trimesh

CUT = -1.0       # the cut, just off the centre line: here only walls and floor cross it
ADD = 10.0       # each half moves out this much (20 in all): outer walls 110 -> 130 mm, the
                 # same as two legs side by side (each leg's walls are 65 mm across; the 79 mm
                 # of a leg's bounding box is its hub and end caps sticking out)
# what stays put, as boxes ((x0, y0, z0), (x1, y1, z1)) in the squared-up part
KEEP = {
    "upper_chassis": [((-58.0, -31.5, 2.5), (2.0, 31.5, 9.0)),     # C: plate and bosses, in its pocket
                      ((59.0, -10.0, -1.0), (68.5, 10.0, 5.2))],   # E: connector screw holes
}
# lower chassis: the floor is split where it meets the side walls (|y| 48.75, below the floor top
# at z 5); above the floor, inside |y| 40 (the walls' foot and top lip reach in to 47); the
# raised rings round the corner screw holes F stay with the floor
LOWER_FLOOR_Y, LOWER_FLOOR_TOP, LOWER_INNER_Y = 48.75, 5.0, 40.0
LOWER_F_RINGS = [((x0, y0, 5.0), (x1, y1, 6.3)) for x0, x1 in ((-36.0, -29.0), (46.0, 53.0))
                 for y0, y1 in ((40.5, 47.6), (-47.6, -40.5))]


def square_up(m):
    """The source files lie at 45 degrees on the bed: square them up, centre them, z from 0."""
    m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(45), [0, 0, 1], m.bounds.mean(0)))
    m.apply_translation(-m.bounds.mean(0) * [1, 1, 0] - [0, 0, m.bounds[0][2]])
    return m


def to_manifold(m):
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(m.vertices, np.float32),
                               tri_verts=np.asarray(m.faces, np.uint32)))


def to_trimesh(m):
    mesh = m.to_mesh()
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=False)


def cube(a, b):
    return mf.Manifold.cube(np.subtract(b, a).tolist()).translate(list(a))


def spread(m):
    v = m.vertices.copy()
    left = v[:, 1] < CUT
    v[left, 1] -= ADD
    v[~left, 1] += ADD
    m.vertices = v
    return m


def widen(path, keep):
    whole = to_manifold(square_up(trimesh.load(path)))
    rest, kept = whole, []
    for a, b in keep:
        box = cube(a, b)
        kept.append(whole ^ box)                 # lift it out
        rest = rest - box
        # the floor beside it, as it was at the box's edge, stretched over the gap
        for e, toward in ((b[1], 1), (a[1], -1)):
            lo, hi = sorted((e, e + toward * 0.1))
            strip = whole ^ cube((a[0], lo, a[2]), (b[0], hi, b[2]))
            strip = strip.translate([0, -lo, 0]).scale([1, ADD / 0.1, 1])
            kept.append(strip.translate([0, e if toward > 0 else e - ADD, 0]))
    out = to_manifold(spread(to_trimesh(rest)))  # the halves apart
    for k in kept:                               # and everything dropped back in
        out = out + k
    return to_trimesh(out)


def strip_out(whole, x, y_edge, toward, z):
    """The part's cross-section at y_edge (0.1 mm of it), stretched over the gap outward."""
    lo, hi = sorted((y_edge, y_edge - toward * 0.1))
    s = whole ^ cube((x[0], lo, z[0]), (x[1], hi, z[1]))
    s = s.translate([0, -lo, 0]).scale([1, ADD / 0.1, 1])
    return s.translate([0, y_edge if toward > 0 else y_edge - ADD, 0])


def widen_lower(path):
    whole = to_manifold(square_up(trimesh.load(path)))
    X, Z = (-90.0, 90.0), (-1.0, 70.0)
    fy, ft, iy = LOWER_FLOOR_Y, LOWER_FLOOR_TOP, LOWER_INNER_Y
    stay = cube((X[0], -fy, Z[0]), (X[1], fy, ft)) + cube((X[0], -iy, ft), (X[1], iy, Z[1]))
    for a, b in LOWER_F_RINGS:
        stay = stay + cube(a, b)
    inside = whole ^ stay                      # everything Gabe keeps where it is
    walls = whole - stay                       # the side walls, to move out
    out = inside
    out = out + ((walls ^ cube((X[0], 0, Z[0]), (X[1], 90, Z[1]))).translate([0, ADD, 0]))
    out = out + ((walls ^ cube((X[0], -90, Z[0]), (X[1], 0, Z[1]))).translate([0, -ADD, 0]))
    for t in (1, -1):                          # and what grows across the gaps
        out = out + strip_out(whole, X, t * fy, t, (Z[0], ft))
        out = out + strip_out(whole, X, t * iy, t, (ft, Z[1]))
    return to_trimesh(out)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "tars", "A. Required", "B. Torso")
    import make_case_base
    for name in ("lower_chassis_base", "chassis_foot_pad (TPU)"):
        m = make_case_base.widen_plate(os.path.join(src, name + ".stl"), ADD)
        out = os.path.join(here, "case_" + name.replace(" (TPU)", "_TPU") + "_wide.stl")
        m.export(out)
        print(f"{os.path.basename(out)}: {[round(x, 1) for x in m.extents]} watertight={m.is_watertight}")
    for name in ("upper_chassis", "lower_chassis"):
        path = os.path.join(src, name + ".stl")
        m = widen(path, KEEP[name]) if name in KEEP else widen_lower(path)
        out = os.path.join(here, f"case_{name}_wide.stl")
        m.export(out)
        print(f"case_{name}_wide.stl: {[round(x, 1) for x in m.extents]} watertight={m.is_watertight}")

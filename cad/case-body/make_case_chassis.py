"""CASE's body, widened from the centre: the TARS-AI V3 upper and lower chassis, 124 -> 158 mm
across, so each leg is about half the body's width, like the film.
  python make_case_chassis.py [folder with upper_chassis.stl and lower_chassis.stl]
(default: ../tars/A. Required/B. Torso). Needs: pip install trimesh manifold3d

How (Gabe's way, as in Tinkercad): lift out the few things that have to stay in the centre,
cut each chassis in half down the middle, move each half out 17 mm (the walls and floor across
the cut stretch to fill), then drop those things back in exactly where they sat. The floor
around each one is rebuilt as it was at its edge, so pockets and holes keep their shape.
Stays in the centre:
  upper: the centre plate with its 4 screw bosses ("C"), and the two screw holes for the
         middle chassis connector ("E"), so the stock connector still fits
  lower: the connector's other two screw holes
Everything else (leg servo mounts, blocks, posts, holes) moves out with its wall, so the leg
geometry is unchanged.
"""
import os
import sys

import manifold3d as mf
import numpy as np
import trimesh

CUT = -1.0       # the cut, just off the centre line: here only walls and floor cross it
ADD = 17.0       # each half moves out this much (34 in all)
# what stays put, as boxes ((x0, y0, z0), (x1, y1, z1)) in the squared-up part
KEEP = {
    "upper_chassis": [((-58.0, -31.5, 2.5), (2.0, 31.5, 9.0)),     # C: plate and bosses, in its pocket
                      ((59.0, -10.0, -1.0), (68.5, 10.0, 5.2))],   # E: connector screw holes
    "lower_chassis": [((-52.0, -10.0, -1.0), (-41.0, 10.0, 5.5))],  # connector screw holes
}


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
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=True)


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
        # the floor beside it, as it was at the box's edge, stretched over the 17 mm gap
        for e, toward in ((b[1], 1), (a[1], -1)):
            lo, hi = sorted((e, e + toward * 0.1))
            strip = whole ^ cube((a[0], lo, a[2]), (b[0], hi, b[2]))
            strip = strip.translate([0, -lo, 0]).scale([1, ADD / 0.1, 1])
            kept.append(strip.translate([0, e if toward > 0 else e - ADD, 0]))
    out = to_manifold(spread(to_trimesh(rest)))  # the halves apart
    for k in kept:                               # and everything dropped back in
        out = out + k
    return to_trimesh(out)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "tars", "A. Required", "B. Torso")
    for name, keep in KEEP.items():
        m = widen(os.path.join(src, name + ".stl"), keep)
        out = os.path.join(here, f"case_{name}_wide.stl")
        m.export(out)
        print(f"case_{name}_wide.stl: {[round(x, 1) for x in m.extents]} watertight={m.is_watertight}")

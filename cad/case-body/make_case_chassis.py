"""CASE's body, widened from the centre: the TARS-AI V3 upper and lower chassis, 124 -> 158 mm
across, so each leg is about half the body's width, like the film.
  python make_case_chassis.py [folder with upper_chassis.stl and lower_chassis.stl]
(default: ../tars/A. Required/B. Torso). Needs: pip install trimesh manifold3d

How (Gabe's way, as in Tinkercad): lift the centre plate with its 4 screw bosses out of the
upper chassis, cut both chassis in half down the middle, move each half out 17 mm (the walls
and floor across the cut stretch to fill), then drop the plate back in, centred, exactly as it
sat. Everything else (leg servo mounts, blocks, posts, pins, holes) moves out with its wall, so
the leg geometry is unchanged.
"""
import os
import sys

import manifold3d as mf
import numpy as np
import trimesh

CUT = -1.0       # the cut, just off the centre line: here only walls and floor cross it
ADD = 17.0       # each half moves out this much (34 in all)
# the centre plate and its 4 bosses (upper chassis only): everything above the floor in here
PLATE = ((-58.0, -31.5, 2.5), (2.0, 31.5, 9.0))   # from 0.5 mm under the pocket floor, so it all stays one piece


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


def spread(m):
    v = m.vertices.copy()
    left = v[:, 1] < CUT
    v[left, 1] -= ADD
    v[~left, 1] += ADD
    m.vertices = v
    return m


def upper(path):
    m = square_up(trimesh.load(path))
    whole = to_manifold(m)
    a, b = PLATE
    box = mf.Manifold.cube(np.subtract(b, a).tolist()).translate(list(a))
    plate = whole ^ box                      # out comes the centre plate
    rest = spread(to_trimesh(whole - box))   # halves apart
    # The plate sits in a pocket 2 mm into the 5 mm floor. Fill the 17 mm between the plate's
    # edge and the floor that moved out with the floor as it was there, so the pocket keeps
    # its shape and size.
    fill = None
    for side in (1, -1):
        e = b[1] if side > 0 else a[1]                              # the plate box's edge
        lo, hi = sorted((e, e + side * 0.1))
        strip = whole ^ mf.Manifold.cube([b[0] - a[0], hi - lo, b[2] - a[2]]).translate([a[0], lo, a[2]])
        strip = strip.translate([0, -lo, 0]).scale([1, ADD / 0.1, 1])
        strip = strip.translate([0, e if side > 0 else e - ADD, 0])
        fill = strip if fill is None else fill + strip
    return to_trimesh(to_manifold(rest) + plate + fill)   # and the plate back, where it sat


def lower(path):
    return spread(square_up(trimesh.load(path)))   # nothing to keep in the centre


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "tars", "A. Required", "B. Torso")
    for name, fn in (("upper_chassis", upper), ("lower_chassis", lower)):
        m = fn(os.path.join(src, name + ".stl"))
        out = os.path.join(here, f"case_{name}_wide.stl")
        m.export(out)
        print(f"case_{name}_wide.stl: {[round(x, 1) for x in m.extents]} watertight={m.is_watertight}")

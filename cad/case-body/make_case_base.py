"""CASE's lower chassis base and TPU foot pad, widened to his body (see make_case_chassis.py).

Both are flat plates across the bottom of the body. The middle stays put (the base's inner screw
holes line up with the lower chassis, which kept its middle); the two end strips, with the
corner screw holes that go up into the side walls, move out with the walls. The plain plate
between grows across the gap.
"""
import manifold3d as mf
import numpy as np
import trimesh

CUT = 48.0     # |x| of the cut: between the base's inner holes (to 46.7) and the corner ones (from 49.3)


def to_manifold(m):
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(m.vertices, np.float32),
                               tri_verts=np.asarray(m.faces, np.uint32)))


def to_trimesh(m):
    mesh = m.to_mesh()
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=False)


def cube(a, b):
    return mf.Manifold.cube(np.subtract(b, a).tolist()).translate(list(a))


def widen_plate(path, add):
    m = trimesh.load(path)
    m.apply_translation(-m.bounds.mean(0) * [1, 1, 0] - [0, 0, m.bounds[0][2]])
    whole = to_manifold(m)
    big = 200.0
    out = whole ^ cube((-CUT, -big, -1), (CUT, big, 20))                         # middle stays
    out = out + (whole ^ cube((CUT, -big, -1), (big, big, 20))).translate([add, 0, 0])
    out = out + (whole ^ cube((-big, -big, -1), (-CUT, big, 20))).translate([-add, 0, 0])
    for t in (1, -1):                                                           # the plate between
        lo, hi = sorted((t * CUT, t * CUT - t * 0.1))
        s = (whole ^ cube((lo, -big, -1), (hi, big, 20))).translate([-lo, 0, 0]).scale([add / 0.1, 1, 1])
        out = out + s.translate([CUT if t > 0 else -CUT - add, 0, 0])
    return to_trimesh(out)

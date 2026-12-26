"""CASE's body, widened from the centre: the TARS-AI V3 upper and lower chassis, 124 -> 158 mm
across, so each leg is about half the body's width, like the film.
  python make_case_chassis.py <folder with upper_chassis.stl and lower_chassis.stl>
(the TARS-AI "3d Printer Files/A. Required/B. Torso" folder). Needs: pip install trimesh

How: each chassis is cut either side of the centre where only the long outside walls cross
(no mount, rib or hole: checked slice by slice), and each half moves out 17 mm; those walls
stretch to fill. The upper is cut at +-45 mm, so its whole centre bay (servo mount, blocks and
holes) is untouched; the lower at +-40 mm, outside its own mounts. Every mount and hole keeps
its exact shape and size: the ones inside the cuts stay put, the ones outside move out with
their half.
"""
import os
import sys

import numpy as np
import trimesh

CUTS = {"upper_chassis": 45.0, "lower_chassis": 40.0}   # mm either side of the centre
ADD = 17.0       # mm added at each cut (34 in all)


def widen(path, out, cut):
    m = trimesh.load(path)
    # the source files lie at 45 degrees on the bed: square them up, centre them, z from 0
    m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(45), [0, 0, 1], m.bounds.mean(0)))
    m.apply_translation(-m.bounds.mean(0) * [1, 1, 0] - [0, 0, m.bounds[0][2]])
    v = m.vertices.copy()
    v[v[:, 1] > cut, 1] += ADD
    v[v[:, 1] < -cut, 1] -= ADD
    m.vertices = v
    m.export(out)
    return m


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tars", "A. Required", "B. Torso")
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("upper_chassis", "lower_chassis"):
        m = widen(os.path.join(src, name + ".stl"), os.path.join(here, f"case_{name}_wide.stl"), CUTS[name])
        print(f"case_{name}_wide.stl: {[round(x, 1) for x in m.extents]}")

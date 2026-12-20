"""Upper lid with two 2.4" screens side by side, glass flush with the face.

Remake of the TARS-AI V3 upper_lid_5inch.stl (same licence and credit as the original:
CC BY-NC-SA, non-commercial). The 5" portrait window is filled in, and a wide opening near
the top takes the glass of two Waveshare 2.4inch LCD Modules (240x320, ILI9341, SPI)
standing side by side. Their glass sits flush with the front face, less than a millimetre
apart, so it reads as one dark panel across the body. The boards drop in from behind and
are held with 4 x M2.5 x 5 screws each, drilled through their own corner holes into the
plate (guide dimples are marked).

Board numbers from Waveshare's drawing (measured at 8.79 px/mm): board 70.50 x 43.30, picture
48.96 x 36.72; the panel is 61.0 x 42.7, about 3.75 thick, sitting 4.5 mm from the pin end and
5.0 mm from the other. Check the glass thickness with calipers when they arrive: it sets
how flush the glass sits (GLASS_T below).

Lid frame: x up the lid (top = the screw-hole end), y across, z into the body (0 = face).
"""
import os
import sys

import numpy as np
import trimesh

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sensors"))
import make_sensor_lid as s  # noqa: E402  (box, to_manifold helpers)

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "tars", "A. Required", "B. Torso", "upper_lid_5inch.stl")
OUT = os.path.join(HERE, "upper_lid_twin_screens.stl")

BOARD = (70.5, 43.3)          # long (up the lid), short (across)
GLASS = (61.0, 42.72)        # panel outline, measured off Waveshare's drawing
GLASS_FROM_TOP = 5.0          # board top (far end) to the panel; 4.5 mm at the pin end
GLASS_T = 3.75                # glass + panel thickness: the plate in front of the boards
FIT = 0.3                     # clearance around glass and boards, each side
BOARD_GAP = 0.3               # between the two boards
TOP = 59.0                    # lid top edge to the top of the glass: the film puts its screens
                              # 0.54 slab-widths below the top (measured from a film still)
FACE_Y = 54.8                 # middle of the face across (the centre panel line)
GROOVES_Y = (26.2, 54.6, 83.0)      # the lid's panel lines, to carry through the filled area
GROOVES_X = (38.5, 96.0, 129.5)
GROOVE_W, GROOVE_D = 0.4, 0.32
HOLE_IN = (2.5, 3.0)          # board corner holes: from the ends, from the long edges
DIMPLE = (1.8, 0.8)           # drill guide: diameter, depth


def lid_in_frame():
    m = trimesh.load(SRC)
    m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(45), [0, 0, 1]))
    m.apply_translation(-m.bounds[0])
    return m


def layout(length):
    """Where the glass, boards and holes go."""
    g_top = length - TOP
    g_bot = g_top - GLASS[0]
    b_top = g_top + GLASS_FROM_TOP
    b_bot = b_top - BOARD[0]
    boards = []
    for side in (-1, 1):
        yc = FACE_Y + side * (BOARD_GAP / 2 + BOARD[1] / 2)
        boards.append(yc)
    return g_top, g_bot, b_top, b_bot, boards


def build():
    m = lid_in_frame()
    L = m.extents[0]
    g_top, g_bot, b_top, b_bot, boards = layout(L)
    lid = s.to_manifold(m)
    # fill the 5" window and its bezel recess back to a solid plate
    lid = lid + s.box((37, 22, 0), (150.5, 102.5, 5.0))
    # pocket for the two boards from behind: plate left GLASS_T thick in front of them
    span = (boards[0] - BOARD[1] / 2 - FIT, boards[1] + BOARD[1] / 2 + FIT)
    lid = lid - s.box((b_bot - FIT, span[0], GLASS_T), (b_top + FIT, span[1], 40))
    # one opening for both glasses (the boards butt together, so the glass nearly touches)
    g_span = (boards[0] - GLASS[1] / 2 - FIT, boards[1] + GLASS[1] / 2 + FIT)
    opening = s.box((g_bot - FIT, g_span[0], -1), (g_top + FIT, g_span[1], GLASS_T + 0.5))
    # panel lines carried through the filled area, stopping at the opening
    grooves = None
    for y in GROOVES_Y:
        g = s.box((37, y - GROOVE_W / 2, -1), (150.5, y + GROOVE_W / 2, GROOVE_D))
        grooves = g if grooves is None else grooves + g
    for x in GROOVES_X:
        grooves = grooves + s.box((x - GROOVE_W / 2, 22, -1), (x + GROOVE_W / 2, 102.5, GROOVE_D))
    lid = lid - opening - grooves
    # drill guides behind each board's corner holes (drill 2.0 mm through the board holes)
    for yc in boards:
        for x in (b_top - HOLE_IN[0], b_bot + HOLE_IN[0]):
            for y in (yc - BOARD[1] / 2 + HOLE_IN[1], yc + BOARD[1] / 2 - HOLE_IN[1]):
                d = trimesh.creation.cylinder(radius=DIMPLE[0] / 2, height=DIMPLE[1] * 2, sections=24)
                d.apply_translation([x, y, GLASS_T])
                lid = lid - s.to_manifold(d)
    mesh = lid.to_mesh()
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts), dict(
        L=L, g_top=g_top, g_bot=g_bot, b_top=b_top, b_bot=b_bot, boards=boards,
        opening=(g_bot - FIT, g_span[0], g_top + FIT, g_span[1]))


if __name__ == "__main__":
    tm, info = build()
    tm.export(OUT)
    o = info["opening"]
    print(f"wrote {OUT}: watertight={tm.is_watertight}, opening {o[3]-o[1]:.1f} x {o[2]-o[0]:.1f} mm")

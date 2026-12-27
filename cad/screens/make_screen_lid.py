"""Upper lid with two 2.4" screens side by side, glass flush with the face.

Remake of the TARS-AI V3 upper_lid_5inch.stl (same licence and credit as the original:
CC BY-NC-SA, non-commercial). The 5" portrait window is filled in, and a wide opening near
the top takes the glass of two Waveshare 2.4inch LCD Modules (240x320, ILI9341, SPI)
standing side by side, each centred in its half of the face, with an 11.5 mm
bezel between the boards. Their glass sits flush with the front face. The boards drop in from behind and
are held with 4 x M2.5 x 5 screws each, drilled through their own corner holes into the
plate (guide dimples are marked).

Board numbers from Waveshare's drawing (measured at 8.79 px/mm): board 70.50 x 43.30, picture
48.96 x 36.72; the panel is 61.0 x 42.7, about 3.75 thick, sitting 4.5 mm from the pin end and
5.0 mm from the other. Check the glass thickness with calipers when they arrive: it sets
how flush the glass sits (GLASS_T below).

It also carries the distance and tilt sensors, in the free plate above the screens (they
were on the lower lid at first, but that's where the battery straps on). Two small windows
side by side show above the glass: the "ahead" VL53L0X looking straight out, and the "floor"
one looking down at the floor in front of him, as a pair centred across the body. The
MPU-6050 cradle sits off to the side above them, with no window. The cradles are the same ones as cad/sensors/make_sensor_lid.py; the plate is thinned
from behind to 1.2 mm around the two windows so the holes stay small.

Floor sensor angle: with him standing, the top of the screens is about 185 mm off the floor
(Gabe's estimate), so the windows are about 210 mm up. At FLOOR_DOWN_DEG = 60 it hits the
floor about 12 cm ahead, 16 mm off centre, so its view still misses his legs.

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
LID_W = 109.6                 # the face across
# each screen centred in its own half of the face (Gabe, Dec 25), so the boards sit 11.5 mm
# apart (a black bezel) and 5.75 mm in from each end
BOARD_GAP = LID_W / 2 - 43.3
TOP = 59.0                    # lid top edge to the top of the glass: the film puts its screens
                              # 0.54 slab-widths below the top (measured from a film still)
FACE_Y = 54.8                 # middle of the face across (the centre panel line)
GROOVES_Y = (26.2, 54.6, 83.0)      # the lid's panel lines, to carry through the filled area
GROOVES_X = (38.5, 96.0, 129.5)
GROOVE_W, GROOVE_D = 0.4, 0.32
HOLE_IN = (2.5, 3.0)          # board corner holes: from the ends, from the long edges
DIMPLE = (1.8, 0.8)           # drill guide: diameter, depth

# Gabe's fit, Dec 27 (with the screens in hand): the screens go in flipped 180 deg so their
# wires come in at the bottom, which puts the panel's dead strip (the flex end) at the top.
FLIPPED = True
# The face covers what isn't picture: a thin lip in front of the glass, the window inset from
# the glass edge by this much (the white rim and the dead strip at the flex end).
LIP = 0.6                     # 3 layers in front of the glass; the boards sit this much further back
VIEW_IN_FLEX = 8.0            # the flex end (top, flipped)
VIEW_IN_END = 2.0             # the other end (bottom)
VIEW_IN_SIDE = 2.0            # each long side
# No screws through the face (too thin): each board's inner long edge slides under a lip on a
# rail down the middle, and its outer edge is held by a printed strap screwed into posts at
# both ends (make with --straps; M2.5 screws, 5 to 6 mm long).
RAIL_OVER = 1.5               # how far the rail's lip reaches over each board
RAIL_LIP_T = 1.2
PCB_T = 1.6
STRAP_T = 2.0
STRAP_W = (5.9, 13.0)         # strap across the outer edge: from y, to y (board A; mirrored for B).
                              # Stops 0.15 short of the board edge: a tab on the lid wall stands beside board B
STRAP_X = (27.0, 114.0)
EAR_X = (30.5, 110.6)         # screw centres beyond the board ends
EAR_Y = 9.0
PILOT_D, CLEAR_D = 2.1, 2.9   # M2.5: pilot in the lid posts (self-tapping), clearance in the strap
FACE_SKIN = 1.2               # solid face left below every screw hole

SENSORS = True                # build the sensor cradles in (False: screens only)
WIN_X = 119.8                 # height of the two sensor boards on the lid; their windows sit 1.8 mm
                              # lower, in front of the chips (between the glass top, ~102, and 129.5)
FLOOR_Y = FACE_Y - 16.0       # the two windows as a pair, centred across the body
AHEAD_Y = FACE_Y + 16.0
MPU_Y = FACE_Y + 25.0         # tilt sensor off to the side, above the ahead sensor
MPU_X = 138.0
SENSOR_TP = 1.2               # plate left in front of the two distance sensors
FLOOR_DOWN_DEG = 60.0         # floor sensor: degrees below straight ahead
FLOOR_LIFT = 4.4              # lines the floor window up with the ahead one, its top just clear
                              # of the panel line at 129.5


def lid_in_frame():
    m = trimesh.load(SRC)
    m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(45), [0, 0, 1]))
    m.apply_translation(-m.bounds[0])
    return m


def layout(length):
    """Where the glass, boards and holes go."""
    g_top = length - TOP
    g_bot = g_top - GLASS[0]
    # flipped, the pin end (4.5 mm to the panel) is at the top
    b_top = g_top + (4.5 if FLIPPED else GLASS_FROM_TOP)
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
    ledge = GLASS_T + LIP                 # where the boards rest
    # pocket for the two boards from behind
    span = (boards[0] - BOARD[1] / 2 - FIT, boards[1] + BOARD[1] / 2 + FIT)
    lid = lid - s.box((b_bot - FIT, span[0], ledge), (b_top + FIT, span[1], 40))
    # a pocket for each glass behind the thin lip, and a smaller window through the lip over
    # just the picture; the plate between them stays, printed or painted black
    g_spans = [(yc - GLASS[1] / 2 - FIT, yc + GLASS[1] / 2 + FIT) for yc in boards]
    top_in, bot_in = (VIEW_IN_FLEX, VIEW_IN_END) if FLIPPED else (VIEW_IN_END, VIEW_IN_FLEX)
    opening, views = None, []
    for yc, (g0, g1) in zip(boards, g_spans):
        o = s.box((g_bot - FIT, g0, LIP), (g_top + FIT, g1, ledge + 0.5))
        v0, v1 = (g_bot + bot_in, yc - GLASS[1] / 2 + VIEW_IN_SIDE), (g_top - top_in, yc + GLASS[1] / 2 - VIEW_IN_SIDE)
        views.append((v0, v1))
        o = o + s.box((v0[0], v0[1], -1), (v1[0], v1[1], LIP + 0.01))
        opening = o if opening is None else opening + o
    g_span = (g_spans[0][0], g_spans[1][1])
    # panel lines carried through the filled area, stopping at the opening
    grooves = None
    for y in GROOVES_Y:
        g = s.box((37, y - GROOVE_W / 2, -1), (150.5, y + GROOVE_W / 2, GROOVE_D))
        grooves = g if grooves is None else grooves + g
    for x in GROOVES_X:
        grooves = grooves + s.box((x - GROOVE_W / 2, 22, -1), (x + GROOVE_W / 2, 102.5, GROOVE_D))
    lid = lid - opening - grooves
    lid = add_holders(lid, ledge, b_bot, b_top, boards)
    if SENSORS:
        lid = add_sensors(lid)
    mesh = lid.to_mesh()
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts), dict(
        L=L, g_top=g_top, g_bot=g_bot, b_top=b_top, b_bot=b_bot, boards=boards,
        opening=(g_bot - FIT, g_span[0], g_top + FIT, g_span[1]), views=views, ledge=ledge)


def _cyl(d, z0, z1, x, y):
    c = trimesh.creation.cylinder(radius=d / 2, height=z1 - z0, sections=32)
    c.apply_translation([x, y, (z0 + z1) / 2])
    return s.to_manifold(c)


def add_holders(lid, ledge, b_bot, b_top, boards):
    """No screws through the face. A rail down the middle between the boards, with a lip that
    each board's inner long edge slides under; posts at both ends of each outer edge for the
    strap that holds the other edge down."""
    back = ledge + PCB_T                  # the boards' backs
    y_in = (boards[0] + BOARD[1] / 2, boards[1] - BOARD[1] / 2)   # the two inner edges
    x0, x1 = b_bot + 1.5, b_top - 1.5
    lid = lid + s.box((x0, y_in[0] + 0.4, ledge - 0.01), (x1, y_in[1] - 0.4, back + 0.25))
    lid = lid + s.box((x0, y_in[0] - RAIL_OVER, back + 0.25), (x1, y_in[1] + RAIL_OVER, back + 0.25 + RAIL_LIP_T))
    for y in (EAR_Y, LID_W - EAR_Y):
        for x in EAR_X:
            lid = lid + _cyl(7.0, 4.0, back, x, y)
            lid = lid - _cyl(PILOT_D, FACE_SKIN, back + 1, x, y)
    return lid


def strap():
    """The strap over a board's outer edge (print two, flat). It sits on the board's back and on
    the two posts, screwed into them with M2.5 x 5-6."""
    w0, w1 = STRAP_W
    st = s.box((STRAP_X[0], w0, 0), (STRAP_X[1], w1, STRAP_T))
    for x in EAR_X:
        st = st - _cyl(CLEAR_D, -1, STRAP_T + 1, x, EAR_Y)
    m = st.to_mesh()
    return trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)


def add_sensors(lid):
    """The ahead and floor VL53L0X side by side above the glass, the MPU-6050 beside them."""
    import math
    tp = SENSOR_TP

    def at(m, x, y):
        # cradle frame (a across, b up, built at b = 0) -> lid frame (x up, y across)
        return m.rotate([0, 0, -90]).translate([x, y, 0])

    # thin the 5 mm plate from behind around the two windows (stays clear of the boss at
    # x 128-146, y > 95 and of the screen pocket below x 106.6)
    lid = lid - s.box((108.5, AHEAD_Y - 15.5, tp), (126.5, AHEAD_Y + 15.5, 5.1))
    lid = lid - s.box((108.5, FLOOR_Y - 15.5, tp), (148.0, FLOOR_Y + 15.5, 5.1))
    a_solid, a_cut = s.ahead_cradle(cy=0.0, tp=tp)
    # the floor board sits behind and above its window: its line of sight drops this far
    # between the board's face and the front of the lid
    oz = tp + 4.5
    drop = oz * math.tan(math.radians(FLOOR_DOWN_DEG))
    f_solid, f_cut, f_void = s.floor_cradle(oy=0.0, oz=oz, tp=tp, down_deg=FLOOR_DOWN_DEG, depth=14.8,
                                            start=(4.0, 3.0), flare_deg=13.0, voids=True)
    # a solid hood from the plate back to the board, so through the window you only ever see
    # the sensor and dark plastic, never the inside of the body
    hw = s.VL53[0] / 2 + 0.8 + s.WALL
    # it runs down to just above the screen pocket (x 108.5), so the lip below the window is
    # backed by solid plastic: ending higher left a sliver under the window that broke through
    hood_lo = 108.5 - (WIN_X + drop + FLOOR_LIFT)
    hood = s.box((-hw, hood_lo, tp - 0.2), (hw, 4.0, oz + 2.0)) - f_void
    f_solid = f_solid + hood
    # its window comes out lower on the face than the board: lift it so both windows line up
    lift = FLOOR_LIFT
    m_solid = s.mpu_cradle(cy=0.0, tp=5.0)
    lid = lid + at(a_solid, WIN_X, AHEAD_Y) + at(f_solid, WIN_X + drop + lift, FLOOR_Y) + at(m_solid, MPU_X, MPU_Y)
    return lid - at(a_cut, WIN_X, AHEAD_Y) - at(f_cut, WIN_X + drop + lift, FLOOR_Y)


if __name__ == "__main__":
    tm, info = build()
    tm.export(OUT)
    st = strap()
    st.export(os.path.join(HERE, "screen_strap.stl"))
    print(f"wrote screen_strap.stl: {st.extents.round(1)} mm, watertight={st.is_watertight}")
    for v0, v1 in info["views"]:
        print(f"window {v1[1]-v0[1]:.1f} x {v1[0]-v0[0]:.1f} mm")
    o = info["opening"]
    print(f"wrote {OUT}: watertight={tm.is_watertight}, opening {o[3]-o[1]:.1f} x {o[2]-o[0]:.1f} mm")

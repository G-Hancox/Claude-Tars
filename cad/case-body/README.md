# CASE's body (widened chassis)

`case_upper_chassis_wide.stl` and `case_lower_chassis_wide.stl` are the TARS-AI V3 upper and
lower chassis made 20 mm wider, 10 mm added either side of the centre: outer walls 110 -> 130 mm,
exactly two of CASE's legs side by side (a leg's walls are 65 mm across; its 79 mm bounding box
includes the hub and end caps that stick out). Like the film: each leg is half the body.
Made by `make_case_chassis.py` from the files in `../tars`.

(Dec 28: the first version added 17 mm a side, measured from bounding boxes, and came out
14 mm wider than two legs. Gabe caught it; reprint from these.)

`case_lower_chassis_base_wide.stl` and `case_chassis_foot_pad_TPU_wide.stl` (130 and 129.6 mm,
was 110 and 109.6): the middle stays (the base's inner screw holes still line up), the end
strips with the corner screw holes move out 10 mm with the walls, the plate grows between.
Made by `make_case_base.py`, called from `make_case_chassis.py`.

- Made the way you'd do it in Tinkercad: lift out what has to stay, move the side walls out
  10 mm each, let the walls and floor grow across the gap, and drop everything back in exactly
  where it sat.
  - Upper: the centre plate with its 4 bosses ("C") and the middle chassis connector's screw
    holes ("E") stay in the centre; everything else (leg servo mounts, blocks, posts, holes)
    moves out with its wall, so the leg geometry is unchanged.
  - Lower: everything inside the walls stays (the floor pocket A, the opening B, the boss C,
    the blind hole D, the connector holes E, the 4 corner screw holes F); only the side walls
    move out, with the floor growing between them and F, and the groove from B to the wall
    getting longer to still reach it.
- Footprints: upper 150 x 144, lower 123 x 144. They're squared to the bed now (not at 45°),
  with the same brim ears as the originals.
- Not widened yet: the lids and anything else that spans the body. Those need the same +20
  before CASE goes together.

Derived from the TARS-AI CAD (CC BY-NC 4.0, see `../tars/LICENSE.txt` and
`../tars/ATTRIBUTION.md`): non-commercial use only.

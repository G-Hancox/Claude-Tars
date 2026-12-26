# CASE's body (widened chassis)

`case_upper_chassis_wide.stl` and `case_lower_chassis_wide.stl` are the TARS-AI V3 upper and
lower chassis made 34 mm wider (124 -> 158 mm), 17 mm added either side of the centre, so CASE's
legs (unchanged, 79 mm) are about half his body's width, like the film. Made by
`make_case_chassis.py` from the files in `../tars`.

- Made the way you'd do it in Tinkercad: lift out what has to stay, move the side walls out
  17 mm each, let the walls and floor grow across the gap, and drop everything back in exactly
  where it sat.
  - Upper: the centre plate with its 4 bosses ("C") and the middle chassis connector's screw
    holes ("E") stay in the centre; everything else (leg servo mounts, blocks, posts, holes)
    moves out with its wall, so the leg geometry is unchanged.
  - Lower: everything inside the walls stays (the floor pocket A, the opening B, the boss C,
    the blind hole D, the connector holes E, the 4 corner screw holes F); only the side walls
    move out, with the floor growing between them and F, and the groove from B to the wall
    getting longer to still reach it.
- Footprints: upper 150 x 158, lower 123 x 158. They're squared to the bed now (not at 45°),
  with the same brim ears as the originals.
- Not widened yet: the lids, the lower chassis base, the foot pad and anything else that
  spans the body. Those need the same +34 before CASE goes together.

Derived from the TARS-AI CAD (CC BY-NC 4.0, see `../tars/LICENSE.txt` and
`../tars/ATTRIBUTION.md`): non-commercial use only.

# CASE's body (widened chassis)

`case_upper_chassis_wide.stl` and `case_lower_chassis_wide.stl` are the TARS-AI V3 upper and
lower chassis made 34 mm wider (124 -> 158 mm), 17 mm added either side of the centre, so CASE's
legs (unchanged, 79 mm) are about half his body's width, like the film. Made by
`make_case_chassis.py` from the files in `../tars`.

- Only the long outside walls are stretched. Every mount, rib and hole keeps its exact shape and
  size (checked slice by slice against the originals): the centre servo mount stays in the
  centre untouched, and the mounts outside the cuts move out with their half. The upper is cut
  at +-45 mm (the whole centre bay untouched), the lower at +-40 mm.
- Footprints: upper 150 x 158, lower 123 x 158. They're squared to the bed now (not at 45°),
  with the same brim ears as the originals.
- Not widened yet: the lids, the lower chassis base, the foot pad and anything else that
  spans the body. Those need the same +34 before CASE goes together.

Derived from the TARS-AI CAD (CC BY-NC 4.0, see `../tars/LICENSE.txt` and
`../tars/ATTRIBUTION.md`): non-commercial use only.

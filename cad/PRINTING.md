# Print rules for every part we make

All STLs in this repo are made for **Gabe's printer: an Anycubic Mega X (about 300 × 300 mm bed),
printing PETG only.** Design every new part to these numbers, not nominal sizes.

| Fit | Clearance | Notes |
|---|---|---|
| Sliding fit (board in a slot, glass in a frame) | 0.3 mm each side, 0.6 mm total | PETG prints slightly oversized |
| Loose fit (wires, cables, easy drop-in) | 0.5 mm each side | |
| Self-tapping screw into plastic | hole = screw size − 0.3 to 0.5 mm | e.g. M2.5 self-tapper → 2.1 mm hole |
| M3 clearance hole | 3.4 mm | |
| M3 heat-set or nut trap | follow the insert/nut, + 0.2 mm | |

- Holes printed vertically come out small; round up rather than down.
- Board standoffs and exact-fit mounting holes are on Claude: measure the board, not the datasheet.
- Anything tight gets a small test piece first, so a full part isn't wasted.
- Check the part fits the 300 × 300 mm bed and say which way up to print it, and whether it needs supports.

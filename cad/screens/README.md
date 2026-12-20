# Upper lid with two 2.4" screens

`upper_lid_twin_screens.stl` replaces `upper_lid_5inch.stl`. The 5" window that stood on its
end is gone. In its place, a wide opening takes the glass of **two Waveshare
2.4inch LCD Modules** (240x320, ILI9341, SPI) side by side. Their glass sits **flush with the
face** and less than a millimetre apart, so with the body painted and this area left black it
reads as one dark panel across the front. The lid's panel lines carry on through where the old
window was, and the middle one lines up with the seam between the two screens.

Placement follows the film: measured from a film still against the width of the centre slab,
the screens start 0.54 widths below the top and are 0.53 widths tall, so on this 109.6 mm lid
the glass starts 59 mm down and is 60 mm tall. Paint the body and mask a full-width band at
the glass height: the black PETG then runs edge to edge like the film's screens.

![compared with the film](front_vs_film.png)

## Parts
- 2 x Waveshare 2.4inch LCD Module (240x320, ILI9341, SPI), board 70.5 x 43.3 mm
- 8 x M2.5 x 5 screws (self-tapping, or regular M2.5 into a drilled 2.0 mm hole)

## Print
Face down, as it comes, like the original lid. PETG, no supports.

## Fit
1. Before you print, measure the screen's glass thickness (glass + panel, from the glass face
   to the board) with calipers. The lid is made for 3.75 mm, which sets how flush the glass
   sits. If yours is different, tell Claude and the lid gets regenerated (`GLASS_T` in
   `make_screen_lid.py`). Off by a little? A layer of tape on the board shims it.
2. Drop each board in from behind, pins at the bottom, glass through the opening. The pocket
   lines them up side by side.
3. The panel's thin white rim or the gold flex at the pin end may show as a hairline at the
   edge of the opening; a black marker hides it.
4. Drill 2.0 mm through each board's 4 corner holes into the plate (there are small guide
   dimples behind each hole; don't go deeper than 3 mm), then screw them in with M2.5 x 5.

## Credit
A remix of the TARS-AI V3 upper lid by the TARS-AI community, under the same licence as the
original (CC BY-NC-SA: credit, non-commercial, share alike). Regenerate with
`python3 make_screen_lid.py`.

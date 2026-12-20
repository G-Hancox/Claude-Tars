import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw  # noqa: E402
import tars_motion  # noqa: E402


def frame(box=None):
    img = Image.new("RGB", (640, 480), (90, 90, 90))
    if box:
        ImageDraw.Draw(img).rectangle(box, fill=(250, 250, 250))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


class MotionTests(unittest.TestCase):
    def test_a_still_scene_is_still(self):
        clip = [(0.0, frame()), (0.5, frame()), (1.0, frame())]
        self.assertIn("Nothing big moved over 1.0 s", tars_motion.summary(clip))

    def test_something_moving_is_seen_and_placed(self):
        clip = [(0.0, frame((20, 200, 120, 300))), (0.5, frame((60, 200, 160, 300))),
                (1.0, frame((100, 200, 200, 300)))]
        text = tars_motion.summary(clip)
        self.assertIn("Movement in 2 of 2 gaps", text)
        self.assertIn("mostly left", text)

    def test_the_light_changing_isnt_movement(self):
        def lit(level):
            img = Image.new("RGB", (640, 480), (level, level, level))
            ImageDraw.Draw(img).rectangle((300, 200, 400, 300), fill=(min(255, level + 80),) * 3)
            buf = io.BytesIO()
            img.save(buf, "JPEG")
            return buf.getvalue()
        text = tars_motion.summary([(0.0, lit(60)), (0.5, lit(110)), (1.0, lit(110))])
        self.assertIn("Nothing big moved", text)
        self.assertIn("light brighter, not counted", text)

    def test_motion_map_marks_where(self):
        clip = [(0.0, frame((20, 200, 120, 300))), (0.5, frame((60, 200, 160, 300)))]
        img = Image.open(io.BytesIO(tars_motion.motion_map(clip))).convert("RGB")
        r, g, _ = img.getpixel((40, 250))
        self.assertGreater(r - g, 100)                               # red where it moved
        self.assertLess(img.getpixel((600, 100))[0], 120)            # dark elsewhere

    def test_a_black_picture_is_called_dark(self):
        def solid(level):
            buf = io.BytesIO()
            Image.new("RGB", (640, 480), (level,) * 3).save(buf, "JPEG")
            return buf.getvalue()
        self.assertIn("too dark", tars_motion.dark_note(solid(8)))
        self.assertEqual(tars_motion.dark_note(solid(90)), "")
        self.assertEqual(tars_motion.dark_note(b"not a picture"), "")

    def test_sheet_is_a_grid(self):
        clip = [(i * 0.5, frame()) for i in range(5)]
        img = Image.open(io.BytesIO(tars_motion.sheet(clip)))
        self.assertEqual(img.size, (3 * 320 + 2 * tars_motion.GAP, 2 * 240 + tars_motion.GAP))


if __name__ == "__main__":
    unittest.main()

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
        self.assertIn("Nothing moved over 1.0 s", tars_motion.summary(clip))

    def test_something_moving_is_seen_and_placed(self):
        clip = [(0.0, frame((20, 200, 120, 300))), (0.5, frame((60, 200, 160, 300))),
                (1.0, frame((100, 200, 200, 300)))]
        text = tars_motion.summary(clip)
        self.assertIn("Movement in 2 of 2 gaps", text)
        self.assertIn("mostly left", text)

    def test_sheet_is_a_grid(self):
        clip = [(i * 0.5, frame()) for i in range(5)]
        img = Image.open(io.BytesIO(tars_motion.sheet(clip)))
        self.assertEqual(img.size, (3 * 320 + 2 * tars_motion.GAP, 2 * 240 + tars_motion.GAP))


if __name__ == "__main__":
    unittest.main()

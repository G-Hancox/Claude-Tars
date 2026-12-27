import asyncio
import unittest
from unittest import mock

import tars_mcp


def jpeg():
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 130, 140)).save(b, "JPEG")
    return b.getvalue()


class FakeBody:
    def __init__(self, ahead):
        self.ahead = list(ahead)
        self.moves = []

    def status(self):
        a = self.ahead[min(len(self.moves), len(self.ahead) - 1)]
        return {"legs": {"moving": False, "error": None},
                "sensors": {"calibrated": True, "ahead_mm": a, "floor_mm": 60, "edge": False}}

    def move(self, name, times=1):
        self.moves.append(name)
        return name, 2.0, self.status()

    def snapshot(self):
        return jpeg()


class WalkTests(unittest.TestCase):
    def run_walk(self, body, **kw):
        with mock.patch.object(tars_mcp, "tars", body):
            return asyncio.run(tars_mcp.walk(**kw))

    def test_picture_after_every_step(self):
        body = FakeBody([900, 800, 700])
        out = self.run_walk(body, steps=3)
        self.assertEqual(body.moves, ["step_forward"] * 3)
        self.assertIn("3 of 3 done", out[-1])
        self.assertEqual(sum(1 for o in out if not isinstance(o, str)), 2)   # sheet + last view

    def test_stops_near_the_wall(self):
        body = FakeBody([600, 400, 180, 150])
        out = self.run_walk(body, steps=6, stop_at_mm=200)
        self.assertEqual(len(body.moves), 2)
        self.assertIn("180 mm in front", out[-1])

    def test_look_up(self):
        body = FakeBody([900])
        with mock.patch.object(tars_mcp, "tars", body):
            out = asyncio.run(tars_mcp.look_up())
        self.assertEqual(body.moves, ["look_up"])
        self.assertIn("Looking up", out[-1])


if __name__ == "__main__":
    unittest.main()

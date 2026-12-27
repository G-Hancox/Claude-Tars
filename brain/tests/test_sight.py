import os
import tempfile
import unittest
from unittest import mock

import numpy as np

import tars_robot
import tars_sight


def jpeg(color, noise=0, seed=0):
    import cv2
    rng = np.random.default_rng(seed)
    img = np.full((240, 320, 3), color, np.uint8)
    if noise:
        img = np.clip(img.astype(int) + rng.integers(-noise, noise, img.shape), 0, 255).astype(np.uint8)
    return cv2.imencode(".jpg", img)[1].tobytes()


def fake_eyes(data):
    """Stands in for CLIP: the picture's average colour, spread out to 512 numbers."""
    import cv2
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR).astype(np.float32) / 255
    base = np.concatenate([img.mean((0, 1)), img.std((0, 1))])
    v = np.tile(base, 86)[:512] + np.sin(np.arange(512) * base[0] * 7) * 0.05
    return (v / np.linalg.norm(v)).astype(np.float32)


ROOMS = {"the shop": (40, 90, 200), "living room": (200, 160, 60), "porch": (60, 200, 90)}


class SightTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.p = [mock.patch.object(tars_robot, "DATA", self.dir),
                  mock.patch.object(tars_robot, "SHARED", self.dir),
                  mock.patch.object(tars_sight, "collecting", lambda: True)]
        for p in self.p:
            p.start()
        tars_sight._state.update(last_kept=0.0, eyes=None, net=None, training=False, trained_msg="")
        self.t = 1_700_000_000.0

    def tearDown(self):
        for p in self.p:
            p.stop()

    def add(self, color, name=None, seed=0):
        self.t += 30
        pic = tars_sight.keep(jpeg(color, 12, seed), clock=lambda: self.t)
        if name:
            tars_sight.label(pic, name)
        return pic

    def test_keeps_a_small_copy_at_most_every_20_seconds_and_never_dark_or_strangers(self):
        t = [1_700_000_000.0]
        self.assertIsNotNone(tars_sight.keep(jpeg((90, 90, 90)), clock=lambda: t[0]))
        t[0] += 5
        self.assertIsNone(tars_sight.keep(jpeg((90, 90, 90)), clock=lambda: t[0]))
        t[0] += 30
        self.assertIsNone(tars_sight.keep(jpeg((90, 90, 90)), dark=True, clock=lambda: t[0]))
        self.assertIsNone(tars_sight.keep(jpeg((90, 90, 90)), stranger=True, clock=lambda: t[0]))
        self.assertEqual(len(tars_sight.pics()), 1)

    def test_needs_enough_names_before_learning(self):
        for s in range(3):
            self.add(ROOMS["the shop"], "the shop", s)
        msg = tars_sight.train(see=fake_eyes, log=lambda *_: None)
        self.assertIn("at least 2 names", msg)

    def test_learns_his_rooms_and_says_so_only_when_sure(self):
        for name, color in ROOMS.items():
            for s in range(8):
                self.add(color, name, seed=s)
        msg = tars_sight.train(see=fake_eyes, log=lambda *_: None)
        self.assertIn("Learned 3 things from 24 pictures", msg)
        self.assertIn("100% right", msg)
        got = tars_sight.guess(jpeg(ROOMS["porch"], 12, seed=99), see=fake_eyes)
        self.assertEqual(got[0], "porch")
        self.assertIn("porch", tars_sight.note(jpeg(ROOMS["porch"], 12, 98), see=fake_eyes))
        tars_sight._state["net"] = None                  # comes back from disk
        self.assertEqual(tars_sight.network().classes, sorted(ROOMS))

    def test_delete_and_unname(self):
        pic = self.add(ROOMS["the shop"], "the shop")
        tars_sight.label(pic, "")
        self.assertEqual(tars_sight.load_labels(), {})
        tars_sight.label(pic, "the shop")
        tars_sight.delete(pic)
        self.assertEqual((tars_sight.pics(), tars_sight.load_labels()), ([], {}))

    def test_no_network_no_note(self):
        self.assertEqual(tars_sight.note(jpeg((1, 2, 3)), see=fake_eyes), "")

    def test_clip_preparation_shape(self):
        x = tars_sight.Eyes.prepare(jpeg((120, 60, 30)))
        self.assertEqual(x.shape, (1, 3, 224, 224))

    def test_sight_page_list_shows_guesses_for_unnamed(self):
        import tars_chat_app
        for name, color in ROOMS.items():
            for s in range(6):
                self.add(color, name, seed=s)
        new = self.add(ROOMS["the shop"], seed=50)
        tars_sight.train(see=fake_eyes, log=lambda *_: None)
        got = {i["id"]: i for i in tars_chat_app.sight_list()["items"]}
        self.assertEqual(got[new]["guess"][0], "the shop")
        self.assertIsNone(got[new]["label"])


if __name__ == "__main__":
    unittest.main()

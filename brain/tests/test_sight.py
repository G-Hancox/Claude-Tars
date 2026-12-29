import json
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
        self.assertIn("spotted 6 of the 6 things in them and got none wrong", msg)
        got = tars_sight.guess(jpeg(ROOMS["porch"], 12, seed=99), see=fake_eyes)
        self.assertEqual([n for n, _ in got], ["porch"])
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
        self.assertEqual([n for n, _ in got[new]["guess"]], ["the shop"])
        self.assertEqual((got[new]["labels"], got[new]["seen"]), ([], None))

    def test_several_things_in_one_picture(self):
        for name, color in ROOMS.items():
            for s in range(8):
                pic = self.add(color, seed=s)
                tars_sight.label(pic, [name, "indoors"] if name != "porch" else ["porch"])
        tars_sight.train(see=fake_eyes, log=lambda *_: None)
        got = lambda room: {n for n, _ in tars_sight.guess(jpeg(ROOMS[room], 12, 99), see=fake_eyes)}   # noqa: E731
        self.assertEqual((got("the shop"), got("living room"), got("porch")),
                         ({"the shop", "indoors"}, {"living room", "indoors"}, {"porch"}))
        note = tars_sight.note(jpeg(ROOMS["the shop"], 12, 98), see=fake_eyes)
        self.assertIn("the shop (", note)
        self.assertIn("indoors (", note)

    def test_names_from_before_are_kept(self):
        os.makedirs(tars_sight.folder(), exist_ok=True)
        old = {"a": "living room", "b": "Workbench"}
        with open(tars_sight._labels_file(), "w") as f:
            json.dump(old, f)
        self.assertEqual(tars_sight.load_labels(), {"a": ["living room"], "b": ["Workbench"]})
        tars_sight.label("a", ["living room", "couch", "workbench", " Couch "])
        self.assertEqual(tars_sight.load_labels()["a"], ["living room", "couch", "Workbench"])
        with open(tars_sight._labels_file() + ".one-name") as f:
            self.assertEqual(json.load(f), old)

    def test_a_network_from_before_still_works(self):
        z = np.zeros
        n = tars_sight.Net(["a", "b"], z((512, 64)), z(64), z((64, 2)), np.array([5.0, 0]), many=False)
        n.save(tars_sight.net_path())
        with np.load(tars_sight.net_path(), allow_pickle=True) as f:
            np.savez(tars_sight.net_path(), **{k: f[k] for k in f.files if k != "many"})
        self.assertFalse(tars_sight.network().many)
        self.assertEqual([x for x, _ in tars_sight.network().predict(z(512))], ["a"])

    def test_his_own_mind_says_what_it_sees(self):
        a, b = self.add(ROOMS["the shop"]), self.add(ROOMS["porch"])

        class Mind:
            calls = 0

            def ask_with_tools(self, prompt, system, images=()):
                Mind.calls += 1
                return '```json\n{"things": ["Workbench", "stool", "stool", 7]}\n```', None, []
        self.assertEqual(tars_sight.look_over([a, b], Mind()), "")
        self.assertEqual(tars_sight.load_seen(), {a: ["workbench", "stool"], b: ["workbench", "stool"]})
        self.assertEqual(tars_sight.load_labels(), {})              # only suggestions
        self.assertFalse(tars_sight.look_over_in_background(mind=Mind()))   # nothing new to look at
        tars_sight.delete(a)
        self.assertEqual(list(tars_sight.load_seen()), [b])

        class Off:
            def ask_with_tools(self, *a, **k):
                return None, "gaming mode", []
        self.assertIn("gaming mode", tars_sight.look_over([b], Off()))
        self.assertEqual(tars_sight.load_seen()[b], ["workbench", "stool"])


if __name__ == "__main__":
    unittest.main()

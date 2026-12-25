"""Getting a voice ready to train: drop recordings in, get clips with transcripts."""
import json
import os
import tempfile
import unittest

import numpy as np

import tars_voice_prep as vp


class PlanTests(unittest.TestCase):
    def test_short_bits_join_and_long_ones_split(self):
        segs = [(0.0, 1.0, " Hello.", []), (1.3, 3.0, " I'm CASE.", []),
                (10.0, 32.0, " long", [(10.0 + i, 10.9 + i, f" w{i}") for i in range(22)])]
        clips = vp.plan_clips(segs)
        self.assertEqual(clips[0][2], "Hello. I'm CASE.")          # joined across a small pause
        self.assertTrue(all(e - s <= vp.MAX_S for s, e, _ in clips))
        self.assertTrue(all(e - s >= vp.MIN_S for s, e, _ in clips))

    def test_too_short_is_dropped(self):
        self.assertEqual(vp.plan_clips([(0.0, 0.8, " Hm.", [])]), [])


class SpeakerSplitTests(unittest.TestCase):
    """Two people in one recording: only his stretches become clips."""
    def setUp(self):
        import tars_people
        self.real = tars_people.voice_embed
        # a fake voiceprint: audio above zero is "him", below zero someone else
        tars_people.voice_embed = lambda a: np.array([1.0, 0.1]) if a.mean() > 0 else np.array([0.1, 1.0])
        self.addCleanup(lambda: setattr(tars_people, "voice_embed", self.real))

    def audio(self, parts):
        a = np.zeros(int(max(e for _s, e, _w in parts) * 16000) + 16000, np.float32)
        for s, e, who in parts:
            a[int(s * 16000):int(e * 16000)] = 0.1 if who == "him" else -0.1
        return a

    def test_interviewer_left_out_and_never_joined_in(self):
        parts = [(0, 4, "him"), (4.3, 6, "q"), (6.3, 10, "him"), (10.2, 14, "him"), (14.3, 15.5, "q")]
        segs = [(s, e, f" {w}{i}", []) for i, (s, e, w) in enumerate(parts)]
        runs, left = vp.his_runs(segs, self.audio(parts))
        self.assertEqual([[t for _s, _e, t, _w in r] for r in runs], [[" him0"], [" him2", " him3"]])
        self.assertAlmostEqual(left, 1.7 + 1.2, places=3)
        clips = [c for r in runs for c in vp.plan_clips(r)]
        self.assertFalse(any("q" in t for _s, _e, t in clips))

    def test_reference_wins_over_who_talks_most(self):
        parts = [(0, 3, "him"), (3.3, 10, "q"), (10.3, 18, "q")]
        segs = [(s, e, f" {w}{i}", []) for i, (s, e, w) in enumerate(parts)]
        runs, _ = vp.his_runs(segs, self.audio(parts), ref=vp._unit([1.0, 0.1]))
        self.assertEqual([[t for _s, _e, t, _w in r] for r in runs], [[" him0"]])


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.real = (vp.folder, vp.transcribe_segments, vp.mark_other_voices, vp.his_runs, vp.reference_voice)
        vp.his_runs = lambda segs, a, ref=None: ([list(segs)], 0.0)
        vp.reference_voice = lambda data, robot="case": None
        vp.folder = lambda robot="case": os.path.join(self.home, "voice-training")
        vp.transcribe_segments = lambda a: [(0.5, 3.0, " The legs ship Thursday.", []),
                                            (4.0, 7.5, " Understood, TARS.", [])]
        vp.mark_other_voices = lambda data, robot="case": None
        self.addCleanup(self.restore)

    def restore(self):
        vp.folder, vp.transcribe_segments, vp.mark_other_voices, vp.his_runs, vp.reference_voice = self.real

    def test_drop_prepare_review_export(self):
        p = vp.ensure()
        t = np.linspace(0, 9, 9 * 22050, endpoint=False)
        vp.write_wav(os.path.join(p["raw"], "interview one.wav"), 0.3 * np.sin(2 * np.pi * 180 * t))
        self.assertEqual(vp.prepare(progress=lambda m: None), 2)
        self.assertEqual(vp.prepare(progress=lambda m: None), 0)       # done once only
        items = vp.load()["clips"]
        self.assertTrue(os.path.exists(os.path.join(p["clips"], items[0]["clip"])))
        vp.update(items[1]["clip"], keep=False)
        vp.update(items[0]["clip"], text="The legs ship on Thursday.")
        out = vp.export()
        self.assertEqual(out["clips"], 1)
        with open(os.path.join(p["dataset"], "metadata.csv"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "interview_one_0001|The legs ship on Thursday.")
        self.assertEqual(os.listdir(os.path.join(p["dataset"], "wavs")), ["interview_one_0001.wav"])


class ExportClearsTests(PrepareTests):
    def test_exported_clips_leave_the_review_list_and_the_dataset_grows(self):
        p = vp.ensure()
        t = np.linspace(0, 9, 9 * 22050, endpoint=False)
        vp.write_wav(os.path.join(p["raw"], "a.wav"), 0.3 * np.sin(2 * np.pi * 180 * t))
        vp.prepare(progress=lambda m: None)
        vp.export()
        s = vp.summary()
        self.assertEqual((s["clips"], s["exported_clips"]), (0, 2))     # nothing left to review
        vp.write_wav(os.path.join(p["raw"], "b.wav"), 0.3 * np.sin(2 * np.pi * 180 * t))
        vp.prepare(progress=lambda m: None)
        self.assertEqual(vp.summary()["clips"], 2)                      # only the new ones
        self.assertEqual(vp.export()["clips"], 4)                       # the dataset keeps the old


class RedoTests(PrepareTests):
    def test_redo_replaces_only_that_recordings_unexported_clips(self):
        p = vp.ensure()
        for name in ("a.wav", "b.wav"):
            vp.write_wav(os.path.join(p["raw"], name), np.full(9 * 22050, 0.05, np.float32))
        vp.prepare(progress=lambda m: None)
        data = vp.load()
        data["clips"][0]["done"] = True                    # one of a.wav's was exported
        vp.save(data)
        removed = vp.redo("a.wav")
        data = vp.load()
        self.assertEqual(removed, 1)
        self.assertNotIn("a.wav", data["done"])
        self.assertEqual(sorted(c["source"] for c in data["clips"]), ["a.wav", "b.wav", "b.wav"])
        self.assertEqual(vp.prepare(progress=lambda m: None), 2)   # a.wav cut again
        names = [c["clip"] for c in vp.load()["clips"]]
        self.assertEqual(len(names), len(set(names)))                # the exported one kept its file


class VerdictTests(unittest.TestCase):
    def test_only_good_clips_are_kept(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            real = vp.folder
            vp.folder = lambda robot="case": os.path.join(d, "voice-training")
            try:
                vp.ensure("tars")
                data = vp.load("tars")
                data["clips"] = [{"clip": "a.wav", "source": "x.mp3", "start": 0, "end": 1,
                                  "text": "hi", "keep": True}]
                vp.save(data, "tars")
                self.assertFalse(vp.update("a.wav", verdict="others", robot="tars")["keep"])
                self.assertEqual(vp.load("tars")["clips"][0]["verdict"], "others")
                self.assertTrue(vp.update("a.wav", verdict="good", robot="tars")["keep"])
                self.assertFalse(vp.update("a.wav", verdict="not_him", robot="tars")["keep"])
                with self.assertRaises(KeyError):
                    vp.update("a.wav", verdict="maybe", robot="tars")
            finally:
                vp.folder = real

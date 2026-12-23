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


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.real = (vp.folder, vp.transcribe_segments, vp.mark_other_voices)
        vp.folder = lambda robot="case": os.path.join(self.home, "voice-training")
        vp.transcribe_segments = lambda a: [(0.5, 3.0, " The legs ship Thursday.", []),
                                            (4.0, 7.5, " Understood, TARS.", [])]
        vp.mark_other_voices = lambda data, robot="case": None
        self.addCleanup(self.restore)

    def restore(self):
        vp.folder, vp.transcribe_segments, vp.mark_other_voices = self.real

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

import io
import os
import tempfile
import unittest
import wave
from unittest import mock

import numpy as np

import tars_robot
import tars_wake_record as wr


def wav(seconds=2.5, rate=16000, speech=(0.8, 1.4)):
    t = np.arange(int(seconds * rate)) / rate
    a = 0.002 * np.random.default_rng(0).standard_normal(len(t))
    on = (t > speech[0]) & (t < speech[1])
    a[on] += 0.4 * np.sin(2 * np.pi * 220 * t[on])
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((a * 32767).astype("<i2").tobytes())
    return b.getvalue()


class WakeRecordTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.p = mock.patch.object(tars_robot, "folder_of", lambda k: self.home)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_numbers_only_kept_and_counted(self):
        c = wr.add(wav(), True, "case", seed=1)
        self.assertEqual(c, {"yes": 1, "other": 0})
        wr.add(wav(speech=(0.2, 2.2)), False, "case", seed=2)
        pos, neg = wr.load("case")
        self.assertEqual(pos.shape, (wr.COPIES, 62, 39))
        self.assertEqual(neg.shape, (wr.COPIES, 62, 39))
        self.assertEqual(os.listdir(os.path.join(self.home, "wake")), ["mine.npz"])   # no audio files

    def test_silence_is_refused(self):
        with self.assertRaises(ValueError):
            wr.add(wav(speech=(9, 9)), True, "case")

    def test_forget(self):
        wr.add(wav(), True, "case", seed=1)
        self.assertEqual(wr.forget("case"), {"yes": 0, "other": 0})

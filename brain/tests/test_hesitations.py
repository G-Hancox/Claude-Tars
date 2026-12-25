"""His real thinking sounds, cut from his recordings."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_hesitations as th  # noqa: E402
import tars_voice_prep as prep  # noqa: E402


class HarvestTests(unittest.TestCase):
    def test_only_clean_ones_inside_his_kept_stretches(self):
        words = [(0.0, 0.4, " So", 0.9),
                 (0.6, 1.1, " Hmm.", 0.8),        # clean, inside: kept
                 (1.3, 1.5, " right", 0.9),
                 (1.52, 1.9, " um", 0.9),         # runs into its neighbour: skipped
                 (5.0, 5.5, " uh", 0.9)]          # outside the stretch kept as him
        got = th.candidates(words, [(0.0, 3.0)])
        self.assertEqual([(k, s) for k, s, _e, _p in got], [("hmm", 0.6)])

    def test_harvest_writes_numbered_files_beside_the_trained_voice(self):
        d = tempfile.mkdtemp()
        real = prep.folder
        prep.folder = lambda robot="case": os.path.join(d, "voice-training")
        try:
            raw = prep.paths("tars")["raw"]
            os.makedirs(raw)
            open(os.path.join(raw, "talk.wav"), "w").close()
            with open(prep.paths("tars")["list"], "w") as f:
                json.dump({"done": ["talk.wav"], "clips": [{"source": "talk.wav", "start": 0, "end": 9}]}, f)
            audio = (np.sin(np.arange(prep.RATE * 10) / 4) * 0.3).astype(np.float32)
            n = th.harvest("tars", progress=lambda m: None, decode=lambda p: audio,
                           transcribe=lambda a: [(1.0, 1.5, " Hmm", 0.9), (3.0, 3.4, " uh", 0.8),
                                                 (6.0, 6.6, " Umm,", 0.7)])
            self.assertEqual(n, 3)
            self.assertEqual(th.files("tars"), ["hmm_1.wav", "uh_1.wav", "um_1.wav"])
        finally:
            prep.folder = real

    def test_a_renamed_sound_stays_out_next_time(self):
        d = tempfile.mkdtemp()
        real = prep.folder
        prep.folder = lambda robot="case": os.path.join(d, "voice-training")
        try:
            raw = prep.paths("tars")["raw"]
            os.makedirs(raw)
            open(os.path.join(raw, "talk.wav"), "w").close()
            with open(prep.paths("tars")["list"], "w") as f:
                json.dump({"done": ["talk.wav"], "clips": [{"source": "talk.wav", "start": 0, "end": 9}]}, f)
            audio = (np.sin(np.arange(prep.RATE * 10) / 4) * 0.3).astype(np.float32)
            words = lambda a: [(1.0, 1.5, " Hmm", 0.9), (3.0, 3.4, " uh", 0.8)]   # noqa: E731
            th.harvest("tars", progress=lambda m: None, decode=lambda p: audio, transcribe=words)
            out = th.out_dir("tars")
            os.rename(os.path.join(out, "hmm_1.wav"), os.path.join(out, "rejected-hmm_1.wav"))  # a song
            th.harvest("tars", progress=lambda m: None, decode=lambda p: audio, transcribe=words)
            self.assertEqual(th.files("tars"), ["uh_1.wav"])
        finally:
            prep.folder = real


if __name__ == "__main__":
    unittest.main()


class SoundEndTests(unittest.TestCase):
    def test_clip_runs_until_the_sound_dies(self):
        import numpy as np
        import tars_voice_prep as vp
        r = vp.RATE
        a = np.zeros(3 * r, np.float32)
        a[r // 2: int(1.3 * r)] = 0.3 * np.sin(np.arange(int(0.8 * r)) * 0.1)   # sound to 1.3 s
        end = vp.sound_end(a, 1.1)                       # Whisper said 1.1: too early
        self.assertGreater(end, 1.3)
        self.assertLess(end, 1.1 + vp.TAIL_MAX_S + 0.01)
        self.assertLessEqual(vp.sound_end(a, 1.1, next_start=1.2), 1.2)   # never into the next clip


class SoundStartTests(unittest.TestCase):
    def test_clip_starts_before_the_first_sound(self):
        import numpy as np
        import tars_voice_prep as vp
        r = vp.RATE
        a = np.zeros(3 * r, np.float32)
        a[int(1.0 * r): 2 * r] = 0.3 * np.sin(np.arange(r) * 0.1)      # sound from 1.0 s
        st = vp.sound_start(a, 1.25)                                     # Whisper said 1.25: late
        self.assertLess(st, 1.0)
        self.assertGreaterEqual(vp.sound_start(a, 1.25, prev_end=1.1), 1.1)   # never into the last clip

    def test_mid_sentence_pieces(self):
        import tars_voice_prep as vp
        cs = [{"clip": "a", "start": 0, "end": 5, "text": "One whole sentence."},
              {"clip": "b", "start": 6, "end": 10, "text": "A long thought that goes"},
              {"clip": "c", "start": 10.1, "end": 14, "text": "on and on."},
              {"clip": "d", "start": 15, "end": 18, "text": "Done."}]
        self.assertEqual(vp.mid_sentence(cs), {"b", "c"})


class ChainTests(unittest.TestCase):
    def test_pieces_of_one_sentence_join(self):
        import tars_voice_prep as vp
        cs = [{"clip": "a", "start": 0, "end": 5, "text": "Whole."},
              {"clip": "b", "start": 6, "end": 10, "text": "A long thought that"},
              {"clip": "c", "start": 10.1, "end": 13, "text": "goes on and"},
              {"clip": "d", "start": 13.1, "end": 15, "text": "on."},
              {"clip": "e", "start": 16, "end": 18, "text": "Done."}]
        self.assertEqual([[c["clip"] for c in ch] for ch in vp.chains(cs)], [["b", "c", "d"]])


class ToneMatchTests(unittest.TestCase):
    def test_thin_recording_gets_more_bass(self):
        import numpy as np
        import tars_voice_prep as vp
        r = vp.RATE
        t = np.arange(3 * r) / r
        rng = np.random.default_rng(0)
        full = 0.2 * (np.sin(2 * np.pi * 120 * t) + np.sin(2 * np.pi * 2000 * t)) + 0.01 * rng.standard_normal(len(t))
        thin = 0.2 * (0.25 * np.sin(2 * np.pi * 120 * t) + np.sin(2 * np.pi * 2000 * t)) + 0.01 * rng.standard_normal(len(t))
        curve = vp.match_curve(vp.tone_profile([thin]), vp.tone_profile([full]))
        self.assertGreater(curve[:4].mean(), curve[10:14].mean())          # bass up relative to mids
        out = vp.apply_curve(thin.astype(np.float32), curve)
        self.assertEqual(len(out), len(thin))

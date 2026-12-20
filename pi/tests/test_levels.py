import json
import os
import tempfile
import unittest
from types import SimpleNamespace

from tars.levels import Levels

CONTROLS = "Simple mixer control 'Speaker',0\nSimple mixer control 'Mic',0\nSimple mixer control 'Auto Gain Control',0\n"


class FakeAmixer:
    def __init__(self):
        self.calls = []
        self.vals = {"Speaker": 80, "Mic": 40}

    def __call__(self, args):
        self.calls.append(args)
        if args[3] == "scontrols":
            out = CONTROLS
        elif args[3] == "sget":
            v = self.vals[args[4]]
            out = f"  Front Left: Playback 30 [{v}%] [-10dB] [on]\n  Front Right: Playback 30 [{v}%]\n"
        else:  # sset
            self.vals[args[4]] = int(args[5].rstrip("%"))
            out = ""
        return SimpleNamespace(returncode=0, stdout=out, stderr="")


def cfg(tmp, dev="plughw:CARD=Device,DEV=0"):
    return SimpleNamespace(audio_out_device=dev, levels_file=os.path.join(tmp, "levels.json"))


class LevelsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_reads_both(self):
        lv = Levels(cfg(self.tmp), runner=FakeAmixer())
        self.assertEqual(lv.get(), {"volume": 80, "mic": 40, "card": "Device", "speed": 100})

    def test_sets_saves_and_restores(self):
        amix = FakeAmixer()
        lv = Levels(cfg(self.tmp), runner=amix)
        self.assertEqual(lv.set(volume=50)["volume"], 50)
        self.assertEqual(lv.set(mic=90)["mic"], 90)
        self.assertIn(["amixer", "-c", "Device", "sset", "Mic", "90%", "cap"], amix.calls)
        with open(os.path.join(self.tmp, "levels.json")) as f:
            self.assertEqual(json.load(f), {"volume": 50, "mic": 90})
        fresh = FakeAmixer()
        Levels(cfg(self.tmp), runner=fresh).restore()
        self.assertEqual(fresh.vals, {"Speaker": 50, "Mic": 90})

    def test_speed_needs_no_card_and_is_restored(self):
        got = []
        lv = Levels(cfg(self.tmp, dev="default"), runner=FakeAmixer())
        lv.on_speed = got.append
        self.assertEqual(lv.set(speed=120)["speed"], 120)
        with self.assertRaises(ValueError):
            lv.set(speed=300)
        fresh = Levels(cfg(self.tmp, dev="default"), runner=FakeAmixer())
        fresh.on_speed = got.append
        fresh.restore()
        self.assertEqual(got, [120, 120])

    def test_bad_values_and_no_card(self):
        lv = Levels(cfg(self.tmp), runner=FakeAmixer())
        with self.assertRaises(ValueError):
            lv.set(volume=150)
        with self.assertRaises(RuntimeError):
            Levels(cfg(self.tmp, dev="default"), runner=FakeAmixer()).set(volume=50)
        self.assertIsNone(Levels(cfg(self.tmp, dev="default")).get()["volume"])


if __name__ == "__main__":
    unittest.main()


class PronunciationTests(unittest.TestCase):
    def test_learned_words_sit_on_top_of_the_config(self):
        import tempfile
        from tars.levels import Pronunciations

        class Cfg:
            voice_respell = {"hmm": "hmmm", "uh": "uhh"}
            pronounce_file = os.path.join(tempfile.mkdtemp(), "p.json")
        got = []
        p = Pronunciations(Cfg())
        p.on_change = got.append
        self.assertEqual(p.set("Hmm", "hum")["hmm"], "hum")
        self.assertNotIn("uh", p.set("uh", ""))                 # a config word said plainly again
        self.assertEqual(Pronunciations(Cfg()).get(), {"hmm": "hum"})   # survives a restart
        self.assertEqual(got[-1], {"hmm": "hum"})
        with self.assertRaises(ValueError):
            p.set("", "x")

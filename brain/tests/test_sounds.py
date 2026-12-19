import io
import os
import tempfile
import unittest
import wave

D = tempfile.mkdtemp()
os.environ["TARS_SOUNDS_DIR"] = D
import tars_sounds  # noqa: E402


def wav(seconds=0.2, rate=16000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"\0\0" * int(rate * seconds))
    return b.getvalue()


class SoundsTests(unittest.TestCase):
    def setUp(self):
        tars_sounds.FOLDER = D        # another test may have imported it first
        for f in os.listdir(D):
            os.remove(os.path.join(D, f))

    def test_names_and_finding(self):
        self.assertIn("No sounds yet", tars_sounds.describe())
        for f in ("drumroll.wav", "sad_trombone.wav", "notes.txt"):
            with open(os.path.join(D, f), "wb") as fh:
                fh.write(wav())
        self.assertEqual(set(tars_sounds.all_sounds()), {"drumroll", "sad trombone"})
        self.assertEqual(tars_sounds.find("the drum roll"), "drumroll")
        self.assertEqual(tars_sounds.find("Sad Trombone sound"), "sad trombone")
        self.assertEqual(tars_sounds.find("trombone"), "sad trombone")
        self.assertIsNone(tars_sounds.find("kazoo"))
        self.assertEqual(tars_sounds.wav_of("drumroll")[:4], b"RIFF")
        os.remove(os.path.join(D, "drumroll.wav"))       # taken away: gone at once
        self.assertIsNone(tars_sounds.find("drumroll"))


if __name__ == "__main__":
    unittest.main()

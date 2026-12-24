"""His voice on the PC's speakers when the body's off, and the quick mute."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_pc_voice as pcv  # noqa: E402
import tars_robot  # noqa: E402
import tars_transcript  # noqa: E402
from tars_client import TarsError  # noqa: E402


class FakeBody:
    def __init__(self, off=False):
        self.off, self.sent = off, []

    def say_on_body(self, text, emotion=None, speed=None, filler=False, silent=False, timeout=5.0):
        if self.off:
            raise TarsError("can't reach TARS")
        self.sent.append((text, silent))
        return {"saying": not silent}


class PcVoiceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.real = (tars_robot.DATA, pcv.speak, tars_transcript.write)
        tars_robot.DATA = self.dir
        self.spoken, self.written = [], []
        pcv.speak = lambda text, emotion=None, speed=None, wait=False: self.spoken.append(text)
        tars_transcript.write = lambda who, text, kind="said", when=None: self.written.append((text, kind))
        pcv._state["off_until"] = 0.0
        self.addCleanup(self.restore)

    def restore(self):
        tars_robot.DATA, pcv.speak, tars_transcript.write = self.real
        pcv._state["off_until"] = 0.0

    def test_body_on_speaks_there(self):
        body = FakeBody()
        self.assertEqual(pcv.say_hook(body, "Hello."), {"saying": True})
        self.assertEqual(body.sent, [("Hello.", False)])
        self.assertEqual(self.spoken, [])

    def test_body_off_speaks_here_and_notes_it(self):
        body = FakeBody(off=True)
        out = pcv.say_hook(body, "Stand by.", filler=True)
        self.assertTrue(out["here"])
        self.assertEqual(self.spoken, ["Stand by."])
        self.assertEqual(self.written, [("Stand by.", "filler")])
        self.assertTrue(pcv.body_off())
        body.off = False                          # back on, but recently missed: still here
        pcv.say_hook(body, "Next.")
        self.assertEqual(body.sent, [])
        self.assertEqual(self.spoken, ["Stand by.", "Next."])

    def test_muted_is_silent_everywhere(self):
        pcv.set_setting("voice_muted", True)
        body = FakeBody()
        pcv.say_hook(body, "Quiet.")
        self.assertEqual(body.sent, [("Quiet.", True)])       # his screen still gets it
        body.off = True
        pcv._state["off_until"] = 0.0
        with self.assertRaises(TarsError):                     # nowhere to say it: as before
            pcv.say_hook(body, "Still quiet.")
        self.assertEqual(self.spoken, [])

    def test_voice_here_off(self):
        pcv.set_setting("voice_here", False)
        with self.assertRaises(TarsError):
            pcv.say_hook(FakeBody(off=True), "Hm.")
        self.assertEqual(self.spoken, [])

    def test_settings_keep_the_rest_of_the_file(self):
        import json
        with open(os.path.join(self.dir, "settings.json"), "w") as f:
            json.dump({"local_model": "x"}, f)
        pcv.set_setting("voice_muted", True)
        with open(os.path.join(self.dir, "settings.json")) as f:
            data = json.load(f)
        self.assertEqual(data, {"local_model": "x", "voice_muted": True})
        self.assertTrue(pcv.muted())

    def test_voice_choice(self):
        path, kind = pcv.model_for("case")
        self.assertEqual(kind, "stock")
        trained = os.path.join(self.dir, "voice-training", "model")
        os.makedirs(trained)
        for f in ("TARS.onnx", "TARS.onnx.json"):
            open(os.path.join(trained, f), "w").close()
        self.assertEqual(pcv.model_for("tars"), (os.path.join(trained, "TARS.onnx"), "trained"))

    def test_client_routes_through_the_hook(self):
        import tars_client
        seen = []
        tars_client.SAY_HOOK = lambda client, *a, **k: seen.append(a) or {"ok": 1}
        try:
            tars_client.Tars("http://x").say("Hi", "joy")
        finally:
            tars_client.SAY_HOOK = None
        self.assertEqual(seen, [("Hi", "joy", None, False)])


if __name__ == "__main__":
    unittest.main()


class PaddingTests(unittest.TestCase):
    def test_quiet_on_both_ends(self):
        import io, wave
        import tars_pc_voice as pcv
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050); w.writeframes(b"\x01\x00" * 22050)
        with wave.open(io.BytesIO(pcv.padded(buf.getvalue()))) as w:
            self.assertAlmostEqual(w.getnframes() / 22050, 1 + pcv.LEAD_S + pcv.TAIL_S, places=2)


class MoodSpeedTests(unittest.TestCase):
    def test_set_and_clear_a_mood_speed_on_the_pc(self):
        import tempfile, tars_pc_voice as pcv, tars_robot
        d = tempfile.mkdtemp()
        real = tars_robot.folder_of
        tars_robot.folder_of = lambda key: d
        try:
            data, sent = pcv.set_mood_speed("tars", "joy", 300)
            self.assertEqual(data, {"joy": 200.0} if isinstance(data.get("joy"), float) else {"joy": 200})
            self.assertFalse(sent)
            data, _ = pcv.set_mood_speed("tars", "joy", None)
            self.assertEqual(data, {})
            with self.assertRaises(ValueError):
                pcv.set_mood_speed("tars", "grumpy", 100)
        finally:
            tars_robot.folder_of = real

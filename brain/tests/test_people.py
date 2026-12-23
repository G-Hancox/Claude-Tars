import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_people  # noqa: E402

RATE = 16000


def voice(seed, seconds=2.0):
    """A stand-in voice: a quiet pause, then noise shaped by a seed, loud enough for speech."""
    rng = np.random.default_rng(seed)
    talk = 0.2 * rng.standard_normal(int(RATE * seconds))
    return np.concatenate([0.002 * rng.standard_normal(RATE // 2), talk]).astype(np.float32)


def silence(seconds=2.0):
    return np.zeros(int(RATE * seconds), dtype=np.float32)


class FakeTars:
    """Speech takes a few status checks to finish; listening while he's still talking is a bug."""

    def __init__(self, clips=(), pictures=()):
        self.said, self.clips, self.pictures = [], list(clips), list(pictures)
        self.talking = 0

    def say(self, text, emotion=None):
        self.said.append(text)
        self.talking = 3

    def status(self):
        self.talking = max(0, self.talking - 1)
        return {"speaker": {"speaking": self.talking > 0}}

    def listen(self, seconds):
        assert self.talking == 0, "listened while TARS was still speaking"
        return self.clips.pop(0)

    def snapshot(self):
        return self.pictures.pop(0)


class PeopleTests(unittest.TestCase):
    def setUp(self):
        tars_people.FILE = os.path.join(tempfile.mkdtemp(), "people.json")
        # stand-in models: a "voiceprint" is the seed's direction, a "faceprint" likewise
        self.addCleanup(setattr, tars_people, "voice_embed", tars_people.voice_embed)
        tars_people.voice_embed = lambda audio: np.asarray(
            [float(np.mean(audio[9000:9100])), float(np.mean(audio[9100:9200])), 1.0, float(audio[9005])],
            dtype=np.float32)

    def test_fbank_and_speech(self):
        f = tars_people.fbank(voice(1, 1.0))
        self.assertEqual(f.shape[1], 80)
        self.assertAlmostEqual(float(abs(f.mean(axis=0)).max()), 0.0, places=3)   # mean taken off
        self.assertGreater(tars_people.speech_seconds(voice(1, 2)), 1.0)
        self.assertLess(tars_people.speech_seconds(silence()), 0.2)
        talk_all_through = (0.1 * np.random.default_rng(3).standard_normal(RATE * 3)).astype(np.float32)
        self.assertGreater(tars_people.speech_seconds(talk_all_through), 2.5)

    def test_learning_a_voice_and_knowing_it_after(self):
        clips = [voice(7) for _ in range(5)]
        tars = FakeTars(clips=clips)
        line = tars_people.learn_voice(tars, "G", to_floats=lambda a: a, sleep=lambda s: None)
        self.assertEqual(line, "Got it. I know G's voice now.")
        self.assertIn("repeat it back", tars.said[0])
        self.assertEqual(tars_people.who_is_speaking(voice(7)), ("G", "sure"))
        self.assertIn("that was G", tars_people.speaker_note_for(("G", "sure")))
        self.assertIn("someone you don't know", tars_people.speaker_note_for((None, None)))
        self.assertIn("keep G's", tars_people.speaker_note_for((None, None)))

    def test_too_little_speech_learns_nothing(self):
        tars = FakeTars(clips=[silence() for _ in range(5)])
        line = tars_people.learn_voice(tars, "G", to_floats=lambda a: a, sleep=lambda s: None)
        self.assertIn("haven't learned", line)
        self.assertEqual(tars_people.known(), {})
        self.assertIsNone(tars_people.who_is_speaking(voice(1)))    # nobody known: no guess

    def test_faces_learned_and_named(self):
        faces = {b"g": [(np.array([1, 0, 0, 0], np.float32), 900.0)],
                 b"two": [(np.array([1, 0.1, 0, 0], np.float32), 900.0),
                          (np.array([0, 0, 1, 0], np.float32), 400.0)],
                 b"none": []}

        class FakeFaces:
            def prints(self, jpeg):
                return faces[jpeg]
        self.addCleanup(setattr, tars_people, "_face_engine", None)
        tars_people._face_engine = FakeFaces()
        self.assertEqual(tars_people.faces_note(b"g"), "")           # nobody's face learned yet
        tars = FakeTars(pictures=[b"g", b"none", b"g", b"two", b"g", b"g"])
        line = tars_people.learn_face(tars, "Sarah", sleep=lambda s: None)
        self.assertTrue(line.startswith("Got it. I know Sarah's face now."))
        self.assertIn("more than one face", line)
        self.assertEqual(tars_people.faces_note(b"two"), "Faces in view: Sarah, someone you don't know.")
        self.assertEqual(tars_people.faces_note(b"none"), "")

    def test_forget_and_describe(self):
        tars_people._store("G", "voice", np.ones(4, np.float32), 5)
        tars_people._store("g", "face", np.ones(4, np.float32), 5)         # same person
        self.assertEqual(tars_people.describe(), "You know: G (voice and face).")
        self.assertEqual(tars_people.forget("G", "face"), "Forgot G's face.")
        self.assertEqual(tars_people.forget("g"), "Forgot G completely: voice and face.")
        self.assertIn("Nobody yet", tars_people.describe())
        self.assertIn("don't know anyone called Bob", tars_people.forget("Bob"))

    def test_renaming_keeps_their_prints_and_g_stays_the_owner(self):
        tars_people._store("G", "voice", np.ones(4, np.float32), 5)
        tars_people._store("Sarah", "face", np.ones(4, np.float32), 5)
        self.assertEqual(tars_people.rename("g", "Gabe"), "From now on I'll call G Gabe.")
        self.assertEqual(tars_people.owner(), "Gabe")
        self.assertTrue(tars_people.known()["Gabe"]["voice"])
        self.assertIn("not Gabe", tars_people.speaker_note_for((None, None)))
        with self.assertRaises(ValueError):
            tars_people.rename("Gabe", "sarah")                       # name already taken
        with self.assertRaises(ValueError):
            tars_people.rename("Bob", "Rob")                          # nobody called Bob

    def test_an_older_g_without_the_owner_mark_keeps_it_when_renamed(self):
        tars_people._store("G", "voice", np.ones(4, np.float32), 5)
        data = tars_people._load()
        data["G"].pop("owner", None)
        tars_people._save(data)
        tars_people.rename("G", "Gabe")
        self.assertEqual(tars_people.owner(), "Gabe")                   # not a second "G"

    def test_people_file_isnt_in_the_backup(self):
        import tars_backup
        self.assertNotIn("people.json", tars_backup.FILES)

    def test_plain_reasons(self):
        self.assertIn("opencv-python", tars_people.why_not(ModuleNotFoundError("No module named 'cv2'")))


class TrayPeopleTests(unittest.TestCase):
    def setUp(self):
        tars_people.FILE = os.path.join(tempfile.mkdtemp(), "people.json")

    def test_each_person_can_be_relearned_g_always_listed_others_need_their_ok(self):
        import tars_tray
        st = tars_tray.TrayState.__new__(tars_tray.TrayState)
        st.power, st.message, sent = "awake", None, []
        st._brain = lambda body: sent.append(body)
        st.people_names = lambda: []
        self.assertEqual(st.people_list(), ["G"])                    # even before he's learned
        st.people_names = lambda: ["Sarah", "G"]
        self.assertEqual(st.people_list(), ["G", "Sarah"])
        tars_people._store("G", "voice", np.ones(4, np.float32), 5)
        tars_people.rename("G", "Gabe")
        st.people_names = lambda: ["Sarah", "Gabe"]
        self.assertEqual(st.people_list(), ["Gabe", "Sarah"])         # still first, new name
        st.relearn("Gabe", "voice", agree=lambda q: self.fail("the owner doesn't need asking"))
        sent.clear()
        st.relearn("Sarah", "face", agree=lambda q: False)            # not OK: nothing
        st.relearn("Sarah", "face", agree=lambda q: True)
        self.assertEqual([(b["person"], b["what"]) for b in sent], [("Sarah", "face")])

    def test_someone_new_needs_a_name_and_their_ok(self):
        import tars_tray
        st = tars_tray.TrayState.__new__(tars_tray.TrayState)
        st.power, st.message, sent = "awake", None, []
        st._brain = lambda body: sent.append(body)
        st.learn_someone_new(ask=lambda *a: None, agree=lambda q: True)
        self.assertEqual(sent, [])                                    # no name: nothing
        st.learn_someone_new(ask=lambda *a: "Sarah", agree=lambda q: False)
        self.assertEqual(sent, [])                                    # no OK: nothing
        st.learn_someone_new(ask=lambda *a: "Sarah", agree=lambda q: True)
        self.assertEqual([(b["person"], b["what"]) for b in sent], [("Sarah", "voice"), ("Sarah", "face")])


if __name__ == "__main__":
    unittest.main()

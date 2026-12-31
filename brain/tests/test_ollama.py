"""Ollama gets closed: he starts it again, but only when it's really gone and meant to be on."""
import json
import os
import sys
import tempfile
import time
import types
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_explore  # noqa: E402
import tars_local  # noqa: E402
import tars_ollama as o  # noqa: E402

URL = "http://127.0.0.1:11434"
REFUSED = urllib.error.URLError(ConnectionRefusedError(10061, "refused"))


class ReviveTests(unittest.TestCase):
    def go(self, listening, installing=False, tries=(), env="1", url=URL, exe="ollama app.exe"):
        """Returns (what revive said, times started, times then() ran)."""
        stamps = os.path.join(tempfile.mkdtemp(), "s.json")
        with open(stamps, "w") as f:
            json.dump([time.time() - t for t in tries], f)
        answers, started, back = iter(listening), [], []
        with mock.patch.dict(os.environ, {"TARS_OLLAMA_START": env}), mock.patch.object(o, "STAMPS", stamps), \
                mock.patch.object(o, "program", lambda: exe), mock.patch.object(o, "installing", lambda: installing), \
                mock.patch.object(o, "listening", lambda u: next(answers, False)), \
                mock.patch.object(o.os, "startfile", started.append, create=True):
            said = o.revive(url, then=lambda: back.append(1), wait_s=6, sleep=lambda s: None)
            self.assertTrue(o._starting.acquire(timeout=3))      # it's finished
            o._starting.release()
        return said, len(started), len(back)

    def test_closed_so_he_starts_it_and_loads_his_mind(self):
        self.assertEqual(self.go([False, False, True]), (True, 1, 1))

    def test_when_he_leaves_it_alone(self):
        self.assertEqual(self.go([True]), (True, 0, 1))                              # it's back already
        self.assertEqual(self.go([False, True], installing=True), (True, 0, 1))      # its update: just wait
        self.assertEqual(self.go([False, True], tries=[20]), (True, 0, 1))           # CASE just started it
        self.assertEqual(self.go([False], tries=[600, 1800]), (True, 0, 0))          # G keeps closing it
        self.assertEqual(self.go([False, True], tries=[600, 4000]), (True, 1, 1))    # that was over an hour ago
        self.assertEqual(self.go([False], env="0"), (False, 0, 0))
        self.assertEqual(self.go([False], exe=None), (False, 0, 0))
        self.assertEqual(self.go([False], url="http://10.0.0.5:11434"), (False, 0, 0))

    def test_slow_isnt_closed(self):
        for err, there in ((REFUSED, False), (urllib.error.URLError(TimeoutError()), True), (TimeoutError(), True)):
            with mock.patch.object(o.urllib.request, "urlopen", side_effect=err):
                self.assertEqual(o.listening(URL), there)


class RealPortTests(unittest.TestCase):
    def test_a_real_closed_port_counts_as_closed(self):
        import socket
        with socket.socket() as k:
            k.bind(("127.0.0.1", 0))
            port = k.getsockname()[1]
        self.assertFalse(o.listening(f"http://127.0.0.1:{port}"))


class MindTests(unittest.TestCase):
    def mind(self, on=True, there=False):
        for p in (mock.patch.object(tars_local, "settings", lambda *a: {"on": on, "model": "m"}),
                  mock.patch.object(o, "listening", lambda u: there), mock.patch.object(o, "revive")):
            got = p.start()
            self.addCleanup(p.stop)
        return tars_local.Local(), got

    def test_awake_starts_it_only_when_its_closed_and_meant_to_be_on(self):
        for on, there, awake, starts in ((True, False, False, 1), (True, True, True, 0), (False, False, True, 0)):
            m, revive = self.mind(on, there)
            self.assertEqual((m.awake(), revive.call_count), (awake, starts), (on, there))

    def test_a_question_finding_it_closed_starts_it_too(self):
        for err, starts in ((REFUSED, 1), (urllib.error.URLError(TimeoutError()), 0)):
            m, revive = self.mind()
            m.post = mock.Mock(side_effect=err)
            self.assertIsNone(m.ask("hi")[0])
            self.assertEqual(revive.call_count, starts)

    def test_once_its_back_hes_ready_and_the_problem_clears(self):
        m, _ = self.mind()
        m.fails, m.down_until, m.post = 3, m.clock() + 60, lambda *a: {"done": True}
        with mock.patch.object(m, "clock", lambda: 0.0):
            m._back()
        self.assertEqual((m.fails, m.down_until, m.last["ok"]), (0, 0.0, True))

    def test_go_explore_says_so_instead_of_setting_off(self):
        tars = mock.Mock()
        e = tars_explore.Explorer(tars, types.SimpleNamespace(awake=lambda: False, ready=lambda: True), lambda s: None)
        self.assertIn("starting it back up", e.start())
        tars.start_move.assert_not_called()


if __name__ == "__main__":
    unittest.main()

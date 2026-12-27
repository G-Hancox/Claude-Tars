import json
import os
import tempfile
import unittest
from unittest import mock

import tars_local
import tars_mind
import tars_robot
import tars_start
import tars_training


def item(i, why="handed_over", tools=()):
    return {"at": "2026-12-20T10:00:00", "why": why, "history": [["hi", "Hey."]],
            "question": f"question {i} about the shop lights", "answer": f"**Answer** {i}: the shop lights are on.",
            "tools": list(tools)}


class MindTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.train = os.path.join(self.dir, "training")
        os.makedirs(self.train)
        self.p = [mock.patch.object(tars_robot, "DATA", self.dir),
                  mock.patch.object(tars_start, "DATA", self.dir),
                  mock.patch.object(tars_training, "FOLDER", self.train)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def add(self, n, **kw):
        with open(os.path.join(self.train, "2026-12.jsonl"), "a", encoding="utf-8") as f:
            for i in range(n):
                f.write(json.dumps(item(i, **kw)) + "\n")

    def test_counts_only_usable(self):
        self.add(5)
        self.add(4, why="routed")
        self.add(3, tools=["look"])
        st = tars_mind.status()
        self.assertEqual(st["usable"], 5)
        self.assertFalse(st["ready"])
        self.assertEqual(st["model"], "tars-mind")

    def test_export_splits_and_cleans(self):
        self.add(40)
        n_train, n_test = tars_mind.export()
        self.assertEqual(n_train + n_test, 40)
        self.assertEqual(n_test, 6)
        rows = [json.loads(x) for x in open(tars_mind.folder("train.jsonl"), encoding="utf-8")]
        msgs = rows[0]["messages"]
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("TARS", msgs[0]["content"])
        self.assertEqual([m["role"] for m in msgs[1:]], ["user", "assistant", "user", "assistant"])
        self.assertNotIn("**", msgs[-1]["content"])
        tests = [json.loads(x) for x in open(tars_mind.folder("test.jsonl"), encoding="utf-8")]
        test_qs = {t["question"] for t in tests}
        self.assertFalse(test_qs & {r["messages"][-2]["content"] for r in rows})   # never trained on

    def test_tells_g_once_when_ready(self):
        self.add(tars_mind.READY_AT - 1)
        self.assertIsNone(tars_mind.news())
        self.add(1)
        line = tars_mind.news()
        self.assertIn(str(tars_mind.READY_AT), line)
        self.assertIsNone(tars_mind.news())          # once

    def test_score(self):
        ref = "the shop lights are on"
        self.assertEqual(tars_mind.score(tars_local.ESCALATE, ref), 0)
        self.assertEqual(tars_mind.score("", ref), 0)
        self.assertGreater(tars_mind.score("The shop lights are on.", ref),
                           tars_mind.score("No idea, honestly.", ref))

    def test_switches_only_when_better(self):
        self.add(40)
        tars_mind.export()

        def post(good):
            def answer(body):
                q = body["messages"][-1]["content"]
                if body["model"] == "tars-mind":
                    return f"{q.split()[1]}: the shop lights are on." if good else tars_local.ESCALATE
                return "Hm."
            return answer
        msg = tars_mind.judge(post=post(False), log=lambda *_: None)
        self.assertIn("didn't beat", msg)
        self.assertNotEqual(tars_start.load_settings().get("local_model"), "tars-mind")
        msg = tars_mind.judge(post=post(True), log=lambda *_: None)
        self.assertIn("using tars-mind", msg)
        self.assertEqual(tars_start.load_settings().get("local_model"), "tars-mind")
        tars_mind.use_stock()
        self.assertEqual(tars_start.load_settings().get("local_model"), tars_local.DEFAULT_MODEL)

    def test_judged_once_per_training_and_told(self):
        self.add(40)
        tars_mind.export()
        os.makedirs(tars_mind.folder("model"))
        with open(tars_mind.folder("model", "trained-at"), "w") as f:
            f.write("2026-12-28T04:00")
        with mock.patch.object(tars_mind, "judge", return_value="His own mind did better.") as j:
            self.assertEqual(tars_mind.judge_if_new(log=lambda *_: None), "His own mind did better.")
            self.assertIsNone(tars_mind.judge_if_new(log=lambda *_: None))
            self.assertEqual(j.call_count, 1)
        self.assertEqual(tars_mind.news(), "His own mind did better.")
        self.assertIsNone(tars_mind.news())


if __name__ == "__main__":
    unittest.main()

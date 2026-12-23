"""Long memory: search by words and by meaning over transcripts, diary and notebook."""
import os
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_recall  # noqa: E402
import tars_robot  # noqa: E402


class RecallTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.real = tars_robot.DATA
        tars_robot.DATA = self.dir
        self.addCleanup(lambda: setattr(tars_robot, "DATA", self.real))
        os.makedirs(os.path.join(self.dir, "transcripts"))
        with open(os.path.join(self.dir, "transcripts", "2026-12-20.txt"), "w") as f:
            f.write("10:00:01  G (chat): the servo horns are on now\n"
                    "10:00:05  TARS: Good. Legs next.\n"
                    "10:00:07  TARS (filler): Stand by.\n")
        with open(os.path.join(self.dir, "transcripts", "2026-12-22.txt"), "w") as f:
            f.write("09:00:00  G (chat): ordered an INA260 for the battery\n")
        with open(os.path.join(self.dir, "diary.md"), "w") as f:
            f.write("# diary\n\n- 2026-12-21 20:00 Talked about CASE's legs being too wide.\n")
        with open(os.path.join(self.dir, "memory.md"), "w") as f:
            f.write("# notes\n\n- G's dog is called Max.\n")

    def no_ollama(self, path, body, timeout):
        raise OSError("connection refused")

    def test_pieces_skip_fillers_and_cover_everything(self):
        ps = tars_recall.pieces()
        self.assertEqual([p["where"] for p in ps], ["conversation", "conversation", "diary", "notebook"])
        self.assertNotIn("Stand by", ps[0]["text"])
        self.assertEqual(ps[0]["when"], "2026-12-20 10:00")

    def test_words_alone_without_ollama(self):
        found = tars_recall.search("INA260 battery", post=self.no_ollama)
        self.assertEqual(found[0]["text"], "G (chat): ordered an INA260 for the battery")
        self.assertEqual(found[0]["how"], "words")
        self.assertEqual(tars_recall.search("", post=self.no_ollama), [])

    def test_newer_wins_a_tie_and_results_read_in_order(self):
        import datetime as dt
        for day in ("2026-11-01", "2026-12-22"):
            with open(os.path.join(self.dir, "transcripts", day + ".txt"), "a") as f:
                f.write("08:00:00  G (chat): the wheel squeaks\n")
        top = tars_recall.search("wheel squeaks", k=1, post=self.no_ollama, now=dt.date(2026, 12, 23))
        self.assertTrue(top[0]["when"].startswith("2026-12-22"))           # the recent one
        both = tars_recall.search("wheel squeaks", k=2, post=self.no_ollama, now=dt.date(2026, 12, 23))
        self.assertLess(both[0]["when"], both[1]["when"])                    # oldest first

    def test_reranker_can_overrule_the_quick_order(self):
        class Ranker:
            def scores(self, q, texts):
                return [5.0 if "INA260" in t else 0.0 for t in texts]
        found = tars_recall.search("battery servo", k=1, post=self.no_ollama, rerank=Ranker())
        self.assertIn("INA260", found[0]["text"])
        self.assertIn("reranked", found[0]["how"])

    def test_meaning_finds_what_words_miss(self):
        def fake(path, body, timeout):        # "fix the legs" means the servo-horn line
            vec = lambda t: [1.0, 0.0] if ("servo" in t or "fix the legs" in t) else [0.0, 1.0]
            return {"embeddings": [vec(t) for t in body["input"]]}
        found = tars_recall.search("when did we fix the legs", post=fake)
        self.assertIn("servo horns", found[0]["text"])
        self.assertIn("meaning", found[0]["how"])
        self.assertTrue(os.path.exists(tars_recall.index_path()))     # kept for next time

    def test_days_limit(self):
        import datetime as dt
        found = tars_recall.search("servo horns", days=1, post=self.no_ollama, now=dt.date(2026, 12, 22))
        self.assertFalse(any("servo" in r["text"] for r in found))

    def test_text(self):
        out = tars_recall.as_text(tars_recall.search("Max", post=self.no_ollama))
        self.assertIn("[notebook]", out)
        self.assertIn("Max", out)

    def test_bm25_ranks_rarer_words_higher(self):
        docs = [tars_recall.words(t) for t in ("legs legs", "legs INA260", "nothing here")]
        s = tars_recall.bm25("INA260 legs", docs)
        self.assertGreater(s[1], s[0])
        self.assertEqual(s[2], 0.0)


if __name__ == "__main__":
    unittest.main()


class RerankTests(unittest.TestCase):
    def test_the_reranker_decides_the_order(self):
        import tars_rerank

        class Enc:
            def __init__(self, n):
                self.ids, self.attention_mask, self.type_ids = [1] * n, [1] * n, [0] * n

        class Tok:
            def encode_batch(self, pairs):
                return [Enc(4) for _ in pairs]

        class In:
            def __init__(self, n):
                self.name = n

        class Session:
            def get_inputs(self):
                return [In("input_ids"), In("attention_mask"), In("token_type_ids")]

            def run(self, _o, feed):
                n = feed["input_ids"].shape[0]
                return [np.arange(n, dtype=np.float32)[:, None]]     # last one best
        r = tars_rerank.Reranker(None, None, session=Session(), tokenizer=Tok())
        self.assertEqual(r.scores("q", ["a", "b", "c"]), [0.0, 1.0, 2.0])
        self.assertEqual(tars_rerank.rerank("q", ["a", "b"], ranker=r), [0.0, 1.0])
        self.assertIsNone(tars_rerank.rerank("q", ["a"]))                # tests: no model

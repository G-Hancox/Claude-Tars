import unittest

import numpy as np

import tars_wake_learn as W


def fake_samples(n_yes=60, n_no=150, seed=1):
    """G's 'Hey TARS' has its own sound: feature 0 runs high. The stock model is fooled by
    some of his normal talk and misses some of his soft tries."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n_yes):
        x = rng.normal(0, 1, 78); x[0] += 2.5
        out.append({"y": 1, "x": x.tolist(), "score": float(rng.uniform(0.5, 0.85)), "t": i})
    for i in range(n_no):
        x = rng.normal(0, 1, 78)
        out.append({"y": 0, "x": x.tolist(), "score": float(rng.uniform(0.2, 0.7)), "t": i})
    return out


class WakeLearnTests(unittest.TestCase):
    def test_too_few(self):
        m, why = W.train(fake_samples(5, 10), 0.6)
        self.assertIsNone(m)
        self.assertIn("still collecting", why)

    def test_learns_his_voice_and_beats_stock(self):
        m, report = W.train(fake_samples(), 0.6)
        self.assertIsNotNone(m, report)
        self.assertGreater(m["acc"], m["stock_acc"])
        self.assertGreater(m["k"], 0)
        self.assertEqual(len(m["w"]), 78)

    def test_noise_doesnt_get_sent(self):
        for seed in range(8):                          # whatever the luck of the split
            s = fake_samples(seed=seed)
            rng = np.random.default_rng(100 + seed)
            for x in s:
                x["x"] = rng.normal(0, 1, 78).tolist()  # nothing to learn
            m, report = W.train(s, 0.6)
            self.assertIsNone(m, f"seed {seed}: {report}")

    def test_model_is_plain_json(self):
        import json
        m, _ = W.train(fake_samples(), 0.6)
        json.dumps(m)

    def test_trainer_sends_once_a_night(self):
        import datetime as dt, tempfile, os
        W.STATE = os.path.join(tempfile.mkdtemp(), "s.json")
        sent = []

        class Body:
            def wake_samples(self):
                return {"threshold": 0.6, "samples": fake_samples()}

            def wake_personal(self, model):
                sent.append(model)
        t = W.Trainer(Body(), now=lambda: dt.datetime(2026, 12, 21, 3, 30), log=lambda *a: None)
        self.assertIn("sent to TARS", t.tick())
        self.assertIsNone(t.tick())
        self.assertEqual(len(sent), 1)
        self.assertIn("sent to TARS", W.status())


if __name__ == "__main__":
    unittest.main()

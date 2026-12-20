"""Teaching "Hey TARS" G's own voice.

The stock wake model was trained on other people. While it runs, this keeps a fingerprint of
the moments that matter, so the PC can train a small personal model each night:
- a wake that was followed by G actually saying something: his "Hey TARS" (yes);
- a wake followed by nothing: a false wake (no);
- a near miss that was followed by a real wake within a few seconds: he had to say it twice,
  so the first try was his "Hey TARS" too (yes);
- a near miss with no wake after it: something that only sounded close (no);
- now and then, ordinary talk that scored low (no).

A fingerprint is the average and spread of the 39 sound features the wake model already
computes over one second: 78 numbers. It can't be turned back into audio or words, and no
recording is ever kept.

The personal model is a small logistic regression on those 78 numbers, trained on the PC.
It nudges the stock score up or down by at most `k` (so it can help, never take over), and the
PC only sends one that did better than the stock model on samples it didn't train on.
"""

import json
import math
import os
import threading
import time

NEAR = 0.35          # a score from here up to the threshold is a near miss
RETRY_S = 6.0        # a real wake this soon after a near miss means he had to say it again
TALK_EVERY_S = 60.0  # ordinary talk kept as a "no" at most this often
MAX_LINES = 4000


def summary(feat, np):
    """78 numbers: each feature's mean and spread over the second."""
    return np.concatenate([feat.mean(axis=0), feat.std(axis=0)]).astype(float)


class PersonalModel:
    def __init__(self, d):
        import numpy as np
        self.np = np
        self.mean = np.asarray(d["mean"], float)
        self.std = np.asarray(d["std"], float)
        self.w = np.asarray(d["w"], float)
        self.b = float(d["b"])
        self.k = max(0.0, min(0.3, float(d.get("k", 0.15))))
        self.meta = {k: d.get(k) for k in ("trained", "n_yes", "n_no", "stock_acc", "acc")}
        if not (len(self.mean) == len(self.std) == len(self.w)):
            raise ValueError("model sizes don't match")

    def prob(self, x):
        z = float(((self.np.asarray(x) - self.mean) / self.std) @ self.w + self.b)
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))

    def adjust(self, score, x):
        """The stock score, nudged by at most k toward what G's own voice says."""
        return max(0.0, min(1.0, score + self.k * (2 * self.prob(x) - 1)))


def load_model(path):
    try:
        with open(os.path.expanduser(path)) as f:
            return PersonalModel(json.load(f))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_model(path, d):
    PersonalModel(d)                         # refuse a broken one before writing it
    path = os.path.expanduser(path)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f)
    os.replace(tmp, path)


class SampleLog:
    def __init__(self, path, clock=time.time):
        self.path = os.path.expanduser(path) if path else None
        self.clock = clock
        self._lock = threading.Lock()
        self._near = []          # (t, x, score) waiting to see if a wake follows
        self._last_talk = -1e9

    # -- what the listener tells us --------------------------------------------------------

    def seen(self, x, score, threshold, now=None):
        """Every scored second (x = its fingerprint, or None if it never reached the model)."""
        now = self.clock() if now is None else now
        self._settle(now)
        if x is None:
            return
        if NEAR <= score < threshold:
            self._near.append((now, x, score))
        elif score < 0.3 and now - self._last_talk >= TALK_EVERY_S:
            self._last_talk = now
            self._write(0, "talk", score, x, now)

    def woke(self, x, score, spoke, now=None):
        """A wake fired; spoke = whether G then said something."""
        now = self.clock() if now is None else now
        retry = [n for n in self._near if now - n[0] <= RETRY_S]
        self._near = [n for n in self._near if now - n[0] > RETRY_S]
        if spoke:
            for t, nx, ns in retry:             # he had to say it again: those were him too
                self._write(1, "missed", ns, nx, t)
        if x is not None:
            self._write(1 if spoke else 0, "wake" if spoke else "false_wake", score, x, now)

    def _settle(self, now):
        old = [n for n in self._near if now - n[0] > RETRY_S]
        self._near = [n for n in self._near if now - n[0] <= RETRY_S]
        for t, x, s in old:
            self._write(0, "near", s, x, t)

    # -- storage ------------------------------------------------------------------------------

    def _write(self, label, kind, score, x, t):
        if not self.path:
            return
        line = json.dumps({"t": round(t), "y": label, "kind": kind, "score": round(float(score), 3),
                           "x": [round(float(v), 3) for v in x]})
        with self._lock:
            with open(self.path, "a") as f:
                f.write(line + "\n")
            self._trim()

    def _trim(self):
        try:
            with open(self.path) as f:
                lines = f.readlines()
        except OSError:
            return
        if len(lines) > MAX_LINES * 1.1:
            # keep every "yes" we can (they're rarer), then the newest of the rest
            yes = [ln for ln in lines if '"y": 1' in ln][-MAX_LINES // 2:]
            no = [ln for ln in lines if '"y": 1' not in ln][-(MAX_LINES - len(yes)):]
            keep = sorted(yes + no, key=lambda ln: json.loads(ln)["t"])
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                f.writelines(keep)
            os.replace(tmp, self.path)

    def all(self):
        if not self.path:
            return []
        out = []
        try:
            with open(self.path) as f:
                for ln in f:
                    try:
                        out.append(json.loads(ln))
                    except ValueError:
                        pass
        except OSError:
            pass
        return out

    def counts(self):
        s = self.all()
        return {"yes": sum(1 for x in s if x.get("y") == 1), "no": sum(1 for x in s if x.get("y") == 0)}

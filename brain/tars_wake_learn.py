"""Nightly: teach "Hey TARS" G's own voice.

The Pi keeps a fingerprint (78 numbers, no audio) of every wake, false wake, near miss and now
and then ordinary talk, each labelled yes/no by what happened next (see pi/tars/wake_learn.py).
Once a night, while TARS is on, the PC fetches them and trains a small logistic regression:
"does this second sound like G saying Hey TARS?". It's checked on a quarter of the samples it
didn't learn from, against the stock model alone, and only sent to the Pi if it does better.
On the Pi it can only nudge the stock score, by at most k, so it helps and never takes over.

Plain numpy; nothing to install.
"""

import datetime as dt
import json
import os

import numpy as np

FOLDER = os.environ.get("TARS_DATA_DIR", os.path.join(os.path.expanduser("~"), ".claude_tars"))
STATE = os.path.join(FOLDER, "wake-learn.json")
MIN_YES, MIN_NO = 15, 30
KS = (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3)
MIN_GAIN = 0.03          # must beat the stock model by this much on unseen samples, on average
L2 = 20.0                # strong pull toward simple: 78 numbers, a few hundred samples


def _balanced_acc(pred, y):
    yes, no = y == 1, y == 0
    if not yes.any() or not no.any():
        return 0.0
    return 0.5 * (pred[yes].mean() + (~pred[no]).mean())


def _fit(X, y, l2=L2, steps=600, lr=0.2):
    """Logistic regression, classes weighted equally, on standardised X."""
    n, d = X.shape
    w, b = np.zeros(d), 0.0
    cw = np.where(y == 1, 0.5 / max(1, (y == 1).sum()), 0.5 / max(1, (y == 0).sum()))
    for _ in range(steps):
        p = 1 / (1 + np.exp(-np.clip(X @ w + b, -30, 30)))
        g = (p - y) * cw
        w -= lr * (X.T @ g + l2 * w / n)
        b -= lr * g.sum()
    return w, b


def _prob(X, w, b):
    return 1 / (1 + np.exp(-np.clip(X @ w + b, -30, 30)))


def train(samples, threshold, seed=7, splits=5):
    """Returns (model dict, report) or (None, why not).

    Checked honestly: over several random splits, the model learns from three quarters and is
    scored on the quarter it never saw, against the stock model on the same samples. It's only
    used if it's clearly better on average AND better in nearly every split, so a lucky split
    can't sneak a useless model onto the Pi."""
    rows = [s for s in samples if s.get("y") in (0, 1) and isinstance(s.get("x"), list)]
    if not rows:
        return None, "no samples yet"
    d = len(rows[0]["x"])
    rows = [s for s in rows if len(s["x"]) == d]
    X = np.array([s["x"] for s in rows], float)
    y = np.array([s["y"] for s in rows], float)
    base = np.array([s.get("score", 0.0) for s in rows], float)
    n_yes, n_no = int((y == 1).sum()), int((y == 0).sum())
    if n_yes < MIN_YES or n_no < MIN_NO:
        return None, f"still collecting ({n_yes}/{MIN_YES} yes, {n_no}/{MIN_NO} no)"
    rng = np.random.default_rng(seed)
    gains = {k: [] for k in KS if k}
    stock_accs, k_accs = [], {k: [] for k in KS}
    for _ in range(splits):
        test = np.zeros(len(y), bool)
        for label in (0, 1):                  # a quarter of each kind held back
            idx = np.where(y == label)[0]
            test[rng.choice(idx, max(1, len(idx) // 4), replace=False)] = True
        tr = ~test
        mean, std = X[tr].mean(0), X[tr].std(0) + 1e-6
        w, b = _fit((X[tr] - mean) / std, y[tr], l2=L2)
        p = _prob((X[test] - mean) / std, w, b)
        for k in KS:
            k_accs[k].append(_balanced_acc(np.clip(base[test] + k * (2 * p - 1), 0, 1) >= threshold, y[test]))
        stock_accs.append(k_accs[0.0][-1])
        # the bar: the stock model with the best flat nudge up or down. Beating only the plain
        # stock score could just mean "wake more easily", which is the threshold's job, not
        # learning his voice.
        flat = max(_balanced_acc(np.clip(base[test] + c, 0, 1) >= threshold, y[test])
                   for c in np.arange(-0.3, 0.301, 0.05))
        for k in gains:
            gains[k].append(k_accs[k][-1] - flat)
    stock = float(np.mean(stock_accs))
    best = max(gains, key=lambda k: (np.mean(gains[k]), -k))
    acc = float(np.mean(k_accs[best]))
    wins = sum(g > 0 for g in gains[best])
    report = (f"stock {stock:.0%} vs with your voice {acc:.0%} on unseen samples, better than a "
              f"plain nudge in {wins} of {splits} checks ({n_yes} yes, {n_no} no)")
    if np.mean(gains[best]) < MIN_GAIN or wins < splits - 1:
        return None, "not clearly better than the stock model yet: " + report
    mean, std = X.mean(0), X.std(0) + 1e-6           # final model learns from everything
    w, b = _fit((X - mean) / std, y, l2=L2)
    model = {"mean": mean.round(5).tolist(), "std": std.round(5).tolist(), "w": w.round(5).tolist(),
             "b": round(float(b), 5), "k": best, "trained": dt.datetime.now().isoformat(timespec="minutes"),
             "n_yes": n_yes, "n_no": n_no, "stock_acc": round(stock, 3), "acc": round(acc, 3)}
    return model, report


def _load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(state):
    os.makedirs(FOLDER, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE)


def status():
    """One line for the self-check: what the last night's training did."""
    s = _load_state()
    return s.get("last", "not trained yet")


class Trainer:
    """tick() is called often by the always-running brain while the body is on; it trains once
    a night, between 3 and 6 AM."""

    def __init__(self, tars, now=dt.datetime.now, log=print):
        self.tars, self.now, self.log = tars, now, log

    def due(self):
        now = self.now()
        return 3 <= now.hour < 6 and _load_state().get("night") != now.date().isoformat()

    def tick(self, busy=False):
        if busy or not self.due():
            return None
        return self.run()

    def run(self):
        state = _load_state()
        state["night"] = self.now().date().isoformat()
        try:
            data = self.tars.wake_samples()
        except Exception as e:  # noqa: BLE001 - body asleep or old code: try tomorrow
            state["last"] = f"{state['night']}: couldn't fetch samples ({e})"
            _save_state(state)
            return None
        model, report = train(data.get("samples") or [], data.get("threshold") or 0.6)
        if model:
            try:
                self.tars.wake_personal(model)
                report = "sent to TARS: " + report
            except Exception as e:  # noqa: BLE001
                report = f"trained but couldn't send it ({e}): " + report
        state["last"] = f"{state['night']}: {report}"
        _save_state(state)
        self.log(f"Wake word learning: {report}")
        return report

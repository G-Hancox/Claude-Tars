"""What TARS remembers of the house from walking around it, so "I've seen this" is true when he says it.

Two things, both kept on the PC in his folder:
  - views.npz: a fingerprint (512 numbers from his own eyes, tars_sight, not a picture) of what he saw
    at each look while exploring. A new look is compared with them: nearly the same means he's been here.
  - explored.txt: what he chose to go and see, why, and what he found, in his words. One line each.

It's memory by looks, not a map: two spots that look alike fool it. It only tells him facts ("you've
stood about here before"); whether he then wants somewhere new or another look is up to him.
"""
import datetime as dt
import os

import tars_memory
import tars_sight

SAME, NEW = 0.92, 0.86     # measured on his own pictures: above, about the same spot; below, a new view
JUST_NOW = 6               # his last looks always resemble this one, so they don't count
MAX_VIEWS = 4000
MAX_VISITS = 2000


def _folder(name):
    return os.path.join(os.environ.get("TARS_HOUSE_FOLDER") or tars_memory.FOLDER, name)


def visits():
    """[(when, thing, why, found, guess)], oldest first. guess: what he expected and how that went, or ""."""
    try:
        with open(_folder("explored.txt"), encoding="utf-8") as f:
            rows = [ln.strip().split(" | ") for ln in f if ln.strip() and not ln.startswith("#")]
    except OSError:
        return []
    return [tuple(r) if len(r) == 5 else (*r, "") for r in rows if len(r) in (4, 5)]


def _clean(text, most):
    return " ".join(str(text or "").replace("|", "/").split())[:most]


def add_visit(thing, why, found, now=None, guess="", right=""):
    now = now or dt.datetime.now()
    row = (f"{now:%Y-%m-%d %H:%M}", _clean(thing, 60), "why: " + (_clean(why, 160) or "didn't say"),
           "found: " + (_clean(found, 200) or "didn't say"),
           f"guessed: {_clean(guess, 120)} ({right or 'never found out'})" if guess else "")
    rows = (visits() + [row])[-MAX_VISITS:]
    path = _folder("explored.txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write("# What he went to see on his own, in his words: when | what | why | what he found | what he'd guessed.\n")
        f.writelines(" | ".join(x for x in r if x) + "\n" for r in rows)
    os.replace(path + ".tmp", path)


def visits_for_prompt(n=8):
    out, had = [], set()
    for when, thing, _, found, guess in reversed(visits()):
        if thing.lower() in had:
            continue
        had.add(thing.lower())
        out.append(f"{thing} ({when[:10]}, {found}{', not what you expected' if '(wrong)' in guess else ''})")
        if len(out) == n:
            break
    return "; ".join(reversed(out))


class Trip:
    """One time out exploring: each look is compared with every earlier one, and kept."""

    def __init__(self, see=None, now=dt.datetime.now):
        self.see, self.now = see or tars_sight.eyes(), now
        self.vecs, self.when = [], []
        self.fresh = self.known = 0
        try:
            import numpy as np
            with np.load(_folder("views.npz")) as z:
                self.vecs, self.when = list(z["v"].astype(np.float32)), [str(w) for w in z["when"]]
        except (OSError, ValueError, KeyError, ImportError):
            pass
        self.before = len(self.vecs)            # the ones from earlier trips

    def look(self, jpeg):
        """What his own eyes make of this view, as a line for him ("" if they aren't there)."""
        if self.see is None:
            return ""
        try:
            import numpy as np
            v = np.asarray(self.see(jpeg), np.float32)
            told = []
            net = tars_sight.network()
            # (a network from before 0.91 has to pick something for every view: no use out here)
            names = [n for n, _ in net.predict(v)] if net and net.many else []
            if names:
                told.append(f"Your own eyes recognize: {', '.join(names)}.")
            old = self.vecs[:max(self.before, len(self.vecs) - JUST_NOW)]
            score, at = 0.0, 0
            if old:
                sims = np.stack(old) @ v
                at = int(sims.argmax())
                score = float(sims[at])
            if score >= SAME:
                self.known += 1
                told.append("You've stood about here before "
                            + (f"(on {self.when[at][:10]})." if at < self.before else "on this trip."))
            elif score < NEW:
                self.fresh += 1
                told.append("This view is new to you.")
            self.vecs.append(v)
            self.when.append(self.now().isoformat(timespec="minutes"))
            return " ".join(told)
        except Exception as e:  # noqa: BLE001 - his memory of places is never worth stopping for
            print(f"(house memory: {e!r})", flush=True)
            return ""

    def save(self):
        if len(self.vecs) == self.before:
            return
        import numpy as np
        path = _folder("views.npz")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        np.savez(path + ".part.npz", v=np.stack(self.vecs[-MAX_VIEWS:]).astype(np.float16),
                 when=np.array(self.when[-MAX_VIEWS:]))
        os.replace(path + ".part.npz", path)

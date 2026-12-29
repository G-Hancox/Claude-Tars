"""TARS learning his world: his own small neural network, trained on his own pictures.

How it works:
  1. Eyes. A pretrained vision network (CLIP ViT-B/32, the quantized ONNX export, ~90 MB,
     downloaded once to the PC) turns a picture into 512 numbers: a fingerprint of what's in it.
  2. Pictures. Each look() keeps a small copy here (sight/pics), at most one every 20 seconds,
     never a dark one. They stay on this PC: not in the repo, not in the OneDrive backup.
  3. Labels. On the Sight page G says what's in a picture, as many things as fit ("living room",
     "couch", "Simon"). To save typing, his own (local) mind says what it sees in each picture and
     G taps the ones that are right. What it sees is only a suggestion until G taps it.
  4. His network. A small two-layer network (512 -> 64 -> one yes-or-no output per label) trains
     on the labeled fingerprints, on the PC, in a few seconds. It's his: it only knows what G taught.
  5. Recognizing. After that every look() gets a line like "My own eyes: living room (91%),
     couch (80%)", and it says nothing about what he's unsure of, rather than guess.

Without the vision model (not downloaded yet, or no onnxruntime) nothing breaks: looks work
as before and pictures are still collected for later.
"""
import base64
import json
import os
import re
import shutil
import threading
import time

import tars_robot

MODEL_URL = ("https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/onnx/"
             "vision_model_quantized.onnx")
MODEL_NAME = "clip-vit-b32-vision-quantized.onnx"
KEEP_EVERY_S = 20          # at most one picture kept per this many seconds
MAX_PICS = 3000            # past this, the oldest unlabeled ones go
PIC_WIDTH = 448
MIN_PER_LABEL = 3          # a label needs this many pictures to be learned
MIN_LABELS = 2             # and he needs at least this many labels
SURE = 0.60                # below this he doesn't say what he thinks it is
HIDDEN = 64
MAX_LABELS = 12            # names on one picture
MAX_SAID = 5               # things he says he recognizes in one look

_lock = threading.Lock()
_labels_lock = threading.RLock()
_state = {"last_kept": 0.0, "eyes": None, "net": None, "training": False, "trained_msg": "",
          "looking": 0, "look_msg": ""}


# ---- where things live -----------------------------------------------------------------------

def folder(*parts):
    return tars_robot.path("sight", *parts)


def model_path():
    return tars_robot.shared("models", MODEL_NAME)


def _labels_file():
    return folder("labels.json")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, data):
    os.makedirs(folder(), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def load_labels():
    """{picture id: [what's in it, ...]}. Pictures named before 0.91 had one name, not a list."""
    out = {}
    for i, names in _read(_labels_file()).items():
        names = [names] if isinstance(names, str) else [str(n) for n in names or []]
        if names:
            out[i] = names
    return out


def save_labels(labels):
    before = _labels_file() + ".one-name"      # G's names from before 0.91, kept just in case
    if not os.path.exists(before) and any(isinstance(v, str) for v in _read(_labels_file()).values()):
        shutil.copy2(_labels_file(), before)
    _write(_labels_file(), labels)


def load_seen():
    """{picture id: [what his own mind sees in it]}: suggestions, not labels."""
    return _read(folder("seen.json"))


def pics():
    """Every kept picture's id, newest first."""
    try:
        names = [n[:-4] for n in os.listdir(folder("pics")) if n.endswith(".jpg")]
    except OSError:
        return []
    return sorted(names, reverse=True)


def pic_path(pic_id):
    return folder("pics", os.path.basename(str(pic_id)) + ".jpg")


def collecting():
    try:
        import tars_start
        return bool(tars_start.load_settings().get("sight_collect", True))
    except Exception:  # noqa: BLE001
        return True


# ---- keeping pictures --------------------------------------------------------------------------

def keep(jpeg, dark=False, stranger=False, clock=time.time):
    """Keep a small copy of a look for him to learn from. Returns its id, or None. Never a
    dark one, and never one with a face he doesn't know: visitors stay out of his pictures."""
    if dark or stranger or not jpeg or not collecting():
        return None
    now = clock()
    with _lock:
        if now - _state["last_kept"] < KEEP_EVERY_S:
            return None
        _state["last_kept"] = now
    small = _shrink(jpeg)
    pic_id = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    os.makedirs(folder("pics"), exist_ok=True)
    with open(pic_path(pic_id), "wb") as f:
        f.write(small)
    _trim()
    return pic_id


def _shrink(jpeg):
    try:
        import cv2
        import numpy as np
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return jpeg
        h, w = img.shape[:2]
        if w > PIC_WIDTH:
            img = cv2.resize(img, (PIC_WIDTH, round(h * PIC_WIDTH / w)), interpolation=cv2.INTER_AREA)
        ok, out = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return out.tobytes() if ok else jpeg
    except ImportError:
        return jpeg


def _trim():
    ids = pics()
    if len(ids) <= MAX_PICS:
        return
    labels = load_labels()
    for pic_id in reversed(ids):                     # oldest first, keep the labeled ones
        if len(ids) <= MAX_PICS:
            break
        if pic_id not in labels:
            try:
                os.remove(pic_path(pic_id))
            except OSError:
                pass
            ids.remove(pic_id)


def tidy_name(name):
    return " ".join(str(name or "").split())[:40]


def label(pic_id, names):
    """Say what's in a picture: one name or a list (None, "" or [] to take them all off).
    "Couch" and "couch" are the same thing: the spelling G used first wins."""
    pic_id = os.path.basename(str(pic_id))
    names = [names] if isinstance(names, str) else list(names or [])
    with _labels_lock:
        labels = load_labels()
        known = {}
        for i, had in labels.items():
            if i != pic_id:
                for n in had:
                    known.setdefault(n.lower(), n)
        out = []
        for n in map(tidy_name, names):
            n = known.get(n.lower(), n)
            if n and n.lower() not in [o.lower() for o in out]:
                out.append(n)
        if out:
            labels[pic_id] = out[:MAX_LABELS]
        else:
            labels.pop(pic_id, None)
        save_labels(labels)
    return labels


def delete(pic_id):
    pic_id = os.path.basename(str(pic_id))
    try:
        os.remove(pic_path(pic_id))
    except OSError:
        pass
    with _labels_lock:
        labels = load_labels()
        if labels.pop(pic_id, None) is not None:
            save_labels(labels)
        seen = load_seen()
        if seen.pop(pic_id, None) is not None:
            _write(folder("seen.json"), seen)
    cache = _load_cache()
    if cache.pop(pic_id, None) is not None:
        _save_cache(cache)


# ---- what his own mind sees (suggestions for G to tap) ----------------------------------------

LOOK_SYSTEM = """You name what's in a picture from a small robot's camera, for its owner to check.
Answer with JSON only: {"things": ["couch", "blanket", "floor lamp"]}
The 3 to 7 clearest things in view. Not the room itself (you get those wrong; your owner teaches you
the rooms), and not plain floor, wall or ceiling.
Each is 1 to 3 plain everyday words, singular, no colours. Only what you can really see, no guesses.
Any person is just "person": never say who."""


PLAIN = {"floor", "wall", "ceiling", "room"}       # in every picture, so they teach him nothing


def parse_seen(reply):
    m = re.search(r"\{.*\}", str(reply or ""), re.S)
    try:
        things = json.loads(m.group(0)).get("things") if m else None
    except (ValueError, AttributeError):
        return None
    if not isinstance(things, list):
        return None
    out = []
    for t in things:
        t = tidy_name(t).lower() if isinstance(t, str) else ""
        if t and t not in out and t not in PLAIN:
            out.append(t)
    return out[:8]


def look_over(ids, mind, log=print):
    """His own mind says what it sees in each of these pictures. Returns why it stopped, or ""."""
    misses = 0
    for n, pic_id in enumerate(ids):
        _state["looking"] = len(ids) - n
        try:
            with open(pic_path(pic_id), "rb") as f:
                jpeg = f.read()
        except OSError:
            continue
        reply, problem, _ = mind.ask_with_tools("What's in this picture?", LOOK_SYSTEM,
                                                images=[base64.b64encode(jpeg).decode()])
        if problem:
            return f"My own mind can't look right now ({problem})."
        things = parse_seen(reply)
        if things is None:
            misses += 1
            if misses >= 3:
                return "I couldn't make sense of what I saw. Try again in a bit."
            continue
        with _labels_lock:
            seen = load_seen()
            if os.path.exists(pic_path(pic_id)):       # not deleted meanwhile
                seen[pic_id] = things
                _write(folder("seen.json"), seen)
    return ""


def look_over_in_background(ids=None, mind=None):
    """ids: these pictures (again); None: every one he hasn't looked over yet."""
    if mind is None:
        import tars_local
        mind = tars_local.MIND
    with _lock:
        if _state["looking"]:
            return False
        seen = load_seen()
        todo = [os.path.basename(str(i)) for i in ids] if ids else [i for i in pics() if i not in seen]
        if not todo:
            _state["look_msg"] = ""
            return False
        _state.update(looking=len(todo), look_msg="")

    def go():
        try:
            _state["look_msg"] = look_over(todo, mind)
        except Exception as e:  # noqa: BLE001
            _state["look_msg"] = f"Looking them over didn't work: {e}"
        finally:
            _state["looking"] = 0
    threading.Thread(target=go, daemon=True).start()
    return True


# ---- eyes: the pretrained vision network ---------------------------------------------------------

class Eyes:
    """CLIP's image encoder, run with onnxruntime (graphics card if it can, else the CPU)."""
    MEAN = (0.48145466, 0.4578275, 0.40821073)
    STD = (0.26862954, 0.26130258, 0.27577711)

    def __init__(self, path):
        import onnxruntime as ort
        avail = ort.get_available_providers()
        want = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in avail]
        self.session = ort.InferenceSession(path, providers=want + ["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        outs = [o.name for o in self.session.get_outputs()]
        self.output = "image_embeds" if "image_embeds" in outs else outs[0]

    @staticmethod
    def prepare(jpeg):
        """CLIP's own preparation: shortest side to 224, centre crop, its colour scaling."""
        import cv2
        import numpy as np
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("not a picture")
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        h, w = img.shape[:2]
        s = 224 / min(h, w)
        img = cv2.resize(img, (max(224, round(w * s)), max(224, round(h * s))), interpolation=cv2.INTER_CUBIC)
        h, w = img.shape[:2]
        y, x = (h - 224) // 2, (w - 224) // 2
        img = img[y:y + 224, x:x + 224].astype(np.float32) / 255.0
        img = (img - np.array(Eyes.MEAN, np.float32)) / np.array(Eyes.STD, np.float32)
        return img.transpose(2, 0, 1)[None]

    def __call__(self, jpeg):
        import numpy as np
        out = self.session.run([self.output], {self.input: self.prepare(jpeg)})[0]
        v = np.asarray(out, np.float32)
        if v.ndim == 3:                      # a hidden-state export: use the class token
            v = v[:, 0, :]
        v = v.reshape(-1)
        return v / (np.linalg.norm(v) + 1e-8)


def eyes(download=False):
    """His eyes, once the model's on the PC (download=True fetches it, ~90 MB)."""
    if _state["eyes"] is not None:
        return _state["eyes"]
    path = model_path()
    if not os.path.exists(path):
        if not download:
            return None
        fetch_model(path)
    try:
        _state["eyes"] = Eyes(path)
    except Exception:  # noqa: BLE001 - no onnxruntime, or a broken download
        return None
    return _state["eyes"]


def fetch_model(path, opener=None):
    import urllib.request
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with (opener or urllib.request.urlopen)(MODEL_URL, timeout=60) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    if os.path.getsize(tmp) < 10_000_000:
        os.remove(tmp)
        raise OSError("the vision model download came out too small")
    os.replace(tmp, path)


# ---- fingerprints, cached ---------------------------------------------------------------------

def _cache_file():
    return folder("fingerprints.npz")


def _load_cache():
    try:
        import numpy as np
        with np.load(_cache_file()) as z:
            return {k: z[k] for k in z.files}
    except (OSError, ValueError, ImportError):
        return {}


def _save_cache(cache):
    import numpy as np
    os.makedirs(folder(), exist_ok=True)
    tmp = _cache_file() + ".part.npz"
    np.savez(tmp, **cache)
    os.replace(tmp, _cache_file())


def fingerprints(ids, see):
    """{id: vector} for these pictures, working out only the new ones."""
    cache = _load_cache()
    new = False
    for pic_id in ids:
        if pic_id in cache:
            continue
        try:
            with open(pic_path(pic_id), "rb") as f:
                cache[pic_id] = see(f.read())
            new = True
        except (OSError, ValueError):
            continue
    if new:
        _save_cache(cache)
    return {k: cache[k] for k in ids if k in cache}


# ---- his own network ------------------------------------------------------------------------------

class Net:
    """512 -> 64 (ReLU) -> one yes-or-no output per label (sigmoid), so a picture can be a living
    room with a couch in it. Trained with Adam, weight decay. A network saved before 0.91 picked
    one label per picture (softmax): it still works until he's trained again."""

    def __init__(self, classes, w1, b1, w2, b2, many=True):
        self.classes, self.w1, self.b1, self.w2, self.b2 = list(classes), w1, b1, w2, b2
        self.many = many

    def probs(self, x):
        import numpy as np
        x = np.atleast_2d(x)
        h = np.maximum(0, x @ self.w1 + self.b1)
        z = h @ self.w2 + self.b2
        if self.many:
            return 1 / (1 + np.exp(-np.clip(z, -30, 30)))
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        return e / e.sum(axis=1, keepdims=True)

    def predict(self, x):
        """[(label, how sure)], surest first, only the ones he's sure enough of."""
        p = self.probs(x)[0]
        return [(self.classes[i], float(p[i])) for i in p.argsort()[::-1] if p[i] >= SURE][:MAX_SAID]

    @classmethod
    def train(cls, x, y, classes, known=None, epochs=400, lr=0.01, decay=1e-3, seed=0):
        """y: pictures x labels, 1 where G said it's there. known: 0 where nobody can say (left
        out of the learning), else 1."""
        import numpy as np
        rng = np.random.default_rng(seed)
        n, d = x.shape
        k = len(classes)
        y = np.asarray(y, np.float32)
        known = np.ones_like(y) if known is None else np.asarray(known, np.float32)
        yes = (y * known).sum(0)
        # a thing that's in few pictures counts for more in those, or he'd learn to never say it
        weight = known * np.where(y > 0, np.sqrt(np.maximum(1, (known.sum(0) - yes) / np.maximum(1, yes))), 1)
        weight = (weight / n).astype(np.float32)
        w1 = rng.normal(0, (2 / d) ** 0.5, (d, HIDDEN)).astype(np.float32)
        b1 = np.zeros(HIDDEN, np.float32)
        w2 = rng.normal(0, (2 / HIDDEN) ** 0.5, (HIDDEN, k)).astype(np.float32)
        b2 = np.zeros(k, np.float32)
        params = [w1, b1, w2, b2]
        m = [np.zeros_like(p) for p in params]
        v = [np.zeros_like(p) for p in params]
        for t in range(1, epochs + 1):
            h_pre = x @ w1 + b1
            h = np.maximum(0, h_pre)
            p = 1 / (1 + np.exp(-np.clip(h @ w2 + b2, -30, 30)))
            dz = (p - y) * weight
            gw2 = h.T @ dz + decay * w2
            gb2 = dz.sum(0)
            dh = (dz @ w2.T) * (h_pre > 0)
            gw1 = x.T @ dh + decay * w1
            gb1 = dh.sum(0)
            for i, g in enumerate((gw1, gb1, gw2, gb2)):
                m[i] = 0.9 * m[i] + 0.1 * g
                v[i] = 0.999 * v[i] + 0.001 * g * g
                params[i] -= lr * (m[i] / (1 - 0.9 ** t)) / (np.sqrt(v[i] / (1 - 0.999 ** t)) + 1e-8)
        return cls(classes, *params)

    def save(self, path):
        import numpy as np
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".part.npz"
        np.savez(tmp, w1=self.w1, b1=self.b1, w2=self.w2, b2=self.b2,
                 classes=np.array(self.classes, dtype=object), many=np.array(self.many))
        os.replace(tmp, path)

    @classmethod
    def load(cls, path):
        import numpy as np
        with np.load(path, allow_pickle=True) as z:
            return cls(list(z["classes"]), z["w1"], z["b1"], z["w2"], z["b2"],
                       many=bool(z["many"]) if "many" in z.files else False)


def net_path():
    return folder("network.npz")


def network():
    if _state["net"] is None and os.path.exists(net_path()):
        try:
            _state["net"] = Net.load(net_path())
        except (OSError, ValueError, KeyError):
            return None
    return _state["net"]


def train(see=None, log=print):
    """Teach his network every labeled picture. Returns a plain line on how it went."""
    import numpy as np
    see = see or eyes(download=True)
    if see is None:
        return "I couldn't load my eyes (the vision model), so I can't learn yet."
    labels = load_labels()
    counts = _counts(labels)
    classes = sorted(n for n, c in counts.items() if c >= MIN_PER_LABEL)
    if len(classes) < MIN_LABELS:
        short = ", ".join(f"{n} ({c})" for n, c in sorted(counts.items())) or "none yet"
        return (f"I need at least {MIN_LABELS} names with {MIN_PER_LABEL} pictures each to learn. "
                f"So far: {short}.")
    ids = [i for i, names in labels.items() if set(names) & set(classes) and os.path.exists(pic_path(i))]
    fp = fingerprints(ids, see)
    ids = [i for i in ids if i in fp]
    x = np.stack([fp[i] for i in ids]).astype(np.float32)
    y = np.array([[c in labels[i] for c in classes] for i in ids], np.float32)
    # G named the room and not the couch, but his own mind saw a couch: that's not a "no couch"
    seen = load_seen()
    known = np.array([[c in labels[i] or c.lower() not in seen.get(i, []) for c in classes]
                      for i in ids], np.float32)
    held = _holdout(x, y, known, classes)
    net = Net.train(x, y, classes, known)
    net.save(net_path())
    _state["net"] = net
    unlabeled = [i for i in pics()[:120] if i not in labels]
    fingerprints(unlabeled, see)            # so the Sight page can show his guesses on these
    msg = (f"Learned {len(classes)} things from {len(ids)} pictures: {', '.join(classes)}."
           + (f" Tested on pictures I hadn't trained on, I spotted {held[0]} of the {held[1]} things in them"
              + (f" and got {held[2]} wrong." if held[2] else " and got none wrong.") if held else ""))
    log(f"(sight: {msg})")
    return msg


def _holdout(x, y, known, classes):
    """Train on most, test on the rest (every 4th picture): how well it really does. Returns
    (things spotted, things there to spot, things he said that aren't there), or None."""
    import numpy as np
    test = np.arange(len(y)) % 4 == 3
    if test.sum() < 4 or not y[~test].any(0).all():
        return None
    net = Net.train(x[~test], y[~test], classes, known[~test])
    said = net.probs(x[test]) >= SURE
    there = y[test] > 0
    return int((said & there).sum()), int(there.sum()), int((said & ~there & (known[test] > 0)).sum())


def train_in_background(log=print):
    with _lock:
        if _state["training"]:
            return False
        _state["training"] = True

    def go():
        try:
            _state["trained_msg"] = train(log=log)
        except Exception as e:  # noqa: BLE001
            _state["trained_msg"] = f"Training didn't work: {e}"
        finally:
            _state["training"] = False
    threading.Thread(target=go, daemon=True).start()
    return True


# ---- recognizing --------------------------------------------------------------------------------

def guess(jpeg, see=None):
    """[(label, how sure)] from his own network, or None (no network or eyes yet)."""
    net = network()
    see = see or eyes()
    if net is None or see is None:
        return None
    try:
        return net.predict(see(jpeg))
    except Exception:  # noqa: BLE001 - a bad picture or a model hiccup: just no guess
        return None


def note(jpeg, see=None):
    """A line for look(), or "" when he hasn't learned anything or isn't sure."""
    g = guess(jpeg, see)
    if not g:
        return ""
    return (f"My own eyes (the network G taught me): {', '.join(f'{n} ({p:.0%} sure)' for n, p in g)}. "
            "Trust what you see in the picture if it disagrees.")


def _counts(labels):
    counts = {}
    for names in labels.values():
        for n in names:
            counts[n] = counts.get(n, 0) + 1
    return counts


def status():
    labels = load_labels()
    counts = _counts(labels)
    net = network()
    return {"pictures": len(pics()), "labeled": len(labels), "counts": counts,
            "learned": net.classes if net else [], "eyes": os.path.exists(model_path()),
            "training": _state["training"], "last": _state["trained_msg"],
            "looking": _state["looking"], "look_msg": _state["look_msg"],
            "collecting": collecting(), "min_per_label": MIN_PER_LABEL}

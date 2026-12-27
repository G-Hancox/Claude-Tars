"""TARS learning his world: his own small neural network, trained on his own pictures.

How it works:
  1. Eyes. A pretrained vision network (CLIP ViT-B/32, the quantized ONNX export, ~90 MB,
     downloaded once to the PC) turns a picture into 512 numbers: a fingerprint of what's in it.
  2. Pictures. Each look() keeps a small copy here (sight/pics), at most one every 20 seconds,
     never a dark one. They stay on this PC: not in the repo, not in the OneDrive backup.
  3. Labels. G names a few on the Sight page ("the shop", "living room", "Gabe", "the printer").
  4. His network. A small two-layer network (512 -> 64 -> one output per label) trains on the
     labeled fingerprints, on the PC, in a few seconds. It's his: it only knows what G taught.
  5. Recognizing. After that every look() gets a line like "My own eyes: the shop (87%)",
     and it says nothing when he's unsure, rather than guess.

Without the vision model (not downloaded yet, or no onnxruntime) nothing breaks: looks work
as before and pictures are still collected for later.
"""
import json
import os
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

_lock = threading.Lock()
_state = {"last_kept": 0.0, "eyes": None, "net": None, "training": False, "trained_msg": ""}


# ---- where things live -----------------------------------------------------------------------

def folder(*parts):
    return tars_robot.path("sight", *parts)


def model_path():
    return tars_robot.shared("models", MODEL_NAME)


def _labels_file():
    return folder("labels.json")


def load_labels():
    try:
        with open(_labels_file(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_labels(labels):
    os.makedirs(folder(), exist_ok=True)
    tmp = _labels_file() + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(labels, f, indent=1)
    os.replace(tmp, _labels_file())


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


def label(pic_id, name):
    """Name a picture (or None / "" to unlabel it)."""
    name = " ".join(str(name or "").split())[:40]
    labels = load_labels()
    if name:
        labels[os.path.basename(str(pic_id))] = name
    else:
        labels.pop(os.path.basename(str(pic_id)), None)
    save_labels(labels)
    return labels


def delete(pic_id):
    pic_id = os.path.basename(str(pic_id))
    try:
        os.remove(pic_path(pic_id))
    except OSError:
        pass
    labels = load_labels()
    if labels.pop(pic_id, None) is not None:
        save_labels(labels)
    cache = _load_cache()
    if cache.pop(pic_id, None) is not None:
        _save_cache(cache)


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
    """512 -> 64 (ReLU) -> one output per label (softmax). Trained with Adam, weight decay."""

    def __init__(self, classes, w1, b1, w2, b2):
        self.classes, self.w1, self.b1, self.w2, self.b2 = list(classes), w1, b1, w2, b2

    def probs(self, x):
        import numpy as np
        x = np.atleast_2d(x)
        h = np.maximum(0, x @ self.w1 + self.b1)
        z = h @ self.w2 + self.b2
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        return e / e.sum(axis=1, keepdims=True)

    def predict(self, x):
        p = self.probs(x)[0]
        i = int(p.argmax())
        return self.classes[i], float(p[i])

    @classmethod
    def train(cls, x, y, classes, epochs=400, lr=0.01, decay=1e-3, seed=0):
        import numpy as np
        rng = np.random.default_rng(seed)
        n, d = x.shape
        k = len(classes)
        w1 = rng.normal(0, (2 / d) ** 0.5, (d, HIDDEN)).astype(np.float32)
        b1 = np.zeros(HIDDEN, np.float32)
        w2 = rng.normal(0, (2 / HIDDEN) ** 0.5, (HIDDEN, k)).astype(np.float32)
        b2 = np.zeros(k, np.float32)
        params = [w1, b1, w2, b2]
        m = [np.zeros_like(p) for p in params]
        v = [np.zeros_like(p) for p in params]
        onehot = np.eye(k, dtype=np.float32)[y]
        for t in range(1, epochs + 1):
            h_pre = x @ w1 + b1
            h = np.maximum(0, h_pre)
            z = h @ w2 + b2
            z = z - z.max(axis=1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(axis=1, keepdims=True)
            dz = (p - onehot) / n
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
                 classes=np.array(self.classes, dtype=object))
        os.replace(tmp, path)

    @classmethod
    def load(cls, path):
        import numpy as np
        with np.load(path, allow_pickle=True) as z:
            return cls(list(z["classes"]), z["w1"], z["b1"], z["w2"], z["b2"])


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
    counts = {}
    for name in labels.values():
        counts[name] = counts.get(name, 0) + 1
    classes = sorted(n for n, c in counts.items() if c >= MIN_PER_LABEL)
    if len(classes) < MIN_LABELS:
        short = ", ".join(f"{n} ({c})" for n, c in sorted(counts.items())) or "none yet"
        return (f"I need at least {MIN_LABELS} names with {MIN_PER_LABEL} pictures each to learn. "
                f"So far: {short}.")
    ids = [i for i, n in labels.items() if n in classes and os.path.exists(pic_path(i))]
    fp = fingerprints(ids, see)
    ids = [i for i in ids if i in fp]
    x = np.stack([fp[i] for i in ids]).astype(np.float32)
    y = np.array([classes.index(labels[i]) for i in ids])
    held = _holdout_accuracy(x, y, classes)
    net = Net.train(x, y, classes)
    net.save(net_path())
    _state["net"] = net
    unlabeled = [i for i in pics()[:120] if i not in labels]
    fingerprints(unlabeled, see)            # so the Sight page can show his guesses on these
    msg = (f"Learned {len(classes)} things from {len(ids)} pictures: {', '.join(classes)}."
           + (f" On pictures I hadn't trained on, I got {held:.0%} right." if held is not None else ""))
    log(f"(sight: {msg})")
    return msg


def _holdout_accuracy(x, y, classes):
    """Train on most, test on the rest (every 4th picture): how well it really does."""
    import numpy as np
    test = np.arange(len(y)) % 4 == 3
    if test.sum() < 4 or len(set(y[~test].tolist())) < len(classes):
        return None
    net = Net.train(x[~test], y[~test], classes)
    got = net.probs(x[test]).argmax(1)
    return float((got == y[test]).mean())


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
    """(label, confidence) from his own network, or None (no network or eyes yet)."""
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
    if not g or g[1] < SURE:
        return ""
    return (f"My own eyes (the network G taught me): {g[0]} ({g[1]:.0%} sure). "
            "Trust what you see in the picture if it disagrees.")


def status():
    labels = load_labels()
    counts = {}
    for name in labels.values():
        counts[name] = counts.get(name, 0) + 1
    net = network()
    return {"pictures": len(pics()), "labeled": len(labels), "counts": counts,
            "learned": net.classes if net else [], "eyes": os.path.exists(model_path()),
            "training": _state["training"], "last": _state["trained_msg"],
            "collecting": collecting(), "min_per_label": MIN_PER_LABEL}

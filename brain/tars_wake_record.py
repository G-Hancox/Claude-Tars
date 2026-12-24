"""Your own "Hey CASE" (or any robot's wake word), recorded for training.

You say the phrase into a robot's microphone (TARS's, until CASE has a body); the PC turns
each recording into the numbers the wake model hears (62 x 39 sound features per second,
plus a few shifted, sped-up and noisier copies) and keeps only those. The audio itself is
never saved. "Something else" recordings (anything but the phrase) are kept the same way, so
the model learns your voice saying other things isn't its name.

Kept in <robot folder>/wake/mine.npz: pos (n, 62, 39), neg (n, 62, 39), float16.
"""
import io
import os
import sys
import wave

import tars_robot

RATE = 16000
COPIES = 12           # feature copies per recording (shifts, speeds, noise)
RECORD_S = 2.5
HERE = os.path.dirname(os.path.abspath(__file__))
PI_DIR = os.path.join(os.path.dirname(HERE), "pi")


def folder(robot="case"):
    return os.path.join(tars_robot.folder_of(robot), "wake")


def store(robot="case"):
    return os.path.join(folder(robot), "mine.npz")


def _features():
    if PI_DIR not in sys.path:
        sys.path.insert(0, PI_DIR)
    from tars.wake import Features
    return Features()


def load(robot="case"):
    import numpy as np
    try:
        d = np.load(store(robot))
        return d["pos"], d["neg"]
    except (OSError, KeyError, ValueError):
        z = np.zeros((0, 62, 39), np.float16)
        return z, z.copy()


def counts(robot="case"):
    pos, neg = load(robot)
    return {"yes": len(pos) // COPIES, "other": len(neg) // COPIES}


def _audio(wav_bytes):
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != RATE and len(a):
        n = int(len(a) * RATE / sr)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    return a


def speech_span(a, frame=320):
    """(start, end) samples of the loud part, or None if it's all quiet."""
    import numpy as np
    if len(a) < frame:
        return None
    n = len(a) // frame
    e = np.sqrt((a[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    floor = np.percentile(e, 20)
    on = np.where(e > max(0.01, min(floor * 4, e.max() * 0.25)))[0]
    if not len(on):
        return None
    return int(on[0] * frame), int(min(len(a), (on[-1] + 1) * frame))


def windows(a, positive, rng, copies=COPIES):
    """1-second windows of a recording the way the detector would see them: for the phrase,
    ending just after it (as the detector scores the last second); for other talk, anywhere."""
    import numpy as np
    span = speech_span(a)
    if span is None:
        return []
    s, e = span
    out = []
    for _ in range(copies):
        x = a
        rate = rng.uniform(0.92, 1.08)                      # a little faster or slower
        idx = np.arange(0, len(x), rate)
        x = np.interp(idx, np.arange(len(x)), x).astype(np.float32)
        s2, e2 = int(s / rate), int(e / rate)
        if positive:
            end = e2 + int(rng.uniform(0.0, 0.2) * RATE)    # the window ends 0-0.2 s after him
            start = end - RATE
        else:
            start = int(rng.uniform(max(0, s2 - RATE // 2), max(s2, e2 - RATE // 2)))
        w = np.zeros(RATE, np.float32)
        lo, hi = max(0, start), min(len(x), start + RATE)
        if hi > lo:
            w[lo - start: hi - start] = x[lo:hi]
        w += rng.normal(0, rng.uniform(0.0005, 0.006), RATE).astype(np.float32)   # room noise
        out.append(w)
    return out


def add(wav_bytes, positive, robot="case", seed=None):
    """Turn one recording into feature copies and keep them. Returns the new counts, or
    raises ValueError if nobody was heard."""
    import numpy as np
    a = _audio(wav_bytes)
    rng = np.random.default_rng(seed)
    feats = [f for f in (_features().fixed(w) for w in windows(a, positive, rng)) if f is not None]
    del a, wav_bytes                                         # the audio goes no further
    if not feats:
        raise ValueError("I didn't hear anything: say it a bit louder, closer to the mic")
    pos, neg = load(robot)
    new = np.stack(feats).astype(np.float16)
    if positive:
        pos = np.concatenate([pos, new])
    else:
        neg = np.concatenate([neg, new])
    os.makedirs(folder(robot), exist_ok=True)
    tmp = store(robot) + ".tmp.npz"
    np.savez_compressed(tmp, pos=pos, neg=neg)
    os.replace(tmp, store(robot))
    return counts(robot)


def forget(robot="case"):
    """Drop every recording's numbers (start over)."""
    try:
        os.remove(store(robot))
    except OSError:
        pass
    return counts(robot)


def model_files(robot="case"):
    """The trained model and its notes, if training has made one."""
    name = "hey_" + robot
    f = folder(robot)
    onnx, meta = os.path.join(f, name + ".onnx"), os.path.join(f, name + "_meta.json")
    report = os.path.join(f, "report.txt")
    return {"onnx": onnx if os.path.isfile(onnx) else None,
            "meta": meta if os.path.isfile(meta) else None,
            "report": open(report, encoding="utf-8").read()[-1500:] if os.path.isfile(report) else ""}

"""Train a wake word ("Hey CASE") in WSL, on the graphics card if there is one.

  python3 wake_train.py <winhome> case "hey case"

1. Makes thousands of examples of the phrase with every voice it can find: the robots' trained
   voices, the PC voice, and Piper's LibriTTS voice (900+ speakers, downloaded once if it can
   be), each at different speeds and with different noise, room and pitch.
2. Learns what isn't the phrase: real speech (the voice-training clips), the robots' other
   names ("Hey TARS"), sound-alikes ("hey Kate", "hey chase", "in case"), half the phrase on
   its own, and noise.
3. Adds G's own recordings (wake/mine.npz from Endurance), weighted up.
4. Trains a small network on the same 62x39 sound features the Pi's detector computes (the
   feature code is imported from pi/tars/wake.py, so it hears exactly what the Pi will), picks
   the threshold that keeps false wakes rare, and writes hey_<robot>.onnx, its _meta.json and
   report.txt into <robot folder>/wake/.
"""
import glob
import io
import json
import os
import random
import sys
import time
import urllib.request
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "pi"))
from tars.wake import Features  # noqa: E402

RATE = 16000
LIBRITTS = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/libritts_r/medium/en_US-libritts_r-medium.onnx"
N_POS = 6000
N_NEG = 12000


def log(*a):
    print(*a, flush=True)


# ---- audio helpers -----------------------------------------------------------------------

def to16k(a, sr):
    if sr == RATE or not len(a):
        return a.astype(np.float32)
    n = int(len(a) * RATE / sr)
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)


def read_wav(path_or_bytes):
    f = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else path_or_bytes
    with wave.open(f) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return to16k(a, sr)


def trim(a, frame=160):
    n = len(a) // frame
    if n < 3:
        return a
    e = np.sqrt((a[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    on = np.where(e > max(0.008, e.max() * 0.05))[0]
    return a[on[0] * frame:(on[-1] + 1) * frame] if len(on) else a


def stretch(a, rate):
    idx = np.arange(0, len(a), rate)
    return np.interp(idx, np.arange(len(a)), a).astype(np.float32)


def room(a, rng):
    """A short random room echo, sometimes."""
    if rng.random() < 0.5:
        return a
    n = int(RATE * rng.uniform(0.05, 0.3))
    t = np.arange(n) / RATE
    ir = rng.standard_normal(n).astype(np.float32) * np.exp(-6.9 * t / (n / RATE))
    ir[0] = 1.0
    wet = np.convolve(a, ir * rng.uniform(0.05, 0.3))[: len(a)]
    return (a + wet).astype(np.float32)


def place(clip, rng, end_at=None, noise_bank=None):
    """A 1 s window with the clip in it, ending at end_at seconds into the window (or
    anywhere), over background noise."""
    w = np.zeros(RATE, np.float32)
    if end_at is None:
        end = int(rng.uniform(0.3, 1.0) * RATE) if len(clip) < RATE else RATE
    else:
        end = int(end_at * RATE)
    start = end - len(clip)
    lo = max(0, start)
    w[lo:end] = clip[lo - start:]
    peak = np.max(np.abs(w)) + 1e-6
    w = w / peak * rng.uniform(0.2, 0.9)
    snr_db = rng.uniform(5, 35)
    sig = np.sqrt(np.mean(w ** 2)) + 1e-6
    noise = rng.standard_normal(RATE).astype(np.float32)
    if noise_bank and rng.random() < 0.5:
        nb = noise_bank[rng.integers(len(noise_bank))]
        if len(nb) > RATE:
            s = rng.integers(len(nb) - RATE)
            noise = nb[s:s + RATE] / (np.sqrt(np.mean(nb[s:s + RATE] ** 2)) + 1e-6)
    w = w + noise * sig / (10 ** (snr_db / 20))
    return w.astype(np.float32)


# ---- voices ------------------------------------------------------------------------------

def find_voices(winhome):
    out = []
    pats = [f"{winhome}/.claude_*/voice-training/model*/*.onnx", f"{winhome}/.claude_*/pc-voice/*.onnx",
            os.path.expanduser("~/voice-train/wake-voices/*.onnx")]
    for pat in pats:
        for p in glob.glob(pat):
            if os.path.isfile(p + ".json") and p not in out:
                out.append(p)
    return out


def get_libritts():
    dst = os.path.expanduser("~/voice-train/wake-voices/en_US-libritts_r-medium.onnx")
    if os.path.isfile(dst) and os.path.isfile(dst + ".json"):
        return dst
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        for src, d in ((LIBRITTS, dst), (LIBRITTS + ".json", dst + ".json")):
            log(f"Downloading {os.path.basename(d)} (once)...")
            with urllib.request.urlopen(src, timeout=300) as r, open(d + ".part", "wb") as f:
                while True:
                    b = r.read(1 << 16)
                    if not b:
                        break
                    f.write(b)
            os.replace(d + ".part", d)
        return dst
    except Exception as e:  # noqa: BLE001
        log(f"(couldn't download the many-speaker voice: {e}; going on with the voices here)")
        return None


class Voice:
    def __init__(self, path):
        from piper import PiperVoice
        self.v = PiperVoice.load(path)
        meta = json.load(open(path + ".json", encoding="utf-8"))
        self.speakers = int(meta.get("num_speakers") or 1)
        self.name = os.path.basename(path)

    def say(self, text, rng):
        sid = int(rng.integers(self.speakers)) if self.speakers > 1 else None
        ls, ns, nw = rng.uniform(0.8, 1.35), rng.uniform(0.4, 0.9), rng.uniform(0.5, 1.0)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            try:
                from piper import SynthesisConfig
                cfg = SynthesisConfig(speaker_id=sid, length_scale=ls, noise_scale=ns, noise_w_scale=nw)
                self.v.synthesize_wav(text, w, syn_config=cfg)
            except ImportError:
                self.v.synthesize(text, w, speaker_id=sid, length_scale=ls, noise_scale=ns, noise_w=nw)
        return trim(read_wav(buf.getvalue()))


# ---- the data ------------------------------------------------------------------------------

def phrases(robot):
    name = robot.lower()
    pos = [f"Hey {name}", f"hey {name}", f"Hey, {name}.", f"Hey {name}!", f"Hey {name}?", f"hey, {name}"]
    others = ["tars", "kate", "chase", "case", "jace", "mace", "race", "base", "cass", "casey", "kay",
              "james", "grace", "dave", "steve", "jason", "trace", "face", "space", "place"]
    neg = [f"hey {o}" for o in others if o != name] + [
        name, f"in {name}", f"just in {name}", f"{name} closed", "hey", "hey there", "okay", "hey you",
        "TARS", "hey TARS", "hey TARS, what's up", f"the {name} is open", f"what's the {name}",
        "a basic case", "hello", "hey guys", "hey babe", "take a seat", "pay the rate"]
    if name != "case":
        neg = [n for n in neg if name not in n.split()] + [f"in {name}"]
    return pos, neg


def speech_bank(winhome, limit=1500):
    files = glob.glob(f"{winhome}/.claude_*/voice-training/clips/*.wav")
    random.Random(1).shuffle(files)
    bank = []
    for p in files[:limit]:
        try:
            a = read_wav(p)
            if len(a) > RATE // 2:
                bank.append(a)
        except Exception:  # noqa: BLE001
            pass
    return bank


def build(winhome, robot, rng):
    feats = Features()
    voices = find_voices(winhome)
    lib = get_libritts()
    if lib and lib not in voices:
        voices.append(lib)
    log("Voices:", ", ".join(os.path.basename(v) for v in voices) or "none")
    vs = []
    for p in voices:
        try:
            vs.append(Voice(p))
        except Exception as e:  # noqa: BLE001
            log(f"(skipping {os.path.basename(p)}: {e})")
    if not vs:
        raise SystemExit("No voices could be loaded: is the voice training set up?")
    # the many-speaker voice gets most of the examples
    weights = np.array([8.0 if v.speakers > 50 else 1.0 for v in vs])
    weights /= weights.sum()
    pos_text, neg_text = phrases(robot)
    bank = speech_bank(winhome)
    log(f"Real speech for 'not it': {len(bank)} clips")

    def synth(texts, n, label):
        out, t0 = [], time.time()
        while len(out) < n:
            v = vs[rng.choice(len(vs), p=weights)]
            text = texts[rng.integers(len(texts))]
            try:
                a = v.say(text, rng)
            except Exception:  # noqa: BLE001
                continue
            for _ in range(3):                       # three different windows/augments per utterance
                b = room(stretch(a, rng.uniform(0.9, 1.1)), rng)
                yield_one = place(b, rng, end_at=rng.uniform(0.8, 1.0) if label else None, noise_bank=bank)
                f = feats.fixed(yield_one)
                if f is not None:
                    out.append(f)
            if len(out) % 600 < 3:
                log(f"  {label and 'phrase' or 'sound-alikes'}: {len(out)}/{n} ({time.time() - t0:.0f} s)")
        return out[:n]

    log("Making examples of the phrase...")
    pos = synth(pos_text, N_POS, 1)
    log("Making sound-alikes...")
    neg = synth(neg_text, N_NEG // 3, 0)
    log("Half the phrase on its own, and the phrase cut off early...")
    half = []
    while len(half) < N_NEG // 6:
        v = vs[rng.choice(len(vs), p=weights)]
        try:
            a = v.say(pos_text[rng.integers(len(pos_text))], rng)
        except Exception:  # noqa: BLE001
            continue
        k = len(a)
        part = a[: int(k * rng.uniform(0.3, 0.5))] if rng.random() < 0.5 else a[int(k * rng.uniform(0.45, 0.6)):]
        f = feats.fixed(place(part, rng, noise_bank=bank))
        if f is not None:
            half.append(f)
        # the whole phrase, but the window ends before it's done
        f = feats.fixed(place(a[: int(k * rng.uniform(0.4, 0.7))], rng, end_at=rng.uniform(0.8, 1.0), noise_bank=bank))
        if f is not None:
            half.append(f)
    neg += half
    log("Real speech...")
    while len(neg) < N_NEG and bank:
        a = bank[rng.integers(len(bank))]
        if len(a) > RATE:
            s = rng.integers(len(a) - RATE)
            a = a[s:s + RATE]
        f = feats.fixed(place(a, rng, noise_bank=bank))
        if f is not None:
            neg.append(f)
    log("Noise...")
    for _ in range(600):
        f = feats.fixed(place(np.zeros(10, np.float32), rng, noise_bank=bank))
        if f is not None:
            neg.append(f)
    return np.stack(pos), np.stack(neg)


# ---- the model -----------------------------------------------------------------------------

def train(pos, neg, mine_pos, mine_neg, out_dir, robot):
    import torch
    from torch import nn
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    log(f"Training on {dev}: {len(pos)} phrase, {len(neg)} not, plus yours: "
        f"{len(mine_pos)} phrase, {len(mine_neg)} not")

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.conv = nn.Sequential(
                nn.Conv1d(39, 64, 5, padding=2), nn.BatchNorm1d(64), nn.ReLU(),
                nn.Conv1d(64, 64, 5, padding=2), nn.BatchNorm1d(64), nn.ReLU(), nn.MaxPool1d(2),
                nn.Conv1d(64, 96, 3, padding=1), nn.BatchNorm1d(96), nn.ReLU(), nn.Dropout(0.2))
            self.gru = nn.GRU(96, 64, batch_first=True)
            self.fc = nn.Linear(64, 1)

        def forward(self, x):                       # x: (batch, 62, 39)
            h = self.conv(x.transpose(1, 2)).transpose(1, 2)
            o, _ = self.gru(h)
            return torch.sigmoid(self.fc(o[:, -1]))

    rng = np.random.default_rng(0)

    def split(a, frac=0.15):
        idx = rng.permutation(len(a))
        k = int(len(a) * frac)
        return a[idx[k:]], a[idx[:k]]

    ptr, pva = split(pos)
    ntr, nva = split(neg)
    mptr, mpva = split(mine_pos, 0.25) if len(mine_pos) >= 8 else (mine_pos, mine_pos[:0])
    mntr, mnva = split(mine_neg, 0.25) if len(mine_neg) >= 8 else (mine_neg, mine_neg[:0])
    X = np.concatenate([ptr, mptr, mptr, mptr, ntr, mntr, mntr]).astype(np.float32)   # his weighted x3 / x2
    y = np.concatenate([np.ones(len(ptr) + 3 * len(mptr)), np.zeros(len(ntr) + 2 * len(mntr))]).astype(np.float32)
    Xt, yt = torch.tensor(X), torch.tensor(y)[:, None]
    net = Net().to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=1e-4)
    lossf = nn.BCELoss(weight=None)
    epochs = 25
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-3, total_steps=epochs * (len(X) // 128 + 1))

    def score(a):
        if not len(a):
            return np.zeros(0)
        net.eval()
        with torch.no_grad():
            return np.concatenate([net(torch.tensor(a[i:i + 512].astype(np.float32)).to(dev)).cpu().numpy()[:, 0]
                                   for i in range(0, len(a), 512)])

    for ep in range(epochs):
        net.train()
        perm = torch.randperm(len(Xt))
        total = 0.0
        for i in range(0, len(perm), 128):
            b = perm[i:i + 128]
            xb, yb = Xt[b].to(dev), yt[b].to(dev)
            xb = xb + 0.05 * torch.randn_like(xb)              # a little feature noise
            # false wakes cost more than a missed one: weigh the "not it" side up a bit
            w = torch.where(yb > 0.5, torch.ones_like(yb), torch.full_like(yb, 1.5))
            loss = (nn.functional.binary_cross_entropy(net(xb), yb, reduction="none") * w).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            total += float(loss) * len(b)
        if ep % 5 == 4 or ep == epochs - 1:
            sp, sn = score(pva), score(nva)
            log(f"  round {ep + 1}/{epochs}: loss {total / len(perm):.4f}, "
                f"hears the phrase {np.mean(sp > 0.5) * 100:.1f}%, false wakes {np.mean(sn > 0.5) * 100:.2f}%")

    sp, sn, smp, smn = score(pva), score(nva), score(mpva), score(mnva)
    # the lowest threshold whose false wakes stay at or under 0.3% of 'not it' windows
    best = 0.9
    for t in np.arange(0.30, 0.99, 0.01):
        if np.mean(sn >= t) <= 0.003:
            best = float(t)
            break
    hear = float(np.mean(sp >= best)) if len(sp) else 0.0
    hear_g = float(np.mean(smp >= best)) if len(smp) else None
    fa = float(np.mean(sn >= best))
    fa_g = float(np.mean(smn >= best)) if len(smn) else None

    os.makedirs(out_dir, exist_ok=True)
    name = f"hey_{robot}"
    net.eval().cpu()
    dummy = torch.zeros(1, 62, 39)
    path = os.path.join(out_dir, name + ".onnx")
    try:
        torch.onnx.export(net, dummy, path, input_names=["features"], output_names=["score"],
                          opset_version=13, dynamo=False)
    except TypeError:
        torch.onnx.export(net, dummy, path, input_names=["features"], output_names=["score"], opset_version=13)
    meta = {"wake_word": f"hey {robot}", "sample_rate": RATE, "n_mfcc": 13, "n_features": 39, "n_fft": 512,
            "target_frames": 62, "optimal_threshold": round(best, 2),
            "hears_phrase": round(hear, 4), "false_wakes": round(fa, 4),
            "hears_gabe": None if hear_g is None else round(hear_g, 4),
            "false_wakes_gabe": None if fa_g is None else round(fa_g, 4),
            "n_positive_samples": int(len(pos) + len(mine_pos)), "n_negative_samples": int(len(neg) + len(mine_neg)),
            "trained_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    json.dump(meta, open(os.path.join(out_dir, name + "_meta.json"), "w"), indent=2)
    lines = [f"Hey {robot.upper()}: trained {meta['trained_at']}",
             f"Threshold {best:.2f}",
             f"Hears the phrase (generated voices, held back): {hear * 100:.1f}%",
             f"False wakes (other speech and sound-alikes, held back): {fa * 100:.2f}%"]
    if hear_g is not None:
        lines.append(f"Hears YOU (your recordings, held back): {hear_g * 100:.1f}%")
    else:
        lines.append("Your recordings: fewer than 8, so none held back to test with. Record more for a better model.")
    if fa_g is not None:
        lines.append(f"False wakes on your other talk: {fa_g * 100:.1f}%")
    open(os.path.join(out_dir, "report.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    log("\n".join(lines))
    # check the exported file scores like the network
    try:
        import onnxruntime as ort
        s = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        o = s.run(None, {s.get_inputs()[0].name: pva[:4].astype(np.float32)[:1]})[0]
        log(f"(exported model checked: {float(o[0][0]):.3f})")
    except Exception as e:  # noqa: BLE001
        log(f"(couldn't check the exported model: {e})")


def main():
    winhome, robot = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "case").lower()
    out = f"{winhome}/.claude_{robot}/wake"
    rng = np.random.default_rng(int(time.time()))
    cache = os.path.expanduser(f"~/voice-train/wake-{robot}-data.npz")
    if os.path.isfile(cache) and "--fresh" not in sys.argv:
        log("Using the examples made last time (add --fresh to make new ones)")
        d = np.load(cache)
        pos, neg = d["pos"], d["neg"]
    else:
        pos, neg = build(winhome, robot, rng)
        np.savez_compressed(cache, pos=pos.astype(np.float16), neg=neg.astype(np.float16))
    try:
        m = np.load(os.path.join(out, "mine.npz"))
        mp, mn = m["pos"].astype(np.float32), m["neg"].astype(np.float32)
    except (OSError, KeyError):
        mp = mn = np.zeros((0, 62, 39), np.float32)
    train(pos.astype(np.float32), neg.astype(np.float32), mp, mn, out, robot)
    log(f"\nDone: {out}/hey_{robot}.onnx. In Endurance: Put on {robot.upper()}'s body.")


if __name__ == "__main__":
    main()

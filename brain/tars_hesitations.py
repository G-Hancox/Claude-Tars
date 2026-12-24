"""His real thinking sounds: "hmm", "um" and "uh" cut from his own recordings.

Piper reads a written "Hmm" as a word, and the trained voice never learned the sounds,
because the transcripts it trained on leave them out. So this goes back to the recordings
in voice-training\\raw, listens again with Whisper told to write the "um"s down, and cuts
out the ones that stand on their own (a little quiet either side), only from stretches that
were kept as his voice. They're saved beside his trained voice, in
voice-training\\model\\hesitations\\ (hmm_1.wav, um_1.wav, uh_1.wav ...), and from then on any
"hmm", "um" or "uh" in what he says plays one of them, on the PC and, once sent over, on his
body. Personal use only, like the voice itself: they never go in the repo.

Don't like one? Rename it (rejected-hmm_1.wav, say): it's no longer used, and finding them
again leaves it out. Run it after training (it uses the graphics card): Endurance's voice panel → Find thinking
sounds, or  python tars_hesitations.py tars
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pi"))

import tars_voice_prep as prep  # noqa: E402

# Told it's transcribing someone who says "um", Whisper writes them down instead of tidying
# them away.
PROMPT = "Umm, so, uh, hmm. Well, um, I mean, uh... yeah. Hmm, mm-hmm."
MIN_S, MAX_S = 0.22, 1.4          # shorter is a click, longer is probably a word
GAP_S = 0.06                     # quiet needed either side
PAD_S = 0.04
MOST = 10                        # kept per kind


def out_dir(robot="tars"):
    return os.path.join(prep.folder(robot), "model", "hesitations")


def _kept_ranges(data):
    """{source: [(start, end)]}: the stretches kept as his voice when the clips were made."""
    out = {}
    for c in data.get("clips", []):
        if c.get("keep", True) and c.get("source"):
            out.setdefault(c["source"], []).append((c["start"], c["end"]))
    return out


def candidates(words, ranges):
    """From one recording's words [(start, end, word, prob)], the thinking sounds worth
    keeping: [(kind, start, end, prob)]."""
    from tars.audio import HES_RE, hesitation_kind
    found = []
    for i, (s, e, w, p) in enumerate(words):
        token = w.strip()
        m = HES_RE.fullmatch(token)
        if not m or not MIN_S <= e - s <= MAX_S:
            continue
        before = words[i - 1][1] if i else -1.0
        after = words[i + 1][0] if i + 1 < len(words) else 1e9
        if s - before < GAP_S or after - e < GAP_S:
            continue                                   # run into a word: not clean
        if ranges and not any(a - 0.2 <= s and e <= b + 0.2 for a, b in ranges):
            continue                                   # not a stretch kept as him
        found.append((hesitation_kind(m.group(1)), s, e, p if p is not None else 0.5))
    return found


def best(found, most=MOST):
    """The clearest ones of each kind: Whisper's surest first, a natural length preferred."""
    by_kind = {}
    for kind, s, e, p in found:
        natural = 1.0 - min(1.0, abs((e - s) - 0.55) / 0.6)
        by_kind.setdefault(kind, []).append((p * 0.7 + natural * 0.3, s, e, kind))
    return {k: sorted(v, reverse=True)[:most] for k, v in by_kind.items()}


def _fade(a, rate, ms=15):
    n = min(len(a) // 3, int(rate * ms / 1000))
    if n:
        import numpy as np
        ramp = np.linspace(0, 1, n, dtype=a.dtype)
        a[:n] *= ramp
        a[-n:] *= ramp[::-1]
    return a


def harvest(robot="tars", progress=print, transcribe=None, decode=None):
    """Find and save his thinking sounds. Returns how many were saved."""
    import tars_hearing
    data = prep.load(robot)
    ranges = _kept_ranges(data)
    raw = prep.paths(robot)["raw"]
    decode = decode or prep.decode
    if transcribe is None:
        def transcribe(audio16):
            segs, _ = tars_hearing.model().transcribe(audio16, beam_size=5, word_timestamps=True,
                                                      initial_prompt=PROMPT, vad_filter=False,
                                                      condition_on_previous_text=True)
            return [(w.start, w.end, w.word, w.probability) for s in segs for w in (s.words or [])]
    found, audio_of = [], {}
    sources = [n for n in data.get("done", []) if os.path.isfile(os.path.join(raw, n))]
    if not sources:
        progress("No recordings to listen to: they're the ones in voice-training\\raw.")
        return 0
    for i, name in enumerate(sources, 1):
        progress(f"({i}/{len(sources)}) Listening to {name} for thinking sounds...")
        try:
            audio = decode(os.path.join(raw, name))
        except Exception as e:  # noqa: BLE001
            progress(f"  couldn't read it: {e}")
            continue
        words = transcribe(prep.resample(audio, prep.RATE, 16000))
        here = candidates(words, ranges.get(name, []))
        progress(f"  {len(here)} found")
        found += [(k, s, e, p, name) for k, s, e, p in here]
        audio_of[name] = audio
    no = rejected(robot)                           # ones G turned down before stay out
    found = [f for f in found if (f[4], round(f[1], 2)) not in no]
    picked = best([(k, s, e, p) for k, s, e, p, _n in found])
    where = {(k, s, e): n for k, s, e, _p, n in found}
    out = out_dir(robot)
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):                      # the old set goes: this is the new one
        if re.match(r"^(hmm|um|uh)_\d+\.wav$", f):
            os.remove(os.path.join(out, f))
    saved, listing = 0, []
    for kind, rows in picked.items():
        for n, (_score, s, e, k) in enumerate(rows, 1):
            src = where[(k, s, e)]
            a = audio_of[src][max(0, int((s - PAD_S) * prep.RATE)): int((e + PAD_S) * prep.RATE)].copy()
            a = _fade(prep.even_loudness(a, target_rms=0.06), prep.RATE)
            fname = f"{kind}_{n}.wav"
            prep.write_wav(os.path.join(out, fname), a)
            listing.append({"file": fname, "source": src, "start": round(s, 2), "end": round(e, 2)})
            saved += 1
    with open(os.path.join(out, "hesitations.json"), "w", encoding="utf-8") as f:
        json.dump(listing, f, indent=1)
    kinds = ", ".join(f"{len(v)} {k}" for k, v in picked.items()) or "none"
    progress(f"Done: {saved} thinking sounds ({kinds}), in {out}")
    return saved


def rejected(robot="tars"):
    """(source, start) of every sound G turned down: a file he renamed to rejected-hmm_1.wav
    (anything not named hmm_/um_/uh_N.wav) is looked up in the last listing and remembered in
    rejected.json, so finding sounds again never brings it back."""
    out = out_dir(robot)
    keep = os.path.join(out, "rejected.json")
    no = set()
    try:
        with open(keep, encoding="utf-8") as f:
            no = {(a, b) for a, b in json.load(f)}
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(out, "hesitations.json"), encoding="utf-8") as f:
            listing = json.load(f)
        here = set(os.listdir(out))
    except (OSError, ValueError):
        listing, here = [], set()
    for row in listing:
        if row["file"] not in here:                # renamed or moved away: turned down
            no.add((row["source"], round(row["start"], 2)))
    if no:
        with open(keep, "w", encoding="utf-8") as f:
            json.dump(sorted(no), f, indent=1)
    return no


def files(robot="tars"):
    out = out_dir(robot)
    try:
        return sorted(f for f in os.listdir(out) if re.match(r"^(hmm|um|uh)_\d+\.wav$", f))
    except OSError:
        return []


if __name__ == "__main__":
    harvest(sys.argv[1] if len(sys.argv) > 1 else "tars")

"""Getting a robot's voice (CASE's, or TARS's if it's ever retrained) ready to train: drop recordings in, get clean clips with transcripts.

    %USERPROFILE%\\.claude_case\\voice-training\\     (TARS: .claude_tars\\voice-training)
        raw\\        drop recordings here (wav, mp3, m4a, mp4, flac, ogg...; one speaker is best)
        clips\\      the cut clips, 22,050 Hz mono WAV, even loudness
        clips.json  each clip: where it came from, its transcript, keep or not, how much it
                    sounds like the rest (to catch an interviewer's lines)
        dataset\\    "Export for training": wavs\\ + metadata.csv (clip|text), what Piper trains on

"Prepare new recordings" (the chat app's voice page, or `python tars_voice_prep.py`) cuts each
new recording into sentence-sized clips (2-15 s) at the pauses, transcribes them on this PC,
and splits by voice: in an interview only his stretches become clips (him = whoever talks most, or matched against clips G has already checked), and any clip that still sounds unlike the rest is flagged. "Redo this recording" cuts one again. G listens, fixes the text and unticks what
isn't the right voice on the voice page, then exports. Nothing leaves this PC.

Personal use only: a voice trained on a real actor stays on G's robot.
"""
import json
import os
import threading
import wave

import tars_robot

RATE = 22050                 # what Piper trains on
MIN_S, MAX_S, JOIN_GAP_S = 1.5, 15.0, 0.6
PAD_S = 0.12
AUDIO = (".wav", ".mp3", ".m4a", ".mp4", ".flac", ".ogg", ".opus", ".aac", ".webm", ".mkv", ".mov")


def folder(robot="case"):
    return os.path.join(tars_robot.folder_of(robot), "voice-training")


def paths(robot="case"):
    root = folder(robot)
    return {"root": root, "raw": os.path.join(root, "raw"), "clips": os.path.join(root, "clips"),
            "list": os.path.join(root, "clips.json"), "dataset": os.path.join(root, "dataset")}


def ensure(robot="case"):
    p = paths(robot)
    for k in ("raw", "clips"):
        os.makedirs(p[k], exist_ok=True)
    readme = os.path.join(p["raw"], "PUT RECORDINGS HERE.txt")
    if not os.path.exists(readme):
        with open(readme, "w", encoding="utf-8") as f:
            f.write("Drop recordings of the voice here (interviews, podcasts: him talking, no music if you "
                    "can help it). Then press 'Prepare new recordings' on the voice page.\n")
    return p


def load(robot="case"):
    try:
        with open(paths(robot)["list"], encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"clips": [], "done": []}


def save(data, robot="case"):
    p = paths(robot)
    tmp = p["list"] + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, p["list"])


# ---- reading any recording ---------------------------------------------------------------------

def decode(path, rate=RATE):
    """Mono float32 samples at `rate`, from any file PyAV (installed with faster-whisper) reads."""
    import numpy as np
    if path.lower().endswith(".wav"):
        try:
            with wave.open(path) as w:
                ch, width, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
                raw = w.readframes(w.getnframes())
            if width == 2:
                a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                if ch > 1:
                    a = a.reshape(-1, ch).mean(axis=1)
                return resample(a, sr, rate)
        except wave.Error:
            pass                         # a WAV PyAV can read but wave can't (float, 24-bit...)
    import av
    out = []
    with av.open(path) as c:
        stream = next(s for s in c.streams if s.type == "audio")
        res = av.AudioResampler(format="flt", layout="mono", rate=rate)
        for frame in c.decode(stream):
            for f in res.resample(frame):
                out.append(f.to_ndarray().reshape(-1))
        for f in res.resample(None) or []:
            out.append(f.to_ndarray().reshape(-1))
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


def resample(a, sr, rate):
    import numpy as np
    if sr == rate or not len(a):
        return a.astype(np.float32)
    n = int(round(len(a) * rate / sr))
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)


def write_wav(path, a, rate=RATE):
    import numpy as np
    pcm = (np.clip(a, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def even_loudness(a, target_rms=0.08, peak=0.95):
    import numpy as np
    rms = float(np.sqrt(np.mean(a ** 2))) if len(a) else 0.0
    if rms < 1e-5:
        return a
    a = a * (target_rms / rms)
    top = float(np.max(np.abs(a)))
    return a * (peak / top) if top > peak else a


# ---- cutting at the pauses -----------------------------------------------------------------

TAIL_MAX_S = 0.5             # how far past Whisper's end a clip may run to let the last sound finish
TAIL_QUIET = 0.15            # "finished" = 40 ms windows this quiet, relative to the clip


def sound_end(audio, end, next_start=None, rate=RATE):
    """Where the clip should stop: past Whisper's end time (which is often early, chopping the
    last consonant) until the sound has really died away, at most TAIL_MAX_S more, and never
    into the next clip."""
    import numpy as np
    limit = end + TAIL_MAX_S
    if next_start is not None:
        limit = min(limit, max(end, next_start - 0.02))
    lo, hi = int(max(0, end - 1.0) * rate), int(min(len(audio), limit * rate))
    seg = audio[lo:int(end * rate)]
    ref = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
    win = int(0.04 * rate)
    t = int(end * rate)
    while t + win <= hi:
        if float(np.sqrt(np.mean(audio[t:t + win] ** 2))) < TAIL_QUIET * ref:
            return min(limit, (t + win) / rate + 0.06)      # a breath of quiet after it
        t += win // 2
    return min(limit, max(end + PAD_S, hi / rate))


def sound_start(audio, start, prev_end=None, rate=RATE):
    """Where the clip should begin: before Whisper's start time (often late, clipping the first
    sound) back to real quiet, at most TAIL_MAX_S earlier, and never into the previous clip."""
    import numpy as np
    limit = start - TAIL_MAX_S
    if prev_end is not None:
        limit = max(limit, min(start, prev_end + 0.02))
    limit = max(0.0, limit)
    seg = audio[int(start * rate):int((start + 1.0) * rate)]
    ref = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
    win = int(0.04 * rate)
    t = int(start * rate)
    lo = int(limit * rate)
    while t - win >= lo:
        if float(np.sqrt(np.mean(audio[t - win:t] ** 2))) < TAIL_QUIET * ref:
            return max(limit, (t - win) / rate - 0.06)       # a breath of quiet before it
        t -= win // 2
    return max(limit, min(start - PAD_S, lo / rate))


def mid_sentence(clips):
    """Clips that start or end in the middle of a sentence: a long stretch of talk Whisper split
    at a word, so the cut lands while he's still speaking. They teach a voice to start and stop
    words abruptly, so they're left out of training. `clips` from one recording, in order."""
    out = set()
    for i, c in enumerate(clips):
        nxt = clips[i + 1] if i + 1 < len(clips) else None
        prev = clips[i - 1] if i else None
        if nxt and nxt["start"] - c["end"] < 0.3 and c["text"].strip()[-1:] not in ".!?":
            out.add(c["clip"])
        if prev and c["start"] - prev["end"] < 0.3 and prev["text"].strip()[-1:] not in ".!?":
            out.add(c["clip"])
    return out


MAX_JOIN_S = 16.0            # whole sentences up to this long are joined back from their pieces


def _linked(a, b):
    """b carries straight on from a, mid-sentence."""
    return b["start"] - a["end"] < 0.3 and a["text"].strip()[-1:] not in ".!?"


def chains(clips):
    """Runs of pieces of the same long sentence (two or more), from one recording in order."""
    out, cur = [], []
    for c in clips:
        if cur and _linked(cur[-1], c):
            cur.append(c)
        else:
            if len(cur) > 1:
                out.append(cur)
            cur = [c]
    if len(cur) > 1:
        out.append(cur)
    return out


# ---- matching the tone of different recordings ---------------------------------------------
# Interviews recorded on different mics in different rooms each teach the voice a slightly
# different sound, and the trained voice then switches between them word to word. Before
# training, each recording is EQ'd towards the ones chosen as the reference ("tone_match").

BANDS = [80 * 2 ** (i / 3) for i in range(22)]          # 1/3-octave centres, 80 Hz to ~10 kHz
MATCH_LIMIT_DB = 9.0


def tone_profile(pieces, rate=RATE):
    """Average level per 1/3-octave band (dB) over some stretches of speech."""
    import numpy as np
    n = 2048
    f = np.fft.rfftfreq(n, 1 / rate)
    acc, frames = np.zeros(len(f)), 0
    win = np.hanning(n)
    for a in pieces:
        for i in range(0, len(a) - n, n // 2):
            fr = a[i:i + n]
            if np.sqrt(np.mean(fr ** 2)) < 0.01:              # skip pauses
                continue
            acc += np.abs(np.fft.rfft(fr * win)) ** 2
            frames += 1
    if not frames:
        return None
    spec = acc / frames
    out = []
    for c in BANDS:
        sel = (f >= c / 2 ** (1 / 6)) & (f < c * 2 ** (1 / 6))
        out.append(10 * np.log10(spec[sel].mean() + 1e-12))
    out = np.array(out)
    return out - out.mean()                                 # shape only, not loudness


def match_curve(src, ref):
    """The EQ (dB per band) that moves `src`'s tone towards `ref`'s, smoothed and limited."""
    import numpy as np
    d = np.clip(ref - src, -MATCH_LIMIT_DB, MATCH_LIMIT_DB)
    return np.convolve(np.pad(d, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")


def apply_curve(a, curve, rate=RATE):
    import numpy as np
    if curve is None or not len(a):
        return a
    size = 1 << int(np.ceil(np.log2(len(a) + 1)))
    f = np.fft.rfftfreq(size, 1 / rate)
    g = np.interp(np.log2(np.maximum(f, 20)), np.log2(BANDS), curve, left=curve[0], right=curve[-1])
    return np.fft.irfft(np.fft.rfft(a, size) * 10 ** (g / 20), size)[:len(a)].astype(a.dtype)


def recut(robot="case", sources=None, progress=print):
    """Cut the kept clips again from the original recordings, with endings that let the last
    sound finish (the first cut often chopped it). Same start, same words, same file names.
    Returns how many were redone."""
    p = paths(robot)
    data = load(robot)
    by_src = {}
    for c in data["clips"]:
        if c.get("keep") and (not sources or c["source"] in sources):
            by_src.setdefault(c["source"], []).append(c)
    n = 0
    refs = set(data.get("tone_match") or [])
    audios, curves = {}, {}
    if refs:
        progress("  measuring each recording's tone...")
        profiles = {}
        for src, clips in by_src.items():
            try:
                audios[src] = decode(os.path.join(p["raw"], src))
            except Exception as e:  # noqa: BLE001
                progress(f"  couldn't read {src}: {e}")
                continue
            profiles[src] = tone_profile([audios[src][int(c["start"] * RATE):int(c["end"] * RATE)] for c in clips])
        ref_list = [profiles[r] for r in refs if profiles.get(r) is not None]
        if ref_list:
            import numpy as np
            ref = np.mean(ref_list, axis=0)
            curves = {s: match_curve(pr, ref) for s, pr in profiles.items() if pr is not None and s not in refs}
    for src, clips in by_src.items():
        try:
            audio = audios.get(src)
            if audio is None:
                audio = decode(os.path.join(p["raw"], src))
        except Exception as e:  # noqa: BLE001
            progress(f"  couldn't read {src}: {e}")
            continue
        if src in curves:
            audio = apply_curve(audio, curves[src])
            progress(f"  {src}: tone matched (bass {curves[src][:4].mean():+.1f} dB, "
                     f"mids {curves[src][10:14].mean():+.1f} dB)")
        clips.sort(key=lambda c: c["start"])
        for i, c in enumerate(clips):
            nxt = clips[i + 1]["start"] if i + 1 < len(clips) else None
            prev = clips[i - 1]["end"] if i else None
            a = audio[int(sound_start(audio, c["start"], prev) * RATE): int(sound_end(audio, c["end"], nxt) * RATE)]
            write_wav(os.path.join(p["clips"], c["clip"]), even_loudness(a))
            n += 1
        # the pieces of one long sentence, joined back into the whole sentence when it isn't too long
        joined = [j for j in data.get("joined", []) if j["source"] != src]
        pos = {c["clip"]: i for i, c in enumerate(clips)}
        for ch in chains(clips):
            first, last = ch[0], ch[-1]
            if last["end"] - first["start"] > MAX_JOIN_S or last["text"].strip()[-1:] not in ".!?,":
                continue
            i, k = pos[first["clip"]], pos[last["clip"]]
            prev = clips[i - 1]["end"] if i else None
            nxt = clips[k + 1]["start"] if k + 1 < len(clips) else None
            a = audio[int(sound_start(audio, first["start"], prev) * RATE): int(sound_end(audio, last["end"], nxt) * RATE)]
            name = os.path.splitext(first["clip"])[0] + "_whole.wav"
            write_wav(os.path.join(p["clips"], name), even_loudness(a))
            joined.append({"clip": name, "source": src, "start": first["start"], "end": last["end"],
                           "text": " ".join(c["text"].strip() for c in ch), "members": [c["clip"] for c in ch]})
        data["joined"] = joined
        progress(f"  {src}: {len(clips)} clips re-cut, {sum(j['source'] == src for j in joined)} long sentences joined")
    save(data, robot)
    return n


def plan_clips(segments):
    """Whisper's segments [(start, end, text, words)] -> clips [(start, end, text)]: short
    segments joined across small pauses, long ones split at word boundaries, 1.5 to 15 s each."""
    pieces = []
    for start, end, text, words in segments:
        if end - start <= MAX_S or not words:
            pieces.append((start, end, text.strip()))
            continue
        cur, cur_start = [], None
        for ws, we, w in words:                      # split a long one between words
            if cur_start is None:
                cur_start = ws
            if we - cur_start > MAX_S and cur:
                pieces.append((cur_start, cur[-1][1], "".join(x[2] for x in cur).strip()))
                cur, cur_start = [], ws
            cur.append((ws, we, w))
        if cur:
            pieces.append((cur_start, cur[-1][1], "".join(x[2] for x in cur).strip()))
    clips = []
    for s, e, t in pieces:
        if clips and s - clips[-1][1] <= JOIN_GAP_S and e - clips[-1][0] <= 10.0:
            ps, _, pt = clips[-1]
            clips[-1] = (ps, e, (pt + " " + t).strip())
        else:
            clips.append((s, e, t))
    return [(s, e, t) for s, e, t in clips if e - s >= MIN_S and t]


def _unit(v):
    import numpy as np
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    return v / (np.linalg.norm(v) + 1e-9)


def reference_voice(data, robot="case", most=20):
    """His voiceprint from clips G has already checked and kept, if there are enough to trust
    (a movie clip with two voices is then split by who he really is, not by who talks most)."""
    import numpy as np
    import tars_people
    ok = [c for c in data["clips"] if c.get("keep") and c.get("checked")][-most:]
    if len(ok) < 8:
        return None
    vecs = []
    for c in ok:
        try:
            vecs.append(_unit(tars_people.voice_embed(decode(os.path.join(paths(robot)["clips"], c["clip"]), 16000))))
        except Exception:  # noqa: BLE001 - an exported clip may have gone
            pass
    return _unit(np.median(np.stack(vecs), axis=0)) if len(vecs) >= 8 else None


def his_runs(segs, audio16, ref=None, cutoff=0.5, rate=16000):
    """Split a recording's sentences by voice: only the stretches that are him, so an
    interviewer's questions never end up inside his clips. Without a reference, "him" is
    whoever talks most. Returns ([run of segments, ...], seconds left out)."""
    import numpy as np
    import tars_people
    vecs = []
    for s, e, _t, _w in segs:
        a = audio16[int(s * rate): int(e * rate)]
        vecs.append(_unit(tars_people.voice_embed(a)) if len(a) >= 0.8 * rate else None)
    known = [(v, seg[1] - seg[0]) for v, seg in zip(vecs, segs) if v is not None]
    if ref is None:
        if len(known) < 3:
            return [list(segs)], 0.0
        keep = known
        for _ in range(3):                    # settle on the main voice, not a blend of two
            centre = _unit(sum(v * d for v, d in keep))
            ranked = sorted(known, key=lambda vd: -float(vd[0] @ centre))
            total, keep, got = sum(d for _v, d in known), [], 0.0
            for v, d in ranked:
                if got < 0.6 * total:
                    keep.append((v, d))
                    got += d
        ref = _unit(sum(v * d for v, d in keep))
    labels, last = [], True
    for v in vecs:
        if v is not None:
            last = float(v @ ref) >= cutoff
        labels.append(last)                   # too short to tell: same as the one before
    runs, cur, left_out = [], [], 0.0
    for seg, him in zip(segs, labels):
        if him:
            cur.append(seg)
        else:
            left_out += seg[1] - seg[0]
            if cur:
                runs.append(cur)
                cur = []
    if cur:
        runs.append(cur)
    return runs, left_out


def transcribe_segments(audio16):
    import tars_hearing
    segs, _ = tars_hearing.model().transcribe(audio16, vad_filter=True, beam_size=5, word_timestamps=True)
    out = []
    for s in segs:
        words = [(w.start, w.end, w.word) for w in (s.words or [])]
        out.append((s.start, s.end, s.text, words))
    return out


def prepare(robot="case", progress=print):
    """Cut and transcribe every recording in raw\\ that hasn't been done yet."""
    p = ensure(robot)
    data = load(robot)
    new = [f for f in sorted(os.listdir(p["raw"]))
           if f.lower().endswith(AUDIO) and f not in data["done"]]
    if not new:
        progress("No new recordings in the drop folder.")
        return 0
    made, ref = 0, False
    for i, name in enumerate(new, 1):
        progress(f"({i}/{len(new)}) Reading {name}...")
        try:
            audio = decode(os.path.join(p["raw"], name))
        except Exception as e:  # noqa: BLE001 - one bad file mustn't stop the rest
            progress(f"  couldn't read {name}: {e}")
            continue
        progress(f"  transcribing {len(audio) / RATE / 60:.1f} min...")
        audio16 = resample(audio, RATE, 16000)
        segs = transcribe_segments(audio16)
        runs = [segs]
        try:
            if ref is False:
                ref = reference_voice(data, robot)
            runs, left_out = his_runs(segs, audio16, ref)
            if left_out >= 1:
                progress(f"  left out {left_out / 60:.1f} min of someone else talking")
        except Exception as e:  # noqa: BLE001 - the voiceprint model is a nice-to-have
            progress(f"  (couldn't split by voice: {e})")
        stem = os.path.splitext(name)[0][:40].replace(" ", "_")
        planned = [c for run in runs for c in plan_clips(run)]
        used, n = {c["clip"] for c in data["clips"]}, 0
        for s, e, text in sorted(planned):
            nxt = min([x[0] for x in planned if x[0] > s] or [len(audio) / RATE])
            prv = max([x[1] for x in planned if x[1] < s] or [0.0])
            a = audio[int(sound_start(audio, s, prv) * RATE): int(sound_end(audio, e, nxt) * RATE)]
            n += 1
            while f"{stem}_{n:04d}.wav" in used:     # a redo never overwrites an exported clip
                n += 1
            clip = f"{stem}_{n:04d}.wav"
            write_wav(os.path.join(p["clips"], clip), even_loudness(a))
            data["clips"].append({"clip": clip, "source": name, "start": round(s, 2), "end": round(e, 2),
                                  "text": text, "keep": True, "checked": False})
            made += 1
        data["done"].append(name)
        save(data, robot)
    progress("Checking which clips sound like the same voice...")
    try:
        mark_other_voices(data, robot)
    except Exception as e:  # noqa: BLE001 - the voiceprint model is a nice-to-have
        progress(f"  (skipped: {e})")
    save(data, robot)
    progress(f"Done: {made} new clips. Listen and fix them on the voice page.")
    return made


def mark_other_voices(data, robot="case", cutoff=0.55):
    """Compare every clip's voiceprint with the typical one; a clip that sounds unlike the rest
    (the interviewer, say) is unticked and flagged for G to check."""
    import numpy as np
    import tars_people
    p = paths(robot)
    vecs = []
    for c in data["clips"]:
        a = decode(os.path.join(p["clips"], c["clip"]), 16000)
        v = tars_people.voice_embed(a)
        vecs.append(v / (np.linalg.norm(v) + 1e-9))
    if len(vecs) < 3:
        return
    centre = np.median(np.stack(vecs), axis=0)
    centre /= np.linalg.norm(centre) + 1e-9
    for c, v in zip(data["clips"], vecs):
        sim = float(v @ centre)
        c["likeness"] = round(sim, 2)
        if sim < cutoff and not c.get("checked"):
            c["keep"], c["other_voice"] = False, True


def redo(source, robot="case"):
    """Prepare one recording again (say, to split out a second voice): its clips that haven't
    been exported yet are removed, and it goes back to waiting in the drop folder."""
    p = paths(robot)
    data = load(robot)
    gone = [c for c in data["clips"] if c.get("source") == source and not c.get("done")]
    for c in gone:
        try:
            os.remove(os.path.join(p["clips"], c["clip"]))
        except OSError:
            pass
    data["clips"] = [c for c in data["clips"] if c not in gone]
    data["done"] = [n for n in data["done"] if n != source]
    save(data, robot)
    return len(gone)


VERDICTS = ("good", "not_him", "others")   # others: he's talking, but so is someone else


def update(clip, text=None, keep=None, robot="case", verdict=None):
    data = load(robot)
    for c in data["clips"]:
        if c["clip"] == clip:
            if text is not None:
                c["text"] = " ".join(str(text).split())
            if keep is not None:
                c["keep"] = bool(keep)
            if verdict is not None:
                if verdict not in VERDICTS:
                    raise KeyError(f"unknown choice {verdict}")
                c["verdict"] = verdict
                c["keep"] = verdict == "good"   # only good clips are trained on
            c["checked"] = True
            save(data, robot)
            return c
    raise KeyError(clip)


def export(robot="case"):
    """dataset\\wavs + metadata.csv (clip|text): every kept clip so far, ready for Piper's
    trainer. The dataset grows with each export; the clips reviewed this time are marked done,
    so the voice page only shows what's new."""
    import shutil
    p = paths(robot)
    data = load(robot)
    wavs = os.path.join(p["dataset"], "wavs")
    if os.path.isdir(wavs):
        shutil.rmtree(wavs)
    os.makedirs(wavs)
    lines, secs = [], 0.0
    only = set(data.get("train_sources") or [])      # train on these recordings only (one voice)
    pieces = set()
    by_src = {}
    for c in data["clips"]:
        if c.get("keep") and c.get("text"):
            by_src.setdefault(c["source"], []).append(c)
    for cs in by_src.values():
        pieces |= mid_sentence(sorted(cs, key=lambda c: c["start"]))
    for c in data["clips"]:
        if (c.get("keep") and c.get("text") and (not only or c["source"] in only)
                and c["clip"] not in pieces):
            shutil.copy2(os.path.join(p["clips"], c["clip"]), os.path.join(wavs, c["clip"]))
            lines.append(f"{os.path.splitext(c['clip'])[0]}|{c['text'].replace('|', ' ')}")
            secs += c["end"] - c["start"]
    for j in data.get("joined", []):                  # whole long sentences, rebuilt from their pieces
        if (not only or j["source"] in only) and os.path.isfile(os.path.join(p["clips"], j["clip"])):
            shutil.copy2(os.path.join(p["clips"], j["clip"]), os.path.join(wavs, j["clip"]))
            lines.append(f"{os.path.splitext(j['clip'])[0]}|{j['text'].replace('|', ' ')}")
            secs += j["end"] - j["start"]
    for c in data["clips"]:
        c["done"] = True                  # reviewed and exported (or left out): off the review list
    save(data, robot)
    with open(os.path.join(p["dataset"], "metadata.csv"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return {"clips": len(lines), "minutes": round(secs / 60, 1), "folder": p["dataset"]}


def summary(robot="case"):
    data = load(robot)
    new = [c for c in data["clips"] if not c.get("done")]
    kept = [c for c in new if c.get("keep")]
    exported = [c for c in data["clips"] if c.get("done") and c.get("keep") and c.get("text")]
    return {"clips": len(new), "kept": len(kept),
            "checked": sum(1 for c in new if c.get("checked")),
            "flagged": sum(1 for c in new if c.get("other_voice") and not c.get("checked")),
            "minutes": round(sum(c["end"] - c["start"] for c in kept) / 60, 1),
            "exported_clips": len(exported),
            "exported_minutes": round(sum(c["end"] - c["start"] for c in exported) / 60, 1),
            "folder": paths(robot)["raw"], "running": _job["running"] and _job["robot"] == robot,
            "busy_with": _job["robot"] if _job["running"] else None,
            "log": _job["log"][-12:] if _job["robot"] == robot else []}


_job = {"running": False, "log": [], "robot": None}


def robot_of(name):
    """"tars" or "case" (the voice page and tray say which); anything else is CASE."""
    return name if name in tars_robot.ROBOTS else "case"


def prepare_in_background(robot="case"):
    if _job["running"]:
        return False                       # one at a time: the speech model is shared
    _job["running"], _job["log"], _job["robot"] = True, [], robot

    def run():
        try:
            prepare(robot, progress=lambda m: _job["log"].append(m))
        except Exception as e:  # noqa: BLE001
            _job["log"].append(f"Stopped: {e!r}")
        finally:
            _job["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return True


if __name__ == "__main__":
    import sys
    prepare(sys.argv[1] if len(sys.argv) > 1 else "case")

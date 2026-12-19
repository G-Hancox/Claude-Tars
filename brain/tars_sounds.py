"""TARS's sound effects: a folder on the PC that G drops sounds into.

%USERPROFILE%\\.claude_tars\\sounds. A file's name is what it's called ("drumroll.wav" is
"the drumroll"). Add or delete files whenever; the folder is read fresh each time. When TARS
plays one, the PC sends just that file to his speaker, as a WAV (MP3s and the like are
converted here first).
"""

import io
import os
import re
import wave

FOLDER = os.environ.get("TARS_SOUNDS_DIR", os.path.join(
    os.environ.get("TARS_DATA_DIR", os.path.join(os.path.expanduser("~"), ".claude_tars")), "sounds"))
KINDS = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus")
MAX_SECONDS = 60          # sound effects, not albums


def _clean(name):
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def all_sounds():
    """{name: path}, names as G would say them ("sad trombone")."""
    try:
        files = sorted(os.listdir(FOLDER))
    except OSError:
        return {}
    out = {}
    for f in files:
        stem, ext = os.path.splitext(f)
        if ext.lower() in KINDS and not f.startswith("."):
            out[stem.replace("_", " ").replace("-", " ").strip()] = os.path.join(FOLDER, f)
    return out


def find(name):
    """The best match for what was asked, or None. "the drumroll", "drum roll" and "Drumroll"
    all find drumroll.wav; a part of the name works if only one sound has it."""
    want = _clean(re.sub(r"^(the|a|an|your|that|some)\s+", "", str(name).strip(), flags=re.I))
    want = re.sub(r"\s+(sound|sound effect|noise|clip)$", "", want)
    if not want:
        return None
    sounds = all_sounds()
    by_clean = {_clean(k): k for k in sounds}
    squash = lambda s: s.replace(" ", "")  # noqa: E731
    for c, k in by_clean.items():
        if c == want or squash(c) == squash(want):
            return k
    partial = [k for c, k in by_clean.items() if squash(want) in squash(c)]
    return partial[0] if len(partial) == 1 else None


def describe():
    names = list(all_sounds())
    if not names:
        return (f"No sounds yet. G can drop WAV or MP3 files into {FOLDER}; each file's name "
                "is what it's called.")
    return "Your sounds: " + ", ".join(names) + "."


def wav_of(name):
    """The sound as WAV bytes, ready for the speaker. Raises ValueError with a plain reason."""
    path = all_sounds().get(name)
    if not path:
        raise ValueError(f"no sound called '{name}'")
    if path.lower().endswith(".wav"):
        with open(path, "rb") as f:
            data = f.read()
        try:
            with wave.open(io.BytesIO(data)) as w:
                if w.getsampwidth() == 2 and w.getnframes() / w.getframerate() <= MAX_SECONDS:
                    return data                         # plain 16-bit WAV: send as is
        except (wave.Error, EOFError):
            pass                                        # odd WAV (float, ADPCM...): convert it
    return _convert(path)


def _convert(path):
    """Any audio file to a 16-bit mono WAV at 22.05 kHz, using PyAV (it comes with
    faster-whisper, so it's already installed for speech-to-text)."""
    try:
        import av
        import numpy as np
    except ImportError:
        raise ValueError("can't convert that kind of file here; save it as a WAV instead") from None
    rate = 22050
    try:
        with av.open(path) as container:
            stream = next(s for s in container.streams if s.type == "audio")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
            chunks = []
            for frame in container.decode(stream):
                for out in resampler.resample(frame) or []:
                    chunks.append(out.to_ndarray().reshape(-1))
                if sum(len(c) for c in chunks) > rate * MAX_SECONDS:
                    break
            for out in resampler.resample(None) or []:
                chunks.append(out.to_ndarray().reshape(-1))
    except Exception as e:  # noqa: BLE001 - any decoding trouble gets the same plain answer
        raise ValueError(f"couldn't read that sound file ({e})") from None
    pcm = np.concatenate(chunks).astype("<i2")[: rate * MAX_SECONDS] if chunks else np.zeros(0, "<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()

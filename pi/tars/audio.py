"""Voice out (text-to-speech or WAV through the speaker) and in (recordings from the mic).

Sound goes through the standard ALSA tools aplay and arecord. Two voices:
  espeak  robotic, installs with apt, text passed on stdin (never on a command line)
  piper   natural or character voices such as the TARS voice; runs in this process
          (pip install piper-tts) and can pick a speaker per emotion on multi-speaker models
"""
import io
import re
import json
import math
import os
import queue
import shutil
import struct
import subprocess
import threading
import wave

MIC_RATE = 16000
MAX_LISTEN_S = 30
MAX_QUEUE = 5
EMOTIONS = ("anger", "curiosity", "fear", "joy", "love", "neutral", "sadness", "surprise")


# Timed pauses TARS can put in a line: "[beat]" (or "[pause]") and "[long beat]".
BEAT_RE = re.compile(r"\s*\[\s*(long\s+)?(?:beat|pause)\s*\]\s*", re.IGNORECASE)
BEAT_S, LONG_BEAT_S = 0.6, 1.2
# Timing and emphasis marks in a spoken line: [beat], [long beat], and [loud] / [soft] for the
# phrase after them (until the next mark). None of them is ever said or shown.
# Thinking sounds: "hmm", "um", "uh" written in a line. Piper reads them as words ("H-M"), so
# with a set of real ones (cut from his own recordings: brain\tars_hesitations.py) they're
# played instead. Kinds: hmm, um, uh.
HES_RE = re.compile(r"(?<![\w'-])(h+m{2,}|h+m+|m{3,}|u+h*m+|e+r+m+|u+h+|e+r+|a+h+)(?![\w'-])[.,…!?]*",
                    re.IGNORECASE)
HES_DIR = "hesitations"
HES_NAME = re.compile(r"^(hmm|um|uh)_\d{1,3}\.wav$")


def hesitation_kind(word):
    w = word.lower().strip(".,…!? ")
    if re.fullmatch(r"h+m+|m+", w):
        return "hmm"
    if re.fullmatch(r"u+h*m+|e+r+m+", w):
        return "um"
    return "uh"


def load_hesitations(folder):
    """{"hmm": [wav bytes, ...], "um": [...], "uh": [...]} from a folder, {} if there are none."""
    out = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for n in names:
        if HES_NAME.match(n):
            try:
                with open(os.path.join(folder, n), "rb") as f:
                    out.setdefault(n.split("_")[0], []).append(f.read())
            except OSError:
                pass
    return out


def wav_at(wav_bytes, rate):
    """The same sound, mono 16-bit at `rate` (simple resampling; fine for short sounds)."""
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != rate and len(a):
        n = max(1, int(len(a) * rate / sr))
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.clip(a, -32768, 32767).astype("<i2").tobytes())
    return out.getvalue()


MARK_RE = re.compile(r"\s*\[\s*(long\s+beat|long\s+pause|beat|pause|loud|soft)\s*\]\s*", re.IGNORECASE)
DEFAULT_MOOD_LOUDNESS = {"neutral": 0, "love": -1, "sadness": -3, "curiosity": 1, "joy": 2,
                         "surprise": 3, "fear": 3, "anger": 4}


def apply_gain(wav_bytes, db):
    """The same sound, db louder (or quieter), never past full scale."""
    if not db:
        return wav_bytes
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        params = w.getparams()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    a = np.clip(a * (10 ** (db / 20.0)), -32768, 32767).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams(params)
        w.writeframes(a.tobytes())
    return out.getvalue()


def without_beats(text):
    text = MARK_RE.sub(" ", str(text))
    """The line as written down (transcript, screen): pauses taken out."""
    return " ".join(BEAT_RE.sub(" ", str(text)).split())


class Busy(Exception):
    pass


def run_pipeline(first, second, data, timeout=90):
    """Feed `data` to `first`, pipe its output into `second`, wait for both."""
    p1 = subprocess.Popen(first, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    p2 = subprocess.Popen(second, stdin=p1.stdout, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
    p1.stdout.close()
    try:
        try:
            p1.stdin.write(data)
            p1.stdin.close()
        except BrokenPipeError:
            pass
        p2.wait(timeout=timeout)
        p1.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p1.kill()
        p2.kill()
        raise
    return p1.returncode == 0 and p2.returncode == 0


class PiperVoiceEngine:
    """A Piper voice loaded once and kept in memory. Works with old and new piper-tts."""

    def __init__(self, model_path, default_speaker="neutral", length_scale=1.0, steadiness=0.0,
                 emotions=True, sentence_pause=0.0, respell=None, drive=0.0, split_commas=False,
                 emotion_ids=None, reverb=0.0, reverb_room=0.35, hesitations=None):
        model_path = os.path.expanduser(model_path)
        if not os.path.isfile(model_path):
            raise RuntimeError(f"Piper voice not found at {model_path} "
                               "(for the TARS voice: python3 -m tars.voice download)")
        if not os.path.isfile(model_path + ".json"):
            raise RuntimeError(f"Piper voice is missing its settings file {model_path}.json")
        with open(model_path + ".json", encoding="utf-8") as f:   # a trained voice's has IPA in it
            meta = json.load(f)
        self.speakers = dict(meta.get("speaker_id_map") or {})
        # Mood -> speaker number. TARS-AI's own table is used by default; it numbers them
        # differently from the labels inside the voice file, and that's the sound people know.
        self.emotion_ids = {str(k): int(v) for k, v in (emotion_ids or {}).items()}
        self.sample_rate = int(meta.get("audio", {}).get("sample_rate", 22050))
        self.default_speaker = self.speaker_id(default_speaker)
        self.length_scale = float(length_scale)  # above 1 = slower, the same for every emotion
        # Piper adds randomness to tone (noise_scale, default 0.667) and timing (noise_w, 0.8).
        # steadiness 0 = Piper's defaults; 1 = almost none, so every line sounds alike.
        st = max(0.0, min(1.0, float(steadiness)))
        self.noise_scale = round(0.667 * (1 - 0.85 * st), 3)
        self.noise_w = round(0.8 * (1 - 0.85 * st), 3)
        self.emotions = emotions
        # The TARS-AI speaker sound: each piece cut to 16 kHz, turned up to full, then pushed
        # `drive` times past full and clipped (1.5 in the original build). 0 = clean.
        self.drive = max(0.0, min(4.0, float(drive or 0)))
        self.split_commas = bool(split_commas)   # also break at commas, as TARS-AI does
        self.reverb = max(0.0, min(1.0, float(reverb or 0)))      # 0 = dry, 0.15 = a little
        self.reverb_room = max(0.05, min(2.0, float(reverb_room or 0.35)))   # tail, seconds
        # Words the voice says wrong, and a spelling it says right ({"hmm": "hmmm"}).
        self.respell = {str(k).lower(): str(v) for k, v in (respell or {}).items() if str(k).strip()}
        self.sentence_pause = max(0.0, min(2.0, float(sentence_pause)))  # seconds of quiet between sentences
        # real thinking sounds ({"hmm": [wav, ...]}), or a folder of them; {} = say the words
        self.hesitations = load_hesitations(hesitations) if isinstance(hesitations, str) else dict(hesitations or {})
        self._hes_turn = {}
        try:
            from piper import PiperVoice
        except ImportError:
            try:
                from piper.voice import PiperVoice
            except ImportError:
                raise RuntimeError("piper-tts is not installed (pip install piper-tts)") from None
        self._voice = PiperVoice.load(model_path)

    def speaker_id(self, name):
        """Emotion name or number -> speaker id, or None for single-speaker voices."""
        if not self.speakers or name is None:
            return None
        if isinstance(name, int) or str(name).isdigit():
            return int(name)
        if str(name) in self.emotion_ids:
            return self.emotion_ids[str(name)]
        return self.speakers.get(str(name), self.speakers.get("neutral"))

    CACHE_MAX_CHARS = 60      # short lines (fillers like "Stand by.") are kept, so they play at once
    CACHE_SIZE = 64

    def respelled(self, text):
        if not self.respell:
            return text
        import re
        pat = r"(?<![\w'-])(" + "|".join(re.escape(k) for k in sorted(self.respell, key=len, reverse=True)) + r")(?![\w'-])"

        def swap(m):
            new = self.respell[m.group(1).lower()]
            return new[:1].upper() + new[1:] if m.group(1)[:1].isupper() else new
        return re.sub(pat, swap, text, flags=re.IGNORECASE)

    def _length(self):
        """Piper's length scale for what's being made right now (a line can carry its own
        speed; otherwise his overall speed)."""
        tl = self.__dict__.setdefault("_tl", threading.local())
        return getattr(tl, "length", None) or self.length_scale

    def wav(self, text, emotion=None, speed=None, sounds=True):
        """Speak text. Short lines are remembered, so repeats play straight away. speed (50-200 %)
        makes just this line at that speed; without it, his overall speed is used."""
        tl = self.__dict__.setdefault("_tl", threading.local())
        if not speed and getattr(tl, "length", None) is None:
            # no speed for this line or its type: the mood's own speed, if it has one
            speed = (self.__dict__.get("mood_speeds") or {}).get(emotion or "neutral")
        if speed:
            outer = getattr(tl, "length", None)
            tl.length = 100.0 / max(50, min(200, float(speed)))
            if getattr(self, "speed_on_pace", False):
                # the trained voice: a mood's (or a line's) speed is on top of the pace tuned
                # for it, so 100 % means "his tuned pace", not the raw speed of the recordings
                tl.length *= self.length_scale
            try:
                return self.wav(text, emotion, sounds=sounds)
            finally:
                tl.length = outer
        if MARK_RE.search(text):
            return self._with_beats(text, emotion)
        if sounds and getattr(self, "hesitations", None) and HES_RE.search(text):
            return self._with_sounds(text, emotion)
        text = self.respelled(text)
        key = (text, emotion or "neutral", round(self._length(), 3))
        cache = self.__dict__.setdefault("_cache", {})
        if key in cache:
            cache[key] = cache.pop(key)          # most recently used goes to the end
            return cache[key]
        audio = self._wav_uncached(text, emotion)
        if getattr(self, "bass", 0) or getattr(self, "tin", 0):
            audio = tone(audio, self.bass, self.tin)
        if self.reverb:
            audio = add_reverb(audio, self.reverb, self.reverb_room)
        if len(text) <= self.CACHE_MAX_CHARS:
            cache[key] = audio
            while len(cache) > self.CACHE_SIZE:
                cache.pop(next(iter(cache)))
        return audio

    def hesitation(self, kind):
        """One of his real thinking sounds of that kind (the next one each time), sounding the
        way his voice does through the speaker: same grit and room. None if there's none."""
        # an "um" can borrow an "uh" (or the other way); a "hmm" only ever uses a real hmm,
        # since an "uh" in place of a thoughtful "hmm" sounds wrong: without one, it's said
        clips = self.hesitations.get(kind) or (self.hesitations.get({"um": "uh", "uh": "um"}.get(kind, ""))
                                               if kind != "hmm" else None)
        if not clips:
            return None
        i = self._hes_turn.get(kind, 0)
        self._hes_turn[kind] = i + 1
        audio = wav_at(clips[i % len(clips)], self.sample_rate)
        if getattr(self, "bass", 0) or getattr(self, "tin", 0):
            audio = tone(audio, self.bass, self.tin)
        if self.drive:
            audio = self._driven(audio)
        if self.reverb:
            audio = add_reverb(audio, self.reverb, self.reverb_room)
        return audio

    def _with_sounds(self, text, emotion=None):
        """A line with "hmm"/"um" in it: the words made as usual, the sounds played from his
        real ones, joined with a breath of quiet."""
        pieces, pos = [], 0
        for m in HES_RE.finditer(text):
            pieces.append(("text", text[pos:m.start()]))
            pieces.append(("sound", hesitation_kind(m.group(1))))
            pos = m.end()
        pieces.append(("text", text[pos:]))
        parts = []
        for kind, what in pieces:
            if kind == "text":
                words = what.strip(" ,;")
                if re.search(r"\w", words):
                    parts.append(self.wav(words[:1].upper() + words[1:], emotion))
            else:
                clip = self.hesitation(what)
                # no real one of this kind: say the word, as before (sounds=False, or "hmm"
                # would come straight back here)
                parts.append(clip if clip is not None else self.wav(self.respelled(what), emotion, sounds=False))
        if not parts:
            return self.wav("Hmm.", emotion)
        with wave.open(io.BytesIO(parts[0])) as w:
            rate = w.getframerate()
        frames = []
        for i, part in enumerate(parts):
            with wave.open(io.BytesIO(wav_at(part, rate))) as w:
                if frames:
                    frames.append(b"\0\0" * int(rate * 0.12))
                frames.append(w.readframes(w.getnframes()))
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(frames))
        return out.getvalue()

    def level(self, emotion=None):
        """How loud a line in this mood plays, in dB below full scale: his everyday level
        (base_db, set below full to leave room) plus the mood's own offset. Never above 0."""
        moods = {**DEFAULT_MOOD_LOUDNESS, **(self.__dict__.get("mood_loudness") or {})}
        base = float(self.__dict__.get("base_db", 0.0) or 0.0)
        return min(0.0, base + float(moods.get(emotion or "neutral", 0)))

    def _with_beats(self, text, emotion=None):
        """A line with marks: each piece made on its own, joined by the [beat]s' silence, and
        made louder or softer after a [loud] or [soft] (kept below full scale)."""
        loud = float(self.__dict__.get("loud_db", 4.0))
        soft = float(self.__dict__.get("soft_db", -6.0))
        room = -self.level(emotion)                     # how far this mood is below full
        pieces, gaps, gains, pos, gain = [], [], [], 0, 0.0
        for m in MARK_RE.finditer(text):
            pieces.append(text[pos:m.start()])
            gains.append(gain)
            word = m.group(1).lower()
            if word in ("loud", "soft"):
                gaps.append(0.0)
                gain = min(loud, room) if word == "loud" else soft
            else:
                gaps.append(LONG_BEAT_S if word.startswith("long") else BEAT_S)
                gain = 0.0                              # a beat ends any emphasis
            pos = m.end()
        pieces.append(text[pos:])
        gains.append(gain)
        frames, params, pending = [], None, 0.0
        for piece, gap, g in zip(pieces, gaps + [0.0], gains):
            if piece.strip():
                with wave.open(io.BytesIO(apply_gain(self.wav(piece.strip(), emotion), g))) as w:
                    if params and (w.getframerate(), w.getnchannels()) != (params.framerate, params.nchannels):
                        continue                     # can't happen with one voice; never mix rates
                    params = params or w.getparams()
                    if frames and pending:
                        frames.append(b"\0\0" * params.nchannels * int(params.framerate * pending))
                    frames.append(w.readframes(w.getnframes()))
                pending = 0.0
            pending += gap
        if not frames:
            return self.wav(without_beats(text) or "Hmm.", emotion)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams(params)
            w.writeframes(b"".join(frames))
        return buf.getvalue()

    def _wav_uncached(self, text, emotion=None):
        """With sentence_pause, each sentence is made separately and joined with a gap, the
        way TARS leaves room between lines."""
        pause = self.sentence_pause
        if emotion and emotion != "neutral":
            pause = min(pause, 0.5)   # livelier replies: he talks a little quicker
        import re
        parts = [text]
        if pause or self.split_commas:
            split = r"(?<=[.!?])\s+" + (r"|(?<=,)\s+" if self.split_commas else "")
            parts = [p.strip() for p in re.split(split, text.strip()) if p and p.strip()] or [text]
        if len(parts) == 1:
            return self._wav_one(text, emotion)
        frames, params = [], None
        for i, part in enumerate(parts):
            with wave.open(io.BytesIO(self._wav_one(part, emotion))) as w:
                params = w.getparams()
                if frames and pause and parts[i - 1][-1:] in ".!?":   # a gap after sentences only
                    frames.append(b"\0\0" * int(params.framerate * pause))
                frames.append(w.readframes(w.getnframes()))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams(params)
            w.writeframes(b"".join(frames))
        return buf.getvalue()

    def _wav_one(self, text, emotion=None):
        sid = self.speaker_id(emotion) if (emotion and self.emotions) else self.default_speaker
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.sample_rate)
            if hasattr(self._voice, "synthesize_wav"):  # piper-tts 1.3 and later
                try:
                    from piper import SynthesisConfig
                    cfg = SynthesisConfig(speaker_id=sid, length_scale=self._length(),
                                          noise_scale=self.noise_scale, noise_w_scale=self.noise_w)
                    self._voice.synthesize_wav(text, w, syn_config=cfg)
                except ImportError:
                    if sid is not None:
                        self._voice.config.speaker_id = sid
                    self._voice.config.length_scale = self._length()
                    self._voice.config.noise_scale = self.noise_scale
                    self._voice.config.noise_w = self.noise_w
                    self._voice.synthesize_wav(text, w)
            else:  # piper-tts 1.2
                self._voice.synthesize(text, w, speaker_id=sid, length_scale=self._length(),
                                       noise_scale=self.noise_scale, noise_w=self.noise_w)
        return self._driven(buf.getvalue()) if self.drive else buf.getvalue()

    def _driven(self, audio):
        """The speaker grit: TARS-AI's hard clip at 16 kHz, or (the trained voice) the warm
        kind at the voice's own rate, which keeps the ends of words."""
        if getattr(self, "drive_style", "hard") == "soft":
            return speaker_sound(audio, self.drive, rate=None, soft=True)
        return speaker_sound(audio, self.drive)


def tone(wav_bytes, bass=0.0, tin=0.0):
    """Fuller, less tinny: `bass` dB more below ~180 Hz (a smooth shelf), and `tin` dB less of
    the boxy, phone-like band around 1-3 kHz. Done in one pass in the frequency domain, so it
    adds no delay and cuts nothing off. 0 and 0 = untouched."""
    import numpy as np
    if not bass and not tin:
        return wav_bytes
    with wave.open(io.BytesIO(wav_bytes)) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if not len(a):
        return wav_bytes
    pad = int(sr * 0.05)
    x = np.concatenate([np.zeros(pad, np.float32), a, np.zeros(pad, np.float32)])
    size = 1 << int(np.ceil(np.log2(len(x))))
    f = np.fft.rfftfreq(size, 1 / sr)
    gain_db = bass / (1 + (f / 180.0) ** 2)                          # shelf: full below 180 Hz
    gain_db -= tin * np.exp(-0.5 * (np.log2(np.maximum(f, 1) / 1700.0) / 0.6) ** 2)   # bump at 1.7 kHz
    gain_db[f < 50] = np.minimum(gain_db[f < 50], 0)                 # no rumble boost
    y = np.fft.irfft(np.fft.rfft(x, size) * 10 ** (gain_db / 20), size)[pad:pad + len(a)]
    rms_in, rms_out = np.sqrt(np.mean(a ** 2)), np.sqrt(np.mean(y ** 2))
    if rms_out > 0:
        y *= rms_in / rms_out                                        # same loudness as before
    peak = float(np.max(np.abs(y)))
    if peak > 0.98:
        y *= 0.98 / peak
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32767).astype("<i2").tobytes())
    return out.getvalue()


def wav_seconds(wav_bytes):
    """How long a WAV plays, in seconds (0 if it can't be read)."""
    try:
        with wave.open(io.BytesIO(wav_bytes)) as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:  # noqa: BLE001
        return 0.0


def add_reverb(wav_bytes, amount=0.15, room=0.35):
    """A little room around the voice: a few early echoes and a short fading tail, as if he's
    talking inside his own metal body. amount 0-1 is how much of it you hear; room is how long
    the tail rings, in seconds. The tail is added on the end, so nothing gets cut off."""
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if not len(a) or amount <= 0:
        return wav_bytes
    n = int(sr * room)
    rng = np.random.default_rng(7)                         # the same room every time
    t = np.arange(n) / sr
    ir = rng.standard_normal(n).astype(np.float32) * np.exp(-6.9 * t / room)   # -60 dB at `room`
    for ms, gain in ((11, 0.5), (17, 0.4), (29, 0.3), (41, 0.22)):         # early reflections
        if int(sr * ms / 1000) < n:
            ir[int(sr * ms / 1000)] += gain * 8
    ir[: int(sr * 0.004)] = 0                               # no direct sound: that's the dry voice
    size = 1 << int(np.ceil(np.log2(len(a) + n)))
    wet = np.fft.irfft(np.fft.rfft(a, size) * np.fft.rfft(ir, size), size)[: len(a) + n]
    dry = np.concatenate([a, np.zeros(n, np.float32)])
    wet *= (np.sqrt(np.mean(a ** 2)) / (np.sqrt(np.mean(wet[: len(a)] ** 2)) + 1e-9))
    out = dry + amount * wet
    peak = float(np.max(np.abs(out)))
    if peak > 0.98:
        out *= 0.98 / peak
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((out * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def speaker_sound(wav_bytes, drive=1.5, rate=16000, soft=False):
    """The TARS-AI playback sound: down to 16 kHz, peak to full, then `drive` x louder and
    clipped, which gives the gritty little-speaker edge."""
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if len(a) and rate and sr != rate:
        n = int(len(a) * rate / sr)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
        sr = rate
    peak = float(np.max(np.abs(a))) if len(a) else 0.0
    if peak > 0 and soft:
        # Warm overdrive: a smooth curve instead of a flat cut. Loud vowels thicken and grit
        # up, but the quiet ends of words (the "t" in "that", a trailing "s") come through
        # instead of being chopped off with the peaks.
        a = np.tanh(a / peak * drive) / np.tanh(max(drive, 1e-3)) * 0.97
    elif peak > 0:
        a = np.clip(a / peak * drive, -1.0, 1.0)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((a * 32767).astype("<i2").tobytes())
    return out.getvalue()


TUNE_FILE = "trained-voice.json"     # settings tuned by ear on the PC, sent with the voice
TUNE_LIMITS = {"pace": (0.5, 2.0), "steadiness": (0.0, 1.0), "pause": (0.0, 2.0),
               "drive": (0.0, 4.0), "reverb": (0.0, 1.0), "bass": (0.0, 12.0), "tin": (0.0, 9.0)}


def clean_tune(values):
    """Only known settings, inside their limits ({"drive": 9} -> {"drive": 4.0})."""
    out = {}
    for k, x in (values or {}).items():
        if k in ("split_commas", "hard_clip"):
            out[k] = bool(x)
        elif k in TUNE_LIMITS:
            try:
                lo, hi = TUNE_LIMITS[k]
                out[k] = max(lo, min(hi, float(x)))
            except (TypeError, ValueError):
                pass
    return out


def tuned(model):
    """The tuned settings saved beside a trained voice, {} if none."""
    try:
        with open(os.path.join(os.path.dirname(os.path.expanduser(model)), TUNE_FILE), encoding="utf-8") as f:
            return clean_tune(json.load(f))
    except (OSError, ValueError, AttributeError):
        return {}


def trained_engine(model, cfg, **change):
    """The trained voice with its own settings (cfg.voice_trained_*, then anything tuned by
    ear in trained-voice.json beside it), on the body and on the PC alike. `change` overrides
    any of them by its short name (pace, steadiness, pause, split_commas, drive, reverb,
    bass, tin)."""
    v = {k: getattr(cfg, "voice_trained_" + k) for k in
         ("pace", "steadiness", "pause", "split_commas", "drive")}
    v["reverb"] = cfg.voice_reverb
    v.update(tuned(model))
    v.update({k: x for k, x in clean_tune(change).items() if x is not None})
    eng = PiperVoiceEngine(model, None, v["pace"], v["steadiness"], False, v["pause"],
                           cfg.voice_respell, v["drive"], v["split_commas"], None,
                           v["reverb"], cfg.voice_reverb_room,
                           hesitations=os.path.join(os.path.dirname(os.path.expanduser(model)), HES_DIR))
    eng.bass, eng.tin = v.get("bass", 0.0), v.get("tin", 0.0)
    eng.drive_style = "hard" if v.get("hard_clip") else "soft"
    eng.speed_on_pace = True
    return eng


TRAINED_VOICE = "TARS-trained.onnx"     # a voice trained on the PC (voice training), sent over
VOICE_CHOICE = "voice-choice.json"      # {"voice": "trained" | "community"}, beside the voices


def voice_dir(cfg):
    return os.path.dirname(os.path.expanduser(cfg.piper_model))


def chosen_voice(cfg):
    """("trained", path) when G picked the trained voice and it's here, else ("community", path)."""
    trained = os.path.join(voice_dir(cfg), TRAINED_VOICE)
    try:
        with open(os.path.join(voice_dir(cfg), VOICE_CHOICE), encoding="utf-8") as f:
            pick = json.load(f).get("voice")
    except (OSError, ValueError):
        pick = None
    if pick == "trained" and os.path.isfile(trained) and os.path.isfile(trained + ".json"):
        return "trained", trained
    return "community", os.path.expanduser(cfg.piper_model)


class Speaker:
    def __init__(self, cfg):
        self._cfg = cfg
        need = ["aplay"] + (["espeak-ng"] if cfg.tts_engine == "espeak" else [])
        missing = [n for n in need if not shutil.which(n)]
        if missing:
            raise RuntimeError(f"not installed: {', '.join(missing)}")
        self.voice_kind, model = chosen_voice(cfg)
        if cfg.tts_engine != "piper":
            self._piper = None
        elif self.voice_kind == "trained":      # one speaker, its own settings
            self._piper = trained_engine(model, cfg)
        else:
            self._piper = PiperVoiceEngine(model, cfg.piper_speaker, cfg.voice_pace,
                                           cfg.voice_steadiness, cfg.voice_emotions,
                                           cfg.voice_sentence_pause, cfg.voice_respell,
                                           cfg.voice_drive, cfg.voice_split_commas,
                                           cfg.voice_emotion_ids, cfg.voice_reverb,
                                           cfg.voice_reverb_room)
        self._start()

    def _start(self):
        self._queue = queue.Queue(maxsize=MAX_QUEUE)
        self._speaking = False
        self.now_saying = None
        self.last_said = None   # (count, text): lets the screen catch even very short speech
        self.speech_timing = None   # (started, seconds) of the line playing now
        self._said_count = 0
        self._last_error = None
        self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # ---- public ---------------------------------------------------------

    def say(self, text, emotion=None, speed=None):
        text = " ".join(str(text).split())[: self._cfg.say_max_chars]
        if not text:
            raise ValueError("nothing to say")
        if emotion is not None and emotion not in EMOTIONS:
            raise ValueError(f"emotion must be one of: {', '.join(EMOTIONS)}")
        if speed is not None and (isinstance(speed, bool) or not isinstance(speed, (int, float))
                                  or not 50 <= speed <= 200):
            raise ValueError("speed must be 50-200")
        self._put(("say", (text, emotion, speed)))
        return text

    def acknowledge(self, text, mood=None, speed=None):
        """A quick spoken "I'm listening" after the wake word. Made once and kept, so it plays
        at once, and it isn't written to the transcript. False if there's no voice to say it."""
        if not self._piper or not text:
            return False
        mood = mood if mood and mood != "neutral" else None
        level = getattr(self._piper, "level", None)
        self.play_wav(apply_gain(self._piper.wav(text, mood, speed), level(mood) if level else 0))
        return True

    def play_wav(self, wav_bytes):
        if wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
            raise ValueError("not a WAV file")
        self._put(("wav", wav_bytes))

    def _put(self, item):
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            raise Busy("still talking; too much queued") from None

    def status(self):
        return {"speaking": self._speaking or not self._queue.empty(), "error": self._last_error,
                "voice": "piper" if self._piper else self._cfg.tts_engine,
                "voice_kind": getattr(self, "voice_kind", "community")}

    def close(self):
        self._closed = True
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass  # worker is a daemon thread; it ends with the program

    # ---- worker ---------------------------------------------------------

    def _run(self):
        while not self._closed:
            item = self._queue.get()
            if item is None:
                break
            self._speaking = True
            try:
                kind, payload = item
                if kind == "say":
                    self.now_saying = without_beats(payload[0])
                    self._said_count += 1
                    self.last_said = (self._said_count, self.now_saying)
                    ok = self._speak(*payload)
                else:
                    ok = self._play(payload)
                self._last_error = None if ok else "playback command failed"
            except Exception as e:  # noqa: BLE001 - audio trouble must never take TARS down
                self._last_error = repr(e)
            finally:
                self._speaking = False
                self.now_saying = None
                self.speech_timing = None

    def _aplay(self, *extra):
        return ["aplay", "-q", "-D", self._cfg.audio_out_device, *extra, "-"]

    def _speak(self, text, emotion=None, speed=None):
        if self._piper:
            audio = self._piper.wav(text, emotion, speed)
            level = getattr(self._piper, "level", None)
            audio = apply_gain(audio, level(emotion) if level else 0)
            self.speech_timing = (time.monotonic(), wav_seconds(audio))   # for the screen's typing
            return self._play(audio)
        self.speech_timing = (time.monotonic(), len(without_beats(text)) / 14.0)   # espeak: about 14 chars/s
        return run_pipeline(["espeak-ng", "--stdin", "--stdout"], self._aplay(),
                            without_beats(text).encode())

    def _play(self, wav_bytes):
        r = subprocess.run(self._aplay(), input=wav_bytes, timeout=120,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return r.returncode == 0


class Mic:
    def __init__(self, cfg):
        if not shutil.which("arecord"):
            raise RuntimeError("not installed: arecord")
        self._cfg = cfg
        self._lock = threading.Lock()
        self.before_record = None   # set by the wake word listener, which shares the mic
        self.after_record = None

    @property
    def listening(self):
        return self._lock.locked()

    def record(self, seconds):
        """Record for a whole number of seconds (1-30) and return a 16 kHz mono WAV."""
        seconds = max(1, min(MAX_LISTEN_S, int(seconds)))
        if not self._lock.acquire(blocking=False):
            raise Busy("already listening")
        try:
            if self.before_record:
                self.before_record()
            return self._record(seconds)
        finally:
            if self.after_record:
                self.after_record()
            self._lock.release()

    def _record(self, seconds):
        r = subprocess.run(
            ["arecord", "-q", "-D", self._cfg.audio_in_device, "-f", "S16_LE",
             "-r", str(MIC_RATE), "-c", "1", "-d", str(seconds), "-t", "wav"],
            capture_output=True, timeout=seconds + 10)
        if r.returncode != 0 or len(r.stdout) < 44:
            raise RuntimeError(f"arecord failed: {r.stderr.decode(errors='replace').strip()[:200]}")
        return r.stdout


# ---- stand-ins for running without hardware --------------------------------


class MockSpeaker(Speaker):
    """Pretend speaker. talk_s: seconds per word to 'talk' for (0 = instant, for tests)."""

    def __init__(self, cfg, talk_s=0.0):
        self._cfg = cfg
        self._piper = None
        self.said = []
        self.emotions = []
        self._talk_s = talk_s
        self._start()

    def _speak(self, text, emotion=None, speed=None):
        self.said.append(text)
        self.emotions.append(emotion)
        if self._talk_s:
            import time
            time.sleep(min(15.0, self._talk_s * len(text.split())))
        return True

    def _play(self, wav_bytes):
        self.said.append(f"<wav {len(wav_bytes)} bytes>")
        return True


class MockMic(Mic):
    """Returns a quiet beep instead of a real recording."""

    def __init__(self, cfg=None, seconds_scale=1.0):
        self._cfg = cfg
        self._lock = threading.Lock()
        self.before_record = self.after_record = None
        self._scale = seconds_scale

    def _record(self, seconds):
        n = int(MIC_RATE * seconds * self._scale)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(MIC_RATE)
            w.writeframes(b"".join(
                struct.pack("<h", int(3000 * math.sin(2 * math.pi * 440 * i / MIC_RATE))
                            if (i // (MIC_RATE // 2)) % 2 == 0 else 0)
                for i in range(n)))
        return buf.getvalue()

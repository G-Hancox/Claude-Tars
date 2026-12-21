"""Speaker volume and mic level, 0-100 %, on the USB sound card.

Set by voice ("Hey TARS, set your volume to 50 percent"), the chat window or POST /levels.
The values are saved in levels_file and put back every time TARS starts, so a reboot or a
re-plugged card doesn't quietly undo them.
"""

import json
import os
import re
import subprocess

# Mixer control names USB cards use, best first.
SPEAKER_NAMES = ("Speaker", "PCM", "Master", "Headphone", "Playback")
MIC_NAMES = ("Mic", "Capture", "Mic Capture", "Microphone")


def _run(args, runner=None):
    run = runner or (lambda a: subprocess.run(a, capture_output=True, text=True, timeout=5))
    r = run(args)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


class Levels:
    def __init__(self, cfg, runner=None):
        self.cfg = cfg
        self.runner = runner
        path = getattr(cfg, "levels_file", "") or ""
        self._file = os.path.expanduser(path) if path else None
        self.on_speed = None     # set by the program: puts a new speaking speed into the voice
        pace = float(getattr(cfg, "voice_pace", 1.0) or 1.0)
        self._speed = int(round(100 / pace))     # 100 = the voice's own speed

    # -- the card ------------------------------------------------------------------------

    def card(self):
        """The USB card's ALSA name ("Device"), or None if there isn't one."""
        dev = getattr(self.cfg, "audio_out_device", "") or ""
        m = re.search(r"CARD=([^,]+)", dev)
        return m.group(1) if m else None

    def _controls(self, card):
        code, out = _run(["amixer", "-c", card, "scontrols"], self.runner)
        if code:
            raise RuntimeError(out.strip() or "amixer failed")
        return re.findall(r"Simple mixer control '([^']+)'", out)

    def _control(self, card, kind):
        names = self._controls(card)
        wanted = SPEAKER_NAMES if kind == "volume" else MIC_NAMES
        for w in wanted:
            for n in names:
                if n.lower() == w.lower():
                    return n
        for n in names:                  # e.g. "Mic Capture Volume"-style names
            if any(w.lower() in n.lower() for w in wanted):
                return n
        return None

    # -- reading and setting ---------------------------------------------------------------

    def get(self):
        """{"volume": 0-100 or None, "mic": 0-100 or None, "card": name or None}"""
        card = self.card()
        out = {"volume": None, "mic": None, "card": card, "speed": self._speed}
        if not card:
            return out
        for kind in ("volume", "mic"):
            try:
                ctl = self._control(card, kind)
                if ctl:
                    code, text = _run(["amixer", "-c", card, "sget", ctl], self.runner)
                    pcts = [int(p) for p in re.findall(r"\[(\d{1,3})%\]", text)]
                    if not code and pcts:
                        out[kind] = round(sum(pcts) / len(pcts))
            except (RuntimeError, OSError, subprocess.SubprocessError):
                pass
        return out

    def set(self, volume=None, mic=None, speed=None, save=True):
        """Set any of them: volume and mic 0-100 %, speed 50-200 % (100 = the voice's own
        speed). Returns get() afterwards. Raises ValueError for a bad value and RuntimeError
        when there's no card or it has no such control."""
        changes = {k: v for k, v in (("volume", volume), ("mic", mic)) if v is not None}
        for k, v in changes.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
                raise ValueError(f"{k} must be 0-100")
        if speed is not None:
            if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 50 <= speed <= 200:
                raise ValueError("speed must be 50-200")
            self._speed = int(round(speed))
            if self.on_speed:
                self.on_speed(self._speed)
            if save:
                self._save({"speed": self._speed})
            if not changes:
                return self.get()
        card = self.card()
        if not card:
            raise RuntimeError("no USB sound card fitted")
        for kind, value in changes.items():
            ctl = self._control(card, kind)
            if not ctl:
                raise RuntimeError(f"the sound card has no {'speaker' if kind == 'volume' else 'mic'} level control")
            args = ["amixer", "-c", card, "sset", ctl, f"{int(round(value))}%"]
            if kind == "mic":
                args.append("cap")       # make sure it's switched on for recording, too
            else:
                args.append("unmute")
            code, text = _run(args, self.runner)
            if code:
                raise RuntimeError(text.strip() or "amixer failed")
        if save and changes:
            self._save(changes)
        return self.get()

    # -- remembering -----------------------------------------------------------------------

    def saved(self):
        if not self._file:
            return {}
        try:
            with open(self._file) as f:
                data = json.load(f)
            return {k: data[k] for k in ("volume", "mic", "speed") if isinstance(data.get(k), (int, float))}
        except (OSError, ValueError):
            return {}

    def _save(self, changes):
        if not self._file:
            return
        data = self.saved()
        data.update({k: int(round(v)) for k, v in changes.items()})
        tmp = self._file + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self._file)
        except OSError:
            pass

    def restore(self):
        """Put the saved levels back (at start, or when a card is plugged in). Never raises."""
        s = self.saved()
        if not s:
            return None
        if "speed" in s:
            try:
                self.set(speed=s.pop("speed"), save=False)
            except ValueError:
                pass
        if not s:
            return self.get()
        try:
            return self.set(save=False, **s)
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
            return None


MOODS = ("neutral", "joy", "curiosity", "surprise", "fear", "sadness", "anger", "love")


class WakeVoice:
    """Which mood voice his "Yes?" / "You called?" after the wake word uses. Set by TARS (or G)
    through the PC; saved here so it survives restarts."""

    def __init__(self, cfg):
        self.default = getattr(cfg, "wake_reply_mood", "joy") or "neutral"
        path = getattr(cfg, "wake_voice_file", "") or ""
        self._file = os.path.expanduser(path) if path else None
        self.on_change = None

    def _data(self):
        if self._file:
            try:
                with open(self._file) as f:
                    d = json.load(f)
                return d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                pass
        return dict(getattr(self, "_mem", {}))

    def _write(self, d):
        if self._file:
            tmp = self._file + ".tmp"
            with open(tmp, "w") as f:
                json.dump(d, f)
            os.replace(tmp, self._file)
        else:
            self._mem = dict(d)

    def speed(self):
        """Its own speed (50-200 %), or None to use his overall speed."""
        s = self._data().get("speed")
        return s if isinstance(s, (int, float)) and 50 <= s <= 200 else None

    def set_speed(self, speed):
        if speed is not None and (isinstance(speed, bool) or not isinstance(speed, (int, float))
                                  or not 50 <= speed <= 200):
            raise ValueError("speed must be 50-200 (or null for his overall speed)")
        d = self._data()
        if speed is None:
            d.pop("speed", None)
        else:
            d["speed"] = int(round(speed))
        self._write(d)
        if self.on_change:
            self.on_change(self.get())

    def get(self):
        if self._file:
            try:
                with open(self._file) as f:
                    m = json.load(f).get("mood")
                if m in MOODS:
                    return m
            except (OSError, ValueError, AttributeError):
                pass
        return self.default if self.default in MOODS else "neutral"

    def set(self, mood):
        if mood not in MOODS:
            raise ValueError(f"mood must be one of: {', '.join(MOODS)}")
        d = self._data()
        d["mood"] = mood
        self._write(d)
        if not self._file:
            self.default = mood
        if self.on_change:
            self.on_change(mood)
        return {"mood": mood}


class MoodSpeeds:
    """Each mood voice's own speaking speed (50-200 %), e.g. excited 115, sad 85. A mood
    without one follows his overall speed. A type of speech with its own speed (fillers,
    replies, the wake reply) wins over these. Saved so they survive restarts."""

    def __init__(self, cfg):
        path = getattr(cfg, "mood_speeds_file", "") or ""
        self._file = os.path.expanduser(path) if path else None
        self._mem = {}
        self.on_change = None

    def get(self):
        data = self._mem
        if self._file:
            try:
                with open(self._file) as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
        return {m: int(s) for m, s in (data or {}).items()
                if m in MOODS and isinstance(s, (int, float)) and 50 <= s <= 200}

    def set(self, mood, speed):
        if mood not in MOODS:
            raise ValueError(f"mood must be one of: {', '.join(MOODS)}")
        if speed is not None and (isinstance(speed, bool) or not isinstance(speed, (int, float))
                                  or not 50 <= speed <= 200):
            raise ValueError("speed must be 50-200 (or null to follow his overall speed)")
        data = self.get()
        if speed is None:
            data.pop(mood, None)
        else:
            data[mood] = int(round(speed))
        if self._file:
            tmp = self._file + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self._file)
        else:
            self._mem = data
        if self.on_change:
            self.on_change(data)
        return data


class MoodLoudness:
    """Each mood's own loudness, in dB against his everyday level (-12 to +6): louder for anger
    or surprise, quieter for sadness. Built-in defaults until he changes one; saved."""

    def __init__(self, cfg):
        path = getattr(cfg, "mood_loudness_file", "") or ""
        self._file = os.path.expanduser(path) if path else None
        self._mem = {}
        self.on_change = None

    def learned(self):
        data = self._mem
        if self._file:
            try:
                with open(self._file) as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
        return {m: float(v) for m, v in (data or {}).items()
                if m in MOODS and isinstance(v, (int, float)) and -12 <= v <= 6}

    def get(self):
        from .audio import DEFAULT_MOOD_LOUDNESS
        return {**DEFAULT_MOOD_LOUDNESS, **self.learned()}

    def set(self, mood, db):
        """db None puts the mood back to its default."""
        if mood not in MOODS:
            raise ValueError(f"mood must be one of: {', '.join(MOODS)}")
        if db is not None and (isinstance(db, bool) or not isinstance(db, (int, float)) or not -12 <= db <= 6):
            raise ValueError("loudness must be -12 to +6 dB (or null for the default)")
        data = self.learned()
        if db is None:
            data.pop(mood, None)
        else:
            data[mood] = round(float(db), 1)
        if self._file:
            tmp = self._file + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self._file)
        else:
            self._mem = data
        if self.on_change:
            self.on_change(self.get())
        return self.get()


class Pronunciations:
    """How he says words his voice gets wrong: word -> spelling to say instead ("hmm" ->
    "hum"). Starts from voice_respell in the config; what he learns is saved on top of it and
    survives restarts. A [[ phonemes ]] spelling works too, with piper-tts 1.3 or later."""

    def __init__(self, cfg):
        path = getattr(cfg, "pronounce_file", "") or ""
        self._file = os.path.expanduser(path) if path else None
        self._base = {str(k).lower(): str(v) for k, v in (getattr(cfg, "voice_respell", {}) or {}).items()}
        self._mem = {}
        self.on_change = None

    def learned(self):
        data = self._mem
        if self._file:
            try:
                with open(self._file) as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
        return {str(k).lower(): str(v) for k, v in (data or {}).items() if str(k).strip()}

    def get(self):
        """Everything in use: the config's, with what he's learned on top ("" = config one dropped)."""
        out = dict(self._base)
        for word, say in self.learned().items():
            if say:
                out[word] = say
            else:
                out.pop(word, None)
        return out

    def set(self, word, say_as):
        word = " ".join(str(word or "").lower().split())
        say_as = " ".join(str(say_as or "").split())
        if not word or len(word) > 40 or len(say_as) > 80:
            raise ValueError("give a word or short phrase (and how to say it, a few words)")
        data = self.learned()
        if say_as and say_as.lower() != word:
            data[word] = say_as
        elif word in self._base:
            data[word] = ""                       # back to saying it plainly
        else:
            data.pop(word, None)
        if self._file:
            tmp = self._file + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self._file)
        else:
            self._mem = data
        if self.on_change:
            self.on_change(self.get())
        return self.get()

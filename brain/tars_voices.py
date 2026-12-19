"""Which of his voices TARS uses for what, chosen by TARS himself (or G).

The TARS voice file holds a voice for each mood. A reply can pick its own with a tag like
[joy], and this file sets the standing choices: the voice for his filler lines ("One moment.")
and the one for replies that don't pick. Kept in %USERPROFILE%\\.claude_tars\\voices.json.
"""

import json
import os
import threading

MOODS = ("neutral", "joy", "curiosity", "surprise", "fear", "sadness", "anger", "love")
# everyday words for the moods, so "excited" or "happy" just works
WORDS = {"excited": "joy", "happy": "joy", "glad": "joy", "cheerful": "joy", "upbeat": "joy",
         "curious": "curiosity", "surprised": "surprise", "shocked": "surprise",
         "scared": "fear", "nervous": "fear", "afraid": "fear", "sad": "sadness",
         "angry": "anger", "mad": "anger", "loving": "love", "warm": "love",
         "normal": "neutral", "calm": "neutral", "flat": "neutral", "dry": "neutral",
         "deadpan": "neutral", "default": "neutral"}
PARTS = {"fillers": "his filler lines while he thinks",
         "replies": "replies that don't pick a mood themselves",
         "wake": 'his "Yes?" / "You called?" after "Hey TARS" (kept on the body)'}
FILE = os.environ.get("TARS_VOICES_FILE", os.path.join(
    os.environ.get("TARS_DATA_DIR", os.path.join(os.path.expanduser("~"), ".claude_tars")), "voices.json"))
_lock = threading.Lock()


def mood_of(word):
    w = str(word or "").strip().lower().strip("[]")
    w = WORDS.get(w, w)
    return w if w in MOODS else None


def _raw():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _load():
    return {k: v for k, v in _raw().items() if k in PARTS and v in MOODS}


def _save(data):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, FILE)


def _part(part):
    part = str(part or "").strip().lower()
    return {"filler": "fillers", "filler words": "fillers", "filler lines": "fillers",
            "reply": "replies", "answers": "replies", "everything": "replies",
            "hey tars": "wake", "wake word": "wake", "wake reply": "wake", "yes": "wake"}.get(part, part)


def speed(part):
    """A part's own speaking speed (50-200 %), or None for his overall speed."""
    s = (_raw().get("speeds") or {}).get(part)
    return s if isinstance(s, (int, float)) and 50 <= s <= 200 else None


def set_speed(part, value):
    """value 50-200, or 0/None to go back to his overall speed."""
    part = _part(part)
    if part not in PARTS:
        return f"Unknown part '{part}'. Choose one of: {', '.join(PARTS)}."
    if value and not 50 <= value <= 200:
        return "Speed must be 50-200 percent (100 is your natural pace), or 0 for your overall speed."
    with _lock:
        data = _raw()
        speeds = dict(data.get("speeds") or {})
        if value:
            speeds[part] = int(round(value))
        else:
            speeds.pop(part, None)
        data["speeds"] = speeds
        _save(data)
    if value:
        return f"Done: {PARTS[part]} now go at {int(round(value))} percent."
    return f"Done: {PARTS[part]} now follow your overall speed."


def get(part):
    """The chosen mood for a part, or None (= his normal voice)."""
    return _load().get(part)


def set_voice(part, mood):
    part = _part(part)
    if part not in PARTS:
        return f"Unknown part '{part}'. Choose one of: {', '.join(PARTS)}."
    m = mood_of(mood)
    if not m:
        return f"Unknown voice '{mood}'. Choose one of: {', '.join(MOODS)} (or excited, happy, curious...)."
    with _lock:
        data = _raw()
        if m == "neutral":
            data.pop(part, None)
        else:
            data[part] = m
        _save(data)
    return f"Done: {PARTS[part]} now use the {m} voice."


def filler_wait():
    """How many seconds of thinking before a 'still thinking' filler; 0 = never. None = the
    standard 4 s."""
    v = _raw().get("filler_wait_s")
    return v if isinstance(v, (int, float)) and (v == 0 or 2 <= v <= 20) else None


def set_filler_wait(seconds):
    if seconds is None or seconds < 0:
        seconds = None
    elif seconds and not 2 <= seconds <= 20:
        return "Use 2 to 20 seconds, or 0 for no 'thinking' fillers at all."
    with _lock:
        data = _raw()
        if seconds is None:
            data.pop("filler_wait_s", None)
        else:
            data["filler_wait_s"] = seconds
        _save(data)
    if seconds == 0:
        return ("Done: no fillers while you're only thinking. Looking, searching and moving "
                "still get theirs.")
    return f"Done: a filler only if you're still thinking after {seconds or 4} seconds."


def describe(wake=None, wake_speed=None):
    data = _load()
    if wake:
        data["wake"] = wake
    speeds = dict((_raw().get("speeds") or {}))
    if wake_speed:
        speeds["wake"] = wake_speed

    def sp(part):
        return f", {speeds[part]}% speed" if speeds.get(part) else ", your overall speed"
    return "\n".join(f"- {part} ({what}): {data.get(part, 'neutral')} voice{sp(part)}"
                     for part, what in PARTS.items())

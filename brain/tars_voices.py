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


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if k in PARTS and v in MOODS}
    except (OSError, ValueError, AttributeError):
        return {}


def get(part):
    """The chosen mood for a part, or None (= his normal voice)."""
    return _load().get(part)


def set_voice(part, mood):
    part = str(part or "").strip().lower()
    part = {"filler": "fillers", "filler words": "fillers", "filler lines": "fillers",
            "reply": "replies", "answers": "replies", "everything": "replies",
            "hey tars": "wake", "wake word": "wake", "wake reply": "wake", "yes": "wake"}.get(part, part)
    if part not in PARTS:
        return f"Unknown part '{part}'. Choose one of: {', '.join(PARTS)}."
    m = mood_of(mood)
    if not m:
        return f"Unknown voice '{mood}'. Choose one of: {', '.join(MOODS)} (or excited, happy, curious...)."
    with _lock:
        data = _load()
        if m == "neutral":
            data.pop(part, None)
        else:
            data[part] = m
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        tmp = FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, FILE)
    return f"Done: {PARTS[part]} now use the {m} voice."


def describe(wake=None):
    data = _load()
    if wake:
        data["wake"] = wake
    return "\n".join(f"- {part} ({what}): {data.get(part, 'neutral')}" for part, what in PARTS.items())

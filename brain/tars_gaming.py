"""Gaming mode: hands G's graphics card back for games.

On: his own mind (Gemma) is unloaded from the card at once and stays off, speech-to-text runs
on the processor, and Claude answers everything (idle moments are limited to Claude's daily
share). Off: back to normal; Gemma reloads at the next question. Switched by voice ("gaming
mode" / "normal mode") or the chat window's button, and remembered across restarts in
.claude_tars\\gaming.json.
"""
import datetime as dt
import json
import os
import tars_robot  # noqa: E402
import urllib.request

FILE = os.environ.get("TARS_GAMING_FILE",
                      tars_robot.shared("gaming.json"))
ON_LINE = "Gaming mode. My own mind is off your graphics card, and Claude's covering. Good hunting."
OFF_LINE = "Normal mode. My own mind is back on duty."


def is_on():
    try:
        with open(FILE, encoding="utf-8") as f:
            return bool(json.load(f).get("on"))
    except (OSError, ValueError):
        return False


def _save(on):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump({"on": on, "since": dt.datetime.now().isoformat(timespec="seconds")}, f)


def _unload_model():
    """Tell Ollama to drop the model from the graphics card now (keep_alive 0)."""
    try:
        import tars_local
        model = tars_local.settings(ignore_gaming=True)["model"]
        req = urllib.request.Request(tars_local.URL + "/api/generate",
                                     data=json.dumps({"model": model, "keep_alive": 0}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
        return True
    except Exception:  # noqa: BLE001 - Ollama not running: nothing on the card anyway
        return False


def set_on(on):
    """Switch gaming mode. Returns the line for him to say."""
    _save(bool(on))
    import tars_hearing
    tars_hearing.release()          # speech-to-text reloads on the right device next time
    if on:
        _unload_model()
        return ON_LINE
    return OFF_LINE


# Voice training (Piper, in WSL) needs the graphics card too, and his own mind and the trainer
# can't share it: both slow to a crawl and his mind times out. So while a training run is going
# (its log is still being written), his mind steps off the card the same way as in gaming mode,
# and comes back on its own a couple of minutes after training finishes.
TRAINING_FRESH_S = 120
_was_training = False


def training_now(now=None):
    """The robot whose voice is training right now, or None."""
    global _was_training
    import time
    now = now or time.time()
    who = None
    for key in tars_robot.ROBOTS:
        for log in (os.path.join(tars_robot.folder_of(key), "voice-training", "train.log"),
                    os.path.join(tars_robot.folder_of(key), "wake", "train.log")):
            try:
                if now - os.path.getmtime(log) < TRAINING_FRESH_S:
                    who = key
                    break
            except OSError:
                pass
        if who:
            break
    if who and not _was_training:
        _unload_model()                 # make room for the trainer at once
    _was_training = bool(who)
    return who

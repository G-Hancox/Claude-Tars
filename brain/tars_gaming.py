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
import urllib.request

FILE = os.environ.get("TARS_GAMING_FILE",
                      os.path.join(os.path.expanduser("~"), ".claude_tars", "gaming.json"))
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

"""How much each mind did today: answers and idle moments by his own mind vs Claude, for the
chat window's TODAY line. Kept by day in .claude_tars\\usage.json (the last 60 days)."""
import datetime as dt
import json
import os
import threading

FILE = os.environ.get("TARS_USAGE_FILE",
                      os.path.join(os.path.expanduser("~"), ".claude_tars", "usage.json"))
KEEP_DAYS = 60
_lock = threading.Lock()


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def count(who, what="reply", now=None):
    """who: "local" or "claude"; what: "reply" or "idle"."""
    day = f"{(now or dt.datetime.now()):%Y-%m-%d}"
    with _lock:
        data = _load()
        d = data.setdefault(day, {})
        key = f"{what}_{who}"
        d[key] = d.get(key, 0) + 1
        for old in sorted(data)[:-KEEP_DAYS]:
            del data[old]
        try:
            os.makedirs(os.path.dirname(FILE), exist_ok=True)
            tmp = FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, FILE)
        except OSError:
            pass


def today(now=None):
    d = _load().get(f"{(now or dt.datetime.now()):%Y-%m-%d}", {})
    local = d.get("reply_local", 0) + d.get("idle_local", 0)
    claude = d.get("reply_claude", 0) + d.get("idle_claude", 0)
    return {"local": local, "claude": claude,
            "saved_pct": round(100 * local / (local + claude)) if local + claude else None}

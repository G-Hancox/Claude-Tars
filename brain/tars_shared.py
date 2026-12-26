"""Pictures one robot sends the other in the group chat ("hey, look at this").

The sender's camera picture is kept in the PC's shared folder, one per robot it's for, and
replaced by the next: shared-pictures\\for-<robot>.jpg, with a line of who sent it, when and what
he said. Only the latest is kept; nothing leaves the PC, and it's never part of the backup.
"""
import datetime as dt
import json
import os

import tars_robot


def _paths(key):
    folder = tars_robot.shared("shared-pictures")
    return folder, os.path.join(folder, f"for-{key}.jpg"), os.path.join(folder, f"for-{key}.json")


def send(key, jpeg, text):
    folder, pic, meta = _paths(key)
    os.makedirs(folder, exist_ok=True)
    with open(pic + ".part", "wb") as f:
        f.write(jpeg)
    os.replace(pic + ".part", pic)
    now = dt.datetime.now()
    with open(meta, "w", encoding="utf-8") as f:
        json.dump({"from": tars_robot.NAME, "time": f"{now.hour % 12 or 12}:{now:%M} "
                   f"{'AM' if now.hour < 12 else 'PM'}", "text": " ".join(str(text).split())[:300]}, f)


def latest_for(key):
    """(jpeg bytes, {"from", "time", "text"}) of the last picture sent to this robot, or None."""
    _folder, pic, meta = _paths(key)
    try:
        with open(pic, "rb") as f:
            jpeg = f.read()
        with open(meta, encoding="utf-8") as f:
            return jpeg, json.load(f)
    except (OSError, ValueError):
        return None

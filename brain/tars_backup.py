"""A nightly copy of everything TARS has learned, off this drive: a zip in OneDrive.

What goes in: his notebook, diary (and its archive), lessons, wondering list, what he's seen,
fillers, voices, hearing fixes, idle settings and log, PC settings, transcripts, training
examples, and from the Pi his pronunciations, levels and speeds. Not the logs, and not the
sound clips (large, and they stay on this PC).

Where: %OneDrive%\\TARS backups\\tars-memory-YYYY-MM-DD.zip (or "backup_folder" in
settings.json), once a day after 3 AM, the last 14 kept. CASE's brain does the same for his
own folder, as case-memory-YYYY-MM-DD.zip. To restore, unzip into
%USERPROFILE%\\.claude_tars with TARS's brain stopped.
"""
import datetime as dt
import json
import os
import tars_robot  # noqa: E402
import zipfile

DATA = tars_robot.DATA          # each robot backs up his own folder (TARS's also holds the shared files)
PREFIX = f"{tars_robot.KEY}-memory-"   # tars-memory-..., case-memory-...
KEEP = 14
FILES = ("memory.md", "diary.md", "lessons.md", "wonders.json", "choices.txt", "explored.txt", "mood.json", "project.json", "projects.txt", "turns.json", "walks.json", "habits.json", "looks.json", "fillers.json",
         "voices.json", "hearing.json", "idle.json", "idle-log.txt", "settings.json",
         "wake-learn.json", "dream.json", "gaming.json")
FOLDERS = ("diary-archive", "transcripts", "training", "backups")
STATE = "backup.json"


def target_folder():
    try:
        import tars_start
        custom = (tars_start.load_settings().get("backup_folder") or "").strip()
    except Exception:  # noqa: BLE001
        custom = ""
    if custom:
        return os.path.expandvars(os.path.expanduser(custom))
    onedrive = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer")
    if not onedrive:
        guess = os.path.join(os.path.expanduser("~"), "OneDrive")
        onedrive = guess if os.path.isdir(guess) else None
    return os.path.join(onedrive, "TARS backups") if onedrive else None


def pi_settings(tars):
    """The things he's learned that live on the Pi."""
    out = {}
    if tars is None:
        return out
    for key, path in (("pronounce", "/pronounce"), ("mood_speeds", "/mood_speeds"),
                      ("levels", "/levels"), ("wake_voice", "/wake_voice")):
        try:
            out[key] = tars._request("GET", path, timeout=5)
        except Exception:  # noqa: BLE001 - body off: back up the PC side anyway
            pass
    return out


def make(tars=None, now=None, data=DATA, folder=None):
    """Write today's zip. Returns its path, or None if there's nowhere to put it."""
    now = now or dt.datetime.now()
    folder = folder or target_folder()
    if not folder:
        return None
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{PREFIX}{now:%Y-%m-%d}.zip")
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            p = os.path.join(data, name)
            if os.path.isfile(p):
                z.write(p, name)
        for sub in FOLDERS:
            root = os.path.join(data, sub)
            for dirpath, _, files in os.walk(root):
                for f in files:
                    full = os.path.join(dirpath, f)
                    z.write(full, os.path.relpath(full, data))
        pi = pi_settings(tars)
        if pi:
            z.writestr("pi-settings.json", json.dumps(pi, indent=1))
    os.replace(tmp, path)
    old = sorted(f for f in os.listdir(folder) if f.startswith(PREFIX) and f.endswith(".zip"))
    for f in old[:-KEEP]:
        try:
            os.remove(os.path.join(folder, f))
        except OSError:
            pass
    return path


class Nightly:
    """Once a day after 3 AM (or the first chance after, if the PC was off then)."""

    def __init__(self, tars, now=dt.datetime.now, data=DATA, log=print):
        self.tars, self.now, self.data, self.log = tars, now, data, log

    def _last(self):
        try:
            with open(os.path.join(self.data, STATE), encoding="utf-8") as f:
                return json.load(f).get("day")
        except (OSError, ValueError):
            return None

    def tick(self, busy=False):
        now = self.now()
        if busy or now.hour < 3 or self._last() == f"{now:%Y-%m-%d}":
            return None
        try:
            path = make(self.tars, now, self.data)
        except OSError as e:
            self.log(f"(memory backup failed: {e})")
            path = None
        os.makedirs(self.data, exist_ok=True)
        with open(os.path.join(self.data, STATE), "w", encoding="utf-8") as f:
            json.dump({"day": f"{now:%Y-%m-%d}", "path": path}, f)
        if path:
            self.log(f"(memory backed up to {path})")
        else:
            self.log("(memory backup skipped: no OneDrive folder found; set backup_folder in settings.json)")
        return path


def status(data=DATA):
    try:
        with open(os.path.join(data, STATE), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return "none yet (the first runs after 3 AM)"
    return f"last {st.get('day')}: {st.get('path') or 'skipped, no OneDrive folder'}"

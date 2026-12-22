"""Which robot this brain is running for, and where his files live.

One PC can run a brain for each robot (TARS now, CASE later). Each is its own person: his
own notebook, diary, lessons, wondering list, voices, idle moments, transcripts and training
examples, in his own folder. A few things belong to the PC and are shared by both: the
graphics card's gaming mode, the hearing fixes for G's speech, the people they both know,
sound effects, Claude's usage status and the PC settings.

  TARS_ROBOT=case   runs the brain as CASE (default: tars)
  TARS_DATA_DIR     overrides the robot's own folder (tests use it); the shared folder then
                    follows it too, so nothing leaks into the real one

For TARS both folders are %USERPROFILE%\\.claude_tars, exactly as before.
"""
import os

ROBOTS = {
    "tars": {"name": "TARS", "folder": ".claude_tars"},
    "case": {"name": "CASE", "folder": ".claude_case"},
}

KEY = (os.environ.get("TARS_ROBOT") or "tars").strip().lower()
if KEY not in ROBOTS:
    raise SystemExit(f"TARS_ROBOT={KEY!r}: choose one of {', '.join(ROBOTS)}")
NAME = ROBOTS[KEY]["name"]

_HOME = os.path.expanduser("~")
_override = os.environ.get("TARS_DATA_DIR")
# his own things
DATA = _override or os.path.join(_HOME, ROBOTS[KEY]["folder"])
# the PC's things, shared by every robot (TARS's folder, so nothing moves for him)
SHARED = _override or os.path.join(_HOME, ROBOTS["tars"]["folder"])


def path(*parts):
    """A file of this robot's own."""
    return os.path.join(DATA, *parts)


def shared(*parts):
    """A file the PC keeps for all robots."""
    return os.path.join(SHARED, *parts)

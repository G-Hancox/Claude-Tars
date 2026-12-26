"""Is G around? So the robots can act like housemates: say hey when he comes back, check in
now and then while he's here, and chat with each other when he isn't.

Two signs, both read on this PC and kept nowhere:
  - the PC itself: how long since the keyboard or mouse was last used (Windows only)
  - the camera: whether a face TARS knows as G is in his picture (tars_people), when faces
    are set up and the camera is fitted

Nothing here is saved or sent: it's worked out fresh each time an idle moment asks.
"""
import sys

AROUND_S = 3 * 60          # used the PC this recently: he's at it
AWAY_S = 30 * 60           # untouched this long: he's away (so coming back is an arrival)


def pc_idle_s():
    """Seconds since the keyboard or mouse was last used on this PC, or None if unknown."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:  # noqa: BLE001
        return None


def describe(idle_s, seen_g=False, away_for_s=None):
    """One line for an idle moment about whether G is around, or "" when nothing's known.
    away_for_s: how long he'd been away, when he's just come back."""
    if away_for_s is not None and idle_s is not None and idle_s < AROUND_S:
        return (f"G just came back to his computer after about {_span(away_for_s)} away. A natural "
                "moment to say hey or ask how it went, the way a housemate would, if you want to.")
    if seen_g:
        return "G is in front of you right now (you can see him)."
    if idle_s is None:
        return ""
    if idle_s < AROUND_S:
        return "G is at his computer right now (he used it a moment ago), so he'll hear you."
    if idle_s < AWAY_S:
        return f"G was at his computer {_span(idle_s)} ago, so he's probably close by."
    return (f"G seems to be away: his computer hasn't been touched for {_span(idle_s)}. Saying "
            "something out loud may reach nobody.")


def _span(s):
    m = int(s // 60)
    if m < 60:
        return f"{max(m, 1)} minute{'s' if m != 1 else ''}"
    h = m / 60
    return f"{h:.0f} hour{'s' if round(h) != 1 else ''}" if h >= 1.5 else "an hour"

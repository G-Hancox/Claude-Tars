"""TARS's full self-check: his body (from the Pi's /health) and his brain on the PC.

diagnose() gives a plain report, used by his diagnose() tool, the chat window's Systems panel
and the alerts that make him speak up when something stops working.
"""
import datetime as dt
import json
import os
import tars_robot  # noqa: E402
import shutil
import time

OK, PROBLEM, NOT_FITTED, OFF = "ok", "problem", "not fitted", "off"
DATA = tars_robot.SHARED
CLAUDE_STATUS = os.path.join(DATA, "claude-status.json")


def _c(part, state, detail=""):
    return {"part": part, "state": state, "detail": detail, "where": "PC"}


def record_claude_call(ok, problem=None, model=None, total_s=None):
    """The voice program notes how each Claude call went, for the self-check."""
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(CLAUDE_STATUS, "w", encoding="utf-8") as f:
            json.dump({"ok": ok, "problem": problem, "model": model, "total_s": total_s,
                       "at": dt.datetime.now().isoformat(timespec="seconds")}, f)
    except OSError:
        pass


def body_checks(tars, test_camera=False):
    """The Pi's own checks, plus whether the PC can reach it at all."""
    t0 = time.monotonic()
    try:
        got = tars._request("GET", "/health?test=1" if test_camera else "/health",
                            timeout=15 if test_camera else 6)
    except Exception as e:  # noqa: BLE001 - off, or not answering
        return [{"part": "his body (the Pi)", "state": PROBLEM, "where": "body",
                 "detail": f"can't reach it: {e}"}]
    ms = round((time.monotonic() - t0) * 1000)
    out = [{"part": "his body (the Pi)", "state": OK, "where": "body", "detail": f"answering ({ms} ms)"}]
    for c in (got or {}).get("checks", []):
        c = dict(c)
        c["where"] = "body"
        out.append(c)
    return out


def pc_checks():
    out = []
    # Claude
    try:
        with open(CLAUDE_STATUS, encoding="utf-8") as f:
            st = json.load(f)
        when = st.get("at", "")[11:16]
        if st.get("ok"):
            out.append(_c("Claude (thinking)", OK, f"last answer at {when}, {st.get('total_s')} s, {st.get('model')}"))
        else:
            out.append(_c("Claude (thinking)", PROBLEM, f"last call at {when} failed: {st.get('problem')}"))
    except (OSError, ValueError):
        out.append(_c("Claude (thinking)", OK if shutil.which("claude") else PROBLEM,
                      "installed, no calls yet" if shutil.which("claude") else "Claude Code isn't installed"))
    # his own mind (Ollama on this PC)
    try:
        import tars_local
        tars_local.MIND.awake()               # closed? then this starts it again
        state, detail = tars_local.MIND.status()
        out.append(_c("own mind (local model)", {"ok": OK, "off": OFF}.get(state, PROBLEM), detail))
    except Exception as e:  # noqa: BLE001
        out.append(_c("own mind (local model)", PROBLEM, repr(e)))
    try:
        import tars_training
        out.append(_c("teaching his own mind", OK, tars_training.status()))
    except Exception as e:  # noqa: BLE001
        out.append(_c("teaching his own mind", PROBLEM, repr(e)))
    try:
        import tars_backup
        out.append(_c("memory backup", OK, tars_backup.status()))
    except Exception as e:  # noqa: BLE001
        out.append(_c("memory backup", PROBLEM, repr(e)))
    try:
        import tars_people
        out.append(_c("knowing who's there", OK, tars_people.describe().replace("You know: ", "knows ")))
    except Exception as e:  # noqa: BLE001
        out.append(_c("knowing who's there", PROBLEM, repr(e)))
    # speech to text
    try:
        import faster_whisper  # noqa: F401
        import tars_hearing
        out.append(_c("understanding speech", OK, f"{tars_hearing.where()}; "
                      f"{len(tars_hearing.fixes())} learned fixes"))
    except ImportError:
        out.append(_c("understanding speech", NOT_FITTED, "faster-whisper isn't installed (pip install faster-whisper)"))
    # updates
    try:
        import tars_start
        have = tars_start.installed_version()
        out.append(_c("PC brain version", OK, tars_start.version_label(have)))
    except Exception:  # noqa: BLE001
        pass
    try:
        import tars_wake_learn
        out.append(_c("learning G's voice", OK, tars_wake_learn.status()))
    except Exception as e:  # noqa: BLE001
        out.append(_c("learning G's voice", PROBLEM, repr(e)))
    # the chat window
    try:
        import tars_chat_app
        out.append(_c("chat window", OK if tars_chat_app.serving() else PROBLEM,
                      "running" if tars_chat_app.serving() else "not running"))
    except Exception:  # noqa: BLE001
        pass
    # idle moments
    try:
        import tars_idle
        s = tars_idle.load_settings()
        if not s.get("enabled"):
            out.append(_c("idle moments", OFF, "switched off"))
        else:
            nxt = ""
            try:
                with open(os.path.join(tars_idle.FOLDER, "idle-state.json"), encoding="utf-8") as f:
                    nxt = ", next around " + json.load(f)["next_at"][11:16]
            except (OSError, ValueError, KeyError):
                pass
            out.append(_c("idle moments", OK, "on" + nxt))
    except Exception:  # noqa: BLE001
        pass
    # memory
    try:
        import tars_memory
        os.makedirs(tars_memory.FOLDER, exist_ok=True)
        probe = os.path.join(tars_memory.FOLDER, ".write-test")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        out.append(_c("memory (notebook and diary)", OK, "readable and writable"))
    except OSError as e:
        out.append(_c("memory (notebook and diary)", PROBLEM, f"can't write: {e}"))
    try:
        free_gb = shutil.disk_usage(DATA).free / 1e9
        out.append(_c("PC storage", PROBLEM if free_gb < 2 else OK, f"{free_gb:.0f} GB free"))
    except OSError:
        pass
    return out


def all_checks(tars, test_camera=False):
    return body_checks(tars, test_camera) + pc_checks()


def problems(checks):
    return [c for c in checks if c["state"] == PROBLEM]


def report(checks):
    groups = {PROBLEM: [], OK: [], NOT_FITTED: [], OFF: []}
    for c in checks:
        groups.setdefault(c["state"], []).append(c)
    lines = []
    for state, title in ((PROBLEM, "Not working"), (OK, "Working"), (NOT_FITTED, "Not fitted yet"),
                         (OFF, "Switched off")):
        if groups.get(state):
            lines.append(f"{title}:")
            lines += [f"- {c['part']} ({c['where']}): {c['detail']}" for c in groups[state]]
    return "\n".join(lines)


# ---- speaking up ------------------------------------------------------------------------------
BATTERY_LEVELS = (30, 15, 5)
CHECK_EVERY_S = 180


class Watch:
    """Every few minutes, check him over. When something newly stops working, or the battery
    crosses 30%, 15% or 5%, he says so out loud, in his own voice and settings. Each problem is
    mentioned once (again only if it clears and comes back)."""

    def __init__(self, voice, tars, clock=time.monotonic):
        self.voice = voice
        self.tars = tars
        self.clock = clock
        self.last_check = -1e9
        self.known = None            # problem parts already mentioned (None: not checked yet)
        self.battery_said = set()
        self.latest = []

    def problem_lines(self):
        """Short text of what's wrong right now, for his instructions."""
        bad = problems(self.latest)
        return "; ".join(f"{c['part']}: {c['detail']}" for c in bad)

    def tick(self, quiet=False):
        if self.clock() - self.last_check < CHECK_EVERY_S:
            return None
        self.last_check = self.clock()
        try:
            checks = all_checks(self.tars)
        except Exception:  # noqa: BLE001
            return None
        self.latest = checks
        bad = {c["part"]: c for c in problems(checks) if c["part"] != "his body (the Pi)"}
        news = []
        if self.known is None:
            self.known = set(bad)           # at start: the hello mentions these
        else:
            news = [bad[p] for p in bad if p not in self.known]
            self.known = (self.known & set(bad)) | set(bad)
        critical = False
        for c in checks:
            if c["part"] == "battery level" and "%" in c["detail"]:
                pct = int(c["detail"].split("%")[0])
                crossed = [lv for lv in BATTERY_LEVELS if pct <= lv and lv not in self.battery_said]
                if crossed:                       # one line, for the lowest level crossed
                    self.battery_said |= set(crossed)
                    news.append({"part": "battery level", "detail": f"down to {pct}%"})
                    critical = critical or min(crossed) <= 5
                self.battery_said = {lv for lv in self.battery_said if pct <= lv + 5}
            if c["part"] == "power supply" and c["state"] == PROBLEM and "right now" in c["detail"]:
                critical = True
        if not news or (quiet and not critical):
            return None
        issue = "; ".join(f"{c['part']}: {c['detail']}" for c in news[:3])
        return self.voice.speak_up(issue)

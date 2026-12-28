"""TARS's self-check: every part of his body, and whether it's working.

GET /health gives a list of checks, each {"part", "state", "detail"}:
  ok          working
  problem     there, but something's wrong (the detail says what)
  not fitted  not installed yet (fine: just not there)
  off         switched off in the settings
"""
import os
import shutil
import subprocess

OK, PROBLEM, NOT_FITTED, OFF = "ok", "problem", "not fitted", "off"


def _c(part, state, detail=""):
    return {"part": part, "state": state, "detail": detail}


def cpu_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read().strip()) / 1000
    except (OSError, ValueError):
        return None


def mem_available_mb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def code_version(repo):
    """ "0.5.0 (abc1234 Dec 19 17:20)": the release number and exactly which code."""
    name = None
    try:
        with open(os.path.join(repo, "VERSION")) as f:
            name = f.read().strip() or None
    except OSError:
        pass
    sha = _git_version(repo)
    if name and sha:
        return f"{name} ({sha})"
    return name or sha


def _git_version(repo):
    try:
        out = subprocess.run(["git", "-C", repo, "log", "-1", "--format=%h %cd", "--date=format:%b %d %H:%M"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def checks(cfg, startup, legs=None, camera=None, speaker=None, mic=None, listener=None,
           display=None, sensors=None, watcher=None, vitals=None, fan=None, test_camera=False,
           repo=None, netwatch=None):
    out = []
    # legs
    if "Servo board" in startup:
        out.append(_c("servo board (legs)", NOT_FITTED, "not found, so the legs are simulated: " + startup["Servo board"]))
    elif legs is not None:
        err = legs.status().get("error")
        out.append(_c("servo board (legs)", PROBLEM if err else OK, err or "connected"))
    # camera
    if not getattr(cfg, "camera_enabled", True):
        out.append(_c("camera", OFF, "switched off in tars.json"))
    elif camera is None:
        out.append(_c("camera", PROBLEM, startup.get("Camera", "didn't start")))
    elif test_camera and hasattr(camera, "peek"):
        ok = bool(camera.peek())
        out.append(_c("camera", OK if ok else PROBLEM, "took a test picture" if ok else
                      "no picture came back" + (f": {camera.last_error}" if getattr(camera, "last_error", None) else "")))
    else:
        out.append(_c("camera", OK, "ready (on when a picture's wanted)"))
    # sound
    no_card = getattr(cfg, "sound_card_found", True) is False and \
        getattr(cfg, "audio_in_device", "") == "default"
    if speaker is not None and no_card:
        out.append(_c("speaker", NOT_FITTED, "no USB sound card plugged in yet (until then sound "
                                             "goes to the Pi's headphone jack)"))
    elif speaker is None:
        out.append(_c("speaker", NOT_FITTED if "Speaker" in startup else OFF, startup.get("Speaker", "not set up")))
    else:
        err = speaker.status().get("error")
        out.append(_c("speaker", PROBLEM if err else OK,
                      err or f"voice: {speaker.status().get('voice')}, on {getattr(cfg, 'audio_out_device', '?')}"))
    if no_card:
        out.append(_c("microphone", NOT_FITTED, "no USB sound card plugged in yet (picked up "
                                                "within a few seconds of plugging it in)"))
    else:
        out.append(_c("microphone", OK if mic else NOT_FITTED, startup.get("Mic", "") if not mic
                      else f"on {getattr(cfg, 'audio_in_device', '?')}"))
    if no_card:
        out.append(_c("wake word (\"Hey TARS\")", NOT_FITTED, "waiting for the sound card's microphone"))
    elif listener is None:
        out.append(_c("wake word (\"Hey TARS\")", NOT_FITTED if not mic else PROBLEM,
                      "needs the microphone" if not mic else startup.get("Wake word", "not running")))
    else:
        err = getattr(listener, "error", None)
        out.append(_c("wake word (\"Hey TARS\")", PROBLEM if err else OK, err or "listening"))
    out.append(_c("screen", OK if display else NOT_FITTED,
                  "connected" if display else startup.get("Screen", "not connected")))
    # sensors
    if not getattr(cfg, "sensors_enabled", False):
        out.append(_c("distance and tilt sensors", NOT_FITTED, "not fitted (sensors_enabled is false)"))
    elif sensors is None:
        why = "; ".join(f"{k}: {v}" for k, v in startup.items()
                        if k in ("Sensors", "Distance sensors", "Tilt sensor")) or "didn't start"
        out.append(_c("distance and tilt sensors", PROBLEM, why))
    else:
        st = sensors.status()
        if st.get("error"):
            out.append(_c("distance and tilt sensors", PROBLEM, st["error"]))
        elif st.get("missing"):
            out.append(_c("distance and tilt sensors", PROBLEM,
                          "tilt works; " + (startup.get("Distance sensors") or st["missing"])))
        elif not st.get("calibrated"):
            out.append(_c("distance and tilt sensors", PROBLEM, "working but not calibrated yet"))
        else:
            out.append(_c("distance and tilt sensors", OK, "working and calibrated"))
    if watcher is not None:
        err = watcher.status().get("error")
        out.append(_c("noticing changes", PROBLEM if err else OK, err or "glancing every couple of minutes"))
    # fan
    if not getattr(cfg, "fan_enabled", True):
        out.append(_c("cooling fan", OFF, "switched off in tars.json"))
    elif fan is None:
        why = startup.get("Fan")
        if why:
            out.append(_c("cooling fan", PROBLEM if "set up" in why else NOT_FITTED, why))
    else:
        f = fan.status()
        if f.get("error"):
            out.append(_c("cooling fan", PROBLEM, f["error"]))
        else:
            t, sp = f.get("temp_c"), f.get("speed_pct")
            hot = t is not None and t >= getattr(cfg, "fan_full_c", 70) + 5
            words = f"{t} °C, fan {'off' if not sp else f'{sp}%'}" if t is not None else f"fan {sp}%"
            out.append(_c("cooling fan", PROBLEM if hot else OK, words + (" (running hot)" if hot else "")))
    # Wi-Fi watchdog: only worth a line once it has had to step in, or can't
    if netwatch is not None:
        w = netwatch.status()
        if w.get("error"):
            out.append(_c("Wi-Fi watchdog", PROBLEM, f"couldn't restart Wi-Fi: {w['error']} "
                          "(run pi/install-service.sh again to allow it)"))
        elif w.get("restarts_last_hour"):
            out.append(_c("Wi-Fi watchdog", OK, f"restarted Wi-Fi {w['restarts_last_hour']} time(s) "
                          f"in the last hour, last at {w['last_restart']}: the connection keeps dropping"))
    # vitals
    v = vitals.status() if vitals else {}
    p = v.get("power")
    if p is None:
        out.append(_c("power supply", NOT_FITTED, "no reading (not a Pi?)"))
    elif p["undervoltage_now"]:
        out.append(_c("power supply", PROBLEM, "voltage is too low right now: weak supply or a tired battery"))
    elif p["undervoltage_since_boot"]:
        out.append(_c("power supply", PROBLEM, "fine now, but it dipped too low since he started"))
    else:
        out.append(_c("power supply", OK, "steady"))
    b = v.get("battery")
    if not b:
        out.append(_c("battery level", NOT_FITTED, "no INA260 battery sensor fitted"))
    elif b.get("error"):
        out.append(_c("battery level", PROBLEM, b["error"]))
    else:
        out.append(_c("battery level", PROBLEM if b["percent"] <= 15 else OK,
                      f"{b['percent']}% ({b['volts']} V)"))
    w = v.get("wifi")
    if w is None:
        out.append(_c("Wi-Fi", NOT_FITTED, "no reading"))
    else:
        out.append(_c("Wi-Fi", PROBLEM if w["signal_dbm"] < -75 else OK,
                      f"{w['quality']} ({w['signal_dbm']} dBm)"))
    # the Pi itself
    t = cpu_temp()
    if t is not None:
        out.append(_c("temperature", PROBLEM if t >= 80 else OK,
                      f"{t:.0f} °C" + (" (hot: it slows itself down)" if t >= 80 else "")))
    try:
        free_gb = shutil.disk_usage("/").free / 1e9
        out.append(_c("storage", PROBLEM if free_gb < 1 else OK, f"{free_gb:.1f} GB free"))
    except OSError:
        pass
    mem = mem_available_mb()
    if mem is not None:
        out.append(_c("memory", PROBLEM if mem < 150 else OK, f"{mem} MB free"))
    ver = code_version(repo or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    if ver:
        out.append(_c("code version", OK, ver))
    return out

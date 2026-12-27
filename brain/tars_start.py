"""Starts TARS on the PC, updating the code first if GitHub has something newer.

  python tars_start.py chat     what Start TARS.bat runs: TARS's chat window (starts the brain if needed)
  python tars_start.py chat-classic   the old Claude Code chat in a console, for fixing things
  python tars_start.py voice    what Start TARS voice.bat runs: hands-free "Hey TARS", hello first
Either way he starts in TARS mode.
  python tars_start.py update   what Update TARS.bat runs: update now, whatever's installed
  python tars_start.py transcript   a live window onto today's transcript
  python tars_start.py dream    tidy his memory now (normally he does it once a night, ~3 AM)
  python tars_start.py always   runs him in the background for good: waits for his power to come
                                on, says hello, listens and has his idle moments, and waits again
                                when he's switched off, with his icon and controls in the tray.
                                "Run TARS always.bat" sets it to start with Windows; "Stop TARS
                                always.bat" undoes that.

Updates only ever replace the code in this folder. His notebook, diary and idle settings
live in %USERPROFILE%\\.claude_tars and aren't touched. If GitHub can't be reached, he just
starts with what's here. To stop automatic updates, create an empty file named
no-auto-update in %USERPROFILE%\\.claude_tars.
"""
import io
import json
import os
import tars_robot  # noqa: E402
import shutil
import subprocess
import sys
import time
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # the folder the ZIP was extracted into
DATA = tars_robot.SHARED
REPO = "G-Hancox/Claude-Tars"
LATEST_URL = f"https://api.github.com/repos/{REPO}/commits/main"
ZIP_URL = f"https://github.com/{REPO}/archive/{{sha}}.zip"
TIMEOUT_S = 15

HELLO = ("You have just been switched on. Open the conversation yourself: call recall() and "
         "personality(), take one look() around, then greet G with something of your own, short, "
         "out loud with say() and in the chat. Mention anything from your notes or diary worth "
         "picking up, if there is something.")


def _version_file():
    return os.path.join(DATA, "version.txt")


def version_name(root=None):
    """The release number from VERSION ("0.5.0"), or None."""
    try:
        with open(os.path.join(root or ROOT, "VERSION"), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def version_label(sha=None, root=None):
    """ "0.5.0 (abc1234)": the release number and exactly which code it is."""
    sha = (sha or installed_version() or "")[:7]
    name = version_name(root)
    if name and sha:
        return f"{name} ({sha})"
    return name or sha or "unknown"


def installed_version():
    try:
        with open(_version_file(), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def latest_version(fetch=None):
    """The newest commit on GitHub, or None if it can't be reached."""
    try:
        if fetch:
            return fetch(LATEST_URL)
        req = urllib.request.Request(LATEST_URL, headers={"Accept": "application/vnd.github.sha",
                                                          "User-Agent": "claude-tars-updater"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return r.read().decode().strip()
    except Exception:  # noqa: BLE001 - offline, GitHub down, rate-limited: start as we are
        return None


def download(sha, fetch=None, progress=None):
    """The ZIP of that exact version. progress(done_bytes, total_bytes_or_None) as it comes in."""
    if fetch:
        data = fetch(ZIP_URL.format(sha=sha))
        if progress:
            progress(len(data), len(data))
        return data
    req = urllib.request.Request(ZIP_URL.format(sha=sha), headers={"User-Agent": "claude-tars-updater"})
    with urllib.request.urlopen(req, timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0) or None
        chunks, done = [], 0
        while True:
            chunk = r.read(64 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
        return b"".join(chunks)


def install(zip_bytes, root=ROOT):
    """Copy the code from a GitHub ZIP over `root`. Files that aren't in the ZIP are kept."""
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            z.extractall(tmp)
        tops = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
        if len(tops) != 1 or not os.path.isdir(os.path.join(tmp, tops[0], "brain")):
            raise ValueError("that download doesn't look like TARS")
        shutil.copytree(os.path.join(tmp, tops[0]), root, dirs_exist_ok=True)


def _console_progress(stage, fraction, text):
    print(text, flush=True)


def update(force=False, fetch=None, root=ROOT, progress=None):
    """Returns True if new code was installed. progress(stage, fraction_or_None, text) hears
    how it's going: stages check, download, install, done, current, failed."""
    report = progress or (lambda stage, fraction, text: stage in ("download",) or _console_progress(stage, fraction, text))
    if not force and os.path.exists(os.path.join(DATA, "no-auto-update")):
        report("current", 1.0, "Automatic updates are switched off (no-auto-update file).")
        return False
    report("check", 0.05, "Checking GitHub for updates...")
    sha = latest_version(fetch)
    if not sha:
        report("failed", None, "Couldn't reach GitHub. TARS keeps the code he has.")
        return False
    if sha == installed_version() and not force:
        report("current", 1.0, f"TARS is already up to date (version {version_label(sha, root)}).")
        return False

    def got(done, total):
        mb = done / 1_000_000
        if total:
            report("download", 0.1 + 0.7 * done / total, f"Downloading... {mb:.1f} of {total / 1_000_000:.1f} MB")
        else:
            report("download", None, f"Downloading... {mb:.1f} MB")
    report("download", 0.1, "Downloading the latest TARS...")
    try:
        data = download(sha, fetch, got)
        report("install", 0.85, "Installing...")
        install(data, root)
    except Exception as e:  # noqa: BLE001
        report("failed", None, f"The update didn't work ({e}). TARS keeps the code he has.")
        return False
    os.makedirs(DATA, exist_ok=True)
    with open(_version_file(), "w", encoding="utf-8") as f:
        f.write(sha + "\n")
    report("done", 1.0, f"TARS is up to date (version {version_label(sha, root)}).")
    return True


def manual_update():
    """Update now, with a window and a progress bar if there's a screen, and restart the
    background brain on the new code. Exit code 10 if something new was installed."""
    import tars_update_window
    updated = tars_update_window.run(lambda progress: update(force=True, progress=progress),
                                     after=restart_brain_if_running)
    update_body()
    return 10 if updated else 0


def update_body():
    """TARS's body updates itself whenever it starts (it pulls the code before starting), so
    updating it is a restart. Skipped quietly if he's switched off. True if he restarted."""
    try:
        from tars_client import Tars, TarsError
        Tars().restart()
    except Exception:  # noqa: BLE001 - switched off: he updates when he's next switched on
        print("TARS's body is switched off; it updates itself next time it starts.", flush=True)
        return False
    print("TARS's body is restarting to update (about a minute).", flush=True)
    return True


def restart_brain_if_running():
    """If the always-running brain is up, have it start again on the new code."""
    sys.path.insert(0, HERE)
    import tars_voice
    return tars_voice.restart_running_copy()


def tars_mode():
    """Every start is in TARS mode, whatever he was left in last time."""
    try:
        from tars_client import Tars, TarsError
        Tars().persona(mode="tars")
    except Exception:  # noqa: BLE001 - can't reach him: the chat/voice start says so itself
        pass


def find_claude():
    found = shutil.which("claude")
    if found:
        return found
    local = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe")
    return local if os.path.exists(local) else None


# ---- small PC settings (%USERPROFILE%\.claude_tars\settings.json) ----------------------------

SETTINGS = {"open_chat_on_power_on": True,        # open the chat window when he's switched on
            "control_shortcuts": False,          # the old "TARS Control" shortcuts were made once
            "endurance_shortcuts": False,        # ...and renamed "Endurance" once
            "voice_model": "",   # "sonnet" or "haiku" for quicker replies; blank: Claude Code's default
            # The chat window shows the transcript now, so the old separate window stays shut.
            "open_transcript_window_on_power_on": False,
            # after a spoken answer, keep listening this many seconds for a follow-up (0 = off)
            "follow_up_seconds": 8,
            # his own mind on this PC (Ollama) answers everyday talk; Claude does the rest
            "local_brain": True,
            "local_model": "gemma4:12b-it-qat",
            # save questions Claude answers, to teach the local mind later (text only, this PC)
            "save_training": True,
            # speech to text: "small.en" (default), "large-v3-turbo" most accurate (needs a graphics
            # card with ~2 GB to spare), "medium.en" in between, "base.en" fastest
            "whisper_model": "small.en",
            # nightly copy of his memory; blank: OneDrive\TARS backups
            "backup_folder": "",
            # which robots' brains run (the tray's Robots menu): "tars", and "case" once he's built
            "robots": ["tars"],
            # keep small copies of his looks on this PC for his own network to learn from
            # (Sight page; never in the backup or the repo, and never one with a stranger's face)
            "sight_collect": True,
            "case_url": "http://case.local:8080"}


def load_settings():
    out = dict(SETTINGS)
    try:
        with open(os.path.join(DATA, "settings.json"), encoding="utf-8") as f:
            out.update({k: v for k, v in json.load(f).items() if k in SETTINGS})
    except (OSError, ValueError):
        pass
    return out


def save_settings(values):
    """Change some settings, keeping the rest. Read first, then write to a temporary file and
    swap it in: opening settings.json for writing empties it, so reading it after that (as this
    used to) found nothing and put every setting back to its default."""
    os.makedirs(DATA, exist_ok=True)
    path = os.path.join(DATA, "settings.json")
    merged = {**load_settings(), **values}
    try:                                   # keep keys this version doesn't know (other tools' own)
        with open(path, encoding="utf-8") as f:
            merged = {**json.load(f), **merged}
    except (OSError, ValueError):
        pass
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2)
    os.replace(tmp, path)


# ---- the chat window ---------------------------------------------------------------------------

def _chat_pid_file():
    return os.path.join(DATA, "chat.pid")


def pid_alive(pid):
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # query limited info
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259                              # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def chat_open():
    """True if a TARS chat window is already open."""
    try:
        with open(_chat_pid_file(), encoding="utf-8") as f:
            return pid_alive(f.read().strip())
    except (OSError, ValueError):
        return False


def console_python():
    """python.exe, which gets a window (the background brain itself runs as pythonw.exe)."""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        candidate = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(candidate):
            return candidate
    return exe


def open_chat_window(popen=subprocess.Popen, force=False, wait=25.0):
    """Open TARS's chat window (served by the background brain), unless it's already open.
    Starts the brain first if it isn't running."""
    sys.path.insert(0, HERE)
    import tars_chat_app
    if not tars_chat_app.serving():
        if not _brain_running():
            start_brain_in_background(popen)
        deadline = time.monotonic() + wait
        while not tars_chat_app.serving() and time.monotonic() < deadline:
            time.sleep(0.5)
    if not force and tars_chat_app.window_open():
        return False
    return tars_chat_app.open_window(popen)


def start_brain_in_background(popen=subprocess.Popen):
    """The always-running brain (tray icon and all), if it isn't running already."""
    flags = 0x00000008 | 0x00000200 | 0x08000000 if os.name == "nt" else 0
    popen([pythonw(), os.path.abspath(__file__), "always"], cwd=HERE, creationflags=flags, close_fds=True)


def open_classic_chat(popen=subprocess.Popen):
    """The old Claude Code chat in a console window, for when something needs fixing."""
    if os.name != "nt":
        return False
    popen(["cmd", "/c", "start", "Claude TARS (classic)", console_python(),
           os.path.abspath(__file__), "chat-classic"], cwd=HERE)
    return True


def _transcript_pid_file():
    return os.path.join(DATA, "transcript.pid")


def open_transcript_window(popen=subprocess.Popen, force=False):
    """The live transcript window, unless it's already open."""
    try:
        with open(_transcript_pid_file(), encoding="utf-8") as f:
            if not force and pid_alive(f.read().strip()):
                return False
    except (OSError, ValueError):
        pass
    flags = 0x00000008 | 0x00000200 | 0x08000000 if os.name == "nt" else 0
    popen([pythonw(), os.path.abspath(__file__), "transcript"], cwd=HERE, creationflags=flags, close_fds=True)
    return True


def show_transcript():
    sys.path.insert(0, HERE)
    os.makedirs(DATA, exist_ok=True)
    with open(_transcript_pid_file(), "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    try:
        import tars_transcript_window
        tars_transcript_window.run(brain_running=_brain_running)
    except Exception as e:  # noqa: BLE001 - no screen: say where the file is
        import tars_transcript
        print(f"Can't open the window ({e}). The transcript is in {tars_transcript.FOLDER}")
    finally:
        try:
            os.remove(_transcript_pid_file())
        except OSError:
            pass
    return 0


def start_chat(greet=True):
    if subprocess.call([sys.executable, os.path.join(HERE, "tars_mcp.py"), "--check"]) != 0:
        print("\nCan't reach TARS. Is it switched on and on the same Wi-Fi?")
        return 1
    claude = find_claude()
    if not claude:
        print("Can't find Claude Code. Install it first (see brain/README.md).")
        return 1
    print()
    os.makedirs(DATA, exist_ok=True)
    with open(_chat_pid_file(), "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    try:
        return subprocess.call([claude, HELLO] if greet else [claude], cwd=HERE)
    finally:
        try:
            os.remove(_chat_pid_file())
        except OSError:
            pass


LOG_MAX = 2_000_000


def log_path():
    return os.path.join(DATA, "brain.log")


def open_log():
    """The background brain has no window, so what it would print goes to brain.log."""
    os.makedirs(DATA, exist_ok=True)
    path = log_path()
    try:
        if os.path.getsize(path) > LOG_MAX:          # keep the newest part only
            with open(path, "rb") as f:
                f.seek(-LOG_MAX // 4, os.SEEK_END)
                tail = f.read()
            with open(path, "wb") as f:
                f.write(tail)
    except OSError:
        pass
    return open(path, "a", encoding="utf-8", buffering=1)


def run_always(tray=True):
    """Keep the voice program running in the background, with TARS's icon in the tray."""
    log = open_log()
    log.write(f"\n--- TARS brain starting in the background ({os.getpid()}) ---\n")
    # Show what's happening: a small window says whether there's an update (and its progress),
    # then closes itself after a few seconds.
    try:
        import tars_update_window
        updated = tars_update_window.run(lambda progress: update(progress=progress),
                                         heading="Starting TARS")
    except Exception as e:  # noqa: BLE001 - never let the window stop the brain starting
        log.write(f"(Update window failed: {e})\n")
        updated = update()
    if updated:
        # New code is on disk, but this process is still the old one: start afresh on it.
        log.write("--- updated at start: starting again on the new code ---\n")
        log.flush()
        start_brain_in_background()
        return 0
    sys.path.insert(0, HERE)
    if os.name == "nt" and not load_settings().get("endurance_shortcuts"):
        try:                              # once: if G deletes one, it stays deleted
            rename_old_shortcuts(load_settings().get("control_shortcuts"))
            save_settings({"endurance_shortcuts": True, "control_shortcuts": True})
        except Exception as e:  # noqa: BLE001
            log.write(f"(Couldn't add the Endurance shortcuts: {e})\n")
    import tars_tray
    def relaunch():
        # The tray icon runs from this process, so new code (new menu items) only shows if this
        # process starts over too. Start a fresh copy, then leave.
        try:
            state.stop_others()      # CASE's brain too: the fresh copy starts him again
        except NameError:
            pass
        start_brain_in_background()
        os._exit(0)
    brain = tars_tray.Brain(log, relaunch=relaunch)
    pystray = tars_tray.ensure_pystray(log) if tray else None
    if not pystray:
        return brain.run()
    from tars_client import Tars
    state = tars_tray.TrayState(Tars(idle=True), brain, DATA)
    for key in load_settings().get("robots") or []:
        if key != "tars" and key in __import__("tars_robot").ROBOTS:
            state.toggle_robot(key)            # robots switched on last time come back on
    threading = __import__("threading")
    threading.Thread(target=brain.run, daemon=True).start()
    try:
        tars_tray.run_tray(pystray, state, brain)
    except Exception as e:  # noqa: BLE001 - no tray (no desktop session?): keep the brain going
        log.write(f"Tray icon failed ({e}); running without it.\n")
        while brain.proc is None or brain.proc.poll() is None:
            __import__("time").sleep(5)
    brain.stop()
    return 0


def open_control(wait=40.0, popen=subprocess.Popen, sleep=None):
    """The "Endurance" shortcut: the Endurance window, starting the brain (and tray)
    first if it isn't running."""
    import time as _t
    sys.path.insert(0, HERE)
    import tars_chat_app
    import tars_control
    sleep = sleep or _t.sleep
    if not tars_chat_app.serving(tars_control.CONTROL_PORT):
        if not _brain_running():
            start_brain_in_background(popen)
        waited = 0.0
        while not tars_chat_app.serving(tars_control.CONTROL_PORT) and waited < wait:
            sleep(0.5)
            waited += 0.5
    tars_control.open_window(popen)
    return 0


APP_NAME = "Endurance"


def app_shortcuts(name=APP_NAME):
    """Where the "Endurance" shortcuts go: the Start menu and the desktop."""
    start = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs",
                         name + ".lnk")
    desk = os.path.join(os.path.expanduser("~"), "Desktop")
    one = os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop")    # OneDrive moves the desktop
    desk = one if os.path.isdir(one) else desk
    return [start, os.path.join(desk, name + ".lnk")]


def rename_old_shortcuts(had_old, run=subprocess.call):
    """The window was "TARS Control" before it was Endurance. Where an old shortcut still
    stands, swap it for an Endurance one; one G deleted stays gone. First time ever: make both."""
    olds = app_shortcuts("TARS Control")
    keep = [new for old, new in zip(olds, app_shortcuts()) if not had_old or os.path.exists(old)]
    for old in olds:
        if os.path.exists(old):
            os.remove(old)
    return make_app_shortcuts(run=run, paths=keep)


def make_app_shortcuts(run=subprocess.call, force=False, paths=None):
    """Add the "Endurance" shortcuts (TARS icon) if they're missing. Returns how many were made."""
    q = lambda v: v.replace("'", "''")   # noqa: E731 - PowerShell single-quote escaping
    icon = os.path.join(HERE, "icons", "tars-icon.ico")
    made = 0
    for path in (app_shortcuts() if paths is None else paths):
        if (os.path.exists(path) and not force) or not os.path.isdir(os.path.dirname(path)):
            continue
        script = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(path)}');"
                  f"$s.TargetPath='{q(pythonw())}';"
                  f"$s.Arguments='\"{q(os.path.abspath(__file__))}\" control';"
                  f"$s.WorkingDirectory='{q(HERE)}';$s.IconLocation='{q(icon)}';"
                  f"$s.Description='Endurance: TARS and CASE';$s.Save()")
        if run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
               creationflags=0x08000000 if os.name == "nt" else 0) == 0:
            made += 1
    return made


def startup_shortcut():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu",
                        "Programs", "Startup", "TARS.lnk")


def pythonw():
    candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return candidate if os.path.exists(candidate) else sys.executable


def install_always(run=subprocess.call, popen=subprocess.Popen):
    """Start with Windows, in the background, and start now."""
    q = lambda v: v.replace("'", "''")   # noqa: E731 - PowerShell single-quote escaping
    script = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(startup_shortcut())}');"
              f"$s.TargetPath='{q(pythonw())}';"
              f"$s.Arguments='\"{q(os.path.abspath(__file__))}\" always';"
              f"$s.WorkingDirectory='{q(HERE)}';$s.WindowStyle=7;"
              f"$s.Description='TARS brain, running in the background';$s.Save()")
    if run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script]) != 0:
        print("Couldn't add TARS to Windows startup.")
        return 1
    import tars_voice
    if not tars_voice.stop_running_copy():
        pass
    flags = 0x00000008 | 0x00000200 | 0x08000000 if os.name == "nt" else 0   # detached, own group, no window
    popen([pythonw(), os.path.abspath(__file__), "always"], cwd=HERE, creationflags=flags, close_fds=True)
    print("TARS will now run in the background whenever this PC is on: he says hello when you\n"
          "switch him on, listens for \"Hey TARS\", and has his idle moments. He's started already.\n"
          f"What he's doing goes in {log_path()}")
    return 0


def remove_always():
    try:
        os.remove(startup_shortcut())
    except FileNotFoundError:
        pass
    import tars_voice
    stopped = tars_voice.stop_running_copy()
    print("TARS won't start with Windows any more." + (" The background one is stopped." if stopped else ""))
    return 0


def dream(only_if_due=False):
    """Tidy his memory now (the nightly tidy, tars_dream.py)."""
    sys.path.insert(0, HERE)
    import tars_dream
    from tars_client import Tars
    from tars_voice import Voice
    voice = Voice(Tars())
    if not voice.claude:
        print("Can't find Claude Code.")
        return 1
    d = tars_dream.Dreamer(voice.dream_ask)
    if only_if_due and not d.due():
        return 0
    if not (tars_dream.tars_memory.notes() or tars_dream.tars_memory.diary_all()):
        print("Nothing in his memory to tidy yet.")
        return 0
    print("Tidying his memory...", flush=True)
    tidied = d.dream()
    print(f"Done: {tidied}" if tidied else "Left his memory as it was (see above).")
    return 0


def catch_up_dream(popen=subprocess.Popen):
    """If last night's tidy was missed (PC off at 3 AM), do it in the background now, unless the
    always-running brain is there to do it itself."""
    try:
        sys.path.insert(0, HERE)
        import tars_dream
        if _brain_running():
            return False
        if not tars_dream.Dreamer(lambda p: (None, "unused")).due():
            return False
    except Exception:  # noqa: BLE001
        return False
    flags = 0x00000008 | 0x00000200 | 0x08000000 if os.name == "nt" else 0
    popen([pythonw(), os.path.abspath(__file__), "dream-if-due"], cwd=HERE, creationflags=flags, close_fds=True)
    return True


def _brain_running():
    import socket
    import tars_voice
    try:
        with socket.create_connection(("127.0.0.1", tars_voice.LOCK_PORT), timeout=1):
            return True
    except OSError:
        return False


def start_voice():
    sys.path.insert(0, HERE)
    import tars_voice
    return tars_voice.main([])


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    what = argv[0] if argv else "chat"
    if what == "update":
        return manual_update()
    if what == "transcript":
        return show_transcript()
    if what == "chat-quiet":
        # Older brains opened the chat this way: it's the new window now.
        open_chat_window()
        return 0
    if what == "chat-classic":
        return start_chat(greet=False)
    if what in ("dream", "dream-if-due"):
        return dream(only_if_due=what == "dream-if-due")
    if what == "always":
        return run_always()
    if what == "control":
        return open_control()
    if what == "install-always":
        return install_always()
    if what == "remove-always":
        return remove_always()
    if update() and not os.environ.get("TARS_JUST_UPDATED"):
        # Run the new code from the start, so this launch uses it.
        os.environ["TARS_JUST_UPDATED"] = "1"
        return subprocess.call([sys.executable, os.path.abspath(__file__)] + argv)
    tars_mode()
    catch_up_dream()
    if what == "voice":
        return start_voice()
    open_chat_window(force=True)     # Start TARS.bat: the chat window (it starts the brain if needed)
    return 0


if __name__ == "__main__":
    sys.exit(main())

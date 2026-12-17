"""Starts TARS on the PC, updating the code first if GitHub has something newer.

  python tars_start.py chat     what Start TARS.bat runs: Claude Code, and he says hello first
  python tars_start.py voice    what Start TARS voice.bat runs: hands-free "Hey TARS", hello first
Either way he starts in TARS mode.
  python tars_start.py update   what Update TARS.bat runs: update now, whatever's installed
  python tars_start.py dream    tidy his memory now (normally he does it once a night, ~3 AM)
  python tars_start.py always   runs him in the background for good: waits for his power to come
                                on, says hello, listens and has his idle moments, and waits again
                                when he's switched off. "Run TARS always.bat" sets it to start
                                with Windows; "Stop TARS always.bat" undoes that.

Updates only ever replace the code in this folder. His notebook, diary and idle settings
live in %USERPROFILE%\\.claude_tars and aren't touched. If GitHub can't be reached, he just
starts with what's here. To stop automatic updates, create an empty file named
no-auto-update in %USERPROFILE%\\.claude_tars.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # the folder the ZIP was extracted into
DATA = os.environ.get("TARS_DATA_DIR", os.path.join(os.path.expanduser("~"), ".claude_tars"))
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


def download(sha, fetch=None):
    if fetch:
        return fetch(ZIP_URL.format(sha=sha))
    req = urllib.request.Request(ZIP_URL.format(sha=sha), headers={"User-Agent": "claude-tars-updater"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def install(zip_bytes, root=ROOT):
    """Copy the code from a GitHub ZIP over `root`. Files that aren't in the ZIP are kept."""
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            z.extractall(tmp)
        tops = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
        if len(tops) != 1 or not os.path.isdir(os.path.join(tmp, tops[0], "brain")):
            raise ValueError("that download doesn't look like TARS")
        shutil.copytree(os.path.join(tmp, tops[0]), root, dirs_exist_ok=True)


def update(force=False, fetch=None, root=ROOT):
    """Returns True if new code was installed."""
    if not force and os.path.exists(os.path.join(DATA, "no-auto-update")):
        return False
    sha = latest_version(fetch)
    if not sha:
        print("Couldn't check for updates; starting with what's here.", flush=True)
        return False
    if sha == installed_version() and not force:
        return False
    print("Updating TARS...", flush=True)
    try:
        install(download(sha, fetch), root)
    except Exception as e:  # noqa: BLE001
        print(f"Update didn't work ({e}); starting with what's here.", flush=True)
        return False
    os.makedirs(DATA, exist_ok=True)
    with open(_version_file(), "w", encoding="utf-8") as f:
        f.write(sha + "\n")
    print("TARS is up to date.", flush=True)
    return True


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


def start_chat():
    if subprocess.call([sys.executable, os.path.join(HERE, "tars_mcp.py"), "--check"]) != 0:
        print("\nCan't reach TARS. Is it switched on and on the same Wi-Fi?")
        return 1
    claude = find_claude()
    if not claude:
        print("Can't find Claude Code. Install it first (see brain/README.md).")
        return 1
    print()
    return subprocess.call([claude, HELLO], cwd=HERE)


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


def run_always(run=subprocess.call, sleep=None, max_runs=None):
    """Keep the voice program running in the background: start it again with the new code
    after an update, and after a crash (30 s later). Stops when it's asked to stop."""
    import time
    sleep = sleep or time.sleep
    log = open_log()
    log.write(f"\n--- TARS brain starting in the background ({os.getpid()}) ---\n")
    update()
    runs = 0
    while max_runs is None or runs < max_runs:
        runs += 1
        code = run([sys.executable, os.path.join(HERE, "tars_voice.py"), "--always"],
                   cwd=HERE, stdout=log, stderr=subprocess.STDOUT,
                   creationflags=0x08000000 if os.name == "nt" else 0)
        if code == 0:
            log.write("--- stopped ---\n")
            return 0
        if code == 3:                                  # tars_voice.UPDATED_EXIT
            log.write("--- new code installed, starting it ---\n")
            continue
        log.write(f"--- voice program stopped unexpectedly (code {code}); restarting in 30 s ---\n")
        sleep(30)
    return 0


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
        update(force=True)
        return 0
    if what in ("dream", "dream-if-due"):
        return dream(only_if_due=what == "dream-if-due")
    if what == "always":
        return run_always()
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
    return start_voice() if what == "voice" else start_chat()


if __name__ == "__main__":
    sys.exit(main())

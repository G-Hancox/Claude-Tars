"""Starts TARS on the PC, updating the code first if GitHub has something newer.

  python tars_start.py chat     what Start TARS.bat runs: Claude Code, and he says hello first
  python tars_start.py voice    what Start TARS voice.bat runs: hands-free "Hey TARS", hello first
Either way he starts in TARS mode.
  python tars_start.py update   what Update TARS.bat runs: update now, whatever's installed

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
    if update() and not os.environ.get("TARS_JUST_UPDATED"):
        # Run the new code from the start, so this launch uses it.
        os.environ["TARS_JUST_UPDATED"] = "1"
        return subprocess.call([sys.executable, os.path.abspath(__file__)] + argv)
    tars_mode()
    return start_voice() if what == "voice" else start_chat()


if __name__ == "__main__":
    sys.exit(main())

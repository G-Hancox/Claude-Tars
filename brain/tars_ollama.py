"""Starting Ollama (the program his own mind runs in) again when it's been closed.

On Dec 30 something closed it, and for a day nothing brought it back: he fell back on Claude and couldn't
explore. Now, when nothing is listening at Ollama's address at all, he starts it, waits for it and loads
his mind. Not when it's only slow or busy, not in gaming mode or voice training or with his local mind
switched off, and not while Ollama is installing an update. At most TRIES_AN_HOUR times an hour for both
robots together, so if G keeps closing it, he lets it be.
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import tars_robot

STAMPS = os.environ.get("TARS_OLLAMA_FILE", tars_robot.shared("ollama-started.json"))
TRIES_AN_HOUR = 2
WAIT_S = 180                # an update it had waiting can install itself first
_starting = threading.Lock()


def program():
    path = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama app.exe")
    return path if sys.platform == "win32" and os.path.isfile(path) else None


def listening(url, timeout=6.0):       # Windows takes 2 s to refuse a closed port: with less, closed looks slow
    """True: it answered, or it's there but slow. False: nothing's there at all."""
    try:
        with urllib.request.urlopen(url + "/api/version", timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True
    except urllib.error.URLError as e:
        return not isinstance(e.reason, ConnectionRefusedError)
    except OSError as e:
        return not isinstance(e, ConnectionRefusedError)


def installing():
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return "ollamasetup" in out.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def _tries(now):
    try:
        with open(STAMPS, encoding="utf-8") as f:
            return [t for t in json.load(f) if 0 <= now - float(t) < 3600]
    except (OSError, ValueError, TypeError):
        return []


def revive(url, then=None, wait_s=WAIT_S, sleep=time.sleep):
    """Start it in the background if it's really gone, then call then(). True if he's on it. The caller
    checks first that his local mind is meant to be on."""
    if os.environ.get("TARS_OLLAMA_START") == "0" or not url.startswith(("http://127.0.0.1", "http://localhost")):
        return False
    exe = program()
    if not exe or not _starting.acquire(blocking=False):
        return bool(exe)                       # already starting it (or it isn't installed here)

    def go():
        try:
            if listening(url):
                return then() if then else None
            now = time.time()
            tries = _tries(now)
            if installing():
                print("(Ollama is installing its update: waiting for it)", flush=True)
            elif tries and now - max(tries) < WAIT_S:
                pass                                 # the other robot's just started it
            elif len(tries) >= TRIES_AN_HOUR:
                print("(Ollama keeps getting closed: leaving it closed for now)", flush=True)
                return None
            else:
                os.makedirs(os.path.dirname(STAMPS) or ".", exist_ok=True)
                with open(STAMPS, "w", encoding="utf-8") as f:
                    json.dump(tries + [now], f)
                print("(Ollama was closed: starting it again)", flush=True)
                os.startfile(exe)                    # as if double-clicked, so it isn't tied to him
            for _ in range(int(wait_s / 2)):
                sleep(2)
                if listening(url):
                    return then() if then else None
            print("(Ollama didn't come back)", flush=True)
        except Exception as e:  # noqa: BLE001 - he carries on with Claude, as before
            print(f"(couldn't start Ollama: {e!r})", flush=True)
        finally:
            _starting.release()
    threading.Thread(target=go, daemon=True).start()
    return True

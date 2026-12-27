"""TARS in the Windows tray: the always-running brain's icon, with his controls in its menu.

The little light on the icon shows how he is: green awake, blue asleep, grey switched off.
Right-click (or left-click) it for:
  Talk to TARS (chat window) · Endurance (all of this, as a window) · Show transcript · Classic chat (Claude Code) · Open the phone page
  Sleep / Wake up · Update TARS's body (restarts him) · Shut TARS down...
  Idle moments on/off · Open the chat when he's switched on · Tidy his memory now
  Update everything now (PC and TARS) · Restart the PC brain
  Open the log · Open his memory folder · Quit until next login

Started by tars_start.py always (Run TARS always.bat). Needs the pystray package, which is
installed for you the first time if it's missing; without it, the brain runs with no icon.
"""
import importlib
import os
import subprocess
import sys
import threading
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
POLL_S = 15
LIGHTS = {"awake": (80, 220, 120), "asleep": (90, 150, 255), "off": (140, 140, 140),
          "starting": (255, 200, 60)}


class Brain:
    """Keeps the voice program (tars_voice.py --always) running, and lets the tray restart or
    stop it."""

    def __init__(self, log, popen=subprocess.Popen, sleep=time.sleep, on_exit=None, relaunch=None,
                 robot="tars", url=None):
        self.log = log
        self.robot = robot          # which robot this brain is for (tars_robot.py)
        self.url = url              # his Pi, if not the default
        self.relaunch = relaunch    # after an update: start the whole thing (tray too) afresh
        self.popen = popen
        self.sleep = sleep
        self.on_exit = on_exit
        self.proc = None
        self._restart = False
        self._stopping = False

    def run(self, max_runs=None):
        runs, already = 0, 0
        while not self._stopping and (max_runs is None or runs < max_runs):
            runs += 1
            env = {**os.environ, "TARS_ROBOT": self.robot}
            if self.url:
                env["TARS_URL"] = self.url
            self.proc = self.popen([sys.executable, os.path.join(HERE, "tars_voice.py"), "--always"],
                                   cwd=HERE, stdout=self.log, stderr=subprocess.STDOUT,
                                   creationflags=NO_WINDOW, env=env)
            code = self.proc.wait()
            if self._stopping:
                break
            if self._restart:
                self._restart = False
                self.log.write("--- restarting the brain ---\n")
                continue
            if code == 0:                              # asked to quit (Stop TARS always.bat)
                break
            if code == 4:                              # tars_voice.ALREADY_EXIT: an old copy
                already += 1                           # still has his lock: ask it to go
                if self._ask_old_copy_to_quit():       # straight away, then try again soon
                    self.log.write("--- an old copy was still running: asked it to quit ---\n")
                    self.sleep(3)
                else:
                    self.log.write("--- the old copy is still closing; trying again in 10 s ---\n")
                    self.sleep(10)
                continue
            if code == 3:                              # tars_voice.UPDATED_EXIT
                if self.relaunch:
                    self.log.write("--- new code installed: restarting everything, tray icon too ---\n")
                    self.log.flush()
                    self.relaunch()
                    return 0
                self.log.write("--- new code installed, starting it ---\n")
                continue
            self.log.write(f"--- voice program stopped unexpectedly (code {code}); restarting in 30 s ---\n")
            self.sleep(30)
        self.finished = True
        self.log.write("--- stopped ---\n")
        if self.on_exit:
            self.on_exit()
        return 0

    def restart(self):
        self._restart = True
        self._kill()

    def stop(self):
        self._stopping = True
        self._kill()

    def _kill(self):
        if self.proc and self.proc.poll() is None:
            if os.name == "nt":
                # A venv's pythonw.exe is a small launcher that runs the real Python as its
                # child; terminate() only ends the launcher and leaves the brain running (and
                # holding his lock, so the next copy can't start). Take the whole tree.
                try:
                    subprocess.call(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=NO_WINDOW)
                except OSError:
                    pass
            if self.proc.poll() is None:
                self.proc.terminate()

    def _ask_old_copy_to_quit(self):
        """A copy left behind by an earlier tray still has his lock: ask it to quit (the lock
        port understands "quit"), so this tray's copy can take over."""
        import socket
        import tars_robot
        try:
            with socket.create_connection(("127.0.0.1", tars_robot.ROBOTS[self.robot]["lock_port"]),
                                          timeout=3) as c:
                c.sendall(b"quit")
            return True
        except OSError:
            return False


def start_robot(key):
    """Start another robot's brain in the background, logging to his own folder."""
    import tars_robot
    import tars_start
    folder = os.path.join(os.path.expanduser("~"), tars_robot.ROBOTS[key]["folder"])
    os.makedirs(folder, exist_ok=True)
    log = open(os.path.join(folder, "brain.log"), "a", encoding="utf-8", buffering=1)
    url = tars_start.load_settings().get(f"{key}_url") or None
    b = Brain(log, robot=key, url=url)
    threading.Thread(target=b.run, daemon=True).start()
    return b


def ensure_pystray(log):
    """Import pystray, installing it for this user the first time if it's missing."""
    try:
        return importlib.import_module("pystray")
    except ImportError:
        pass
    log.write("Installing the tray icon package (pystray), once...\n")
    subprocess.call([sys.executable, "-m", "pip", "install", "--user", "--quiet", "pystray", "pillow"],
                    stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    import site
    user_site = site.getusersitepackages()
    if user_site not in sys.path:
        sys.path.append(user_site)
    importlib.invalidate_caches()
    try:
        return importlib.import_module("pystray")
    except ImportError as e:
        log.write(f"No tray icon ({e}); the brain runs without one.\n")
        return None


def ask_text(title, prompt):
    """A small box asking for a line of text. The text, or None if cancelled."""
    try:
        import tkinter
        from tkinter import simpledialog
    except ImportError:
        return None
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        got = simpledialog.askstring(title, prompt, parent=root)
    finally:
        root.destroy()
    return " ".join(got.split()) if got else None


def confirm(question, title="TARS"):
    """A Yes/No box. True for Yes. (Windows only; elsewhere, yes.)"""
    if os.name != "nt":
        return True
    import ctypes
    return ctypes.windll.user32.MessageBoxW(0, question, title, 0x04 | 0x20 | 0x40000) == 6


def _mind_line():
    try:
        import tars_mind
        st = tars_mind.status()
        return f"{st['usable']} of {st['needed']}" + (" (ready)" if st["ready"] else "")
    except Exception:  # noqa: BLE001
        return "?"


class TrayState:
    """What the tray knows about TARS, refreshed in the background, and its actions."""

    def __init__(self, tars, brain, data_dir, launch=None, open_path=None):
        self.tars = tars              # a Tars client with idle=True: polling isn't "using" him
        self.brain = brain
        self.data_dir = data_dir
        self.launch = launch or (lambda args: subprocess.Popen(args, cwd=HERE, creationflags=NO_WINDOW))
        self.open_path = open_path or (os.startfile if os.name == "nt" else (lambda p: None))
        self.power = "starting"       # awake, asleep, off
        self.mode = None
        self.message = None           # a short note after an action

    # -- reading his state ---------------------------------------------------------------------
    def refresh(self):
        from tars_client import TarsError
        try:
            st = self.tars.status()
            self.power = "asleep" if st.get("asleep") else "awake"
            self.mode = (st.get("persona") or {}).get("mode") or self.tars.persona().get("mode")
        except TarsError:
            self.power, self.mode = "off", None
        return self.power

    def status_text(self):
        words = {"awake": "TARS is on", "asleep": "TARS is asleep", "off": "TARS is switched off",
                 "starting": "Checking on TARS..."}[self.power]
        if self.mode and self.power != "off":
            words += f" · {'TARS' if self.mode == 'tars' else 'Claude'} mode"
        return words + (f" · {self.message}" if self.message else "")

    @property
    def on(self):
        return self.power in ("awake", "asleep")

    # -- actions -------------------------------------------------------------------------------
    def _try(self, what, fn):
        from tars_client import TarsError
        try:
            fn()
            self.message = what
        except TarsError as e:
            self.message = f"couldn't: {e}"

    def chat(self):
        import tars_start
        if not tars_start.open_chat_window():
            self.message = "the chat window's already open"

    def control_center(self):
        """Everything in this menu, as an app window. Closing it leaves everything running."""
        import tars_control
        tars_control.open_window()

    def classic_chat(self):
        import tars_start
        tars_start.open_classic_chat()

    def transcript(self):
        import tars_start
        if not tars_start.open_transcript_window():
            self.message = "the transcript's already open"

    def chat_on_power_on(self):
        import tars_start
        return bool(tars_start.load_settings()["open_chat_on_power_on"])

    def toggle_chat_on_power_on(self):
        import tars_start
        on = not self.chat_on_power_on()
        tars_start.save_settings({"open_chat_on_power_on": on})
        self.message = "chat window " + ("opens" if on else "won't open") + " when he's switched on"

    def phone_page(self):
        webbrowser.open(self.tars.url)

    def sleep(self):
        self._try("asleep", self.tars.sleep)
        self.refresh()

    def wake(self):
        self._try("awake", self.tars.wake)
        self.refresh()

    def restart_tars(self):
        self._try("restarting to update", self.tars.restart)

    def shut_down(self, ask=confirm):
        if ask("Shut TARS down? Someone will have to switch him back on by hand."):
            self._try("shutting down", self.tars.shutdown)

    def reboot_pi(self, ask=confirm):
        """Reboot the whole Pi: for a camera or sound card that's stopped answering."""
        if ask("Reboot TARS's Pi?\n\nHe'll be gone for about a minute, then come back on his own."):
            self._try("rebooting the Pi (back in about a minute)", self.tars.reboot)

    def recalibrate_sensors(self, ask=confirm):
        """After the tilt or floor sensor is moved or remounted, or if he thinks he's fallen
        over when he hasn't."""
        if ask("Recalibrate TARS's sensors?\n\nFirst stand him upright on a flat floor, standing "
               "still, with nothing just in front of him. Then press Yes."):
            self._try("sensors recalibrated", self.tars.calibrate_sensors)

    # CASE's body: the same controls as TARS's, through his own Pi (once he has one).
    def body(self, key):
        """The Pi of a robot: TARS's is the tray's own; another's comes from his settings."""
        if key == "tars":
            return self.tars
        import tars_start
        from tars_client import Tars
        return Tars(tars_start.load_settings().get(f"{key}_url") or f"http://{key}.local:8080")

    def body_action(self, key, what, ask=confirm):
        """sleep, wake, update, reboot, shutdown or recalibrate, for any robot's body."""
        if key == "tars":
            return {"sleep": self.sleep, "wake": self.wake, "update": self.restart_tars,
                    "reboot": lambda: self.reboot_pi(ask=ask),
                    "shutdown": lambda: self.shut_down(ask=ask),
                    "recalibrate": lambda: self.recalibrate_sensors(ask=ask)}[what]()
        import tars_robot
        name = tars_robot.ROBOTS[key]["name"]
        b = self.body(key)
        steps = {"sleep": ("asleep", b.sleep, None), "wake": ("awake", b.wake, None),
                 "update": ("restarting to update", b.restart, None),
                 "reboot": ("rebooting the Pi (back in about a minute)", b.reboot,
                            f"Reboot {name}'s Pi?\n\nHe'll be gone for about a minute, then come back on his own."),
                 "shutdown": ("shutting down", b.shutdown,
                              f"Shut {name} down? Someone will have to switch him back on by hand."),
                 "recalibrate": ("sensors recalibrated", b.calibrate_sensors,
                                 f"Recalibrate {name}'s sensors?\n\nFirst stand him upright on a flat floor, "
                                 "standing still, with nothing just in front of him. Then press Yes.")}
        done, fn, question = steps[what]
        if question and not ask(question):
            return
        self._try(f"{name}: {done}", fn)

    # The trained voice on his body: send it over, switch, or go back. The community voice
    # stays on the Pi, so going back is always one click.
    def put_trained_voice_on_body(self, key="tars"):
        import tars_pc_voice
        import tars_robot
        from tars_client import TarsError
        path, kind = tars_pc_voice.model_for(key)
        name = tars_robot.ROBOTS[key]["name"]
        if kind != "trained":
            self.message = f"no trained voice for {name} yet: it's made when his voice training finishes"
            return
        body = self.body(key)
        try:
            self.message = f"sending {name}'s trained voice to his body..."
            for src, dst in ((path, "TARS-trained.onnx"), (path + ".json", "TARS-trained.onnx.json")):
                with open(src, "rb") as f:
                    body.upload_voice(dst, f.read())
            tune = os.path.join(os.path.dirname(path), "trained-voice.json")
            if os.path.isfile(tune):                # what was tuned by ear goes along
                with open(tune, "rb") as fh:
                    body.upload_voice("trained-voice.json", fh.read())
            import tars_hesitations                 # his real "hmm"s go along, if made
            for f in tars_hesitations.files(key):
                with open(os.path.join(tars_hesitations.out_dir(key), f), "rb") as fh:
                    body.upload_voice("hesitations/" + f, fh.read())
            body.use_voice("trained")
            self.message = f"{name} is using his trained voice (restarting to load it)"
        except (OSError, TarsError) as e:
            self.message = f"couldn't: {e}"

    def find_thinking_sounds(self, key="tars"):
        """Cut his real "hmm", "um" and "uh" out of his recordings (tars_hesitations.py)."""
        import tars_hesitations
        if getattr(self, "_finding_sounds", False):
            self.message = "already listening for thinking sounds"
            return
        self._finding_sounds = True

        def tell(msg):
            stage = "done" if msg.startswith("done") else "error" if msg.startswith("couldn't") else "working"
            self.message = f"Thinking sounds: {msg}"
            self.job = {"panel": "voice", "robot": key, "stage": stage, "text": self.message}
            try:
                self.brain.log.write(f"(thinking sounds) {msg}\n")
            except Exception:  # noqa: BLE001
                pass
        try:
            tell("starting: loading Whisper...")
            n = tars_hesitations.harvest(key, progress=tell)
            if n:
                tell(f"done: {n} saved. Press 'Hear thinking sounds'; 'Use trained on body' sends them too")
            else:
                tell("done, but none clean enough were found")
        except Exception as e:  # noqa: BLE001
            tell(f"couldn't: {e}")
        finally:
            self._finding_sounds = False

    def fix_clip_endings(self, key="tars"):
        """Re-cut the training clips so each one lets its last sound finish, then export them
        for training (only the recordings set to train on, if any are set)."""
        import tars_voice_prep as vp

        def tell(msg, stage="working"):
            self.message = f"Clip endings: {msg}"
            self.job = {"panel": "voice", "robot": key, "stage": stage, "text": self.message}
        try:
            tell("re-cutting from the original recordings...")
            only = vp.load(key).get("train_sources") or None
            n = vp.recut(key, only, progress=tell)
            out = vp.export(key)
            tell(f"done: {n} clips re-cut, {out['clips']} ({out['minutes']} min) ready. "
                 "Start a fresh training to use them", "done")
        except Exception as e:  # noqa: BLE001
            tell(f"couldn't: {e}", "error")

    def body_voice(self, key, which):
        """Switch his body between "trained" and "community" (both already on the Pi)."""
        self._try(f"{key.upper()}: {which} voice (restarting to load it)",
                  lambda: self.body(key).use_voice(which))

    def hear_voice(self, which, key="tars"):
        """Play the same line on the PC in the trained or the community voice, to compare."""
        import tars_pc_voice
        try:
            tars_pc_voice.play(tars_pc_voice.compare(which, robot=key))
            self.message = f"played the {which} voice"
        except Exception as e:  # noqa: BLE001
            self.message = f"couldn't: {e}"

    def idle_enabled(self):
        import tars_idle
        return bool(tars_idle.load_settings()["enabled"])

    def toggle_idle(self):
        import tars_idle
        s = tars_idle.load_settings()
        s["enabled"] = not s["enabled"]
        tars_idle.save_settings(s)
        self.message = "idle moments " + ("on" if s["enabled"] else "off")

    def tidy_memory(self):
        self.launch([sys.executable, os.path.join(HERE, "tars_start.py"), "dream"])
        self.message = "tidying his memory"

    def update_brain(self):
        """The update window, with its progress bar; it restarts the brain if there's new code,
        then restarts TARS's body, which pulls its own update as it starts."""
        import tars_start
        self.launch([tars_start.pythonw(), os.path.join(HERE, "tars_start.py"), "update"])
        self.message = "updating"

    def restart_brain(self):
        self.brain.restart()
        self.message = "PC brain restarted"

    # -- people (voice and face) and gaming mode go through the running brain -------------------
    def _brain(self, body):
        import json as _json
        import urllib.request
        import tars_chat_app
        req = urllib.request.Request(f"http://127.0.0.1:{tars_chat_app.PORT}/api/action",
                                     data=_json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                out = _json.loads(r.read())
        except OSError:
            self.message = "the PC brain isn't running"
            return None
        self.message = out.get("message") or ("done" if out.get("ok") else out.get("error"))
        return out

    def people_names(self):
        import tars_people
        return list(tars_people.known())

    def learn(self, what, person="G"):
        if self.power == "off":
            self.message = "switch TARS on first"
            return
        self._brain({"name": "learn", "person": person, "what": what})

    def people_list(self):
        """Who's in the People menu: G first (always, even before he's learned, and by whatever
        name he goes by), then the rest."""
        import tars_people
        me = tars_people.owner()
        return [me] + [n for n in self.people_names() if n.lower() != me.lower()]

    def relearn(self, name, what, agree=None):
        """Relearn one person's voice or face. Anyone but G has to be there and OK with it."""
        agree = agree or confirm
        import tars_people
        if name.lower() != tars_people.owner().lower() and not agree(
                f"Only with {name}'s OK, and with {name} in front of TARS now.\n\n"
                f"Relearn {name}'s {what}?"):
            return
        self.learn(what, name)

    def learn_someone_new(self, ask=None, agree=None):
        ask = ask or ask_text
        agree = agree or confirm
        name = ask("Learn someone new", "Their name (as TARS should call them):")
        if not name:
            return
        if not agree(f"Only with {name}'s OK, and with {name} sitting in front of TARS now.\n\n"
                     f"TARS will learn {name}'s voice, then face (about two minutes). Go ahead?"):
            return
        self.learn("voice", name)
        self.learn("face", name)

    def rename_someone(self, name, ask=None):
        ask = ask or ask_text
        new = ask("Rename", f"What should TARS call {name} from now on?")
        if new and new != name:
            self._brain({"name": "rename", "person": name, "what": new})

    def forget_someone(self, name, ask=None):
        ask = ask or confirm
        if ask(f"Forget {name}'s voice and face? They'd have to be learned again."):
            self._brain({"name": "forget", "person": name, "what": "both"})

    # -- which robots run --------------------------------------------------------------------
    others = None                     # {"case": Brain}: brains besides TARS's, started from here

    def robot_on(self, key):
        if key == "tars":
            return True               # his brain is the tray's own; it always runs
        b = (self.others or {}).get(key)
        return bool(b and not b._stopping and not getattr(b, "finished", False))

    def toggle_robot(self, key, start=None, save=None):
        """Switch a second robot's brain on or off (CASE). Remembered for next time."""
        import tars_start
        self.others = self.others or {}
        save = save or tars_start.save_settings
        names = list(tars_start.load_settings().get("robots") or ["tars"])
        if not self.robot_on(key):
            self.others.pop(key, None)            # one that stopped by itself: start afresh
        if self.robot_on(key):
            self.others.pop(key).stop()
            names = [n for n in names if n != key]
            self.message = f"{key.upper()}'s brain stopped"
        else:
            self.others[key] = (start or start_robot)(key)
            names = names + [key] if key not in names else names
            self.message = f"{key.upper()}'s brain started"
        save({"robots": names})
        try:                                   # so a robot that "switched himself off" can be traced
            self.brain.log.write(f"--- {self.message} (robots to start next time: {', '.join(names)}) ---\n")
        except Exception:  # noqa: BLE001
            pass

    def chat_with(self, key):
        """A robot's own chat window (each has his own until they share one)."""
        import tars_chat_app
        import tars_robot
        port = tars_robot.ROBOTS[key]["chat_port"]
        if not tars_chat_app.serving(port):
            self.message = f"{key.upper()}'s brain isn't answering yet"
            return
        tars_chat_app.open_window(port=port)

    def mind_train(self, robot="tars"):
        """Gather his examples into a training set, then train his own mind in WSL overnight."""
        import tars_mind
        n = len(tars_mind.usable_items())
        if n < 30:
            self.message = f"only {n} usable examples so far: not enough to learn from yet"
            return
        tars_mind.export()
        self.voice_job("mind_train/train.sh", robot)

    def mind_judge(self):
        import threading
        import tars_mind

        def go():
            self.message = tars_mind.judge()
        threading.Thread(target=go, daemon=True).start()
        self.message = "judging his own mind against the stock one (a few minutes)"

    def mind_stock(self):
        import tars_mind
        tars_mind.use_stock()
        self.message = "back on the stock mind"

    def sight_page(self):
        """The Sight page: name his pictures, then train his own network on them."""
        import tars_chat_app
        if not tars_chat_app.serving(tars_chat_app.PORT):
            self.message = "the PC brain isn't running"
            return
        import webbrowser
        webbrowser.open(tars_chat_app.url(tars_chat_app.PORT) + "sight")
        self.message = "sight page opened"

    def voice_training(self, robot="case"):
        """The page for getting a voice's clips ready: drop folder, prepare, review, export."""
        import tars_chat_app
        if not tars_chat_app.serving(tars_chat_app.PORT):
            self.message = "the PC brain isn't running"
            return
        import webbrowser
        webbrowser.open(tars_chat_app.url(tars_chat_app.PORT) + f"voice?robot={robot}")
        self.message = "voice training page opened"

    def voice_job(self, script, *args):
        """Run a voice-training script (brain\\voice_train) in WSL, in its own console window so
        G can watch it and close it to stop."""
        import shutil
        import subprocess
        def tell(msg):
            self.message = msg
            try:                                   # say it where G will see it
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, msg, "Voice training", 0x40)
            except Exception:  # noqa: BLE001
                pass
        if os.name != "nt" or not shutil.which("wsl.exe"):
            tell("Voice training needs WSL: in PowerShell (as admin) run  wsl --install  and restart.")
            return
        hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # no flashing consoles
        try:
            raw = subprocess.run(["wsl.exe", "-l", "-q"], capture_output=True, timeout=20,
                                 creationflags=hidden).stdout
            names = [n.strip() for n in raw.decode("utf-16-le", errors="ignore").replace("\x00", "").splitlines()
                     if n.strip()]
            # Docker Desktop adds its own tiny Linux (docker-desktop), often as the default: it has
            # no bash, so always pick a real one (Ubuntu first).
            real = [n for n in names if not n.lower().startswith("docker")]
            distro = next((n for n in real if "ubuntu" in n.lower()), real[0] if real else None)
            if not distro:
                tell("WSL has no Ubuntu yet: in PowerShell (as admin) run  wsl --install -d Ubuntu  , "
                     "then open Ubuntu once to set a username and password.")
                return
            win = os.path.join(HERE, *(script.split("/") if "/" in script else ("voice_train", script)))
            lin = subprocess.run(["wsl.exe", "-d", distro, "-e", "wslpath", "-a", win.replace("\\", "/")],
                                 capture_output=True, text=True, timeout=30, creationflags=hidden).stdout.strip()
        except Exception as e:  # noqa: BLE001
            tell(f"Couldn't start WSL: {e}")
            return
        if not lin:
            tell(f"Couldn't find the voice training scripts from WSL ({distro}). Looked for: {win}")
            return
        title = {"setup.sh": "Voice training setup", "train.sh": "Voice training",
                 "export.sh": "Making the voice", "wake.sh": "Wake word training",
                 "mind_train/setup.sh": "Mind training setup",
                 "mind_train/train.sh": "Training his own mind"}[script]
        # A .bat in the robot's folder runs it in a window that stays open afterwards (cmd /k),
        # so G sees how it went. No nested quoting for cmd, start and wsl to garble.
        import tars_robot
        bat = os.path.join(tars_robot.SHARED, "voice-training-run.bat")
        with open(bat, "w", encoding="ascii", errors="replace", newline="") as f:   # exactly \r\n
            f.write("@echo off\r\n"
                    f"title {title}\r\n"
                    f'wsl.exe -d {distro} -e bash "{lin}" {" ".join(args)}\r\n'
                    "echo.\r\necho Finished. You can close this window.\r\n")
        subprocess.Popen(["cmd.exe", "/c", "start", "", "cmd.exe", "/k", bat])
        self.message = f"{title.lower()} started in its own window"

    def stop_others(self):
        for b in (self.others or {}).values():
            b.stop()

    def gaming(self):
        import tars_gaming
        return tars_gaming.is_on()

    def toggle_gaming(self):
        self._brain({"name": "gaming"})

    def open_log(self):
        self.open_path(os.path.join(self.data_dir, "brain.log"))

    def open_memory(self):
        self.open_path(self.data_dir)


def icon_image(power):
    """The tray picture with his status light in the corner."""
    from PIL import Image, ImageDraw
    im = Image.open(os.path.join(HERE, "icons", "tars-tray.png")).convert("RGBA")
    w = im.width
    d = ImageDraw.Draw(im)
    r = w * 0.17
    cx = cy = w - r - w * 0.04
    d.ellipse([cx - r - w * 0.03, cy - r - w * 0.03, cx + r + w * 0.03, cy + r + w * 0.03], fill=(20, 24, 30, 255))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=LIGHTS.get(power, LIGHTS["off"]) + (255,))
    return im


UPDATE_CHECK_S = 2 * 3600


def check_for_update(state, latest=None, installed=None):
    """Newer code on GitHub than what's running? Sets state.update_ready, and returns the
    version only the first time it's seen (so the pop-up comes once per update)."""
    import tars_start
    sha = (latest or tars_start.latest_version)()
    have = (installed or tars_start.installed_version)()
    if not sha or not have or sha == have:
        state.update_ready = None
        return None
    first = getattr(state, "update_ready", None) != sha
    state.update_ready = sha
    return sha if first else None


def run_tray(pystray, state, brain):
    Item, Menu = pystray.MenuItem, pystray.Menu

    def act(fn):
        def run(icon, item):
            threading.Thread(target=lambda: (fn(), redraw(icon)), daemon=True).start()
        return run

    def redraw(icon):
        icon.icon = icon_image(state.power)
        icon.title = state.status_text()[:120]
        icon.update_menu()

    def people_items():
        def person_menu(name):
            return Menu(
                Item("Relearn voice", act(lambda: state.relearn(name, "voice"))),
                Item("Relearn face", act(lambda: state.relearn(name, "face"))),
                Item("Rename...", act(lambda: state.rename_someone(name)),
                     enabled=lambda item: name in state.people_names()),
                Menu.SEPARATOR,
                Item(f"Forget {name}...", act(lambda: state.forget_someone(name)),
                     enabled=lambda item: name in state.people_names()))
        items = [Item(n, person_menu(n)) for n in state.people_list()]
        return items + [Menu.SEPARATOR, Item("Learn someone new...", act(state.learn_someone_new))]

    menu = Menu(
        Item(lambda item: state.status_text(), None, enabled=False),
        Item("★ New update ready: install it now", act(state.update_brain),
             visible=lambda item: bool(getattr(state, "update_ready", None))),
        Menu.SEPARATOR,
        Item("Talk to TARS (chat window)", act(state.chat), default=True),
        Item("Endurance (everything here, as a window)", act(state.control_center)),
        Item("Show transcript (plain window)", act(state.transcript)),
        Item("Classic chat (Claude Code)", act(state.classic_chat)),
        Item("Open the phone page", act(state.phone_page), enabled=lambda item: state.on),
        Menu.SEPARATOR,
        Item("Sleep", act(state.sleep), enabled=lambda item: state.power == "awake"),
        Item("Wake up", act(state.wake), enabled=lambda item: state.power == "asleep"),
        Item("Update TARS's body (restarts him)", act(state.restart_tars), enabled=lambda item: state.on),
        Item("Reboot TARS's Pi...", act(state.reboot_pi), enabled=lambda item: state.on),
        Item("Shut TARS down...", act(state.shut_down), enabled=lambda item: state.on),
        Item("Recalibrate sensors...", act(state.recalibrate_sensors), enabled=lambda item: state.on),
        Menu.SEPARATOR,
        Item("Idle moments", act(state.toggle_idle), checked=lambda item: state.idle_enabled()),
        Item("Open the chat when he's switched on", act(state.toggle_chat_on_power_on),
             checked=lambda item: state.chat_on_power_on()),
        Item("Tidy his memory now", act(state.tidy_memory)),
        Item("Gaming mode (frees the graphics card)", act(state.toggle_gaming),
             checked=lambda item: state.gaming()),
        Item("People", Menu(lambda: people_items())),
        Item("Robots", Menu(
            Item("TARS (always on)", None, checked=lambda item: True, enabled=False),
            Item("CASE", act(lambda: state.toggle_robot("case")),
                 checked=lambda item: state.robot_on("case")),
            Item("Talk to CASE (chat window)", act(lambda: state.chat_with("case")),
                 enabled=lambda item: state.robot_on("case")),
            Item("CASE's body", Menu(
                Item("Sleep", act(lambda: state.body_action("case", "sleep"))),
                Item("Wake up", act(lambda: state.body_action("case", "wake"))),
                Item("Update CASE's body (restarts him)", act(lambda: state.body_action("case", "update"))),
                Item("Reboot CASE's Pi...", act(lambda: state.body_action("case", "reboot"))),
                Item("Shut CASE down...", act(lambda: state.body_action("case", "shutdown"))),
                Item("Recalibrate CASE's sensors...", act(lambda: state.body_action("case", "recalibrate")))),
                 enabled=lambda item: state.robot_on("case")),
            Menu.SEPARATOR,
            Item("Sight (teach him what he sees)...", act(lambda: state.sight_page())),
            Item("His own mind", Menu(
                Item(lambda item: "Examples: " + _mind_line(), None, enabled=False),
                Item("Train my own mind (overnight)...", act(lambda: state.mind_train("tars"))),
                Item("Judge it now", act(lambda: state.mind_judge())),
                Item("Back to the stock mind", act(lambda: state.mind_stock())),
                Menu.SEPARATOR,
                Item("Set up mind training (one time)...", act(lambda: state.voice_job("mind_train/setup.sh"))))),
            Item("Voice training", Menu(
                Item("CASE's clips (drop, review, export)...", act(lambda: state.voice_training("case"))),
                Item("TARS's clips (to retrain him)...", act(lambda: state.voice_training("tars"))),
                Menu.SEPARATOR,
                Item("Set up voice training (one time)...", act(lambda: state.voice_job("setup.sh"))),
                Item("Train CASE's voice (overnight)...", act(lambda: state.voice_job("train.sh", "case"))),
                Item("Make CASE's voice from training so far", act(lambda: state.voice_job("export.sh", "case"))),
                Item("Train TARS's voice (overnight)...", act(lambda: state.voice_job("train.sh", "tars"))),
                Item("Make TARS's voice from training so far", act(lambda: state.voice_job("export.sh", "tars"))),
                Item("Find TARS's thinking sounds (hmm, um, uh)", act(lambda: threading.Thread(
                    target=state.find_thinking_sounds, args=("tars",), daemon=True).start())),
                Menu.SEPARATOR,
                Item("Put TARS's trained voice on his body", act(lambda: state.put_trained_voice_on_body("tars")),
                     enabled=lambda item: state.on),
                Item("TARS back to his community voice", act(lambda: state.body_voice("tars", "community")),
                     enabled=lambda item: state.on))))),
        Menu.SEPARATOR,
        Item("Update everything now (PC and TARS)", act(state.update_brain)),
        Item("Restart the PC brain", act(state.restart_brain)),
        Item("Open the log", act(state.open_log)),
        Item("Open his memory folder", act(state.open_memory)),
        Menu.SEPARATOR,
        Item("Quit until next login", lambda icon, item: (brain.stop(), icon.stop())),
    )
    import tars_start
    import tars_control
    tars_control.start(state)               # the Control Center window's server
    icon = pystray.Icon("TARS", icon_image("starting"), f"TARS {tars_start.version_name() or ''}".strip(), menu)

    import tars_builder                      # builder access: shut at every start
    def builder_notice(msg):
        try:
            icon.notify(msg, "Builder access")
        except Exception:  # noqa: BLE001
            pass
    state.builder = tars_builder.Door(notify=builder_notice)
    state.builder.reset()
    state.builder.watch(tars_builder.make_runner())

    def poll():
        last = None
        while True:
            state.refresh()
            if state.power != last:
                state.message = None
                last = state.power
            try:
                redraw(icon)
            except Exception:  # noqa: BLE001 - the icon may not be up yet
                pass
            time.sleep(POLL_S)
    threading.Thread(target=poll, daemon=True).start()

    def nudge():
        # Every couple of hours: is there newer code on GitHub? Then say so, once per version.
        time.sleep(120)
        while True:
            sha = check_for_update(state)
            if sha:
                try:
                    icon.notify("New code for TARS is ready. Tray → \"New update ready\", or Update "
                                "everything now in Endurance.", "TARS update")
                    redraw(icon)
                except Exception:  # noqa: BLE001 - notifications off: the menu item still shows
                    pass
            time.sleep(UPDATE_CHECK_S)
    threading.Thread(target=nudge, daemon=True).start()
    brain.on_exit = icon.stop      # Stop TARS always.bat also takes the icon away
    icon.run()

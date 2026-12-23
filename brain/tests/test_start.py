"""Automatic updates on start: only when GitHub has something new, never touching his memory."""
import io
import os
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tars_start  # noqa: E402


def make_zip(files, top="Claude-Tars-abc123"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(f"{top}/{name}", text)
    return buf.getvalue()


class FakeGitHub:
    def __init__(self, sha, zip_bytes=None, offline=False):
        self.sha, self.zip, self.offline, self.calls = sha, zip_bytes, offline, []

    def __call__(self, url):
        self.calls.append(url)
        if self.offline:
            raise OSError("no internet")
        return self.sha if "api.github.com" in url else self.zip


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()                    # the folder G extracted the ZIP into
        os.makedirs(os.path.join(self.root, "brain"))
        with open(os.path.join(self.root, "brain", "tars_voice.py"), "w") as f:
            f.write("old")
        with open(os.path.join(self.root, "brain", "memory.md"), "w") as f:
            f.write("an old notebook that must survive")
        tars_start.DATA = tempfile.mkdtemp()             # his user folder
        self.new = make_zip({"brain/tars_voice.py": "new", "brain/tars_idle.py": "added",
                             "pi/tars/server.py": "pi code"})

    def read(self, *parts):
        with open(os.path.join(self.root, *parts)) as f:
            return f.read()

    def test_updates_when_github_has_something_new(self):
        gh = FakeGitHub("abc123", self.new)
        self.assertTrue(tars_start.update(fetch=gh, root=self.root))
        self.assertEqual(self.read("brain", "tars_voice.py"), "new")
        self.assertEqual(self.read("brain", "tars_idle.py"), "added")
        self.assertEqual(self.read("brain", "memory.md"), "an old notebook that must survive")
        self.assertEqual(tars_start.installed_version(), "abc123")
        self.assertIn("abc123.zip", gh.calls[-1])           # the exact version it checked

    def test_does_nothing_when_already_up_to_date(self):
        tars_start.update(fetch=FakeGitHub("abc123", self.new), root=self.root)
        gh = FakeGitHub("abc123", self.new)
        self.assertFalse(tars_start.update(fetch=gh, root=self.root))
        self.assertEqual(len(gh.calls), 1)                   # only the quick check, no download

    def test_offline_starts_with_what_is_there(self):
        self.assertFalse(tars_start.update(fetch=FakeGitHub("x", offline=True), root=self.root))
        self.assertEqual(self.read("brain", "tars_voice.py"), "old")

    def test_a_bad_download_changes_nothing(self):
        bad = make_zip({"README.md": "not TARS"})
        self.assertFalse(tars_start.update(fetch=FakeGitHub("def456", bad), root=self.root))
        self.assertEqual(self.read("brain", "tars_voice.py"), "old")
        self.assertEqual(tars_start.installed_version(), "")

    def test_can_be_switched_off_but_update_bat_still_works(self):
        open(os.path.join(tars_start.DATA, "no-auto-update"), "w").close()
        gh = FakeGitHub("abc123", self.new)
        self.assertFalse(tars_start.update(fetch=gh, root=self.root))
        self.assertEqual(gh.calls, [])
        self.assertTrue(tars_start.update(force=True, fetch=gh, root=self.root))   # Update TARS.bat


class BatchFileTests(unittest.TestCase):
    def test_batch_files_only_hand_over_to_python(self):
        # The updater can overwrite a .bat while it's running; keeping them tiny and unchanged
        # means the copy it's reading is identical.
        brain = os.path.dirname(HERE)
        for name, arg in (("Start TARS.bat", "chat"), ("Start TARS voice.bat", "voice"),
                          ("Update TARS.bat", "update")):
            with open(os.path.join(brain, name), newline="") as f:
                text = f.read()
            self.assertIn(f"python tars_start.py {arg}\r\n", text)
            self.assertNotIn("\n", text.replace("\r\n", ""))   # Windows line endings


if __name__ == "__main__":
    unittest.main()


class StartsInTarsModeTests(unittest.TestCase):
    def test_every_start_is_in_tars_mode(self):
        import tars_client
        asked = []

        class FakeTars:
            def persona(self, **changes):
                asked.append(changes)

        real = tars_client.Tars
        tars_client.Tars = FakeTars
        try:
            tars_start.tars_mode()
        finally:
            tars_client.Tars = real
        self.assertEqual(asked, [{"mode": "tars"}])


class AlwaysRunningTests(unittest.TestCase):
    def setUp(self):
        tars_start.DATA = tempfile.mkdtemp()
        self.real_update = tars_start.update
        tars_start.update = lambda *a, **k: False

    def tearDown(self):
        tars_start.update = self.real_update

    def test_restarts_after_updates_and_crashes_and_stops_when_asked(self):
        import io
        import tars_tray
        codes, slept, cmds = [3, 1, 0], [], []

        class Proc:
            def __init__(self, cmd, **kw):
                cmds.append(cmd)
                self.code = codes.pop(0)

            def wait(self):
                return self.code

            def poll(self):
                return self.code

        log = io.StringIO()
        exited = []
        brain = tars_tray.Brain(log, popen=Proc, sleep=slept.append, on_exit=lambda: exited.append(1))
        self.assertEqual(brain.run(), 0)
        self.assertEqual(len(cmds), 3)                       # updated -> again, crashed -> again, stopped
        self.assertEqual(slept, [30])                        # only the crash waits
        self.assertIn("--always", cmds[0])
        self.assertIn("new code installed", log.getvalue())
        self.assertIn("stopped unexpectedly", log.getvalue())
        self.assertEqual(exited, [1])                        # the tray icon goes away too

    def test_install_adds_a_startup_shortcut_and_starts_now(self):
        ran, started = [], []
        os.environ["APPDATA"] = tempfile.mkdtemp()
        code = tars_start.install_always(run=lambda cmd: ran.append(cmd) or 0,
                                         popen=lambda cmd, **kw: started.append(cmd))
        self.assertEqual(code, 0)
        script = ran[0][-1]
        self.assertIn("Startup", script)
        self.assertIn("TARS.lnk", script)
        self.assertIn("always", script)
        self.assertEqual(started[0][-1], "always")


class ChatWindowTests(unittest.TestCase):
    def setUp(self):
        tars_start.DATA = tempfile.mkdtemp()
        self.real_name = tars_start.os.name

    def test_opens_the_app_window_once_and_starts_the_brain_if_needed(self):
        import tars_chat_app
        real = (tars_chat_app.serving, tars_chat_app.window_open, tars_chat_app.find_app_browser,
                tars_start._brain_running)
        opened, up, shown = [], [False], [False]
        tars_chat_app.serving = lambda port=0: up[0]
        tars_chat_app.window_open = lambda port=0: shown[0]
        tars_chat_app.find_app_browser = lambda: "msedge.exe"
        tars_start._brain_running = lambda: False

        def popen(cmd, **kw):
            opened.append(cmd)
            if "always" in cmd:
                up[0] = True                           # the brain starts and serves the page
        try:
            self.assertTrue(tars_start.open_chat_window(popen=popen))
            self.assertIn("always", opened[0])         # brain first
            self.assertEqual(opened[1][0], "msedge.exe")
            self.assertTrue(opened[1][1].startswith("--app=http://127.0.0.1:"))
            shown[0] = True                            # the page is open and polling
            self.assertFalse(tars_start.open_chat_window(popen=popen))
            self.assertEqual(len(opened), 2)
            self.assertTrue(tars_start.open_chat_window(popen=popen, force=True))
        finally:
            (tars_chat_app.serving, tars_chat_app.window_open, tars_chat_app.find_app_browser,
             tars_start._brain_running) = real

    def test_setting_defaults_on_and_can_be_turned_off(self):
        self.assertTrue(tars_start.load_settings()["open_chat_on_power_on"])
        tars_start.save_settings({"open_chat_on_power_on": False})
        self.assertFalse(tars_start.load_settings()["open_chat_on_power_on"])


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "brain"))
        tars_start.DATA = tempfile.mkdtemp()
        self.zip = make_zip({"brain/tars_voice.py": "new"})

    def test_reports_each_stage_with_a_rising_bar(self):
        seen = []
        ok = tars_start.update(force=True, fetch=FakeGitHub("abc1234", self.zip), root=self.root,
                               progress=lambda st, fr, tx: seen.append((st, fr, tx)))
        self.assertTrue(ok)
        stages = [s for s, _, _ in seen]
        self.assertEqual(stages[0], "check")
        self.assertIn("download", stages)
        self.assertIn("install", stages)
        self.assertEqual(seen[-1][:2], ("done", 1.0))
        self.assertIn("abc1234", seen[-1][2])
        fractions = [f for _, f, _ in seen if f is not None]
        self.assertEqual(fractions, sorted(fractions))      # the bar only goes forward

    def test_failures_and_already_current_are_reported(self):
        seen = []
        tars_start.update(force=True, fetch=FakeGitHub("x", offline=True), root=self.root,
                          progress=lambda st, fr, tx: seen.append(st))
        self.assertEqual(seen[-1], "failed")
        tars_start.update(fetch=FakeGitHub("abc1234", self.zip), root=self.root)
        seen.clear()
        tars_start.update(fetch=FakeGitHub("abc1234", self.zip), root=self.root,
                          progress=lambda st, fr, tx: seen.append(st))
        self.assertEqual(seen[-1], "current")

    def test_without_a_screen_it_prints_and_restarts_the_brain(self):
        import io
        import contextlib
        import tars_update_window
        restarted = []
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            updated = tars_update_window._console(
                lambda progress: tars_start.update(force=True, fetch=FakeGitHub("abc1234", self.zip),
                                                   root=self.root, progress=progress),
                after=lambda: restarted.append(1) or True)
        self.assertTrue(updated)
        self.assertEqual(restarted, [1])
        self.assertIn("Downloading", out.getvalue())
        self.assertIn("Restarted the background brain", out.getvalue())


class UpdateBodyTests(unittest.TestCase):
    def test_restarts_the_body_or_skips_when_hes_off(self):
        import tars_client
        real = tars_client.Tars
        calls = []

        class On:
            def restart(self):
                calls.append("restart")

        class Off:
            def restart(self):
                raise tars_client.TarsError("can't reach TARS")
        try:
            tars_client.Tars = On
            self.assertTrue(tars_start.update_body())
            tars_client.Tars = Off
            self.assertFalse(tars_start.update_body())
        finally:
            tars_client.Tars = real
        self.assertEqual(calls, ["restart"])


class ControlShortcutTests(__import__("unittest").TestCase):
    def test_control_opens_after_starting_the_brain(self):
        import tars_start, tars_chat_app, tars_control
        calls, up = [], {"n": 0}
        real_serving, real_running, real_open = tars_chat_app.serving, tars_start._brain_running, tars_control.open_window
        def serving(port):
            up["n"] += 1
            return up["n"] > 3
        try:
            tars_chat_app.serving = serving
            tars_start._brain_running = lambda: False
            tars_control.open_window = lambda popen=None: calls.append("window")
            tars_start.open_control(popen=lambda *a, **k: calls.append("brain"), sleep=lambda s: None)
        finally:
            tars_chat_app.serving, tars_start._brain_running, tars_control.open_window = real_serving, real_running, real_open
        self.assertEqual(calls, ["brain", "window"])

    def test_shortcuts_made_with_the_tars_icon(self):
        import os, tempfile, tars_start
        d = tempfile.mkdtemp()
        real = tars_start.app_shortcuts
        scripts = []
        try:
            tars_start.app_shortcuts = lambda: [os.path.join(d, "TARS Control.lnk"), os.path.join(d, "nope", "x.lnk")]
            made = tars_start.make_app_shortcuts(run=lambda args, **k: scripts.append(args[-1]) or 0)
        finally:
            tars_start.app_shortcuts = real
        self.assertEqual(made, 1)                         # no folder, no shortcut
        self.assertIn("tars-icon.ico", scripts[0])
        self.assertIn('" control', scripts[0])


class EnduranceRenameTests(unittest.TestCase):
    def test_old_shortcut_swapped_deleted_one_stays_gone(self):
        import os, tempfile, tars_start
        d = tempfile.mkdtemp()
        real = tars_start.app_shortcuts
        made = []
        try:
            tars_start.app_shortcuts = lambda name=tars_start.APP_NAME: [
                os.path.join(d, "start-" + name + ".lnk"), os.path.join(d, "desk-" + name + ".lnk")]
            open(os.path.join(d, "start-TARS Control.lnk"), "w").close()     # desktop one was deleted
            def run(args, **k):
                made.append(args[-1])
                return 0
            n = tars_start.rename_old_shortcuts(True, run=run)
        finally:
            tars_start.app_shortcuts = real
        self.assertEqual(n, 1)
        self.assertIn("start-Endurance.lnk", made[0])
        self.assertFalse(os.path.exists(os.path.join(d, "start-TARS Control.lnk")))


class SaveSettingsTests(unittest.TestCase):
    def test_saving_one_setting_keeps_the_others(self):
        import json, os, tempfile, tars_start
        d = tempfile.mkdtemp()
        real = tars_start.DATA
        tars_start.DATA = d
        try:
            with open(os.path.join(d, "settings.json"), "w") as f:
                json.dump({"robots": ["tars", "case"], "whisper_model": "large-v3-turbo",
                           "voice_here": True}, f)
            tars_start.save_settings({"endurance_shortcuts": True})
            with open(os.path.join(d, "settings.json")) as f:
                got = json.load(f)
        finally:
            tars_start.DATA = real
        self.assertEqual(got["robots"], ["tars", "case"])
        self.assertEqual(got["whisper_model"], "large-v3-turbo")
        self.assertTrue(got["voice_here"])                  # another tool's own setting stays too
        self.assertTrue(got["endurance_shortcuts"])

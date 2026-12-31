import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import wave

from tars import config as config_mod
from tars.audio import Busy, MockMic, MockSpeaker, run_pipeline
from tars.camera import FrameBuffer, MockCamera
from tars.config import Config
from tars.legs import JOINTS, Busy as LegsBusy, Legs, value_to_us
from tars.moves import MOVES, STANCE
from tars.pca9685 import MockPCA9685
from tars.server import make_server


class RecordingPWM(MockPCA9685):
    def __init__(self):
        super().__init__()
        self.log = []

    def set_pulse_us(self, channel, us):
        super().set_pulse_us(channel, us)
        self.log.append((channel, us))


def fast_sleep(scale=0.0):
    return lambda s: time.sleep(s * scale) if scale else None


def make_legs(positions_file="", scale=0.0, **overrides):
    cfg = Config(positions_file=positions_file, **overrides)
    pwm = RecordingPWM()
    return Legs(pwm, cfg, sleep=fast_sleep(scale)), pwm, cfg


def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


class MoveTableTests(unittest.TestCase):
    def test_every_move_ends_standing_and_is_in_range(self):
        for name, move in MOVES.items():
            legs = [s for s in move["steps"] if s[0] != "pause"]
            if not move.get("holds"):            # look_up holds its lean on purpose
                self.assertEqual(tuple(legs[-1][:4]), STANCE, name)
            self.assertTrue(move["about"], name)

    def test_unit_conversion_matches_tars_ai(self):
        self.assertEqual(value_to_us(0), 500)
        self.assertEqual(value_to_us(300), 1500)
        self.assertEqual(value_to_us(600), 2500)


class LegsTests(unittest.TestCase):
    def test_nothing_moves_at_startup(self):
        legs, pwm, cfg = make_legs()
        self.assertEqual(pwm.pulses, {})
        self.assertTrue(legs.status()["released"])

    def test_percent_mapping_uses_calibrated_ends(self):
        legs, pwm, cfg = make_legs()
        self.assertAlmostEqual(legs.percent_to_value("left_height", 1), cfg.left_up_height)
        self.assertAlmostEqual(legs.percent_to_value("left_height", 100), cfg.left_down_height)
        self.assertAlmostEqual(legs.percent_to_value("right_leg", 1), cfg.forward_right_leg)
        self.assertAlmostEqual(legs.percent_to_value("right_leg", 500), cfg.back_right_leg)  # clamped

    def test_a_move_runs_to_standing_then_goes_limp(self):
        legs, pwm, cfg = make_legs()
        legs.start("step_forward")
        self.assertTrue(legs.wait(5))
        s = legs.status()
        self.assertEqual(s["completed"], 1)
        self.assertIsNone(s["error"])
        self.assertTrue(s["released"])
        for ch in range(4):
            self.assertIsNone(pwm.pulses[ch])  # limp
        for j in JOINTS:
            self.assertAlmostEqual(s["positions"][j], round(legs.percent_to_value(j, 50)), delta=1)

    def test_pulses_stay_inside_calibrated_limits(self):
        legs, pwm, cfg = make_legs()
        for name in MOVES:
            legs.start(name)
            self.assertTrue(legs.wait(10), name)
        lo = value_to_us(min(cfg.left_up_height, cfg.right_down_height,
                             cfg.forward_left_leg, cfg.back_right_leg, cfg.preset_left_leg))
        hi = value_to_us(max(cfg.left_down_height, cfg.right_up_height,
                             cfg.back_left_leg, cfg.forward_right_leg, cfg.preset_left_height))
        self.assertTrue(all(lo - 0.01 <= us <= hi + 0.01 for _, us in pwm.log))

    def test_moves_are_smooth_not_jumps(self):
        legs, pwm, cfg = make_legs()
        legs.start("stand")
        legs.wait(5)
        pwm.log.clear()
        legs.start("bow")
        legs.wait(5)
        last = {}
        for ch, us in pwm.log:
            if ch in last:
                self.assertLess(abs(us - last[ch]), 60, "a servo jumped")
            last[ch] = us

    def test_only_one_move_at_a_time(self):
        legs, pwm, cfg = make_legs(scale=1.0)
        legs.start("pose")
        with self.assertRaises(LegsBusy):
            legs.start("bow")
        legs.release()
        legs.wait(2)

    def test_stop_returns_to_standing(self):
        legs, pwm, cfg = make_legs(scale=1.0)
        legs.start("bow")
        time.sleep(0.4)
        legs.stop()
        self.assertTrue(legs.wait(5))
        s = legs.status()
        self.assertEqual(s["completed"], 0)
        for j in JOINTS:
            self.assertAlmostEqual(s["positions"][j], round(legs.percent_to_value(j, 50)), delta=1)

    def test_release_goes_limp_immediately_and_stays_limp(self):
        legs, pwm, cfg = make_legs(scale=1.0)
        legs.start("side_side")
        time.sleep(0.2)
        legs.release()
        n = len(pwm.log)
        self.assertTrue(legs.wait(2))
        time.sleep(0.1)
        self.assertEqual(len(pwm.log), n, "servo written after release")
        for ch in range(4):
            self.assertIsNone(pwm.pulses[ch])

    def test_reengages_where_it_left_off(self):
        legs, pwm, cfg = make_legs()
        legs.start("tilt_left")
        legs.wait(5)
        pos = legs.status()["positions"]
        pwm.log.clear()
        legs.start("stand")
        legs.wait(5)
        first = {ch: us for ch, us in pwm.log[:4]}
        for j, ch in zip(JOINTS, range(4)):
            self.assertAlmostEqual(first[ch], value_to_us(pos[j]), delta=3.4)  # status rounds to whole units

    def test_positions_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "pos.json")
            legs, pwm, cfg = make_legs(positions_file=path)
            legs.start("tilt_right")
            legs.wait(5)
            again, _, _ = make_legs(positions_file=path)
            self.assertEqual(again.status()["positions"], legs.status()["positions"])

    def test_swap_turns(self):
        legs, pwm, cfg = make_legs(swap_turns=True)
        self.assertEqual(legs.start("turn_left"), "turn_right")
        legs.wait(5)
        self.assertEqual(legs.start("turn_right_slow"), "turn_left_slow")
        legs.wait(5)

    def test_bad_requests(self):
        legs, pwm, cfg = make_legs()
        with self.assertRaises(KeyError):
            legs.start("moonwalk")
        with self.assertRaises(ValueError):
            legs.start("bow", times=99)

    def test_servo_failure_is_reported_and_goes_limp(self):
        legs, pwm, cfg = make_legs()

        def broken(ch, us):
            raise OSError(121, "Remote I/O error")
        pwm.set_pulse_us = broken
        legs.start("stand")
        legs.wait(5)
        s = legs.status()
        self.assertIn("Remote I/O", s["error"])
        self.assertTrue(s["released"])

    def test_preset_holds_assembly_position(self):
        legs, pwm, cfg = make_legs()
        legs.preset()
        self.assertEqual(pwm.pulses[0], value_to_us(350))
        self.assertEqual(pwm.pulses[3], value_to_us(300))
        self.assertFalse(legs.status()["released"])

    def test_repeats(self):
        legs, pwm, cfg = make_legs()
        legs.start("turn_left", times=3)
        legs.wait(5)
        self.assertEqual(legs.status()["completed"], 1)  # one request, run three times
        self.assertIsNone(legs.status()["error"])


class ConfigTests(unittest.TestCase):
    def load(self, data):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(data, f)
        try:
            return config_mod.load(f.name)
        finally:
            os.unlink(f.name)

    def test_example_config_loads(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config_mod.load(os.path.join(here, "tars.example.json"))

    def test_rejects_typos_and_bad_values(self):
        for bad in ({"left_up_heigth": 200}, {"left_up_height": 700}, {"voice_pace": 5}, {"voice_steadiness": 2}, {"back_left_leg": "far"},
                    {"right_leg_channel": 0}, {"easing": 2}, {"tts_engine": "siri"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.load(bad)


class AudioTests(unittest.TestCase):
    def test_pipeline_passes_text_safely(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "out.bin")
            sink = ["python3", "-c", "import sys; open(sys.argv[1], 'wb').write(sys.stdin.buffer.read())", out]
            self.assertTrue(run_pipeline(["tr", "a-z", "A-Z"], sink, b"hi; rm -rf $(x)"))
            with open(out, "rb") as f:
                self.assertEqual(f.read(), b"HI; RM -RF $(X)")

    def test_speaker_limits_and_queues(self):
        sp = MockSpeaker(Config(say_max_chars=10))
        self.assertEqual(sp.say("  hello \n there everyone "), "hello ther")
        self.assertTrue(wait_for(lambda: sp.said == ["hello ther"]))
        with self.assertRaises(ValueError):
            sp.say("   ")
        gate = threading.Event()
        sp._speak = lambda text: gate.wait(5) or True
        with self.assertRaises(Busy):
            for i in range(20):
                sp.say(f"line {i}")
        gate.set()
        sp.close()

    def test_mock_mic_wav(self):
        data = MockMic(seconds_scale=0.05).record(2)
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual((w.getnchannels(), w.getframerate()), (1, 16000))


class FrameBufferTests(unittest.TestCase):
    def test_wait(self):
        fb = FrameBuffer()
        self.assertIsNone(fb.wait_frame(0, timeout=0.05))
        fb.write(b"abc")
        self.assertEqual(fb.wait_frame(0, timeout=0.05), (1, b"abc"))


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.legs, self.pwm, self.cfg = make_legs(scale=0.2)
        self.camera = MockCamera(fps=50)
        self.speaker = MockSpeaker(self.cfg)
        self.server = make_server(self.legs, "127.0.0.1", 0, token="secret", camera=self.camera,
                                  speaker=self.speaker, mic=MockMic(seconds_scale=0.01))
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.legs.release()
        self.server.shutdown()
        self.server.server_close()
        self.camera.close()
        self.speaker.close()

    def post(self, path, body=b"{}", token="secret"):
        req = urllib.request.Request(self.url + path, data=body, method="POST",
                                     headers={"X-TARS-Token": token} if token else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers["Content-Type"], r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers["Content-Type"], e.read()

    def get(self, path):
        with urllib.request.urlopen(self.url + path) as r:
            return r.read()

    def test_status_says_when_he_was_last_used_and_if_hes_busy(self):
        st = json.loads(self.get("/status"))
        self.assertFalse(st["busy"])
        self.assertGreater(st["unused_for_s"], 10**6)          # nobody's touched him yet
        # an idle moment's own calls don't count as someone using him
        req = urllib.request.Request(self.url + "/snapshot.jpg", headers={"X-TARS-Idle": "1"})
        urllib.request.urlopen(req).read()
        self.speaker._talk_s = 1.0                              # a speaker that takes time to talk
        req = urllib.request.Request(self.url + "/say", data=b'{"text": "hi"}', method="POST",
                                     headers={"X-TARS-Token": "secret", "X-TARS-Idle": "1"})
        urllib.request.urlopen(req).read()
        st = json.loads(self.get("/status"))
        self.assertGreater(st["unused_for_s"], 10**6)
        self.assertTrue(st["busy"])                             # talking right now
        self.get("/snapshot.jpg")                               # someone looking through him
        self.assertLess(json.loads(self.get("/status"))["unused_for_s"], 5)

    def test_shutdown_needs_confirm_and_a_power_hook(self):
        self.assertEqual(self.post("/shutdown", b'{"confirm": true}')[0], 503)  # no hook here
        powered_off = threading.Event()
        server = make_server(self.legs, "127.0.0.1", 0, speaker=self.speaker,
                             power_off=powered_off.set)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/shutdown"
        try:
            for body, code in ((b"{}", 400), (b'{"confirm": "yes"}', 400), (b'{"confirm": true}', 202)):
                req = urllib.request.Request(url, data=body, method="POST")
                try:
                    with urllib.request.urlopen(req) as r:
                        got = r.status
                except urllib.error.HTTPError as e:
                    got = e.code
                self.assertEqual(got, code)
            self.assertTrue(powered_off.wait(10))
            self.assertTrue(self.legs.status()["released"])
        finally:
            server.shutdown()
            server.server_close()

    def test_reboot_asks_the_hook_for_a_reboot(self):
        got = []
        done = threading.Event()
        server = make_server(self.legs, "127.0.0.1", 0, speaker=self.speaker,
                             power_off=lambda action="poweroff": (got.append(action), done.set()))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/reboot"
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(urllib.request.Request(url, data=b"{}", method="POST"))
            self.assertEqual(e.exception.code, 400)
            with urllib.request.urlopen(urllib.request.Request(url, data=b'{"confirm": true}',
                                                               method="POST")) as r:
                self.assertEqual(json.loads(r.read()), {"rebooting": True})
            self.assertTrue(done.wait(10))
            self.assertEqual(got, ["reboot"])
        finally:
            server.shutdown()
            server.server_close()

    def test_move_flow(self):
        code, _, body = self.post("/move", b'{"name": "step_forward"}')
        self.assertEqual((code, json.loads(body)["started"]), (202, "step_forward"))
        self.assertEqual(self.post("/move", b'{"name": "bow"}')[0], 409)
        self.assertTrue(wait_for(lambda: not json.loads(self.get("/status"))["legs"]["moving"], 10))
        self.assertEqual(json.loads(self.get("/status"))["legs"]["completed"], 1)

    def test_stop_and_release(self):
        self.post("/move", b'{"name": "pose"}')
        self.assertEqual(self.post("/stop")[0], 200)
        self.assertTrue(self.legs.wait(5))
        self.post("/move", b'{"name": "pose"}')
        self.assertEqual(self.post("/release")[0], 200)
        self.assertTrue(json.loads(self.get("/status"))["legs"]["released"])

    def test_bad_moves_and_token(self):
        self.assertEqual(self.post("/move", b'{"name": "moonwalk"}')[0], 400)
        self.assertEqual(self.post("/move", b'{"name": "bow", "times": 1.5}')[0], 400)
        self.assertEqual(self.post("/move", b'{"name": "bow", "times": 50}')[0], 400)
        self.assertEqual(self.post("/move", b'[1]')[0], 400)
        self.assertEqual(self.post("/move", b'{"name": "bow"}', token="nope")[0], 403)
        self.assertFalse(self.legs.busy())

    def test_moves_list_and_page(self):
        moves = json.loads(self.get("/moves"))
        self.assertEqual({m["name"] for m in moves}, set(MOVES))
        self.assertTrue(next(m for m in moves if m["name"] == "step_forward")["travels"])
        self.assertIn(b"CLAUDE", self.get("/"))

    def test_camera_and_voice(self):
        self.assertEqual(self.get("/snapshot.jpg")[:2], b"\xff\xd8")
        with urllib.request.urlopen(self.url + "/stream.mjpg") as r:
            self.assertGreaterEqual(r.read(20000).count(b"--FRAME"), 2)
        self.assertEqual(self.post("/say", b'{"text": "Honesty, ninety percent."}')[0], 200)
        self.assertTrue(wait_for(lambda: self.speaker.said == ["Honesty, ninety percent."]))
        code, ctype, body = self.post("/listen", b'{"seconds": 1}')
        self.assertEqual((code, ctype, body[:4]), (200, "audio/wav", b"RIFF"))

    def test_missing_extras_give_503(self):
        server = make_server(self.legs, "127.0.0.1", 0)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for path in ("/listen", "/play"):
                req = urllib.request.Request(url + path, data=b"{}", method="POST")
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(req)
                self.assertEqual(cm.exception.code, 503, path)
        finally:
            server.shutdown()
            server.server_close()

    def test_say_without_a_speaker_still_reaches_the_transcript(self):
        from tars.transcript import Transcript
        t = Transcript()
        server = make_server(self.legs, "127.0.0.1", 0, transcript=t)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(url + "/say", data=json.dumps({"text": "Noted."}).encode(),
                                         method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r:
                self.assertTrue(json.loads(r.read())["no_speaker"])
            self.assertEqual([(i["who"], i["text"]) for i in t.after(0)], [("TARS", "Noted.")])
        finally:
            server.shutdown()
            server.server_close()

    def test_trained_voice_upload_and_choice(self):
        import tempfile
        from tars.audio import chosen_voice
        d = tempfile.mkdtemp()
        cfg = Config()
        cfg.piper_model = os.path.join(d, "TARS.onnx")
        restarted = []
        server = make_server(self.legs, "127.0.0.1", 0, cfg=cfg, restart=lambda: restarted.append(1))
        url = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def post(path, data, ctype="application/octet-stream"):
            req = urllib.request.Request(url + path, data=data, method="POST", headers={"Content-Type": ctype})
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read())
        try:
            use = json.dumps({"voice": "trained"}).encode()
            with self.assertRaises(urllib.error.HTTPError):          # nothing sent yet
                post("/voice_use", use, "application/json")
            with self.assertRaises(urllib.error.HTTPError):          # only its own two files
                post("/voice_upload?file=../../evil", b"x")
            post("/voice_upload?file=TARS-trained.onnx", b"model")
            post("/voice_upload?file=TARS-trained.onnx.json", b"{}")
            self.assertEqual(post("/voice_use", use, "application/json")["voice"], "trained")
            self.assertEqual(chosen_voice(cfg), ("trained", os.path.join(d, "TARS-trained.onnx")))
            post("/voice_use", json.dumps({"voice": "community"}).encode(), "application/json")
            self.assertEqual(chosen_voice(cfg)[0], "community")
            time.sleep(0.2)
            self.assertEqual(len(restarted), 2)
        finally:
            server.shutdown()
            server.server_close()

    def test_muted_say_is_silent_but_still_noted(self):
        from tars.transcript import Transcript

        class Speaker:
            said = []

            def say(self, *a, **k):
                self.said.append(a)
        t, sp = Transcript(), Speaker()
        server = make_server(self.legs, "127.0.0.1", 0, speaker=sp, transcript=t)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(url + "/say", data=json.dumps({"text": "Shh.", "silent": True}).encode(),
                                         method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r:
                self.assertTrue(json.loads(r.read())["muted"])
            self.assertEqual(sp.said, [])
            self.assertEqual([i["text"] for i in t.after(0)], ["Shh."])
        finally:
            server.shutdown()
            server.server_close()




# ---- screen ------------------------------------------------------------------

from tars.display import Display, Framebuffer, MockFramebuffer  # noqa: E402


class FakeLegs:
    def __init__(self, **status):
        self.s = {"moving": False, "move": None, "error": None, **status}

    def status(self):
        return self.s


class ScreenTests(unittest.TestCase):
    def make(self, **kw):
        cfg = Config()
        speaker = kw.pop("speaker", None)
        mic = kw.pop("mic", None)
        legs = FakeLegs(**kw)
        clock = Clock()
        d = Display(MockFramebuffer(), cfg, legs=legs, speaker=speaker, mic=mic, clock=clock)
        return d, legs, clock

    def pixels_differ(self, a, b):
        return a.tobytes() != b.tobytes()

    def test_idle_readout_and_states_render(self):
        d, legs, clock = self.make()
        idle = d.render()
        self.assertEqual(idle.size, (800, 480))
        legs.s.update(moving=True, move="step_forward")
        self.assertTrue(self.pixels_differ(idle, d.render(clock.t)))
        legs.s.update(moving=False, error="OSError(121)")
        self.assertTrue(self.pixels_differ(idle, d.render(clock.t)))

    def test_shown_text_expires(self):
        d, legs, clock = self.make()
        plain, _, _ = self.make()
        d.show_text("Hello there " * 60, seconds=5)  # long text must still fit
        self.assertTrue(self.pixels_differ(plain.render(clock.t), d.render()))
        clock.t += 6
        self.assertFalse(self.pixels_differ(plain.render(clock.t), d.render()))

    def test_speech_shows_then_lingers(self):
        class Sp:
            now_saying = "Hello from TARS"
        sp = Sp()
        d, legs, clock = self.make(speaker=sp)
        speaking = d.render()
        sp.now_saying = None
        clock.t += 2
        lingering = d.render()
        clock.t += 10
        gone = d.render()
        self.assertTrue(self.pixels_differ(speaking, gone))
        self.assertTrue(self.pixels_differ(lingering, gone))

    def test_speech_too_short_to_catch_still_shows(self):
        sp = MockSpeaker(Config())  # finishes instantly, before any frame is drawn
        d, legs, clock = self.make(speaker=sp)
        plain, _, _ = self.make()
        sp.say("Quick one")
        self.assertTrue(wait_for(lambda: sp.said == ["Quick one"] and sp.now_saying is None))
        self.assertTrue(self.pixels_differ(plain.render(clock.t), d.render()))
        clock.t += 10
        self.assertFalse(self.pixels_differ(plain.render(clock.t), d.render()))
        sp.close()

    def test_rotated_screen_swaps_size(self):
        cfg = Config(display_rotate=90)
        d = Display(MockFramebuffer(800, 480), cfg, legs=FakeLegs())
        self.assertEqual(d.render().size, (480, 800))

    def test_loop_writes_frames_and_png(self):
        fb = MockFramebuffer()
        d = Display(fb, Config(display_fps=50), legs=FakeLegs())
        d.start()
        self.assertTrue(wait_for(lambda: fb.frames >= 3 and d.png()))
        d.close()
        self.assertEqual(d.png()[:4], b"\x89PNG")

    def test_framebuffer_writer_16_and_32_bit(self):
        from PIL import Image
        for bpp in (16, 32):
            with tempfile.TemporaryDirectory() as tmp:
                sysdir = os.path.join(tmp, "sys")
                os.makedirs(sysdir)
                for name, value in (("virtual_size", "4,6"), ("modes", "U:4x2p-0"),
                                    ("bits_per_pixel", str(bpp)), ("stride", str(4 * bpp // 8 + 4))):
                    with open(os.path.join(sysdir, name), "w") as f:
                        f.write(value + "\n")
                dev = os.path.join(tmp, "fb0")
                with open(dev, "wb") as f:
                    f.write(b"\0" * 200)
                import tars.display as disp
                real = disp.os.path.join
                disp.os.path.join = lambda a, *b: real(sysdir, *b) if a.startswith("/sys/") else real(a, *b)
                try:
                    try:
                        fb = Framebuffer(dev)
                    except ImportError:
                        self.skipTest("numpy not installed")
                finally:
                    disp.os.path.join = real
                self.assertEqual((fb.width, fb.height, fb.bpp), (4, 2, bpp))
                fb.show(Image.new("RGB", (4, 2), (255, 0, 0)))
                fb.close()
                with open(dev, "rb") as f:
                    data = f.read()
                if bpp == 32:
                    self.assertEqual(data[:4], b"\x00\x00\xff\xff")       # B G R A
                    self.assertEqual(data[16:20], b"\0\0\0\0")            # stride padding
                else:
                    self.assertEqual(data[:2], (0xF800).to_bytes(2, "little"))
                    self.assertEqual(data[8:12], b"\0\0\0\0")             # stride padding


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


# ---- TARS voice (Piper) ------------------------------------------------------------

class PiperTests(unittest.TestCase):
    def fake_piper(self, new_api):
        import sys
        import types
        calls = []

        class Voice:
            config = types.SimpleNamespace(speaker_id=None)

            @classmethod
            def load(cls, path):
                calls.append(("load", path))
                return cls()

            if new_api:
                def synthesize_wav(self, text, w, syn_config=None):
                    calls.append(("say", text, syn_config.speaker_id, syn_config.length_scale,
                                  syn_config.noise_scale))
                    w.writeframes(b"\0\0" * 10)
            else:
                def synthesize(self, text, w, speaker_id=None, length_scale=None, noise_scale=None,
                               noise_w=None):
                    calls.append(("say", text, speaker_id, length_scale, noise_scale))
                    w.writeframes(b"\0\0" * 10)

        mod = types.ModuleType("piper")
        mod.PiperVoice = Voice
        if new_api:
            class SynthesisConfig:
                def __init__(self, speaker_id=None, length_scale=None, noise_scale=None,
                             noise_w_scale=None):
                    self.speaker_id = speaker_id
                    self.length_scale = length_scale
                    self.noise_scale = noise_scale
            mod.SynthesisConfig = SynthesisConfig
        sys.modules["piper"] = mod
        self.addCleanup(sys.modules.pop, "piper", None)
        return calls

    def voice_files(self, d):
        path = os.path.join(d, "TARS.onnx")
        with open(path, "wb") as f:
            f.write(b"model")
        with open(path + ".json", "w") as f:
            json.dump({"audio": {"sample_rate": 22050},
                       "speaker_id_map": {"anger": 0, "joy": 3, "neutral": 5}}, f)
        return path

    def test_emotions_pick_speakers_on_both_piper_versions(self):
        from tars.audio import PiperVoiceEngine
        for new_api in (True, False):
            calls = self.fake_piper(new_api)
            with tempfile.TemporaryDirectory() as d:
                eng = PiperVoiceEngine(self.voice_files(d), "neutral", 1.2)
                wav = eng.wav("Hello")
                eng.wav("Yes!", "joy")
                eng.wav("Hmm", "fear")  # not in this voice: falls back to neutral
            with wave.open(io.BytesIO(wav)) as w:
                self.assertEqual((w.getframerate(), w.getnframes()), (22050, 10))
            says = [c for c in calls if c[0] == "say"]
            self.assertEqual([c[2] for c in says], [5, 3, 5], new_api)
            self.assertEqual({c[3] for c in says}, {1.2}, "same pace for every emotion")
            self.assertEqual({c[4] for c in says}, {0.667}, "steadiness 0 = Piper's defaults")

    def test_emotions_off_and_steadiness(self):
        from tars.audio import PiperVoiceEngine
        calls = self.fake_piper(True)
        with tempfile.TemporaryDirectory() as d:
            eng = PiperVoiceEngine(self.voice_files(d), "neutral", 1.3, steadiness=1.0, emotions=False)
            eng.wav("Hello", "joy")
        say = [c for c in calls if c[0] == "say"][0]
        self.assertEqual(say[2], 5, "emotions off: joy still uses the neutral voice")
        self.assertLess(say[4], 0.15)

    def test_sentence_pause_joins_sentences_with_quiet(self):
        from tars.audio import PiperVoiceEngine
        calls = self.fake_piper(True)
        with tempfile.TemporaryDirectory() as d:
            eng = PiperVoiceEngine(self.voice_files(d), "neutral", sentence_pause=0.5)
            data = eng.wav("Workshop secure. All good! Really?")
        self.assertEqual([c[1] for c in calls if c[0] == "say"], ["Workshop secure.", "All good!", "Really?"])
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual(w.getnframes(), 3 * 10 + 2 * int(22050 * 0.5))
        with tempfile.TemporaryDirectory() as d:
            eng = PiperVoiceEngine(self.voice_files(d), "neutral", sentence_pause=0.9)
            calm = eng.wav("One. Two.")
            lively = eng.wav("One. Two.", "joy")
        with wave.open(io.BytesIO(calm)) as a, wave.open(io.BytesIO(lively)) as b:
            self.assertEqual(a.getnframes() - b.getnframes(), int(22050 * 0.9) - int(22050 * 0.5))

    def test_missing_voice_explains_how_to_get_it(self):
        from tars.audio import PiperVoiceEngine
        with self.assertRaises(RuntimeError) as cm:
            PiperVoiceEngine("/nowhere/TARS.onnx")
        self.assertIn("tars.voice download", str(cm.exception))

    def test_speaker_rejects_unknown_emotion_and_passes_known(self):
        sp = MockSpeaker(Config())
        with self.assertRaises(ValueError):
            sp.say("hi", "smug")
        sp.say("hi", "joy")
        self.assertTrue(wait_for(lambda: sp.emotions == ["joy"]))
        sp.close()


class ScreenServerTests(unittest.TestCase):
    def test_display_endpoint_and_png(self):
        legs, pwm, cfg = make_legs()
        disp = Display(MockFramebuffer(), Config(display_fps=50), legs=legs)
        disp.start()
        server = make_server(legs, "127.0.0.1", 0, display=disp)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(url + "/display", data=b'{"text": "Hello", "seconds": 5}',
                                         method="POST")
            with urllib.request.urlopen(req) as r:
                self.assertEqual(json.loads(r.read())["showing"], "Hello")
            for bad in (b'{"text": 5}', b'{"text": "x", "seconds": 0}'):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(urllib.request.Request(url + "/display", data=bad, method="POST"))
                self.assertEqual(cm.exception.code, 400)
            self.assertTrue(wait_for(lambda: disp.png()))
            with urllib.request.urlopen(url + "/screen.png") as r:
                self.assertEqual(r.read()[:4], b"\x89PNG")
            with urllib.request.urlopen(url + "/status") as r:
                self.assertTrue(json.loads(r.read())["display"])
        finally:
            server.shutdown()
            server.server_close()
            disp.close()




# ---- wake word, heard queue, persona ---------------------------------------------------

from tars.persona import Persona  # noqa: E402
from tars.wake import (CHUNK, RATE, Detector, Features, Heard, WakeListener,  # noqa: E402
                       beep_wav, to_wav)


def speechy(seconds=1.0, amp=0.2, seed=0):
    """Syllable-shaped noise in the speech band: passes the 'is this speech?' gates."""
    import numpy as np
    rng = np.random.default_rng(seed)
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    tone = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) for f in (420, 900, 1500, 2300))
    tone += 0.3 * rng.standard_normal(n)
    env = np.clip(np.sin(2 * np.pi * 2.5 * t), 0, None) ** 2   # ~3 syllables
    return (amp * tone / 4 * env).astype(np.float32)


class FakeStream:
    """Feeds the listener scripted audio, 100 ms at a time."""

    def __init__(self, parts):
        import numpy as np
        self.np = np
        self.audio = np.concatenate(parts)
        self.pos = 0
        self.opened = 0

    def open(self):
        self.opened += 1

    def read(self, n):
        if self.pos >= len(self.audio):
            raise EOFError("done")
        chunk = self.audio[self.pos:self.pos + n]
        self.pos += n
        if len(chunk) < n:
            chunk = self.np.pad(chunk, (0, n - len(chunk)))
        return (chunk * 32767).astype("<i2").tobytes()

    def close(self):
        pass


class WakeTests(unittest.TestCase):
    def silence(self, seconds):
        import numpy as np
        return np.zeros(int(RATE * seconds), np.float32)

    def test_real_model_loads_and_scores(self):
        try:
            det = Detector()
        except ImportError:
            self.skipTest("onnxruntime not installed")
        score = det.model(det.features.fixed(speechy()))
        self.assertTrue(0.0 <= score <= 1.0)
        self.assertEqual(det.features.fixed(speechy()).shape, (62, 39))

    def test_silence_and_bangs_never_reach_the_model(self):
        import numpy as np
        calls = []
        det = Detector(model=lambda f: calls.append(1) or 1.0)
        det.check(self.silence(1.0), 10.0)
        bang = self.silence(1.0)
        bang[100] = 0.9
        bang += 0.02 * np.random.default_rng(1).standard_normal(RATE).astype(np.float32)
        det.check(bang, 10.1)
        self.assertEqual(calls, [])

    def test_one_clear_hit_wakes_then_cools_down(self):
        det = Detector(model=lambda f: 0.99)
        w = speechy()
        self.assertEqual(det.check(w, 10.1)[0], True)
        self.assertEqual(det.check(w, 10.2)[0], False)   # cooldown
        self.assertEqual(det.check(w, 10.3)[0], False)

    def test_a_borderline_hit_needs_a_second(self):
        det = Detector(threshold=0.7, model=lambda f: 0.72)
        w = speechy()
        self.assertEqual(det.check(w, 10.0)[0], False)
        self.assertEqual(det.check(w, 10.1)[0], True)

    def test_quiet_speech_is_still_heard(self):
        det = Detector(model=lambda f: 0.99)
        w = speechy() 
        w = w * (0.006 / float((w ** 2).mean() ** 0.5))    # a normal voice, a few feet away
        self.assertTrue(det.check(w, 10.0)[0])

    def test_low_scores_never_wake(self):
        det = Detector(model=lambda f: 0.3)
        self.assertFalse(any(det.check(speechy(seed=i), 10 + i * 0.1)[0] for i in range(20)))

    def run_listener(self, parts, busy=None, model=lambda f: 0.99):
        heard = Heard()
        beeps = []
        beeping = []   # the beep takes ~0.5 s of audio, like the real one does

        def beep():
            beeps.append(1)
            beeping.extend([1] * 5)

        def is_busy():
            if busy is not None:
                return busy()
            return bool(beeping and beeping.pop())

        lst = WakeListener(FakeStream(parts), Detector(model=model), heard, busy=is_busy, beep=beep)
        lst._running = True
        lst._resume.set()
        # run the loop once in this thread; it ends when the fake stream runs out
        orig_sleep = time.sleep
        import tars.wake as wk
        wk.time.sleep = lambda s: None
        try:
            lst._running = True
            t = threading.Thread(target=lst._loop)
            t.start()
            wait_for(lambda: lst.error is not None, 5)
            lst._running = False
            t.join(3)
        finally:
            wk.time.sleep = orig_sleep
        return heard, beeps

    def test_follow_up_without_the_wake_word(self):
        stream = FakeStream([self.silence(1.5), speechy(1.5, seed=3), self.silence(2.0)])
        clock = [100.0]
        read = stream.read
        def timed_read(n):
            clock[0] += n / RATE                  # audio time drives the clock
            return read(n)
        stream.read = timed_read
        heard, beeps = Heard(), []
        lst = WakeListener(stream, Detector(model=lambda f: 0.0), heard, beep=lambda: beeps.append(1),
                           clock=lambda: clock[0])
        lst.listen_again(5)
        import tars.wake as wk
        orig_sleep = wk.time.sleep
        wk.time.sleep = lambda s: None
        try:
            lst._running = True
            t = threading.Thread(target=lst._loop)
            t.start()
            wait_for(lambda: lst.error is not None, 5)
            lst._running = False
            t.join(3)
        finally:
            wk.time.sleep = orig_sleep
        item = heard.wait_after(0, 0)
        self.assertIsNotNone(item)                # heard without "Hey TARS"
        self.assertEqual(item[1], "wav")
        self.assertEqual(beeps, [])               # and no "Yes?" for a follow-up

    def test_follow_up_never_records_his_own_voice(self):
        # the follow-up opens, then he starts talking (an answer to something typed): his own
        # voice is not taken as G's
        stream = FakeStream([self.silence(1.5), speechy(1.5, seed=3), self.silence(2.0)])
        clock = [100.0]
        read = stream.read
        def timed_read(n):
            clock[0] += n / RATE
            return read(n)
        stream.read = timed_read
        heard = Heard()
        talking = lambda: 101.3 < clock[0] < 103.0           # he speaks over the window
        lst = WakeListener(stream, Detector(model=lambda f: 0.0), heard, beep=lambda: None,
                           clock=lambda: clock[0], busy=talking)
        lst.listen_again(5)
        import tars.wake as wk
        orig_sleep = wk.time.sleep
        wk.time.sleep = lambda s: None
        try:
            lst._running = True
            t = threading.Thread(target=lst._loop)
            t.start()
            wait_for(lambda: lst.error is not None, 5)
            lst._running = False
            t.join(3)
        finally:
            wk.time.sleep = orig_sleep
        self.assertIsNone(heard.wait_after(0, 0))   # nothing queued as G's words

    def test_wake_then_capture_what_was_said(self):
        heard, beeps = self.run_listener(
            [self.silence(1.0), speechy(0.6), self.silence(0.6), speechy(2.0, seed=5), self.silence(2.0)])
        self.assertEqual(len(beeps), 1)
        item = heard.wait_after(0, 0)
        self.assertIsNotNone(item)
        num, kind, wav_bytes = item
        self.assertEqual(kind, "wav")
        with wave.open(io.BytesIO(wav_bytes)) as w:
            secs = w.getnframes() / w.getframerate()
        self.assertGreater(secs, 1.5)    # the command, not the wake phrase
        self.assertLess(secs, 4.0)       # stopped after the silence

    def test_keeps_talking_after_the_wake_word_means_no_yes(self):
        # "Hey TARS, what time is it" in one breath: the question is recorded, no "Yes?" first
        import numpy as np
        steady = np.concatenate([speechy(0.6, seed=7) + 0.05 * np.sin(np.arange(int(RATE * 0.6)) / 3)
                                 for _ in range(5)]).astype(np.float32)
        heard, beeps = self.run_listener([self.silence(1.0), steady, self.silence(2.0)])
        self.assertEqual(beeps, [])
        item = heard.wait_after(0, 0)
        self.assertIsNotNone(item)
        with wave.open(io.BytesIO(item[2])) as w:
            self.assertGreater(w.getnframes() / w.getframerate(), 1.5)

    def test_waits_for_the_end_of_the_word_before_answering(self):
        # a gap after "Hey TARS" (as in the test above it) gets the "Yes?"; it isn't said
        # until that gap has passed
        import tars.wake as wk
        self.assertGreaterEqual(wk.FINISH_GAP_S, 0.2)
        heard, beeps = self.run_listener([self.silence(1.0), speechy(0.6), self.silence(0.6),
                                          speechy(2.0, seed=5), self.silence(2.0)])
        self.assertEqual(len(beeps), 1)

    def test_no_one_speaks_after_wake_means_nothing_queued(self):
        heard, beeps = self.run_listener([self.silence(1.0), speechy(0.6), self.silence(7.0)])
        self.assertEqual(len(beeps), 1)
        self.assertEqual(heard.latest_id(), 0, "nothing should be queued")

    def test_doesnt_wake_while_tars_is_busy(self):
        heard, beeps = self.run_listener([self.silence(1.0), speechy(1.0), speechy(2.0), self.silence(2)],
                                         busy=lambda: True)
        self.assertEqual(beeps, [])
        self.assertEqual(heard.latest_id(), 0, "nothing should be queued")

    def test_heard_queue_long_poll(self):
        h = Heard()
        self.assertIsNone(h.wait_after(0, 0.05))
        threading.Timer(0.1, lambda: h.add("hello", "text")).start()
        self.assertEqual(h.wait_after(0, 2), (1, "text", "hello"))
        h.add(b"RIFF", "wav")
        self.assertEqual(h.wait_after(1, 0)[0], 2)
        self.assertEqual(h.latest_id(), 2)

    def test_beep_is_a_short_wav(self):
        with wave.open(io.BytesIO(beep_wav())) as w:
            self.assertLess(w.getnframes() / w.getframerate(), 0.3)
        self.assertEqual(to_wav(b"\0\0" * 10)[:4], b"RIFF")

    def test_features_shape(self):
        self.assertEqual(Features().fixed(speechy(0.5)).shape, (62, 39))   # short audio is padded


class PersonaTests(unittest.TestCase):
    def test_switch_validate_and_remember(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Config(persona_file=os.path.join(d, "p.json"))
            p = Persona(cfg)
            self.assertEqual(p.mode, "claude")
            p.update(mode="tars", humor=60)
            for bad in ({"mode": "hal"}, {"humor": 101}, {"honesty": "lots"}, {"humor": True}):
                with self.assertRaises(ValueError):
                    p.update(**bad)
            again = Persona(cfg)
            self.assertEqual(again.to_dict(), {"mode": "tars", "honesty": 90, "humor": 60})

    def test_screen_title_follows_mode(self):
        p = Persona(Config(persona_file=""))
        d = Display(MockFramebuffer(), Config(), legs=FakeLegs(), persona=p, clock=Clock())
        claude = d.render(5.0)
        p.update(mode="tars")
        self.assertNotEqual(claude.tobytes(), d.render(5.0).tobytes())


class HeardServerTests(unittest.TestCase):
    def setUp(self):
        legs, _, _ = make_legs()
        self.heard = Heard()
        self.persona = Persona(Config(persona_file=""))
        self.server = make_server(legs, "127.0.0.1", 0, heard=self.heard, persona=self.persona)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def req(self, path, body=None, ctype="application/json"):
        r = urllib.request.Request(self.url + path, data=body, method="POST" if body is not None else "GET",
                                   headers={"Content-Type": ctype})
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_typed_and_spoken_messages_round_trip(self):
        code, headers, _ = self.req("/heard?after=0&wait=0.1")
        self.assertEqual((code, headers["X-Heard-Id"]), (204, "0"))
        self.assertEqual(self.req("/heard", b'{"text": "  what   do you see "}')[0], 200)
        code, headers, body = self.req("/heard?after=0&wait=1")
        self.assertEqual((code, headers["X-Heard-Id"], json.loads(body)), (200, "1", {"text": "what do you see"}))
        wav = to_wav(b"\0\0" * 100)
        self.assertEqual(self.req("/heard", wav, "audio/wav")[0], 200)
        code, headers, body = self.req("/heard?after=1&wait=1")
        self.assertEqual((headers["Content-Type"], body), ("audio/wav", wav))
        for bad in (b'{"text": ""}', b'{"text": 3}'):
            self.assertEqual(self.req("/heard", bad)[0], 400)
        self.assertEqual(self.req("/heard", b"nope", "audio/wav")[0], 400)
        self.assertEqual(self.req("/heard?after=x")[0], 400)

    def test_persona_endpoint(self):
        self.assertEqual(json.loads(self.req("/persona")[2])["mode"], "claude")
        code, _, body = self.req("/persona", b'{"mode": "tars", "honesty": 80}')
        self.assertEqual((code, json.loads(body)), (200, {"mode": "tars", "honesty": 80, "humor": 75}))
        self.assertEqual(self.req("/persona", b'{"mode": "hal"}')[0], 400)
        self.assertEqual(self.req("/persona", b'{"sarcasm": 50}')[0], 400)
        self.assertEqual(json.loads(self.req("/status")[2])["persona"]["mode"], "tars")


class BalanceTests(unittest.TestCase):
    """Dec 29: servo play means a turn doesn't always land the same, so he feels for it as he goes."""

    def turn(self, leans, name="turn_left", times=1, **kw):
        """leans: what each new reading says (the last one repeats)."""
        legs, pwm, _ = make_legs(**kw)
        n, frames, real = [0], [], legs._keyframe

        def lean():
            n[0] += 1
            return n[0], leans(len(frames)) if callable(leans) else leans[min(n[0], len(leans)) - 1]

        def keyframe(pose, speed, abortable=True):
            frames.append((tuple(pose), speed))
            real(pose, speed, abortable)
        legs.lean, legs._keyframe, legs._pause = lean if leans else None, keyframe, lambda s: None
        legs.start(name, times)
        self.assertTrue(wait_for(lambda: not legs.busy()))
        return legs, frames

    def test_upright_he_turns_just_as_before(self):
        plain, a = self.turn(None)
        steady, b = self.turn([0.5])
        self.assertEqual(a, b)
        self.assertEqual((steady.status()["completed"], steady.balance["did"]), (1, "steady"))
        self.assertEqual(plain.balance["lean"], [None] * 6)

    def test_he_swings_slower_while_hes_up_high_and_nothing_else_changes(self):
        from tars.moves import MOVES
        for name in ("turn_left", "turn_right"):
            _, frames = self.turn([0.5], name=name)
            asked = [st[4] for st in MOVES[name]["steps"]]
            self.assertEqual([round(f[1] / a, 2) for f, a in zip(frames, asked)], [1, 1, 0.5, 1, 1, 1])
        _, frames = self.turn([0.5], name="step_forward")
        self.assertGreater(min(f[1] for f in frames), 0.5)     # his steps are as G set them

    def test_leaning_before_the_legs_swing_calls_it_off(self):
        legs, frames = self.turn(lambda k: 16.0 if k == 2 else 0.5, times=3)
        self.assertEqual(len(frames), 3)                      # start, up, and back to standing
        self.assertEqual(frames[-1][0], (50, 50, 50, 50))
        self.assertEqual((legs.status()["completed"], legs.balance["did"]), (0, "called it off"))

    def test_leaning_once_theyve_swung_he_goes_down_gently_instead(self):
        _, plain = self.turn(None)
        legs, frames = self.turn(lambda k: 16.0 if k == 3 else 0.5)
        self.assertEqual([f[0] for f in frames], [f[0] for f in plain])     # never swung back in the air
        self.assertEqual(frames[3][1], plain[3][1] / 2)
        self.assertEqual(frames[4][1], plain[4][1])                         # steady again: normal speed
        self.assertEqual((legs.status()["completed"], legs.balance["did"]), (1, "slowed down"))

    def test_he_waits_for_the_rocking_to_stop_but_not_forever(self):
        legs, _ = self.turn([9.0, 2.0, 6.0, 3.0, 3.2])
        self.assertEqual(legs.balance["lean"][0], 3.2)
        legs, frames = self.turn([1.0, 6.0] * 500)
        self.assertEqual((len(frames), legs.balance["did"]), (6, "slowed down"))

    def test_steps_and_a_stuck_sensor(self):
        legs, _ = self.turn([20.0], name="step_forward")
        self.assertIsNone(legs.balance)                       # only turns
        legs, _, _ = make_legs()
        legs.lean = lambda: (7, 3.0)                          # the same reading over and over isn't "still"
        self.assertEqual(legs._steady(), (False, 3.0))

    def test_only_a_fresh_calibrated_tilt_counts(self):
        from tars.sensors import Sensors
        import tempfile
        legs, now = FakeLegs(), [0.0]
        d = tempfile.mkdtemp()
        tilt = type("T", (), {"gravity": lambda self: (0.0, 0.0, 1.0)})()
        s = Sensors(None, tilt, legs=legs, calibration=os.path.join(d, "c.json"), use_file=os.path.join(d, "u.json"), clock=lambda: now[0])
        self.assertIsNone(legs.lean())
        s.update()
        self.assertIsNone(legs.lean())                        # never calibrated: "upright" is a guess
        s.up_saved = True
        self.assertEqual(legs.lean(), (1, 0.0))
        now[0] = 1.0
        self.assertIsNone(legs.lean())                        # the sensor's gone quiet
        s.update()
        s.use["tilt"] = False
        self.assertIsNone(legs.lean())                        # switched off in Endurance


if __name__ == "__main__":
    unittest.main()


class AfterAPiRestartTests(unittest.TestCase):
    """The PC keeps its place ("after 57") when the Pi restarts and counts from 1 again:
    the first things said after the restart must still reach it."""

    def test_heard(self):
        from tars.wake import Heard
        h = Heard()
        h.add("hello again", "text")                     # message 1 on the fresh Pi
        self.assertEqual(h.wait_after(57, 0), (1, "text", "hello again"))
        self.assertIsNone(h.wait_after(1, 0))
        self.assertIsNone(h.wait_after(10**9, 0))       # "skip to now" still skips

    def test_transcript(self):
        from tars.transcript import Transcript
        t = Transcript()
        t.add("TARS", "Back online.", "said")
        self.assertEqual([i["text"] for i in t.after(500)], ["Back online."])
        self.assertEqual(t.after(1), [])


class OnDemandCameraTests(unittest.TestCase):
    """The camera is off until a picture's wanted, warm for a while after, off when asleep."""

    def setUp(self):
        from tars.camera import OnDemandCamera
        self.now = [100.0]
        self.made = []

        def factory():
            cam = MockCamera(fps=20)
            self.made.append(cam)
            return cam
        self.cam = OnDemandCamera(factory, keep_warm_s=60, settle_s=0.2, clock=lambda: self.now[0])

    def tearDown(self):
        self.cam.close()

    def test_off_until_a_picture_then_warm_then_off(self):
        self.assertFalse(self.cam.on)
        self.assertIsNone(self.cam.last_photo())
        jpeg = self.cam.snapshot()
        self.assertTrue(jpeg.startswith(b"\xff\xd8"))
        self.assertTrue(self.cam.on)
        self.assertEqual(self.cam.last_photo()[0], 1)
        self.now[0] += 30
        self.assertFalse(self.cam.tick())          # still warm: another look may follow
        self.cam.snapshot()
        self.assertEqual(len(self.made), 1)        # same camera, no restart
        self.now[0] += 61
        self.assertTrue(self.cam.tick())
        self.assertFalse(self.cam.on)
        self.assertTrue(self.made[0].closed)       # really switched off
        self.assertEqual(self.cam.last_photo()[0], 2)   # the last picture is still there

    def test_live_view_holds_it_on(self):
        self.cam.hold()
        self.now[0] += 600
        self.assertFalse(self.cam.tick())
        self.cam.release()
        self.now[0] += 61
        self.assertTrue(self.cam.tick())

    def test_asleep_camera_off_but_he_can_still_choose_a_picture(self):
        self.cam.snapshot()
        self.cam.off()
        self.assertFalse(self.cam.on)
        self.assertIsNotNone(self.cam.snapshot())  # his choice, even dozing
        self.cam.turn_on()

    def test_server(self):
        legs = Legs(MockPCA9685(), Config(positions_file=""))
        server = make_server(legs, "127.0.0.1", 0, camera=self.cam)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + "/last.jpg", timeout=5)
            self.assertEqual(e.exception.code, 404)
            self.assertFalse(self.cam.on)                 # asking for the last one doesn't look
            with urllib.request.urlopen(base + "/snapshot.jpg", timeout=10) as r:
                self.assertEqual(r.headers["Content-Type"], "image/jpeg")
            with urllib.request.urlopen(base + "/last.jpg", timeout=5) as r:
                self.assertEqual(r.headers["X-Photo-Number"], "1")
            with urllib.request.urlopen(base + "/status", timeout=5) as r:
                photo = json.loads(r.read())["photo"]
            self.assertTrue(photo["on"])
            self.assertEqual(photo["last_photo"]["n"], 1)
        finally:
            server.shutdown()
            server.server_close()


class WatcherTests(unittest.TestCase):
    def test_counts_a_change_only_when_the_view_really_changes(self):
        from tars.watch import Watcher, difference
        flat = [100] * (32 * 24)
        self.assertEqual(difference(flat, flat), 0.0)
        brighter = [140] * (32 * 24)                       # exposure drift, nothing moved
        self.assertLess(difference(flat, brighter), 0.15)
        moved = [100] * (32 * 12) + [220] * (32 * 12)      # half the view changed
        self.assertGreater(difference(flat, moved), 0.3)

        frames = [flat, flat, moved]

        class Cam:
            def peek(self):
                return b"jpeg"
        import tars.watch as w
        real = w.thumbnail
        w.thumbnail = lambda jpeg: frames.pop(0)
        try:
            watcher = Watcher(Cam(), threshold=0.15, clock=lambda: 50.0)
            watcher.glance()
            watcher.glance()
            self.assertEqual(watcher.status()["changes"], 0)
            watcher.glance()
            self.assertEqual(watcher.status()["changes"], 1)
        finally:
            w.thumbnail = real

    def test_peek_leaves_the_camera_off_and_isnt_his_last_look(self):
        from tars.camera import OnDemandCamera
        cam = OnDemandCamera(lambda: MockCamera(fps=20), settle_s=0.1)
        try:
            self.assertTrue(cam.peek().startswith(b"\xff\xd8"))
            self.assertFalse(cam.on)
            self.assertIsNone(cam.last_photo())
            cam.off()                                      # asleep: a glance still works
            self.assertIsNotNone(cam.peek())
        finally:
            cam.close()


class LogBufferTests(unittest.TestCase):
    def test_lines_are_numbered_and_fetched_after_an_id(self):
        import io
        from tars import logbuf
        buf = logbuf.LogBuffer(max_lines=3, clock=lambda: 0)
        tee = logbuf._Tee(io.StringIO(), buf)
        tee.write("one\ntw")
        tee.write("o\n\nthree\nfour\n")              # blank lines skipped, last 3 kept
        got = buf.after(0)
        self.assertEqual([t.split("  ", 1)[1] for _, t in got["lines"]], ["two", "three", "four"])
        self.assertEqual(got["last"], 4)
        self.assertEqual([i for i, _ in buf.after(3)["lines"]], [4])

    def test_log_endpoint(self):
        from tars import logbuf
        logbuf.BUFFER.add("hello from the Pi")
        legs = Legs(MockPCA9685(), Config(positions_file=""))
        server = make_server(legs, "127.0.0.1", 0, cfg=Config())
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/log?after=0"
            with urllib.request.urlopen(url, timeout=5) as r:
                got = json.loads(r.read())
        finally:
            server.shutdown()
            server.server_close()
        self.assertTrue(any("hello from the Pi" in t for _, t in got["lines"]))


class ClipTests(unittest.TestCase):
    def test_a_clip_is_frames_spread_over_time(self):
        from tars.camera import OnDemandCamera
        cam = OnDemandCamera(lambda: MockCamera(fps=20), settle_s=0.05)
        try:
            got = cam.clip(1.0, 4)
            self.assertEqual(len(got), 4)
            self.assertTrue(all(j.startswith(b"\xff\xd8") for _, j in got))
            self.assertGreaterEqual(got[-1][0], 0.9)
            self.assertIs(cam.last_photo()[2], got[-1][1])
        finally:
            cam.close()

    def test_clip_endpoint(self):
        from tars.camera import OnDemandCamera
        cam = OnDemandCamera(lambda: MockCamera(fps=20), settle_s=0.05)
        legs = Legs(MockPCA9685(), Config(positions_file=""))
        server = make_server(legs, "127.0.0.1", 0, camera=cam, cfg=Config())
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with urllib.request.urlopen(base + "/clip?seconds=0.5&frames=3", timeout=10) as r:
                frames = json.loads(r.read())["frames"]
            self.assertEqual(len(frames), 3)
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(base + "/clip?seconds=x", timeout=10)
        finally:
            server.shutdown()
            server.server_close()
            cam.close()


class CameraReuseTests(unittest.TestCase):
    """The real camera is set up once, then paused and resumed: setting it up from scratch
    every couple of minutes held up the rest of TARS's program."""

    def test_set_up_once_then_paused_and_resumed(self):
        from tars.camera import OnDemandCamera
        made = []

        class Pausable(MockCamera):
            paused = False
            pauses = resumes = 0

            def pause(self):
                self.paused = True
                self.pauses += 1

            def resume(self):
                self.paused = False
                self.resumes += 1

        def factory():
            made.append(Pausable(fps=20))
            return made[-1]
        cam = OnDemandCamera(factory, settle_s=0.05)
        try:
            for _ in range(3):
                self.assertIsNotNone(cam.peek())
                self.assertFalse(cam.on)              # glance done: sensor paused
            self.assertEqual(len(made), 1)            # set up only once
            self.assertEqual((made[0].pauses, made[0].resumes), (3, 2))
            cam.snapshot()
            self.assertTrue(cam.on)
        finally:
            cam.close()
        self.assertTrue(made[0].closed)               # shut down for good at the end


class VitalsTests(unittest.TestCase):
    def test_power_flags(self):
        from tars.vitals import power_flags
        self.assertEqual(power_flags(lambda: "0"), {"undervoltage_now": False, "throttled_now": False,
                                                     "undervoltage_since_boot": False})
        p = power_flags(lambda: "throttled=0x50005")
        self.assertTrue(p["undervoltage_now"] and p["throttled_now"] and p["undervoltage_since_boot"])

    def test_wifi_and_battery(self):
        import tempfile
        from tars.vitals import wifi, battery_percent
        f = tempfile.NamedTemporaryFile("w", delete=False)
        f.write("Inter-| sta-|   Quality        |   Discarded packets\n face | tus | link level noise |"
                "  nwid  crypt\n wlan0: 0000   70.  -21.  -256        0      0\n")
        f.close()
        self.assertEqual(wifi(f.name), {"signal_dbm": -21, "quality": "excellent"})
        self.assertIsNone(wifi("/nonexistent"))
        self.assertEqual(battery_percent(12.6), 100)
        self.assertEqual(battery_percent(11.3), 50)
        self.assertEqual(battery_percent(9.0), 0)


class HealthTests(unittest.TestCase):
    def test_every_part_is_reported(self):
        from tars.camera import OnDemandCamera
        cam = OnDemandCamera(lambda: MockCamera(fps=20), settle_s=0.05)
        legs = Legs(MockPCA9685(), Config(positions_file=""))
        server = make_server(legs, "127.0.0.1", 0, camera=cam, cfg=Config(sensors_enabled=False),
                             startup={"Speaker": "no sound card", "Screen": "no /dev/fb1"})
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/health?test=1",
                                        timeout=10) as r:
                checks = {c["part"]: c for c in json.loads(r.read())["checks"]}
        finally:
            server.shutdown()
            server.server_close()
            cam.close()
        self.assertEqual(checks["camera"]["state"], "ok")
        self.assertIn("test picture", checks["camera"]["detail"])
        self.assertEqual(checks["speaker"]["state"], "not fitted")
        self.assertIn("no sound card", checks["speaker"]["detail"])
        self.assertEqual(checks["screen"]["detail"], "no /dev/fb1")
        self.assertEqual(checks["distance and tilt sensors"]["state"], "not fitted")
        for part in ("servo board (legs)", "microphone", "wake word (\"Hey TARS\")", "power supply",
                     "battery level", "Wi-Fi"):
            self.assertIn(part, checks)


class SoundCardTests(unittest.TestCase):
    def test_finds_the_usb_card(self):
        import tempfile
        from tars.config import Config, resolve_audio, usb_sound_card
        f = tempfile.NamedTemporaryFile("w", delete=False)
        f.write(" 0 [Headphones     ]: bcm2835_headphonbcm2835 Headphones - bcm2835 Headphones\n"
                "                      bcm2835 Headphones\n"
                " 2 [Device         ]: USB-Audio - USB Audio Device\n"
                "                      Generic USB Audio Device at usb-0000:01:00.0-1.3, full speed\n")
        f.close()
        self.assertEqual(usb_sound_card(f.name), "plughw:CARD=Device,DEV=0")
        cfg = resolve_audio(Config(audio_in_device="default", audio_out_device="auto"), f.name)
        self.assertEqual(cfg.audio_in_device, "plughw:CARD=Device,DEV=0")
        self.assertEqual(cfg.audio_out_device, "plughw:CARD=Device,DEV=0")
        named = resolve_audio(Config(audio_in_device="plughw:1,0"), f.name)
        self.assertEqual(named.audio_in_device, "plughw:1,0")            # a named one is kept
        self.assertEqual(resolve_audio(Config(), "/nonexistent").audio_in_device, "default")


class NoSoundCardYetTests(unittest.TestCase):
    def test_reported_as_not_fitted_and_picked_up_when_plugged_in(self):
        import tempfile
        from tars import health
        from tars.config import Config, refresh_audio, resolve_audio
        cards = tempfile.NamedTemporaryFile("w", delete=False)
        cards.write(" 0 [Headphones     ]: bcm2835_headphonbcm2835 Headphones - bcm2835 Headphones\n")
        cards.close()
        cfg = resolve_audio(Config(), cards.name)
        checks = {c["part"]: c for c in health.checks(cfg, {}, mic=object(), speaker=None)}
        self.assertEqual(checks["microphone"]["state"], "not fitted")
        self.assertEqual(checks["wake word (\"Hey TARS\")"]["state"], "not fitted")
        with open(cards.name, "a") as f:                                  # plugged in
            f.write(" 2 [Device         ]: USB-Audio - USB Audio Device\n")
        self.assertEqual(refresh_audio(cfg, cards.name), "plughw:CARD=Device,DEV=0")
        self.assertEqual(cfg.audio_out_device, "plughw:CARD=Device,DEV=0")
        checks = {c["part"]: c for c in health.checks(cfg, {}, mic=object(), speaker=None)}
        self.assertEqual(checks["microphone"]["state"], "ok")


class AcknowledgeTests(unittest.TestCase):
    def test_wake_reply_is_spoken_not_logged(self):
        from tars.audio import Speaker
        sp = Speaker.__new__(Speaker)
        played = []
        sp.play_wav = played.append
        sp._piper = type("P", (), {"wav": lambda self, t, mood=None, speed=None: b"RIFF....WAVE" + t.encode() + str(mood).encode()})()
        self.assertTrue(sp.acknowledge("Yes, you called?"))
        self.assertEqual(played, [b"RIFF....WAVEYes, you called?None"])
        sp.acknowledge("Yes?", "joy")
        self.assertEqual(played[-1], b"RIFF....WAVEYes?joy")
        sp._piper = None
        self.assertFalse(sp.acknowledge("Yes, you called?"))   # no voice: caller beeps instead


class RespellTests(unittest.TestCase):
    def test_fillers_get_a_spelling_the_voice_says_right(self):
        from tars.audio import PiperVoiceEngine
        e = PiperVoiceEngine.__new__(PiperVoiceEngine)
        e.respell = {"hmm": "hmmm", "uh": "uhh"}
        self.assertEqual(e.respelled("Hmm. Uh, let me check."), "Hmmm. Uhh, let me check.")
        self.assertEqual(e.respelled("uh-oh, huh, shmm"), "uh-oh, huh, shmm")


class SpeakerSoundTests(unittest.TestCase):
    def test_tars_ai_sound_is_16k_full_and_clipped(self):
        import io, wave, numpy as np
        from tars.audio import speaker_sound
        sr = 22050
        x = (np.sin(np.arange(sr) * 2 * np.pi * 200 / sr) * 0.2 * 32767).astype("<i2")
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(x.tobytes())
        with wave.open(io.BytesIO(speaker_sound(b.getvalue(), 1.5))) as w:
            self.assertEqual(w.getframerate(), 16000)
            y = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        self.assertAlmostEqual(len(y), 16000, delta=2)
        self.assertGreater((np.abs(y) >= 32700).mean(), 0.2)    # pushed past full: tops clipped


class ReverbTests(unittest.TestCase):
    def test_adds_a_fading_tail_without_clipping(self):
        import io, wave, numpy as np
        from tars.audio import add_reverb
        sr = 16000
        x = np.zeros(sr, np.float32); x[1000:3000] = np.sin(np.arange(2000) * 0.3) * 0.9
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((x * 32767).astype("<i2").tobytes())
        with wave.open(io.BytesIO(add_reverb(b.getvalue(), 0.3, 0.35))) as w:
            y = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        self.assertEqual(len(y), sr + int(sr * 0.35))           # tail added, nothing cut
        self.assertGreater(np.abs(y[3200:5000]).max(), 0.01)    # it rings after the sound stops
        self.assertLessEqual(np.abs(y).max(), 0.99)


class WakeVoiceTests(unittest.TestCase):
    def test_mood_is_saved_and_checked(self):
        import os, tempfile
        from types import SimpleNamespace
        from tars.levels import WakeVoice
        f = os.path.join(tempfile.mkdtemp(), "w.json")
        wv = WakeVoice(SimpleNamespace(wake_reply_mood="joy", wake_voice_file=f))
        self.assertEqual(wv.get(), "joy")
        seen = []
        wv.on_change = seen.append
        wv.set("curiosity")
        self.assertEqual(WakeVoice(SimpleNamespace(wake_reply_mood="joy", wake_voice_file=f)).get(), "curiosity")
        self.assertEqual(seen, ["curiosity"])
        with self.assertRaises(ValueError):
            wv.set("sleepy")


class BeatTests(unittest.TestCase):
    def test_beats_become_silence_and_leave_the_written_line(self):
        import io, wave
        from tars.audio import PiperVoiceEngine, without_beats
        e = PiperVoiceEngine.__new__(PiperVoiceEngine)
        made = []

        def fake(text, emotion=None):
            made.append(text)
            b = io.BytesIO()
            with wave.open(b, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(b"\1\0" * 1600)             # 0.1 s of "speech"
            return b.getvalue()
        e._wav_uncached = fake
        e.respell, e.reverb, e.length_scale = {}, 0, 1.0
        out = e.wav("Humor setting [beat] seventy five percent. [long pause] Kidding.")
        self.assertEqual(made, ["Humor setting", "seventy five percent.", "Kidding."])
        with wave.open(io.BytesIO(out)) as w:
            secs = w.getnframes() / w.getframerate()
        self.assertAlmostEqual(secs, 0.3 + 0.6 + 1.2, places=2)
        self.assertEqual(without_beats("Wait [beat] for it [Pause] now"), "Wait for it now")


class LoudnessTests(unittest.TestCase):
    def engine(self):
        import io, wave
        from tars.audio import PiperVoiceEngine
        e = PiperVoiceEngine.__new__(PiperVoiceEngine)

        def fake(text, emotion=None):
            b = io.BytesIO()
            with wave.open(b, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes((10000).to_bytes(2, "little", signed=True) * 1600)   # steady level
            return b.getvalue()
        e._wav_uncached = fake
        e.respell, e.reverb, e.length_scale = {}, 0, 1.0
        e.base_db, e.loud_db, e.soft_db = -4.0, 4.0, -6.0
        return e

    @staticmethod
    def peaks(wav_bytes, pieces):
        import io, wave
        import numpy as np
        with wave.open(io.BytesIO(wav_bytes)) as w:
            a = np.abs(np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float))
        loud = a[a > 0]
        out, i = [], 0
        for _ in range(pieces):                    # each piece is 1600 samples of one level
            out.append(round(float(loud[i]))); i += 1600
        return out

    def test_moods_have_their_own_level_below_full(self):
        e = self.engine()
        self.assertEqual(e.level(), -4.0)
        self.assertEqual(e.level("anger"), 0.0)                 # never past full
        self.assertEqual(e.level("sadness"), -7.0)
        e.mood_loudness = {"joy": 3.0}
        self.assertEqual(e.level("joy"), -1.0)

    def test_loud_and_soft_tags_and_the_written_line(self):
        from tars.audio import without_beats
        e = self.engine()
        out = e.wav("Humor setting, [beat] [loud] seventy five percent. [soft] Kidding.")
        quiet, punch, aside = self.peaks(out, 3)
        self.assertGreater(punch, quiet * 1.5)                  # about +4 dB
        self.assertLess(aside, quiet * 0.6)                     # about -6 dB
        self.assertEqual(without_beats("Wait [beat] for [LOUD] it [soft] now"), "Wait for it now")
        # in an angry line there's no room above, so [loud] adds nothing past full
        angry = e.wav("Stop [loud] right now.", "anger")
        a, b = self.peaks(angry, 2)
        self.assertEqual(a, b)

    def test_mood_loudness_is_saved_and_checked(self):
        import tempfile
        from tars.levels import MoodLoudness

        class Cfg:
            mood_loudness_file = os.path.join(tempfile.mkdtemp(), "m.json")
        m = MoodLoudness(Cfg())
        self.assertEqual(m.get()["anger"], 4)                   # built-in default
        self.assertEqual(m.set("anger", 6)["anger"], 6)
        self.assertEqual(MoodLoudness(Cfg()).get()["anger"], 6)
        self.assertEqual(m.set("anger", None)["anger"], 4)
        with self.assertRaises(ValueError):
            m.set("anger", 20)


class LineSpeedTests(unittest.TestCase):
    def test_a_line_can_carry_its_own_speed(self):
        from tars.audio import PiperVoiceEngine
        e = PiperVoiceEngine.__new__(PiperVoiceEngine)
        e.respell, e.reverb, e.length_scale = {}, 0, 1.0
        seen = []
        e._wav_uncached = lambda text, emotion=None: seen.append(round(e._length(), 2)) or b"RIFF"
        e.wav("One moment.", speed=125)
        e.wav("One moment.")                       # not the cached fast one: its own speed
        self.assertEqual(seen, [0.8, 1.0])
        self.assertEqual(e._length(), 1.0)          # nothing left over

    def test_wake_reply_speed_is_saved(self):
        import os, tempfile
        from types import SimpleNamespace
        from tars.levels import WakeVoice
        f = os.path.join(tempfile.mkdtemp(), "w.json")
        wv = WakeVoice(SimpleNamespace(wake_reply_mood="joy", wake_voice_file=f))
        self.assertIsNone(wv.speed())
        wv.set_speed(130)
        wv.set("curiosity")
        again = WakeVoice(SimpleNamespace(wake_reply_mood="joy", wake_voice_file=f))
        self.assertEqual((again.get(), again.speed()), ("curiosity", 130))
        again.set_speed(None)
        self.assertIsNone(again.speed())


class MoodSpeedTests(unittest.TestCase):
    def test_mood_speed_unless_the_type_has_its_own(self):
        from tars.audio import PiperVoiceEngine
        e = PiperVoiceEngine.__new__(PiperVoiceEngine)
        e.respell, e.reverb, e.length_scale = {}, 0, 1.0
        e.mood_speeds = {"joy": 125}
        seen = []
        e._wav_uncached = lambda text, emotion=None: seen.append(round(e._length(), 2)) or b"RIFF"
        e.wav("Yes!", "joy")                 # excited: its own speed
        e.wav("Yes.")                        # normal: his overall speed
        e.wav("Yes!!", "joy", speed=100)     # a type speed wins over the mood's
        self.assertEqual(seen, [0.8, 1.0, 1.0])

    def test_saved(self):
        import os, tempfile
        from types import SimpleNamespace
        from tars.levels import MoodSpeeds
        f = os.path.join(tempfile.mkdtemp(), "m.json")
        ms = MoodSpeeds(SimpleNamespace(mood_speeds_file=f))
        ms.set("joy", 115)
        ms.set("sadness", 85)
        ms.set("joy", None)
        self.assertEqual(MoodSpeeds(SimpleNamespace(mood_speeds_file=f)).get(), {"sadness": 85})
        with self.assertRaises(ValueError):
            ms.set("sleepy", 100)


class WakeLearnTests(unittest.TestCase):
    def test_labels(self):
        import os, tempfile, json
        from tars.wake_learn import SampleLog
        f = os.path.join(tempfile.mkdtemp(), "s.jsonl")
        log = SampleLog(f)
        x = [0.1] * 78
        log.seen(x, 0.5, 0.6, now=100.0)          # near miss...
        log.woke(x, 0.8, spoke=True, now=103.0)   # ...then a real wake: both his
        log.seen(x, 0.45, 0.6, now=200.0)         # near miss, nothing after
        log.seen(x, 0.1, 0.6, now=210.0)          # settles it as a "no"; ordinary talk too
        log.woke(x, 0.7, spoke=False, now=300.0)  # false wake
        kinds = [(s["kind"], s["y"]) for s in log.all()]
        self.assertEqual(kinds, [("missed", 1), ("wake", 1), ("near", 0), ("talk", 0), ("false_wake", 0)])
        self.assertEqual(log.counts(), {"yes": 2, "no": 3})

    def test_personal_model_nudges_within_k(self):
        from tars.wake_learn import PersonalModel
        m = PersonalModel({"mean": [0] * 3, "std": [1] * 3, "w": [10, 0, 0], "b": 0, "k": 0.15})
        self.assertAlmostEqual(m.adjust(0.5, [5, 0, 0]), 0.65, places=2)
        self.assertAlmostEqual(m.adjust(0.5, [-5, 0, 0]), 0.35, places=2)
        with self.assertRaises(ValueError):
            PersonalModel({"mean": [0], "std": [1, 1], "w": [1], "b": 0})

    def test_detector_uses_it_and_keeps_fingerprints(self):
        from tars.wake_learn import PersonalModel
        det = Detector(threshold=0.7, model=lambda f: 0.6)
        w = speechy()
        hit, score = det.check(w, 10.0)
        self.assertFalse(hit)
        self.assertEqual(len(det.last_x), 78)
        n = len(det.last_x)
        det.personal = PersonalModel({"mean": [0] * n, "std": [1] * n, "w": [0] * n, "b": 30, "k": 0.2})
        det.reset()
        hit, score = det.check(w, 20.0)
        self.assertAlmostEqual(score, 0.8, places=2)   # his voice: pushed over the line
        self.assertTrue(hit)


class TrainedVoiceSettingsTests(unittest.TestCase):
    def test_trained_engine_uses_its_own_settings(self):
        from tars import audio
        from tars.config import Config
        seen = {}
        class Fake:
            def __init__(self, *a, **kw):
                seen["args"], seen["kw"] = a, kw
        real = audio.PiperVoiceEngine
        audio.PiperVoiceEngine = Fake
        try:
            audio.trained_engine("m.onnx", Config(), drive=2.0)
        finally:
            audio.PiperVoiceEngine = real
        a = seen["args"]
        self.assertEqual(a[2], 1.0)       # pace
        self.assertEqual(a[3], 0.15)      # natural timing
        self.assertEqual(a[5], 0.35)      # sentence pause
        self.assertEqual(a[7], 2.0)       # drive, overridden
        self.assertFalse(a[8])            # not chopped at commas
        self.assertTrue(seen["kw"]["hesitations"].endswith("hesitations"))   # beside the model


class HesitationTests(unittest.TestCase):
    def tone(self, rate=22050, s=0.3):
        import numpy as np
        a = (np.sin(np.arange(int(rate * s)) / 5) * 6000).astype("<i2")
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(a.tobytes())
        return out.getvalue()

    def test_hmm_in_a_line_plays_his_real_sound(self):
        from tars.audio import PiperVoiceEngine, HES_RE, hesitation_kind
        self.assertEqual([hesitation_kind(m.group(1)) for m in HES_RE.finditer("Hmm. Umm, uh... Hmmm")],
                         ["hmm", "um", "uh", "hmm"])
        self.assertIsNone(HES_RE.search("The human was here. Um-brella. Huh."))   # words stay words
        e = PiperVoiceEngine.__new__(PiperVoiceEngine)
        made = []
        e.sample_rate, e.drive, e.reverb, e.respell = 22050, 0.0, 0.0, {}
        e.hesitations, e._hes_turn = {"hmm": [self.tone(16000)]}, {}
        e._wav_uncached = lambda t, emo=None: made.append(t) or self.tone()
        e.reverb_room, e.CACHE_MAX_CHARS, e.length_scale = 0.35, 120, 1.0
        out = e.wav("Hmm. Let me think about that.")
        self.assertEqual(made, ["Let me think about that."])     # the sound wasn't read out
        with wave.open(io.BytesIO(out)) as w:
            self.assertGreater(w.getnframes() / w.getframerate(), 0.7)   # sound + gap + words
        e.hesitations = {"uh": [self.tone(16000)]}                 # no real hmm: the word is said
        made.clear()
        e.wav("Hmm. Okay.")
        self.assertEqual(made, ["hmm", "Okay."])


class SpeechDetectorTests(unittest.TestCase):
    def test_windows_state_and_threshold(self):
        import numpy as np
        from tars import vad
        calls = []

        class Session:
            def run(self, _out, feeds):
                calls.append(feeds["input"].shape)
                return [np.array([[0.9]], np.float32), feeds["state"]]
        d = vad.SpeechDetector(session=Session())
        pcm = (np.ones(1600) * 1000).astype("<i2").tobytes()      # 0.1 s
        self.assertTrue(d.speaking(pcm))
        self.assertEqual(len(calls), 3)                            # 3 windows of 512, 64 left over
        self.assertEqual(calls[0], (1, 576))                       # context + window
        d.prob(pcm)
        self.assertEqual(len(calls), 6)                            # leftover carried: 1664 -> 3

    def test_no_model_means_none_and_a_download(self):
        import tempfile
        from tars import vad
        d = tempfile.mkdtemp()
        got = []
        self.assertIsNone(vad.load(d, fetch=lambda u: got.append(u) or b"x", background=False))
        self.assertEqual(got, [vad.URL])                           # tried, too small: not saved
        self.assertFalse(os.path.exists(vad.model_path(d)))

    def test_room_noise_doesnt_keep_the_recording_open(self):
        import numpy as np
        from tars.wake import WakeListener, Detector, Heard
        loud = (np.sin(np.arange(1600) / 3) * 8000).astype("<i2").tobytes()

        class Stream:
            def __init__(self):
                self.n = 0

            def read(self, n):
                self.n += 1
                return loud                                        # never quiet: a fan
        class Speech:
            def __init__(self):
                self.n = 0

            def reset(self):
                pass

            def speaking(self, pcm):
                self.n += 1
                return self.n <= 10                                # 1 s of you, then just the fan
        heard = Heard()
        lst = WakeListener(Stream(), Detector(model=lambda f: 0.0), heard)
        lst.speech = Speech()
        lst._capture(acknowledge=False, max_s=12.0)
        self.assertLess(lst._stream.n, 40)                         # ended ~1.1 s after you stopped


class TuneFileTests(unittest.TestCase):
    def test_tuned_settings_beside_the_voice_are_used_and_kept_in_range(self):
        import tempfile
        from tars import audio
        from tars.config import Config
        d = tempfile.mkdtemp()
        with open(os.path.join(d, audio.TUNE_FILE), "w") as f:
            json.dump({"drive": 9, "pace": 1.2, "nonsense": 1}, f)
        self.assertEqual(audio.tuned(os.path.join(d, "TARS-trained.onnx")), {"drive": 4.0, "pace": 1.2})
        seen = {}

        class Fake:
            def __init__(self, *a, **kw):
                seen["a"] = a
        real = audio.PiperVoiceEngine
        audio.PiperVoiceEngine = Fake
        try:
            audio.trained_engine(os.path.join(d, "TARS-trained.onnx"), Config(), pace=0.9)
        finally:
            audio.PiperVoiceEngine = real
        self.assertEqual(seen["a"][2], 0.9)      # what's being tried wins
        self.assertEqual(seen["a"][7], 4.0)      # the saved overdrive, capped


class SoftDriveTests(unittest.TestCase):
    def test_soft_drive_keeps_quiet_ends_and_rate(self):
        import numpy as np
        from tars.audio import speaker_sound
        a = np.concatenate([np.sin(np.arange(4000) / 3) * 0.9, np.sin(np.arange(4000) / 3) * 0.05])
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
            w.writeframes((a * 32767).astype("<i2").tobytes())
        out = speaker_sound(buf.getvalue(), 2.5, rate=None, soft=True)
        with wave.open(io.BytesIO(out)) as w:
            self.assertEqual(w.getframerate(), 22050)              # not cut down to 16 kHz
            b = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2") / 32767
        self.assertLess(np.max(np.abs(b)), 0.98)                   # no flat-topped clip
        self.assertGreater(np.max(np.abs(b[4000:])), 0.1)          # the quiet tail is still there


class SpeedOnPaceTests(unittest.TestCase):
    def test_mood_speed_scales_the_trained_pace(self):
        from tars.audio import PiperVoiceEngine
        e = PiperVoiceEngine.__new__(PiperVoiceEngine)
        e.length_scale, e.respell, e.reverb, e.CACHE_MAX_CHARS = 1.2, {}, 0.0, 120
        e.hesitations = {}
        seen = []
        e._wav_uncached = lambda t, emo=None: seen.append(round(e._length(), 3)) or b""
        e.mood_speeds = {"joy": 120}
        e.wav("Hi.", "joy")
        e.speed_on_pace = True
        e.wav("Hey.", "joy")
        self.assertEqual(seen, [round(100 / 120, 3), round(1.2 * 100 / 120, 3)])


class ToneTests(unittest.TestCase):
    def test_bass_up_tin_down_same_length(self):
        import io, wave
        import numpy as np
        from tars import audio
        sr = 22050
        t = np.arange(sr) / sr
        x = (0.2 * np.sin(2 * np.pi * 120 * t) + 0.2 * np.sin(2 * np.pi * 1700 * t)).astype(np.float32)
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((x * 32767).astype("<i2").tobytes())
        self.assertEqual(audio.tone(b.getvalue()), b.getvalue())
        with wave.open(io.BytesIO(audio.tone(b.getvalue(), bass=6, tin=6))) as w:
            y = np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
        self.assertEqual(len(y), len(x))
        F, f = np.abs(np.fft.rfft(y)), np.fft.rfftfreq(len(y), 1 / sr)
        self.assertGreater(F[np.argmin(abs(f - 120))] / F[np.argmin(abs(f - 1700))], 2.5)
        self.assertEqual(audio.clean_tune({"bass": 40, "tin": -3}), {"bass": 12.0, "tin": 0.0})


class LegCalibrationTests(unittest.TestCase):
    def test_hold_and_live_calibration(self):
        legs, pwm, cfg = make_legs()
        self.assertEqual(legs.hold("left_leg", 320), 320)
        self.assertEqual(legs.calibration()["left_leg"]["now"], 320)
        self.assertFalse(legs.status()["released"])
        with self.assertRaises(ValueError):
            legs.hold("left_leg", 700)
        legs.set_calibration({"forward_left_leg": 210})
        self.assertEqual(legs.calibration()["left_leg"]["ends"][0], 210)

    def test_save_keeps_other_settings(self):
        import json, tempfile
        from tars import config as config_mod
        path = tempfile.mktemp(suffix=".json")
        with open(path, "w") as f:
            json.dump({"mock": True}, f)
        config_mod.save_legs(path, {"back_left_leg": 455.0})
        with open(path) as f:
            data = json.load(f)
        self.assertEqual(data, {"mock": True, "back_left_leg": 455})
        self.assertEqual(config_mod.load(path).back_left_leg, 455)
        with self.assertRaises(ValueError):
            config_mod.save_legs(path, {"mock": False})
        with self.assertRaises(ValueError):
            config_mod.save_legs(None, {"back_left_leg": 400})


class MoveSpeedTests(unittest.TestCase):
    def test_speed_saves_and_applies(self):
        import json, tempfile
        from tars import config as config_mod
        path = tempfile.mktemp(suffix=".json")
        config_mod.save_legs(path, {"move_time_scale": 0.5})
        self.assertEqual(json.load(open(path))["move_time_scale"], 0.5)
        with self.assertRaises(ValueError):
            config_mod.save_legs(path, {"move_time_scale": 0.1})


class SpeakWithPiperTests(unittest.TestCase):
    def test_piper_speech_reaches_the_speaker(self):
        # 0.66.0 left audio.py using time without importing it, so every Piper line failed
        # before it played (nothing out of the speaker, self-check NameError)
        import io as _io, wave as _wave
        from tars import audio
        buf = _io.BytesIO()
        with _wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
            w.writeframes(b"\0\0" * 2205)
        class FakePiper:
            def wav(self, text, emotion=None, speed=None):
                return buf.getvalue()
        sp = audio.Speaker.__new__(audio.Speaker)
        sp._piper = FakePiper()
        played = []
        sp._play = lambda b: played.append(b) or True
        self.assertTrue(sp._speak("Stand by."))
        self.assertEqual(len(played), 1)
        self.assertAlmostEqual(sp.speech_timing[1], 0.1, places=2)


class TwinScreenTests(unittest.TestCase):
    def test_left_types_at_speaking_pace_right_reads_out(self):
        import time
        from tars.display import Display, MockFramebuffer
        cfg = Config()
        class Sp: pass
        sp = Sp()
        line = "Humor setting, seventy five percent. Confirmed."
        sp.now_saying, sp.last_said = line, (1, line)
        sp.speech_timing = (time.monotonic() - 1.0, 4.0)       # a quarter of the way through
        d = Display(MockFramebuffer(480, 320), cfg, speaker=sp)
        shown, whole, typing = d._typed(0, d._state(0))
        self.assertTrue(typing)
        self.assertTrue(0 < len(shown) < len(line))
        im = d.render()
        self.assertEqual(im.size, (480, 320))
        cols = {px for px in im.getdata() if px != (0, 0, 0)}
        self.assertTrue(cols)                                  # something drawn, one hue only
        sp.speech_timing = (time.monotonic() - 10, 4.0)
        self.assertEqual(d._typed(0, d._state(0))[0], line)


class WakeModelTests(unittest.TestCase):
    def test_trained_model_used_only_when_there(self):
        import tempfile, os
        from tars import wake
        cfg = Config()
        self.assertEqual(wake.model_path(cfg), wake.MODEL)
        cfg.wake_model = os.path.join(tempfile.mkdtemp(), "hey_case.onnx")
        self.assertEqual(wake.model_path(cfg), wake.MODEL)          # not sent yet: Hey TARS
        open(cfg.wake_model, "wb").write(b"x")
        self.assertEqual(wake.model_path(cfg), cfg.wake_model)


class StepReachTests(unittest.TestCase):
    def test_reach_scales_only_the_forward_swing(self):
        from tars.legs import reach
        from tars.moves import MOVES
        steps = MOVES["step_forward"]["steps"]
        self.assertIs(reach(steps, 1.0), steps)
        far = reach(steps, 1.5)
        self.assertEqual(far[2], (70, 70, 50 - 27 * 1.5, 50 - 27 * 1.5, 0.9))   # 23 -> 9.5
        self.assertEqual([s[:2] for s in far], [s[:2] for s in steps])          # heights untouched
        self.assertEqual(reach([(50, 50, 10, 60, 0.9)], 2.0), [(50, 50, 1.0, 60, 0.9)])  # kept in range

    def test_reach_is_a_saved_setting(self):
        import json
        import tempfile
        from tars import config as config_mod
        path = tempfile.mktemp(suffix=".json")
        with open(path, "w") as f:
            json.dump({}, f)
        self.assertEqual(config_mod.save_legs(path, {"step_reach": 1.4})["step_reach"], 1.4)
        with self.assertRaises(ValueError):
            config_mod.save_legs(path, {"step_reach": 3})


class StepHeightTests(unittest.TestCase):
    def test_height_scales_the_push_and_pull_both_ways(self):
        from tars.legs import rock
        from tars.moves import MOVES
        steps = MOVES["step_forward"]["steps"]
        self.assertIs(rock(steps, 1.0), steps)
        big = rock(steps, 1.5)
        self.assertEqual(big[2][:2], (80.0, 80.0))     # push down 70 -> 80
        self.assertEqual(big[3][:2], (20.0, 20.0))     # pull up 30 -> 20
        self.assertEqual([s[2:] for s in big], [s[2:] for s in steps])   # swings untouched
        self.assertEqual(rock([(95, 5, 50, 50, 0.9)], 2.0), [(100.0, 1.0, 50, 50, 0.9)])


class StepTimingTests(unittest.TestCase):
    def test_own_speeds_replace_each_keyframes_and_keep_pauses(self):
        from tars.legs import with_speeds
        from tars.moves import MOVES, speeds_of
        steps = MOVES["step_forward_lift"]["steps"]
        n = len(speeds_of("step_forward_lift"))
        self.assertEqual(len(MOVES["step_forward_lift"]["phases"]), n)
        mine = with_speeds(steps, [0.5] * n)
        self.assertEqual([s for s in mine if s[0] == "pause"], [s for s in steps if s[0] == "pause"])
        self.assertTrue(all(s[4] == 0.5 for s in mine if s[0] != "pause"))
        self.assertEqual([s[:4] for s in mine], [s[:4] for s in steps])
        self.assertIs(with_speeds(steps, [0.5]), steps)          # wrong count: built-in kept

    def test_timing_is_a_saved_setting(self):
        import json
        import tempfile
        from tars import config as config_mod
        from tars.moves import speeds_of
        path = tempfile.mktemp(suffix=".json")
        with open(path, "w") as f:
            json.dump({}, f)
        n = len(speeds_of("step_forward_lift"))
        saved = config_mod.save_legs(path, {"move_speeds": {"step_forward_lift": [0.4] * n}})
        self.assertEqual(saved["move_speeds"]["step_forward_lift"], [0.4] * n)
        self.assertEqual(config_mod.load(path).move_speeds["step_forward_lift"], [0.4] * n)
        with self.assertRaises(ValueError):
            config_mod.save_legs(path, {"move_speeds": {"step_forward_lift": [2.5] * n}})


class EveryPhaseMovesTests(unittest.TestCase):
    def test_every_tunable_phase_after_the_first_actually_moves(self):
        from tars.moves import MOVES, timed
        for name in timed(None):
            st = [s for s in MOVES[name]["steps"] if s[0] != "pause"]
            for i, (a, b, label) in enumerate(zip(st, st[1:], MOVES[name]["phases"][1:]), 1):
                if i == MOVES[name].get("look_at"):
                    continue                 # the hold stays put on purpose: its speed is how long
                self.assertNotEqual(a[:4], b[:4], f"{name}: {label} doesn't move, so its slider does nothing")


class StepPositionsTests(unittest.TestCase):
    def test_own_positions_replace_each_keyframe_and_still_end_standing(self):
        from tars.legs import with_poses
        steps = MOVES["step_forward_lift"]["steps"]
        moving = [s for s in steps if s[0] != "pause"]
        mine = [[60, 60, 45, 45]] * len(moving)
        out = with_poses(steps, mine)
        self.assertEqual([s for s in out if s[0] == "pause"], [s for s in steps if s[0] == "pause"])
        self.assertEqual(tuple(out[-1][:4]), STANCE)                # a stand added at the end
        self.assertEqual(out[1][:4], (60.0, 60.0, 45.0, 45.0))
        self.assertEqual(out[1][4], moving[1][4])                    # speeds kept
        self.assertIs(with_poses(steps, mine[:2]), steps)           # wrong count: built-in kept

    def test_own_positions_are_used_exactly_not_scaled(self):
        steps = MOVES["step_forward_lift"]["steps"]
        n = len([s for s in steps if s[0] != "pause"])
        poses = [[60, 60, 40, 40]] * (n - 1) + [[50, 50, 50, 50]]
        legs, pwm, cfg = make_legs(step_reach=2.0, step_height=2.0, move_poses={"step_forward_lift": poses})
        seen = []
        legs._keyframe = lambda p, s, abortable=True: seen.append(tuple(p))
        legs._run("step_forward_lift", 1)
        self.assertIn((60.0, 60.0, 40.0, 40.0), seen)

    def test_go_here_moves_to_one_position_and_holds(self):
        legs, pwm, cfg = make_legs(release_after_move=True)
        legs.go_pose([80, 80, 30, 30], 1.0)
        self.assertTrue(wait_for(lambda: not legs.busy()))
        pos = legs.status()["positions"]
        self.assertEqual(pos["left_height"], round(legs.percent_to_value("left_height", 80)))
        self.assertFalse(legs.status()["released"])                 # held there to look at
        with self.assertRaises(ValueError):
            legs.go_pose([50, 50], 0.5)

    def test_positions_are_a_saved_setting(self):
        import tempfile
        from tars import config as config_mod
        from tars.moves import speeds_of
        path = tempfile.mktemp(suffix=".json")
        with open(path, "w") as f:
            json.dump({}, f)
        n = len(speeds_of("step_forward_lift"))
        saved = config_mod.save_legs(path, {"move_poses": {"step_forward_lift": [[50, 50, 50, 50]] * n}})
        self.assertEqual(config_mod.load(path).move_poses["step_forward_lift"][0], [50.0, 50.0, 50.0, 50.0])
        self.assertEqual(len(saved["move_poses"]["step_forward_lift"]), n)
        with self.assertRaises(ValueError):
            config_mod.save_legs(path, {"move_poses": {"step_forward_lift": [[0, 50, 50, 50]] * n}})


def _test_go_here_and_positions_in_calibration(self):
    code, _, body = self.post("/calibrate_legs", json.dumps({"go": {"pose": [70, 70, 40, 40], "speed": 1}}).encode())
    self.assertEqual(code, 200, body)
    d = json.loads(body)
    self.assertEqual(d["went"], [70.0, 70.0, 40.0, 40.0])
    t = d["timing"]["step_forward_lift"]
    self.assertEqual(len(t["poses"]), len(t["phases"]))
    self.assertFalse(t["poses_mine"])
    code, _, body = self.post("/calibrate_legs", json.dumps({"go": {"pose": [1, 2]}}).encode())
    self.assertEqual(code, 400)


ServerTests.test_go_here_and_positions_in_calibration = _test_go_here_and_positions_in_calibration


class LookUpTests(unittest.TestCase):
    def test_six_steps_holds_for_the_look_and_ends_standing(self):
        from tars.moves import MOVES, HOLD_S
        mv = MOVES["look_up"]
        self.assertEqual(len(mv["phases"]), 6)
        self.assertEqual(mv["look_at"], 3)
        legs, pwm, cfg = make_legs(release_after_move=False)
        seen, slept = [], []
        real_pause = legs._pause
        legs._pause = lambda s: (seen.append(legs.status()["looking"]), slept.append(s), real_pause(0))
        legs.start("look_up")
        self.assertTrue(wait_for(lambda: not legs.busy()))
        self.assertEqual(seen, [True])                          # one hold, flagged as looking
        self.assertAlmostEqual(slept[0], HOLD_S / mv["steps"][3][4])
        self.assertFalse(legs.status()["looking"])
        self.assertEqual(legs.status()["positions"]["left_leg"], round(legs.percent_to_value("left_leg", 50)))


class FasterThanOneTests(unittest.TestCase):
    def test_speed_two_is_quicker_than_one_and_saves(self):
        import tempfile
        from tars import config as config_mod
        from tars.moves import speeds_of
        times = {}
        for sp in (1.0, 2.0):
            legs, pwm, cfg = make_legs()
            legs._keyframe((60, 60, 60, 60), 1.0)        # positions known (first move is slow)
            slept = []
            legs._sleep = slept.append
            legs._keyframe((80, 80, 30, 30), sp)
            times[sp] = sum(slept)
        self.assertLess(times[2.0], times[1.0] * 0.6)
        path = tempfile.mktemp(suffix=".json")
        with open(path, "w") as f:
            json.dump({}, f)
        n = len(speeds_of("step_forward_lift"))
        config_mod.save_legs(path, {"move_speeds": {"step_forward_lift": [2.0] * n}})
        with self.assertRaises(ValueError):
            config_mod.save_legs(path, {"move_speeds": {"step_forward_lift": [2.5] * n}})


class MissingDistanceSensorTests(unittest.TestCase):
    def test_says_which_one(self):
        from tars.sensors import describe_missing
        self.assertEqual(describe_missing(object(), object(), 17, [0x29, 0x30]), "")
        self.assertIn("front", describe_missing(None, object(), 17, [0x29, 0x68]))
        self.assertIn("GPIO17", describe_missing(object(), None, 17, [0x30, 0x68]))
        self.assertIn("0x68", describe_missing(None, None, 17, [0x68]))

    def test_tilt_only_is_not_called_fine(self):
        from tars.sensors import MockSensors, Sensors
        import tempfile, os
        s = Sensors(None, MockSensors(), calibration=os.path.join(tempfile.mkdtemp(), "c.json"))
        s.calibrate(samples=2)
        self.assertTrue(s.status()["missing"])


class SensorSwitchTests(unittest.TestCase):
    def make(self):
        from tars.sensors import MockSensors, Sensors
        import tempfile, os
        d = tempfile.mkdtemp()
        fake = MockSensors()
        return Sensors(fake, fake, calibration=os.path.join(d, "c.json"),
                       use_file=os.path.join(d, "u.json")), fake, d

    def test_floor_off_means_no_edge_and_no_blame(self):
        s, fake, d = self.make()
        s.calibrate(samples=2)
        fake.floor_mm = None                  # would be an edge
        s.update()
        self.assertTrue(s.edge())
        s.set_use(floor=False)
        s.update()
        self.assertFalse(s.edge())
        p = s.status()["parts"]
        self.assertEqual(p["floor"]["state"], "off")
        self.assertEqual(p["ahead"]["state"], "ok")
        self.assertEqual(p["tilt"]["state"], "ok")
        self.assertTrue(s.status()["calibrated"])

    def test_switches_are_remembered(self):
        from tars.sensors import Sensors
        import os
        s, fake, d = self.make()
        s.set_use(ahead=False)
        again = Sensors(fake, fake, calibration=os.path.join(d, "c.json"), use_file=os.path.join(d, "u.json"))
        self.assertFalse(again.use["ahead"])
        self.assertTrue(again.use["floor"])

    def test_tilt_off_never_falls(self):
        s, fake, d = self.make()
        s.calibrate(samples=2)
        s.set_use(tilt=False)
        fake.up = (1.0, 0.0, 0.0)
        for _ in range(5):
            s.update()
        self.assertFalse(s.fallen)

    def test_floor_that_sees_nothing_is_named(self):
        s, fake, d = self.make()
        s.calibrate(samples=2)
        fake.raw = {"floor": 8191, "ahead": 400}
        for _ in range(25):
            s.update()
        p = s.status()["parts"]
        self.assertEqual(p["floor"]["state"], "problem")
        self.assertIn("sees nothing", p["floor"]["detail"])
        self.assertEqual(p["ahead"]["state"], "ok")


class StopCountTests(unittest.TestCase):
    def test_a_pressed_stop_is_counted_but_a_sensors_isnt(self):
        legs = Legs(MockPCA9685(), Config(positions_file=""))
        server = make_server(legs, "127.0.0.1", 0, cfg=Config())
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        legs.stop()                                             # what the sensors do
        self.assertEqual(legs.status()["stop_requests"], 0)
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/stop", data=b"{}",
                                     method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(json.loads(r.read())["legs"]["stop_requests"], 1)


class TurnSettleTests(unittest.TestCase):
    """Quick turns one after another rocked him over (Dec 28): he stands still in between."""

    def pauses(self, *moves):
        legs, _, _ = make_legs()
        seen, real = [], legs._pause
        legs._pause = lambda s: (seen.append(s), real(s))
        for name, times in moves:
            legs.start(name, times)
            self.assertTrue(wait_for(lambda: not legs.busy()))
        return [s for s in seen if s > 1.0]

    def test_he_settles_between_turns(self):
        self.assertEqual(len(self.pauses(("turn_right", 3))), 2)
        self.assertEqual(len(self.pauses(("turn_right", 1), ("turn_left", 1))), 1)     # and across calls

    def test_and_before_walking_off_after_one(self):
        self.assertEqual(len(self.pauses(("turn_left", 1), ("step_forward", 2))), 2)

    def test_steps_alone_arent_slowed(self):
        self.assertEqual(self.pauses(("step_forward", 3)), [])

    def test_a_turn_long_ago_costs_nothing(self):
        legs, _, _ = make_legs()
        legs._turned_at, seen = time.monotonic() - 60, []
        legs._pause = seen.append
        legs.start("turn_left", 1)
        self.assertTrue(wait_for(lambda: not legs.busy()))
        self.assertEqual([s for s in seen if s > 0], [])

    def test_stop_while_settling_means_no_more_turns(self):
        legs, _, _ = make_legs(scale=1.0)
        legs._turned_at = time.monotonic()
        legs.start("turn_left", 3)
        time.sleep(0.1)
        legs.stop()
        self.assertTrue(wait_for(lambda: not legs.busy()))
        self.assertEqual(legs.status()["completed"], 0)

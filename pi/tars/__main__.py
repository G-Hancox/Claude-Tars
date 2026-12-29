"""Run TARS:  python3 -m tars [--mock] [--config tars.json] [--port 8080]"""
import threading
import argparse
import os
import signal
import sys
import time

from . import config as config_mod
from .audio import Mic, MockMic, MockSpeaker, Speaker
from .camera import MockCamera, PiCamera
from .display import Display, Framebuffer, MockFramebuffer
from .legs import Legs
from .pca9685 import PCA9685, MockPCA9685
from .persona import Persona
from .server import make_server


STARTUP = {}   # parts that didn't start, and why: his self-check reports them


def optional(name, factory):
    """Start an extra. If it fails, say so and carry on without it."""
    try:
        return factory()
    except Exception as e:  # noqa: BLE001 - missing package, loose cable, anything
        print(f"{name} not available, carrying on without it: {e!r}", flush=True)
        STARTUP[name] = str(e) or e.__class__.__name__
        return None


def _update_note(path="~/.claude_tars_update_note"):
    """update-code.sh's note when it repaired a damaged code folder: into the log once."""
    import os
    path = os.path.expanduser(path)
    try:
        with open(path, encoding="utf-8") as f:
            note = f.read().strip()
        os.remove(path)
    except OSError:
        return None
    if note:
        print(note, flush=True)
    return note


def _wifi_report(path="/var/lib/claude-tars/wifi-report.txt", done="~/.claude_tars_wifi_report_sent"):
    """setup-system.sh's one-time report on the vanished Wi-Fi network: into the log once, so the
    PC copies it (pi.log). No passwords in it."""
    import os
    done = os.path.expanduser(done)
    try:
        if not os.path.exists(path) or os.path.exists(done):
            return False
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [ln.rstrip() for ln in f][:250]
        print("----- Wi-Fi report (why his saved network vanished) -----")
        for ln in lines:
            if ln and not any(w in ln.lower() for w in ("psk", "password", "passwd")):
                print("wifi-report: " + ln[:300])
        print("----- end of Wi-Fi report -----")
        open(done, "w").close()
        return True
    except OSError:
        return False


def main():
    from . import logbuf
    logbuf.install()                     # keep recent lines for the PC to copy (GET /log)
    ap = argparse.ArgumentParser(description="Claude TARS server")
    ap.add_argument("--config", help="JSON file with setting overrides")
    ap.add_argument("--port", type=int)
    ap.add_argument("--mock", action="store_true", help="no hardware; for testing on a PC")
    args = ap.parse_args()

    _wifi_report()
    _update_note()
    cfg = config_mod.load(args.config)
    if args.port:
        cfg.port = args.port
    mock = args.mock or cfg.mock
    if mock:
        cfg.positions_file = ""  # don't touch the real robot's saved leg positions
        cfg.persona_file = ""

    if mock:
        pwm = MockPCA9685()
    else:
        try:
            pwm = PCA9685(cfg.i2c_bus, cfg.i2c_address, cfg.pwm_freq_hz)
        except Exception as e:  # no servo board wired yet: run everything else for real
            print(f"Servo board not found ({e}); legs are simulated until it's connected.")
            STARTUP["Servo board"] = str(e)
            pwm = MockPCA9685()
            cfg.positions_file = ""  # don't save fake leg positions over real ones
    legs = Legs(pwm, cfg)

    camera = speaker = mic = None
    if cfg.camera_enabled:
        from .camera import OnDemandCamera

        def new_camera():
            return MockCamera() if mock else PiCamera(
                cfg.camera_width, cfg.camera_height, cfg.camera_fps, cfg.camera_hflip, cfg.camera_vflip)
        # Off until a picture's wanted; warm for a minute after (see OnDemandCamera).
        camera = optional("Camera", lambda: OnDemandCamera(new_camera, cfg.camera_keep_warm_s))
    if cfg.speaker_enabled:
        speaker = optional("Speaker", lambda: MockSpeaker(cfg, talk_s=0.3) if mock else Speaker(cfg))
    if cfg.mic_enabled:
        mic = optional("Mic", lambda: MockMic(cfg) if mock else Mic(cfg))

    from .transcript import Transcript, record_screen, record_speech
    transcript = Transcript()
    if speaker:
        record_speech(speaker, transcript)
    persona = Persona(cfg)
    levels = None
    if not mock:
        from .levels import Levels
        levels = Levels(cfg)

        def new_speed(pct):
            engine = getattr(speaker, "_piper", None)
            if engine:
                engine.length_scale = 100.0 / pct          # Piper: bigger = slower
                engine.__dict__.get("_cache", {}).clear()  # remade lines at the new speed
        levels.on_speed = new_speed
        levels.restore()                      # the volume, mic level and speed he was last set to
    from .levels import WakeVoice, MoodSpeeds
    wake_voice = WakeVoice(cfg)
    mood_speeds = MoodSpeeds(cfg)
    if speaker and getattr(speaker, "_piper", None):
        speaker._piper.mood_speeds = mood_speeds.get()

        def new_mood_speeds(speeds):
            speaker._piper.mood_speeds = speeds
            speaker._piper.__dict__.get("_cache", {}).clear()   # remade at the new speeds
        mood_speeds.on_change = new_mood_speeds
    from .levels import MoodLoudness
    mood_loudness = MoodLoudness(cfg)
    if speaker and getattr(speaker, "_piper", None):
        speaker._piper.mood_loudness = mood_loudness.get()
        speaker._piper.base_db = cfg.voice_base_db
        speaker._piper.loud_db, speaker._piper.soft_db = cfg.voice_loud_db, cfg.voice_soft_db

        def new_mood_loudness(table):
            speaker._piper.mood_loudness = table
        mood_loudness.on_change = new_mood_loudness
    from .levels import Pronunciations
    pronounce = Pronunciations(cfg)
    if speaker and getattr(speaker, "_piper", None):
        speaker._piper.respell = pronounce.get()

        def new_words(table):
            speaker._piper.respell = table
            speaker._piper.__dict__.get("_cache", {}).clear()   # lines remade with the new words
        pronounce.on_change = new_words
    heard = listener = None
    if cfg.wake_enabled:
        from .wake import ArecordStream, Detector, Heard, WakeListener, beep_wav
        heard = Heard()   # also takes typed messages from the phone page, mock or not
        if not mock and mic:
            def start_listener():
                def busy():
                    return bool((speaker and speaker.status()["speaking"]) or legs.busy())

                replies = cfg.wake_reply if isinstance(cfg.wake_reply, list) else [cfg.wake_reply]
                replies = [r for r in replies if isinstance(r, str) and r.strip()]
                turn = [0]

                def beep():
                    reply = replies[turn[0] % len(replies)] if replies else ""
                    turn[0] += 1
                    if speaker and not speaker.acknowledge(reply, wake_voice.get(), wake_voice.speed()):
                        speaker.play_wav(beep_wav())     # no TARS voice: fall back to the beep

                from .config import refresh_audio
                from .wake import model_path
                det = Detector(cfg.wake_threshold, model_path=model_path(cfg), min_level=cfg.wake_min_level)
                from . import wake_learn
                det.personal = wake_learn.load_model(cfg.wake_personal_file)   # G's own voice, if trained
                lst = WakeListener(ArecordStream(lambda: refresh_audio(cfg)), det, heard, busy=busy, beep=beep)
                if cfg.wake_learn:
                    lst.learn = wake_learn.SampleLog(cfg.wake_samples_file)
                if cfg.wake_vad:
                    from . import vad
                    from .audio import voice_dir
                    lst.speech = vad.load(voice_dir(cfg))    # None until it's downloaded
                mic.before_record, mic.after_record = lst.pause, lst.resume
                lst.start()
                if speaker and getattr(speaker, "_piper", None) and replies:
                    # make the replies now, so the first one plays straight away
                    def warm(mood=None):
                        mood = mood or wake_voice.get()
                        for r in replies:
                            speaker._piper.wav(r, None if mood == "neutral" else mood,
                                               wake_voice.speed())
                    threading.Thread(target=warm, daemon=True).start()
                    wake_voice.on_change = lambda m: threading.Thread(
                        target=warm, args=(m,), daemon=True).start()
                return lst
            listener = optional("Wake word", start_listener)

    display = None
    if cfg.display_enabled:
        def start_display():
            if cfg.display_kind == "twin":
                if mock:
                    fb = MockFramebuffer(480, 320)
                else:
                    from .twin_screens import TwinScreens
                    fb = TwinScreens(cfg)
            else:
                fb = MockFramebuffer() if mock else Framebuffer(cfg.display_device)
            d = Display(fb, cfg, legs=legs, speaker=speaker, mic=mic, persona=persona,
                        listener=listener)
            d.start()
            return record_screen(d, transcript)
        display = optional("Screen", start_display)

    def power_off(action="poweroff"):
        """action: "poweroff", or "reboot" (the whole Pi, for a stuck camera or sound card)."""
        if mock:
            print(f"{action} asked for; mock mode, so the Pi stays on.")
            return
        import subprocess
        r = subprocess.run(["sudo", "-n", "/usr/bin/systemctl", action],
                           capture_output=True, text=True)
        if r.returncode:
            print(f"Couldn't {action} (run pi/install-service.sh again to allow it):",
                  r.stderr.strip())

    def restart():
        # Exit with an error code so systemd starts us again (Restart=on-failure), which
        # pulls the latest code from GitHub first. Give the reply a moment to get out.
        time.sleep(1.0)
        try:
            legs.release()
        finally:
            print("Restarting (and pulling any updates).", flush=True)
            os._exit(75)

    sensors = None
    if cfg.sensors_enabled or mock:
        from .sensors import MockSensors, MPU6050, RangeSensors, Sensors

        def start_sensors():
            if mock:
                fake = MockSensors()
                ranges = tilt = fake
            else:
                ranges = optional("Distance sensors", lambda: RangeSensors(cfg.vl53_xshut_gpio))
                tilt = optional("Tilt sensor", lambda: MPU6050(cfg.i2c_bus))
            s = Sensors(ranges, tilt, legs=legs, speaker=speaker, edge_drop_mm=cfg.edge_drop_mm,
                        obstacle_mm=cfg.obstacle_mm, fall_deg=cfg.fall_deg)
            if not mock and ranges and s.floor_ref is None:
                print("Sensors aren't calibrated yet: python3 -m tars.calibrate sensors")
            s.start()
            return s
        sensors = optional("Sensors", start_sensors)

    from .sleep import Sleeper
    sleeper = Sleeper(legs, camera=camera, display=display, sleep_after_minutes=cfg.sleep_after_minutes,
                      busy=lambda: bool(legs.busy() or (speaker and speaker.status()["speaking"])
                                        or (listener and listener.capturing)))
    if listener:
        listener.on_wake = sleeper.wake          # "Hey TARS" wakes him
    netwatch = None
    if getattr(cfg, "wifi_watchdog", True) and not mock:
        def start_netwatch():
            from .netwatch import NetWatch
            w = NetWatch(down_s=cfg.wifi_down_s, debug_file="~/.claude_tars_debug.json")
            w.start()
            return w
        netwatch = optional("Wi-Fi watchdog", start_netwatch)
    fan = None
    if cfg.fan_enabled and not mock:
        def start_fan():
            from .fan import Fan, SysfsPWM
            f = Fan(SysfsPWM(cfg.fan_pwm_chip, cfg.fan_pwm_channel, cfg.fan_freq_hz),
                    asleep=lambda: sleeper.asleep, quiet_c=cfg.fan_quiet_c, full_c=cfg.fan_full_c,
                    min_duty=cfg.fan_min_duty)
            f.start()
            return f
        fan = optional("Fan", start_fan)
    from .vitals import Vitals
    watcher = None
    if camera and cfg.watch_enabled and hasattr(camera, "peek"):
        from .watch import Watcher
        # A tiny glance every couple of minutes to notice changes (nothing saved or sent).
        watcher = Watcher(camera, cfg.watch_every_s, cfg.watch_threshold,
                          busy=lambda: bool(legs.busy() or getattr(camera, "_holds", 0)))
    server = make_server(legs, cfg.host, cfg.port, camera=camera, speaker=speaker, mic=mic,
                         display=display, heard=heard, persona=persona, listener=listener,
                         power_off=power_off, sleeper=sleeper, restart=None if mock else restart,
                         sensors=sensors, transcript=transcript, watcher=watcher,
                         vitals=None if mock else Vitals(cfg), cfg=cfg, startup=STARTUP,
                         levels=levels, wake_voice=wake_voice, mood_speeds=mood_speeds, pronounce=pronounce,
                         mood_loudness=mood_loudness, fan=fan, netwatch=netwatch)
    if heard is not None and speaker:
        # "Hey TARS" still works with no PC: his body answers, checks and fixes himself.
        def start_on_his_own():
            from . import health, selfcheck
            from .audio import voice_dir
            from .netwatch import restart_wifi

            def checks():
                return health.checks(cfg, STARTUP, legs=legs, camera=camera, speaker=speaker, mic=mic,
                                     listener=listener, display=display, sensors=sensors, fan=fan,
                                     netwatch=netwatch, vitals=None if mock else Vitals(cfg))

            def fix(what):
                if what == "wifi":
                    return None if mock else restart_wifi()
                if what == "restart" and not mock:
                    threading.Thread(target=restart, daemon=True).start()
                if what == "reboot":
                    threading.Thread(target=power_off, args=("reboot",), daemon=True).start()
                return None

            def say(text):
                try:
                    speaker.say(text)
                except Exception as e:  # noqa: BLE001 - busy or broken: at least log it
                    print(f"(couldn't say it: {e!r}) {text}", flush=True)

            helper = selfcheck.OnHisOwn(heard, say, fix, checks,
                                        stt=selfcheck.load_stt(os.path.join(voice_dir(cfg), "vosk")),
                                        asleep=lambda: sleeper.asleep)
            helper.start()
            return helper
        optional("On his own (no PC)", start_on_his_own)
    booted = time.monotonic()
    # The 30 minutes count from boot, not from "never used": otherwise he'd doze off right away.
    sleeper.unused_for = lambda: min(server.unused_for(), time.monotonic() - booted)
    if cfg.sleep_after_minutes:
        sleeper.start()
    if watcher:
        watcher.start()

    def quit_(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, quit_)

    def on(x):
        return "on" if x else "off"

    print(f"TARS listening on http://{cfg.host}:{cfg.port}{'  [MOCK]' if mock else ''}\n"
          f"  legs ready (servos limp until the first move) · camera {on(camera)} · "
          f"speaker {on(speaker)} · mic {on(mic)} · screen {on(display)} · "
          f"wake word {on(listener)}{' (mock: type on the phone page instead)' if mock and heard else ''}\n"
          f"  persona: {persona.mode}"
          + (f"\n  voice: {speaker.status()['voice']} ({speaker.status().get('voice_kind', 'community')})"
             if speaker else ""), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        legs.stop()
        legs.wait(timeout=5)   # let a move finish standing up rather than drop mid-step
        legs.release()
        server.server_close()
        if listener:
            listener.close()
        for part in (display, camera, speaker):
            if part:
                try:
                    part.close()
                except Exception as e:  # noqa: BLE001
                    print(f"Close failed: {e!r}")
        pwm.close()
        print("TARS stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

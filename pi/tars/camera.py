"""Camera: MJPEG frames from the Pi camera, shared with any number of viewers."""
import base64
import io
import threading
import time


class FrameBuffer(io.BufferedIOBase):
    """Holds the newest JPEG frame. The camera writes to it; viewers wait on it."""

    def __init__(self):
        self._cond = threading.Condition()
        self._frame = None
        self._id = 0

    def write(self, buf):
        with self._cond:
            self._frame = bytes(buf)
            self._id += 1
            self._cond.notify_all()
        return len(buf)

    def latest(self):
        with self._cond:
            return self._id, self._frame

    def wait_frame(self, last_id=0, timeout=2.0):
        """Return (id, jpeg) for a frame newer than last_id, or None if none arrives in time."""
        with self._cond:
            if self._cond.wait_for(lambda: self._id != last_id, timeout):
                return self._id, self._frame
            return None


class PiCamera:
    """The real camera, through picamera2 (sudo apt install python3-picamera2)."""

    def __init__(self, width=640, height=480, fps=15, hflip=False, vflip=False):
        from libcamera import Transform
        from picamera2 import Picamera2
        from picamera2.outputs import FileOutput

        try:
            from picamera2.encoders import MJPEGEncoder as Encoder  # Pi 4 hardware encoder
        except ImportError:
            from picamera2.encoders import JpegEncoder as Encoder

        self.frames = FrameBuffer()
        self.closed = False
        self.paused = False
        self._encoder, self._output = Encoder, FileOutput
        self._cam = Picamera2()
        self._cam.configure(self._cam.create_video_configuration(
            main={"size": (width, height)},
            controls={"FrameRate": fps},
            transform=Transform(hflip=hflip, vflip=vflip),
        ))
        self._cam.start_recording(Encoder(), FileOutput(self.frames))

    # Pausing stops the sensor (no frames, little power) but keeps the camera set up: setting
    # it up again from scratch is slow and can hold up the rest of the program.
    def pause(self):
        if not self.paused:
            self._cam.stop_recording()
            self.paused = True

    def resume(self):
        if self.paused:
            self._cam.start_recording(self._encoder(), self._output(self.frames))
            self.paused = False

    def close(self):
        self.closed = True
        try:
            if not self.paused:
                self._cam.stop_recording()
        finally:
            self._cam.close()


class MockCamera:
    """A moving test pattern, so the stream can be tried on any computer."""

    def __init__(self, fps=5, **_):
        from ._mock_frames import FRAMES

        self.frames = FrameBuffer()
        self.closed = False
        self._jpegs = [base64.b64decode(f) for f in FRAMES]
        self._period = 1.0 / fps
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        i = 0
        while not self.closed:
            self.frames.write(self._jpegs[i % len(self._jpegs)])
            i += 1
            time.sleep(self._period)

    def close(self):
        self.closed = True


CLIP_SETTLE_S = 2.5


class OnDemandCamera:
    """The camera, switched on only when a picture is wanted.

    TARS doesn't need a live feed: he looks when he chooses to. A picture turns the camera on,
    waits a moment for the light to settle, takes the frame, and keeps the camera warm for a
    little while (look, step, look again), then switches it off to save power and heat. A live
    view (the phone page's video) holds it on for as long as someone's watching. Asleep, it's
    switched off, but he can still choose to take a picture (an idle moment, a quick glance to
    notice changes); it goes off again after. The last picture he took is kept, so the PC can
    show it without taking a new one.
    """

    def __init__(self, factory, keep_warm_s=60.0, settle_s=1.0, clock=time.monotonic):
        self._factory = factory
        self.keep_warm_s = keep_warm_s
        self.settle_s = settle_s
        self.clock = clock
        self._cam = None
        self._opened_at = 0.0
        self._last_use = 0.0
        self._holds = 0
        self._asleep = False
        self._lock = threading.RLock()
        self._last = None                  # (number, time.time(), jpeg)
        self._count = 0
        self._running = True
        self.last_error = None             # why the last picture didn't come, in words
        threading.Thread(target=self._reaper, daemon=True).start()

    def _failed(self, why):
        """Keep (and log, once per new reason) why no picture came."""
        if why != self.last_error:
            print(f"Camera: {why}", flush=True)
        self.last_error = why

    # -- state ------------------------------------------------------------------------------
    @property
    def on(self):
        return self._cam is not None and not getattr(self._cam, "paused", False)

    @property
    def closed(self):
        """True when no picture can be had (the camera's been shut down for good)."""
        return not self._running

    def status(self):
        last = self._last
        return {"on": self.on, "asleep": self._asleep,
                "last_photo": None if not last else {"n": last[0], "age_s": round(time.time() - last[1], 1)}}

    # -- pictures ---------------------------------------------------------------------------
    def _ensure_on(self):
        with self._lock:
            if not self._running:
                raise RuntimeError("camera is shut down")
            if self._cam is None:
                self._cam = self._factory()
                self._opened_at = self.clock()
            elif getattr(self._cam, "paused", False):
                self._cam.resume()                     # set up already: just start the sensor
                self._opened_at = self.clock()
            self._last_use = self.clock()
            return self._cam

    @property
    def frames(self):
        return self._ensure_on().frames

    def snapshot(self, timeout=4.0, record=True):
        """A fresh JPEG (camera switched on if needed), or None. record=False: a glance that
        isn't kept as his last picture."""
        try:
            cam = self._ensure_on()
        except Exception as e:  # noqa: BLE001 - shut down, or the camera wouldn't start
            with self._lock:
                self._cam = None           # try setting it up again next time
            self._failed(f"wouldn't start ({e}). Usually the ribbon: power off, reseat both ends, "
                         "blue side as marked")
            return None
        wait = self._opened_at + self.settle_s - self.clock()
        if wait > 0:
            time.sleep(wait)               # first frames are dark until exposure settles
        last_id, _ = cam.frames.latest()
        got = cam.frames.wait_frame(last_id, timeout)
        if not got:
            self._failed(f"started but sent no picture in {timeout:.0f} s (a loose ribbon does this)")
            return None
        self.last_error = None
        with self._lock:
            self._last_use = self.clock()
            if record:
                self._count += 1
                self._last = (self._count, time.time(), got[1])
        return got[1]

    def clip(self, seconds=3.0, count=6, timeout=4.0):
        """A short clip: `count` fresh frames spread over `seconds`, as [(seconds in, jpeg)].
        Pictures are stills, so this is how he can tell whether something is moving. The last
        frame becomes his last picture."""
        count = max(2, int(count))
        try:
            self.hold()
        except Exception:  # noqa: BLE001 - shut down, or the camera wouldn't start
            return []
        try:
            cam = self._cam
            # A clip compares frames, so exposure has to have settled properly first (a freshly
            # woken camera brightens for a second or two, which reads as movement).
            wait = self._opened_at + max(self.settle_s, CLIP_SETTLE_S) - self.clock()
            if wait > 0:
                time.sleep(wait)
            gap = max(0.0, float(seconds)) / (count - 1)
            out, start, last_id = [], time.monotonic(), cam.frames.latest()[0]
            for i in range(count):
                due = start + i * gap
                if time.monotonic() < due:
                    time.sleep(due - time.monotonic())
                got = cam.frames.wait_frame(last_id, timeout)
                if not got:
                    break
                last_id = got[0]
                out.append((round(time.monotonic() - start, 2), got[1]))
        finally:
            self.release()
        if out:
            with self._lock:
                self._count += 1
                self._last = (self._count, time.time(), out[-1][1])
        return out

    def peek(self):
        """A quick glance for noticing changes: if the camera was off, it goes straight back
        off (a second or two on, every couple of minutes), and it isn't his "last look"."""
        was_on = self.on
        jpeg = self.snapshot(record=False)
        if not was_on:
            with self._lock:
                idle = self._holds == 0
            if idle:
                self._shut()
        return jpeg

    def last_photo(self):
        """(number, unix time, jpeg) of the last picture taken, or None. Never uses the camera."""
        return self._last

    def hold(self):
        """Keep the camera on (a live view is open). Pair with release()."""
        with self._lock:
            self._ensure_on()
            self._holds += 1

    def release(self):
        with self._lock:
            self._holds = max(0, self._holds - 1)
            self._last_use = self.clock()

    # -- power ------------------------------------------------------------------------------
    def _shut(self, for_good=False):
        with self._lock:
            cam = self._cam
            if cam is None:
                return
            if hasattr(cam, "pause") and not for_good:
                try:
                    cam.pause()                        # sensor off, but stays set up
                    return
                except Exception:  # noqa: BLE001 - pausing failed: shut it properly instead
                    pass
            self._cam = None
        try:
            cam.close()
        except Exception:  # noqa: BLE001
            pass

    def tick(self):
        """Switch off if nobody's needed a picture for a while."""
        with self._lock:
            idle = self.on and self._holds == 0 and \
                self.clock() - self._last_use >= self.keep_warm_s
        if idle:
            self._shut()
            return True
        return False

    def _reaper(self):
        while self._running:
            time.sleep(2)
            self.tick()

    def off(self):                         # TARS fell asleep: camera off (pictures still possible)
        with self._lock:
            self._asleep = True
        self._shut()

    def turn_on(self):                     # TARS woke (the camera stays off until a picture)
        with self._lock:
            self._asleep = False

    def close(self):
        self._running = False
        self._shut(for_good=True)

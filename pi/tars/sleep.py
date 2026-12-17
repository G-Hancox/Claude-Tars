"""Sleep mode: TARS dozes to save power and wakes on "Hey TARS".

Asleep, the camera is switched off, the screen goes dark and the servos are limp. The Pi and
the microphone stay on, because something has to listen for the wake word. He falls asleep
by himself after `sleep_after_minutes` with nobody using him (0 = never), or when told
("Hey TARS, go to sleep", the phone page, or POST /sleep). Anything that uses him wakes him:
the wake word, the phone page, a look, a move, a word to say.
"""
import threading
import time


class SwitchableCamera:
    """Stands in for the camera so it can be switched off while TARS sleeps and on again."""

    def __init__(self, factory):
        self._factory = factory
        self._cam = factory()
        self._lock = threading.Lock()

    @property
    def on(self):
        return self._cam is not None

    @property
    def frames(self):
        cam = self._cam
        if cam is None:
            raise RuntimeError("camera is off while TARS sleeps")
        return cam.frames

    @property
    def closed(self):
        cam = self._cam
        return cam is None or cam.closed

    def off(self):
        with self._lock:
            cam, self._cam = self._cam, None
        if cam:
            cam.close()

    def turn_on(self):
        with self._lock:
            if self._cam is None:
                self._cam = self._factory()

    def close(self):
        self.off()


class Sleeper:
    def __init__(self, legs, camera=None, display=None, sleep_after_minutes=30,
                 unused_for=lambda: 0.0, busy=lambda: False, clock=time.monotonic):
        self.legs = legs
        self.camera = camera            # a SwitchableCamera, or None
        self.display = display
        self.sleep_after_s = max(0, sleep_after_minutes) * 60
        self.unused_for = unused_for    # seconds since anyone used TARS
        self.busy = busy                # listening, talking or moving
        self.clock = clock
        self.asleep = False
        self.since = clock()
        self._lock = threading.Lock()
        self._thread = None
        self._running = False

    def sleep(self):
        with self._lock:
            if self.asleep:
                return False
            self.asleep, self.since = True, self.clock()
        try:
            self.legs.release()
        except Exception:  # noqa: BLE001 - nothing to release is fine
            pass
        if self.camera:
            self.camera.off()
        if self.display:
            self.display.pause()
        print("TARS is asleep. Say \"Hey TARS\" to wake him.", flush=True)
        return True

    def wake(self):
        with self._lock:
            if not self.asleep:
                return False
            self.asleep, self.since = False, self.clock()
        if self.camera:
            try:
                self.camera.turn_on()
            except Exception as e:  # noqa: BLE001 - wake up without eyes rather than not at all
                print(f"Camera didn't come back on: {e}", flush=True)
        if self.display:
            self.display.resume()
        print("TARS is awake.", flush=True)
        return True

    def check(self):
        """Doze off if nobody's used him for a while."""
        if (self.sleep_after_s and not self.asleep and not self.busy()
                and self.unused_for() >= self.sleep_after_s):
            return self.sleep()
        return False

    def start(self, every_s=30):
        self._running = True

        def loop():
            while self._running:
                time.sleep(every_s)
                try:
                    self.check()
                except Exception as e:  # noqa: BLE001
                    print(f"Sleep check: {e}", flush=True)
        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

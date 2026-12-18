"""Noticing changes: every couple of minutes, a quick, tiny glance through the camera.

Each glance is shrunk to a 32x24 grey thumbnail and compared with the last one. Nothing is
saved or sent anywhere: the thumbnail is kept in memory only, to compare the next glance
with. When enough of the view has changed (someone came in, a light went on, something moved
on the bench), it's counted as a change, which the PC sees in /status and can answer by giving
TARS an idle moment early ("something changed in front of you").

No Claude call happens here; it's all on the Pi.
"""
import io
import threading
import time

W, H = 32, 24


def thumbnail(jpeg):
    """A small grey copy of a JPEG as a list of 0-255 values, or None without Pillow."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        im = Image.open(io.BytesIO(jpeg)).convert("L").resize((W, H))
    except Exception:  # noqa: BLE001 - a bad frame: skip it
        return None
    return list(im.getdata())


def difference(a, b, pixel_step=28):
    """How much of the view changed, 0 to 1. Overall brightness shifts (a cloud, the camera's
    exposure) are evened out first, so it's things changing that count."""
    if not a or not b or len(a) != len(b):
        return 0.0
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    changed = sum(1 for x, y in zip(a, b) if abs((x - ma) - (y - mb)) > pixel_step)
    light = abs(ma - mb) / 255            # a light switched on or off is a change too
    return min(1.0, changed / len(a) + (light if light > 0.25 else 0.0))


class Watcher:
    def __init__(self, camera, every_s=120.0, threshold=0.15, busy=lambda: False,
                 clock=time.monotonic, sleep=time.sleep):
        self.camera = camera
        self.every_s = every_s
        self.threshold = threshold
        self.busy = busy                  # moving or a live view open: the picture would mislead
        self.clock = clock
        self.sleep = sleep
        self.last = None                  # the previous thumbnail (memory only)
        self.changes = 0
        self.change_at = None
        self.score = 0.0
        self.error = None
        self._running = False

    def glance(self):
        """One glance. Returns the change score, or None if no glance could be taken."""
        if self.busy():
            self.last = None              # after a move the view's different anyway: start over
            return None
        jpeg = self.camera.peek() if hasattr(self.camera, "peek") else None
        if not jpeg:
            return None
        thumb = thumbnail(jpeg)
        if thumb is None:
            self.error = "Pillow isn't installed (sudo apt install python3-pil)"
            return None
        score = difference(self.last, thumb) if self.last else 0.0
        self.last = thumb
        if score >= self.threshold:
            self.changes += 1
            self.change_at = self.clock()
            self.score = round(score, 2)
        return score

    def status(self):
        return {"changes": self.changes, "score": self.score, "error": self.error,
                "age_s": None if self.change_at is None else round(self.clock() - self.change_at)}

    def start(self):
        self._running = True

        def loop():
            while self._running:
                try:
                    self.glance()
                except Exception as e:  # noqa: BLE001 - never let watching take TARS down
                    self.error = str(e)
                self.sleep(self.every_s)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._running = False

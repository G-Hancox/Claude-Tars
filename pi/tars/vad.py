"""Knowing when you've stopped talking: Silero VAD, a small (2 MB) voice detector.

The wake listener used to end a recording after 0.9 s of quiet, judged by loudness alone, so
a fan, the TV or the printer could keep it recording, and a soft-spoken pause could end it
early. Silero tells speech from noise, so a recording ends when *you* stop, not the room.

The model (MIT licence, github.com/snakers4/silero-vad) is downloaded the first time it's
needed, into the same folder as his voices. Without it, loudness is used as before.
Runs on onnxruntime, which piper-tts already brings.
"""
import os
import threading
import urllib.request

URL = "https://github.com/snakers4/silero-vad/raw/v5.1.2/src/silero_vad/data/silero_vad.onnx"
FILE = "silero_vad.onnx"
RATE = 16000
WINDOW = 512          # samples per check at 16 kHz (32 ms)
CONTEXT = 64          # v5 wants the last 64 samples of the previous window in front


class SpeechDetector:
    """prob(pcm16 bytes) -> 0..1, how sure it is someone's speaking in that stretch."""

    def __init__(self, model_path=None, session=None, threshold=0.5):
        import numpy as np
        self.np = np
        self.threshold = threshold
        if session is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.inter_op_num_threads = opts.intra_op_num_threads = 1
            session = ort.InferenceSession(model_path, sess_options=opts,
                                           providers=["CPUExecutionProvider"])
        self._s = session
        self.reset()

    def reset(self):
        np = self.np
        self._state = np.zeros((2, 1, 128), np.float32)
        self._context = np.zeros((1, CONTEXT), np.float32)
        self._left = np.zeros(0, np.float32)

    def prob(self, pcm):
        np = self.np
        a = np.concatenate([self._left, np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0])
        best, i = 0.0, 0
        while i + WINDOW <= len(a):
            x = np.concatenate([self._context, a[i:i + WINDOW][None, :]], axis=1)
            out, self._state = self._s.run(None, {"input": x, "state": self._state,
                                                  "sr": np.array(RATE, dtype=np.int64)})
            self._context = x[:, -CONTEXT:]
            best = max(best, float(np.asarray(out).reshape(-1)[0]))
            i += WINDOW
        self._left = a[i:]
        return best

    def speaking(self, pcm):
        return self.prob(pcm) >= self.threshold


def model_path(folder):
    return os.path.join(os.path.expanduser(folder), FILE)


def load(folder, fetch=None, background=True):
    """A SpeechDetector, or None if the model isn't here yet (it's fetched in the background,
    for next time) or won't load."""
    path = model_path(folder)
    if not os.path.isfile(path):
        job = lambda: download(path, fetch)   # noqa: E731
        threading.Thread(target=job, daemon=True).start() if background else job()
        if not os.path.isfile(path):
            return None
    try:
        return SpeechDetector(path)
    except Exception as e:  # noqa: BLE001 - a bad download or no onnxruntime: loudness it is
        print(f"Voice detector didn't load ({e}); using loudness to tell when you've stopped.", flush=True)
        return None


def download(path, fetch=None):
    fetch = fetch or (lambda u: urllib.request.urlopen(u, timeout=60).read())
    try:
        data = fetch(URL)
        if len(data) < 100_000:                 # an error page, not the model
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        print("Voice detector downloaded: it'll tell when you've stopped talking from the next start.",
              flush=True)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"(Couldn't download the voice detector: {e})", flush=True)
        return False

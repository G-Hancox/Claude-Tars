"""Wake word: TARS listens for "Hey TARS", then records what you say next.

The detector is the TARS-AI community's "Hey TARS" model (wakeword/, CC-BY-NC 4.0). The
feature extraction and the checks around it are adapted from their module_atomik.py, so the
model hears audio the way it was trained. Needs numpy and onnxruntime (onnxruntime comes
with piper-tts, so it's in ~/tars-venv).

What happens:
  1. The mic streams continuously. Every 0.1 s the last second is checked for "Hey TARS".
  2. On a hit TARS answers ("Yes?" / "You called?", or a beep), then records until you stop talking (or 12 s).
  3. The recording is queued; the PC picks it up from GET /heard and answers.

Listening pauses while TARS is talking or moving, so it doesn't wake itself up.
"""
import io
import json
import math
import os
import shutil
import struct
import subprocess
import threading
import time
import wave
from collections import deque

RATE = 16000
CHUNK = RATE // 10          # 100 ms
FINISH_GAP_S = 0.3      # after the wake word: this much quiet means "Hey TARS" is done
KEEP_TALKING_S = 1.0    # still talking this long after it: it's the question, no "Yes?"
HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "wakeword", "hey_tars.onnx")


# ---- features (adapted from TARS-AI module_atomik.py) ---------------------------------

class Features:
    def __init__(self, n_mfcc=13, n_fft=512, n_mels=40, target_frames=62, deltas=True):
        import numpy as np
        self.np = np
        self.n_mfcc, self.n_fft, self.n_mels = n_mfcc, n_fft, n_mels
        self.target_frames, self.deltas = target_frames, deltas
        self.mel = self._mel_filterbank()
        n = n_mels
        k = np.arange(n)[:, None]
        i = np.arange(n)[None, :]
        dct = np.cos(np.pi * k * (2 * i + 1) / (2 * n))
        dct[0] *= math.sqrt(1 / n)
        dct[1:] *= math.sqrt(2 / n)
        self.dct = dct[:n_mfcc]   # orthonormal DCT-II, same as scipy dct(type=2, norm="ortho")

    def _mel_filterbank(self):
        np = self.np

        def hz_to_mel(hz):
            return 2595 * np.log10(1 + hz / 700.0)

        def mel_to_hz(mel):
            return 700 * (10 ** (mel / 2595.0) - 1)

        pts = mel_to_hz(np.linspace(0, hz_to_mel(RATE / 2), self.n_mels + 2))
        bins = np.floor((self.n_fft + 1) * pts / RATE).astype(int)
        fb = np.zeros((self.n_mels, self.n_fft // 2 + 1))
        for m in range(1, self.n_mels + 1):
            lo, mid, hi = bins[m - 1], bins[m], bins[m + 1]
            for k in range(lo, mid):
                fb[m - 1, k] = (k - lo) / (mid - lo)
            for k in range(mid, hi):
                fb[m - 1, k] = (hi - k) / (hi - mid)
        return fb

    def mfcc(self, audio):
        np = self.np
        if len(audio) < self.n_fft:
            return None
        x = np.append(audio[0], audio[1:] - 0.97 * audio[:-1])
        step = self.n_fft // 2
        n = 1 + (len(x) - self.n_fft) // step
        idx = np.arange(self.n_fft)[None, :] + step * np.arange(n)[:, None]
        frames = x[idx] * np.hamming(self.n_fft)
        power = (np.abs(np.fft.rfft(frames, self.n_fft)) ** 2) / self.n_fft
        fb = power @ self.mel.T
        fb = np.where(fb == 0, np.finfo(float).eps, fb)
        m = (20 * np.log10(fb)) @ self.dct.T
        return (m - m.mean(axis=0)) / (m.std(axis=0) + 1e-8)

    def _delta(self, f, width=2):
        np = self.np
        n = f.shape[0]
        denom = 2 * sum(t * t for t in range(1, width + 1))
        out = np.zeros_like(f)
        for tau in range(1, width + 1):
            plus = f[np.minimum(np.arange(n) + tau, n - 1)]
            minus = f[np.maximum(np.arange(n) - tau, 0)]
            out += tau * (plus - minus)
        return out / denom

    def fixed(self, audio):
        np = self.np
        m = self.mfcc(audio)
        if m is None:
            return None
        if self.deltas:
            d = self._delta(m)
            m = np.hstack([m, d, self._delta(d)])
        if m.shape[0] >= self.target_frames:
            return m[: self.target_frames].astype(np.float32)
        pad = np.zeros((self.target_frames - m.shape[0], m.shape[1]))
        return np.vstack([m, pad]).astype(np.float32)


# ---- detector ---------------------------------------------------------------------------

def model_path(cfg):
    """The wake model to use: a trained one if wake_model names one that's there, else "Hey TARS"."""
    p = os.path.expanduser(getattr(cfg, "wake_model", "") or "")
    return p if p and os.path.isfile(p) else MODEL


class Detector:
    """Scores the last second of audio. Same gates as TARS-AI's: quiet, low SNR, bangs,
    rumbles and non-speech are rejected before the model runs; two hits in the last five
    checks are needed; then a 1.5 s cooldown."""

    def __init__(self, threshold=0.84, model_path=MODEL, model=None, min_level=0.004):
        import numpy as np
        self.np = np
        meta_path = model_path.replace(".onnx", "_meta.json")
        meta = {}
        if os.path.exists(meta_path):
            with open(meta_path) as f:
                meta = json.load(f)
        self.features = Features(meta.get("n_mfcc", 13), meta.get("n_fft", 512), 40,
                                 meta.get("target_frames", 62), meta.get("n_features", 39) > 13)
        if model is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.inter_op_num_threads = opts.intra_op_num_threads = 1
            sess = ort.InferenceSession(model_path, opts, providers=["CPUExecutionProvider"])
            name_in, name_out = sess.get_inputs()[0].name, sess.get_outputs()[0].name
            model = lambda feat: float(sess.run([name_out], {name_in: feat[None].astype(np.float32)})[0][0][0])  # noqa: E731
        self.model = model
        if not threshold:                    # 0: the threshold the model was trained for
            threshold = float(meta.get("optimal_threshold") or 0.84)
        self.threshold = threshold
        # Quietest sound worth scoring. The model doesn't care how loud you are (its features
        # are normalised), so this only filters room hiss; set too high, you have to shout.
        self.min_level = min_level
        self.last_reason = ""
        self.cooldown = 1.5
        self.personal = None         # G's own-voice model (wake_learn), once the PC has trained one
        self.last_x = None           # the last scored second's fingerprint, for learning
        self.reset()

    def reset(self):
        self.noise_floor = 0.002
        self.level = 0.0
        self.recent = deque(maxlen=5)
        self.last_hit = -1e9

    def check(self, window, now):
        """window: the last 1 s of audio, float32 in -1..1. Returns (hit, score)."""
        np = self.np
        self.last_x, self.last_base = None, 0.0
        if now - self.last_hit < self.cooldown:
            return False, 0.0
        rms = float(np.sqrt(np.mean(window ** 2)))
        self.level = rms
        if rms < self.min_level:
            self.noise_floor = 0.98 * self.noise_floor + 0.02 * rms
            self.last_reason = "too quiet"
            return False, 0.0
        if rms / (self.noise_floor + 1e-8) < 2.5:
            self.last_reason = "too close to the background noise"
            return False, 0.0
        self.last_reason = ""
        if np.max(np.abs(window)) / (rms + 1e-8) > 15:   # bangs and clicks
            return False, 0.0
        mag = np.abs(np.fft.rfft(window))
        freqs = np.fft.rfftfreq(len(window), 1.0 / RATE)
        total = mag.sum() + 1e-8
        if mag[(freqs >= 300) & (freqs <= 3000)].sum() / total < 0.30:
            return False, 0.0
        if mag[freqs < 300].sum() / total > 0.60:          # rumbles and thuds
            return False, 0.0
        feat = self.features.fixed(window)
        if feat is None:
            return False, 0.0
        from .wake_learn import summary
        self.last_x = summary(feat, np)
        score = self.model(feat)
        if self.threshold * 0.6 < score < self.threshold:  # near miss: try a bit faster/slower
            for rate in (0.9, 1.1):
                idx = np.round(np.arange(0, len(window), rate))
                s = window[idx[idx < len(window)].astype(int)]
                if len(s) < RATE:
                    s = np.pad(s, (0, RATE - len(s)))
                f = self.features.fixed(s[:RATE])
                if f is not None:
                    score = max(score, self.model(f))
                    if score >= self.threshold:
                        break
        self.last_base = score              # the stock model's own score, for learning
        if self.personal is not None:
            try:
                score = self.personal.adjust(score, self.last_x)
            except Exception:  # noqa: BLE001 - a bad personal model never stops the wake word
                self.personal = None
        self.recent.append(score)
        if score >= self.threshold:
            self.last_reason = "one hit just under the bar"
        # Two hits in the last half second, or one clear one (a short "Hey TARS" often only
        # fills one window).
        strong = score >= min(0.95, self.threshold + 0.05)
        if strong or sum(1 for s in self.recent if s >= self.threshold) >= 2:
            self.recent.clear()
            why = self._not_speech(window)
            if why:
                self.last_reason = f"scored high but {why}"
                return False, score
            self.last_hit = now
            return True, score
        return False, score

    def _speech_like(self, audio):
        return self._not_speech(audio) is None

    def _not_speech(self, audio):
        """None if the window sounds like speech, otherwise what's off about it."""
        np = self.np
        signs = np.sign(audio)
        signs[signs == 0] = 1
        zcr = np.sum(np.abs(np.diff(signs))) / (2.0 * len(audio))
        # the "s" in TARS is hissy, so allow plenty of fast wiggle (was 0.20)
        if zcr > 0.32:
            return "too hissy"
        if zcr < 0.002:
            return "a hum, not speech"
        size = RATE // 20
        n = max(1, len(audio) // size)
        e = np.array([np.sqrt(np.mean(audio[i * size:(i + 1) * size] ** 2)) for i in range(n)])
        if len(e) < 3:
            return None
        if np.std(e) / (np.mean(e) + 1e-8) < 0.15:
            return "too steady for speech"
        smooth = np.convolve(e, np.ones(3) / 3, mode="same")
        above = smooth > np.mean(smooth) * 0.6
        # rising edges, counting speech already under way when the window starts
        peaks = int(np.sum(np.diff(above.astype(int)) == 1)) + int(above[0])
        if peaks < 1 or peaks > 6:
            return "too choppy" if peaks > 6 else "no clear sound"
        dur = np.sum(e > np.mean(smooth) * 0.6) * size / RATE
        if not 0.2 <= dur <= 2.5:
            return "too short" if dur < 0.2 else "too long"
        return None


# ---- what was heard ----------------------------------------------------------------------

def to_wav(pcm16):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm16)
    return buf.getvalue()


class Heard:
    """Things said to TARS after "Hey TARS" (or typed on the phone page), waiting for the PC
    to collect them. Each item is (id, kind, payload): kind "wav" (bytes) or "text" (str)."""

    def __init__(self, keep=5):
        self._cond = threading.Condition()
        self._items = deque(maxlen=keep)
        self._next = 1

    def add(self, payload, kind="wav"):
        with self._cond:
            self._items.append((self._next, kind, payload))
            self._next += 1
            self._cond.notify_all()
            return self._next - 1

    def latest_id(self):
        with self._cond:
            return self._next - 1

    def wait_after(self, after, timeout):
        """Oldest item newer than `after`, waiting up to `timeout` s. None if nothing.
        An `after` beyond anything we've had means the Pi restarted (it counts from 1 again)
        while the PC kept its place: start from the beginning, so nothing new is skipped.
        (The PC asks for "after 10**9" to mean "skip to now", so that's left alone.)"""
        with self._cond:
            if self._next <= after < 10**9:
                after = 0
            def find():
                return next((item for item in self._items if item[0] > after), None)
            found = find()
            if found is None:
                self._cond.wait_for(lambda: find() is not None, timeout)
                found = find()
            return found


def beep_wav():
    """Two short rising tones: 'I'm listening'."""
    frames = []
    for freq, dur in ((660, 0.07), (0, 0.03), (990, 0.09)):
        for i in range(int(RATE * dur)):
            v = 0.0 if freq == 0 else math.sin(2 * math.pi * freq * i / RATE)
            fade = min(1.0, i / 80, (int(RATE * dur) - i) / 80)
            frames.append(struct.pack("<h", int(9000 * v * fade)))
    return to_wav(b"".join(frames))


# ---- the listener ------------------------------------------------------------------------

class ArecordStream:
    def __init__(self, device):
        """device: an ALSA name, or a function giving the one to use now (so a sound card
        plugged in after start is picked up on the next try)."""
        if not shutil.which("arecord"):
            raise RuntimeError("not installed: arecord")
        self._device_fn = device if callable(device) else (lambda: device)
        self._device = self._device_fn()
        self._proc = None

    def open(self):
        self._device = self._device_fn()
        self._proc = subprocess.Popen(
            ["arecord", "-q", "-D", self._device, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def read(self, n_samples):
        data = self._proc.stdout.read(n_samples * 2)
        if not data or len(data) < n_samples * 2:
            why = ""
            try:
                self._proc.wait(timeout=1)
                why = (self._proc.stderr.read() or b"").decode(errors="replace").strip().splitlines()
                why = why[-1] if why else ""
            except Exception:  # noqa: BLE001
                pass
            raise EOFError(f"microphone stream ended on {self._device}" + (f": {why}" if why else ""))
        return data

    def close(self):
        if self._proc:
            self._proc.kill()
            self._proc.wait()
            self._proc = None


class WakeListener:
    def __init__(self, stream, detector, heard, busy=lambda: False, beep=None, clock=time.monotonic,
                 on_wake=None):
        import numpy as np
        self.on_wake = on_wake       # called when the wake word is heard (wakes TARS from sleep)
        self.np = np
        self._stream = stream
        self._detector = detector
        self._heard = heard
        self._busy = busy            # True while TARS is talking or moving
        self._beep = beep            # plays the "listening" beep
        self._clock = clock
        self._buf = deque(maxlen=RATE // CHUNK)   # last 1 s, as 100 ms chunks
        self._lock = threading.Lock()
        self._paused = 0
        self._resume = threading.Event()
        self._resume.set()
        self.capturing = False
        self.last_score = 0.0
        self.error = None
        self._running = False
        self._thread = None
        self._again = None           # (seconds, asked at): listen for a follow-up, no wake word
        self.learn = None            # wake_learn.SampleLog: fingerprints for learning G's voice
        self.following_up = False
        self.speech = None           # vad.SpeechDetector: tells your voice from room noise

    def listen_again(self, seconds):
        """Once TARS has finished talking, listen `seconds` for G's next line without the wake
        word. If nobody speaks, it's back to waiting for "Hey TARS"."""
        self._again = (max(1.0, min(30.0, float(seconds))), self._clock())

    # Another part of TARS (the /listen endpoint) needs the mic to itself for a moment.
    def pause(self):
        with self._lock:
            self._paused += 1
            self._resume.clear()
        self._stream.close()

    def resume(self):
        with self._lock:
            self._paused = max(0, self._paused - 1)
            if self._paused == 0:
                self._resume.set()

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def close(self):
        self._running = False
        self._resume.set()
        self._stream.close()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self):
        while self._running:
            self._resume.wait()
            if not self._running:
                break
            try:
                self._stream.open()
                self.error = None
                quiet_until = 0.0
                while self._running and self._resume.is_set():
                    pcm = self._stream.read(CHUNK)
                    now = self._clock()
                    if self._busy():
                        quiet_until = now + 0.5   # ignore TARS's own voice and its echo tail
                        self._buf.clear()
                        self._detector.reset()
                        continue
                    if now < quiet_until:
                        continue
                    again, self._again = self._again, None
                    if again and now - again[1] < 90:    # a stale ask (he never stopped talking) is dropped
                        self._buf.clear()
                        self.following_up = True
                        try:
                            # wait until he's really done talking (his line may not have started
                            # yet when the ask arrives), then let the echo die away
                            while ((self._busy() or self._clock() - again[1] < 0.8)
                                   and self._clock() - again[1] < 90):
                                self._stream.read(CHUNK)
                            t1 = self._clock()
                            while self._clock() - t1 < 0.4:
                                self._stream.read(CHUNK)
                            self._capture(start_timeout=again[0], acknowledge=False)
                        finally:
                            self.following_up = False
                        self._detector.reset()
                        continue
                    self._buf.append(pcm)
                    if len(self._buf) < self._buf.maxlen:
                        continue
                    window = self._floats(b"".join(self._buf))
                    hit, self.last_score = self._detector.check(window, now)
                    x = getattr(self._detector, "last_x", None)
                    base = getattr(self._detector, "last_base", self.last_score)
                    if self.learn and not hit:
                        self.learn.seen(x, base, self._detector.threshold)
                    if hit:
                        self._buf.clear()
                        if self.on_wake:
                            try:
                                self.on_wake()
                            except Exception:  # noqa: BLE001 - still listen to what's said
                                pass
                        spoke = self._capture() is not None
                        if self.learn:
                            try:
                                self.learn.woke(x, base, spoke)
                            except OSError:
                                pass
            except EOFError as e:
                if self._resume.is_set() and self._running:
                    self.error = str(e) or "microphone stream ended"
                    time.sleep(5)              # a mic that keeps failing: don't hammer it
            except Exception as e:  # noqa: BLE001 - keep listening after hiccups
                self.error = repr(e)
                time.sleep(1)
            finally:
                self._stream.close()

    def _floats(self, pcm):
        np = self.np
        return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0

    def _loud(self, pcm, floor):
        return float(self.np.sqrt(self.np.mean(self._floats(pcm) ** 2))) > floor

    def _let_finish(self, floor):
        """Right after the wake word: he often hears "Hey TAR..." before the "-S" is out. Wait
        for a short gap before answering, like a person who heard their name. Returns the
        audio read meanwhile if G kept talking straight on ("Hey TARS, what time is it"), so
        that's recorded as the question with no "Yes?"; None once there's a gap."""
        read, gap, t = [], 0.0, 0.0
        while t < KEEP_TALKING_S:
            pcm = self._stream.read(CHUNK)
            read.append(pcm)
            t += CHUNK / RATE
            gap = 0.0 if self._loud(pcm, floor) else gap + CHUNK / RATE
            if gap >= FINISH_GAP_S:
                return None
        return read

    def _capture(self, start_timeout=5.0, end_silence=0.9, max_s=12.0, acknowledge=True):
        """Record until the speaker stops. Queues a WAV, or nothing if no one spoke."""
        floor = max(0.008, self._detector.noise_floor * 3)
        lead = None
        if acknowledge:
            lead = self._let_finish(floor)
        if self._beep and acknowledge and lead is None:
            self._beep()
            t0 = self._clock()
            while self._busy() and self._clock() - t0 < 5:   # let him finish answering
                self._stream.read(CHUNK)
        self.capturing = True
        speech = self.speech
        if speech is not None:
            speech.reset()
            # with a voice detector, room noise no longer counts as talking, so a slightly
            # longer gap is allowed for a breath or a thinking pause mid-sentence
            end_silence = max(end_silence, 1.1)
        try:
            chunks, started, silent, total = list(lead or []), bool(lead), 0.0, 0.0
            pre = deque(maxlen=3)
            while total < max_s:
                pcm = self._stream.read(CHUNK)
                total += 0.1
                if self._busy():
                    # He's talking (an answer to something typed, a filler): his own voice, never
                    # G's. After "Hey TARS" (his "Yes?" may still be finishing) just skip it; in
                    # a follow-up, stop: before G spoke, nothing; mid-sentence, keep what G said.
                    if acknowledge:
                        continue
                    if not started or len(chunks) < 6:      # under 0.6 s of G: nothing worth keeping
                        return None
                    break
                loud = self._loud(pcm, floor)
                if speech is not None:
                    try:
                        voice = speech.speaking(pcm)       # every chunk: it keeps state
                        loud = (loud and voice) if started else (loud or voice)
                    except Exception:  # noqa: BLE001 - detector trouble: loudness alone
                        self.speech = speech = None
                if not started:
                    pre.append(pcm)
                    if loud:
                        started = True
                        chunks.extend(pre)
                    elif total >= start_timeout:
                        return None
                    continue
                chunks.append(pcm)
                silent = 0.0 if loud else silent + 0.1
                if silent >= end_silence:
                    break
            return self._heard.add(to_wav(b"".join(chunks)))
        finally:
            self.capturing = False


# ---- try it --------------------------------------------------------------------------------

def _scores(detector, pcm16):
    """Best score anywhere in a recording, sliding a 1 s window in 0.1 s steps."""
    np = detector.np
    a = np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0
    a = np.concatenate([np.zeros(RATE // 2, np.float32), a, np.zeros(RATE // 2, np.float32)])
    best = 0.0
    for start in range(0, len(a) - RATE + 1, CHUNK):
        f = detector.features.fixed(a[start:start + RATE])
        if f is not None:
            best = max(best, detector.model(f))
    return best


def _say_pcm16(cmd, text):
    """Synthesize text with espeak-ng or Piper into 16 kHz PCM via sox-free resampling."""
    np = __import__("numpy")
    out = subprocess.run(cmd, input=text.encode(), capture_output=True, check=True).stdout
    with wave.open(io.BytesIO(out)) as w:
        rate, data = w.getframerate(), w.readframes(w.getnframes())
    a = np.frombuffer(data, dtype="<i2").astype(np.float32)
    if rate != RATE:
        x = np.linspace(0, len(a) - 1, int(len(a) * RATE / rate))
        a = np.interp(x, np.arange(len(a)), a)
    return a.astype("<i2").tobytes()


def main():
    """python3 -m tars.wake test [--config tars.json]   check the model with synthetic speech
       python3 -m tars.wake live [--config tars.json]   live scores from the mic (say "Hey TARS")"""
    import sys
    from . import config as config_mod
    args = [a for a in sys.argv[1:] if a != "--config"]      # "live tars.json" or "live --config tars.json"
    cfg = config_mod.load(args[1] if len(args) > 1 else None)
    det = Detector(cfg.wake_threshold, model_path=model_path(cfg), min_level=cfg.wake_min_level)
    if args[:1] == ["test"]:
        print(f"threshold {det.threshold:.2f} (scores 0-1; the wake phrase should score well above the rest)")
        voices = [("espeak", ["espeak-ng", "--stdin", "--stdout"])]
        try:
            from .audio import PiperVoiceEngine
            eng = PiperVoiceEngine(cfg.piper_model)
            voices.append(("TARS voice", None))
        except Exception:
            eng = None
        for name, cmd in voices:
            for text in ("Hey TARS", "Hey tars.", "Hello there", "What time is it"):
                if cmd:
                    pcm = _say_pcm16(cmd, text)
                else:
                    with wave.open(io.BytesIO(eng.wav(text))) as w:
                        np = det.np
                        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
                        x = np.linspace(0, len(a) - 1, int(len(a) * RATE / w.getframerate()))
                        pcm = np.interp(x, np.arange(len(a)), a).astype("<i2").tobytes()
                print(f"  {name:10} {text!r:20} {_scores(det, pcm):.2f}")
        return 0
    if args[:1] == ["live"]:
        stream = ArecordStream(cfg.audio_in_device)
        stream.open()
        buf = deque(maxlen=RATE // CHUNK)
        print(f"Listening (wakes above {det.threshold:.2f}). Say 'Hey TARS' a few times, then talk "
              "normally. Each thing heard gets a line with its peak score. Ctrl+C to stop.")
        peaks, peak, quiet, woke, loudest, reason = [], 0.0, 0, False, 0.0, ""
        background = None   # the room's own hum, learned as it listens
        span = 0            # how long this one has gone on (checks are 0.1 s apart)
        try:
            while True:
                buf.append(stream.read(CHUNK))
                if len(buf) == buf.maxlen:
                    np = det.np
                    w = np.frombuffer(b"".join(buf), dtype="<i2").astype(np.float32) / 32768.0
                    hit, score = det.check(w, time.monotonic())
                    level = float(np.sqrt(np.mean(w ** 2)))
                    bar = "#" * int(score * 40)
                    print(f"\r{score:.2f} {bar:<40} level {level:.3f}", end="", flush=True)
                    background = level if background is None else (
                        min(level, background * 1.02 + 1e-5) if level > background else
                        0.9 * background + 0.1 * level)
                    active = level >= max(0.003, background * 2.0) or (
                        score >= 0.15 and level >= background * 1.3)
                    if active and span < 30:                # anything over 3 s gets its own line
                        span += 1
                        peak, quiet = max(peak, score), 0
                        woke = woke or hit
                        loudest = max(loudest, level)
                        reason = det.last_reason or reason
                    elif peak or loudest:
                        quiet = 6 if span >= 30 else quiet + 1
                        if quiet >= 6:                      # it went quiet: keep this one's peak
                            peaks.append(peak)
                            verdict = "WAKES" if woke else "doesn't wake"
                            if not woke and reason and (peak < 0.15 or peak >= det.threshold):
                                verdict += f", {reason}"
                            print(f"\rheard something: peak {peak:.2f}, loudness {loudest:.3f} "
                                  f"(room {background:.3f})  ({verdict}){' ' * 10}", flush=True)
                            peak, quiet, woke, loudest, reason, span = 0.0, 0, False, 0.0, "", 0
        except KeyboardInterrupt:
            print()
            if peak:
                peaks.append(peak)
            if peaks:
                top = sorted(peaks, reverse=True)
                print(f"Heard {len(peaks)} things. Peaks, highest first: "
                      + ", ".join(f"{p:.2f}" for p in top[:15]))
                print(f"{sum(p >= det.threshold for p in peaks)} of them would wake him "
                      f"(threshold {det.threshold:.2f}).")
        finally:
            stream.close()
        return 0
    print(main.__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

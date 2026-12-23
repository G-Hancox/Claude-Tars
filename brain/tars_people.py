"""Knowing who's there: G and his family, by voice and by face. Opt-in, and only on this PC.

Each person is learned on purpose, with them there and agreeing: a few spoken lines for a
voiceprint, a few looks at the camera for a faceprint. What's kept is only numbers (256 for a
voice, 128 for a face), never recordings or photos, in .claude_tars\\people.json. That file
stays on this PC: it isn't in the OneDrive backup. Forgetting someone deletes their numbers.

Models (free, downloaded once into .claude_tars\\models, run on this PC):
  voice: WeSpeaker ResNet34 (CC-BY 4.0), through onnxruntime (comes with faster-whisper)
  faces: YuNet (finds faces) + SFace (faceprints), OpenCV Zoo, through opencv-python
"""
import datetime as dt
import io
import json
import os
import tars_robot  # noqa: E402
import threading
import time
import urllib.request

DATA = tars_robot.SHARED
FILE = os.environ.get("TARS_PEOPLE_FILE", os.path.join(DATA, "people.json"))
MODELS = os.path.join(DATA, "models")

VOICE_MODEL = ("voxceleb_resnet34_LM.onnx",
               ["https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx"])
FACE_REC_MODEL = ("face_recognition_sface_2021dec.onnx",
                  ["https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx"])
# OpenCV 5 needs the dynamic-shape YuNet; OpenCV 4 the fixed one.
FACE_DET_MODELS = {
    5: ("face_detection_yunet_2026may.onnx",
        ["https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2026may.onnx",
         "https://huggingface.co/pollen-robotics/face_detection_yunet_2026may/resolve/main/face_detection_yunet_2026may.onnx"]),
    4: ("face_detection_yunet_2023mar.onnx",
        ["https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx"]),
}

VOICE_SURE, VOICE_MAYBE = 0.55, 0.42     # cosine similarity of voiceprints
FACE_SURE, FACE_MAYBE = 0.42, 0.33       # cosine similarity of faceprints (OpenCV suggests 0.363)
MIN_SPEECH_S = 1.0

VOICE_LINES = [
    "The quick brown fox jumps over the lazy dog.",
    "TARS, set your humor setting to seventy five percent.",
    "I printed the left leg this morning, and it came out clean.",
    "What's the weather going to be like tomorrow afternoon?",
    "Hey TARS, take a look at the workbench and tell me what you see.",
]

_lock = threading.Lock()
_voice_sess = None
_face_engine = None


# ---- storage --------------------------------------------------------------------------------
def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(data):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, FILE)


def clean_name(name):
    name = " ".join(str(name or "").split())[:30]
    if not name:
        raise ValueError("whose? give a name")
    return name


def known():
    """{name: {"voice": bool, "face": bool, "since": date}}"""
    return {n: {"voice": bool(p.get("voice")), "face": bool(p.get("face")), "since": p.get("since")}
            for n, p in _load().items()}


def describe():
    k = known()
    if not k:
        return "Nobody yet. Anyone who wants to be known can ask to be learned (voice, face or both)."
    parts = []
    for n, p in k.items():
        how = " and ".join(w for w in ("voice", "face") if p[w]) or "nothing"
        parts.append(f"{n} ({how})")
    return "You know: " + ", ".join(parts) + "."


def owner():
    """What G (whose TARS this is) is called now: "G" unless he's asked for another name."""
    for n, p in _load().items():
        if p.get("owner"):
            return n
    return "G"


def find(name):
    """The stored spelling of a name, matched however it's capitalised, or None."""
    name = " ".join(str(name or "").split()).lower()
    return next((n for n in _load() if n.lower() == name), None)


def rename(old, new):
    """Call someone what they want to be called. Their voice and face carry over."""
    new = clean_name(new)
    with _lock:
        data = _load()
        was = next((n for n in data if n.lower() == " ".join(str(old or "").split()).lower()), None)
        if was is None:
            raise ValueError(f"you don't know anyone called {old}")
        if new.lower() != was.lower() and any(n.lower() == new.lower() for n in data):
            raise ValueError(f"you already know someone called {new}")
        if was.lower() == "g" and not any(q.get("owner") for q in data.values()):
            data[was]["owner"] = True             # still G, whose TARS this is, by his new name
        data = {(new if n == was else n): p for n, p in data.items()}
        _save(data)
    return f"From now on I'll call {was} {new}."


def forget(name, what="both"):
    name = clean_name(name)
    data = _load()
    match = next((n for n in data if n.lower() == name.lower()), None)
    if not match:
        return f"You don't know anyone called {name}."
    if what in ("voice", "face"):
        data[match].pop(what, None)
        if not data[match].get("voice") and not data[match].get("face"):
            del data[match]
        _save(data)
        return f"Forgot {match}'s {what}."
    del data[match]
    _save(data)
    return f"Forgot {match} completely: voice and face."


def _store(name, what, vec, n, extra=None):
    import numpy as np
    with _lock:
        data = _load()
        match = next((k for k in data if k.lower() == name.lower()), name)
        p = data.setdefault(match, {})
        if match.lower() == "g" and not any(q.get("owner") for q in data.values()):
            p["owner"] = True                     # G, whose TARS this is, whatever he's called later
        p[what] = [round(float(x), 5) for x in (vec / (np.linalg.norm(vec) + 1e-9))]
        p[f"{what}_n"] = n
        p.update(extra or {})
        p["since"] = f"{dt.date.today():%Y-%m-%d}"
        _save(data)
        return match


def _best(vec, what):
    """(name, similarity, their own "sure" cutoff or None) of the closest known person by
    voice or face, or (None, 0, None)."""
    import numpy as np
    vec = vec / (np.linalg.norm(vec) + 1e-9)
    best, score, cut = None, 0.0, None
    for name, p in _load().items():
        ref = p.get(what)
        if ref:
            s = float(np.dot(vec, np.asarray(ref, dtype=np.float32)))
            if s > score:
                best, score, cut = name, s, p.get(f"{what}_sure")
    return best, score, cut


# ---- models ---------------------------------------------------------------------------------
def _model(spec):
    name, urls = spec
    path = os.path.join(MODELS, name)
    if os.path.isfile(path) and os.path.getsize(path) > 1000:
        return path
    os.makedirs(MODELS, exist_ok=True)
    last = None
    for url in urls:
        try:
            print(f"(people: downloading {name}...)", flush=True)
            req = urllib.request.Request(url, headers={"User-Agent": "claude-tars"})
            with urllib.request.urlopen(req, timeout=120) as r, open(path + ".part", "wb") as f:
                f.write(r.read())
            os.replace(path + ".part", path)
            return path
        except OSError as e:
            last = e
    raise RuntimeError(f"couldn't download {name} ({last})")


def say_and_wait(tars, text, sleep=time.sleep, clock=time.monotonic, limit=30.0):
    """Say something and wait until he's finished speaking (the Pi queues speech and answers at
    once, so listening straight after a say() would record his own voice)."""
    tars.say(text)
    sleep(0.4)                                   # let the line reach the speaker
    end = clock() + limit
    while clock() < end:
        try:
            speaking = bool((tars.status().get("speaker") or {}).get("speaking"))
        except Exception:  # noqa: BLE001 - can't tell: allow a little time per word instead
            sleep(min(8.0, 0.4 * len(text.split())))
            break
        if not speaking:
            break
        sleep(0.2)
    sleep(0.5)                                   # the room's echo dies away; their turn


# ---- voices ---------------------------------------------------------------------------------
def fbank(audio, rate=16000, n_mels=80):
    """Kaldi-style log mel filterbank (25 ms windows, 10 ms apart), mean taken off each band.
    audio: float samples (-1..1) at 16 kHz. Returns (frames, 80) float32."""
    import numpy as np
    x = np.asarray(audio, dtype=np.float32) * 32768.0
    win, hop, nfft = 400, 160, 512
    if len(x) < win:
        x = np.pad(x, (0, win - len(x)))
    n = 1 + (len(x) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    frames = x[idx]
    frames = frames - frames.mean(axis=1, keepdims=True)
    frames = np.concatenate([frames[:, :1] - 0.97 * frames[:, :1],
                             frames[:, 1:] - 0.97 * frames[:, :-1]], axis=1)
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(win) / (win - 1))) ** 0.85
    spec = np.abs(np.fft.rfft(frames * window, nfft)) ** 2
    mel = lambda f: 1127.0 * np.log(1 + f / 700.0)       # noqa: E731
    lo, hi = mel(20.0), mel(rate / 2)
    pts = lo + (hi - lo) * np.arange(n_mels + 2) / (n_mels + 1)
    fft_mel = mel(np.arange(nfft // 2 + 1) * rate / nfft)
    bank = np.zeros((n_mels, nfft // 2 + 1), dtype=np.float32)
    for m in range(n_mels):
        left, centre, right = pts[m], pts[m + 1], pts[m + 2]
        up = (fft_mel - left) / (centre - left)
        down = (right - fft_mel) / (right - centre)
        bank[m] = np.maximum(0, np.minimum(up, down))
    feats = np.log(np.maximum(spec @ bank.T, 1e-10)).astype(np.float32)
    return feats - feats.mean(axis=0, keepdims=True)


def speech_seconds(audio, rate=16000):
    """Roughly how much of the audio is speech (louder than the quiet parts)."""
    import numpy as np
    a = np.asarray(audio, dtype=np.float32)
    if len(a) < rate // 10:
        return 0.0
    hop = rate // 100
    rms = np.sqrt(np.mean(a[: len(a) // hop * hop].reshape(-1, hop) ** 2, axis=1))
    floor = np.percentile(rms, 10)
    # Louder than the room's quiet parts, but never needing more than ordinary speech level,
    # so someone talking through most of the recording still counts.
    threshold = max(0.008, min(floor * 2.5, 0.03))
    return float(np.sum(rms > threshold) * hop / rate)


def voice_embed(audio):
    global _voice_sess
    import numpy as np
    if _voice_sess is None:
        import onnxruntime as ort
        _voice_sess = ort.InferenceSession(_model(VOICE_MODEL), providers=["CPUExecutionProvider"])
    feats = fbank(audio)[None, :, :]
    out = _voice_sess.run(None, {_voice_sess.get_inputs()[0].name: feats})[0]
    return np.asarray(out, dtype=np.float32).reshape(-1)


def anyone_known(what):
    return any(p.get(what) for p in _load().values())


def who_is_speaking(audio):
    """(name, how sure: "sure"/"maybe") or (None, None) for someone not known, or None if
    nobody's voice has been learned or there's too little speech to tell."""
    if not anyone_known("voice") or speech_seconds(audio) < MIN_SPEECH_S:
        return None
    name, score, cut = _best(voice_embed(audio), "voice")
    sure = cut or VOICE_SURE
    if score >= sure:
        return name, "sure"
    if score >= sure - (VOICE_SURE - VOICE_MAYBE):
        return name, "maybe"
    return None, None


def why_not(e):
    """A plain reason something couldn't be done, from an exception."""
    text = str(e)
    if "No module named 'cv2'" in text:
        return "Faces need OpenCV on the PC: pip install opencv-python"
    if "No module named 'onnxruntime'" in text:
        return "Voices need onnxruntime on the PC: pip install onnxruntime."
    if "download" in text:
        return "I couldn't download the model. Check the internet and try again."
    return text[:120]


def speaker_note(audio):
    """A line for his instructions about who's talking, or ""."""
    try:
        got = who_is_speaking(audio)
    except Exception as e:  # noqa: BLE001 - models missing etc.: just don't say
        print(f"(people: couldn't check the voice: {e})", flush=True)
        return ""
    return speaker_note_for(got)


def speaker_note_for(got):
    """The line for a who_is_speaking() result."""
    if got is None:
        return ""
    name, how = got
    if name and how == "sure":
        return f"(By voice, that was {name}.) "
    if name:
        return f"(By voice, that was probably {name}, but you're not sure.) "
    g = owner()
    return (f"(By voice, that was someone you don't know, not {g}. Be friendly, but keep {g}'s "
            "notes, diary and personal things to yourself.) ")


def learn_voice(tars, name, lines=VOICE_LINES, seconds=6, sleep=time.sleep, to_floats=None):
    """Guided: he says each line, the person repeats it, and a voiceprint is made from the
    lot. Needs the person there and agreeing. Returns what to tell them."""
    import numpy as np
    name = clean_name(name)
    if to_floats is None:
        import tars_voice
        to_floats = tars_voice.wav_to_floats
    say_and_wait(tars, f"Learning {name}'s voice. After each line I say, repeat it back to me. "
                       f"Five lines. Here's the first.", sleep=sleep)
    embs = []
    for line in lines:
        say_and_wait(tars, line, sleep=sleep)
        audio = to_floats(tars.listen(seconds))
        if speech_seconds(audio) < MIN_SPEECH_S:
            say_and_wait(tars, "I didn't hear that one. Moving on.", sleep=sleep)
            continue
        embs.append(voice_embed(audio))
    if len(embs) < 3:
        return f"I only caught {len(embs)} of the lines, so I haven't learned {name}'s voice. Try again somewhere quieter."
    unit = [e / (np.linalg.norm(e) + 1e-9) for e in embs]
    vec = np.mean(unit, axis=0)
    vec_u = vec / (np.linalg.norm(vec) + 1e-9)
    # How alike their own lines are sets their cutoff: a little below their least-alike line
    # (kept within sensible bounds), so it fits this voice and this microphone.
    own = min(float(np.dot(u, vec_u)) for u in unit)
    sure = max(0.40, min(VOICE_SURE, own - 0.05))
    who = _store(name, "voice", vec, len(embs), extra={"voice_sure": round(sure, 3)})
    return f"Got it. I know {who}'s voice now."


# ---- faces ----------------------------------------------------------------------------------
class Faces:
    def __init__(self):
        import cv2
        major = int(cv2.__version__.split(".")[0])
        spec = FACE_DET_MODELS[5 if major >= 5 else 4]
        self.cv2 = cv2
        self.det = cv2.FaceDetectorYN.create(_model(spec), "", (320, 320), 0.85, 0.3, 50)
        self.rec = cv2.FaceRecognizerSF.create(_model(FACE_REC_MODEL), "")

    def prints(self, jpeg):
        """[(faceprint, face size in pixels)] for each face in the picture, biggest first."""
        import numpy as np
        img = self.cv2.imdecode(np.frombuffer(jpeg, np.uint8), self.cv2.IMREAD_COLOR)
        if img is None:
            return []
        h, w = img.shape[:2]
        self.det.setInputSize((w, h))
        _, faces = self.det.detect(img)
        out = []
        for f in (faces if faces is not None else []):
            aligned = self.rec.alignCrop(img, f)
            feat = np.asarray(self.rec.feature(aligned), dtype=np.float32).reshape(-1)
            out.append((feat, float(f[2] * f[3])))
        return sorted(out, key=lambda t: -t[1])


def _faces():
    global _face_engine
    if _face_engine is None:
        _face_engine = Faces()
    return _face_engine


def faces_note(jpeg):
    """A line about who's in a picture, or "" (nobody in view, or faces not set up). Only once
    someone's face has been learned: until then there's nothing to match, and the models
    aren't downloaded."""
    if not anyone_known("face"):
        return ""
    try:
        found = _faces().prints(jpeg)
    except Exception as e:  # noqa: BLE001 - no opencv / models: say nothing
        if "No module named" not in str(e):
            print(f"(people: couldn't check faces: {e})", flush=True)
        return ""
    if not found:
        return ""
    names = []
    for feat, _ in found:
        name, score, _ = _best(feat, "face")
        names.append(name if score >= FACE_SURE else f"probably {name}" if score >= FACE_MAYBE
                     else "someone you don't know")
    return "Faces in view: " + ", ".join(names) + "."


def learn_face(tars, name, looks=6, gap=0.8, sleep=time.sleep):
    """Guided: a few looks while the person faces the camera. Returns what to tell them."""
    import numpy as np
    name = clean_name(name)
    say_and_wait(tars, f"Learning {name}'s face. Look at my camera, and turn your head a little "
                       f"side to side. Starting now.", sleep=sleep)
    feats, crowded = [], 0
    for _ in range(looks):
        sleep(gap)
        found = _faces().prints(tars.snapshot())
        if not found:
            continue
        if len(found) > 1:
            crowded += 1
        feats.append(found[0][0])                     # the biggest (closest) face
    if len(feats) < 3:
        return (f"I only saw a face in {len(feats)} of {looks} looks, so I haven't learned "
                f"{name}'s face. Come a little closer, with some light on you, and try again.")
    vec = np.mean([f / (np.linalg.norm(f) + 1e-9) for f in feats], axis=0)
    who = _store(name, "face", vec, len(feats))
    extra = " (There was more than one face in view, so I used the closest.)" if crowded else ""
    return f"Got it. I know {who}'s face now.{extra}"

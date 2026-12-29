"""Turning G's speech into text, and getting better at it.

- A bigger speech model than before ("small.en" instead of "base.en"), on the graphics card
  when it can be, otherwise the processor. "whisper_model" in settings.json picks another
  ("medium.en" is more accurate again, a little slower).
- A word list handed to the model so it expects TARS's own words (names, printer words...).
- Fixes TARS has learned: when G says "no, I said X", heard_wrong() records what was heard
  and what was meant. The fix is applied to everything heard after, and the meant words join
  the word list. Kept in .claude_tars\\hearing.json (text only, no audio).
"""
import json
import os
import tars_robot  # noqa: E402
import re
import threading

FILE = os.environ.get("TARS_HEARING_FILE",
                      tars_robot.shared("hearing.json"))
DEFAULT_MODEL = "small.en"   # G's PC runs "large-v3-turbo" (settings.json): far fewer mishearings
BASE_WORDS = ["Hey TARS", "TARS", "G", "Claude", "Gemma", "humor", "honesty", "percent",
              "PETG", "Cura", "3D printer", "servo", "Raspberry Pi", "diagnose"]
MAX_FIXES = 200
_model = None
_where = None
_loading = threading.Lock()


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return {"fixes": dict(data.get("fixes") or {}), "words": list(data.get("words") or [])}


def _save(data):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def add_fix(heard, meant):
    heard, meant = " ".join((heard or "").split()), " ".join((meant or "").split())
    if not heard or not meant or heard.lower() == meant.lower():
        raise ValueError("give what you heard and what G actually said, and they must differ")
    if len(heard) > 80 or len(meant) > 80:
        raise ValueError("keep each to a few words")
    data = _load()
    data["fixes"] = {k: v for k, v in data["fixes"].items() if k.lower() != heard.lower()}
    data["fixes"][heard] = meant
    data["fixes"] = dict(list(data["fixes"].items())[-MAX_FIXES:])
    if meant not in data["words"]:
        data["words"] = (data["words"] + [meant])[-MAX_FIXES:]
    _save(data)
    return f'Got it: "{heard}" means "{meant}". I\'ll hear it right from now on.'


# Words too common to turn into a standing fix: "it" heard for "Gemma" once mustn't make
# every "it" from then on into "Gemma". Those corrections are still kept for training.
COMMON = set("""a an the and or but if so to of in on at by for with from up down out over is
are was were be been am do does did have has had i you he she it we they me him her us them
my your his its our their this that these those there here what who how why when where not
no yes ok okay oh uh um hmm can could will would should shall may might must just""".split())
CORRECTIONS = os.environ.get("TARS_HEARING_CORRECTIONS",
                             os.path.join(os.path.dirname(FILE), "hearing-corrections.jsonl"))


def _words(text):
    return re.findall(r"[A-Za-z0-9']+", text or "")


def learn_from_correction(heard, meant, now=None):
    """G corrected a line the chat window showed: work out which words were misheard and save
    each as a fix (as heard_wrong does), and keep the whole pair for training speech-to-text
    later. Returns the fixes made, as [(heard, meant)]."""
    import datetime as dt
    import difflib
    heard, meant = " ".join((heard or "").split()), " ".join((meant or "").split())
    if not heard or not meant or heard == meant:
        return []
    try:
        os.makedirs(os.path.dirname(CORRECTIONS), exist_ok=True)
        with open(CORRECTIONS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": (now or dt.datetime.now()).isoformat(timespec="seconds"),
                                "heard": heard, "meant": meant}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    a, b = _words(heard), _words(meant)
    sm = difflib.SequenceMatcher(None, [w.lower() for w in a], [w.lower() for w in b])
    if sm.ratio() < 0.3:
        return []                              # a different sentence, not a mishearing: keep the pair only
    made = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "replace":
            continue
        h, m = " ".join(a[i1:i2]), " ".join(b[j1:j2])
        if not (1 <= i2 - i1 <= 4 and 1 <= j2 - j1 <= 5):
            continue
        if i2 - i1 == 1 and (a[i1].lower() in COMMON or len(a[i1]) < 3):
            continue
        try:
            add_fix(h, m)
            made.append((h, m))
        except ValueError:
            pass
    return made


def fixes():
    return _load()["fixes"]


def apply_fixes(text):
    for heard, meant in sorted(fixes().items(), key=lambda kv: -len(kv[0])):
        text = re.sub(r"(?<!\w)" + re.escape(heard) + r"(?!\w)", meant, text, flags=re.I)
    return text


def vocabulary():
    words = BASE_WORDS + [w for w in _load()["words"] if w not in BASE_WORDS]
    return ", ".join(words)[-600:]


def _settings_model():
    try:
        import tars_start
        return (tars_start.load_settings().get("whisper_model") or "").strip() or DEFAULT_MODEL
    except Exception:  # noqa: BLE001
        return DEFAULT_MODEL


BIG = ("large", "turbo", "medium", "distil")    # too slow on the processor: small.en there


def _open(device):
    from faster_whisper import WhisperModel
    name = os.environ.get("TARS_WHISPER_MODEL") or _settings_model()
    if device != "cuda" and any(b in name for b in BIG):
        name = DEFAULT_MODEL              # gaming mode / no graphics card: keep replies quick
    try:
        if device == "cuda":
            return WhisperModel(name, device="cuda", compute_type="float16"), f"{name} on the graphics card"
        return WhisperModel(name, device="cpu", compute_type="int8"), f"{name} on the processor"
    except (ValueError, OSError, RuntimeError) as e:
        if name == DEFAULT_MODEL:
            raise
        print(f"(Couldn't load the {name} speech model ({e}); using {DEFAULT_MODEL}.)", flush=True)
        if device == "cuda":
            return WhisperModel(DEFAULT_MODEL, device="cuda", compute_type="float16"), f"{DEFAULT_MODEL} on the graphics card"
        return WhisperModel(DEFAULT_MODEL, device="cpu", compute_type="int8"), f"{DEFAULT_MODEL} on the processor"


def _cuda_dlls():
    """On Windows, point Python at the CUDA libraries that `pip install nvidia-cublas-cu12
    nvidia-cudnn-cu12` puts in site-packages, so the graphics card can be used."""
    import sys
    if os.name != "nt":
        return []
    found = []
    import site
    roots = list(sys.path) + site.getsitepackages() + [site.getusersitepackages()]
    for root in roots:
        for lib in ("cublas", "cudnn", "cuda_runtime", "cuda_nvrtc"):
            d = os.path.join(root or "", "nvidia", lib, "bin")
            if os.path.isdir(d) and d not in found:
                found.append(d)
    for d in found:
        try:
            os.add_dll_directory(d)
        except (OSError, AttributeError):
            pass
        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    return found


def release():
    """Drop the loaded speech model, so the next one loads where it should (gaming mode
    moves it off the graphics card)."""
    global _model, _where
    _model, _where = None, None


def _gpu_ok():
    try:
        import tars_gaming
        if tars_gaming.is_on():
            return False                 # gaming mode: leave the graphics card to the game
    except Exception:  # noqa: BLE001
        pass
    _cuda_dlls()
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


def model():
    with _loading:                         # two asking at once: load it once
        return _load_model()


def _load_model():
    global _model, _where
    if _model is None:
        print("Loading speech-to-text (first time can take a minute)...", flush=True)
        if _gpu_ok():
            try:
                _model, _where = _open("cuda")
            except Exception as e:  # noqa: BLE001 - missing CUDA libraries: use the processor
                print(f"(speech-to-text: graphics card not usable, {e}; using the processor)", flush=True)
        if _model is None:
            _model, _where = _open("cpu")
        print(f"Speech-to-text: {_where}.", flush=True)
    return _model


def where():
    return _where or "not loaded yet"


def transcribe(audio):
    """Text from 16 kHz float samples, with learned fixes applied. None without faster-whisper."""
    global _model, _where
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return None
    kw = dict(vad_filter=True, beam_size=5, initial_prompt=vocabulary())
    try:
        segments, _ = model().transcribe(audio, **kw)
        text = " ".join(s.text.strip() for s in segments).strip()
    except RuntimeError as e:
        if "cuda" not in str(e).lower() and "cublas" not in str(e).lower() and "cudnn" not in str(e).lower():
            raise
        print(f"(speech-to-text: graphics card failed, {e}; switching to the processor)", flush=True)
        _model, _where = _open("cpu")
        segments, _ = _model.transcribe(audio, **kw)
        text = " ".join(s.text.strip() for s in segments).strip()
    return apply_fixes(text)

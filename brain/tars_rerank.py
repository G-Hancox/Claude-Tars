"""A second look at memory search results: a small reranker reads each hit beside the question.

tars_recall finds candidates two quick ways (words and meaning) and merges them. That's
fast but rough: it can't tell "talked about the battery" from "answered your battery
question". A cross-encoder reads the question and one memory together and scores how well
the memory answers it, then the best are re-sorted (the TARS-AI docs' "neural reranking").

The model is ms-marco-MiniLM-L-6-v2 (Apache 2.0), the 23 MB quantized ONNX copy, run with
onnxruntime and the tokenizers library, which faster-whisper already brings. Downloaded the
first time it's wanted, into .claude_tars\\models\\rerank; until then, and if it ever fails,
search works as before. A search of 20 candidates takes a few tenths of a second.
"""
import os
import threading
import urllib.request

import tars_robot

BASE = "https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2/resolve/main/"
FILES = {"model.onnx": BASE + "onnx/model_quantized.onnx", "tokenizer.json": BASE + "tokenizer.json"}
MAX_TOKENS = 256
_state = {"model": None, "failed": False, "fetching": False}
_lock = threading.Lock()


def folder():
    return os.path.join(tars_robot.SHARED, "models", "rerank")


def _have():
    return all(os.path.isfile(os.path.join(folder(), n)) for n in FILES)


def _fetch(fetch=None):
    fetch = fetch or (lambda u: urllib.request.urlopen(
        urllib.request.Request(u, headers={"User-Agent": "claude-tars"}), timeout=300).read())
    try:
        os.makedirs(folder(), exist_ok=True)
        for name, url in FILES.items():
            path = os.path.join(folder(), name)
            if os.path.isfile(path):
                continue
            print(f"(memory: downloading the reranker's {name}...)", flush=True)
            data = fetch(url)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
    except Exception as e:  # noqa: BLE001
        print(f"(memory: couldn't download the reranker: {e})", flush=True)
    finally:
        _state["fetching"] = False


class Reranker:
    def __init__(self, model_path, tokenizer_path, session=None, tokenizer=None):
        import numpy as np
        self.np = np
        if tokenizer is None:
            from tokenizers import Tokenizer
            tokenizer = Tokenizer.from_file(tokenizer_path)
            tokenizer.enable_truncation(MAX_TOKENS)
            tokenizer.enable_padding()
        self.tok = tokenizer
        if session is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            session = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        self.s = session
        self.inputs = {i.name for i in self.s.get_inputs()}

    def scores(self, query, texts):
        """How well each text answers the query (higher is better)."""
        np = self.np
        if not texts:
            return []
        enc = self.tok.encode_batch([(query, t) for t in texts])
        feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
                "token_type_ids": np.array([e.type_ids for e in enc], dtype=np.int64)}
        out = self.s.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0]
        return [float(x) for x in np.asarray(out).reshape(len(texts), -1)[:, 0]]


def model(fetch=None, background=True):
    """The reranker, or None while it isn't downloaded (that starts in the background) or
    if it won't load."""
    if os.environ.get("TARS_RERANK") == "0":
        return None
    if _state["model"] is not None or _state["failed"]:
        return _state["model"]
    with _lock:
        if not _have():
            if not _state["fetching"]:
                _state["fetching"] = True
                if background:
                    threading.Thread(target=_fetch, args=(fetch,), daemon=True).start()
                else:
                    _fetch(fetch)
            if not _have():
                return None
        try:
            _state["model"] = Reranker(os.path.join(folder(), "model.onnx"),
                                       os.path.join(folder(), "tokenizer.json"))
        except Exception as e:  # noqa: BLE001
            print(f"(memory: the reranker didn't load ({e}); searching without it)", flush=True)
            _state["failed"] = True
    return _state["model"]


def rerank(query, texts, ranker=None):
    """Scores for texts against the query, or None if there's no reranker to ask."""
    ranker = ranker or model()
    if ranker is None:
        return None
    try:
        return ranker.scores(query, texts)
    except Exception as e:  # noqa: BLE001
        print(f"(memory: rerank failed: {e})", flush=True)
        return None

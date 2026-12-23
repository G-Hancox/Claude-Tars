"""Long memory: search everything he's said and heard, not just his short notes.

His notebook and the last of his diary go into every reply, but months of conversations don't
fit. This searches all of it, the way the TARS-AI community's "hybrid" memory does:
  - by words: BM25 keyword scoring, so exact names and numbers are found ("INA260", "Sam")
  - by meaning: embeddings from his own local model server (Ollama, nomic-embed-text),
    so "when did we fix the legs" finds "the servo horns are on now"
  - the two lists merged by reciprocal rank fusion (each result scores by its rank in both)
Without Ollama (or before the embedding model has downloaded) it searches by words alone.

What's searched, from his own folder:
  transcripts\\YYYY-MM-DD.txt   every line said and heard, in pieces of a few lines each
  diary.md and diary-archive\\   every diary line, including the raw ones from before a tidy
  memory.md                     his notebook

Meaning vectors are kept in recall-index.npz in his folder, so each piece is only embedded
once; new pieces get embedded a few hundred at a time when he searches, and the rest at night.
Nothing leaves the PC.
"""
import glob
import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.request

import tars_robot

EMBED_MODEL = "nomic-embed-text"
OLLAMA = "http://127.0.0.1:11434"
WINDOW = 8                 # transcript lines per piece
STRIDE = 6                 # ...overlapping, so a conversation isn't cut in half
EMBED_PER_SEARCH = 200     # at most this many new pieces embedded during one search
RRF_K = 60
# Newer memories count a little more (the TARS-AI docs' "temporal decay"): a boost that halves
# every HALF_LIFE_DAYS. Asked about "last time" or "recently", newer counts a lot more.
HALF_LIFE_DAYS = 14
RERANK_TOP = 20             # candidates the reranker reads (tars_rerank.py)
RECENT_BOOST = 0.35
RECENT_WORDS = re.compile(r"\b(last time|lately|recent(ly)?|latest|newest|the other day|yesterday|"
                          r"this (week|morning|afternoon|evening)|earlier today|just now)\b", re.I)
STOP = set("""a an and are as at be but by for from had has have he her his i if in into is it its
me my no not of on or our she so that the their them then there they this to was we were what
when where which who will with you your yes ok okay just like uh um""".split())

_lock = threading.Lock()
_pulling = {"started": False}


def folder():
    return tars_robot.DATA


def index_path():
    return os.path.join(folder(), "recall-index.npz")


# ---- the pieces ------------------------------------------------------------------------------

LINE = re.compile(r"^(\d\d:\d\d):\d\d\s+(.+?):\s(.*)$")


def pieces():
    """Every searchable piece: {"id", "when", "where", "text"}, oldest first."""
    out = []
    for path in sorted(glob.glob(os.path.join(folder(), "transcripts", "*.txt"))):
        day = os.path.splitext(os.path.basename(path))[0]
        try:
            with open(path, encoding="utf-8") as f:
                lines = [ln.rstrip("\n") for ln in f if ln.strip()]
        except OSError:
            continue
        rows = []
        for ln in lines:
            m = LINE.match(ln)
            if m and "(filler)" not in m.group(2):
                rows.append((m.group(1), f"{m.group(2)}: {m.group(3)}"))
        for i in range(0, max(1, len(rows) - WINDOW + STRIDE), STRIDE):
            chunk = rows[i:i + WINDOW]
            if not chunk:
                break
            text = "\n".join(t for _w, t in chunk)
            out.append({"when": f"{day} {chunk[0][0]}", "where": "conversation", "text": text})
    diary = [os.path.join(folder(), "diary.md")] + sorted(
        glob.glob(os.path.join(folder(), "diary-archive", "*.md")))
    seen = set()
    for path in diary:
        for ln in _md_lines(path):
            if ln in seen:
                continue
            seen.add(ln)
            when = ln[:16] if re.match(r"\d{4}-\d\d-\d\d", ln) else ""
            out.append({"when": when, "where": "diary", "text": ln})
    for ln in _md_lines(os.path.join(folder(), "memory.md")):
        out.append({"when": "", "where": "notebook", "text": ln})
    for p in out:
        p["id"] = hashlib.sha1((p["where"] + p["when"] + p["text"]).encode("utf-8")).hexdigest()[:16]
    return out


def _md_lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [ln[2:].strip() for ln in f if ln.startswith("- ") and ln[2:].strip()]
    except OSError:
        return []


# ---- by words ----------------------------------------------------------------------------------

def words(text):
    return [w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in STOP and len(w) > 1]


def bm25(query, docs, k1=1.4, b=0.75):
    """Scores for each doc (a list of word lists) against the query's words."""
    q = set(words(query))
    if not q or not docs:
        return [0.0] * len(docs)
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1.0
    df = {w: sum(1 for d in docs if w in set(d)) for w in q}
    scores = []
    for d in docs:
        tf, length, s = {}, len(d), 0.0
        for w in d:
            if w in q:
                tf[w] = tf.get(w, 0) + 1
        for w, f in tf.items():
            idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * length / avg))
        scores.append(s)
    return scores


# ---- by meaning --------------------------------------------------------------------------------

def _post(path, body, timeout):
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def embed(texts, post=None):
    """Meaning vectors from Ollama, or None if it can't give them (not running, model not
    downloaded yet: the download is started in the background, once)."""
    post = post or _post
    try:
        out = post("/api/embed", {"model": EMBED_MODEL, "input": list(texts), "keep_alive": "10m"}, 120)
        return out.get("embeddings")
    except Exception as e:  # noqa: BLE001
        if "not found" in str(e).lower() or "404" in str(e):
            _start_pull(post)
        return None


def _start_pull(post):
    if _pulling["started"]:
        return
    _pulling["started"] = True

    def pull():
        try:
            post("/api/pull", {"model": EMBED_MODEL, "stream": False}, 1800)
        except Exception:  # noqa: BLE001
            _pulling["started"] = False
    threading.Thread(target=pull, daemon=True).start()


def _load_index():
    import numpy as np
    try:
        with np.load(index_path(), allow_pickle=False) as z:
            return dict(zip(z["ids"].tolist(), z["vecs"]))
    except (OSError, KeyError, ValueError):
        return {}


def _save_index(vecs):
    import numpy as np
    if not vecs:
        return
    ids = sorted(vecs)
    tmp = index_path() + ".tmp.npz"
    np.savez(tmp, ids=np.array(ids), vecs=np.stack([vecs[i] for i in ids]).astype(np.float16))
    os.replace(tmp, index_path())


def refresh(limit=None, post=None, all_pieces=None):
    """Embed pieces that don't have a vector yet (all of them at night; a few during a search).
    Returns the vectors {id: unit vector}, or {} without Ollama."""
    import numpy as np
    with _lock:
        vecs = _load_index()
        todo = [p for p in (all_pieces or pieces()) if p["id"] not in vecs]
        if limit is not None:
            todo = todo[-limit:]                  # newest first: what he's most likely to want
        changed = False
        for i in range(0, len(todo), 32):
            batch = todo[i:i + 32]
            got = embed([f"search_document: {p['when']} {p['text']}" for p in batch], post)
            if not got:
                break
            for p, v in zip(batch, got):
                v = np.asarray(v, dtype=np.float32)
                vecs[p["id"]] = v / (np.linalg.norm(v) + 1e-9)
            changed = True
        if changed:
            _save_index(vecs)
        return vecs


# ---- searching ---------------------------------------------------------------------------------

def search(query, k=5, days=None, post=None, now=None, rerank=None):
    """The k pieces that best match, in time order: [{"when", "where", "text", "how"}]."""
    import datetime as dt
    import numpy as np
    query = str(query or "").strip()
    if not query:
        return []
    found = pieces()
    if days:
        since = (dt.date.today() if now is None else now) - dt.timedelta(days=int(days))
        found = [p for p in found if not p["when"] or p["when"][:10] >= since.isoformat()]
    if not found:
        return []
    kw = bm25(query, [words(p["when"] + " " + p["text"]) for p in found])
    by_words = [i for i in sorted(range(len(found)), key=lambda i: -kw[i]) if kw[i] > 0][:50]
    by_meaning = []
    vecs = refresh(EMBED_PER_SEARCH, post, found)
    if vecs:
        q = embed([f"search_query: {query}"], post)
        if q:
            qv = np.asarray(q[0], dtype=np.float32)
            qv /= np.linalg.norm(qv) + 1e-9
            have = [i for i, p in enumerate(found) if p["id"] in vecs]
            if have:
                sims = np.stack([vecs[found[i]["id"]].astype(np.float32) for i in have]) @ qv
                by_meaning = [have[j] for j in np.argsort(-sims)[:50] if sims[j] > 0.35]
    score = {}
    for rank, i in enumerate(by_words):
        score[i] = score.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)
    for rank, i in enumerate(by_meaning):
        score[i] = score.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)
    today = dt.date.today() if now is None else now
    boost = RECENT_BOOST * (4 if RECENT_WORDS.search(query) else 1)
    for i in score:
        try:
            age = (today - dt.date.fromisoformat(found[i]["when"][:10])).days
        except ValueError:
            continue                                   # the notebook: no date, no boost
        score[i] *= 1 + boost * 0.5 ** (max(0, age) / HALF_LIFE_DAYS)
    best = sorted(score, key=lambda i: -score[i])[:max(1, int(k))]
    reranked = False
    if rerank is not False and len(score) > 1:
        # A second look: the reranker reads the question beside each of the top candidates.
        # Its score decides the order; the recency boost still tips close calls.
        import tars_rerank
        top = sorted(score, key=lambda i: -score[i])[:RERANK_TOP]
        judged = tars_rerank.rerank(query, [found[i]["text"][:1200] for i in top],
                                    ranker=rerank if rerank not in (None, True) else None)
        if judged:
            def fresh(i):
                try:
                    age = (today - dt.date.fromisoformat(found[i]["when"][:10])).days
                except ValueError:
                    return 0.0
                return boost * 0.5 ** (max(0, age) / HALF_LIFE_DAYS)
            mix = {i: judged[n] + 2.0 * fresh(i) for n, i in enumerate(top)}
            best = sorted(top, key=lambda i: -mix[i])[:max(1, int(k))]
            reranked = True
    # shown oldest first, so a story that ran over several days reads in order
    best.sort(key=lambda i: found[i]["when"] or "9999")
    out = []
    for i in best:
        how = "+".join(n for n, lst in (("words", by_words), ("meaning", by_meaning)) if i in lst)
        how += "+reranked" if reranked else ""
        out.append({"when": found[i]["when"], "where": found[i]["where"], "text": found[i]["text"], "how": how})
    return out


def as_text(results):
    if not results:
        return "Nothing in your memory matches that."
    blocks = []
    for r in results:
        head = " · ".join(x for x in (r["when"], r["where"]) if x)
        blocks.append(f"[{head}]\n{r['text']}")
    return "\n\n".join(blocks)

"""Training his own mind: step 2 of his neural networks.

His local mind is a stock model (gemma4 12B) told who he is. This trains a small add-on
(a LoRA) for it on him: the questions his local mind couldn't handle, as Claude answered them
in his voice (saved quietly by tars_training as he talks). The result is a model of his own,
"<robot>-mind", next to the stock one in Ollama.

  1. Gather (export): his usable examples, split into training and a held-back test set.
  2. Train (WSL, on the graphics card, overnight): brain/mind_train/train.sh, with Unsloth,
     4-bit, then made into an Ollama model.
  3. Judge (judge): both minds answer the held-back questions. The new one is only used if it
     does better: it answers more of them itself instead of handing over, makes fewer things
     up, and sounds closer to how Claude answered as him. Same rule as his wake word.

He tells G himself when he has enough examples (ready_note, checked each night).
Text only, on this PC only: the training set is built from his own saved examples and never
leaves the PC (the base model is downloaded, nothing is uploaded).
"""
import json
import os
import random
import re
import urllib.request

import tars_robot
import tars_training

READY_AT = tars_training.READY_AT          # usable examples before training is worth it
TEST_SHARE = 0.15                          # held back to judge the new mind
SYSTEM = ("You are {name}, the robot G built: deadpan, dry, quietly loyal, honest. Talk like "
          "yourself, briefly, the way you would out loud.")
OLLAMA = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")


def folder(*parts):
    return tars_robot.path("mind-training", *parts)


def model_name():
    return f"{tars_robot.KEY}-mind"


def usable_items():
    return tars_training._items()


def ready():
    return len(usable_items()) >= READY_AT


def status():
    n = len(usable_items())
    st = _state()
    return {"usable": n, "needed": READY_AT, "ready": n >= READY_AT, "model": model_name(),
            "trained": st.get("trained"), "judged": st.get("judged"), "using": st.get("using")}


def _state():
    try:
        with open(folder("state.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(st):
    os.makedirs(folder(), exist_ok=True)
    with open(folder("state.json"), "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)


# ---- 1. gather ---------------------------------------------------------------------------------

def to_chat(item):
    """One example as a conversation: his system line, the few exchanges before, the question,
    and Claude's answer in his voice."""
    msgs = [{"role": "system", "content": SYSTEM.format(name=tars_robot.NAME)}]
    for g, t in (item.get("history") or [])[-4:]:
        if g and t:
            msgs += [{"role": "user", "content": str(g)}, {"role": "assistant", "content": str(t)}]
    msgs += [{"role": "user", "content": item["question"]},
             {"role": "assistant", "content": _clean(item["answer"])}]
    return {"messages": msgs}


def _clean(text):
    """Claude's spoken answer as he'd say it: no markdown leftovers, one line."""
    return " ".join(str(text).replace("**", "").replace("__", "").split())


def export(seed=7):
    """Write train.jsonl and test.jsonl. Returns (train, test) counts."""
    items = usable_items()
    rnd = random.Random(seed)
    rnd.shuffle(items)
    n_test = max(1, round(len(items) * TEST_SHARE)) if len(items) >= 10 else 0
    test, train = items[:n_test], items[n_test:]
    os.makedirs(folder(), exist_ok=True)
    with open(folder("train.jsonl"), "w", encoding="utf-8") as f:
        for it in train:
            f.write(json.dumps(to_chat(it), ensure_ascii=False) + "\n")
    with open(folder("test.jsonl"), "w", encoding="utf-8") as f:
        for it in test:
            f.write(json.dumps({"question": it["question"], "history": it.get("history") or [],
                                "answer": _clean(it["answer"])}, ensure_ascii=False) + "\n")
    return len(train), len(test)


# ---- 3. judge -----------------------------------------------------------------------------------

def _words(t):
    return re.findall(r"[a-z0-9']+", str(t).lower())


def closeness(reply, reference):
    """How close a reply is to Claude's answer, by shared words (0-1)."""
    a, b = _words(reply), _words(reference)
    if not a or not b:
        return 0.0
    common = sum(min(a.count(w), b.count(w)) for w in set(a))
    p, r = common / len(a), common / len(b)
    return 0.0 if not common else 2 * p * r / (p + r)


def score(reply, reference):
    """One answer's score: 0 if it hands over or makes something up, else how close it is."""
    import tars_local
    text = str(reply or "").strip()
    if not text or tars_local.ESCALATE.strip().lower() in text.lower()[:40]:
        return 0.0
    if tars_local.claims_action(text):
        return 0.0
    return 0.25 + 0.75 * closeness(text, reference)


def ask_model(model, question, history=(), post=None, timeout=120):
    import tars_local
    msgs = [{"role": "system", "content": tars_local.LOCAL_RULES}]
    for g, t in list(history)[-4:]:
        msgs += [{"role": "user", "content": g}, {"role": "assistant", "content": t}]
    msgs.append({"role": "user", "content": question})
    body = {"model": model, "stream": False, "think": False, "messages": msgs,
            "options": {"num_ctx": 8192, "temperature": 0.2}}
    if post:
        return post(body)
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return (json.loads(r.read()).get("message") or {}).get("content", "")


def judge(new=None, old=None, post=None, log=print):
    """Both minds on the held-back questions. Uses the new one only if it does better.
    Returns a plain line on how it went."""
    import tars_local
    import tars_start
    new = new or model_name()
    old = old or (tars_start.load_settings().get("local_model") or tars_local.DEFAULT_MODEL)
    if old == new:
        old = tars_local.DEFAULT_MODEL
    try:
        with open(folder("test.jsonl"), encoding="utf-8") as f:
            tests = [json.loads(line) for line in f if line.strip()]
    except OSError:
        return "No test questions yet: gather his examples first."
    if not tests:
        return "No held-back questions to judge with."
    totals = {old: 0.0, new: 0.0}
    for t in tests:
        for m in (old, new):
            try:
                reply = ask_model(m, t["question"], t.get("history") or (), post=post)
            except Exception as e:  # noqa: BLE001 - a model that won't answer scores nothing
                log(f"(mind: {m} didn't answer: {e})")
                reply = ""
            totals[m] += score(reply, t["answer"])
    n = len(tests)
    a, b = totals[old] / n, totals[new] / n
    st = _state()
    st["judged"] = {"old": old, "new": new, "old_score": round(a, 3), "new_score": round(b, 3), "questions": n}
    better = b > a + 0.02
    if better:
        tars_start.save_settings({"local_model": new})
        st["using"] = new
        msg = (f"His own mind did better on {n} questions he'd never seen ({b:.0%} vs {a:.0%}), "
               f"so he's using {new} now.")
    else:
        msg = (f"His own mind didn't beat the stock one ({b:.0%} vs {a:.0%} on {n} questions), "
               f"so he's staying on {old}. More examples usually fix that.")
    _save_state(st)
    log(f"(mind: {msg})")
    return msg


def use_stock():
    """Back to the stock mind (G's call, from Endurance)."""
    import tars_local
    import tars_start
    tars_start.save_settings({"local_model": tars_local.DEFAULT_MODEL})
    st = _state()
    st["using"] = tars_local.DEFAULT_MODEL
    _save_state(st)


# ---- telling G -----------------------------------------------------------------------------------

def ready_note():
    """Once, when he first has enough examples: a line for him to tell G. Else None."""
    st = _state()
    n = len(usable_items())
    if n < READY_AT or st.get("told_ready"):
        return None
    st["told_ready"] = n
    _save_state(st)
    return (f"I've saved {n} answers worth learning from, enough to train a mind of my own. "
            "When you're ready: Endurance, Voice training page, Train my own mind. It runs "
            "overnight on the graphics card.")


def news():
    """Anything about his mind to tell G at his next hello (said once): he's got enough
    examples, or how a newly trained mind did when it was judged."""
    st = _state()
    out = st.pop("news", None)
    if out:
        _save_state(st)
        return out
    return ready_note()


def trained_at():
    try:
        with open(folder("model", "trained-at"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def judge_if_new(log=print):
    """Each night: a mind trained since the last judging gets judged, and the result saved as
    news for his next hello."""
    t = trained_at()
    st = _state()
    if not t or st.get("judged_trained_at") == t:
        return None
    msg = judge(log=log)
    st = _state()
    st["judged_trained_at"] = t
    st["trained"] = t
    st["news"] = msg
    _save_state(st)
    return msg

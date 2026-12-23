"""Examples for teaching his local mind, saved quietly as he talks.

Every time a question goes to Claude instead of the local mind, the question, the few
exchanges before it and Claude's answer are saved, with why it went to Claude and which tools
Claude used. When the local mind gets something wrong (claims it did or saw something), its
wrong reply is kept alongside as an example of what not to say.

Already now, the local mind learns from them without any training: before it answers, the
saved Claude answers closest to the question are put in its instructions as worked examples
(for_prompt), so next time it answers that kind of question itself, the way Claude did.
Later, with a few hundred of these, the PC can train a small add-on (a LoRA) for the local
model overnight so it hands over less and sounds more like him.

Text only, never pictures or audio. Kept on this PC in .claude_tars\\training\\, one file a
month, and nowhere else. Setting "save_training": false in settings.json stops it.
"""
import datetime as dt
import json
import os
import tars_robot  # noqa: E402

FOLDER = os.environ.get("TARS_TRAINING_DIR",
                        tars_robot.path("training"))
MAX_BYTES = 50 * 1024 * 1024      # stop saving past 50 MB in all (years of talk)
READY_AT = 300                    # usable examples before training is worth trying


def enabled():
    try:
        import tars_start
        return tars_start.load_settings().get("save_training", True) is not False
    except Exception:  # noqa: BLE001
        return True


def _files():
    try:
        return sorted(os.path.join(FOLDER, f) for f in os.listdir(FOLDER) if f.endswith(".jsonl"))
    except OSError:
        return []


def save(question, answer, why, history=(), mode=None, tools=(), local_said=None, now=None):
    """Keep one example. why: "routed" (went straight to Claude), "handed_over" (the local
    mind passed), "claimed" (the local mind made something up), or "local_down"."""
    if not enabled() or not question or not answer:
        return False
    if sum(os.path.getsize(f) for f in _files()) > MAX_BYTES:
        return False
    now = now or dt.datetime.now()
    item = {"at": now.isoformat(timespec="seconds"), "why": why, "mode": mode,
            "history": [[g, t] for g, t in history][-6:], "question": question,
            "answer": answer, "tools": [t.split(" @")[0] for t in tools]}
    if local_said:
        item["local_said"] = local_said
    try:
        os.makedirs(FOLDER, exist_ok=True)
        with open(os.path.join(FOLDER, f"{now:%Y-%m}.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except OSError:
        return False
    return True


def counts():
    """(all examples, usable ones). Usable: answered from words alone, without tools that
    a local model can't use (looking, moving, searching...), so it could learn to say them."""
    total = usable = 0
    for path in _files():
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    total += 1
                    if not item.get("tools") and item.get("why") != "routed":
                        usable += 1
        except OSError:
            continue
    return total, usable


def status():
    if not enabled():
        return "switched off (save_training)"
    total, usable = counts()
    if not total:
        return "collecting, no examples yet"
    if usable >= READY_AT:
        return f"{usable} usable of {total} saved: enough to try training"
    return f"collecting: {usable} usable of {total} saved (about {READY_AT} needed)"


# ---- learning now, without training: worked examples in the prompt ---------------------------

def usable(item):
    """An example the local mind could have answered itself: words only, not routed to Claude
    on purpose, and short enough to copy the style of."""
    return (not item.get("tools") and item.get("why") != "routed"
            and item.get("question") and item.get("answer") and len(item["answer"]) <= 700)


def _items(limit=3000):
    out = []
    for path in _files():
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if usable(item):
                        out.append(item)
        except OSError:
            continue
    return out[-limit:]


def examples_for(question, k=3, items=None):
    """The k saved Claude answers closest to this question (by words), best first."""
    import tars_recall
    items = _items() if items is None else [i for i in items if usable(i)]
    if not items or not str(question or "").strip():
        return []
    docs = [tars_recall.words(i["question"]) for i in items]
    scores = tars_recall.bm25(question, docs)
    want = {w for w in tars_recall.words(question) if len(w) > 3 and w not in QUESTION_WORDS}
    best = sorted((s, n) for n, s in enumerate(scores) if s > 0 and want & set(docs[n]))[::-1][:k]
    return [items[n] for _s, n in best]


# Words that every question has: sharing one of these doesn't make two questions alike.
QUESTION_WORDS = set("what which when where does doing your about tell know think could would should "
                     "there their have here like want really going".split())


def for_prompt(question, k=3, items=None):
    """A section for the local mind's instructions: how Claude answered questions like this
    one before, so he answers them himself, the same way, instead of handing over."""
    if not enabled():
        return ""
    found = examples_for(question, k, items)
    if not found:
        return ""
    lines = ["\nHow you answered questions like this before (your Claude mind). Answer the same "
             "way yourself now, in your own words, rather than handing over:"]
    for i in found:
        lines.append(f"- G: {i['question'][:300]}\n  You: {i['answer'][:700]}")
    return "\n".join(lines) + "\n"

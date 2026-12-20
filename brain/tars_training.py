"""Examples for teaching his local mind, saved quietly as he talks.

Every time a question goes to Claude instead of the local mind, the question, the few
exchanges before it and Claude's answer are saved, with why it went to Claude and which tools
Claude used. When the local mind gets something wrong (claims it did or saw something), its
wrong reply is kept alongside as an example of what not to say.

Later, with a few hundred of these, the PC can train a small add-on (a LoRA) for the local
model overnight so it hands over less and sounds more like him. Nothing is trained yet.

Text only, never pictures or audio. Kept on this PC in .claude_tars\\training\\, one file a
month, and nowhere else. Setting "save_training": false in settings.json stops it.
"""
import datetime as dt
import json
import os

FOLDER = os.environ.get("TARS_TRAINING_DIR",
                        os.path.join(os.path.expanduser("~"), ".claude_tars", "training"))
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

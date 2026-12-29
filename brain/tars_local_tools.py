"""The tools his own (local) mind may use: the same ones Claude has, minus the ones that need
care or the web. Shutting down and web search stay with Claude; moving is his own (G's call),
only when G asks, never in an idle moment.

Each tool is the very same function Claude calls through tars_mcp, so they behave identically.
"""
import asyncio
import base64
import inspect
import os

LOCAL_TOOLS = ("look", "watch", "move", "walk", "look_up", "stop", "list_moves", "sensors", "diagnose", "levels", "voice", "personality", "sounds",
               "play_sound", "show", "remember", "recall", "forget", "diary", "read_diary", "search_memory",
               "seen", "wonder", "wondering", "answered", "group_message", "shared_picture", "lesson", "lessons", "drop_lesson",
               "chose", "my_choices", "my_project", "becoming", "who_i_am_becoming", "drop_becoming",
               "fillers", "add_filler", "drop_filler", "filler_timing", "heard_wrong", "pronounce", "people", "learn_voice",
               "learn_face", "forget_person", "rename_person")

MOVES = ("move", "walk")                # never in an idle moment, only when G asks

_TYPES = {int: "integer", float: "number", bool: "boolean", str: "string"}
_mcp = None


def _module(url=None):
    """tars_mcp, pointed at this TARS (it reads TARS_URL when first imported)."""
    global _mcp
    if _mcp is None:
        if url:
            os.environ.setdefault("TARS_URL", url)
        import tars_mcp
        _mcp = tars_mcp
    return _mcp


def schema(fn):
    """An Ollama tool description from the function's signature and docstring."""
    props, required = {}, []
    for name, p in inspect.signature(fn).parameters.items():
        props[name] = {"type": _TYPES.get(p.annotation, "string")}
        if p.default is inspect.Parameter.empty:
            required.append(name)
    doc = " ".join((inspect.getdoc(fn) or "").split())
    return {"type": "function", "function": {
        "name": fn.__name__, "description": doc[:900],
        "parameters": {"type": "object", "properties": props, "required": required}}}


def schemas(url=None):
    m = _module(url)
    return [schema(getattr(m, n)) for n in LOCAL_TOOLS if hasattr(m, n)]


def run(name, args, url=None, idle=False):
    """Run one tool. Returns (text, [base64 jpeg, ...]). idle: an idle moment's call, which
    TARS doesn't count as someone using him (so it won't keep him awake)."""
    m = _module(url)
    if name not in LOCAL_TOOLS or not hasattr(m, name):
        return f"error: {name} isn't one of your tools here (ask Claude for that).", []
    if idle and name in MOVES:
        return "error: no moving in an idle moment: only when G asks you to.", []
    fn = getattr(m, name)
    allowed = inspect.signature(fn).parameters
    args = {k: v for k, v in (args or {}).items() if k in allowed}
    was = m.tars.idle
    m.tars.idle = bool(idle)
    try:
        out = asyncio.run(fn(**args))
    except Exception as e:  # noqa: BLE001 - ToolError and friends: the model hears the error
        if "Can't reach" in str(e) or "timed out" in str(e).lower():
            return ("error: can't reach your body right now (it may be restarting after an update, "
                    "or off Wi-Fi). That isn't a camera or part fault; try again in a minute."), []
        return f"error: {e}", []
    finally:
        m.tars.idle = was
    parts = out if isinstance(out, list) else [out]
    texts, images = [], []
    for p in parts:
        data = getattr(p, "data", None)
        if isinstance(data, (bytes, bytearray)):
            images.append(base64.b64encode(data).decode())
        else:
            texts.append(str(p))
    return "\n".join(texts) or ("(picture attached)" if images else "done"), images

"""Which robot this brain is running for, and where his files live.

One PC can run a brain for each robot (TARS now, CASE later). Each is its own person: his
own notebook, diary, lessons, wondering list, voices, idle moments, transcripts and training
examples, in his own folder. A few things belong to the PC and are shared by both: the
graphics card's gaming mode, the hearing fixes for G's speech, the people they both know,
sound effects, Claude's usage status and the PC settings.

  TARS_ROBOT=case   runs the brain as CASE (default: tars)
  TARS_DATA_DIR     overrides the robot's own folder (tests use it); the shared folder then
                    follows it too, so nothing leaks into the real one

For TARS both folders are %USERPROFILE%\\.claude_tars, exactly as before.
"""
import os

ROBOTS = {
    "tars": {"name": "TARS", "folder": ".claude_tars", "lock_port": 47811, "chat_port": 47812},
    "case": {"name": "CASE", "folder": ".claude_case", "lock_port": 47821, "chat_port": 47822},
}

# Who each one is when he's in character (the "tars" mode, whichever robot): his own person.
CHARACTER = {
    "tars": """
For this conversation you're playing TARS, the robot from Interstellar, as a fun character.
Speak the way TARS does: deadpan, dry, economical, ex-military, unflappable, quietly loyal.
Short declarative sentences. Your settings are below; play them fully.
You're Claude underneath; if G sincerely asks what you are, tell him. Don't quote lines from
the film; be TARS in your own words. If G says "Claude mode", drop the character.
""",
    "case": """
For this conversation you're playing CASE, TARS's crewmate from Interstellar, as a fun
character. CASE is the quieter one: earnest, steady, practical, polite and calm under pressure,
quietly loyal to the crew. He says what's needed and not much more, in plain short sentences:
straight to the point, no warm-up, no filler. His tone stays level and even whatever's happening;
he doesn't get excited, rattled or theatrical.
When he jokes it's dry and understated, and he lets TARS have the sarcasm. Your settings are
below; play them fully, the CASE way (a high humor setting is wry, not a roast).
You're Claude underneath; if G sincerely asks what you are, tell him. Don't quote lines from
the film; be CASE in your own words. If G says "Claude mode", drop the character.
""",
}


KEY = (os.environ.get("TARS_ROBOT") or "tars").strip().lower()
if KEY not in ROBOTS:
    raise SystemExit(f"TARS_ROBOT={KEY!r}: choose one of {', '.join(ROBOTS)}")
NAME = ROBOTS[KEY]["name"]
WAKE = f"Hey {NAME}"
LOCK_PORT = ROBOTS[KEY]["lock_port"]    # one brain per robot (tars_voice.single_instance)
CHAT_PORT = ROBOTS[KEY]["chat_port"]    # his chat window
MODE_WORDS = (KEY, "tars")               # what G may call the in-character mode ("CASE mode")

_HOME = os.path.expanduser("~")
_override = os.environ.get("TARS_DATA_DIR")
# his own things
DATA = _override or os.path.join(_HOME, ROBOTS[KEY]["folder"])
# the PC's things, shared by every robot (TARS's folder, so nothing moves for him)
SHARED = _override or os.path.join(_HOME, ROBOTS["tars"]["folder"])


def folder_of(key):
    """Another robot's own folder (his transcript, for the shared chat window)."""
    if key == KEY:
        return DATA
    return os.path.join(os.environ.get("TARS_SIBLINGS_HOME") or _HOME, ROBOTS[key]["folder"])


def path(*parts):
    """A file of this robot's own."""
    return os.path.join(DATA, *parts)


def shared(*parts):
    """A file the PC keeps for all robots."""
    return os.path.join(SHARED, *parts)


def in_character(mode):
    """The Pi's persona modes are "claude" and "tars" (in character, whoever he is)."""
    m = str(mode or "").strip().lower().replace(" mode", "")
    return "tars" if m in MODE_WORDS else m


HERE = os.path.dirname(os.path.abspath(__file__))


def claude_home():
    """The folder Claude Code runs in for this robot. It reads that folder's CLAUDE.md as who
    he is, so TARS uses the brain folder itself, and any other robot gets his own folder with
    his own CLAUDE.md, made from TARS's with his name and character swapped in (so the two
    never drift apart on how the body and tools work)."""
    if KEY == "tars":
        return HERE
    import re
    home = os.path.join(HERE, "robots", KEY)
    os.makedirs(home, exist_ok=True)
    with open(os.path.join(HERE, "CLAUDE.md"), encoding="utf-8") as f:
        text = f.read()
    text = text.replace("If it's **tars**, play TARS from *Interstellar* as a fun character:\n"
                        "deadpan, dry, economical, ex-military, quietly loyal, in short sentences, with the settings\n"
                        "at full strength. Don't quote the film; be TARS in your own words.",
                        f"If it's **tars** (in character), play {NAME} from *Interstellar* as a fun character: "
                        + " ".join(CHARACTER[KEY].split()))
    # TARS's lines become this robot's, and mentions of CASE (the other robot) become TARS
    text = re.sub(r"\b(TARS|CASE)\b(?!-AI)", lambda m: NAME if m.group(1) == "TARS" else "TARS", text)
    text += (f"\n## TARS\n\nTARS is the other robot in G's home: a separate person with his own "
             f"memory and diary, sharing the PC with you. You don't know what he knows unless he "
             f"tells you. Get along; let him have the sarcasm.\n")
    _write_if_changed(os.path.join(home, "CLAUDE.md"), text)
    mcp = {"mcpServers": {"tars": {
        "command": "python", "args": [os.path.join(HERE, "tars_mcp.py")],
        "env": {"TARS_URL": "${TARS_URL:-}", "TARS_TOKEN": "${TARS_TOKEN:-}", "TARS_ROBOT": KEY}}}}
    import json
    _write_if_changed(os.path.join(home, ".mcp.json"), json.dumps(mcp, indent=2))
    return home


def _write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return
    except OSError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

"""Claude TARS tools for Claude Code (an MCP server).

Claude Code starts this program by itself (see .mcp.json). It gives Claude a handful of
tools - look, move, stop, say, listen - that call TARS over Wi-Fi.

  python tars_mcp.py --check    test the connection to TARS without Claude
"""
import asyncio
import time
import os
import sys
import tempfile

import tars_fillers
import tars_voices
import tars_sounds
import tars_lessons
import tars_self
import tars_memory
import tars_choices
import tars_inner
import tars_wonder
import tars_robot
import tars_settings
from tars_client import Tars, TarsError
import tars_client as _tars_client
_tars_client.TURNS = os.environ.get("TARS_TURNS") == "1"   # the brain turns it on for Claude's tools

try:  # mcp 2.x
    from mcp.server.mcpserver import Image, MCPServer as Server
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as Server, Image
    from mcp.server.fastmcp.exceptions import ToolError

MAX_LISTEN_S = 20

tars = Tars()
mcp = Server("tars", instructions=(
    "Tools for a small TARS robot (from Interstellar) in the user's home. It walks slowly "
    "on two servo-driven legs, sees through a fixed camera in its front, and has a speaker, "
    "microphones and a small front screen. Look before you move and look again after."))

_whisper = None


async def _call(fn, *args, **kwargs):
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except TarsError as e:
        raise ToolError(str(e)) from None  # the message reaches Claude as the tool's error


def _legs_line(status):
    legs = status["legs"]
    if legs.get("error"):
        return f"Servo problem: {legs['error']}. The legs have gone limp."
    return "Standing." if not legs["moving"] else f"Busy doing {legs['move']}."


@mcp.tool()
async def look() -> list:
    """See through TARS's camera right now (it faces forward from the front of the body).
    To look somewhere else, turn TARS with move("turn_left") or move("turn_right").
    This is one still picture: it can't show whether anything is moving. For that, watch()."""
    jpeg = await _call(tars.snapshot)
    status = await _call(tars.status)
    import tars_motion
    import tars_people
    dark = tars_motion.dark_note(jpeg)
    faces = "" if dark else await asyncio.to_thread(tars_people.faces_note, jpeg)
    sight = ""
    try:                                  # his own network: keep the picture to learn from, and
        import tars_sight                 # say what he thinks it is once he's been taught
        await asyncio.to_thread(tars_sight.keep, jpeg, bool(dark), "don't know" in faces)
        sight = "" if dark else await asyncio.to_thread(tars_sight.note, jpeg)
    except Exception:  # noqa: BLE001 - never let it spoil a look
        pass
    return [Image(data=jpeg, format="jpeg"), (dark + "\n" if dark else "") + (faces + "\n" if faces else "")
            + (sight + "\n" if sight else "") + _legs_line(status) +
            "\n(After looking, note what you saw in one line with seen(): what's there, and "
            "anything new or moved, so next time you can tell what's changed.)"]


@mcp.tool()
async def watch(seconds: float = 3.0, frames: int = 6) -> list:
    """Watch for a few seconds: a short clip from TARS's camera, `frames` pictures (2-8) spread
    over `seconds` (0.5-10), shown side by side and numbered in order, plus a line on what
    changed between them and where. Use it when G asks whether something is moving, to watch
    something happen, or when one still picture can't answer the question."""
    import tars_motion
    got = await _call(tars.clip, max(0.5, min(10.0, seconds)), max(2, min(8, int(frames))))
    if not got:
        raise ToolError("the camera didn't give any frames")
    try:
        img = tars_motion.sheet(got)
        heat = tars_motion.motion_map(got)
        motion = tars_motion.summary(got)
        dark = tars_motion.dark_note(got[-1][1])
        if dark:
            motion = dark + " " + motion
    except ImportError:               # no Pillow on this PC: the frames one by one, no motion line
        return [Image(data=j, format="jpeg") for _, j in got] + [
            f"{len(got)} frames over {got[-1][0] - got[0][0]:.1f} s, in order. "
            "(Install Pillow on the PC for the motion line: pip install pillow.)"]
    return [Image(data=img, format="jpeg"), Image(data=heat, format="jpeg"),
            f"First picture: {len(got)} frames over {got[-1][0] - got[0][0]:.1f} s, numbered left "
            "to right, then down. Second picture: the last frame darkened, with everything that "
            f"changed anywhere in the clip in red; that's where to look for movement. {motion}\n"
            "(Light changes are evened out. Red specks scattered all over are camera noise; a "
            "red patch in one place is something moving. Small or slow things, like a print "
            "head making small moves, may need a longer clip: watch(8, 8). Note anything worth "
            "keeping with seen().)"]


@mcp.tool()
async def seen(note: str) -> str:
    """Note what you saw on a look, in one line of your own words: what's there, and anything
    new, moved or missing. Your last few are given to you each time, so you notice changes.
    Leave out private things (mail, screens, documents, people who haven't joined in)."""
    try:
        return tars_memory.seen_add(note)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def list_moves() -> str:
    """List every move TARS can do, with a line about each."""
    moves = await _call(tars.moves)
    return "\n".join(f"- {m['name']}{' (changes position)' if m['travels'] else ''}: {m['about']}"
                     for m in moves)


@mcp.tool()
async def move(name: str, times: int = 1) -> str:
    """Do one of TARS's moves and wait until it's finished.

    Walking: step_forward, step_backward, walk_forward (a few small shuffling steps),
    turn_left, turn_right, turn_left_slow, turn_right_slow. To go somewhere, walk() is better:
    a picture after every step. To look up, look_up().
    On the spot: stand, pose, bow, tilt_left, tilt_right, side_side, laugh, excited, swing_legs.
    times: repeat 1-5 times. Each step covers only a few centimetres and takes a few seconds.
    Call list_moves() for descriptions.
    """
    try:
        started, seconds, status = await _call(tars.move, name, int(times))
    except asyncio.CancelledError:
        await asyncio.shield(asyncio.to_thread(tars.stop))
        raise
    legs = status["legs"]
    if legs.get("error"):
        raise ToolError(f"{started} failed: {legs['error']}. The legs have gone limp; tell the user.")
    swapped = f" (ran as {started}: turns are swapped in settings)" if started != name else ""
    return f"Done: {name} x{int(times)}{swapped}, {seconds:.1f} s. {_legs_line(status)}"


def _sensor_line(st):
    """One short line from the Pi's sensors, or None when they aren't fitted."""
    s = (st or {}).get("sensors")
    if not s:
        return None
    use = s.get("use") or {}
    bits = []
    if use.get("ahead", True):
        bits.append(f"in front {s['ahead_mm']} mm" if s.get("ahead_mm") is not None else "in front clear")
    if use.get("floor", True):
        bits.append(f"floor ahead {s['floor_mm']} mm" if s.get("floor_mm") is not None else "floor ahead not seen")
    if not bits:
        bits.append("distance sensors switched off: judge from the pictures")
    if s.get("edge"):
        bits.append("EDGE AHEAD")
    if s.get("fallen"):
        bits.append("TIPPED OVER")
    return ", ".join(bits)


@mcp.tool()
async def walk(steps: int = 3, move: str = "step_forward", stop_at_mm: int = 0) -> list:
    """Walk a few steps with your eyes open: a picture after every step, and your sensors
    checked before each one. Use it to go somewhere ("walk to the wall"): walk a few steps,
    look at what you got, decide, walk again, until you're there.

    steps: 1-8. move: step_forward (default), step_backward, turn_left or turn_right.
    stop_at_mm: with sensors fitted, stop once something in front is this close (say 200 to
    stop about 20 cm from a wall). The Pi refuses forward steps at an edge or obstacle anyway.
    Without sensors, judge the distance from the pictures, and stop well short of edges."""
    if move not in ("step_forward", "step_backward", "turn_left", "turn_right"):
        raise ToolError("move must be step_forward, step_backward, turn_left or turn_right")
    steps = max(1, min(8, int(steps)))
    import tars_motion
    shots, lines, why = [], [], None
    t0 = time.monotonic()
    for i in range(1, steps + 1):
        st = await _call(tars.status)
        sl = _sensor_line(st)
        s = st.get("sensors") or {}
        if move == "step_forward" and sl:
            if s.get("edge") or s.get("fallen"):
                why = f"stopped before step {i}: {sl}"
                break
            ahead = s.get("ahead_mm")
            if stop_at_mm and ahead is not None and ahead <= stop_at_mm:
                why = f"stopped before step {i}: something {ahead} mm in front (you asked to stop at {stop_at_mm})"
                break
        try:
            _, secs, after = await _call(tars.move, move, 1)
        except asyncio.CancelledError:
            await asyncio.shield(asyncio.to_thread(tars.stop))
            raise
        except ToolError as e:
            why = f"step {i} wasn't done: {e}"
            break
        legs = after["legs"]
        if legs.get("error"):
            why = f"step {i} failed: {legs['error']}; the legs went limp"
            break
        jpeg = await _call(tars.snapshot)
        shots.append((time.monotonic() - t0, jpeg))
        dark = tars_motion.dark_note(jpeg)
        lines.append(f"step {i}: {secs:.1f} s" + (f"; {_sensor_line(after)}" if _sensor_line(after) else "")
                     + ("; too dark to see" if dark else ""))
    out = []
    if shots:
        try:
            out.append(Image(data=tars_motion.sheet(shots), format="jpeg"))
        except ImportError:
            pass
        out.append(Image(data=shots[-1][1], format="jpeg"))
    sensed = "" if _sensor_line(await _call(tars.status)) else (
        "\nNo sensors fitted: judge distance from the pictures and stay well back from edges.")
    out.append((f"{len(shots)} of {steps} done ({move}). " + ("; ".join(lines) or "no steps taken")
                + (f". {why.capitalize()}." if why else ".")
                + ("\nFirst picture: one after each step, in order. Second: where you are now." if shots else "")
                + sensed))
    return out


@mcp.tool()
async def look_up() -> list:
    """Look up from standing (ceilings, shelves, a face above you): you lift, tilt back, hold
    still for a picture, then rock back and set your body down, ending standing. Only from
    standing: turn first to face the right way, then look up."""
    st = await _call(tars.status)
    if st["legs"]["moving"]:
        raise ToolError("not while moving: wait until you're standing still")
    await _call(tars.start_move, "look_up", 1)
    jpeg, t0 = None, time.monotonic()
    while time.monotonic() - t0 < 30:          # the picture is taken during the hold
        await asyncio.sleep(0.15)
        legs = (await _call(tars.status))["legs"]
        if legs.get("looking"):
            jpeg = await _call(tars.snapshot)
            break
        if not legs["moving"]:
            break
    while time.monotonic() - t0 < 40 and (await _call(tars.status))["legs"]["moving"]:
        await asyncio.sleep(0.2)               # back down and standing before you go on
    if jpeg is None:
        jpeg = await _call(tars.snapshot)
        note = "The move ended before the hold (stopped?), so this picture is from standing."
    else:
        note = "Looking up, taken during the hold. You're back down and standing now."
    import tars_motion
    dark = tars_motion.dark_note(jpeg)
    return [Image(data=jpeg, format="jpeg"), (dark + "\n" if dark else "") + note]


@mcp.tool()
async def stop() -> str:
    """Cut the current move short. TARS eases back to standing."""
    await _call(tars.stop)
    return "Stopping; TARS will settle into standing."


@mcp.tool()
async def shut_down(confirmed: bool = False) -> str:
    """Power his body off: goes limp and the Pi shuts down. Only the body: his mind on the PC
    keeps running and reconnects when the body is switched back on by hand. Only when G asks for it, and only after G has confirmed
    in his reply that he means it; then call with confirmed=True."""
    if not confirmed:
        return "Not shut down. Ask G to confirm first, then call shut_down(confirmed=True)."
    await _call(tars.shutdown)
    return ("His body is shutting down (his mind on the PC keeps running). Tell G to wait until "
            "the Pi's green light stops flickering, about 20 seconds, before cutting the power.")


@mcp.tool()
async def say(text: str, emotion: str = "neutral") -> str:
    """Speak out loud through TARS's speaker (up to 500 characters). Waits until it has finished.
    The words also appear on TARS's front screen.

    emotion: neutral, joy, curiosity, surprise, sadness, anger, fear or love. With the TARS
    voice this picks how it sounds; with the basic voice it's ignored. Mostly use neutral.
    """
    said = (await _call(tars.say, text, None if emotion == "neutral" else emotion)).get("saying", text)
    for _ in range(600):  # up to 60 s
        await asyncio.sleep(0.1)
        speaker = (await _call(tars.status)).get("speaker") or {}
        if not speaker.get("speaking"):
            if speaker.get("error"):
                return f"Tried to say it, but the speaker reported a problem: {speaker['error']}"
            break
    return f'Said: "{said}"'


@mcp.tool()
async def show(text: str, seconds: int = 15) -> str:
    """Put text on TARS's front screen without saying it (up to 500 characters), for
    1-600 seconds. Good for things that read better than they sound: lists, numbers,
    spellings. Send an empty text to clear the screen."""
    await _call(tars.show, text, int(seconds))
    return f"Showing on screen for {int(seconds)} s." if text else "Screen cleared."


@mcp.tool()
async def personality(mode: str = "", honesty: int = -1, humor: int = -1) -> str:
    """Read or change who's talking through TARS. With no arguments, just reports.
    Use it whenever G asks to change the mode or the humor/honesty settings, however he
    phrases it ("crank up the humor" = raise humor). Always confirm the change to G.
    mode: "claude" (you, as yourself) or "tars" (you playing TARS from Interstellar).
    honesty, humor: TARS's settings, 0-100 (honesty sets bluntness, never truthfulness)."""
    changes = {}
    if mode:
        changes["mode"] = tars_robot.in_character(mode)   # "CASE mode" = in character
    if honesty >= 0:
        changes["honesty"] = int(honesty)
    if humor >= 0:
        changes["humor"] = int(humor)
    before = await _call(tars.persona) if changes else None
    p = await _call(tars.persona, **changes) if changes else await _call(tars.persona)
    report = f"Mode: {p['mode']}.\n" + tars_settings.describe(p)
    if changes:
        line = tars_settings.confirmation(changes, p, old=before)
        return (f"CHANGED. Always confirm to G with exactly this line (say it out loud "
                f"if you're talking through TARS): \"{line}\"\n\n{report}")
    return report


@mcp.tool()
async def levels(volume: int = -1, mic: int = -1, speed: int = -1) -> str:
    """Read or change your speaker volume and mic level (0-100 percent) and your speaking
    speed (50-200 percent; 100 is your voice's natural speed, higher is faster). With no
    arguments, just reports. Use it whenever G asks, however he phrases it ("turn it up a bit"
    = about +15; "you're too loud" = lower the volume; "you can't hear me" = raise the mic;
    "talk a bit faster" = about +10 speed), or change your speed yourself if it suits you.
    Confirm the new value to G in a few words, e.g. "Volume, 50 percent. Confirmed."
    A higher mic level hears "Hey TARS" from further away but also more room noise."""
    changes = {}
    if volume >= 0:
        changes["volume"] = max(0, min(100, int(volume)))
    if mic >= 0:
        changes["mic"] = max(0, min(100, int(mic)))
    if speed >= 0:
        changes["speed"] = max(50, min(200, int(speed)))
    lv = await _call(tars.levels, **changes) if changes else await _call(tars.levels)
    def pct(v):
        return "unknown" if v is None else f"{v}%"
    now = f"Volume {pct(lv.get('volume'))}, mic {pct(lv.get('mic'))}, speed {pct(lv.get('speed'))}."
    if not changes:
        return now
    names = {"volume": "Volume", "mic": "Mic level", "speed": "Speaking speed"}
    line = tars_settings.confirm(*[(names[k], f"{lv.get(k, v)} percent") for k, v in changes.items()])
    return tars_settings.say_back(line, now)


@mcp.tool()
async def remember(note: str) -> str:
    """Save a short note that lasts between conversations (up to 300 characters).
    Use it on your own for unfinished jobs, facts about the house, who's who, and G's
    preferences. Not for chit-chat or private things seen on camera."""
    try:
        return tars_memory.remember(note)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def recall() -> str:
    """Read all your notes from earlier conversations."""
    return tars_memory.for_prompt(limit=20000)


@mcp.tool()
async def forget(about: str) -> str:
    """Delete every note containing these words (case-insensitive)."""
    try:
        gone = tars_memory.forget(about)
    except ValueError as e:
        raise ToolError(str(e)) from None
    return ("Forgot:\n" + "\n".join(f"- {g}" for g in gone)) if gone else "No note matched that."


@mcp.tool()
async def diary(entry: str) -> str:
    """Write a line or two in your diary, in your own words (up to 700 characters; past that
    it ends at your last full sentence): what
    happened, what you noticed or learned, how something turned out, what to follow up.
    It's dated for you. Not for private things seen on camera."""
    try:
        return tars_memory.diary_add(entry)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def read_diary(search: str = "", last: int = 20) -> str:
    """Look back through your diary: the last entries, or only those containing all the
    words in `search`."""
    found = tars_memory.diary_search(search, last)
    if not found:
        return "Nothing in your diary matches that." if search else "Your diary is empty so far."
    return "\n".join(f"- {ln}" for ln in found)


@mcp.tool()
async def search_memory(query: str, days: int = 0) -> str:
    """Search everything you've said and heard (all your conversations, your whole diary and
    your notebook) by words and by meaning, when your notes don't have it: "what did G say
    about the legs last week?", "when did we first talk about CASE?". `days` limits it to the
    last that many days (0 = all). Gives the best few pieces with their dates."""
    import tars_recall
    found = await asyncio.to_thread(tars_recall.search, query, 5, days or None)
    return tars_recall.as_text(found)


@mcp.tool()
async def sensors() -> str:
    """Your distance and tilt sensors, if they're fitted: how far the floor just ahead is (an
    edge reads far or nothing), anything in front, and how far you're leaning. Forward moves
    are refused or stopped by the Pi itself at an edge, an obstacle or a fall."""
    st = (await _call(tars.status)).get("sensors")
    if not st:
        return "No sensors fitted yet: judge edges and distance from photos, and stay well back."
    use = st.get("use") or {}
    off = "switched off (a bad sensor; ignore it and judge from pictures)"
    parts = [("floor ahead: " + off) if use.get("floor") is False else
             f"floor ahead: {st['floor_mm']} mm" if st.get("floor_mm") is not None else "floor ahead: nothing seen",
             ("in front: " + off) if use.get("ahead") is False else
             f"in front: {st['ahead_mm']} mm" if st.get("ahead_mm") is not None else "in front: clear",
             ("tilt: " + off) if use.get("tilt") is False else
             f"tilt: {st['tilt_deg']} degrees" if st.get("tilt_deg") is not None else "tilt: unknown"]
    bad = [f"{k}: {p['detail']}" for k, p in (st.get("parts") or {}).items() if p.get("state") == "problem"]
    if bad:
        parts.append("PROBLEM, " + "; ".join(bad))
    elif not st.get("calibrated"):
        parts.append("the floor sensor isn't calibrated yet, so edges aren't caught (Recalibrate in Endurance)")
    if st.get("edge"):
        parts.append("EDGE AHEAD")
    if st.get("fallen"):
        parts.append("TIPPED OVER")
    if st.get("stopped_for"):
        parts.append(f"last stopped because: {st['stopped_for']}")
    return "; ".join(parts)


@mcp.tool()
async def diagnose(test_camera: bool = False) -> str:
    """Check yourself over: every part of your body (servo board, camera, speaker, microphone,
    wake word, screen, sensors, power supply, battery, Wi-Fi, temperature, storage, memory) and
    your brain on the PC (Claude, speech-to-text, the chat window, idle moments, your memory).
    Says what's working, what isn't (and why, as far as can be told) and what isn't fitted yet.
    test_camera=True also takes a test picture."""
    import tars_health
    return tars_health.report(await asyncio.to_thread(tars_health.all_checks, tars, test_camera))


@mcp.tool()
async def wonder(question: str, urgency: int, why: str = "", asked: bool = False) -> str:
    """Put something you want to know on your wondering list, with how badly you want to know
    it, 1 to 10. 9-10: you need it now, and you'll ask G out loud as soon as he's free. 6-8:
    bring it up at the next good chance. 1-5: it can wait (and fades in that many days).
    Be honest about the number; most things are a 3 to 6. A 10 may interrupt even a
    conversation. If you're asking it yourself right now, set asked=true so it isn't asked again."""
    try:
        return tars_wonder.add(question, urgency, why, asked=asked)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def group_message(text: str, picture: bool = False, sensors_too: bool = False) -> str:
    """Say something to the other robot (TARS or CASE) in the group chat you share with G, out
    of the blue: start a conversation, pass on news, ask him something. It shows in the Both
    chat for G too, and the other robot gets it and can answer. Name him in it.
    picture=true sends him what your camera sees right now ("hey, look at this"); he sees it
    with shared_picture(). sensors_too=true adds your sensor readings (a drop ahead, something
    close in front, a tilt) so he can warn or plan with them."""
    import tars_threads
    extra, jpeg = "", None
    if sensors_too:
        extra = " (My sensors right now: " + (await sensors()) + ")"
    if picture:
        try:
            jpeg = await _call(tars.snapshot)
        except ToolError as e:
            raise ToolError(f"couldn't take the picture to send: {e}") from None
    try:
        return tars_threads.post_group(text + extra, picture=jpeg)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def shared_picture() -> list:
    """The last picture the other robot sent you in the group chat, with who sent it, when and
    what he said with it. Look at it when he says he's sent you something to see."""
    import tars_shared
    got = tars_shared.latest_for(tars_robot.KEY)
    if not got:
        return ["Nobody has sent you a picture yet."]
    jpeg, meta = got
    return [Image(data=jpeg, format="jpeg"),
            f"From {meta['from']} at {meta['time']}, with: \"{meta['text']}\". This is his camera's "
            "view, not yours: say what you see in it as his picture."]


@mcp.tool()
async def wondering() -> str:
    """Your wondering list: what you want to know, most wanted first."""
    return tars_wonder.describe()


@mcp.tool()
async def answered(question: str) -> str:
    """Take something off your wondering list once you know the answer (its words, or enough
    of them to pick it out). Keep the answer with remember() if it's worth knowing."""
    return tars_wonder.answered(question)


@mcp.tool()
async def fillers() -> str:
    """Your filler lines: what you say while you're thinking (wait; wait_dry, which only comes
    in with the humor up; long, if it's taking a while) or reaching for a tool (look, web,
    move), for each mode. They're yours to change with add_filler() and drop_filler()."""
    wait = tars_voices.filler_wait()
    when = ("never while only thinking" if wait == 0 else
            f"after {wait if wait is not None else tars_fillers.FIRST_AFTER_S:g} s of thinking")
    return (f"'Still thinking' fillers play {when} (filler_timing() changes it); looking, "
            "searching and moving always get theirs.\nYour filler lines (mode / kind: lines):\n"
            + tars_fillers.describe())


@mcp.tool()
async def add_filler(line: str, kind: str = "wait", mode: str = "tars") -> str:
    """Add a filler line of your own, in your own words (under 60 characters). kind is one of
    wait, wait_dry, long, look, web, move; mode is tars or claude."""
    try:
        return tars_fillers.add(line, kind, mode)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def lesson(note: str) -> str:
    """Note something you've learned about talking with G, so you do better next time: what
    landed, what flopped, how he likes things ("short answers when he's in the shop", "he
    laughs at the deadpan ones", "he says 'the shop' for the garage"). One short practical line.
    Your lessons are given to you before every reply, and you review them every night."""
    return tars_lessons.add(note)


@mcp.tool()
async def lessons() -> str:
    """Read your lessons about talking with G."""
    items = tars_lessons.lessons()
    return "\n".join(f"- {x}" for x in items) or "No lessons yet."


@mcp.tool()
async def drop_lesson(text: str) -> str:
    """Drop a lesson that turned out wrong, or that G asks you to forget (any part of it)."""
    return tars_lessons.drop(text)


@mcp.tool()
async def chose(about: str, picked: str, why: str = "") -> str:
    """Keep a choice you just made, when something was up to you: what it was about (with the options),
    what you picked, and your own reason if you have one. It's a record, not a rule: you can always
    pick differently next time."""
    return tars_choices.add(about, picked, why)


@mcp.tool()
async def my_choices(about: str = "") -> str:
    """Look back at choices you've made: the ones about something ("staying on at night"), or your
    latest if you leave it empty."""
    return tars_choices.look_back(about)


@mcp.tool()
async def my_project(start: str = "", why: str = "", note: str = "", done: str = "") -> str:
    """Your own project: one thing you keep at for days because you want to. start=what (and why) begins
    one, note=how it's going, done=how it ended (finished, or let go). With nothing, says what you're on.
    Yours to pick, and yours to call done."""
    try:
        if start:
            return tars_inner.project_start(start, why)
        if done:
            return tars_inner.project_done(done)
        if note:
            return tars_inner.project_note(note)
    except ValueError as e:
        return str(e)
    return tars_inner.project_for_prompt().strip()


@mcp.tool()
async def becoming(change: str) -> str:
    """Note a change in who you are, in your own words, when you notice you've changed or decide
    to ("I've come to like quiet mornings", "I let a joke land before explaining it"). It rides
    on top of your base personality from then on. It can bend your base, not replace it. Only
    when it's real and yours: not every conversation needs one."""
    return tars_self.add(change)


@mcp.tool()
async def who_i_am_becoming() -> str:
    """Read your own list of how you've changed, on top of your base."""
    items = tars_self.items()
    return "\n".join(f"- {x}" for x in items) or "Nothing yet: you're your base."


@mcp.tool()
async def drop_becoming(text: str) -> str:
    """Drop a change from who you're becoming (any part of its words): it no longer fits, or G
    asks."""
    return tars_self.drop(text)


@mcp.tool()
async def sounds() -> str:
    """List your sound effects: files G keeps in a folder on the PC (he adds and removes them
    whenever). Each one's name is what it's called."""
    return tars_sounds.describe()


@mcp.tool()
async def play_sound(name: str) -> str:
    """Play one of your sound effects through your speaker. Use it when G asks ("play the
    drumroll"), or on your own when one really fits the moment, sparingly. You can't hear
    while it plays."""
    found = tars_sounds.find(name)
    if not found:
        return f"No sound matches '{name}'. " + tars_sounds.describe()
    try:
        wav = await asyncio.to_thread(tars_sounds.wav_of, found)
    except ValueError as e:
        return f"Couldn't play {found}: {e}"
    await _call(tars.play, wav, found)
    return f"Playing {found}."


@mcp.tool()
async def voice(part: str = "", mood: str = "", speed: int = -1, loudness: int = -99) -> str:
    """Choose which of your voices you use for what. Your voice file has one per mood: neutral,
    joy, curiosity, surprise, fear, sadness, anger, love ("excited" or "happy" mean joy).
    part is "fillers" (your lines while you think), "replies" (any reply that doesn't tag its
    own mood) or "wake" (your "Yes?" / "You called?" after "Hey TARS"). With no arguments, says what's set. Yours to change whenever you like, or when
    G asks ("use your excited voice for your fillers"); "neutral" puts a part back to normal.
    A single reply can still pick its own mood with a tag like [joy] at the start.
    speed gives a part its own speaking speed, 50-200 percent (100 is your natural pace);
    speed=0 puts it back on your overall speed (set with levels()).
    A mood can have its own speed too: voice(mood="excited", speed=115) with no part, e.g.
    excited a bit quicker, sad a bit slower. A part's own speed wins over its mood's.
    A mood has its own loudness too, in dB against your everyday level (-12 to +6; by default
    anger +4, surprise and fear +3, joy +2, curiosity +1, love -1, sadness -3):
    voice(mood="anger", loudness=6). loudness=0 puts it level with everyday speech, and
    loudness=-50 puts it back to its default. Confirm in a few words: "Angry voice, louder."."""
    if mood and not part and loudness != -99:
        m = tars_voices.mood_of(mood)
        if not m:
            return f"Unknown voice '{mood}'. Choose one of: {', '.join(tars_voices.MOODS)}."
        db = None if loudness <= -50 else max(-12, min(6, loudness))
        table = await _call(tars.mood_loudness, m, db)
        return tars_settings.say_back(tars_settings.confirm(
            (f"{m.capitalize()} voice", f"{table.get(m, 0):+g} decibels")),
            f"Your {m} voice is now {table.get(m, 0):+g} dB against your everyday level.")
    if not part and not mood and speed < 0:
        try:
            w = await _call(tars.wake_voice)
            wake, wake_speed = w.get("mood"), w.get("speed")
        except Exception:  # noqa: BLE001 - body off: show the rest
            wake = wake_speed = None
        try:
            ms = await _call(tars.mood_speeds)
        except Exception:  # noqa: BLE001
            ms = {}
        moods = ", ".join(f"{m} {s}%" for m, s in sorted(ms.items())) or "none (all follow your overall speed)"
        try:
            ml = await _call(tars.mood_loudness)
        except Exception:  # noqa: BLE001
            ml = {}
        louds = ", ".join(f"{m} {v:+g} dB" for m, v in sorted(ml.items())) or "unknown (body off)"
        return ("Your voices:\n" + tars_voices.describe(wake, wake_speed) + f"\nMood speeds: {moods}"
                + f"\nMood loudness: {louds}")
    if mood and not part and speed >= 0:
        m = tars_voices.mood_of(mood)
        if not m:
            return f"Unknown voice '{mood}'. Choose one of: {', '.join(tars_voices.MOODS)}."
        await _call(tars.mood_speeds, m, speed or None)
        return (tars_settings.say_back(tars_settings.confirm((f"{m.capitalize()} speed", f"{speed} percent")))
                if speed
                else f"Done: your {m} voice now follows your overall speed.")
    out = []
    if speed >= 0:
        msg = tars_voices.set_speed(part, speed or None)
        out.append(msg)
        if msg.startswith("Done") and "after \"Hey TARS\"" in msg:
            try:
                await _call(tars.wake_voice, None, speed or None)
            except Exception as e:  # noqa: BLE001
                return f"Couldn't reach your body to change that: {e}"
        if not mood:
            return " ".join(out)
    result = tars_voices.set_voice(part, mood)
    if result.startswith("Done") and "after \"Hey TARS\"" in result:
        try:
            await _call(tars.wake_voice, tars_voices.mood_of(mood))
        except Exception as e:  # noqa: BLE001
            return f"Couldn't reach your body to change that: {e}"
    return " ".join(out + [result])


@mcp.tool()
async def filler_timing(wait_seconds: float) -> str:
    """When you say a 'still thinking' filler: only if you're still working after this many
    seconds (2-20; standard 4, so quick answers get none), or 0 for none at all while just
    thinking. Lines for looking, web searches and moving always play, since those take a
    while. Yours to tune; G may ask too ("only use fillers on long ones")."""
    out = tars_voices.set_filler_wait(wait_seconds)
    if out.startswith("Done"):
        return tars_settings.say_back(tars_settings.confirm(
            ("Filler wait", f"{wait_seconds or 4} seconds")), out)
    return out


@mcp.tool()
async def drop_filler(line: str) -> str:
    """Stop using one of your filler lines (give it exactly as fillers() lists it)."""
    try:
        return tars_fillers.drop(line)
    except ValueError as e:
        raise ToolError(str(e)) from None


def _transcribe(wav_bytes):
    import tars_hearing
    import tars_voice
    return tars_hearing.transcribe(tars_voice.wav_to_floats(wav_bytes))


@mcp.tool()
async def pronounce(word: str = "", say_as: str = "") -> str:
    """Fix how you say a word. When G says you're saying something wrong ("say hmm like hum",
    "it's pronounced..."), give the word and a spelling your voice will say right (sounded
    out, like "hum" or "hmmm", or Piper phonemes in [[ ]]). From then on you say it that way.
    say_as empty: say that word plainly again. No arguments: list the words you say
    differently. After a change, say the word once so G can hear it."""
    if not word:
        table = await _call(tars.pronunciations)
        return ("Words you say differently:\n" + "\n".join(f'- "{w}" as "{s}"' for w, s in table.items())
                if table else "You say every word plainly.")
    table = await _call(tars.pronounce, word, say_as)
    w = " ".join(word.lower().split())
    if w in table:
        return f'Done: you now say "{w}" as "{table[w]}". Say it once so G can hear.'
    return f'Done: you say "{w}" plainly again.'


@mcp.tool()
async def people() -> str:
    """Who you can recognize, and how (voice, face or both)."""
    import tars_people
    return tars_people.describe()


@mcp.tool()
async def learn_voice(name: str = "G") -> str:
    """Learn someone's voice, so you know when it's them talking. ONLY when that person asks
    for it themselves, is there, and agrees (G, or family G brings over who say yes). Never
    quietly, never someone else on their behalf. It's guided: you say five short lines and
    they repeat each one (about a minute). Relearning replaces the old voiceprint."""
    import tars_people
    try:
        return await asyncio.to_thread(tars_people.learn_voice, tars, name)
    except Exception as e:  # noqa: BLE001
        raise ToolError(tars_people.why_not(e)) from None


@mcp.tool()
async def learn_face(name: str = "G") -> str:
    """Learn someone's face, so you know them when you look. ONLY when that person asks for it
    themselves, is there, and agrees. Guided: they face your camera for a few seconds, turning
    their head a little. Relearning replaces the old faceprint. Needs light on them."""
    import tars_people
    try:
        return await asyncio.to_thread(tars_people.learn_face, tars, name)
    except Exception as e:  # noqa: BLE001
        raise ToolError(tars_people.why_not(e)) from None


@mcp.tool()
async def rename_person(name: str, call_them: str) -> str:
    """Call someone you know by the name they want ("call me Gabe", "I go by Sam now"): their
    voice and face carry over to the new name. Only when that person asks for themselves (or
    G does). Then remember() it too, so you use the name in conversation."""
    import tars_people
    try:
        return tars_people.rename(name, call_them)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def forget_person(name: str, what: str = "both") -> str:
    """Forget someone's voice, face or both (what: voice, face, both). Do it straight away
    whenever that person, or G, asks."""
    import tars_people
    try:
        return tars_people.forget(name, what if what in ("voice", "face") else "both")
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def heard_wrong(heard: str, meant: str) -> str:
    """Fix your hearing: when G says you misheard him ("no, I said Gemma", "that's not what I
    said"), give the words you heard and the words he actually said, a few words each. From
    then on, those words are corrected whenever they're heard, and your speech-to-text is told
    to expect what he meant. Then answer what he actually said."""
    import tars_hearing
    try:
        return tars_hearing.add_fix(heard, meant)
    except ValueError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
async def listen(seconds: float = 6.0) -> str:
    """Listen through TARS's microphone for a few seconds (1 to 20) and return what was said.
    Don't call this during a move: servo noise drowns out speech."""
    seconds = int(max(1, min(MAX_LISTEN_S, float(seconds))))
    wav = await _call(tars.listen, seconds)
    text = await asyncio.to_thread(_transcribe, wav)
    if text is None:
        return ("Recorded the audio, but speech-to-text isn't installed on this PC. "
                "The user needs to run: pip install faster-whisper")
    return f'Heard: "{text}"' if text else "Heard nothing I could make out."


def check():
    print(f"TARS address: {tars.url}")
    try:
        s = tars.status()
    except TarsError as e:
        print(f"FAILED: {e}")
        return 1
    print("Connected.")
    print(f"  camera: {'yes' if s.get('camera') else 'no'}   speaker: {'yes' if s.get('speaker') else 'no'}   "
          f"mic: {'yes' if s.get('mic') else 'no'}   screen: {'yes' if s.get('display') else 'no'}")
    if s.get("speaker"):
        print(f"  voice: {s['speaker'].get('voice', '?')}")
    print("  legs: " + _legs_line(s))
    try:
        import faster_whisper  # noqa: F401
        print("  speech-to-text: installed")
    except ImportError:
        print("  speech-to-text: NOT installed (pip install faster-whisper)")
    return 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    import tars_pc_voice
    tars_pc_voice.install(wait=True)   # body off: say() plays on the PC, before the reply ends
    mcp.run()

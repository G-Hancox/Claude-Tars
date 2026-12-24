"""TARS's transcript on the PC: everything he says and shows, what's said to him, and why he
chose what he did, one line each, kept by day.

The Pi records every spoken and on-screen line wherever it came from; the always-running
brain collects them here, with what happens only on the PC (his nightly tidy, power on/off):
  %USERPROFILE%\\.claude_tars\\transcripts\\YYYY-MM-DD.txt
"Show transcript" in the tray opens a live window onto today's file.
"""
import datetime as dt
import os
import tars_robot  # noqa: E402
import re
import threading
import time

FOLDER = os.path.join(tars_robot.DATA,
                      "transcripts")
_lock = threading.Lock()
LABELS = {"said": "", "screen": " (screen)", "voice": " (voice)", "phone": " (phone page)", "chat": " (chat)", "group": " (group)", "filler": " (filler)",
          "pc": " (PC, body off)",
          "idle": " (idle moment)", "dream": " (overnight)", "event": ""}


def path_for(day=None):
    return os.path.join(FOLDER, f"{(day or dt.date.today()).isoformat()}.txt")


MARKS = re.compile(r"\s*\[\s*(?:long\s+)?(?:beat|pause)\s*\]\s*|\s*\[\s*(?:loud|soft)\s*\]\s*", re.I)


BUILDER_MARKS = ("(From Claude Coder", "(From Claude, the builder")
BUILDER = "Claude"


def from_builder(text):
    """A message Claude the builder typed (tars_builder puts a note in front of it): its own
    words, without the note, or None if it isn't one."""
    text = str(text or "").strip()
    if not text.startswith(BUILDER_MARKS):
        return None
    end = text.find(") ")
    return text[end + 2:].strip() if end > 0 else text


def write(who, text, kind="said", when=None):
    """Add one line to the day's transcript. Timing and emphasis marks ([beat], [loud]...) are
    for his voice only, so they're left out. Claude the builder's messages arrive as G's: they're
    written as his own, so the chat shows him in his own bubble and nobody takes him for G."""
    when = when or dt.datetime.now()
    if who == "G" and from_builder(text) is not None:
        who, text = BUILDER, from_builder(text)
    text = " ".join(MARKS.sub(" ", str(text)).split())
    if not text:
        return None
    line = f"{when:%H:%M:%S}  {who}{LABELS.get(kind, f' ({kind})')}: {text}"
    os.makedirs(FOLDER, exist_ok=True)
    with _lock:
        with open(path_for(when.date()), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return line


class Recorder:
    """Follows the Pi's transcript and copies each new line into the day's file."""

    def __init__(self, tars, write=write, sleep=time.sleep):
        self.tars = tars          # a Tars client marked idle=True: following isn't "using" him
        self.write = write
        self.sleep = sleep
        self.after = None         # last line copied; None until we've caught up
        self._running = False

    def poll_once(self, wait=25):
        from tars_client import TarsError
        try:
            if self.after is None:                       # start from now, not from old lines
                _, self.after = self.tars.transcript(0, 0)
                return 0
            items, latest = self.tars.transcript(self.after, wait)
        except TarsError:
            return -1                                    # a blip or he's off: keep our place
        for item in items:
            when = dt.datetime.fromtimestamp(item.get("t") or time.time())
            self.write(item.get("who", "?"), item.get("text", ""), item.get("kind", "said"), when)
            self.after = max(self.after or 0, item["id"])
        if latest is not None and latest < (self.after or 0):
            self.after = latest                          # the Pi restarted and counts from 1 again
        return len(items)

    def start(self):
        self._running = True

        def loop():
            while self._running:
                if self.poll_once() < 0:
                    self.sleep(10)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._running = False

"""Everything TARS says (and what's said to him), as a running transcript.

The Pi records every line his speaker says and his screen shows, wherever it came from (the
chat window, the voice program, idle moments, fillers, a fall). The PC adds what it heard
and why he chose what he did. The always-running brain on the PC collects it all into a daily
file and the transcript window.

  GET  /transcript?after=N&wait=25   lines newer than N (waits up to `wait` s for one)
  POST /transcript {"who": "G", "text": "...", "kind": "voice"}   add a line
"""
import threading
import time
from collections import deque


class Transcript:
    def __init__(self, keep=500, clock=time.time):
        self._cond = threading.Condition()
        self._items = deque(maxlen=keep)
        self._next = 1
        self._clock = clock

    def add(self, who, text, kind="said"):
        text = " ".join(str(text).split())[:4000]
        if not text:
            return None
        with self._cond:
            item = {"id": self._next, "t": round(self._clock(), 3), "who": str(who)[:20],
                    "kind": str(kind)[:20], "text": text}
            self._items.append(item)
            self._next += 1
            self._cond.notify_all()
            return item["id"]

    def latest_id(self):
        with self._cond:
            return self._next - 1

    def after(self, after, wait=0.0, limit=100):
        with self._cond:
            if after >= self._next:     # the PC kept its place across a Pi restart: start over
                after = 0
            def newer():
                return [i for i in self._items if i["id"] > after]
            found = newer()
            if not found and wait > 0:
                self._cond.wait_for(lambda: bool(newer()), wait)
                found = newer()
            return found[:limit]


def record_speech(speaker, transcript):
    """Wrap the speaker so every line it says lands in the transcript."""
    say = speaker.say

    def say_and_record(text, emotion=None, speed=None, kind="said"):
        from .audio import without_beats
        transcript.add("TARS", without_beats(text), kind)   # [beat]s are timing, not words
        return say(text, emotion, speed) if speed else say(text, emotion)
    speaker.say = say_and_record
    speaker.records_kind = True
    return speaker


def record_screen(display, transcript):
    show = display.show_text

    def show_and_record(text, seconds=15.0):
        transcript.add("TARS", text, "screen")
        return show(text, seconds)
    display.show_text = show_and_record
    return display

"""Copies the Pi's log onto this PC, next to brain.log, so both halves can be read in one
place for bug checks: %USERPROFILE%\\.claude_tars\\pi.log (the last ~5 MB, then pi.log.1).

Every 30 seconds while his body's on, the new lines are fetched (GET /log) and appended.
When the Pi program restarts its line numbers start again, and that's noted in the file.
"""
import os
import time

from tars_client import TarsError

DATA = os.environ.get("TARS_DATA_DIR", os.path.join(os.path.expanduser("~"), ".claude_tars"))
EVERY_S = 30
MAX_BYTES = 5 * 1024 * 1024


class PiLog:
    def __init__(self, tars, path=None, clock=time.monotonic):
        self.tars = tars
        self.path = path or os.path.join(DATA, "pi.log")
        self.clock = clock
        self.last_id = 0
        self.started = None
        self.next_at = 0.0

    def tick(self):
        """Fetch and append what's new, if it's time. Returns how many lines were written."""
        if self.clock() < self.next_at:
            return 0
        self.next_at = self.clock() + EVERY_S
        try:
            got = self.tars._request("GET", f"/log?after={self.last_id}", timeout=5)
        except TarsError:
            return 0                                   # body off or busy: next time
        notes = []
        if self.started is not None and got.get("started") != self.started:
            notes.append("----- TARS (Pi) program restarted -----")
            self.last_id = 0
            got = self._again(got)
        elif got.get("last", 0) < self.last_id:        # numbers went backwards: restarted too
            notes.append("----- TARS (Pi) program restarted -----")
            self.last_id = 0
            got = self._again(got)
        self.started = got.get("started")
        lines = got.get("lines") or []
        if lines and lines[0][0] > self.last_id + 1 and self.last_id:
            notes.append(f"----- {lines[0][0] - self.last_id - 1} lines missed -----")
        out = notes + [text for _, text in lines]
        if lines:
            self.last_id = lines[-1][0]
        if out:
            self._write(out)
        return len(lines)

    def _again(self, got):
        try:
            return self.tars._request("GET", "/log?after=0", timeout=5)
        except TarsError:
            return got

    def _write(self, lines):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        try:
            if os.path.getsize(self.path) > MAX_BYTES:
                os.replace(self.path, self.path + ".1")
        except OSError:
            pass
        with open(self.path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

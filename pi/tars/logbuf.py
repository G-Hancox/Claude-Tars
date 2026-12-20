"""His recent log, kept in memory so the PC can copy it (GET /log).

Everything the Pi program prints, warnings and crash tracebacks included, still goes to the
service's own journal as before; a copy of each line is also kept here (the last few
thousand), numbered, so the PC brain can fetch what's new and write it next to its own log.
"""
import collections
import sys
import threading
import time

MAX_LINES = 5000


class LogBuffer:
    def __init__(self, max_lines=MAX_LINES, clock=time.time):
        self.lines = collections.deque(maxlen=max_lines)
        self.next_id = 1
        self.clock = clock
        self.lock = threading.Lock()
        self.started = clock()             # tells the PC when the Pi program restarted

    def add(self, text):
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.clock()))
        with self.lock:
            self.lines.append((self.next_id, f"{stamp}  {text}"))
            self.next_id += 1

    def after(self, last_id, limit=2000):
        """Lines newer than last_id (oldest first), at most `limit`."""
        with self.lock:
            out = [ln for ln in self.lines if ln[0] > last_id]
            return {"lines": out[:limit], "last": self.next_id - 1, "started": self.started}


class _Tee:
    """Wraps stdout or stderr: writes go through untouched, and each finished line is copied."""

    def __init__(self, stream, buf, prefix=""):
        self.stream, self.buf, self.prefix = stream, buf, prefix
        self.partial = ""

    def write(self, s):
        try:
            self.stream.write(s)
        except Exception:  # noqa: BLE001 - a closed console mustn't break the program
            pass
        self.partial += s
        while "\n" in self.partial:
            line, self.partial = self.partial.split("\n", 1)
            if line.strip():
                self.buf.add(self.prefix + line.rstrip())
        return len(s)

    def flush(self):
        try:
            self.stream.flush()
        except Exception:  # noqa: BLE001
            pass

    def __getattr__(self, name):
        return getattr(self.stream, name)


BUFFER = LogBuffer()


def install():
    """Copy everything printed from now on (call once, at start)."""
    if not isinstance(sys.stdout, _Tee):
        sys.stdout = _Tee(sys.stdout, BUFFER)
    if not isinstance(sys.stderr, _Tee):
        sys.stderr = _Tee(sys.stderr, BUFFER, "! ")
    return BUFFER

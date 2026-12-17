"""A live window onto TARS's transcript: today's lines, newest at the bottom, as they happen.

  python tars_start.py transcript      (or "Show transcript" in the tray)

It follows %USERPROFILE%\\.claude_tars\\transcripts\\<today>.txt, which the always-running brain
writes. If the brain isn't running, it says so; the window still shows what's there.
"""
import datetime as dt
import os

import tars_transcript

POLL_MS = 1000
SHOW_LINES = 400
COLORS = {"TARS": "#ffa040", "G": "#7cc7ff", "PC": "#8a8f98"}


def tail(path, n=SHOW_LINES):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()[-n:]
    except OSError:
        return []


def who_of(line):
    """The speaker in a line like '14:02:11  TARS (idle moment): ...'."""
    rest = line[10:] if len(line) > 10 else line
    return rest.split(" ", 1)[0].split(":", 1)[0]


def run(brain_running=lambda: True):
    import tkinter as tk
    root = tk.Tk()
    root.title("TARS transcript")
    root.geometry("760x460")
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        root.iconbitmap(os.path.join(here, "icons", "tars-icon.ico"))
    except Exception:  # noqa: BLE001
        pass
    text = tk.Text(root, wrap="word", bg="#16181d", fg="#d8dbe0", insertbackground="#d8dbe0",
                   font=("Consolas", 10), padx=10, pady=8, borderwidth=0)
    scroll = tk.Scrollbar(root, command=text.yview)
    text.configure(yscrollcommand=scroll.set, state="disabled")
    status = tk.Label(root, anchor="w", bg="#0f1115", fg="#8a8f98", padx=10)
    status.pack(side="bottom", fill="x")
    scroll.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    for who, color in COLORS.items():
        text.tag_configure(who, foreground=color)

    state = {"day": None, "count": 0}

    def refresh():
        day = dt.date.today()
        path = tars_transcript.path_for(day)
        lines = tail(path)
        at_bottom = text.yview()[1] > 0.98
        if day != state["day"] or len(lines) < state["count"]:
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.configure(state="disabled")
            state["day"], state["count"] = day, 0
        new = lines[state["count"]:] if state["count"] <= len(lines) else lines
        if new:
            text.configure(state="normal")
            for line in new:
                text.insert("end", line + "\n", who_of(line))
            text.configure(state="disabled")
            if at_bottom or state["count"] == 0:
                text.see("end")
        state["count"] = len(lines)
        status.configure(text=(f"{day:%A %d %B} · {len(lines)} lines · {path}"
                               if brain_running() else
                               "The background brain isn't running, so nothing new is being recorded. "
                               "Start it with Run TARS always.bat."))
        root.after(POLL_MS, refresh)

    refresh()
    root.mainloop()

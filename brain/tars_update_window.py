"""The update window: a small box with a progress bar while TARS updates.

Used by Update TARS.bat and the tray's "Update everything now". Where there's no screen
(or no tkinter), the same messages go to the console instead.
"""
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
CLOSE_AFTER_MS = 4000        # a successful update closes itself after a few seconds


def run(do_update, after=None, heading="Updating TARS"):
    """do_update(progress) -> True if new code went in. after() runs once that's done
    (restarting the background brain), and its result is mentioned. Returns do_update's."""
    try:
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
    except Exception:  # noqa: BLE001 - no tkinter or no screen: plain text
        return _console(do_update, after)
    return _window(tk, ttk, root, do_update, after, heading)


def _console(do_update, after):
    def progress(stage, fraction, text):
        print(text, flush=True)
    updated = do_update(progress)
    if updated and after and after():
        print("Restarted the background brain on the new code.", flush=True)
    return updated


def _window(tk, ttk, root, do_update, after, heading="Updating TARS"):
    root.title(heading)
    root.resizable(False, False)
    try:
        root.iconbitmap(os.path.join(HERE, "icons", "tars-always.ico"))
    except Exception:  # noqa: BLE001 - no icon is fine
        pass
    root.configure(padx=22, pady=18)
    root.attributes("-topmost", True)

    title = ttk.Label(root, text=heading, font=("Segoe UI", 12, "bold"))
    title.pack(anchor="w")
    text = ttk.Label(root, text="Starting...", width=52)
    text.pack(anchor="w", pady=(6, 10))
    bar = ttk.Progressbar(root, length=380, mode="determinate", maximum=100)
    bar.pack()
    button = ttk.Button(root, text="Close", command=root.destroy, state="disabled")
    button.pack(anchor="e", pady=(14, 0))

    result = {"updated": False}

    def show(stage, fraction, message):
        text.configure(text=message)
        if fraction is None and stage == "download":
            if str(bar["mode"]) != "indeterminate":
                bar.configure(mode="indeterminate")
                bar.start(12)
        else:
            if str(bar["mode"]) == "indeterminate":
                bar.stop()
                bar.configure(mode="determinate")
            if fraction is not None:
                bar["value"] = fraction * 100
        if stage in ("done", "current", "failed"):
            title.configure(text={"done": "TARS is up to date", "current": "Already up to date",
                                  "failed": "Update didn't work"}[stage])
            button.configure(state="normal")

    def progress(stage, fraction, message):
        result["stage"] = stage
        root.after(0, show, stage, fraction, message)

    def work():
        updated = do_update(progress)
        result["updated"] = updated
        if updated and after:
            restarted = after()
            if restarted:
                root.after(0, lambda: text.configure(
                    text=text.cget("text") + "\nThe background brain restarted on the new code."))
        if result.get("stage") != "failed":
            root.after(CLOSE_AFTER_MS, root.destroy)   # a problem stays up until Close

    threading.Thread(target=work, daemon=True).start()
    root.mainloop()
    return result["updated"]

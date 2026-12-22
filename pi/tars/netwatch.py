"""Wi-Fi watchdog: if TARS can't reach the router for a while, restart his Wi-Fi.

Sometimes, after a boot or out of nowhere, the Pi's Wi-Fi sits disconnected for minutes while
TARS himself runs fine ("Hey TARS" still answers, but the PC can't find him). Rather than wait
for a power-cycle, every `every_s` he pings the router; after `down_s` of no answer he turns
Wi-Fi off and on again (NetworkManager), then gives it time to rejoin before checking again.
If he stays out of reach (out in the yard), he never gives up: he just waits longer between
restarts, doubling up to `max_gap_s`, so he's back within a few minutes of coming home.

Turning Wi-Fi off and on needs root: install-service.sh allows just these two commands
(`nmcli radio wifi off` / `on`) for the pi user.
"""
import re
import subprocess
import threading
import time


def default_gateway(run=subprocess.run):
    """The router's address from `ip route`, or None if there's no route at all."""
    try:
        out = run(["ip", "route", "show", "default"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"default via (\S+)", out or "")
    return m.group(1) if m else None


def can_reach(host, run=subprocess.run):
    if not host:
        return False
    try:
        return run(["ping", "-c", "1", "-W", "2", host], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def restart_wifi(run=subprocess.run, sleep=time.sleep):
    """Wi-Fi off, a moment, on. Returns None, or what went wrong."""
    for state in ("off", "on"):
        r = run(["sudo", "-n", "/usr/bin/nmcli", "radio", "wifi", state],
                capture_output=True, text=True, timeout=20)
        if r.returncode:
            return (r.stderr or r.stdout or f"nmcli radio wifi {state} failed").strip()
        if state == "off":
            sleep(3)
    return None


class NetWatch:
    def __init__(self, every_s=15.0, down_s=60.0, settle_s=90.0, max_gap_s=300.0,
                 gateway=default_gateway, reach=can_reach, restart=restart_wifi,
                 clock=time.monotonic, log=print):
        self.every_s, self.down_s, self.settle_s = every_s, down_s, settle_s
        self.max_gap_s = max_gap_s
        self.gap_s = down_s           # how long down before the next restart; grows while it fails
        self.gateway, self.reach, self.restart = gateway, reach, restart
        self.clock, self.log = clock, log
        self.down_since = None
        self.quiet_until = 0.0
        self.restarts = []            # times of restarts (clock), for the hourly limit
        self.last_restart = None      # wall-clock text of the last one
        self.error = None
        self._running = False

    def step(self):
        """One check. Returns "ok", "down", "restarted" or "waiting"."""
        now = self.clock()
        if now < self.quiet_until:
            return "waiting"                         # still rejoining after a restart
        if self.reach(self.gateway()):
            if self.down_since is not None:
                self.log(f"Wi-Fi is back after {now - self.down_since:.0f} s.")
            self.down_since = None
            self.gap_s = self.down_s
            return "ok"
        if self.down_since is None:
            self.down_since = now
        if now - self.down_since < self.gap_s:
            return "down"
        self.restarts = [t for t in self.restarts if now - t < 3600]
        self.log(f"Can't reach the router for {now - self.down_since:.0f} s: restarting Wi-Fi.")
        problem = self.restart()
        self.error = problem
        if problem:
            self.log(f"Couldn't restart Wi-Fi: {problem}")
        self.restarts.append(now)
        self.last_restart = time.strftime("%H:%M")
        self.quiet_until = now + self.settle_s
        self.down_since = None
        self.gap_s = min(self.gap_s * 2, self.max_gap_s)   # still away? wait longer next time
        return "restarted"

    def start(self):
        self._running = True

        def loop():
            while self._running:
                try:
                    self.step()
                except Exception as e:  # noqa: BLE001 - keep watching
                    self.error = repr(e)
                time.sleep(self.every_s)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._running = False

    def status(self):
        return {"restarts_last_hour": len([t for t in self.restarts if self.clock() - t < 3600]),
                "last_restart": self.last_restart, "error": self.error}

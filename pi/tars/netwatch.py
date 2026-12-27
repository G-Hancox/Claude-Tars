"""Wi-Fi watchdog: if TARS can't reach the router for a while, restart his Wi-Fi.

Sometimes, after a boot or out of nowhere, the Pi's Wi-Fi sits disconnected for minutes while
TARS himself runs fine ("Hey TARS" still answers, but the PC can't find him). Rather than wait
for a power-cycle, every `every_s` he pings the router; after `down_s` of no answer he turns
Wi-Fi off and on again (NetworkManager), then gives it time to rejoin before checking again.
If he stays out of reach (out in the yard), he never gives up: he just waits longer between
restarts, doubling up to `max_gap_s`, so he's back within a few minutes of coming home.

Turning Wi-Fi off and on needs root: install-service.sh allows just these two commands
(`nmcli radio wifi off` / `on`) for the pi user.

Every drop is logged with what the Wi-Fi looked like when it went (signal, power, temperature),
so a drop can be told apart from a weak signal or a sagging supply. Debug mode (POST /debug,
"debug mode on" to the PC) also logs a reading every check, for a few hours, then turns itself off.
"""
import json
import os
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


def ping_ms(host, run=subprocess.run):
    """Round trip to the router in ms, or None if no answer."""
    if not host:
        return None
    try:
        out = run(["ping", "-c", "1", "-W", "2", host], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"time[=<]([\d.]+)", out.stdout or "")
    return float(m.group(1)) if out.returncode == 0 and m else None


def temperature_c(path="/sys/class/thermal/thermal_zone0/temp"):
    try:
        with open(path) as f:
            return round(int(f.read().strip()) / 1000)
    except (OSError, ValueError):
        return None


def reading(gateway=None, ping=None):
    """One line on how his Wi-Fi, power and temperature look right now."""
    from . import vitals
    parts = []
    w = vitals.wifi()
    parts.append(f"signal {w['signal_dbm']} dBm ({w['quality']})" if w else "signal unknown (not joined?)")
    if ping is not None or gateway:
        parts.append(f"router ping {ping:.0f} ms" if ping is not None else "router not answering")
    pw = vitals.power_flags()
    if pw:
        parts.append("power LOW now" if pw["undervoltage_now"] else
                     "power ok (dipped since boot)" if pw["undervoltage_since_boot"] else "power ok")
    t = temperature_c()
    if t is not None:
        parts.append(f"{t} C")
    return " · ".join(parts)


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


STARTUP_S = 60.0     # after he starts, Wi-Fi gets this long to join before a miss counts


class NetWatch:
    def __init__(self, every_s=15.0, down_s=60.0, settle_s=90.0, max_gap_s=300.0,
                 gateway=default_gateway, reach=can_reach, restart=restart_wifi,
                 clock=time.monotonic, log=print, describe=reading, wall=time.time, ping=ping_ms, debug_file=None,
                 startup_s=STARTUP_S):
        self.every_s, self.down_s, self.settle_s = every_s, down_s, settle_s
        self.max_gap_s = max_gap_s
        self.gap_s = down_s           # how long down before the next restart; grows while it fails
        self.gateway, self.reach, self.restart = gateway, reach, restart
        self.clock, self.log = clock, log
        self.describe, self.wall, self.ping = describe, wall, ping
        self.debug_until = None       # wall-clock time debug mode ends
        self.debug_file = os.path.expanduser(debug_file) if debug_file else None
        self._load_debug()            # still on after a restart: that's what it's there to catch
        self.down_since = None
        self.quiet_until = 0.0
        self.startup_s = startup_s
        self.started = clock()        # just booted: Wi-Fi may still be joining, that's not a drop
        self.restarts = []            # times of restarts (clock), for the hourly limit
        self.last_restart = None      # wall-clock text of the last one
        self.error = None
        self._running = False

    def step(self):
        """One check. Returns "ok", "down", "restarted" or "waiting"."""
        now = self.clock()
        if now < self.quiet_until:
            return "waiting"                         # still rejoining after a restart
        gw = self.gateway()
        up = self.reach(gw)
        if self.debugging():
            self.log(f"debug: {'ok' if up else 'NO ROUTER'} · {self._describe(gw, up)}")
        if up:
            if self.down_since is not None:
                self.log(f"Wi-Fi is back after {now - self.down_since:.0f} s ({self._describe(gw, up)}).")
            self.down_since = None
            self.gap_s = self.down_s
            return "ok"
        if self.down_since is None and now - self.started < self.startup_s:
            return "starting"                        # still joining after a boot: not a drop
        if self.down_since is None:
            self.down_since = now
            self.log(f"Lost the router ({self._describe(gw, up)}).")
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

    def _describe(self, gw, up):
        try:
            return self.describe(gw, self.ping(gw) if up else None)
        except Exception as e:  # noqa: BLE001
            return f"no reading: {e}"

    def debugging(self):
        if self.debug_until is None:
            return False
        if self.wall() >= self.debug_until:
            self.debug_until = None
            self._save_debug()
            self.log("Debug mode off (time's up).")
            return False
        return True

    def set_debug(self, on, hours=3.0):
        """Debug mode: a line every check (every 15 s) for `hours`, then off by itself."""
        hours = max(0.1, min(float(hours or 3.0), 24.0))
        self.debug_until = self.wall() + hours * 3600 if on else None
        self._save_debug()
        self.log(f"Debug mode {'on for ' + format(hours, 'g') + ' h' if on else 'off'}: "
                 + ("logging Wi-Fi, power and temperature every check." if on else "back to normal."))
        return self.debug_status()

    def _load_debug(self):
        if not self.debug_file:
            return
        try:
            with open(self.debug_file) as f:
                until = float(json.load(f).get("until") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            return
        if until > self.wall():
            self.debug_until = until
            self.log(f"Debug mode still on after a restart ({round((until - self.wall()) / 60)} min left).")

    def _save_debug(self):
        if not self.debug_file:
            return
        try:
            with open(self.debug_file, "w") as f:
                json.dump({"until": self.debug_until}, f)
        except OSError:
            pass

    def debug_status(self):
        left = None if self.debug_until is None else max(0, round((self.debug_until - self.wall()) / 60))
        return {"on": self.debug_until is not None, "minutes_left": left}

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
                "last_restart": self.last_restart, "error": self.error,
                "debug": self.debug_status()}

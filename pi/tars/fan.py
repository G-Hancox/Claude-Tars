"""The Pi's cooling fan: speed follows the Pi's temperature.

Wiring (docs/wiring.html, "Every Pi pin"): fan + to pin 4 (5 V), − to pin 34, the PWM wire
(blue) to pin 33, GPIO 13.

GPIO 13 is the Pi's hardware PWM, channel 1. It needs one line in /boot/firmware/config.txt
(install-service.sh adds it), then a reboot:

    dtoverlay=pwm-2chan,pin=18,func=2,pin2=13,func2=4

That sets up both channels: 0 on GPIO 18 for the screens' backlight, 1 on GPIO 13 for the fan.
No extra Python packages: it's all files under /sys/class/pwm.

How fast:
- Under `quiet_c` the fan is off (it switches back off 3 degrees lower, so it doesn't flicker
  on and off right at the line).
- From `quiet_c` to `full_c` it ramps from `min_duty` to 100 %. Small fans stall below about
  30 %, so it never asks for less than `min_duty` while on.
- Asleep: at most half speed, unless he's getting hot (within 5 degrees of `full_c`).
- Starting from off, it gets a one-second kick at full speed so it's sure to spin up.
"""
import os
import threading
import time

TEMP = "/sys/class/thermal/thermal_zone0/temp"
OVERLAY = "dtoverlay=pwm-2chan,pin=18,func=2,pin2=13,func2=4"


def pi_temp_c(path=TEMP):
    try:
        with open(path) as f:
            return round(int(f.read().strip()) / 1000, 1)
    except (OSError, ValueError):
        return None


class SysfsPWM:
    """One hardware PWM channel through /sys/class/pwm."""

    def __init__(self, chip=0, channel=1, freq_hz=25000, base="/sys/class/pwm", settle=0.2):
        self.dir = os.path.join(base, f"pwmchip{chip}")
        if not os.path.isdir(self.dir):
            raise RuntimeError("fan speed control isn't set up: add " + OVERLAY +
                               " to /boot/firmware/config.txt and reboot (install-service.sh does it)")
        self.ch = os.path.join(self.dir, f"pwm{channel}")
        if not os.path.isdir(self.ch):
            self._write(os.path.join(self.dir, "export"), channel)
        self.period = int(1e9 / freq_hz)
        # A freshly exported channel's files belong to root for a moment, until the Pi's own
        # udev rule hands them to the gpio group. Keep trying for a couple of seconds.
        last = None
        for _ in range(40):
            try:
                self._write(os.path.join(self.ch, "duty_cycle"), 0)   # duty must stay <= period
                self._write(os.path.join(self.ch, "period"), self.period)
                self._write(os.path.join(self.ch, "enable"), 1)
                return
            except (FileNotFoundError, PermissionError) as e:
                last = e
                time.sleep(settle / 4)
        raise RuntimeError(f"couldn't take over the fan's PWM pin ({last!r}); is the pi user in "
                           "the gpio group? (groups pi)")

    @staticmethod
    def _write(path, value):
        with open(path, "w") as f:
            f.write(str(value))

    def set(self, percent):
        percent = max(0, min(100, percent))
        self._write(os.path.join(self.ch, "duty_cycle"), int(self.period * percent / 100))


class Fan:
    def __init__(self, pwm, temp=pi_temp_c, asleep=lambda: False, quiet_c=45.0, full_c=70.0,
                 min_duty=30, every_s=5.0, clock=time.monotonic, sleep=time.sleep):
        self.pwm, self.temp, self.asleep = pwm, temp, asleep
        self.quiet_c, self.full_c, self.min_duty = quiet_c, full_c, min_duty
        self.every_s, self.clock, self.sleep = every_s, clock, sleep
        self.duty = 0
        self.temp_c = None
        self.error = None
        self._running = False

    def wanted(self, t, asleep=False):
        """The speed (0-100) for temperature t."""
        if t is None:
            return 100                               # can't tell: play safe
        on = self.duty > 0
        if t < (self.quiet_c - 3 if on else self.quiet_c):
            return 0
        span = max(1.0, self.full_c - self.quiet_c)
        d = self.min_duty + (100 - self.min_duty) * (t - self.quiet_c) / span
        d = max(self.min_duty, min(100, round(d)))
        if asleep and t < self.full_c - 5:
            d = min(d, 50)
        return d

    def step(self):
        self.temp_c = self.temp()
        d = self.wanted(self.temp_c, bool(self.asleep()))
        if d and not self.duty:
            self.pwm.set(100)                        # kick it so it's sure to spin up
            self.sleep(1.0)
        if d != self.duty:
            self.pwm.set(d)
        self.duty = d
        return d

    def start(self):
        self._running = True

        def loop():
            while self._running:
                try:
                    self.step()
                    self.error = None
                except Exception as e:  # noqa: BLE001 - keep trying; report it in status
                    self.error = repr(e)
                time.sleep(self.every_s)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._running = False

    def status(self):
        return {"temp_c": self.temp_c, "speed_pct": self.duty, "error": self.error}

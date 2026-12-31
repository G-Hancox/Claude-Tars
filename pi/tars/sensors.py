"""TARS's sensors: two laser distance sensors and a tilt sensor, and the safety rules they drive.

- **Floor ahead** (a VL53L0X angled down at the floor just in front): if the floor drops away,
  that's an edge. Forward moves won't start, and stop if one's under way.
- **Ahead** (a VL53L0X facing forward): something closer than `obstacle_mm` blocks forward moves.
- **Tilt** (an MPU-6050): leaning more than `fall_deg` from upright means he's tipped over.
  Everything stops, the servos go limp, and he says so (once).

Both distance sensors sit at the same address out of the box, so the floor sensor's XSHUT pin
goes to a GPIO (`vl53_xshut_gpio`, 17 by default): at start it's held off while the ahead
sensor moves to address 0x30, then let go.

Calibrate once, standing on a flat floor:  python3 -m tars.calibrate sensors
That records the normal floor distance and which way is "up" for the tilt sensor.
"""
import json
import math
import os
import statistics
import threading
import time

from .motion import Watch

FORWARD_MOVES = {"step_forward", "step_forward_lift", "step_forward_old", "walk_forward"}
CALIBRATION = os.path.expanduser("~/.claude_tars_sensors.json")
USE_FILE = os.path.expanduser("~/.claude_tars_sensor_use.json")   # which sensors to trust
PARTS = ("tilt", "floor", "ahead")
OUT_OF_RANGE = 2000            # mm; VL53L0X reads ~8190 when it sees nothing


# ---- hardware -----------------------------------------------------------------------------------

def i2c_addresses(bus=1):
    """Which addresses answer on the I2C bus (like i2cdetect)."""
    from smbus2 import SMBus
    found = []
    with SMBus(bus) as b:
        for addr in range(0x08, 0x78):
            try:
                b.read_byte(addr)
                found.append(addr)
            except OSError:
                pass
    return found


def describe_missing(ahead, floor, xshut_gpio, found):
    """In words, which distance sensor isn't answering and what to check. "" if both are."""
    seen = ", ".join(f"0x{a:02x}" for a in found) or "nothing"
    if ahead and floor:
        return ""
    if not ahead and not floor:
        return (f"neither distance sensor is answering (on the I2C bus: {seen}). Check their "
                "VIN to 3.3 V, GND, SDA to pin 3 and SCL to pin 5")
    if not ahead:
        return (f"the front distance sensor isn't answering (on the I2C bus: {seen}). Check its "
                "VIN, GND, SDA and SCL wires; leave its XSHUT pin unconnected")
    return (f"the floor distance sensor isn't answering (on the I2C bus: {seen}). Check its "
            f"VIN, GND, SDA and SCL wires, and its XSHUT wire to GPIO{xshut_gpio} (pin 11)")


class MPU6050:
    """Which way gravity pulls (all that tilt needs), and the gyro: how fast he's rotating (tars.motion)."""
    ADDR, PWR_MGMT_1, ACCEL_XOUT_H = 0x68, 0x6B, 0x3B
    CONFIG, GYRO_CONFIG = 0x1A, 0x1B

    def __init__(self, bus=1, address=ADDR):
        from smbus2 import SMBus  # only needed on the Pi
        self._bus = SMBus(bus)
        self._addr = address
        self._bus.write_byte_data(self._addr, self.PWR_MGMT_1, 0)   # wake up
        self._bus.write_byte_data(self._addr, self.CONFIG, 3)       # smooth out servo buzz (above ~44 Hz)
        self._bus.write_byte_data(self._addr, self.GYRO_CONFIG, 0x10)   # up to 1000 degrees a second

    def _read(self, count):
        raw = self._bus.read_i2c_block_data(self._addr, self.ACCEL_XOUT_H, count * 2)
        vals = [(raw[i] << 8) | raw[i + 1] for i in range(0, count * 2, 2)]
        return [v - 65536 if v > 32767 else v for v in vals]

    def gravity(self):
        return tuple(v / 16384.0 for v in self._read(3))            # in g, at the ±2 g default

    def motion(self):
        """(gravity in g, turning in degrees a second), read together. Between them is the temperature."""
        v = self._read(7)
        return tuple(x / 16384.0 for x in v[:3]), tuple(x / 32.8 for x in v[4:])


class RangeSensors:
    """The two VL53L0X distance sensors (pip install adafruit-circuitpython-vl53l0x)."""

    def __init__(self, xshut_gpio=17, bus=1):
        import board
        import busio
        import digitalio
        import adafruit_vl53l0x
        i2c = busio.I2C(board.SCL, board.SDA)
        self._xshut = digitalio.DigitalInOut(getattr(board, f"D{xshut_gpio}"))
        self._xshut.switch_to_output(value=False)        # floor sensor off for a moment
        time.sleep(0.05)
        self.ahead = self.floor = None
        # The front one answers at 0x29, or still at 0x30 if it was moved there earlier and
        # hasn't lost power since (a restart of the code doesn't power it off).
        for addr in (0x30, 0x29):
            if addr in i2c_addresses(bus):
                self.ahead = adafruit_vl53l0x.VL53L0X(i2c, address=addr)
                if addr == 0x29:
                    self.ahead.set_address(0x30)
                break
        self._xshut.value = True                         # floor sensor back on, at 0x29
        time.sleep(0.05)
        if 0x29 in i2c_addresses(bus):
            self.floor = adafruit_vl53l0x.VL53L0X(i2c)
        for s in (self.ahead, self.floor):
            if s:
                s.measurement_timing_budget = 33000      # ~30 readings a second
        self.missing = describe_missing(self.ahead, self.floor, xshut_gpio, i2c_addresses(bus))
        if not self.ahead and not self.floor:
            raise RuntimeError(self.missing)

    def read(self):
        return self._mm(self.floor, "floor"), self._mm(self.ahead, "ahead")

    def _mm(self, sensor, name):
        """mm, or None. What the sensor really said goes in self.raw, for the self-check."""
        if not hasattr(self, "raw"):
            self.raw = {}
        if sensor is None:
            self.raw[name] = "not answering"
            return None
        try:
            v = sensor.range
        except Exception as e:  # noqa: BLE001 - OSError, timeout, anything from the driver
            self.raw[name] = f"read failed: {e!r}"
            return None
        self.raw[name] = v
        return None if v <= 0 or v >= OUT_OF_RANGE else v


class MockSensors:
    """Pretend sensors for mock mode and tests: set floor_mm, ahead_mm and up directly."""

    def __init__(self):
        self.floor_mm, self.ahead_mm, self.up = 90, None, (0.0, 0.0, 1.0)

    def read(self):
        return self.floor_mm, self.ahead_mm

    def gravity(self):
        return self.up


# ---- the safety rules -----------------------------------------------------------------------------

def angle_between(a, b):
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    dot = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, dot))))


class Sensors:
    def __init__(self, ranges=None, tilt=None, legs=None, speaker=None, edge_drop_mm=60,
                 obstacle_mm=120, fall_deg=35, calibration=CALIBRATION, clock=time.monotonic,
                 use_file=USE_FILE):
        self.ranges = ranges            # .read() -> (floor_mm, ahead_mm), None = nothing seen
        self.tilt = tilt                # .gravity() -> (x, y, z)
        self.legs = legs
        self.speaker = speaker
        self.edge_drop_mm = edge_drop_mm
        self.obstacle_mm = obstacle_mm
        self.fall_deg = fall_deg
        self.calibration_file = calibration
        self.clock = clock
        self.floor_ref, self.up_ref = None, (0.0, 0.0, 1.0)
        self.use_file = use_file
        self.use = {k: True for k in PARTS}   # Endurance's checkboxes: a bad one is ignored
        self.up_saved = False
        self._blank = {"floor": 0, "ahead": 0}   # readings in a row that saw nothing at all
        self._load()
        self.floor_mm = self.ahead_mm = self.tilt_deg = None
        self.fallen = False
        self._lean_since = None
        self._leans, self._lean_at = 0, None     # tilt readings so far, and when the last one was
        if legs is not None:
            legs.lean = self.lean       # so he can keep his balance in a turn
            legs.watch = self.watch     # and feel how it went
        self.stopped_for = None         # the last reason a move was stopped
        self.error = None
        self._running = False
        self._lock = threading.Lock()   # one reader of the sensors at a time (watch loop vs calibrate)

    # -- calibration -------------------------------------------------------------------------------
    def _load(self):
        try:
            with open(self.calibration_file, encoding="utf-8") as f:
                cal = json.load(f)
            self.floor_ref = cal.get("floor_mm")
            self.up_ref = tuple(cal.get("up", self.up_ref))
            self.up_saved = "up" in cal
        except (OSError, ValueError):
            pass
        try:
            with open(self.use_file, encoding="utf-8") as f:
                saved = json.load(f)
            self.use.update({k: bool(saved[k]) for k in PARTS if k in saved})
        except (OSError, ValueError, TypeError):
            pass

    def set_use(self, **parts):
        """Switch sensors on or off (tilt, floor, ahead). Off = ignored: no stops, no readings."""
        for k, v in parts.items():
            if k not in PARTS:
                raise ValueError(f"unknown sensor {k!r}: use {', '.join(PARTS)}")
            self.use[k] = bool(v)
        if not self.use["tilt"]:
            self.fallen, self._lean_since, self.tilt_deg = False, None, None
        if not self.use["floor"]:
            self.floor_mm = None
        if not self.use["ahead"]:
            self.ahead_mm = None
        with open(self.use_file, "w", encoding="utf-8") as f:
            json.dump(self.use, f, indent=2)
        return dict(self.use)

    def parts(self):
        """Each sensor on its own: {"tilt"|"floor"|"ahead": {"state", "detail"}}, so a bad one
        is named and the good ones aren't blamed. state: ok, problem or off."""
        r = self.ranges
        raw = getattr(r, "raw", {}) or {}
        out = {}
        if not self.use["tilt"]:
            out["tilt"] = ("off", "switched off in Endurance (ignored)")
        elif not self.tilt:
            out["tilt"] = ("problem", "not answering (MPU-6050 at 0x68): check its VCC, GND, SDA and SCL")
        elif not self.up_saved:
            out["tilt"] = ("problem", "working, not calibrated yet (Recalibrate, standing upright)")
        else:
            out["tilt"] = ("ok", f"working and calibrated ({self.tilt_deg}° from upright)"
                           if self.tilt_deg is not None else "working and calibrated")
        for k, label in (("floor", "floor"), ("ahead", "front")):
            board = getattr(r, k, r) if r else None   # a mock has no boards: it is both
            if not self.use[k]:
                out[k] = ("off", "switched off in Endurance (ignored)")
            elif not r or board is None:
                tip = (" and its XSHUT wire to GPIO17 (pin 11)" if k == "floor" else
                       "; leave its XSHUT pin unconnected")
                out[k] = ("problem", f"not answering: check its VIN, GND, SDA and SCL{tip}")
            elif isinstance(raw.get(k), str):
                out[k] = ("problem", raw[k])
            elif self._blank[k] >= 20 and k == "floor":
                out[k] = ("problem", "answers but sees nothing (no light coming back): peel off any film, "
                                     "aim it down at the floor, or the board's laser is dead")
            elif k == "floor" and self.floor_ref is None:
                out[k] = ("problem", f"working ({self.floor_mm} mm), not calibrated yet (Recalibrate on a flat floor)")
            elif k == "floor":
                out[k] = ("ok", f"working and calibrated ({self.floor_mm} mm, normal {self.floor_ref} mm)")
            else:
                out[k] = ("ok", f"working ({self.ahead_mm} mm in front)" if self.ahead_mm is not None
                          else "working (nothing in front)")
        return {k: {"state": a, "detail": b} for k, (a, b) in out.items()}

    def missing(self):
        """Which switched-on sensor isn't there, in words ("" if none)."""
        if self.use["tilt"] and not self.tilt:
            tilt = "the tilt sensor isn't answering"
        else:
            tilt = ""
        r = self.ranges
        dist = ""
        if self.use["floor"] or self.use["ahead"]:
            if not r:
                dist = "the distance sensors aren't answering"
            elif ((self.use["ahead"] and getattr(r, "ahead", True) is None) or
                  (self.use["floor"] and getattr(r, "floor", True) is None)):
                dist = getattr(r, "missing", "")
        return "; ".join(x for x in (tilt, dist) if x)

    def calibrate(self, samples=20):
        """Standing upright on a flat floor: remember the floor distance and which way is up.

        Safe to call while he's running (the tray's "Recalibrate sensors"): it takes effect at
        once, no restart needed."""
        with self._lock:
            cal = self._calibrate(samples)
        self.fallen, self._lean_since, self.stopped_for = False, None, None
        return cal

    def _calibrate(self, samples):
        floors, ups = [], []
        for _ in range(samples):
            if self.ranges and self.use["floor"]:
                f, _ = self.ranges.read()
                if f is not None:
                    floors.append(f)
            if self.tilt and self.use["tilt"]:
                ups.append(self.tilt.gravity())
            time.sleep(0.03)
        cal = {}
        try:                                   # keep what's saved for a part that's switched off
            with open(self.calibration_file, encoding="utf-8") as f:
                cal = {k: v for k, v in json.load(f).items() if k in ("floor_mm", "up")}
        except (OSError, ValueError):
            pass
        if self.ranges and self.use["floor"] and not floors:          # keep the tilt part; say why the floor part failed
            cal["floor_problem"] = (getattr(self.ranges, "missing", "") or
                                    "the floor sensor didn't see the floor; check its angle and wiring")
        if floors:
            self.floor_ref = cal["floor_mm"] = round(statistics.median(floors))
        if ups:
            self.up_ref = cal["up"] = tuple(round(sum(v[i] for v in ups) / len(ups), 4) for i in range(3))
            self.up_saved = True
        with open(self.calibration_file, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in cal.items() if k != "floor_problem"}, f, indent=2)
        return cal

    # -- reading and judging -----------------------------------------------------------------------
    def update(self):
        if self.ranges and (self.use["floor"] or self.use["ahead"]):
            f, a = self.ranges.read()
            self.floor_mm = f if self.use["floor"] else None
            self.ahead_mm = a if self.use["ahead"] else None
            raw = getattr(self.ranges, "raw", {}) or {}
            for k in self._blank:
                r = raw.get(k)
                self._blank[k] = self._blank[k] + 1 if isinstance(r, int) and r >= OUT_OF_RANGE else 0
        if self.tilt and self.use["tilt"]:
            self.tilt_deg = round(angle_between(self.tilt.gravity(), self.up_ref), 1)
            now = self.clock()
            self._leans, self._lean_at = self._leans + 1, now
            if self.tilt_deg > self.fall_deg:
                if self._lean_since is None:
                    self._lean_since = now
                if not self.fallen and now - self._lean_since >= 0.5:
                    self._fell()
            else:
                self._lean_since = None
                if self.fallen and self.tilt_deg < self.fall_deg / 2:
                    self.fallen = False            # someone stood him back up
        reason = self.blocked_forward()
        if reason and self.legs and self.legs.busy() and self.legs.status().get("move") in FORWARD_MOVES:
            self.stopped_for = reason
            self.legs.stop()

    def lean(self):
        """(which reading this is, degrees from upright), or None without a fresh, calibrated one."""
        if not (self.tilt and self.use["tilt"] and self.up_saved) or self.tilt_deg is None \
                or self._lean_at is None or self.clock() - self._lean_at > 0.5:
            return None
        return self._leans, self.tilt_deg

    def watch(self):
        """Start feeling a turn with the gyro (tars.motion), or None without a calibrated one."""
        read = getattr(self.tilt, "motion", None)
        return Watch(read, self.up_ref) if read and self.use["tilt"] and self.up_saved else None

    def edge(self):
        if not self.ranges or not self.use["floor"] or self.floor_ref is None:
            return False
        return self.floor_mm is None or self.floor_mm > self.floor_ref + self.edge_drop_mm

    def blocked_forward(self):
        if self.fallen:
            return "I've tipped over"
        if self.edge():
            return "there's an edge ahead"
        if self.ranges and self.use["ahead"] and self.ahead_mm is not None and self.ahead_mm < self.obstacle_mm:
            return f"something's in the way ({self.ahead_mm} mm ahead)"
        return None

    def blocked(self, move):
        """Why this move mustn't start now, or None."""
        if self.fallen:
            return "I've tipped over; stand me up first"
        if move in FORWARD_MOVES:
            return self.blocked_forward()
        return None

    def _fell(self):
        self.fallen = True
        self.stopped_for = "tipped over"
        if self.legs:
            try:
                self.legs.stop()
            finally:
                self.legs.release()
        if self.speaker:
            try:
                self.speaker.say("I've tipped over. A hand, please.")
            except Exception:  # noqa: BLE001
                pass

    def status(self):
        return {"floor_mm": self.floor_mm, "ahead_mm": self.ahead_mm, "tilt_deg": self.tilt_deg,
                "edge": self.edge(), "fallen": self.fallen,
                "calibrated": self.floor_ref is not None if self.use["floor"] else True,
                "missing": self.missing(), "use": dict(self.use), "parts": self.parts(),
                "raw": getattr(self.ranges, "raw", None),
                "stopped_for": self.stopped_for, "error": self.error}

    # -- running ---------------------------------------------------------------------------------
    def start(self, hz=10):
        self._running = True

        def loop():
            while self._running:
                try:
                    with self._lock:
                        self.update()
                    self.error = None
                except Exception as e:  # noqa: BLE001 - keep watching after a bad read
                    self.error = repr(e)
                time.sleep(1.0 / hz)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._running = False

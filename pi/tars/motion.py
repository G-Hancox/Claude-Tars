"""How a turn felt, from the tilt sensor's gyro: how far he really turned, how far he tipped, in which part,
and how fast he was going over.

The ordinary tilt reading (ten a second, from gravity alone) is thrown off by his own swinging and too slow
to see a tip start. So while he turns, gravity and gyro are both read about fifty times a second (`Watch`),
and `summarize` puts them together afterwards. It works whichever way round the sensor is glued in: all it
needs is which way is up, which calibration saved.
"""
import math
import statistics
import threading
import time

HZ = 50
TIPPING_DEG = 12.0       # leaning past this counts as starting to go over
STILL_DPS = 6.0          # standing still, the gyro's readings stay within this of each other


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _unit(a):
    n = math.sqrt(_dot(a, a))
    return tuple(x / n for x in a) if n > 1e-6 else None


def _angle(a, b):
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(a, b)))))


def summarize(samples, ends, up):
    """samples: [(seconds, gravity (x, y, z) in g, turning (x, y, z) in degrees a second)]; ends: when each
    part of the turn finished; up: gravity when he stands upright. None if there's too little to go on.

    {"turned": degrees (left is +), "peak": most he leaned, "part": which part that was in,
     "peaks": [per part], "tip_speed": how fast he was tipping at worst, "tipping_from": the part where he
     first went past TIPPING_DEG, or None}"""
    up = _unit(up)
    if len(samples) < 10 or not ends or up is None:
        return None
    # A gyro at rest doesn't read quite 0. Part 0 is him standing there, so what it says then is the error.
    still = [s[2] for s in samples if s[0] <= ends[0]]
    bias = (0.0, 0.0, 0.0)
    if len(still) >= 4 and all(max(v[i] for v in still) - min(v[i] for v in still) <= STILL_DPS for i in range(3)):
        bias = tuple(statistics.median(v[i] for v in still) for i in range(3))
    now, turned, last = _unit(samples[0][1]) or up, 0.0, samples[0][0]
    peaks, tip, first = [0.0] * len(ends), 0.0, None
    for t, g, w in samples:
        dt, last = min(0.2, max(0.0, t - last)), t
        w = tuple(math.radians(a - b) for a, b in zip(w, bias))
        turned += _dot(w, up) * dt
        c = _cross(w, now)                                # up, as seen from a body that's rotating
        now = _unit(tuple(a - b * dt for a, b in zip(now, c))) or now
        size, seen = math.sqrt(_dot(g, g)), _unit(g)
        if seen and 0.85 < size < 1.15:                   # only gravity in it: let it correct the drift
            now = _unit(tuple(0.96 * a + 0.04 * b for a, b in zip(now, seen))) or now
        lean = _angle(now, up)
        part = next((i for i, e in enumerate(ends) if t <= e), len(ends) - 1)
        peaks[part] = max(peaks[part], lean)
        if lean > TIPPING_DEG and first is None:
            first = part
        across = tuple(a - _dot(w, up) * b for a, b in zip(w, up))
        tip = max(tip, math.degrees(math.sqrt(_dot(across, across))))
    peak = max(peaks)
    return {"turned": round(math.degrees(turned), 1), "peak": round(peak, 1), "part": peaks.index(peak),
            "peaks": [round(p, 1) for p in peaks], "tip_speed": round(tip), "tipping_from": first}


class Watch:
    """Reads the sensor in the background for one turn. A failed reading is skipped: feeling how a turn
    went is never worth stopping it over."""

    def __init__(self, read, up, clock=time.monotonic, hz=HZ):
        self.read, self.up, self.clock, self.hz = read, up, clock, hz
        self.samples, self.ends = [], []
        self._on = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while self._on and len(self.samples) < 60 * self.hz:
            try:
                g, w = self.read()
                self.samples.append((self.clock(), g, w))
            except Exception:  # noqa: BLE001
                pass
            time.sleep(1.0 / self.hz)

    def part_done(self):
        self.ends.append(self.clock())

    def finish(self):
        self._on = False
        self._thread.join(1)
        ends = self.ends or [self.clock()]
        return summarize(list(self.samples), ends, self.up)

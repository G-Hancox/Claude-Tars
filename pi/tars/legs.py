"""TARS legs: four servos moved together through keyframes, one move at a time.

  channel 0  left leg height      channel 2  left leg swing (forward / back)
  channel 1  right leg height     channel 3  right leg swing

Moves are finite: each one ends standing, then (by default) the servos go limp.
There is no "keep driving" signal to lose, so a dropped Wi-Fi link can't leave TARS
walking. stop() finishes by easing back to standing; release() goes limp at once.
"""
import json
import math
import os
import threading
import time

from .moves import ALIASES, MOVES, STANCE, HOLD_S, TRAVEL

JOINTS = ("left_height", "right_height", "left_leg", "right_leg")
FRAME_HZ = 100
STOP_SPEED = 0.5
# Turns in quick succession rock him until he goes over (G, Dec 28: both falls were on right
# turns), so he stands still this long after a turn before he turns or walks again.
TURN_SETTLE_S = 1.5
# Balance in a turn (G, Dec 29: servo play and print tolerance, so the same numbers don't always land the
# same). After each part of a turn he waits until he's stopped rocking, then looks at how far he leans.
STEADY_DEG = 1.0            # two readings in a row this close: he's still
STEADY_WAIT_S = 1.5         # the longest he waits for that, per part
LEAN_DEG = 12.0             # leaning more than this partway through isn't right (35 is a fall)
# Never slow a part of a turn down: he needs the swing quick to stay balanced. At half speed (Dec 31) he
# leaned 19-26 degrees in it on 4 turns of 5, against 1-7 at G's speeds, and both right turns went over.


class Busy(Exception):
    pass


def value_to_us(value):
    """TARS-AI servo units (0-600) to a pulse width in microseconds (500-2500)."""
    return 500 + value / 600 * 2000


def with_speeds(steps, speeds):
    """G's own speed for each keyframe that moves (pauses kept), when he's set them."""
    if not speeds or len(speeds) != sum(1 for st in steps if st[0] != "pause"):
        return steps
    it = iter(speeds)
    return [st if st[0] == "pause" else (*st[:4], next(it)) for st in steps]


def with_poses(steps, poses, hold=False):
    """G's own position for each keyframe that moves (Endurance → Step timing → positions),
    when he's set them: [left height, right height, left swing, right swing] each 1-100. The move
    still ends standing: if his last one isn't, a last step back to standing is added."""
    moving = [st for st in steps if st[0] != "pause"]
    if not poses or len(poses) != len(moving):
        return steps
    it = iter(poses)
    out = [st if st[0] == "pause" else (*[float(x) for x in next(it)], st[4]) for st in steps]
    if tuple(out[-1][:4]) != STANCE and not hold:
        out.append((*STANCE, moving[-1][4]))
    return out


STEP = "step_forward_lift"          # what "step_forward" really is (moves.ALIASES)
BEFORE_S, AFTER_S = 0.3, 1.0        # practicing a step: stand still first, and feel the rocking after it lands
TRY_POSE, TRY_SPEED = 15.0, 0.6     # a turn he's trying out stays this close to the numbers that are saved


def check_try(name, trial, steps):
    """Numbers to use for just this one move (practice, tars_practice on the PC): {"speeds": [...],
    "poses": [[4]...]}, one per part. A step only takes speeds: its positions stay as they are. Nothing is
    saved, and they can't be far from the saved ones."""
    moving = [st for st in steps if st[0] != "pause"]
    if name not in ("turn_left", "turn_right", STEP) or not isinstance(trial, dict):
        raise ValueError("only turn_left, turn_right and step_forward can be tried out")
    speeds, poses = trial.get("speeds"), trial.get("poses")
    if name == STEP:
        if poses is not None:
            raise ValueError("a step's positions can't be tried out, only its speeds")
        poses = [list(st[:4]) for st in moving]
    if not (isinstance(speeds, list) and isinstance(poses, list) and len(speeds) == len(poses) == len(moving)):
        raise ValueError(f"trying out {name} needs {len(moving)} speeds and {len(moving)} positions")
    for sp, pose, st in zip(speeds, poses, moving):
        nums = [sp, *(pose if isinstance(pose, list) else [])]
        if len(nums) != 5 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in nums):
            raise ValueError("each part needs a speed and four numbers")
        if not 0.05 <= sp <= 2 or abs(sp - st[4]) > TRY_SPEED + 1e-6 or not all(
                1 <= x <= 100 and abs(x - was) <= TRY_POSE + 1e-6 for x, was in zip(pose, st[:4])):
            raise ValueError(f"that's too far from the numbers saved for {name}")
    if name == STEP:
        return with_speeds(steps, speeds)
    return with_poses(with_speeds(steps, speeds), poses)


FORWARD = ("step_forward", "step_forward_lift", "step_forward_old", "walk_forward")


def reach(steps, scale):
    """A forward move with its forward leg swings scaled: every leg position in front of
    standing (below 50) goes scale times as far from 50, kept within 1 (the calibrated forward
    end). Heights and back swings are left alone."""
    if not scale or abs(scale - 1.0) < 1e-6:
        return steps
    out = []
    for st in steps:
        if st[0] == "pause":
            out.append(st)
            continue
        lh, rh, ll, rl, speed = st
        f = lambda p: p if p is None or p >= 50 else max(1.0, 50 - (50 - p) * scale)  # noqa: E731
        out.append((lh, rh, f(ll), f(rl), speed))
    return out


WALKING = ("step_forward", "step_forward_lift", "step_forward_old", "step_backward", "walk_forward")


def rock(steps, scale):
    """A walking move with its height changes scaled: every height goes scale times as far
    from standing (50), both the push down and the pull up, kept within 1-100 (the calibrated
    ends). That push is what tips him forward (or back) onto the swinging legs."""
    if not scale or abs(scale - 1.0) < 1e-6:
        return steps
    f = lambda p: p if p is None else max(1.0, min(100.0, 50 + (p - 50) * scale))  # noqa: E731
    return [st if st[0] == "pause" else (f(st[0]), f(st[1]), st[2], st[3], st[4]) for st in steps]


class Legs:
    def __init__(self, pwm, cfg, sleep=time.sleep):
        self._pwm = pwm
        self._cfg = cfg
        self._sleep = sleep
        self._channels = {
            "left_height": cfg.left_height_channel, "right_height": cfg.right_height_channel,
            "left_leg": cfg.left_leg_channel, "right_leg": cfg.right_leg_channel,
        }
        self._ranges = {
            "left_height": (cfg.left_up_height, cfg.left_down_height),
            "right_height": (cfg.right_up_height, cfg.right_down_height),
            "left_leg": (cfg.forward_left_leg, cfg.back_left_leg),
            "right_leg": (cfg.forward_right_leg, cfg.back_right_leg),
        }
        self._preset = {
            "left_height": cfg.preset_left_height, "right_height": cfg.preset_right_height,
            "left_leg": cfg.preset_left_leg, "right_leg": cfg.preset_right_leg,
        }
        self._file = os.path.expanduser(cfg.positions_file) if cfg.positions_file else None
        self._io = threading.Lock()       # guards servo writes and the released flag
        self._state = threading.Lock()    # guards which move is running
        self._pos = self._load_positions()
        self._released = True             # servos start limp; nothing moves at startup
        self._abort = threading.Event()
        self._hard = False
        self._thread = None
        self._move = None
        self._error = None
        self._completed = 0
        self._turned_at = None            # when his last turn ended
        self.lean = None                  # set by Sensors: () -> (reading number, degrees), or None
        self.watch = None                 # set by Sensors: () -> a tars.motion.Watch, or None
        self.balance = None               # how his last turn went: {"move", "lean": [per part], "did"}
        self.felt = None                  # how a step he was practicing went (tars.motion), with how long it "took"
        self.stop_requests = 0            # times someone pressed or said Stop (not the sensors)

    # ---- public -------------------------------------------------------------

    def steps_of(self, name):
        """A move's steps with G's own speeds and positions in them."""
        steps = with_speeds(MOVES[name]["steps"], (getattr(self._cfg, "move_speeds", None) or {}).get(name))
        poses = (getattr(self._cfg, "move_poses", None) or {}).get(name)
        if poses:                      # G set each position by hand: use them exactly as set
            return with_poses(steps, poses, hold=bool(MOVES[name].get("holds")))
        if name in FORWARD:
            steps = reach(steps, getattr(self._cfg, "step_reach", 1.0))
        if name in WALKING:
            steps = rock(steps, getattr(self._cfg, "step_height", 1.0))
        return steps

    def start(self, name, times=1, trial=None):
        """Begin a move in the background. trial: other numbers for a turn, this once (check_try).
        Raises KeyError, ValueError or Busy."""
        if name not in MOVES:
            raise KeyError(name)
        times = int(times)
        if not 1 <= times <= self._cfg.max_repeats:
            raise ValueError(f"times must be 1 to {self._cfg.max_repeats}")
        if self._cfg.swap_turns and name.startswith("turn_"):
            name = name.replace("left", "~").replace("right", "left").replace("~", "right")
        asked, name = name, ALIASES.get(name, name)   # "step_forward" is G's tuned step now
        steps = self.steps_of(name)
        if trial is not None:
            steps = check_try(name, trial, steps)
        with self._state:
            if self._thread and self._thread.is_alive():
                raise Busy(f"already doing {self._move}")
            self._abort.clear()
            self._hard = False
            self._error = None
            self._move = name
            self._thread = threading.Thread(target=self._run, args=(name, times, steps, trial is not None and times == 1 and name == STEP), daemon=True)
            self._thread.start()
        return asked

    def go_pose(self, percents, speed=0.5):
        """Go to one position and stay there (Step timing's "Go here"): [left height, right
        height, left swing, right swing], each 1-100, at a keyframe speed (0.05-1)."""
        pose = [max(1.0, min(100.0, float(x))) for x in percents]
        if len(pose) != 4:
            raise ValueError("a position is four numbers: left height, right height, left swing, right swing")
        speed = max(0.05, min(2.0, float(speed)))
        with self._state:
            if self._thread and self._thread.is_alive():
                raise Busy(f"already doing {self._move}")
            self._abort.clear()
            self._hard = False
            self._error = None
            self._move = "go here"

            def run():
                try:
                    self._keyframe(pose, speed)
                except Exception as e:  # noqa: BLE001
                    self._error = repr(e)
                    self.release()
            self._thread = threading.Thread(target=run, daemon=True)
            self._thread.start()
        return pose

    def stop(self):
        """Cut the current move short and ease back to standing."""
        self._abort.set()

    def release(self):
        """Let every leg servo go limp right now. TARS will settle onto its feet."""
        with self._io:
            self._hard = True
            self._abort.set()
            for ch in self._channels.values():
                self._pwm.off(ch)
            self._released = True

    def preset(self):
        """Hold every leg servo at the assembly position (for fitting the servo horns)."""
        with self._state:
            if self._thread and self._thread.is_alive():
                raise Busy(f"already doing {self._move}")
        with self._io:
            for joint, value in self._preset.items():
                self._pwm.set_pulse_us(self._channels[joint], value_to_us(value))
                self._pos[joint] = float(value)
            self._released = False
        self._save_positions()

    def hold(self, joint, value):
        """Hold one joint at a raw servo value (0-600), for calibration. Not during a move."""
        if joint not in self._channels:
            raise KeyError(joint)
        value = int(value)
        if not 0 <= value <= 600:
            raise ValueError("keep it between 0 and 600")
        with self._state:
            if self._thread and self._thread.is_alive():
                raise Busy(f"already doing {self._move}")
        with self._io:
            self._pwm.set_pulse_us(self._channels[joint], value_to_us(value))
            self._pos[joint] = float(value)
            self._released = False
        return value

    def calibration(self):
        """Each joint's ends and assembly position as they stand."""
        return {j: {"ends": list(self._ranges[j]), "preset": self._preset[j],
                    "now": round(self._pos.get(j, self._preset[j])), "channel": self._channels[j]}
                for j in self._channels}

    def set_calibration(self, values):
        """Use new ends/presets straight away (values keyed like tars.json's LEG_KEYS)."""
        for k, v in values.items():
            setattr(self._cfg, k, v)
        c = self._cfg
        self._ranges = {
            "left_height": (c.left_up_height, c.left_down_height),
            "right_height": (c.right_up_height, c.right_down_height),
            "left_leg": (c.forward_left_leg, c.back_left_leg),
            "right_leg": (c.forward_right_leg, c.back_right_leg),
        }
        self._preset = {"left_height": c.preset_left_height, "right_height": c.preset_right_height,
                        "left_leg": c.preset_left_leg, "right_leg": c.preset_right_leg}

    def wait(self, timeout=None):
        t = self._thread
        if t:
            t.join(timeout)
        return not (t and t.is_alive())

    def busy(self):
        t = self._thread
        return bool(t and t.is_alive())

    def status(self):
        return {
            "moving": self.busy(),
            "move": self._move if self.busy() else None,
            "looking": bool(getattr(self, "_looking", False)),   # holding still for a picture
            "released": self._released,
            "error": self._error,
            "completed": self._completed,
            "stop_requests": self.stop_requests,   # so exploring on the PC ends on any Stop button
            "balance": self.balance,
            "felt": self.felt,
            "positions": {j: round(v) for j, v in self._pos.items()},
        }

    def percent_to_value(self, joint, percent):
        """Move percent to a servo value. 50 (standing) is the joint's neutral position, so every
        move comes back to it; 1 and 100 are its two calibrated ends. A neutral outside the
        ends (or none set) falls back to halfway, as TARS-AI does."""
        lo, hi = self._ranges[joint]
        p = max(1.0, min(100.0, float(percent)))
        mid = float(self._preset.get(joint, (lo + hi) / 2))
        if not min(lo, hi) <= mid <= max(lo, hi):
            mid = (lo + hi) / 2
        if p <= 50:
            return lo + (mid - lo) * (p - 1) / 49
        return mid + (hi - mid) * (p - 50) / 50

    # ---- worker -------------------------------------------------------------

    def _run(self, name, times, steps=None, feel=False):
        steps, watch = steps or self.steps_of(name), None
        look_at = MOVES[name].get("look_at")
        try:
            called_off = False
            for _ in range(times):
                if name in TRAVEL and self._turned_at is not None:
                    self._pause(TURN_SETTLE_S - (time.monotonic() - self._turned_at))
                    if self._abort.is_set():
                        break
                k = -1                               # which keyframe that moves this is
                turning, called_off = name.startswith("turn_"), False
                if turning:
                    self.balance = {"move": name, "lean": [], "did": "steady"}
                    watch = self.watch() if self.watch else None
                if feel:
                    self.felt, watch = None, self.watch() if self.watch else None
                    self._pause(BEFORE_S)
                    if watch:
                        watch.part_done()
                    began = time.monotonic()
                for step in steps:
                    if self._abort.is_set():
                        break
                    if step[0] == "pause":
                        self._pause(step[1])
                        continue
                    k += 1
                    self._keyframe(step[:4], step[4])
                    if feel and watch:
                        watch.part_done()
                    if turning:
                        still, lean = self._steady()
                        if watch:
                            watch.part_done()
                        self.balance["lean"].append(lean)
                        if not still or (lean or 0) > LEAN_DEG:
                            self.balance["did"] = "wobbled"
                        # Leaning before the legs have swung: call it off. Once they have, going back
                        # would twist him over; the next part, down on his base, is the steadiest place.
                        if (lean or 0) > LEAN_DEG and abs(step[2] - 50) < 5 and abs(step[3] - 50) < 5 \
                                and k < len([s for s in steps if s[0] != "pause"]) // 2:
                            self.balance["did"], called_off = "called it off", True
                            break
                    if k == look_at:                 # hold still while the camera looks
                        self._looking = True
                        try:
                            self._pause(HOLD_S / max(0.05, step[4]))
                        finally:
                            self._looking = False
                if feel:
                    took = round(time.monotonic() - began, 2)
                    self._pause(AFTER_S)
                    if watch:
                        watch.part_done()
                        felt, watch = watch.finish(), None
                        if felt:
                            self.felt = {"move": name, "took": took, "after": felt["peaks"][-1], **felt}
                            print(f"{name}: took {took} s; rocked {self.felt['after']} after landing, most {felt['peak']} "
                                  f"in part {felt['part']} {felt['peaks']}", flush=True)
                if name.startswith("turn_"):         # stopped partway counts too: he's still rocking
                    self._turned_at = time.monotonic()
                    felt, watch = (watch.finish() if watch else None), None
                    if felt:
                        self.balance = {**self.balance, **felt}
                    if any(x is not None for x in self.balance["lean"]):
                        print(f"{name}: leaned {self.balance['lean']} degrees part by part; {self.balance['did']}"
                              + (f"; turned {felt['turned']}, most {felt['peak']} in part {felt['part']} {felt['peaks']}, "
                                 f"tipping {felt['tip_speed']} a second" if felt else ""), flush=True)
                if self._abort.is_set() or called_off:
                    break
            if (self._abort.is_set() or called_off) and not self._hard:
                self._keyframe(STANCE, STOP_SPEED, abortable=False)
            if not self._abort.is_set() and not called_off:
                self._completed += 1
        except Exception as e:  # noqa: BLE001 - a dead I2C link etc.: report it, go limp
            if watch:
                watch.finish()
            self._error = repr(e)
            self.release()
            return
        if MOVES[name].get("holds"):       # look_up: stay leaning back until the next move
            return
        if self._cfg.release_after_move and not self._hard:
            self._sleep(0.1)
            self.release()

    def _steady(self):
        """Wait until he's stopped rocking. Returns (he's still, degrees of lean); with no tilt sensor
        to go by, (True, None) straight away, so he turns as he always did."""
        got = self.lean() if self.lean else None
        waited = 0.0
        while got is not None and waited < STEADY_WAIT_S and not self._abort.is_set():
            self._sleep(0.05)
            waited += 0.05
            now = self.lean()
            if now is None:
                break
            if now[0] != got[0]:                  # a new reading, not the same one again
                if abs(now[1] - got[1]) <= STEADY_DEG:
                    return True, now[1]
                got = now
        return (True, None) if got is None else (False, got[1])

    def _pause(self, seconds):
        end = seconds
        while end > 0 and not self._abort.is_set():
            chunk = min(0.05, end)
            self._sleep(chunk)
            end -= chunk

    def _keyframe(self, percents, speed, abortable=True):
        targets = {j: self.percent_to_value(j, p) for j, p in zip(JOINTS, percents) if p is not None}
        with self._io:
            if self._hard:
                return
            if self._released:
                # Gently re-engage where the servos were last told to be, so nothing snaps.
                for joint, value in self._pos.items():
                    self._pwm.set_pulse_us(self._channels[joint], value_to_us(value))
                self._released = False
        if self._pos.keys() != set(JOINTS):
            speed = min(speed, 0.3)  # first ever move: positions unknown, go slowly
        start = {j: self._pos.get(j, self._preset[j]) for j in targets}

        distance = max((abs(targets[j] - start[j]) for j in targets), default=0)
        if distance < 0.5:
            return
        # speed 1 is the built-in fastest; above it (up to 2, G's own Step timing) is that much
        # quicker again, until the servos themselves can't keep up
        base = 0.026 * (1 - speed) + 0.004 if speed <= 1 else 0.004 / speed
        per_unit = self._cfg.move_time_scale * base
        duration = max(0.05, distance * per_unit)
        frames = max(1, math.ceil(duration * FRAME_HZ))
        ease = self._cfg.easing

        for i in range(1, frames + 1):
            if abortable and self._abort.is_set():
                break
            p = i / frames
            e = (1 - ease) * p + ease * p * p * (3 - 2 * p)
            with self._io:
                if self._hard:
                    return
                for joint, target in targets.items():
                    value = start[joint] + (target - start[joint]) * e
                    self._pwm.set_pulse_us(self._channels[joint], value_to_us(value))
                    self._pos[joint] = value
            self._sleep(duration / frames)
        self._save_positions()

    # ---- remembering where the legs are -----------------------------------------

    def _load_positions(self):
        if not self._file:
            return {}
        try:
            with open(self._file) as f:
                data = json.load(f)
            return {j: float(data[j]) for j in JOINTS if j in data and 0 <= float(data[j]) <= 600}
        except (OSError, ValueError, TypeError):
            return {}

    def _save_positions(self):
        if not self._file:
            return
        try:
            tmp = self._file + ".tmp"
            with open(tmp, "w") as f:
                json.dump({j: round(v, 1) for j, v in self._pos.items()}, f)
            os.replace(tmp, self._file)
        except OSError:
            pass  # not worth stopping a move over

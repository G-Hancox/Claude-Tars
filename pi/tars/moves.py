"""TARS move library (legs only, no arms).

Keyframes adapted from TARS-AI V3 `src/modules/module_movements.py`
(https://github.com/TARS-AI-Community/TARS-AI) by Charles-Olivier Dion (AtomikSpace),
building on Charlie Diaz's original TARS replica. That file is licensed CC-BY-NC 4.0,
so this file is too: free for personal, non-commercial use with attribution.
"Contains contributions by Charles-Olivier Dion (AtomikSpace)."

Each step is either:
  (left_height, right_height, left_leg, right_leg, speed)
      positions are percentages 1-100 of each joint's calibrated range, or None to
      leave that joint where it is. Height 1 = up limit, 100 = down limit.
      Leg 1 = forward limit, 100 = back limit. speed is 0-1, higher is faster.
  ("pause", seconds)

Every move starts and ends in the standing position (all 50).
"""

STANCE = (50, 50, 50, 50)


def _walk_forward():
    cycle = [(40, 70, 50, 50), (40, 70, 35, 50), (50, 50, 35, 50),
             (70, 40, 50, 50), (70, 40, 50, 35), (50, 50, 50, 35)]
    steps = [(50, 50, 50, 50, 0.8)]
    steps += [(*k, 0.5) for k in cycle * 2]
    steps += [(*k, 0.5) for k in cycle[:3]]
    steps += [(70, 40, 35, 50, 0.5), (70, 40, 50, 50, 0.5), (50, 50, 50, 50, 0.8)]
    return steps


def _turn(direction, slow):
    if slow:
        if direction == "right":
            return [(50, 50, 50, 50, 0.9), (40, 70, 50, 50, 0.7), (40, 70, 40, 50, 0.7),
                    (70, 50, 40, 50, 0.7), (70, 50, 50, 50, 0.7), (50, 50, 50, 50, 0.9)]
        return [(50, 50, 50, 50, 0.9), (70, 40, 50, 50, 0.7), (70, 40, 50, 40, 0.7),
                (50, 70, 50, 40, 0.7), (50, 70, 50, 50, 0.7), (50, 50, 50, 50, 0.9)]
    legs = (65, 35) if direction == "right" else (35, 65)
    return [(50, 50, 50, 50, 0.9), (70, 70, 50, 50, 0.9), (70, 70, *legs, 0.9),
            (45, 45, *legs, 0.9), (52, 52, 50, 50, 0.8), (50, 50, 50, 50, 0.8)]


TURN_PHASES = ["Start from standing", "1. Body up", "2. Legs swing opposite ways (the turn)", "3. Body down on its base", "4. Legs back to the middle", "5. Standing"]

MOVES = {
    "step_forward": {
        "about": "One step forward (his walking step: the same as step_forward_lift, G's tuned one).",
        "steps": [(50, 50, 50, 50, 0.9), (42, 42, 40, 40, 0.9), (70, 70, 23, 23, 0.9),
                  (30, 30, 30, 30, 0.8), (70, 70, 35, 35, 0.9), (60, 60, 50, 50, 0.9),
                  (50, 50, 50, 50, 0.9)],
    },
    "step_forward_lift": {
        "about": "One step forward, body first: lift the body, swing it forward between the planted "
                 "legs, push to steady it, then bring the legs forward under it (G's order, as "
                 "gptars' TARS walks). Same leg directions as step_forward.",
        # one label per keyframe that moves (pauses skipped): the Step timing sliders
        "phases": ["Start from standing", "1. Body up", "2a. Start the swing forward",
                   "2b. Finish the swing (catch)", "3. Steady push", "4a. Push the body down flat",
                   "4b. Lift the legs high", "4c. Legs swing forward (in the air)",
                   "4d. Legs down in front"],
        # G's own positions and speeds from walking him on 2026-12-27 (Step timing), as built-ins
        "steps": [(50, 50, 50, 50, 1.0),
                  (100, 100, 50, 50, 1.0),  # 1. body up: legs pushed all the way down
                  (75, 75, 40, 40, 1.0),    # 2a. start the swing forward
                  (30, 30, 30, 30, 1.0),    # 2b. finish the swing: legs come up so he tips onto them
                  (60, 60, 33, 33, 0.6),    # 3. steady push out front (slower)
                  ("pause", 0.3),           #    and hold it, so he's settled
                  (20, 20, 30, 30, 1.0),    # 4a. the legs push the body down flat on its base
                  (10, 10, 30, 30, 1.0),    # 4b. lift the legs high, well off the floor
                  (25, 25, 52, 51, 1.0),    # 4c. swing them forward through the air
                  (50, 50, 50, 50, 1.0)],   # 4d. bring them down in front: standing again
    },
    "step_backward": {
        "about": "One step backward.",
        "phases": ["Start from standing", "1. Legs up, swing back a little", "2. Push down, legs far back",
                   "3. Lift, legs still back", "4. Legs down, coming forward", "5. Push, legs under him",
                   "6. Standing"],
        "steps": [(50, 50, 50, 50, 0.9), (30, 30, 55, 55, 0.8), (68, 68, 82, 82, 0.8),
                  (30, 30, 70, 70, 0.8), (50, 50, 62, 62, 0.9), (65, 65, 50, 50, 0.9),
                  (50, 50, 50, 50, 0.9)],
    },
    "walk_forward": {
        "about": "Shuffle forward a few small steps, one leg at a time. Gentler than step_forward.",
        "steps": _walk_forward(),
    },
    "turn_left": {"about": "Turn left a little.", "steps": _turn("left", False), "phases": TURN_PHASES},
    "turn_right": {"about": "Turn right a little.", "steps": _turn("right", False), "phases": TURN_PHASES},
    "turn_left_slow": {"about": "Turn left gently, one leg at a time.", "steps": _turn("left", True)},
    "turn_right_slow": {"about": "Turn right gently, one leg at a time.", "steps": _turn("right", True)},
    "stand": {
        "about": "Settle into the standing position.",
        "steps": [(90, 90, None, None, 0.8), (90, 90, 50, 50, 0.8), (50, 50, 50, 50, 0.8)],
    },
    "pose": {
        "about": "Strike a pose for 3 seconds.",
        "steps": [(50, 50, 50, 50, 0.6), (30, 30, 40, 40, 0.6), (80, 80, 30, 30, 0.6), ("pause", 3),
                  (80, 80, 30, 30, 0.8), (30, 30, 30, 30, 0.8), (30, 30, 40, 40, 0.6),
                  (50, 50, 50, 50, 0.6)],
    },
    "bow": {
        "about": "Bow, hold it, and come back up.",
        "steps": [(50, 50, 50, 50, 0.4), (15, 15, 50, 50, 0.7), (15, 15, 70, 70, 0.7),
                  (60, 60, 70, 70, 0.7), (95, 95, 65, 65, 0.7), ("pause", 3),
                  (15, 15, 65, 65, 0.7), (50, 50, 50, 50, 0.4)],
    },
    "tilt_left": {
        "about": "Lean to the left for 3 seconds, like tilting your head.",
        "steps": [(50, 50, 50, 50, 0.9), (80, 20, 50, 50, 0.9), ("pause", 3), (50, 50, 50, 50, 0.9)],
    },
    "tilt_right": {
        "about": "Lean to the right for 3 seconds.",
        "steps": [(50, 50, 50, 50, 0.9), (20, 80, 50, 50, 0.9), ("pause", 3), (50, 50, 50, 50, 0.9)],
    },
    "side_side": {
        "about": "Rock side to side a few times.",
        "steps": [(50, 50, 50, 50, 0.8)] + [(10, 90, 50, 50, 0.9), (90, 10, 50, 50, 0.9)] * 3
                 + [(50, 50, 50, 50, 0.9)],
    },
    "laugh": {
        "about": "Bounce up and down, TARS's laugh.",
        "steps": [s for _ in range(5) for s in ((50, 50, 50, 50, 1.0), ("pause", 0.1),
                                                 (1, 1, 50, 50, 1.0), ("pause", 0.1))]
                 + [(50, 50, 50, 50, 1.0), ("pause", 0.2)],
    },
    "excited": {
        "about": "Wiggle excitedly.",
        "steps": [(50, 50, 50, 50, 0.9)] + [(40, 60, 45, 50, 0.95), (60, 40, 50, 45, 0.95)] * 4
                 + [(50, 50, 50, 50, 0.9)],
    },
    "swing_legs": {
        "about": "Lift up and swing both legs back and forth.",
        "steps": [(50, 50, 50, 50, 1.0), ("pause", 0.1), (100, 100, 50, 50, 1.0), ("pause", 0.1)]
                 + [s for _ in range(3) for s in ((None, None, 20, 80, 0.6), ("pause", 0.1),
                                                   (None, None, 80, 20, 0.6), ("pause", 0.1))]
                 + [(None, None, 50, 50, 0.6), ("pause", 0.1), (50, 50, 50, 50, 0.7), ("pause", 0.2)],
    },
}

# Looking up: lean back from standing and hold it, so the camera points up. The only moves that
# don't end standing ("holds"); any other move starts from standing, so it levels him first.
MOVES["look_up"] = {
    "about": "Look up from standing: lift, tilt the body back, hold while the camera looks, "
             "rock back onto the body and set it down. Ends standing.",
    # G's six steps (Dec 28). The hold is a keyframe at the same position as the tilt: it waits
    # HOLD_S / its speed seconds (speed 0.5 = 4 s), and the picture is taken then.
    "look_at": 3,                          # which keyframe that moves is the hold (0 = standing)
    "phases": ["1. Standing", "2. Lift up", "3. Tilt the body out", "4. Hold for the look",
               "5. Rotate back on the body", "6. Body to the ground"],
    "steps": [(50, 50, 50, 50, 0.7), (90, 90, 50, 50, 0.6), (70, 70, 30, 30, 0.4),
              (70, 70, 30, 30, 0.5), (90, 90, 50, 50, 0.4), (50, 50, 50, 50, 0.6)],
}
HOLD_S = 2.0       # a hold keyframe at speed 1 waits this long (speed 0.5: twice that)

# "step_forward" (what he's asked to do by voice, chat and his own minds) runs G's tuned step,
# step_forward_lift, with G's saved positions and speeds. The first step, kept for comparison:
MOVES["step_forward_old"] = {"about": "The first step forward, before the body-first one.",
                             "steps": MOVES["step_forward"]["steps"]}
ALIASES = {"step_forward": "step_forward_lift"}

# Moves that change where the robot is (the rest are on the spot).
TRAVEL = {"step_forward", "step_forward_lift", "step_forward_old", "step_backward", "walk_forward",
          "turn_left", "turn_right", "turn_left_slow", "turn_right_slow"}


def timed(name):
    """The moves whose keyframe speeds G can tune one by one (Endurance → Legs → Step timing)."""
    return [n for n, m in MOVES.items() if m.get("phases")] if name is None else bool(MOVES[name].get("phases"))


def speeds_of(name):
    """The default speed of each keyframe that moves, in order."""
    return [st[4] for st in MOVES[name]["steps"] if st[0] != "pause"]


def check():
    """Sanity-check the table. Raises ValueError on a malformed step."""
    for name, move in MOVES.items():
        steps = move["steps"]
        legs = [s for s in steps if s[0] != "pause"]
        if not legs or (tuple(legs[-1][:4]) != STANCE and not move.get("holds")):
            raise ValueError(f"{name} must end standing")
        for s in steps:
            if s[0] == "pause":
                if len(s) != 2 or not 0 <= s[1] <= 5:
                    raise ValueError(f"{name}: bad pause {s}")
                continue
            if len(s) != 5 or not 0 < s[4] <= 2:
                raise ValueError(f"{name}: bad step {s}")
            for p in s[:4]:
                if p is not None and not 1 <= p <= 100:
                    raise ValueError(f"{name}: position out of range in {s}")


check()

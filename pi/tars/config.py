"""Robot settings. Defaults live here; override any of them in a JSON file (tars.json)."""
import json
from dataclasses import dataclass, field, fields

LEG_KEYS = ("left_up_height", "left_down_height", "right_up_height", "right_down_height",
            "forward_left_leg", "back_left_leg", "forward_right_leg", "back_right_leg",
            "preset_left_height", "preset_right_height", "preset_left_leg", "preset_right_leg")


@dataclass
class Config:
    # true = pretend hardware (test pattern camera, no servos). Set false once it's wired up.
    mock: bool = False

    # PCA9685 servo board
    i2c_bus: int = 1
    i2c_address: int = 0x40
    pwm_freq_hz: float = 50.0

    # Servo channels on the PCA9685 (same numbering as the TARS-AI V3 build guide)
    left_height_channel: int = 0
    right_height_channel: int = 1
    left_leg_channel: int = 2
    right_leg_channel: int = 3

    # Leg limits in TARS-AI servo units: 0-600 maps to a 500-2500 microsecond pulse.
    # Same units and defaults as TARS-AI V3's config.ini, so community calibration
    # values copy straight across. Find yours with `python3 -m tars.calibrate`.
    left_up_height: int = 220
    left_down_height: int = 460
    right_up_height: int = 460
    right_down_height: int = 220
    forward_left_leg: int = 160
    back_left_leg: int = 460
    forward_right_leg: int = 460
    back_right_leg: int = 160

    # Assembly position: where servos sit while you fit the horns (build guide step 7).
    preset_left_height: int = 350
    preset_right_height: int = 350
    preset_left_leg: int = 300
    preset_right_leg: int = 300

    # Movement feel
    move_time_scale: float = 1.0    # bigger = slower moves
    step_reach: float = 1.0         # forward moves: how far the legs swing out front (1 = TARS-AI's;
                                    # 1.5 = half again as far, for more forward lean). 0.5-2.0
    move_poses: dict = field(default_factory=dict)    # {"step_forward_lift": [[lh, rh, ls, rs], ...]}: G's own positions
    move_speeds: dict = field(default_factory=dict)   # {"step_forward_lift": [0.9, ...]}: G's own speed
                                    # for each keyframe of a move (Endurance → Legs → Step timing)
    step_height: float = 1.0        # walking moves: how far the legs push down and pull up (1 = TARS-AI's;
                                    # 1.5 = half again as much, a bigger rock forward and back). 0.5-2.0
    easing: float = 0.6             # 0 = constant speed, 1 = soft start and stop
    swap_turns: bool = False        # set true if "turn left" turns right on your build
    release_after_move: bool = True  # let the servos go limp between moves (cooler, quieter)
    max_repeats: int = 5
    positions_file: str = "~/.claude_tars_positions.json"

    # Camera. 640x480 at 15 fps is easy on a 2GB Pi 4 and on Wi-Fi.
    camera_enabled: bool = True
    camera_width: int = 640
    camera_height: int = 480
    camera_fps: int = 15
    # The camera is off until a picture's wanted, then stays on this long in case of another.
    camera_keep_warm_s: float = 60.0
    # Noticing changes: a tiny glance this often (seconds); this much of the view must change.
    # Battery: an INA260 sensor's I2C address (65 = 0x41; 0 = none fitted), and the pack's
    # resting voltage when full and when empty (3-cell lithium: 12.6 and 10.0).
    battery_ina260_address: int = 0
    battery_full_v: float = 12.6
    battery_empty_v: float = 10.0
    watch_enabled: bool = True
    watch_every_s: float = 120.0
    watch_threshold: float = 0.15
    camera_hflip: bool = False
    camera_vflip: bool = False
    # Distance and tilt sensors (see sensors.py). On: they're fitted in the twin-screen lid
    # (Dec 27). If one isn't answering, the self-check says so and the rest carries on.
    sensors_enabled: bool = True
    vl53_xshut_gpio: int = 17        # the floor sensor's XSHUT pin
    edge_drop_mm: int = 60           # floor this much further than normal = an edge
    obstacle_mm: int = 120           # anything closer ahead blocks forward moves
    fall_deg: int = 35               # leaning more than this = tipped over
    # Wi-Fi watchdog (netwatch.py): router unreachable this long -> turn Wi-Fi off and on
    wifi_watchdog: bool = True
    wifi_down_s: float = 60.0
    # Cooling fan on GPIO 13 (see fan.py): off under fan_quiet_c, full speed at fan_full_c.
    fan_enabled: bool = True
    fan_pwm_chip: int = 0
    fan_pwm_channel: int = 1
    fan_freq_hz: int = 25000
    fan_quiet_c: float = 45.0
    fan_full_c: float = 70.0
    fan_min_duty: int = 30           # small fans stall below about this %
    # Sleep mode: camera off, screen dark, servos limp, still listening for "Hey TARS".
    sleep_after_minutes: int = 30    # fall asleep after this long unused; 0 = never

    # Voice out (speaker) and in (mic), through ALSA. The V3 build uses a USB sound card.
    speaker_enabled: bool = True
    mic_enabled: bool = True
    # "auto": the USB sound card if one's plugged in (a Pi's own "default" is the headphone jack,
    # which has no microphone), else "default". Or name one, e.g. "plughw:CARD=Device,DEV=0".
    audio_out_device: str = "auto"
    audio_in_device: str = "auto"
    tts_engine: str = "espeak"      # "espeak", or "piper" for the TARS voice
    piper_model: str = "~/tars-voice/TARS.onnx"   # get it with: python3 -m tars.voice download
    # Which of the TARS voice's 8 speakers to use, by number (0-7) or label. G compared all
    # eight by ear: 0 and 2 sound most like TARS (the file labels them "anger" and "fear",
    # but the labels look mixed up; TARS-AI's own config numbers them differently too).
    piper_speaker: str = "0"
    wake_vad: bool = True           # tell your voice from room noise (Silero VAD) to know when you've stopped
    voice_pace: float = 1.45        # TARS voice speed: 1.0 = as trained, higher = slower
    voice_steadiness: float = 0.6   # 0 = Piper's natural variation, 1 = every line delivered alike
    # Words the voice says wrong -> a spelling it says right. Try spellings with
    # python3 -m tars.voice test "Hmmm." --config tars.json
    voice_respell: dict = field(default_factory=lambda: {"hmm": "hmmm", "uh": "uhh"})
    voice_drive: float = 1.5        # the TARS-AI speaker grit (16 kHz, pushed and clipped); 0 = clean
    voice_base_db: float = -4.0     # everyday speech this far below full, so louder moods and
                                    # [loud] have room above it (raise the volume to match)
    voice_loud_db: float = 4.0      # how much [loud] lifts a phrase (never past full)
    voice_soft_db: float = -6.0     # how much [soft] drops one
    voice_reverb: float = 0.15      # a little room around his voice; 0 = dry, 0.4 = a lot
    voice_reverb_room: float = 0.35 # how long that room rings, seconds
    voice_split_commas: bool = True # little breaks at commas, like TARS-AI
    # Mood -> speaker number, as TARS-AI's config.ini sets them
    voice_emotion_ids: dict = field(default_factory=lambda: {
        "joy": 0, "neutral": 1, "fear": 2, "curiosity": 3, "love": 4,
        "sadness": 5, "surprise": 6, "anger": 7})
    voice_emotions: bool = False    # true = use the emotion voices (they drift from TARS's sound)
    voice_sentence_pause: float = 0.9   # seconds between sentences (0.5 on emotional replies)
    # His trained voice (voice training) has its own settings. It was trained on natural talk,
    # so it gets Piper's natural timing back and isn't chopped up at commas: chopping and a
    # steady beat are what make every word come out on its own.
    voice_trained_pace: float = 1.0        # 1.0 = as trained, higher = slower
    voice_trained_steadiness: float = 0.15 # low = words flow into each other like real talk
    voice_trained_pause: float = 0.35      # seconds between sentences
    voice_trained_split_commas: bool = False
    voice_trained_drive: float = 1.25      # a little speaker overdrive; 0 = clean, 1.5 = TARS-AI's
    say_max_chars: int = 500

    # Screen (5" DSI on the front). Drawn straight to the Linux framebuffer: no desktop needed.
    display_enabled: bool = True
    display_device: str = "/dev/fb0"
    display_fps: float = 10.0
    display_rotate: int = 0         # 0, 90, 180 or 270 if the picture is turned
    # Which screen: "twin" = the two 2.4" SPI screens in the twin-screen lid (ILI9341);
    # "fb" = one screen through the framebuffer (display_device), like the original 5".
    display_kind: str = "twin"
    screens_color: str = "#4CD6F0"  # the one colour both twin screens draw in (the film's cyan)
    screens_name: str = "TARS"      # shown on the readout ("CASE" on CASE's Pi)
    screens_brightness: int = 100   # backlight, 0-100
    screens_spi_hz: int = 32000000
    screens_dc_gpio: int = 25       # pin 22
    screens_rst_gpio: int = 27      # pin 13
    screens_madctl: int = 200       # panel orientation byte: 200 = turned 180 (the lid mounts them wires-down,
                                    # Dec 27); 8 = the other way up, 72 = mirrored
    screens_invert: bool = False    # set true if the colours come out inverted
    screens_swap: bool = False      # set true if left and right are the wrong way round
    honesty: int = 90               # shown on the idle screen. 90 percent, as in the film.
    humor: int = 75

    # Wake word: say "Hey TARS", then talk. The PC side (brain/tars_voice.py) answers.
    wake_enabled: bool = True
    wake_threshold: float = 0.84    # 0-1; lower = wakes more easily (and more by mistake). 0 = the model's own
    # Which wake word model: "" = the built-in "Hey TARS". A trained one (like "Hey CASE") is
    # sent from the PC to ~/.claude_wake/ and named here, e.g. "~/.claude_wake/hey_case.onnx".
    wake_model: str = ""
    # Said after "Hey TARS", taking turns down the list ("" or [] = just beep)
    wake_reply: list = field(default_factory=lambda: ["Yes?", "You called?"])
    wake_reply_mood: str = "joy"    # which mood voice says it (TARS can change it)
    wake_voice_file: str = "~/.claude_tars_wake_voice.json"
    mood_speeds_file: str = "~/.claude_tars_mood_speeds.json"
    mood_loudness_file: str = "~/.claude_tars_mood_loudness.json"
    pronounce_file: str = "~/.claude_tars_pronounce.json"     # words he's learned to say differently   # each mood voice's own speed
    wake_learn: bool = True         # keep fingerprints so the PC can teach it G's voice
    wake_samples_file: str = "~/.claude_tars_wake_samples.jsonl"
    wake_personal_file: str = "~/.claude_tars_wake_personal.json"
    wake_min_level: float = 0.004   # quietest sound the wake word listens to; lower = less shouting

    # Personality. "claude" = Claude being itself; "tars" = Claude playing TARS.
    # Changeable on the fly (phone page, voice, or POST /persona); saved in persona_file.
    persona: str = "claude"
    persona_file: str = "~/.claude_tars_persona.json"
    # Speaker volume and mic level (0-100), set by voice or chat; put back on every start.
    levels_file: str = "~/.claude_tars_levels.json"

    host: str = "0.0.0.0"
    port: int = 8080


def usb_sound_card(cards_file="/proc/asound/cards"):
    """The ALSA name of the first USB sound card, e.g. "plughw:CARD=Device,DEV=0", or None."""
    try:
        with open(cards_file) as f:
            for line in f:
                # " 2 [Device         ]: USB-Audio - USB Audio Device"
                if "]:" in line and "USB" in line.split("]:", 1)[1]:
                    card_id = line.split("[", 1)[1].split("]", 1)[0].strip()
                    return f"plughw:CARD={card_id},DEV=0"
    except (OSError, IndexError):
        pass
    return None


def resolve_audio(cfg, cards_file="/proc/asound/cards"):
    """Fill in "auto" (or "default") with the USB sound card. Remembers which were automatic,
    so a card plugged in later is picked up (refresh_audio) without restarting TARS."""
    usb = usb_sound_card(cards_file)
    auto = getattr(cfg, "_audio_auto", None)
    if auto is None:
        # "default" too: on a Pi it means the headphone jack, never what a USB card was fitted for
        auto = {k for k in ("audio_out_device", "audio_in_device")
                if getattr(cfg, k) in ("auto", "default", "", None)}
        cfg._audio_auto = auto
    for key in auto:
        setattr(cfg, key, usb or "default")
    cfg.sound_card_found = bool(usb)
    return cfg


def refresh_audio(cfg, cards_file="/proc/asound/cards"):
    """Look again for the USB sound card (it may have been plugged in since). Returns the mic
    device to use now."""
    resolve_audio(cfg, cards_file)
    return cfg.audio_in_device


def save_legs(path, values):
    """Write leg calibration values into the settings file (tars.json), keeping everything else
    in it. Only the LEG_KEYS, each a whole number 0-600."""
    import os
    clean = {}
    for k, v in (values or {}).items():
        if k == "release_after_move":
            clean[k] = bool(v)
            continue
        if k == "move_time_scale":                 # 1 = normal; 0.5 = twice as fast
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.3 <= v <= 2.0:
                raise ValueError("move_time_scale must be between 0.3 (fast) and 2.0 (slow)")
            clean[k] = round(float(v), 3)
            continue
        if k in ("step_reach", "step_height"):     # 1 = normal; 1.5 = half again as much
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.5 <= v <= 2.0:
                raise ValueError(f"{k} must be between 0.5 and 2.0")
            clean[k] = round(float(v), 2)
            continue
        if k == "move_speeds":                     # {move: [speed per keyframe, 0.05-1]}
            from .moves import MOVES, speeds_of
            if not isinstance(v, dict):
                raise ValueError("move_speeds must be {move: [speeds]}")
            out = {}
            for name, sp in v.items():
                if name not in MOVES or not isinstance(sp, list) or len(sp) != len(speeds_of(name)):
                    raise ValueError(f"move_speeds for {name!r} needs one speed per step")
                if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0.05 <= x <= 2 for x in sp):
                    raise ValueError("each speed must be between 0.05 (slow) and 2 (fastest)")
                out[name] = [round(float(x), 2) for x in sp]
            clean[k] = out
            continue
        if k == "move_poses":                      # {move: [[4 numbers 1-100] per keyframe]}
            from .moves import MOVES, speeds_of
            if not isinstance(v, dict):
                raise ValueError("move_poses must be {move: [positions]}")
            out = {}
            for name, ps in v.items():
                if name not in MOVES or not isinstance(ps, list) or len(ps) != len(speeds_of(name)):
                    raise ValueError(f"move_poses for {name!r} needs one position per step")
                for pose in ps:
                    if not (isinstance(pose, list) and len(pose) == 4 and all(
                            isinstance(x, (int, float)) and not isinstance(x, bool) and 1 <= x <= 100 for x in pose)):
                        raise ValueError("each position is four numbers from 1 to 100")
                out[name] = [[round(float(x), 1) for x in pose] for pose in ps]
            clean[k] = out
            continue
        if k not in LEG_KEYS:
            raise ValueError(f"{k} isn't a leg calibration setting")
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 600:
            raise ValueError(f"{k} must be a number from 0 to 600 (got {v!r})")
        clean[k] = int(round(v))
    if not path:
        raise ValueError("TARS was started without a settings file (--config tars.json), so "
                         "there's nowhere to save calibration")
    data = {}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    data.update(clean)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)
    return clean


def load(path=None):
    cfg = Config()
    if path:
        with open(path) as f:
            data = json.load(f)
        known = {f.name for f in fields(Config)}
        for key, value in data.items():
            if key not in known:
                raise ValueError(f"Unknown setting in {path}: {key}")
            setattr(cfg, key, value)
    cfg.path = path                   # where it came from, so calibration can be saved back
    for key in LEG_KEYS:
        value = getattr(cfg, key)
        if not isinstance(value, (int, float)) or not 0 <= value <= 600:
            raise ValueError(f"{key} must be a number from 0 to 600 (got {value!r})")
    channels = [cfg.left_height_channel, cfg.right_height_channel,
                cfg.left_leg_channel, cfg.right_leg_channel]
    if len(set(channels)) != 4 or not all(0 <= c <= 15 for c in channels):
        raise ValueError("the four leg channels must be different numbers from 0 to 15")
    if cfg.move_time_scale <= 0 or not 0 <= cfg.easing <= 1:
        raise ValueError("move_time_scale must be above 0 and easing between 0 and 1")
    if cfg.tts_engine not in ("espeak", "piper"):
        raise ValueError('tts_engine must be "espeak" or "piper"')
    if not isinstance(cfg.voice_pace, (int, float)) or not 0.5 <= cfg.voice_pace <= 2.0:
        raise ValueError("voice_pace must be between 0.5 and 2.0 (1.0 = normal, higher = slower)")
    if cfg.persona not in ("claude", "tars"):
        raise ValueError('persona must be "claude" or "tars"')
    if not 0 <= cfg.wake_threshold < 1:
        raise ValueError("wake_threshold must be between 0 and 1 (0 = the model's own)")
    if not isinstance(cfg.voice_steadiness, (int, float)) or not 0 <= cfg.voice_steadiness <= 1:
        raise ValueError("voice_steadiness must be between 0 and 1")
    if not isinstance(cfg.voice_sentence_pause, (int, float)) or not 0 <= cfg.voice_sentence_pause <= 2:
        raise ValueError("voice_sentence_pause must be 0 to 2 seconds")
    if not isinstance(cfg.voice_trained_pace, (int, float)) or not 0.5 <= cfg.voice_trained_pace <= 2.0:
        raise ValueError("voice_trained_pace must be between 0.5 and 2.0")
    if not isinstance(cfg.voice_trained_steadiness, (int, float)) or not 0 <= cfg.voice_trained_steadiness <= 1:
        raise ValueError("voice_trained_steadiness must be between 0 and 1")
    if not isinstance(cfg.voice_trained_pause, (int, float)) or not 0 <= cfg.voice_trained_pause <= 2:
        raise ValueError("voice_trained_pause must be 0 to 2 seconds")
    if not isinstance(cfg.voice_trained_drive, (int, float)) or not 0 <= cfg.voice_trained_drive <= 4:
        raise ValueError("voice_trained_drive must be 0 to 4")
    if not (20 <= cfg.edge_drop_mm <= 500 and 30 <= cfg.obstacle_mm <= 1000 and 10 <= cfg.fall_deg <= 80):
        raise ValueError("edge_drop_mm 20-500, obstacle_mm 30-1000, fall_deg 10-80")
    if cfg.sleep_after_minutes < 0:
        raise ValueError("sleep_after_minutes must be 0 (never) or more")
    if cfg.display_kind not in ("twin", "fb"):
        raise ValueError('display_kind must be "twin" or "fb"')
    if cfg.display_rotate not in (0, 90, 180, 270):
        raise ValueError("display_rotate must be 0, 90, 180 or 270")
    if not all(isinstance(v, int) and 0 <= v <= 100 for v in (cfg.honesty, cfg.humor)):
        raise ValueError("honesty and humor are percentages, 0 to 100")
    resolve_audio(cfg)
    return cfg

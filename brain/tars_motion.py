"""Make a short clip something Claude can read: the frames side by side on one picture, and a
line on what moved between them (how much of the view changed, and where).

A picture can't show movement, so look() alone made TARS assume nothing was moving."""
import io

COLS = 3
TILE = (320, 240)
GAP = 4                   # dark line between frames
SMALL = (128, 96)         # the size frames are compared at
PIXEL_STEP = 24           # how much a pixel must change (0-255), after evening out the light
LIGHT_STEP = 6            # average brightness change (0-255) worth calling a light change
MOVING = 1.5              # percent of the view changed between frames to call it movement


def _gray(jpeg):
    from PIL import Image
    return Image.open(io.BytesIO(jpeg)).convert("L").resize(SMALL)


def _pixels(img):
    data = list(img.tobytes())          # one byte a pixel ("L"); getdata() is deprecated
    return data, sum(data) / len(data)


def changes(frames):
    """[(percent changed, where, light change)] for each pair of frames in a row. The light is
    evened out first (each frame's average brightness taken off), so a camera adjusting its
    exposure or a lamp going on isn't counted as movement. where: e.g. "left, top"."""
    out = []
    w, h = SMALL
    grays = [_pixels(_gray(j)) for _, j in frames]
    for (pa, ma), (pb, mb) in zip(grays, grays[1:]):
        shift = mb - ma
        moved = [i for i, (a, b) in enumerate(zip(pa, pb)) if abs((b - mb) - (a - ma)) > PIXEL_STEP]
        pct = 100.0 * len(moved) / (w * h)
        where = ""
        if moved:
            cx = sum(i % w for i in moved) / len(moved) / w
            cy = sum(i // w for i in moved) / len(moved) / h
            side = "left" if cx < 0.36 else "right" if cx > 0.64 else "middle"
            height = "top" if cy < 0.36 else "bottom" if cy > 0.64 else "centre"
            where = side if height == "centre" else f"{side}, {height}"
        out.append((round(pct, 1), where, round(shift)))
    return out


def motion_map(frames):
    """The last frame, darkened, with everything that moved anywhere in the clip in red, so
    a small moving thing (a print head) is easy to find."""
    from PIL import Image
    w, h = SMALL
    grays = [_pixels(_gray(j)) for _, j in frames]
    hit = [0] * (w * h)
    for (pa, ma), (pb, mb) in zip(grays, grays[1:]):
        for i, (a, b) in enumerate(zip(pa, pb)):
            if abs((b - mb) - (a - ma)) > PIXEL_STEP:
                hit[i] = 255
    mask = Image.new("L", SMALL)
    mask.putdata(hit)
    base = Image.open(io.BytesIO(frames[-1][1])).convert("RGB").resize((TILE[0] * 2, TILE[1] * 2))
    mask = mask.resize(base.size)
    dark = base.point(lambda v: v * 6 // 10)
    red = Image.new("RGB", base.size, (255, 40, 40))
    out = Image.composite(red, dark, mask)
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def summary(frames):
    """One short paragraph on movement across the clip."""
    if len(frames) < 2:
        return "Only one frame came back, so movement can't be told."
    steps = changes(frames)
    span = frames[-1][0] - frames[0][0]
    lines = []
    for i, (pct, where, light) in enumerate(steps, 1):
        word = "still" if pct < MOVING else f"{pct}% changed" + (f", mostly {where}" if where else "")
        if abs(light) >= LIGHT_STEP:
            word += f" (light {'brighter' if light > 0 else 'darker'}, not counted as movement)"
        lines.append(f"{i}->{i + 1}: {word}")
    moving = [s for s in steps if s[0] >= MOVING]
    if not moving:
        verdict = (f"Nothing big moved over {span:.1f} s (at most {max(s[0] for s in steps)}% of "
                   "the view changed). Small things can still move under that: check the red map.")
    else:
        verdict = (f"Movement in {len(moving)} of {len(steps)} gaps over {span:.1f} s, "
                   f"up to {max(s[0] for s in moving)}% of the view.")
    return verdict + " Frame to frame: " + "; ".join(lines) + "."


def sheet(frames):
    """The frames in a grid, left to right then down, each labelled with its number and time."""
    from PIL import Image, ImageDraw
    n = len(frames)
    rows = (n + COLS - 1) // COLS
    cols = min(COLS, n)
    out = Image.new("RGB", (cols * TILE[0] + (cols - 1) * GAP, rows * TILE[1] + (rows - 1) * GAP), (20, 20, 20))
    draw = ImageDraw.Draw(out)
    for i, (t, jpeg) in enumerate(frames):
        img = Image.open(io.BytesIO(jpeg)).convert("RGB").resize(TILE)
        x, y = (i % COLS) * (TILE[0] + GAP), (i // COLS) * (TILE[1] + GAP)
        out.paste(img, (x, y))
        label = f"{i + 1}  {t:.1f}s"
        draw.rectangle([x, y, x + 8 + 7 * len(label), y + 16], fill="black")
        draw.text((x + 4, y + 2), label, fill="white")
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=80)
    return buf.getvalue()


DARK = 22                 # average brightness (0-255) below which a picture shows nothing useful


def brightness(jpeg):
    """Average brightness of a picture, 0-255, or None if it can't be read."""
    try:
        data, mean = _pixels(_gray(jpeg))
        return mean
    except Exception:  # noqa: BLE001 - no Pillow, or not a picture
        return None


def dark_note(jpeg):
    """A line to hand him when a picture is too dark to see anything, else ""."""
    b = brightness(jpeg)
    if b is not None and b < DARK:
        return ("This picture is almost black (too dark to see anything, probably the lights are "
                "off). Don't guess what's there: say it's too dark if it matters.")
    return ""

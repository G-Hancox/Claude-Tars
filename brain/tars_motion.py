"""Make a short clip something Claude can read: the frames side by side on one picture, and a
line on what moved between them (how much of the view changed, and where).

A picture can't show movement, so look() alone made TARS assume nothing was moving."""
import io

COLS = 3
TILE = (320, 240)
GAP = 4                   # dark line between frames
SMALL = (64, 48)          # the size frames are compared at
PIXEL_STEP = 28           # how much a pixel must change (0-255) to count
MOVING = 1.5              # percent of the view changed between frames to call it movement


def _gray(jpeg):
    from PIL import Image
    return Image.open(io.BytesIO(jpeg)).convert("L").resize(SMALL)


def changes(frames):
    """[(percent changed, where)] for each pair of frames in a row. where: e.g. "left, top"."""
    out = []
    grays = [_gray(j) for _, j in frames]
    w, h = SMALL
    for a, b in zip(grays, grays[1:]):
        pa, pb = a.load(), b.load()
        moved = [(x, y) for y in range(h) for x in range(w) if abs(pa[x, y] - pb[x, y]) > PIXEL_STEP]
        pct = 100.0 * len(moved) / (w * h)
        where = ""
        if moved:
            cx = sum(x for x, _ in moved) / len(moved) / w
            cy = sum(y for _, y in moved) / len(moved) / h
            side = "left" if cx < 0.36 else "right" if cx > 0.64 else "middle"
            height = "top" if cy < 0.36 else "bottom" if cy > 0.64 else "centre"
            where = side if height == "centre" else f"{side}, {height}"
        out.append((round(pct, 1), where))
    return out


def summary(frames):
    """One short paragraph on movement across the clip."""
    if len(frames) < 2:
        return "Only one frame came back, so movement can't be told."
    steps = changes(frames)
    span = frames[-1][0] - frames[0][0]
    lines = []
    for i, (pct, where) in enumerate(steps, 1):
        word = "still" if pct < MOVING else f"{pct}% changed" + (f", mostly {where}" if where else "")
        lines.append(f"{i}->{i + 1}: {word}")
    moving = [s for s in steps if s[0] >= MOVING]
    if not moving:
        verdict = f"Nothing moved over {span:.1f} s (at most {max(p for p, _ in steps)}% of the view changed)."
    else:
        verdict = (f"Movement in {len(moving)} of {len(steps)} gaps over {span:.1f} s, "
                   f"up to {max(p for p, _ in moving)}% of the view.")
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

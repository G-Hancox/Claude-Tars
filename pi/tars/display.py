"""TARS's front screen: what it's saying, what it's doing, and a TARS-style readout.

Draws with Pillow and writes straight to the Linux framebuffer (/dev/fb0), so it works on
Pi OS Lite with no desktop. On a PC (--mock) it draws into memory; either way the latest
frame is served at GET /screen.png.

  apt: python3-pil python3-numpy fonts-dejavu-core
"""
import io
import math
import os
import socket
import threading
import time

from PIL import Image, ImageDraw, ImageFont

BG = (6, 8, 10)
FG = (232, 236, 238)
DIM = (110, 120, 128)
LINE = (52, 60, 66)
ACCENT = (150, 220, 255)
WARN = (255, 170, 60)
FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu")
SPEECH_LINGER_S = 6.0


def _font(size, bold=False):
    name = "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"
    for d in FONT_DIRS:
        path = os.path.join(d, name)
        if os.path.isfile(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def _wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; this just picks the LAN interface
            return s.getsockname()[0]
    except OSError:
        return None


class Framebuffer:
    """The real screen, through /dev/fb0. 16-bit and 32-bit framebuffers are supported."""

    def __init__(self, device="/dev/fb0"):
        sysdir = f"/sys/class/graphics/{os.path.basename(device)}"

        def read(name):
            with open(os.path.join(sysdir, name)) as f:
                return f.read().strip()

        vw, vh = (int(v) for v in read("virtual_size").split(","))
        try:  # visible mode, e.g. "U:800x480p-0"; virtual height can be doubled for panning
            mode = read("modes").splitlines()[0].split(":")[1].split("p")[0]
            self.width, self.height = (int(v) for v in mode.split("x"))
        except (OSError, IndexError, ValueError):
            self.width, self.height = vw, vh
        self.bpp = int(read("bits_per_pixel"))
        try:
            self.stride = int(read("stride"))
        except OSError:
            self.stride = vw * self.bpp // 8
        if self.bpp not in (16, 32):
            raise RuntimeError(f"{self.bpp}-bit framebuffer not supported (16 or 32 only)")
        if self.bpp == 16:
            import numpy  # noqa: F401 - fail now, not on the first frame
        self._f = open(device, "r+b", buffering=0)

    def show(self, im):
        im = im.convert("RGB")
        if self.bpp == 32:
            data = im.convert("RGBA").tobytes("raw", "BGRA")
        else:
            import numpy as np
            a = np.asarray(im, dtype=np.uint16)
            v = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
            data = v.astype("<u2").tobytes()
        row = self.width * self.bpp // 8
        if self.stride != row:
            pad = b"\0" * (self.stride - row)
            data = b"".join(data[i:i + row] + pad for i in range(0, len(data), row))
        self._f.seek(0)
        self._f.write(data)

    def clear(self):
        self.show(Image.new("RGB", (self.width, self.height), (0, 0, 0)))

    def close(self):
        self._f.close()


class MockFramebuffer:
    def __init__(self, width=800, height=480):
        self.width, self.height = width, height
        self.frames = 0
        self.last = None

    def show(self, im):
        self.frames += 1
        self.last = im

    def clear(self):
        pass

    def close(self):
        pass


class Display:
    def __init__(self, fb, cfg, legs=None, speaker=None, mic=None, clock=time.monotonic,
                 persona=None, listener=None):
        self._fb = fb
        self._cfg = cfg
        self._legs = legs
        self._speaker = speaker
        self._mic = mic
        self._persona = persona
        self._listener = listener
        self._clock = clock
        rot = cfg.display_rotate
        self.width, self.height = ((fb.height, fb.width) if rot in (90, 270) else (fb.width, fb.height))
        self._lock = threading.Lock()
        self._shown = None          # (text, until) from show_text()
        self._spoken = None         # (text, until) lingering after speech
        self._seen_said = 0
        self._png = None
        self._running = False
        self._paused = False
        self._thread = None
        self._ip = _local_ip()
        self._ip_checked = clock()
        s = min(self.width / 800, self.height / 480)
        self._f_title = _font(int(30 * s), bold=True)
        self._f_state = _font(int(20 * s))
        self._f_small = _font(int(16 * s))
        self._f_big = _font(int(40 * s), bold=True)
        self._caption_fonts = [_font(int(n * s)) for n in (44, 38, 32, 27, 22, 18)]

    # ---- public -----------------------------------------------------------------

    def show_text(self, text, seconds=15.0):
        text = " ".join(str(text).split())[:500]
        with self._lock:
            self._shown = (text, self._clock() + seconds) if text else None

    def clear_text(self):
        with self._lock:
            self._shown = None

    def png(self):
        with self._lock:
            return self._png

    def pause(self):
        """Screen dark while TARS sleeps."""
        self._paused = True

    def resume(self):
        self._paused = False

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def close(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        try:
            self._fb.clear()
        finally:
            self._fb.close()

    # ---- drawing ----------------------------------------------------------------

    def _loop(self):
        period = 1.0 / max(1.0, self._cfg.display_fps)
        frame = 0
        dark = False
        while self._running:
            if self._paused:
                if not dark:
                    try:
                        self._fb.clear()
                    except Exception:  # noqa: BLE001
                        pass
                    dark = True
                time.sleep(0.5)
                continue
            dark = False
            t0 = time.monotonic()
            try:
                im = self.render()
                if self._cfg.display_rotate:
                    im = im.rotate(self._cfg.display_rotate, expand=True)
                self._fb.show(im)
                frame += 1
                if frame % 5 == 1:  # a PNG for /screen.png, a couple of times a second
                    buf = io.BytesIO()
                    im.save(buf, "PNG", compress_level=1)
                    with self._lock:
                        self._png = buf.getvalue()
            except Exception as e:  # noqa: BLE001 - a screen problem must never stop the robot
                print(f"Screen error: {e!r}", flush=True)
                time.sleep(2)
            time.sleep(max(0.0, period - (time.monotonic() - t0)))

    def _state(self, now):
        legs = self._legs.status() if self._legs else {}
        saying = getattr(self._speaker, "now_saying", None) if self._speaker else None
        last = getattr(self._speaker, "last_said", None) if self._speaker else None
        listening = bool((self._mic and self._mic.listening)
                         or (self._listener and self._listener.capturing))
        with self._lock:
            if saying:
                self._spoken = (saying, now + SPEECH_LINGER_S)
            if last and last[0] != self._seen_said:
                # something was said since the last frame, even if it's already finished
                self._seen_said = last[0]
                if not saying:
                    self._spoken = (last[1], now + SPEECH_LINGER_S)
            shown = self._shown if self._shown and self._shown[1] > now else None
            spoken = self._spoken if self._spoken and self._spoken[1] > now else None
        caption = saying or (shown[0] if shown else None) or (spoken[0] if spoken else None)
        if legs.get("error"):
            state, color = "SERVO FAULT", WARN
        elif legs.get("moving"):
            state, color = "MOVING · " + legs["move"].replace("_", " ").upper(), ACCENT
        elif listening:
            state, color = "LISTENING", ACCENT
        elif saying:
            state, color = "SPEAKING", FG
        else:
            state, color = "STANDING BY", DIM
        p = self._persona.to_dict() if self._persona else {
            "mode": "tars", "honesty": self._cfg.honesty, "humor": self._cfg.humor}
        timing = getattr(self._speaker, "speech_timing", None) if (self._speaker and saying) else None
        return {"state": state, "color": color, "caption": caption, "speaking": bool(saying),
                "listening": listening, "persona": p, "saying": saying, "timing": timing,
                "shown": shown[0] if shown else None, "legs": legs}

    def render(self, now=None):
        now = self._clock() if now is None else now
        st = self._state(now)
        if getattr(self._cfg, "display_kind", "fb") == "twin" and (self._fb.width, self._fb.height) == (480, 320):
            return self._render_twin(now, st)
        W, H = self.width, self.height
        s = min(W / 800, H / 480)
        m = int(24 * s)
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)

        # top bar
        title = "TARS" if st["persona"]["mode"] == "tars" else "CLAUDE"
        d.text((m, m), title, font=self._f_title, fill=FG)
        tw = d.textlength(st["state"], font=self._f_state)
        d.text((W - m - tw, m + int(8 * s)), st["state"], font=self._f_state, fill=st["color"])
        top = m + int(48 * s)
        d.line([(m, top), (W - m, top)], fill=LINE, width=max(1, int(2 * s)))
        bottom = H - m - int(64 * s)
        d.line([(m, bottom), (W - m, bottom)], fill=LINE, width=max(1, int(2 * s)))

        # middle
        if st["caption"]:
            self._caption(d, st["caption"], m, top + int(16 * s), W - 2 * m, bottom - top - int(32 * s))
        else:
            self._readout(d, m, top, W - 2 * m, bottom - top, s, st["persona"])

        # bottom strip
        y0 = bottom + int(12 * s)
        y1 = H - m
        if st["speaking"]:
            self._bars(d, now, m, y0, W - 2 * m, y1 - y0)
        elif st["listening"]:
            r = int((10 + 4 * math.sin(now * 6)) * s)
            cx, cy = m + int(16 * s), (y0 + y1) // 2
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ACCENT)
            d.text((cx + int(28 * s), cy - int(12 * s)), "LISTENING", font=self._f_state, fill=ACCENT)
        else:
            if now - self._ip_checked > 30:
                self._ip, self._ip_checked = _local_ip(), now
            where = f"{self._ip}:{self._cfg.port}" if self._ip else "no network"
            d.text((m, (y0 + y1) // 2 - int(10 * s)), where, font=self._f_small, fill=DIM)
            x = m + int((W - 2 * m) * ((now * 0.15) % 1.0))
            d.line([(x, y0), (x, y1)], fill=LINE, width=max(1, int(3 * s)))
        return im

    def _caption(self, d, text, x, y, width, height):
        for font in self._caption_fonts:
            lines = _wrap(d, text, font, width)
            line_h = int(font.size * 1.3)
            if len(lines) * line_h <= height:
                break
        else:
            lines = lines[: max(1, height // line_h)]
            lines[-1] = lines[-1][: max(0, len(lines[-1]) - 1)] + "…"
        top = y + (height - len(lines) * line_h) // 2
        for i, line in enumerate(lines):
            d.text((x, top + i * line_h), line, font=font, fill=FG)

    def _readout(self, d, x, y, width, height, s, p):
        rows = [("HONESTY", p["honesty"]), ("HUMOR", p["humor"])]
        row_h = int(70 * s)
        top = y + (height - row_h * len(rows)) // 2
        label_w = int(200 * s)
        for i, (label, value) in enumerate(rows):
            ry = top + i * row_h
            d.text((x, ry), label, font=self._f_big, fill=DIM)
            pct = f"{value}%"
            pw = d.textlength(pct, font=self._f_big)
            d.text((x + width - pw, ry), pct, font=self._f_big, fill=FG)
            bx0, bx1 = x + label_w + int(20 * s), x + width - pw - int(24 * s)
            by0, by1 = ry + int(14 * s), ry + int(38 * s)
            if bx1 - bx0 < 20:
                continue  # too narrow for a bar (e.g. a rotated screen)
            d.rectangle([bx0, by0, bx1, by1], outline=LINE, width=max(1, int(2 * s)))
            fill_to = bx0 + int((bx1 - bx0) * value / 100)
            if fill_to > bx0 + 2:
                d.rectangle([bx0 + 2, by0 + 2, fill_to - 2, by1 - 2], fill=FG)

    def _bars(self, d, now, x, y, width, height):
        n = 32
        gap = max(2, width // (n * 6))
        bw = (width - gap * (n - 1)) / n
        for i in range(n):
            v = 0.25 + 0.75 * abs(math.sin(now * 9 + i * 0.7) * math.sin(now * 4.3 + i * 1.9))
            h = max(2, int(height * v))
            bx = x + i * (bw + gap)
            cy = y + height // 2
            d.rectangle([bx, cy - h // 2, bx + bw, cy + h // 2], fill=FG)

    # ---- the twin 2.4" screens ----------------------------------------------------
    # Left: his words, typed out at the pace he says them. Right: a running data readout.
    # Both in one colour (screens_color), like the film's screens.

    def _twin_color(self):
        c = str(getattr(self._cfg, "screens_color", "#4CD6F0")).lstrip("#")
        try:
            return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return FG

    def _render_twin(self, now, st):
        col = self._twin_color()
        im = Image.new("RGB", (480, 320), (0, 0, 0))
        left = Image.new("RGB", (240, 320), (0, 0, 0))
        right = Image.new("RGB", (240, 320), (0, 0, 0))
        self._twin_words(ImageDraw.Draw(left), now, st, col)
        self._twin_readout(ImageDraw.Draw(right), now, st, col)
        im.paste(left, (0, 0))
        im.paste(right, (240, 0))
        return im

    def _typed(self, now, st):
        """(text so far, whole text, still typing) for the left screen."""
        saying, timing = st.get("saying"), st.get("timing")
        if saying and timing:
            started, secs = timing
            frac = 1.0 if secs <= 0 else max(0.0, min(1.0, (time.monotonic() - started) / secs))
            n = int(round(len(saying) * frac))
            # end on a whole word, so letters don't pop in mid-word between frames
            if n < len(saying):
                sp = saying.rfind(" ", 0, n + 1)
                n = sp if sp > 0 and n - sp < 12 else n
            return saying[:n], saying, n < len(saying)
        if saying:                                   # his voice is still being made
            return "", saying, True
        text = st.get("shown") or st.get("caption")
        return (text, text, False) if text else ("", "", False)

    def _twin_words(self, d, now, st, col):
        """A running thread of what he's said: each new line starts at the bottom of what's
        there and types out at his speaking pace; once the screen is full, older lines scroll
        off the top. Same small font as the readout."""
        f, m, lh = _font(11), 18, 14
        hist = self.__dict__.setdefault("_talk", [])
        last = getattr(self._speaker, "last_said", None) if self._speaker else None
        if last and last[0] != self.__dict__.get("_talk_id"):
            self._talk_id = last[0]
            hist.append(["said", last[0], last[1]])
        shown = st.get("shown")
        if shown and shown != self.__dict__.get("_talk_shown"):
            self._talk_shown = shown
            hist.append(["shown", None, shown])
        del hist[:-40]
        typed, whole, typing = self._typed(now, st)
        width = 240 - 2 * m
        lines = []
        for kind, sid, text in hist:
            if kind == "said" and st.get("saying") and text == st["saying"] and sid == self._talk_id:
                text = typed                       # the line he's saying now, so far
            if not text:
                continue
            for ln in _wrap(d, "> " + text if kind == "said" else text, f, width):
                lines.append(ln)
        if st.get("listening"):
            lines.append("> listening" + "." * (1 + int(now * 3) % 3))
        elif (typing or not hist) and int(now * 2.5) % 2 == 0:
            if lines and typing:
                lines[-1] += "_"
            else:
                lines.append("_")
        rows = (320 - 2 * m) // lh
        for k, ln in enumerate(lines[-rows:]):
            d.text((m, m + k * lh), ln, font=f, fill=col)

    def _twin_readout(self, d, now, st, col):
        import random
        f = _font(11)
        m, lh = 18, 14
        name = str(getattr(self._cfg, "screens_name", "TARS"))
        p, legs = st["persona"], st.get("legs") or {}
        pos = legs.get("positions") or {}
        try:
            from .fan import pi_temp_c
            temp = pi_temp_c()
        except Exception:  # noqa: BLE001
            temp = None
        state = st["state"].replace("STANDING BY", "STBY")[:14]
        head = [f"{name}  {state}",
                f"HON {p.get('honesty', 0):03d}  HUM {p.get('humor', 0):03d}",
                f"LH {pos.get('left_height', 0):03d} RH {pos.get('right_height', 0):03d}",
                f"LS {pos.get('left_leg', 0):03d} RS {pos.get('right_leg', 0):03d}",
                f"CPU {temp:4.1f}C" if temp is not None else "CPU  --.-C",
                time.strftime("T %H:%M:%S")]
        for i, ln in enumerate(head):
            d.text((m, m + i * lh), ln, font=f, fill=col)
        y0 = m + len(head) * lh + lh // 2          # a blank line, no rule
        rows = (320 - y0 - m) // lh
        tick = int(now * 2)                          # the columns step twice a second
        for r in range(rows):
            seed = tick - r                          # each line scrolls up as new ones arrive
            rnd = random.Random(seed * 7919)
            ln = (f"{(seed * 37) % 1000:03d} {rnd.choice('ABCDEFGHJKLMNPRSTUVWXZ')}{rnd.randint(10, 99)} "
                  f"{rnd.random():.4f} {rnd.choice(('OK', 'OK', 'OK', 'NOM', '--'))}")
            d.text((m, y0 + r * lh), ln, font=f, fill=col)


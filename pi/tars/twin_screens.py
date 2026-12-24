"""The two Waveshare 2.4" LCD Modules in the twin-screen lid (ILI9341, 240x320, SPI).

They share the SPI bus, DC, RST and backlight; each has its own chip select:
  left  = CE0 (pin 24) -> /dev/spidev0.0
  right = CE1 (pin 26) -> /dev/spidev0.1
  DC = GPIO 25 (pin 22), RST = GPIO 27 (pin 13), BL = GPIO 18 (pin 12, hardware PWM channel 0)

To the rest of TARS they look like one 480x320 framebuffer: the left half of each frame goes
to the left screen, the right half to the right. A screen is only sent a new picture when it
changed, so an idle screen costs nothing on the bus.
"""
import hashlib
import time

from PIL import Image

W, H = 240, 320
SWRESET, SLPOUT, COLMOD, MADCTL, DISPON = 0x01, 0x11, 0x3A, 0x36, 0x29
CASET, PASET, RAMWR, INVON, INVOFF = 0x2A, 0x2B, 0x2C, 0x21, 0x20

# A fuller ILI9341 power-up than the bare minimum: Waveshare's own sequence for this module.
INIT = [
    (0xCF, [0x00, 0xC1, 0x30]), (0xED, [0x64, 0x03, 0x12, 0x81]), (0xE8, [0x85, 0x00, 0x79]),
    (0xCB, [0x39, 0x2C, 0x00, 0x34, 0x02]), (0xF7, [0x20]), (0xEA, [0x00, 0x00]),
    (0xC0, [0x1D]), (0xC1, [0x12]), (0xC5, [0x33, 0x3F]), (0xC7, [0x92]),
    (COLMOD, [0x55]), (0xB1, [0x00, 0x12]), (0xB6, [0x0A, 0xA2]), (0x44, [0x02]), (0xF2, [0x00]),
    (0x26, [0x01]),
    (0xE0, [0x0F, 0x22, 0x1C, 0x1B, 0x08, 0x0F, 0x48, 0xB8, 0x34, 0x05, 0x0C, 0x09, 0x0F, 0x07, 0x00]),
    (0xE1, [0x00, 0x23, 0x24, 0x07, 0x10, 0x07, 0x38, 0x47, 0x4B, 0x0A, 0x13, 0x06, 0x30, 0x38, 0x0F]),
]


def rgb565(im):
    """A PIL image as the panel's big-endian 16-bit pixels."""
    import numpy as np
    a = np.asarray(im.convert("RGB"), dtype=np.uint16)
    v = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
    return v.astype(">u2").tobytes()


class Pins:
    """DC and RST through gpiozero; the backlight through hardware PWM (or plain on)."""

    def __init__(self, dc=25, rst=27, backlight_channel=0, brightness=100):
        from gpiozero import DigitalOutputDevice
        self.dc = DigitalOutputDevice(dc)
        self.rst = DigitalOutputDevice(rst, initial_value=True)
        self.bl = None
        try:
            from .fan import SysfsPWM
            self.bl = SysfsPWM(chip=0, channel=backlight_channel, freq_hz=1000)
            self.bl.set(brightness)
        except Exception:  # noqa: BLE001 - no PWM overlay yet: the backlight just stays as wired
            self.bl = None

    def brightness(self, percent):
        if self.bl:
            self.bl.set(percent)

    def reset(self):
        self.rst.off()
        time.sleep(0.02)
        self.rst.on()
        time.sleep(0.15)

    def close(self):
        self.brightness(0)
        for p in (self.dc, self.rst):
            p.close()


class ILI9341:
    def __init__(self, spi, pins, madctl=0x08, invert=False):
        self.spi, self.pins = spi, pins
        self.madctl, self.invert = madctl, invert
        self._last = None

    def _cmd(self, c, data=None):
        self.pins.dc.off()
        self.spi.writebytes([c])
        if data:
            self.pins.dc.on()
            self.spi.writebytes2(bytes(data))

    def begin(self):
        self._cmd(SWRESET)
        time.sleep(0.12)
        for c, d in INIT:
            self._cmd(c, d)
        self._cmd(MADCTL, [self.madctl])
        self._cmd(INVON if self.invert else INVOFF)
        self._cmd(SLPOUT)
        time.sleep(0.12)
        self._cmd(DISPON)

    def show(self, im):
        if im.size != (W, H):
            im = im.resize((W, H))
        data = rgb565(im)
        digest = hashlib.blake2b(data, digest_size=8).digest()
        if digest == self._last:
            return False
        self._last = digest
        self._cmd(CASET, [0, 0, (W - 1) >> 8, (W - 1) & 0xFF])
        self._cmd(PASET, [0, 0, (H - 1) >> 8, (H - 1) & 0xFF])
        self._cmd(RAMWR)
        self.pins.dc.on()
        self.spi.writebytes2(data)
        return True


class TwinScreens:
    """Both screens as one 480x320 framebuffer, for Display."""
    width, height = 2 * W, H

    def __init__(self, cfg):
        import spidev
        self._cfg = cfg
        self.pins = Pins(cfg.screens_dc_gpio, cfg.screens_rst_gpio, brightness=cfg.screens_brightness)
        self.pins.reset()
        self._spis, self.panels = [], []
        for dev in (0, 1):                       # left on CE0, right on CE1
            s = spidev.SpiDev()
            s.open(0, dev)
            s.max_speed_hz = int(cfg.screens_spi_hz)
            s.mode = 0
            self._spis.append(s)
            p = ILI9341(s, self.pins, madctl=cfg.screens_madctl, invert=cfg.screens_invert)
            p.begin()
            self.panels.append(p)
        if cfg.screens_swap:
            self.panels.reverse()

    def show(self, im):
        im = im.convert("RGB")
        if im.size != (self.width, self.height):
            im = im.resize((self.width, self.height))
        self.panels[0].show(im.crop((0, 0, W, H)))
        self.panels[1].show(im.crop((W, 0, 2 * W, H)))

    def clear(self):
        self.show(Image.new("RGB", (self.width, self.height), (0, 0, 0)))

    def close(self):
        try:
            self.clear()
        finally:
            for s in self._spis:
                s.close()
            self.pins.close()

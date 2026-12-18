"""TARS's vitals: power, battery and Wi-Fi.

- Power: the Pi's own warning flags (the same as `vcgencmd get_throttled`): whether its 5 V
  supply is sagging right now, and whether it has since boot. A tired battery shows up here first.
- Battery: needs an INA260 voltage/current sensor between the battery and the rest of TARS. Its
  default I2C address (0x40) is the servo board's too, so set the INA260 to another address
  (0x41: bridge its A0 pad to VCC) and put that in tars.json ("battery_ina260_address": 65).
  Without one fitted, there's no battery reading, and that's said plainly.
- Wi-Fi: signal strength in dBm from /proc/net/wireless (-30 is superb, -67 fine, -75 poor).
"""
import os

THROTTLED = "/sys/devices/platform/soc/soc:firmware/get_throttled"


def power_flags(read=None):
    """{"undervoltage_now", "undervoltage_since_boot", "throttled_now"}, or None off a Pi."""
    try:
        raw = read() if read else open(THROTTLED).read()
        v = int(str(raw).strip().split("=")[-1], 16)
    except (OSError, ValueError):
        return None
    return {"undervoltage_now": bool(v & 0x1), "throttled_now": bool(v & 0x4),
            "undervoltage_since_boot": bool(v & 0x10000)}


def wifi(path="/proc/net/wireless"):
    """{"signal_dbm", "quality"} for wlan0, or None."""
    try:
        with open(path) as f:
            for line in f:
                if line.strip().startswith("wlan0:"):
                    level = float(line.split()[3].rstrip("."))
                    if level > 0:                   # some drivers report 0-100 instead of dBm
                        level -= 256 if level > 63 else 0
                    dbm = round(level)
                    q = ("excellent" if dbm >= -55 else "good" if dbm >= -67 else
                         "poor" if dbm >= -75 else "very poor")
                    return {"signal_dbm": dbm, "quality": q}
    except (OSError, ValueError, IndexError):
        pass
    return None


def battery_percent(volts, full=12.6, empty=10.0):
    """A rough charge level for a 3-cell lithium pack from its voltage (resting)."""
    if volts is None:
        return None
    return max(0, min(100, round(100 * (volts - empty) / (full - empty))))


class INA260:
    """Battery voltage and current over I2C (needs smbus2)."""

    def __init__(self, address=0x41, bus=1):
        from smbus2 import SMBus
        self.bus = SMBus(bus)
        self.address = address

    def _word(self, reg):
        v = self.bus.read_word_data(self.address, reg)
        return ((v & 0xFF) << 8) | (v >> 8)          # the chip sends the high byte first

    def read(self):
        volts = self._word(0x02) * 0.00125
        raw = self._word(0x01)
        amps = (raw - 65536 if raw & 0x8000 else raw) * 0.00125
        return round(volts, 2), round(amps, 3)


class Vitals:
    def __init__(self, cfg=None, read_throttled=None, wireless="/proc/net/wireless"):
        self.cfg = cfg
        self.read_throttled = read_throttled
        self.wireless = wireless
        self.ina = None
        addr = getattr(cfg, "battery_ina260_address", 0) if cfg else 0
        if addr:
            try:
                self.ina = INA260(addr)
            except Exception as e:  # noqa: BLE001 - not fitted or smbus2 missing
                self.ina_error = str(e)

    def status(self):
        battery = None
        if self.ina:
            try:
                volts, amps = self.ina.read()
                battery = {"volts": volts, "amps": amps,
                           "percent": battery_percent(volts, self.cfg.battery_full_v,
                                                      self.cfg.battery_empty_v)}
            except Exception as e:  # noqa: BLE001
                battery = {"error": str(e)}
        return {"power": power_flags(self.read_throttled), "wifi": wifi(self.wireless),
                "battery": battery}

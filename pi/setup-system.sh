#!/bin/sh
# The Pi's system settings TARS needs. Runs as root every time TARS starts (the service's
# "+" ExecStartPre, right after it pulls new code), so changes here reach the Pi with a normal
# update; no SSH needed. Safe to run again and again: it only changes what's different.
#   sh setup-system.sh <user>      (install-service.sh runs it the first time, with sudo)
USER_NAME="${1:-pi}"

# Updates that repair themselves: keep a copy of update-code.sh outside the repo (so it still
# runs when a power cut has damaged the repo) and have the service call it instead of a plain
# git pull. Takes effect from the next start.
HERE="$(cd "$(dirname "$0")" && pwd)"
LIB=/usr/local/lib/claude-tars
if [ -s "$HERE/update-code.sh" ] && sh -n "$HERE/update-code.sh" 2>/dev/null; then
  mkdir -p "$LIB"
  if ! cmp -s "$HERE/update-code.sh" "$LIB/update-code.sh"; then
    cp "$HERE/update-code.sh" "$LIB/update-code.sh.tmp" && chmod 755 "$LIB/update-code.sh.tmp" \
      && mv "$LIB/update-code.sh.tmp" "$LIB/update-code.sh" && echo "setup: updated $LIB/update-code.sh"
  fi
  UNIT=/etc/systemd/system/claude-tars.service
  if [ -f "$UNIT" ] && grep -q "git -C .* pull" "$UNIT"; then
    REPO="$(dirname "$HERE")"
    sed -i "s#^ExecStartPre=-/usr/bin/timeout 30 /usr/bin/git -C .* pull --ff-only -q\$#ExecStartPre=-/usr/bin/timeout 300 /bin/sh $LIB/update-code.sh $REPO#" "$UNIT"
    systemctl daemon-reload && echo "setup: updates now repair a damaged code folder"
  fi
fi

# Let TARS power the Pi off or reboot it when asked, and let his Wi-Fi watchdog turn Wi-Fi
# off and on (netwatch.py): those commands only.
RULE=/etc/sudoers.d/claude-tars-poweroff
printf '%s ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot, /usr/bin/nmcli radio wifi off, /usr/bin/nmcli radio wifi on\n' "$USER_NAME" > "$RULE.tmp"
chmod 0440 "$RULE.tmp"
if cmp -s "$RULE.tmp" "$RULE"; then rm -f "$RULE.tmp"
elif visudo -cf "$RULE.tmp" >/dev/null; then mv "$RULE.tmp" "$RULE"; echo "setup: updated $RULE"
else rm -f "$RULE.tmp"; echo "setup: sudoers rule failed its check, left as it was"; fi

# Wi-Fi: no power saving (a Pi 4 drops off for moments with it on), and never stop trying to
# rejoin (NetworkManager gives up after 4 tries by default).
if [ -d /etc/NetworkManager/conf.d ]; then
  NM=/etc/NetworkManager/conf.d/claude-tars-wifi.conf
  WANT='[connection]
wifi.powersave = 2
connection.autoconnect-retries = 0'
  if [ "$(cat "$NM" 2>/dev/null)" != "$WANT" ]; then
    printf '%s\n' "$WANT" > "$NM"
    nmcli general reload conf 2>/dev/null || true
    echo "setup: updated $NM"
  fi
fi
iw dev wlan0 set power_save off 2>/dev/null || true

# Keep a copy of his saved Wi-Fi network, and put it back if it ever goes missing (it vanished
# once, leaving him nothing to rejoin). The copy holds the Wi-Fi password, so it stays root-only
# on the Pi: never in the repo, never backed up off the Pi.
SAVE=/etc/claude-tars/wifi-backup
mkdir -p "$SAVE/nm" "$SAVE/netplan"; chmod 700 /etc/claude-tars "$SAVE" "$SAVE/nm" "$SAVE/netplan"
NMDIR=/etc/NetworkManager/system-connections
FOUND=0
for F in "$NMDIR"/*.nmconnection; do
  [ -f "$F" ] && grep -q -E '^type=(wifi|802-11-wireless)' "$F" || continue
  FOUND=1; B="$SAVE/nm/$(basename "$F")"
  cmp -s "$F" "$B" || { cp -p "$F" "$B"; chmod 600 "$B"; sync; echo "setup: saved a copy of his Wi-Fi network"; }
done
for F in /etc/netplan/*.yaml; do
  [ -f "$F" ] && grep -q -E '^ *wifis:' "$F" || continue
  FOUND=1; B="$SAVE/netplan/$(basename "$F")"
  cmp -s "$F" "$B" || { cp -p "$F" "$B"; chmod 600 "$B"; echo "setup: saved a copy of his Wi-Fi network (netplan)"; }
done
if [ "$FOUND" = 0 ]; then
  PUT=0
  for B in "$SAVE"/nm/*.nmconnection; do
    [ -f "$B" ] || continue
    mkdir -p "$NMDIR"; cp -p "$B" "$NMDIR/"; chmod 600 "$NMDIR/$(basename "$B")"; PUT=1
  done
  for B in "$SAVE"/netplan/*.yaml; do
    [ -f "$B" ] || continue
    cp -p "$B" /etc/netplan/; chmod 600 "/etc/netplan/$(basename "$B")"; PUT=1
  done
  if [ "$PUT" = 1 ]; then
    command -v netplan >/dev/null 2>&1 && netplan generate 2>/dev/null
    sync
    nmcli connection reload 2>/dev/null || true
    echo "setup: his saved Wi-Fi network was missing: put it back from the copy"
  fi
fi

# Keep the system log across reboots, so a dropout can be looked into after a power-cycle.
mkdir -p /var/log/journal

# Why did his saved Wi-Fi network vanish (Dec 26, evening)? A one-time report, so it can be
# read from the PC (the program puts it in his log): file names and dates, package updates and
# NetworkManager's own log lines from then. No passwords: any line mentioning one is dropped.
REPORT=/var/lib/claude-tars/wifi-report.txt
if [ ! -s "$REPORT" ]; then
  mkdir -p /var/lib/claude-tars
  {
    echo "== Wi-Fi network files now =="
    ls -la --time-style=long-iso /etc/NetworkManager/system-connections/ /etc/netplan/ 2>&1
    echo "== Saved copies =="
    ls -la --time-style=long-iso "$SAVE/nm" "$SAVE/netplan" 2>&1
    echo "== Boots the log still has =="
    journalctl --list-boots --no-pager 2>&1 | tail -15
    echo "== NetworkManager, Dec 26 noon to midnight =="
    journalctl -u NetworkManager --since "2026-12-26 12:00" --until "2026-12-27 00:00" --no-pager 2>&1 \
      | grep -i -E "connection|profile|delet|remov|added|new |keyfile|reload|state change|secrets|auth" | tail -60
    echo "== Commands run with sudo then (nmcli, netplan, raspi-config, apt) =="
    journalctl _COMM=sudo --since "2026-12-26 12:00" --until "2026-12-27 00:00" --no-pager 2>&1 \
      | grep -i -E "nmcli|netplan|raspi-config|apt|dpkg|rm " | tail -20
    echo "== Package updates (last 6) =="
    grep -E "^(Start-Date|Commandline|Upgrade|Install|Remove):" /var/log/apt/history.log 2>/dev/null | tail -24 | cut -c1-300
    echo "== Unattended upgrades =="
    tail -15 /var/log/unattended-upgrades/unattended-upgrades.log 2>/dev/null
    echo "== cloud-init / first-boot tools present =="
    ls /etc/cloud 2>/dev/null | head -5; systemctl is-enabled cloud-init 2>/dev/null; ls /boot/firmware/network-config /boot/firmware/custom.toml 2>/dev/null
  } 2>&1 | grep -v -i -E "psk|password|passwd" > "$REPORT.tmp"
  mv "$REPORT.tmp" "$REPORT"; chmod 644 "$REPORT"
  echo "setup: wrote the Wi-Fi report"
fi

# Hardware PWM for the cooling fan (GPIO 13) and the screens' backlight (GPIO 18). Takes
# effect after a reboot.
BOOTCFG=/boot/firmware/config.txt
[ -f "$BOOTCFG" ] || BOOTCFG=/boot/config.txt
PWMLINE="dtoverlay=pwm-2chan,pin=18,func=2,pin2=13,func2=4"
if [ -f "$BOOTCFG" ] && ! grep -q "^$PWMLINE" "$BOOTCFG"; then
  echo "$PWMLINE" >> "$BOOTCFG"
  echo "setup: added the fan's PWM line to $BOOTCFG; it takes effect after a reboot"
fi
# The twin 2.4" screens: SPI on, and the two Python libraries they need.
if [ -f "$BOOTCFG" ] && ! grep -q "^dtparam=spi=on" "$BOOTCFG"; then
  echo "dtparam=spi=on" >> "$BOOTCFG"
  echo "setup: turned SPI on in $BOOTCFG for the screens; it takes effect after a reboot"
fi
for PKG in python3-spidev python3-gpiozero python3-lgpio; do
  dpkg -s "$PKG" >/dev/null 2>&1 || { timeout 300 apt-get install -y -q "$PKG" >/dev/null 2>&1 \
    && echo "setup: installed $PKG"; }
done
HOMED=$(getent passwd "$USER_NAME" | cut -d: -f6)
VENV="$HOMED/tars-venv"
# The distance and tilt sensors (fitted in the twin-screen lid): I2C on, and their libraries.
if [ -f "$BOOTCFG" ] && ! grep -q "^dtparam=i2c_arm=on" "$BOOTCFG"; then
  echo "dtparam=i2c_arm=on" >> "$BOOTCFG"
  echo "setup: turned I2C on in $BOOTCFG; it takes effect after a reboot"
fi
dpkg -s python3-smbus2 >/dev/null 2>&1 || { timeout 300 apt-get install -y -q python3-smbus2 >/dev/null 2>&1 \
  && echo "setup: installed python3-smbus2"; }
if [ -x "$VENV/bin/python3" ] && ! "$VENV/bin/python3" -c "import adafruit_vl53l0x, board, smbus2" 2>/dev/null; then
  sudo -u "$USER_NAME" timeout 240 "$VENV/bin/pip" install -q adafruit-circuitpython-vl53l0x adafruit-blinka smbus2 >/dev/null 2>&1 \
    && echo "setup: installed the sensor libraries"
fi
# The small offline speech model, so "Hey TARS, fix your Wi-Fi" works with no PC (selfcheck.py).
# Tried once a day until it's in; needs the internet, gives up quickly without it.
VOSK_DIR="$HOMED/tars-voice/vosk"
MARK="$HOMED/.claude_tars_vosk_try"
if [ -x "$VENV/bin/python3" ] && [ ! -d "$VOSK_DIR" ] && [ "$(cat "$MARK" 2>/dev/null)" != "$(date +%F)" ]; then
  date +%F > "$MARK"; chown "$USER_NAME" "$MARK" 2>/dev/null
  sudo -u "$USER_NAME" timeout 240 "$VENV/bin/pip" install -q vosk >/dev/null 2>&1 \
    && echo "setup: installed vosk (offline commands)"
  sudo -u "$USER_NAME" timeout 240 "$VENV/bin/python3" - "$VOSK_DIR" <<'PY' && echo "setup: fetched the offline speech model"
import io, os, shutil, sys, urllib.request, zipfile
dest = sys.argv[1]
url = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
data = urllib.request.urlopen(url, timeout=120).read()
tmp = dest + ".part"
shutil.rmtree(tmp, ignore_errors=True)
zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
inner = os.path.join(tmp, os.listdir(tmp)[0])
os.replace(inner, dest)
shutil.rmtree(tmp, ignore_errors=True)
PY
fi
exit 0

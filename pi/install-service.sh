#!/bin/sh
# Start TARS automatically every time the Pi powers on.
#   sh install-service.sh          install and start it now
#   sh install-service.sh remove   stop it and turn it off
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
PY="$HOME/tars-venv/bin/python3"
[ -x "$PY" ] || PY="$(command -v python3)"

if [ "$1" = "remove" ]; then
    sudo systemctl disable --now claude-tars 2>/dev/null || true
    sudo rm -f /etc/systemd/system/claude-tars.service /etc/sudoers.d/claude-tars-poweroff
    # Keep the system log across reboots, so a dropout can be looked into after a power-cycle.
sudo mkdir -p /var/log/journal

sudo systemctl daemon-reload
    echo "TARS will no longer start at boot."
    exit 0
fi

[ -f tars.json ] || cp tars.example.json tars.json

sudo tee /etc/systemd/system/claude-tars.service >/dev/null <<UNIT
[Unit]
Description=Claude TARS
After=network-online.target sound.target
Wants=network-online.target

[Service]
User=$(id -un)
WorkingDirectory=$DIR
# Update the code from GitHub each time he starts. The leading "-" means: if there's no
# internet or the pull fails, start anyway with what's here.
ExecStartPre=-/usr/bin/timeout 30 /usr/bin/git -C $(dirname "$DIR") pull --ff-only -q
ExecStart=$PY -m tars --config tars.json
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

# Let TARS power the Pi off or reboot it when asked, and let his Wi-Fi watchdog turn Wi-Fi
# off and on (netwatch.py): those commands only.
RULE=/etc/sudoers.d/claude-tars-poweroff
printf '%s ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot, /usr/bin/nmcli radio wifi off, /usr/bin/nmcli radio wifi on\n' "$(id -un)" | sudo tee "$RULE.tmp" >/dev/null
sudo chmod 0440 "$RULE.tmp"
if sudo visudo -cf "$RULE.tmp" >/dev/null; then sudo mv "$RULE.tmp" "$RULE"; else sudo rm -f "$RULE.tmp"; fi

# Wi-Fi power saving makes a Pi 4 drop off the network for moments, which shows up as TARS
# flickering online/offline. Turn it off, now and for good (NetworkManager, on Pi OS Bookworm).
if [ -d /etc/NetworkManager/conf.d ]; then
  # autoconnect-retries 0: never stop trying to rejoin (the default gives up after 4 tries).
  printf '[connection]\nwifi.powersave = 2\nconnection.autoconnect-retries = 0\n' | sudo tee /etc/NetworkManager/conf.d/claude-tars-wifi.conf >/dev/null
fi
sudo iw dev wlan0 set power_save off 2>/dev/null || true

# Hardware PWM for the cooling fan (GPIO 13) and the screens' backlight (GPIO 18). Takes
# effect after a reboot.
BOOTCFG=/boot/firmware/config.txt
[ -f "$BOOTCFG" ] || BOOTCFG=/boot/config.txt
PWMLINE="dtoverlay=pwm-2chan,pin=18,func=2,pin2=13,func2=4"
if [ -f "$BOOTCFG" ] && ! grep -q "^$PWMLINE" "$BOOTCFG"; then
  echo "$PWMLINE" | sudo tee -a "$BOOTCFG" >/dev/null
  echo "Added the fan's PWM line to $BOOTCFG: reboot once (sudo reboot) for the fan control."
fi

sudo systemctl daemon-reload
sudo systemctl enable claude-tars
sudo systemctl restart claude-tars      # restart, so new code (and settings) take effect now
sleep 3
systemctl --no-pager --lines=5 status claude-tars || true
echo
echo "TARS now starts at every boot. Control page: http://$(hostname).local:8080"
echo "Useful:  sudo systemctl restart claude-tars    (also pulls the latest code from GitHub)"
echo "         journalctl -u claude-tars -f          (watch its messages; Ctrl+C to stop watching)"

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
# Update the code from GitHub each time he starts, repairing it if a power cut damaged it
# (update-code.sh). The leading "-" means: if there's no internet or it fails, start anyway.
ExecStartPre=-/usr/bin/timeout 300 /bin/sh $DIR/update-code.sh $(dirname "$DIR")
# Then the Pi's system settings from that code ("+" = as root), so a normal update covers
# them too and no SSH step is needed (setup-system.sh).
ExecStartPre=-+/bin/sh $DIR/setup-system.sh $(id -un)
ExecStart=$PY -m tars --config tars.json
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

# The system settings (sudoers rule, Wi-Fi, fan PWM, kept logs). After this, the service runs
# this same script itself each time TARS starts, so updates don't need this step again.
sudo sh "$DIR/setup-system.sh" "$(id -un)"

sudo systemctl daemon-reload
sudo systemctl enable claude-tars
sudo systemctl restart claude-tars      # restart, so new code (and settings) take effect now
sleep 3
systemctl --no-pager --lines=5 status claude-tars || true
echo
echo "TARS now starts at every boot. Control page: http://$(hostname).local:8080"
echo "Useful:  sudo systemctl restart claude-tars    (also pulls the latest code from GitHub)"
echo "         journalctl -u claude-tars -f          (watch its messages; Ctrl+C to stop watching)"

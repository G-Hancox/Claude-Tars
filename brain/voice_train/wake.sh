#!/bin/bash
# Train a robot's wake word ("Hey CASE") on the graphics card, from generated voices, real
# speech and G's own recordings. About an hour the first time; a retrain reuses the examples.
#   wake.sh case [--fresh]
set -e -o pipefail
ROBOT="${1:-case}"; shift || true
ROOT="$HOME/voice-train"; PIPER="$ROOT/piper1-gpl"
WINHOME=$(wslpath "$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')")
[ -d "$PIPER/.venv" ] || { echo "Voice training isn't set up yet: Endurance -> Voice training -> Set up (one time)."; exit 1; }
cd "$PIPER"; . .venv/bin/activate
LOG="$WINHOME/.claude_$ROBOT/wake/train.log"
mkdir -p "$(dirname "$LOG")"
echo "Training \"Hey $(echo "$ROBOT" | tr a-z A-Z)\". Close this window to stop." | tee "$LOG"
PYTHONUNBUFFERED=1 python3 "$(dirname "$0")/wake_train.py" "$WINHOME" "$ROBOT" "$@" 2>&1 | tee -a "$LOG"

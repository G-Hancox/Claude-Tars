#!/bin/bash
# Train (fine-tune) a robot's voice on the clips exported from the voice page.
#   train.sh case [epochs]      (tray: Robots -> Voice training -> "Train CASE's voice")
# Overnight on the graphics card. Close the window to stop; "Export" makes a voice from the
# newest checkpoint any time, and a new Train picks up where this one stopped.
set -e -o pipefail
ROBOT="${1:-case}"; EPOCHS="${2:-auto}"
ROOT="$HOME/voice-train"; PIPER="$ROOT/piper1-gpl"; RUN="$ROOT/$ROBOT"
WINHOME=$(wslpath "$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')")
SRC="$WINHOME/.claude_$ROBOT/voice-training/dataset"
[ -f "$SRC/metadata.csv" ] || { echo "No exported clips at $SRC. Press 'Export for training' on the voice page first."; exit 1; }
[ -d "$PIPER/.venv" ] || { echo "Voice training isn't set up yet: tray -> Voice training -> Set up (one time)."; exit 1; }
echo "== Copying $(wc -l < "$SRC/metadata.csv") clips into WSL (faster to train from) =="
mkdir -p "$RUN/data" "$RUN/cache"
OLD=$( { cat "$RUN/data/metadata.csv" 2>/dev/null; find "$RUN/data/wavs" -type f -printf '%s\n' 2>/dev/null; } | md5sum || true)
rsync -a --delete --checksum "$SRC/" "$RUN/data/" 2>/dev/null || { rm -rf "$RUN/data"; cp -r "$SRC" "$RUN/data"; }
NEW=$( { cat "$RUN/data/metadata.csv" 2>/dev/null; find "$RUN/data/wavs" -type f -printf '%s\n' 2>/dev/null; } | md5sum || true)
# The trainer caches each clip by name: re-cut clips keep their names, so start the cache over.
# A new clip list is a new voice: put the old run's rounds aside (kept, not deleted) and start
# fresh from the starting voice, instead of carrying on from a voice trained on other clips.
if [ "$OLD" != "$NEW" ]; then
  rm -rf "$RUN/cache"; mkdir -p "$RUN/cache"; echo "== Clips changed: cache cleared =="
  if [ -d "$RUN/lightning_logs" ]; then
    KEEP="$ROOT/old-runs/$ROBOT-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$ROOT/old-runs"
    mv "$RUN/lightning_logs" "$KEEP" && echo "== New clips: the last run is kept in $KEEP, starting fresh =="
  fi
fi
cp "$ROOT/base/config.json" "$RUN/config.json"
cd "$PIPER"; . .venv/bin/activate
if [ "$EPOCHS" = auto ]; then
  # Enough rounds for the vocoder to go over the sound about 200 times (150 for a set over 15
  # minutes; Piper warns below ~150):
  # longer clips need more rounds. At least 3000.
  EPOCHS=$(python3 - "$RUN/data" <<'PY'
import os, sys, wave
d = sys.argv[1]
names = [l.split("|")[0] for l in open(os.path.join(d, "metadata.csv"), encoding="utf-8") if l.strip()]
n = []
for x in names:
    try:
        with wave.open(os.path.join(d, "wavs", x + ".wav")) as w:
            n.append(w.getnframes())
    except Exception:
        pass
mean = sum(n) / max(1, len(n))
minutes = sum(n) / 22050 / 60
passes = 200 if minutes < 15 else 150      # a big set gets plenty of steps per round already
print(max(3000, int(passes * mean / 8192 + 0.5) // 100 * 100))
PY
) || EPOCHS=3000
  echo "== $EPOCHS rounds for these clips =="
fi
NAME="en_US-$ROBOT-medium"
RESUME=$(ls -t "$RUN"/lightning_logs/version_*/checkpoints/*.ckpt 2>/dev/null | head -1 || true)
if [ -n "$RESUME" ]; then
  echo "== Carrying on from $RESUME =="; START=(--ckpt_path "$RESUME")
  # A run that already reached its limit would stop at once: give it 1000 more rounds.
  DONE=$(ls "$RUN"/lightning_logs/version_*/checkpoints/ 2>/dev/null | sed -n 's/.*epoch=\([0-9]*\).*/\1/p' | sort -n | tail -1)
  if [ -n "$DONE" ] && [ "$DONE" -ge $((EPOCHS - 1)) ]; then
    EPOCHS=$((DONE + 1001)); echo "== It had finished; going on to $EPOCHS rounds =="
  fi
else
  echo "== Fine-tuning from the starting voice =="; START=(--model.warmstart_ckpt "$ROOT/base/base.ckpt")
fi
# A copy of the output for the Control Center's progress panel (round, time left).
LOG="$WINHOME/.claude_$ROBOT/voice-training/train.log"
echo "Up to $EPOCHS epochs. Watch it: progress below. Close this window to stop." | tee "$LOG"
export PYTHONUNBUFFERED=1
python3 -m piper.train fit \
  --data.voice_name "$NAME" \
  --data.csv_path "$RUN/data/metadata.csv" \
  --data.audio_dir "$RUN/data/wavs" \
  --model.sample_rate 22050 \
  --data.espeak_voice "en-us" \
  --data.cache_dir "$RUN/cache" \
  --data.config_path "$RUN/config.json" \
  --data.batch_size 16 \
  --data.num_workers 4 \
  --data.validation_split 0.05 \
  --trainer.accelerator gpu --trainer.devices 1 \
  --trainer.precision 16-mixed \
  --trainer.max_epochs "$EPOCHS" \
  --trainer.default_root_dir "$RUN" \
  "${START[@]}" 2>&1 | tee -a "$LOG"
bash "$(dirname "$0")/export.sh" "$ROBOT" 2>&1 | tee -a "$LOG"

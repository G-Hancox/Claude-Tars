#!/bin/bash
# Make a voice (.onnx + .onnx.json) from the newest checkpoint, with a sample to listen to,
# into the robot's voice-training\model folder on Windows. Works mid-training too.
set -e
ROBOT="${1:-case}"
ROOT="$HOME/voice-train"; PIPER="$ROOT/piper1-gpl"; RUN="$ROOT/$ROBOT"
WINHOME=$(wslpath "$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')")
OUT="$WINHOME/.claude_$ROBOT/voice-training/model"
CKPT=$(ls -t "$RUN"/lightning_logs/version_*/checkpoints/*.ckpt 2>/dev/null | head -1 || true)
[ -n "$CKPT" ] || { echo "No checkpoint yet: train first."; exit 1; }
cp "$CKPT" "$RUN/export.ckpt"          # it gets renamed while training runs
mkdir -p "$OUT"
NAME="$(echo "$ROBOT" | tr a-z A-Z)"
cd "$PIPER"; . .venv/bin/activate
echo "== Exporting from $(basename "$CKPT") =="
python3 -m piper.train.export_onnx --checkpoint "$RUN/export.ckpt" --output-file "$OUT/$NAME.onnx" 2>/dev/null \
  || python3 -m piper.train.export_onnx "$RUN/export.ckpt" "$OUT/$NAME.onnx"
cp "$RUN/config.json" "$OUT/$NAME.onnx.json"
echo "== A sample to listen to =="
if [ "$ROBOT" = tars ]; then LINE="This is TARS. Humor setting, seventy five percent. Don't make me regret it."
else LINE="This is CASE. TARS has the jokes. I have the patience. Legs first, then me."; fi
echo "$LINE" | python3 -m piper -m "$OUT/$NAME.onnx" -f "$OUT/sample.wav" || echo "(couldn't make the sample)"
echo
echo "Done: $OUT\\$NAME.onnx and sample.wav. Personal use only."

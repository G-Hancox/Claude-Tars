#!/bin/bash
# Train a robot's own mind (a LoRA for his local model) on his saved examples, then make it an
# Ollama model on Windows ("tars-mind"). Overnight on the graphics card; close the window to stop.
#   train.sh tars
# The PC brain then judges it against the stock mind on held-back questions (tars_mind.judge)
# and only switches if it does better.
set -e -o pipefail
ROBOT="${1:-tars}"
ROOT="$HOME/mind-train"
WINHOME=$(wslpath "$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')")
DATA="$WINHOME/.claude_$ROBOT/mind-training"
[ -f "$DATA/train.jsonl" ] || { echo "No training set at $DATA. Press 'Train my own mind' in Endurance (it gathers his examples first)."; exit 1; }
[ -d "$ROOT/.venv" ] || { echo "Mind training isn't set up yet: Endurance -> Set up mind training (one time)."; exit 1; }
echo "== $(wc -l < "$DATA/train.jsonl") examples to learn from =="
. "$ROOT/.venv/bin/activate"
OUT="$ROOT/$ROBOT"
mkdir -p "$OUT"
python3 "$(dirname "$0")/train_mind.py" "$DATA/train.jsonl" "$OUT"
GGUF=$(ls -t "$OUT"/gguf/*.gguf 2>/dev/null | grep -iv mmproj | head -1)
[ -n "$GGUF" ] || { echo "Training finished but no GGUF came out."; exit 1; }
echo "== Handing it to Ollama on Windows as $ROBOT-mind =="
mkdir -p "$DATA/model"
cp "$GGUF" "$DATA/model/$ROBOT-mind.gguf"
printf 'FROM ./%s\nPARAMETER temperature 0.7\n' "$ROBOT-mind.gguf" > "$DATA/model/Modelfile"
( cd "$DATA/model" && ollama.exe create "$ROBOT-mind" -f Modelfile )
date -Is > "$DATA/model/trained-at"
echo
echo "Done: $ROBOT-mind is in Ollama. The PC brain judges it against his stock mind tonight"
echo "(or press 'Judge it now' in Endurance) and only switches if it does better."

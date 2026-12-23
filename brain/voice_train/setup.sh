#!/bin/bash
# One-time setup for training a robot's voice, inside WSL (Ubuntu) on G's PC, on the graphics
# card. Run from the tray: Robots -> Voice training -> "Set up voice training (one time)".
# Safe to run again: it skips what's already done.
set -e
ROOT="$HOME/voice-train"
PIPER="$ROOT/piper1-gpl"
mkdir -p "$ROOT"
echo "== System packages (asks for your WSL password once) =="
sudo apt-get update -qq
sudo apt-get install -y -qq python3-dev python3-venv build-essential cmake ninja-build git wget curl \
     espeak-ng libespeak-ng-dev
echo "== Piper (the trainer) =="
if [ ! -d "$PIPER/.git" ]; then
  git clone https://github.com/OHF-Voice/piper1-gpl.git "$PIPER"
else
  git -C "$PIPER" checkout -q -- . 2>/dev/null || true
  git -C "$PIPER" pull -q --ff-only || true
fi
cd "$PIPER"
# PyTorch on Python 3.14 has no TorchScript (torch.jit.script). In Piper it's only a speed-up
# decorator, so comment it out.
grep -rl '@torch.jit.script' src | xargs -r sed -i 's/^\(\s*\)@torch\.jit\.script/\1# removed for Python 3.14: torch.jit.script/'
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -q --upgrade pip wheel setuptools scikit-build scikit-build-core cython
echo "   (big download: PyTorch and friends, a few GB. Can sit for 10+ minutes.)"
python3 -m pip install -e '.[train]'
python3 -m pip install -q tensorboard
[ -x ./build_monotonic_align.sh ] && ./build_monotonic_align.sh
python3 setup.py build_ext --inplace
echo "== Graphics card check =="
python3 - <<'PY'
import torch
ok = torch.cuda.is_available()
print("CUDA:", ok, torch.cuda.get_device_name(0) if ok else "(not found: training would be very slow)")
PY
echo "== Starting voice to fine-tune from (en_US lessac, medium) =="
BASE="$ROOT/base"
mkdir -p "$BASE"
if ! ls "$BASE"/*.ckpt >/dev/null 2>&1; then
  API="https://huggingface.co/api/datasets/rhasspy/piper-checkpoints/tree/main/en/en_US/lessac/medium"
  CKPT=$(curl -s "$API" | python3 -c "import sys,json; print(next(f['path'] for f in json.load(sys.stdin) if f['path'].endswith('.ckpt')))")
  URL="https://huggingface.co/datasets/rhasspy/piper-checkpoints/resolve/main"
  wget -q --show-progress -O "$BASE/base.ckpt" "$URL/${CKPT// /%20}"
  wget -q -O "$BASE/config.json" "$URL/en/en_US/lessac/medium/config.json"
fi
echo
echo "Voice training is set up. Next: tray -> Robots -> Voice training -> Train."

#!/bin/bash
# One-time setup for training a robot's own mind, inside WSL (Ubuntu) on G's PC, on the
# graphics card. Run from Endurance (Voice training page -> "Set up mind training (one time)").
# Safe to run again: it skips what's already done. Downloads a few GB (PyTorch, Unsloth).
set -e
ROOT="$HOME/mind-train"
mkdir -p "$ROOT"
echo "== System packages (asks for your WSL password once) =="
sudo apt-get update -qq
sudo apt-get install -y -qq python3-dev python3-venv build-essential cmake git curl
cd "$ROOT"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -q --upgrade pip wheel setuptools
echo "   (big download: PyTorch, Unsloth and friends, a few GB. Can sit for 10+ minutes.)"
python3 -m pip install -q unsloth
echo "== Graphics card check =="
python3 - <<'PY'
import torch
ok = torch.cuda.is_available()
if ok:
    p = torch.cuda.get_device_properties(0)
    print(f"CUDA: True, {p.name}, {p.total_memory / 2**30:.0f} GB")
else:
    print("CUDA: not found. Training his mind needs the graphics card; it won't run without it.")
PY
echo
echo "Mind training is set up. When he has enough examples: Endurance -> Train my own mind."

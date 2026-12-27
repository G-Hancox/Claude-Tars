# Training a robot's voice

Fine-tunes a Piper voice on the clips you exported from the voice page, on your PC's graphics
card, inside WSL (Windows' built-in Linux). All from the tray: Robots → Voice training.

1. **Once:** if WSL isn't installed, open PowerShell as administrator, run `wsl --install`,
   restart, and pick a username and password when Ubuntu opens. Then **Set up voice training
   (one time)**: installs [Piper's trainer](https://github.com/OHF-Voice/piper1-gpl), checks the
   graphics card, and downloads the voice it starts from (en_US lessac, medium).
2. **Train CASE's voice (overnight)**: copies the exported clips into WSL and fine-tunes, up to
   1,500 epochs (`train.sh case 2000` for more). Close the window to stop; training again carries
   on from where it stopped.
3. **Make CASE's voice from training so far**: any time, even mid-training. Writes `CASE.onnx`,
   `CASE.onnx.json` and `sample.wav` to `.claude_case\voice-training\model`. Listen to the sample;
   if it still sounds rough, train longer.

The same works for TARS (`.claude_tars\voice-training`), if his voice is ever retrained.

Personal use only: a voice trained on a real actor stays on your robot.


While it trains, train.sh keeps a copy of its output in `.claude_<robot>\voice-training\train.log`; the Control Center reads it for the round, time left and finish time.

## Wake word ("Hey CASE")

`wake.sh case` trains a robot's own wake word (Endurance → Wake word → Train). It makes thousands
of examples of the phrase with every Piper voice it finds (the robots' trained voices, the PC
voice, and Piper's 900-speaker LibriTTS voice, downloaded once into `~/voice-train/wake-voices`),
adds sound-alikes, half-phrases, "Hey TARS", real speech from the voice-training clips and noise
as "not it", mixes in G's own recordings (only their sound features, `wake/mine.npz`), and trains
a small network on the same 62x39 features the Pi's detector uses. Output: `hey_case.onnx`,
`hey_case_meta.json` (with the threshold it picked) and `report.txt` in `.claude_case\wake\`.
The examples are cached in `~/voice-train/wake-case-data.npz`; `--fresh` makes new ones.

## His own mind (brain/mind_train)

Same idea for his local mind: `mind_train/setup.sh` once (a few GB), then `train.sh tars` trains
a LoRA for Gemma 4 12B on his saved examples (gathered by Endurance's "Train my own mind" into
`.claude_tars/mind-training/`), makes a GGUF and runs `ollama create tars-mind`. The brain judges
it the next night and only uses it if it beats the stock mind. Overnight on the 4070; games stutter.

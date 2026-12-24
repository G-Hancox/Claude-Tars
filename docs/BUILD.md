# Build your own Claude TARS

From an empty desk to a TARS who talks, looks, learns and (once his legs are in) walks. Work
through it in order. Each step links to the detailed page for that part.

The body is the community's **TARS-AI V3** design (no-arm version), built on Charlie Diaz's
original miniature TARS. What's different here is the brain: two minds, memory, learning and a
personality of his own, running on your PC. A few hardware changes come with it (twin
screens with sensors built into the lid, a temperature-controlled fan), all covered below.

## What you need

- **A 3D printer and PETG.** Everything here was printed in PETG on an Anycubic Mega X
  (300 x 300 mm bed).
- **The parts on the [shop list](parts-list.md):** Raspberry Pi 4 (2 GB is enough), camera,
  USB sound card with speaker and mic, PCA9685 servo board, 4× MG996R servos, the two
  converters, the battery, and the optional sensors, screens and fan.
- **A Windows PC that stays on** while you want him running. For his own mind, an NVIDIA
  graphics card with about 12 GB of memory (built on an RTX 4070) runs Gemma 12B well. With
  less, pick a smaller model (step 6), or turn his own mind off and let Claude answer
  everything.
- **A Claude plan with Claude Code** (Pro or Max). He uses your normal subscription, so
  there's no separate API bill. Everything his own mind handles is free.
- **Time.** Printing takes days. The software setup is an evening.

## 1. Print

- The print list, in order, is in [`cad/tars/README.md`](../cad/tars/README.md). Print the
  **no-arm** leg parts.
- Settings and fit tolerances for PETG are in [`cad/PRINTING.md`](../cad/PRINTING.md). Print
  the calibration tool first.
- **Our parts.** Print the twin-screen upper lid from [`cad/screens/`](../cad/screens/README.md)
  instead of `upper_lid_5inch.stl`. It holds the two 2.4" screens and all three sensors. Wait
  until the screens arrive and measure their glass thickness first.
- **Don't print** `cad/sensors/lower_lid_sensors.stl` (the old sensor layout: the battery
  straps on there) or the 5" screen support. Use the original lower lid.

## 2. Assemble

Follow the TARS-AI V3 build guide: [their wiki](https://github.com/TARS-AI-Community/TARS-AI/wiki/V3),
or the [backup copy here](tars-v3-guide.md). The differences:

- **Before connecting any servo, set the XL4015 buck converter to 6.2 V** with a meter, with
  nothing on its output.
- Where the guide runs `app-servotester.py` to fit the servo horns, use this repo's software
  instead ([pi/README: fitting the servo horns](../pi/README.md#fitting-the-servo-horns-guide-torso-steps-78)).
- The servo board mounts on its support with 2 of the small self-tapping screws that come with
  the MG996Rs; the M3×5 screws hold the support to the chassis.
- The tilt sensor (MPU-6050) can face any way: hot-glue it in the torso. Calibration records
  which way is up.
- Never run the battery and a plug-in supply into him at the same time.

## 3. Wire

All of it is on one page with pictures: **[docs/wiring.html](wiring.html)**. It covers the
power side, the I2C sensors, the screens, the fan, and a map of every Pi pin. Short version:

- Battery → rocker switch → the XL4015 (6.2 V, servos) and the 12 V-to-5 V USB converter (Pi).
- The servo board and all the sensors share the Pi's 3.3 V (pin 1), SDA (pin 3), SCL (pin 5)
  and ground. They're addresses on one bus, so daisy-chaining is fine. The floor sensor's
  XSHUT goes to GPIO 17 (pin 11).
- Fan: red to pin 4, black to pin 34, blue (PWM) to pin 33.

## 4. Set up the Pi

The full steps are in **[pi/README.md](../pi/README.md#setup-on-the-pi)**. In short:

1. Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager. In its settings, set the
   hostname to `tars` (`case` for CASE), your Wi-Fi, a username, and SSH on.
2. Over SSH: turn on I2C, install the packages, clone this repo, and copy
   `tars.example.json` to `tars.json`. Set the sound card in `tars.json`.
3. Download the TARS voice (`python3 -m tars.voice download`) and test it.
4. Run **`sh install-service.sh`** once. From then on he starts at every power-on, updates
   himself from GitHub as he starts, and applies his own system settings. You won't need SSH
   for updates again.
5. Open `http://tars.local:8080` on your phone. That's his control page.

## 5. Set up the PC

1. Install **Python 3.10 or newer** (tick "Add to PATH") and **Git**.
2. Install **[Claude Code](https://code.claude.com/docs)** and sign in with your Claude
   account once (run `claude` in a terminal).
3. Get this repo onto the PC (`git clone https://github.com/G-Hancox/Claude-Tars.git`, or
   download the ZIP) and, in the `brain` folder:
   ```
   pip install -r requirements.txt
   ```
4. **His own mind:** install [Ollama](https://ollama.com) (it starts with Windows), then:
   ```
   ollama pull gemma4:12b-it-qat
   ```
   For a smaller card, pull a smaller model and set `"local_model"` in
   `%USERPROFILE%\.claude_tars\settings.json`. Set `"local_brain": false` to skip it.
5. Double-click **`Run TARS always.bat`** in the `brain` folder. That installs him to start
   with Windows, puts his icon in the tray, and starts him now. When his body is switched on,
   he says hello and his chat window opens.
6. If the PC can't find `tars.local`, set `TARS_URL` (for example `http://192.168.1.50:8080`)
   in the Windows environment variables, then sign out of Windows and back in.

More on the PC side, the tray, the chat window and every setting: [brain/README.md](../brain/README.md).

## 6. Make him yours

He starts with an empty notebook and diary, the stock filler lines, the TARS voice and stock
settings. Everything personal (what he remembers about you, his lessons, who he knows, his
sound effects) builds up on your PC as you talk to him. **[HOW-THEY-THINK.md](HOW-THEY-THINK.md)**
explains each piece and how to set up the optional ones:

- Teach him your voice and face (and family's, with their OK): the tray's **People** menu.
- Add sound effects: drop WAV or MP3 files into `%USERPROFILE%\.claude_tars\sounds`.
- Set his honesty and humor: "Hey TARS, set humor to 75 percent".
- Leave idle moments on and let him find his own routine.

## 7. Keeping him up to date

**Update everything now (PC and TARS)** in the tray updates the PC brain and restarts his body,
which pulls its own update as it starts. Updates never touch his memory, which lives in
`%USERPROFILE%\.claude_tars`, not in the code folder. [CHANGELOG.md](../CHANGELOG.md) says what
each update changed.

## 8. Add CASE (optional)

CASE is a second robot with his own mind, notebook, diary, lessons and personality (the
quieter, earnest one). His brain runs on the same PC; his body is a second Pi built the same
way, with hostname `case`.

- In the tray, **Robots → CASE** starts his brain. His memory lives in
  `%USERPROFILE%\.claude_case`.
- The chat window then has **TARS, CASE, Both and Live** chats, and his panel on the right.
  Name one of them in the group chat to have only him answer; "you two" or "y'all" gets both,
  TARS first.
- His body's address is `"case_url"` in `settings.json` (default `http://case.local:8080`).
  With no body yet, he can still chat in the window.
- His voice: trained the same way as TARS's (voice training, personal use only). It sounds
  right as it is; no tin-can effect needed.
- On his Pi, start from `pi/case.example.json` instead of `tars.example.json`
  (`cp case.example.json tars.json`): his wake reply is just "Yes?" in an even voice, and his
  screens show CASE. His screen colour is `screens_color`; it's the film's cyan to start.
  Calibrate his legs from Endurance's Leg calibration page with CASE picked.
- His wake word is "Hey CASE", trained on your PC: Endurance → Voice training → **Wake word**.
  Record yourself saying it (and something else) about 30 times each through TARS's mic, press
  **Train Hey CASE** (about an hour on the graphics card; it makes thousands of examples in other
  voices too), then **Put on CASE's body**. Until it's there, his Pi falls back to "Hey TARS".
- He has almost no filler lines on purpose: nothing at first, "Still on it." and the like once
  an answer runs past 12 s.

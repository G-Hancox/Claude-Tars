# brain/ — runs on your PC

This connects Claude to TARS using **Claude Code on your existing subscription**, so
there's no separate API bill. It gives Claude these tools:

| Tool | What it does |
|---|---|
| `look` | Takes a photo through TARS's camera |
| `move` | Does a move (step, turn, bow, laugh...) and waits for it to finish |
| `list_moves` | Lists the moves with a line about each |
| `stop` | Cuts a move short; TARS eases back to standing |
| `say` | Speaks through TARS's speaker (with an emotion, in the TARS voice) and puts the words on its screen |
| `show` | Puts text on TARS's front screen without speaking |
| `personality` | Reads or switches the mode (Claude or TARS) and TARS's honesty/humor settings |
| `remember`, `recall`, `forget` | Notes that last between conversations (see below) |
| `listen` | Records TARS's mics and turns the speech into text (on this PC) |

> In daily use on the real TARS head: both minds, "Hey TARS", the chat window, the tray, memory
> and learning. The walking moves run in simulation until his legs are fitted. For the whole
> build in order, see [docs/BUILD.md](../docs/BUILD.md); for how his minds, memory and learning
> work, see [docs/HOW-THEY-THINK.md](../docs/HOW-THEY-THINK.md).

His own mind (a free model on this PC through Ollama) answers everyday talk first and uses
these same tools itself; Claude takes what it hands over. The tools above are the Claude side's
list; his own mind has the same ones except walking and the web.

## What to expect

- **It's slow, on purpose.** Claude looks, thinks for a few seconds, takes a step or a turn,
  and looks again. TARS itself walks slowly, so that's a good match.
- **It uses your Claude plan.** Every `look` sends a photo, which costs more of your usage
  than text does. A long exploring session will eat into your weekly cap.
- **Claude Code asks permission** the first time it uses each tool. You can allow them for
  the session.

## Setup

1. Install [Claude Code](https://code.claude.com/docs) and sign in once (`claude` in a
   terminal), plus Python 3.10 or newer (tick "Add to PATH") and Git.
2. In this folder:
   ```bash
   pip install -r requirements.txt
   ```
   `faster-whisper` downloads a speech model the first time it's used.
3. His own mind: install [Ollama](https://ollama.com) and pull the model:
   ```bash
   ollama pull gemma4:12b-it-qat
   ```
   Another model works too: set `"local_model"` in `%USERPROFILE%\.claude_tars\settings.json`.
   `"local_brain": false` turns it off (Claude answers everything).
4. Tell it where TARS is. The default is `http://tars.local:8080`, which works if you named
   the Pi `tars` when you set up its SD card. Otherwise set `TARS_URL` in the Windows
   environment variables, for example `http://192.168.1.50:8080`.
5. Double-click **`Run TARS always.bat`**. He then runs in the background whenever the PC is
   on, with his icon in the tray, and says hello when his body is switched on.

To check the connection by hand: `python tars_mcp.py --check`. The old way, Claude Code in a
console with his tools, is still there for fixing things: start `claude` from this folder.

In that console, if the tools don't show up, type `/mcp` to see the server's status. On
Mac or Linux, change `"command": "python"` to `"python3"` in `.mcp.json`.

## CASE

CASE, the second robot, runs from the same code with `TARS_ROBOT=case`: his own folder
(`%USERPROFILE%\.claude_case`), notebook, diary, lessons, chat port and character. Tick
**Robots → CASE** in the tray to start his brain; "Talk to CASE" opens the shared chat window.
His body's address is `"case_url"` in `settings.json`. More in
[docs/HOW-THEY-THINK.md](../docs/HOW-THEY-THINK.md#chats-and-knowing-whos-who).

## Hands-free: "Hey TARS"

**Double-click `Start TARS voice.bat`** and leave the window open. Then just say
**"Hey TARS"**, wait for the beep, and talk. TARS answers out loud. You can also type
questions into **Ask something** on the phone page.

Needs speech-to-text on this PC, once: `pip install faster-whisper` (it downloads a
~150 MB speech model the first time).

Things it handles instantly, without asking Claude:

| Say | What happens |
|---|---|
| "Stop" / "Freeze" | Stops moving right away |
| "TARS mode" / "Claude mode" | Switches personality (also a button on the phone page) |
| "Set humor to 60" / "Set honesty to 95" | Changes TARS's settings (shown on its screen) |
| "New conversation" / "Start over" | Forgets the conversation so far |

**The two modes.** In **Claude mode** you're talking to Claude, as itself. In **TARS mode**
it's still Claude underneath, playing TARS: dry, deadpan, short answers.

**The dials** work in both modes (lighter in Claude mode, full strength as TARS):

| Humor | Style |
|---|---|
| 0–10 | No jokes |
| 11–35 | Very dry, rare remarks |
| 36–60 | Deadpan wit now and then |
| 61–80 | Regular dry jokes, gentle teasing (default 75) |
| 81–94 | Sardonic, mischievous, running gags |
| 95–100 | Fully twisted: dark, absurd, mock-sinister robot humor |

Honesty sets **bluntness**, from diplomatic to blunt (default 90). At every level it tells
the truth. At any humor level it stays kind: no cruel jokes, and none when someone is
upset or asking about safety. The screen's title shows which mode is on. Switching starts a fresh
conversation.

**How it works:** each question runs `claude -p` in this folder with TARS's tools, and
answers stay in one conversation until you pause for 10 minutes. Voice turns are locked
down: they can look, move, show things on the screen and search the web, but can't read
or change files or run commands on this PC (anyone in the room can talk to TARS).
Every question uses your Claude plan, and answers take a few seconds.

## Updating (automatic)

**Start TARS.bat** and **Start TARS voice.bat** check GitHub each time and update the code
first if there's anything new, then start. No internet? He starts with what's here.
**Update TARS.bat** (or **Update everything now** in the tray) updates both now: the PC, in a
small window with a progress bar (and the background brain restarts on the new code), then
TARS's body, which restarts and pulls its update (about a minute; skipped if he's off). Updates never touch his notebook, diary or idle
settings, which live in `%USERPROFILE%\.claude_tars`. To stop automatic updates, create an
empty file named `no-auto-update` in that folder.

The Pi pulls from GitHub every time his program starts (power-on, **Update TARS's body** in
the tray, or `sudo systemctl restart claude-tars`).

## The tray icon

When he's running always, TARS has an icon in the Windows tray (click the ^ by the clock).
Its little light shows how he is: **green** awake, **blue** asleep, **grey** switched off.
Click it for his controls:

- **Talk to TARS** (opens the chat window), **Endurance** (all of this as a window) and **Open the phone page**
- **Sleep** / **Wake up**, **Update TARS's body** (restarts him; he pulls his update as he starts), **Shut TARS down...**
- **Idle moments** on/off, **Open the chat when he's switched on** on/off, **Tidy his memory now**
- **Update everything now (PC and TARS)**, **Restart the PC brain**, **Open the log**, **Open his memory folder**
- **Quit until next login**

When you switch his body on, the chat window opens on the PC by itself (only one: if it's
already open, it isn't opened again). He's already said hello out loud, so the window just
waits for you to type. Untick it in the tray menu if you'd rather it didn't.

The first time, it installs the small `pystray` package for itself. To keep the icon visible
all the time, drag it from the ^ area down onto the taskbar.

## Voices on the PC's speakers

When a robot's body is off (or, for CASE, not built yet), he talks through the PC's own speakers
instead, in his own voice: his trained voice if voice training has made one, otherwise the
TARS-AI community voice (TARS) or a stock Piper voice (CASE), downloaded the first time. The
piper-tts package installs itself the first time too. Once his body answers again, it takes
over. The chat window's VOICE line says where he's talking (BODY, PC SPEAKERS, MUTED).

**MUTE** next to each robot's name is a quick mute, for a phone call say: no sound from the PC
or his body, while the chat still shows everything (his body's screen too). **Voices on the PC**
in Endurance turns the PC speakers off altogether. Interrupt stops him mid-sentence.

## His voice on his body

Once voice training has made a voice, Endurance's training panel (or tray → Robots →
Voice training) can play the same line in his current voice and the trained one, then **Use
trained on body**: the voice is sent to the Pi (about a minute over Wi-Fi), he switches and
restarts. His community voice stays on the Pi, so **Back to current** is one click.

## Endurance (the Control Center)

Everything in the tray menu, as a proper app window in the chat window's style: both robots'
status, power for TARS and CASE (CASE's body buttons wake up once he has a Pi), voice training
with live progress (round, time left, done-by time), the behavior switches, people (relearn,
rename, forget, learn someone new) and maintenance. Risky buttons ask first, in the window.

Open it from **Endurance** in the tray, the **⚙ Endurance** button in the chat window, or
the **Endurance** shortcut (Start menu and desktop, with the TARS icon; made the first time
the brain starts, and swapped in for the old "TARS Control" ones). The shortcut starts the brain first if it isn't running. Closing the window
only closes the window: the tray, the brain and the robots keep running. It's served by the
tray's own process on this PC only (http://127.0.0.1:47830), so it keeps working while the
brain restarts.

**Voice tuner:** sliders under the voice panel for the trained voice (overdrive, pace, flow,
sentence gaps, room). Play tries them on the PC; Save keeps them beside the voice, and Use
trained on body takes them to the Pi.

**Update nudge:** the tray checks GitHub every two hours and says once when new code is ready.

**Thinking sounds:** after training, **Find thinking sounds** in the voice panel cuts his real
"hmm", "um" and "uh" out of his recordings (see `tars_hesitations.py`), so a written "Hmm" is
heard as the sound, not read as a word.

Behind the cards it draws its own black hole. To use a picture of your own instead, save it
as `backdrop.jpg` (or .png/.webp) in `.claude_tars`. It stays on this PC and never goes in the repo.

## The chat window

TARS has his own chat window now, instead of the Claude Code console. It opens when he's
switched on, from "Start TARS.bat", and from "Talk to TARS" in the tray. It's a small page the
background brain serves on this PC only (http://127.0.0.1:47812), shown in an Edge app window.

- **Left:** his last look (the camera's off until he or you take a picture; **Snap** takes one), his readouts (mode, humor, honesty, the sensors once fitted, when his
  next idle moment is due) and buttons: Look (ask him what he sees), Snap, Sleep/Wake, mode, New chat, Stop, Shut down
  (it asks first).
- **Right:** today's conversation, which is also the transcript: what he says (orange), what
  you say by typing or out loud (blue), idle moments with his reasons, and power on/off.
- **Chats:** tabs at the top, like group chats on a phone. **TARS** is just you and him;
  **Live** is everything said out loud. With CASE switched on there's also **CASE** (just you
  and him) and **Both** (the group chat: a name at the start means only he answers, "you two"
  or "y'all" means both, TARS first). Each robot keeps each chat's conversation separate and
  is shown its recent lines, the other robot's too. A red count shows new messages elsewhere.
  In Both they can talk to each other for as long as they like on their own minds (Claude
  answers at most 6 of those turns), or until one has nothing to add;
  **Interrupt** above the box stops them. Each robot has his own thinking bubble.
- **CASE's column** on the right, when he's on: a teal mirror of TARS's, with his own buttons.
- **Typing** in a chat goes to him and he answers out loud too.
  **Mic** has him listen through his own microphone for 7 seconds.
- **Body off:** you can still type; the PC answers in the window, without a voice.

The old Claude Code chat is still there for fixing things: "Classic chat (Claude Code)" in the
tray, or `python tars_start.py chat-classic`.

## The transcript

Everything TARS says or shows, what's said to him (by voice or the phone page), why he chose
what he did in idle moments, his overnight tidy, and when he's switched on or off, one line
each with the time, in `%USERPROFILE%\.claude_tars\transcripts\<date>.txt`. The Pi records
every spoken line wherever it came from, so the chat window's lines, fillers and a fall all
show up. **Show transcript** in the tray opens a live window onto today's; it also opens by
itself when he's switched on (untick it in `settings.json` if you'd rather not). The
background brain has to be running for lines to be recorded.

## Dreaming: the nightly memory tidy

Once a night, around 3 AM, TARS tidies his own memory, the way people sort theirs in sleep.
It runs on the PC, so his body can stay switched off. If anything new went into his notebook
or diary that day, he reads both back and writes a tidier version: the last week's diary word
for word, older days boiled down to a line (a line a week once they're over a month old),
duplicate and out-of-date notes merged. Then he writes a diary line saying what he tidied.

- **Nothing is lost.** Every raw diary line is kept in `%USERPROFILE%\.claude_tars\diary-archive`
  (one file a month), and the notebook is copied to `backups` before each tidy (the last 30 kept).
- **Safe:** if a tidy would drop more than half his notes, change the last week, or comes back
  garbled, the originals stay and it's logged.
- **Missed a night?** If the PC was off at 3 AM, he catches up the next time he starts.
- **One Claude call a night**, and only on days something happened.
- **Try it now:** `python tars_start.py dream`

## Sleep mode

To save power while he's switched on, TARS dozes: camera off, screen dark, servos limp. The
Pi and the microphone stay on, since something has to listen for the wake word.

- **Falls asleep by himself** after 30 minutes with nobody using him (`sleep_after_minutes`
  in the Pi's `tars.json`; 0 = never), or when told: "Hey TARS, go to sleep", or **Sleep** on
  the phone page.
- **Wakes up** on "Hey TARS", or when anyone uses him: the phone page, a look, a move. Then he
  carries on with whatever you asked.
- **Idle moments** leave him asleep. They pick up again once he's awake.

## Filler words while he thinks

In the voice program, if Claude hasn't answered within about 2 seconds, TARS says a short
filler ("Stand by.", "Hmm, let me think."), and a second one if it's taking a long time. When
Claude reaches for the camera or the web, he says so ("Taking a look.", "Checking."). Quick
answers get no filler. The lines fit his mode, the drier ones come in when the humor setting is
up, and he never says the same one twice in a row. **They're his:** he can list them and add or
retire his own whenever he likes (in conversation or in an idle moment), kept in
`%USERPROFILE%\.claude_tars\fillers.json`. You can edit that file too. They don't use your Claude plan, and the Pi keeps short lines ready so they play
at once.

## Idle moments: TARS on his own

Every so often, with nobody talking to him, TARS wakes up, takes one look through his camera,
and does one thing: says something, puts something on his screen, or nothing at all. Nobody
gives him a topic. It's there to see what he picks when nobody's asking.

- **Always on.** Nothing to switch on. If you ever need quiet, "Hey TARS, idle moments off"
  mutes them ("on" brings them back).
- **Only while the voice program runs** (`Start TARS voice.bat`).
- **When:** after a random wait, picked again after every idle moment (45 minutes to 3 hours to
  start with). Never in quiet hours (9 PM to 8 AM), never while he's listening, talking or
  moving, and never within 10 minutes of anyone using him. If he's busy when one comes due,
  he looks again 10 to 20 minutes later.
- **At most 6 a day.** Each one is a Claude call on your plan. If Claude says you're at your
  limit, he skips it and backs off for a few hours.
- **No walking.** He can only talk or use the screen (or neither). Showing something is only
  offered once the screen is fitted.
- **Settings:** `%USERPROFILE%\.claude_tars\idle.json`. Edit it with Notepad; changes take effect
  within half a minute. `min_minutes`, `max_minutes`, `quiet_start`, `quiet_end`, `max_per_day`,
  `recent_use_minutes`, and `model` (blank uses Claude Code's default).
- **Log:** `%USERPROFILE%\.claude_tars\idle-log.txt`, one line each: the time, what he chose and
  why, including when he chose nothing. Photos aren't kept. He's shown his last few lines so he
  doesn't repeat himself.
- **Try one now** (ignores the switch, the timer, quiet hours and the daily cap):

  ```
  python tars_voice.py --idle-now
  ```

Both files live in your user folder, not here, so downloading a new ZIP doesn't wipe them.

## Memory: his notebook and his diary

TARS keeps two plain-text files, his own, in your user folder (so a new ZIP doesn't wipe them):

- `%USERPROFILE%\.claude_tars\memory.md`: **the notebook**, short facts worth knowing next
  time (unfinished jobs, the house, who's who, how you like him to act).
- `%USERPROFILE%\.claude_tars\diary.md`: **the diary**, a line or two at a time about what
  happened, in his own words.

He writes both on his own, in Claude mode and TARS mode alike: it's one memory. When a voice
conversation goes quiet for 10 minutes, he writes a diary line about it (only for real
conversations of two or more exchanges, since that's an extra Claude call). Idle moments can
write to both too. Each conversation starts with his notes and his latest diary entries;
older entries he can search with read_diary().

Open either file in Notepad to read, fix or delete anything. If you had an older
`brain\memory.md`, it moves into the user folder by itself the first time he starts, as long
as it's in the brain folder you run from.

## Try it with no robot

On the PC, in one window: `cd pi` then `python -m tars --mock`.
In another: `set TARS_URL=http://127.0.0.1:8080`, `cd brain`, `claude`.
Claude will "see" a test pattern and walk a TARS that isn't there. Open
`http://localhost:8080` to watch its moves on the control page.

## Files

- `tars_mcp.py` — the tools (an MCP server that Claude Code starts by itself)
- `tars_voice.py` — the hands-free "Hey TARS" program (`Start TARS voice.bat`)
- `tars_start.py` — what the .bat files run: updates the code, then starts him
- `tars_fillers.py` — the filler lines he says while Claude thinks
- `tars_update_window.py` — the update window with its progress bar
- `tars_transcript.py`, `tars_transcript_window.py` — the transcript and its live window
- `tars_tray.py` — the tray icon and the background brain's supervisor
- `tars_control.py` — the Endurance window (`chat_ui/control.html`)
- `tars_dream.py` — the nightly memory tidy
- `tars_idle.py` — idle moments: TARS doing one thing on his own now and then
- `tars_memory.py` — his notebook (`memory.md`) and diary (`diary.md`)
- `tars_client.py` — plain Python wrapper around TARS's web API
- `.mcp.json` — tells Claude Code how to start the tools
- `CLAUDE.md` — moving and talking rules Claude reads when started in this folder

## Tests

```bash
python -m unittest discover -s tests
```

## Builder access (letting Claude in)

Endurance → **Builder** lets the Claude in G's claude.ai chat (the one who writes this code)
into the robots for 15 minutes to 2 hours. While it's open he can read both chats and their
settings, message either robot (his messages are marked as from "Claude, the builder", not G)
and change a short list of Endurance settings; the robots' own settings he changes by asking
them, and they repeat it back with "Confirmed." G can also open it from that chat ("you've got
30 minutes"): Claude asks through the folder, and a tray notice says it's open.

It works through a mailbox in `.claude_tars/builder/` (`open-request.json`, `inbox/`,
`outbox/`, `log.txt`), since Claude reaches the PC through connected folders, not the network.
It's shut after every restart or update, shuts itself when time's up, and **Close now** shuts
it straight away. Everything he does is logged and shown on the card. Code: `tars_builder.py`.

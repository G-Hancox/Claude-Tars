# How they think, remember and learn

TARS (and CASE) are more than a voice on a speaker. Each has two minds, a memory that lasts, a
set of lessons he rewrites himself, and a life between conversations. Their personalities come
partly from how they're set up and partly from what they've lived through with you. This page
explains each piece: what it does, where it's kept, and how a new robot starts his own.

Everything here runs on your PC. Nothing personal goes to GitHub, and no photos or voice
recordings are ever kept.

## Two minds

| | His own mind | Claude |
|---|---|---|
| What | A free model on your PC through Ollama (Gemma 4 12B by default) | Claude, through Claude Code on your Claude plan |
| Answers | Everyday talk, first, every time | Anything his own mind hands over, plus web searches, walking moves and shutting down |
| Tools | Looks, short video clips, sensors, self-check, settings, notes, people, pronunciations | All of those, plus the web |
| Cost | Free | Uses your plan's usage |

- **His own mind goes first.** If a question needs Claude, or his own mind isn't sure, it
  hands over. It's checked for making things up: if it says it did something without actually
  using the tool, it gets one more try, then Claude answers instead.
- **Claude is the backup the other way too.** If Claude can't answer (usage limit, no
  internet, timed out), his own mind answers rather than going quiet.
- **Same person, either mind.** Both get the same character, settings, notebook, lessons and
  the last few exchanges, so the conversation carries on whichever one answers. The chat
  window's MIND line shows which one is talking, and TODAY counts them.
- **Gaming mode** frees the graphics card for games: Claude answers everything until "normal
  mode".

## Personality

- **Character.** In TARS mode he plays TARS: deadpan, dry, economical, ex-military, quietly
  loyal, in his own words (never quoting the film). CASE is the quiet one: earnest, steady,
  practical, with dry understated humor, and he lets TARS have the sarcasm. "Claude mode"
  drops the character. Their instructions are [`brain/CLAUDE.md`](../brain/CLAUDE.md) and the
  character text in [`brain/tars_robot.py`](../brain/tars_robot.py).
- **A base personality, and who he's becoming.** Each robot has a fixed base (core traits,
  how he talks, his humor, what he cares about, how he is with G and with the other robot, and
  a few things he never does). On top of it he keeps his own short list of how he's changed,
  in his own words, added when he chooses (`becoming()`): it bends the base, never replaces
  it. G sees both lists on the robots' cards in Endurance and can drop any item.
- **Honesty and humor dials**, like the film: "set humor to 75 percent". Turn humor to 80 or
  more and he tells a darker joke straight away.
- **His voice is his to tune.** He picks a mood voice for his fillers, his replies and his
  "Yes?". He sets his own speaking speeds and volume, gets one [beat] pause per reply for
  comic timing, and says angry or surprised lines a little louder.
- **Filler lines are his.** What he says while he thinks starts as a stock list he can change
  himself. TARS's get drier and darker the longer a wait runs (4, 12, 25 and 45 s); CASE says
  nothing at first and only a few plain words if it runs long.

All of it lives in his own files (below), so two robots built from this repo end up
different.

## Memory

- **Notebook** (`memory.md`): facts worth keeping, about you, the house, the build and
  himself. He writes it himself (remember, recall, forget), and you can edit it. Both minds
  read it before every reply.
- **Diary** (`diary.md`): a line after each conversation and idle moment, in his own words.
  Older entries move to `diary-archive/`.
- **Wondering list** (`wonders.json`): questions he's curious about, each rated 1–10. He asks
  about the urgent ones when the moment's right; the chat window shows the list.
- **Seen notes** (`looks.json`): what he's noticed when looking around.
- **Transcripts** (`transcripts/`): everything said, one file a day. The chat window is built
  from them.
- **Long memory** (`search_memory`): searches all of the above at once, every conversation,
  the whole diary and the notebook, by words (BM25 keyword scoring) and by meaning (vectors
  from Ollama's `nomic-embed-text`, kept in `recall-index.npz`), merged by reciprocal rank
  fusion, the same idea as the TARS-AI community's hybrid memory. Either mind uses it when you
  mention something from before that his notes don't have. Without Ollama it searches by words
  alone; new conversations are indexed overnight. Then a small reranker (ms-marco-MiniLM,
  23 MB, downloaded by itself) reads the question beside each of the top 20 and re-sorts them,
  newer memories get a little extra weight, and what's found is shown oldest first.

## Learning

- **Lessons** (`lessons.md`): short things he's learned about talking with you ("keep
  status reports to one line"). He adds one himself when something lands or flops. Every night
  he reads the day's transcript for laughs, corrections, "too long" and ignored questions, and
  rewrites the list. Both minds read it before every reply.
- **Hearing.** Speech-to-text runs on your PC with a word list he expects (TARS, PETG,
  servo...). When you say "no, I said..." or use FIX on a misheard line in the chat window,
  he learns the correction (`hearing.json`).
- **Pronunciation.** "Say hmm like hum" and he says it that way from then on (kept on the Pi).
- **"Hey TARS" learns your voice.** The Pi keeps numeric fingerprints of each wake, false
  wake and near miss (numbers only, no audio). Each night the PC trains a small personal model,
  and it's only used if it beats the stock wake word on samples it hasn't seen.
- **Knowing who's there** (opt-in): he can learn you and your family by voice and face, with
  their agreement and with them present. Only voiceprints and faceprints are stored (numbers,
  in `people.json`); never photos or recordings. People can tell him what to call them.
- **Training his own mind.** Each time Claude answers something his own mind couldn't, the
  exchange is saved as a teaching example (`training/`, text only). At about 300 good ones, the
  plan is to train a small add-on (a LoRA) for the local model, so his own mind answers more
  like Claude does. That training step isn't built yet.

## A life between conversations

- **Idle moments.** Every 20–90 minutes (on his own mind, so it's free) he wakes up, looks
  around, checks his senses (the time, his notebook, his wonderings, the day so far) and
  chooses what to do: say something, note something, wonder, write in his diary, or nothing.
  Each choice and its reason goes in the transcript. Tiny camera glances can wake him early
  when something changes.
- **Dreaming.** Around 3 AM he tidies his notebook (merging, dropping what's stale), archives
  old diary entries, rewrites his lessons, and the PC backs everything up.
- **Self-check.** He checks every part of himself, body and PC, and tells you about problems.

## Chats, and knowing who's who

The chat window has separate chats, like group chats on a phone:

| Chat | Who's in it |
|---|---|
| TARS | You and TARS |
| CASE | You and CASE |
| Both | You and both of them |
| Live | Everything said out loud, to either of them |

Each robot keeps a separate conversation for each chat he's in, and is shown that chat's
recent lines before he answers, plus the last few lines of his other chats today, so what you
said out loud is known in his text chat and the other way round. His own tab also shows his
live talk, marked LIVE. In Both and Live he sees what the other one said, and is told
who's who: G built them both, TARS is the deadpan one, CASE is the quiet one, and he speaks
only for himself. A name at the start ("CASE, ...") means only that robot answers. "You two" or
"y'all" means both, TARS first and CASE after, so they don't talk over each other. In the
Both chat they can also talk to each other: when one names the other (or answers him with a
question), it goes to the other. On their own minds there's no limit: they go wherever the
conversation takes them until one has nothing to add, or you press **Interrupt** (above the
text box). Turns Claude answers are capped at 6 per conversation, to save your plan. Either robot can also start a conversation there himself
(group_message), out of the blue. Each has his own thinking bubble. Before one speaks in Both or Live, he
checks the other's body: if its speaker is still playing, he waits until it's done, so they
never talk over each other. Private chats
stay private: TARS never sees your CASE-only chat.

## Where it's all kept

Each robot has his own folder on the PC: `%USERPROFILE%\.claude_tars` for TARS,
`%USERPROFILE%\.claude_case` for CASE. Updates never touch it.

| File or folder | What |
|---|---|
| `memory.md`, `diary.md`, `diary-archive/` | Notebook and diary |
| `lessons.md` | His lessons |
| `wonders.json`, `looks.json` | Wondering list, seen notes |
| `fillers.json`, `voices.json` | His filler lines, voice choices and speeds |
| `idle.json`, `idle-log.txt` | Idle-moment settings and log |
| `training/` | Teaching examples for his own mind |
| `transcripts/` | One file a day |
| `wake-learn.json` | "Hey TARS" voice learning |
| `brain.log`, `pi.log` | Logs for tracking down bugs |

These are shared by both robots and stay in TARS's folder: `settings.json` (PC settings),
`hearing.json` (word fixes), `people.json` (who's who), `sounds/` (sound effects), `models/`
(the face and voice models) and `backups/`.

Each night after 3 AM, each robot zips his own folder to `OneDrive\TARS backups`
(`tars-memory-DATE.zip`, `case-memory-DATE.zip`; the last 14 of each are kept). The zips leave
out `people.json`, logs and sound clips.

## What this repo leaves out, and how to get your own

| Left out | Why | How to get your own |
|---|---|---|
| His memory, diary, lessons, wonderings, training examples, transcripts | They're personal, and they're what makes your robot yours | Nothing to do: they start empty and build up as you talk to him |
| People (voiceprints and faceprints) | Personal data, opt-in | Tray → **People** → Relearn my voice / face, or Learn someone new (with their OK, and with them there) |
| The TARS voice | It's the TARS-AI community's Piper voice, trained on the film's audio | `python3 -m tars.voice download` on the Pi ([pi/README](../pi/README.md#the-tars-voice)). Personal use only |
| Sound effects | Your own clips | Drop WAV or MP3 files in `.claude_tars\sounds`, then "Hey TARS, play the drumroll" |
| His own mind's model | It's big, and it comes from Ollama | `ollama pull gemma4:12b-it-qat` |
| Face and voice-recognition models | Downloaded when first needed | Automatic, into `.claude_tars\models` |
| CASE's voice, and any voice trained on an actor | Personal use only | Tray → Robots → **Voice training** (CASE's, or TARS's to retrain him): drop recordings in its folder, press Prepare (clips cut and transcribed on the PC; in a recording with two people only his stretches become clips, and any clip that still sounds unlike him is flagged; **Redo this recording** cuts one again), fix the lines, Export. Then **Set up voice training** (once) and **Train** (overnight, on the graphics card, in WSL): see [brain/voice_train](../brain/voice_train/README.md). Never publish it or pass it off as the actor |

## How proven is this?

The two minds, memory, lessons, diary, idle moments, dreaming, hearing fixes, people and the
chat window run every day on the real TARS head. The chats and who's-who rules are tested on
the PC with simulated conversations; CASE's brain runs, but he hasn't had a body or a real
conversation with TARS yet. His own mind already borrows the closest saved Claude answers as examples when it replies (tested on the PC); properly training it on them is still to come.
[CHANGELOG.md](../CHANGELOG.md) has the history.

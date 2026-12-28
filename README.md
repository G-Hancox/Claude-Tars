# Claude TARS

A TARS from *Interstellar*, 3D-printed and brought to life with Claude. He hears you ("Hey
TARS"), answers out loud in the TARS voice, looks through his camera, and will walk on his servo
legs. He's built to be more than a talking box:

- **Two minds.** A free model on your own PC (Gemma, through Ollama) answers everyday talk and
  uses his tools itself; Claude, through Claude Code on your normal subscription, takes the
  harder questions, web searches and anything his own mind hands over.
- **He keeps learning.** He keeps a notebook and a diary, writes himself lessons about how to
  talk with you and rewrites them every night, learns your voice, learns how to say words,
  learns from his mistakes when you correct him, and collects examples to train his own mind
  on later.
- **He has a life between conversations.** Every so often he wakes on his own and decides
  what to do (look around, wonder about something, write in his diary) or chooses to do
  nothing. He keeps a list of things he's wondering about, and tidies his memory every night.
- **A personality you set.** Honesty and humor dials like the film, a mood in his voice, his
  own filler lines and speaking speeds, and he picks his voices.
- **A crewmate.** CASE, the second robot, runs on the same PC with his own mind, memory and
  personality (the quiet, earnest one). They share a chat window with separate chats (TARS,
  CASE, Both, Live), know who's who, and take turns answering.

> **Status (December 2026):** TARS runs every day on the real hardware: Pi 4, legs and
> walking, camera, speaker and mic, "Hey TARS", the voice, the twin screens, the tilt and
> front distance sensors, both minds, the chat window and the tray. The floor sensor is
> waiting on a replacement and the battery reading isn't fitted. CASE's brain is built; his
> body (widened to exactly two legs, `cad/case-body`) is being printed.

## Build your own

**[docs/BUILD.md](docs/BUILD.md)** goes from an empty desk to a talking TARS, in order: print,
assemble, wire, set up the Pi, set up the PC, and (optionally) add CASE.

**[docs/HOW-THEY-THINK.md](docs/HOW-THEY-THINK.md)** explains the minds, memory, learning and
personality: what each piece does, where it's kept, and how to start your own robot's from
scratch. That's also where the personal pieces this repo leaves out are explained.

## How it fits together

```
 ┌───────────────────────── PC ("brain") ─────────────────────────┐
 │ Claude Code (your subscription) · his own mind (Ollama, Gemma) │
 │ speech-to-text · memory, lessons, diary · chat window · tray   │
 │ CASE's brain too, when he's switched on                        │
 └───────────────────────────────┬────────────────────────────────┘
                                 │ Wi-Fi
 ┌──────────────────────── TARS (Pi 4) ───────────────────────────┐
 │ legs (4 servos) · camera · twin screens · speaker and mic      │
 │ "Hey TARS" · TARS voice · sensors · fan · phone control page   │
 └────────────────────────────────────────────────────────────────┘
```

The Pi stays lean and only does hardware. Everything heavy runs on the PC.

## What's where

| Folder | What's in it |
|--------|--------------|
| [`docs/`](docs/) | [Build guide](docs/BUILD.md), [how they think](docs/HOW-THEY-THINK.md), [wiring diagrams](docs/wiring.html), [shop list](docs/parts-list.md), [build notes](docs/build-notes.md), [TARS-AI V3 guide backup](docs/tars-v3-guide.md) |
| [`pi/`](pi/README.md) | Code that runs on TARS: legs, camera, voice, mic, screens, sensors, fan, phone page |
| [`brain/`](brain/README.md) | Code that runs on the PC: both minds, memory and learning, chat window, tray, CASE |
| [`cad/tars/`](cad/tars/README.md) | The TARS-AI V3 print files (CC-BY-NC) |
| [`cad/screens/`](cad/screens/README.md), [`cad/sensors/`](cad/sensors/README.md) | Our additions: the twin-screen upper lid with the sensors built in |
| [`cad/PRINTING.md`](cad/PRINTING.md) | Print settings and fit tolerances (PETG) |

## Credits

The body and the walking moves come from the open-source TARS community: the original
miniature TARS by **Charlie Diaz**, and **TARS-AI V3** by Charles-Olivier Dion (AtomikSpace)
and the [TARS-AI Community](https://github.com/TARS-AI-Community/TARS-AI), whose Piper voice
he speaks with. TARS and CASE are from the film *Interstellar*. This is a fan-made,
non-commercial project by Gabe, built with Claude.

## License

Code in this repo: GPL-3.0, see [LICENSE](LICENSE). Two exceptions, both CC-BY-NC 4.0
(non-commercial only, with credit): the print files in `cad/` (ours are remixes of TARS-AI V3)
and the move keyframes in `pi/tars/moves.py`.

The TARS voice is trained on the film's audio: keep it, and any voice you train on an
actor, to your own robot. Don't publish clips or pass it off as the actor.

## Versions

The release number is in [`VERSION`](VERSION), and [`CHANGELOG.md`](CHANGELOG.md) says what
changed in each one, in plain words. The tray icon, the "Starting TARS" window and his
self-check all show it, e.g. `0.37.0 (abc1234)`: the release, then exactly which code.

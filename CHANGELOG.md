# Changelog

What changed in TARS, newest first. Versions: the middle number goes up for new features, the
last for fixes. The version is in `VERSION`, and shows in the tray icon, the "Starting TARS"
window and his self-check.


















## 0.96.1 (2027-01-02)

- When he looks back at his habits, the things he went to see count as his own choices. He was being told
  "Choices you made: 0" whenever nobody had asked him to pick something.
- Whatever he concluded from the wrong count, he gets to look at once more: keep it, reword it or drop it.

## 0.96.0 (2026-12-31)

- "Practice walking" (or "practice walking faster" / "slower"): he works out a fast walk and a slow walk, a notch
  at a time, keeping a notch only if he never falls, rocks about as little as on your step, and gets about as
  far. "Walk fast 3 steps" and "walk slowly" use them. Your own step is never changed.
- He walks up to a wall and turns round with left turns, so his backward step isn't needed.
- Practicing turns: how far a change turns him is judged against his recent turns, not the first five.

## 0.95.0 (2026-12-31)

- "Practice your turns" (or "for 5 minutes"): he turns on your numbers first, then tries one small change at a
  time to each turn, picks which and says why, and keeps only what clearly tips him less and still turns him as
  far. A change that looks better has to prove it again on new turns. The first idea on offer is swinging
  each leg as far as in the other turn: right turns swing his left leg about a fifth further than left turns do.
  He stops after 6 falls, when time's up, or when you say stop, and picks up there next time.
- "Put my turns back" restores your own numbers; they're saved on the PC (turns.json) before he moves. What
  he's trying goes along with that one turn and isn't saved; the Pi refuses anything far from the saved numbers.
- His tilt sensor's gyro is used now: each turn's line in the log says how far he turned, how far he tipped,
  in which part, and how fast.

## 0.94.3 (2026-12-31)

- Turns run at the speeds set on the Legs page again, every part, even when he wobbles. Slowing the swing
  (0.94.2) made him lean 19-26 degrees where he'd usually leaned 1-7. The balance check still waits for him
  to stop rocking between parts, and still calls a turn off if he's leaning before his legs swing.

## 0.94.2 (2026-12-31)

- No more spinning on the spot while exploring: after a fall on a right turn he never turned right again for the
  rest of the walk, so he went the long way round, away from what he wanted. Now it's one turn the other way.
- When what he's after slips out of view, he turns to the side it was last on.
- Turns swing the legs at half speed while his body is up: in 70 logged turns, every fall came in that part.

## 0.94.1 (2026-12-31)

- If Ollama (the program his own mind runs in) gets closed, he starts it again and loads his mind, within a few
  minutes or as soon as he needs it. Not in gaming mode, and at most twice an hour, so you can still close it.
- "Go explore" while it's closed: he says he's starting his mind back up, instead of setting off and stopping.

## 0.94.0 (2026-12-28)

- Exploring: he guesses what he'll find before he gets there, looks without being reminded of the guess, then
  finds out if he was right. Kept in explored.txt.
- A project of his own: one thing he keeps at for days. He picks it, notes it and ends it.
- How his day's gone: real events (falls, good looks, a kind word) add up and fade over hours. How it shows is his.
- He can ask to go exploring. Only G's yes straight after sends him.
- After a trip he can send the other robot a line about something he saw, and they can argue it out.
- Once a week, overnight, he looks at a true count of his own choices and says what he notices.

- Balance in turns: after each part of a turn he waits until he's stopped rocking and feels how far he leans.
  Leaning before the legs swing, he calls it off; after, he goes down on his base gently. How far he leaned is in pi.log.
- Quicker hello: his mind and hearing load while his body is still starting (a cold load was 45 s), and he
  no longer thinks his own greeting over as if it were a big choice.

## 0.93.0 (2026-12-28)

- Exploring has a point to it now, and it's his: each look he says what catches his eye, picks one
  thing, says why, and keeps going for it until he's had a close look or drops it. Nothing tells him
  what's interesting (he used to be told "head for open floor and doorways").
- He remembers the house: what he went to see, why and what he found is in explored.txt, and his own
  eyes compare every look with all the earlier ones, so he knows a view he's had before from a new one.
  Memory by looks, not a map. Fingerprints only, no pictures, on the PC.
- Things on his wondering list come along. After a trip he writes what he made of it in his diary, and
  can add something new to wonder about.
- When G leaves something up to him, he thinks it over before answering instead of saying the first
  thing that comes (a few seconds slower, only for those).

## 0.92.0 (2026-12-28)

- He remembers his own choices: what it was about, what he picked and why, one line each in a plain
  text file (choices.txt in his folder, backed up with the rest). He keeps them himself with chose(),
  or his own mind reads the exchange back afterwards; if he gave no reason, it says so.
- He picks fresh: his past choices aren't put in front of him (shown one, his own mind just repeated
  it). He can look back with my_choices() whenever he wants, and a choice made right after says so.
  Nothing tells him what to pick. CASE keeps his own.

## 0.91.0 (2026-12-28)

- Sight: a picture can have several labels ("living room", "couch", "Simon"), not just one name.
  Click it to open it big and say everything that's in it.
- He says what he sees first: his own mind looks over new pictures on the PC (about half a second
  each, nothing uploaded) and G taps the ones he got right, or "All correct" for the lot.
- His network learns each thing separately, so one look can say "living room (91%), couch (80%)".
  Names given so far are kept, and his old network works until "Train his network" is pressed.

## 0.90.1 (2026-12-28)

- Turns can't come too fast: he stands still for a second and a half after every turn before he
  turns or walks again, whoever asked for it (exploring, walk(), the buttons). A few quick turns in
  a row used to run back to back and rock him over. Exploring turns twice at most, then looks again.
- Exploring survives a tip-over: he waits up to 3 minutes for someone to stand him up, gives them
  6 seconds to let go, then carries on by himself. The turn that tipped him is avoided for the rest
  of that outing, and he stands still a moment between moves. (Both of tonight's tips were on right
  turns, and each one quietly ended exploring.)
- "Continue your exploring", "keep ewxploring", "you can explore", and "ok continue" just after an
  outing all send him off now, and his own mind can start it too, however G words it.
- Saying "I'm continuing my exploration" without doing it is caught.

## 0.90.0 (2026-12-28)

- Explore mode: say "go explore" (or "go explore for 5 minutes") once and he roams by himself:
  look, pick a way, walk, look again, with a line now and then about what he finds. It ends when
  G says stop (or presses any Stop button), when he's stuck, slipping, in the dark or has lost his
  front sensor, or after 10 minutes (30 at most). Anything else G says holds him still while he
  answers, then steers him. He won't step toward something within 25 cm, a picture with stairs or
  a drop in it, or in the dark, and won't start without his front sensor. His own mind does it
  all; Claude's never used. CASE can't send him off.
- He no longer asks "is it clear?" before walking: G asking is the go-ahead.
- He's caught when he says he's moving or has got somewhere without walking ("I'm moving toward
  the door", "I've crossed the threshold"), even if he took a look first, and is told to do it.
- The brain's tests use their own ports, so running them can't stop the real robots.

## 0.89.1 (2026-12-28)

- Updates repair themselves (pi/update-code.sh). A power cut in the middle of an update had left
  VERSION and a git object empty (Dec 28 19:55), so every pull failed and he stayed on old code.
  Now each start checks the code folder first: an empty tracked file is put back from git, and
  a damaged repo is replaced by a fresh clone, with the files only the Pi has (tars.json,
  voices...) carried over and the damaged folder kept as Claude-Tars.broken. He says so in his
  log once. setup-system.sh keeps a copy of the script outside the repo and points the service
  at it, so it runs even when the repo's own copy is the damaged one.

## 0.89.0 (2026-12-28)

- Look up in six steps, G's way: 1 standing, 2 lift up, 3 tilt the body out, 4 hold for the
  look, 5 rotate back on the body, 6 body to the ground. It ends standing now instead of staying
  leaned back. Each step has its own position and speed in Step timing → Look up; the hold's
  speed sets how long he holds (speed 0.5 = 4 s), shown beside its slider.
- look_up() takes its picture during the hold (the Pi says when he's holding still), then waits
  until he's back down before carrying on.
- Saved positions or speeds for the old 3-step look up are set aside, not used.

## 0.88.1 (2026-12-28)

- CASE's body, fixed: outer walls 130 mm (was 144), exactly two legs side by side. The first
  widening went by bounding boxes, and a leg's 79 mm box includes its hub and end caps; its
  walls are 65 mm. Both chassis now move out 10 mm a side (was 17), so CASE keeps stock legs.
- CASE's lower chassis base and TPU foot pad widened to match (130 and 129.6 mm): the middle
  stays, the corner screw holes move out with the walls (cad/case-body/make_case_base.py).
- README status brought up to date.

## 0.88.0 (2026-12-27)

- Sensor switches in Endurance (home page, Sensors): tick or untick tilt, floor and front for
  each robot. One switched off is ignored: no stops from it, no readings, no blame. Kept on the
  Pi (~/.claude_tars_sensor_use.json), so it lasts through restarts.
- Each sensor is checked on its own: the self-check and Endurance show tilt, floor and front
  separately, so a bad floor sensor is named ("answers but sees nothing...") and the front
  one isn't blamed. Recalibrate skips the ones switched off.
- His sensors tool and walk say which sensors are off or bad, and use the front one even
  while the floor one isn't calibrated.

## 0.87.7 (2026-12-27)

- Sensors report what each distance sensor really reads (or why the read failed) in /status, to find why they show nothing.

## 0.87.6 (2026-12-27)

- Recalibrate keeps whatever part works: the tilt sensor is saved even when the floor sensor
  gives no reading, and it says why the floor part didn't take.

## 0.87.5 (2026-12-27)

- Distance sensors: found even if the front one kept its moved address (0x30) from an earlier
  start, and if one is missing the other still works. The self-check says which one isn't
  answering, what's on the I2C bus, and which wires to check.
- Recalibrate no longer says "sensors recalibrated" when only the tilt sensor was there: it says
  the tilt part worked and why the distance part didn't.

## 0.87.4 (2026-12-27)

- Sensors on by default (they're fitted in the twin-screen lid): sensors_enabled defaults to true,
  and the Pi's setup turns I2C on and installs their libraries (smbus2, the VL53L0X driver,
  Blinka) by itself. Then Recalibrate sensors in the tray, standing on a flat floor.
- The camera says why it didn't take a picture: "wouldn't start (...)" or "started but sent
  nothing", in his log and in the self-check, instead of a bare "no picture came back". It also
  tries setting the camera up again on the next look, instead of staying stuck.

## 0.87.3 (2026-12-27)

- The twin screens draw turned 180 degrees by default (screens_madctl 200), since the new lid
  mounts them wires-down. Set screens_madctl to 8 in tars.json for the old way up.

## 0.87.2 (2026-12-27)

- "Go ahead and shut down your body" (and "turn your body off for a while", "I'm going to shut
  you down for a minute", "shut down so I can put your parts in"...) now gets "Shut my body down?
  Say yes to confirm." Only a bare "shut down" was caught before, so longer ways of asking went
  to Claude, who said he had no way to do it. Questions about it ("will you shut down?", "do you
  want your body shut down?") still just get answered.

## 0.87.1 (2026-12-27)

- Step timing speeds go up to 2 (was 1). Above 1 is faster than the built-in fastest (2 is twice
  as quick as 1); the number turns orange there. Past about 1.5 the servos may not keep up.

## 0.87.0 (2026-12-27)

- walk(steps, move, stop_at_mm): walking with his eyes open. A picture after every step (sent
  back as one sheet in order plus the latest view) and his sensors checked before each step.
  With sensors fitted, stop_at_mm stops him short of something in front ("walk to the wall");
  without them he judges from the pictures. Both minds have it (never in idle moments).
- look_up: leans him back from standing and holds it so the camera looks up, with a picture
  (look_up() tool). Only from standing still; any move or stand levels him. Its lean has its own
  Step timing tab ("Look up") to tune, like the steps.

## 0.86.0 (2026-12-27)

- "Step forward" (by voice, chat, either mind or the phone page) now runs G's tuned body-first
  step with his saved positions and speeds. It used to run the first step, which ignored them.
  That first step is kept as step_forward_old ("Old step forward" in Endurance's test row).
- Step timing has tabs: Step forward, Step back, Turn left, Turn right, each with its phases,
  positions, speeds, Go here, Prev / Next and a Test this move button.

## 0.85.2 (2026-12-27)

- Step forward (body first): phase 4a (body down flat) at full speed, as G set it.

## 0.85.1 (2026-12-27)

- Step forward (body first) walks: G's positions and speeds from today's Step timing are now the
  built-in ones, so they're kept in the repo and Reset brings back these, not the old guesses.

## 0.85.0 (2026-12-27)

- Step timing (Endurance → Leg calibration) now sets each phase's position too, not just its
  speed: left and right height, left and right swing (1-100, 50 standing), with Go here to move him
  to that phase and hold it at its speed, and Prev / Next to walk through the step one phase at a
  time. "Move as I change numbers" goes there as you type. Save positions / Reset positions.
  Saved positions are used exactly as set (Forward reach and Step height stop scaling that move),
  and the move always ends standing.

## 0.84.3 (2026-12-27)

- TARS and CASE (both minds) now know "shut down" only means their body: the Pi powers off and
  the legs go limp, while their mind on the PC keeps running and picks back up when the body's
  switched on. After a shutdown they remind G to wait for the Pi's green light to stop before
  cutting power.

## 0.84.2 (2026-12-27)

- The Wi-Fi report showed why his network vanished: on Dec 26 at 21:45 his network settings were
  rewritten as empty (0-byte) files, the sign of power going off before the write reached the SD
  card. The Wi-Fi copy and its restore are now written straight to the card (sync), so the safety
  net can't be caught the same way. Empty files already count as missing, so they get restored.

## 0.84.1 (2026-12-27)

- Looking into why his saved Wi-Fi network vanished on Dec 26: on his next start the Pi writes a
  one-time report (Wi-Fi file names and dates, package updates, NetworkManager's log from that
  evening; any line mentioning a password is dropped) and puts it in his log, so it reaches
  pi.log on the PC with no SSH.

## 0.84.0 (2026-12-27)

- His own mind, step 2 of his neural networks. Claude's answers to what his local mind couldn't
  handle (already saved, text only) become a training set; Endurance's Voice training page has a
  new "His own mind" row: Set up (one time), Train my own mind, Judge it now, Back to stock mind,
  with a bar of usable examples out of the 300 needed. Also in the tray under "His own mind".
- Training runs in WSL on the graphics card overnight (brain/mind_train): Unsloth QLoRA on Gemma 4
  12B in 4-bit (fits the 12 GB card), turned into a GGUF and added to Ollama as "tars-mind".
- The next night he judges it against the stock mind on held-back questions it never trained on
  (answering itself instead of handing over, not making things up, sounding like Claude-as-TARS)
  and only switches if it does better. Back to stock is one button.
- He tells G himself, once, when he has enough examples, and again with how the judging went: at
  his next hello or idle moment.

## 0.83.1 (2026-12-27)

- Endurance has a "Sight ↗" link in its side menu (above "Open chat"), opening the Sight page.

## 0.83.0 (2026-12-27)

- Sight, step 1 of his neural networks: TARS learns to recognize his world. A pretrained vision
  network (CLIP ViT-B/32, quantized ONNX, ~90 MB, downloaded once to the PC on first training)
  turns each picture into a fingerprint; his own small network (512 -> 64 -> one output per
  name) trains on the pictures G names, on the PC, in seconds, and reports how it does on
  pictures it wasn't trained on. Then each look() adds "My own eyes: the shop (87%)", or nothing
  when unsure.
- Each look keeps a small copy (one per 20 s at most; never dark, never with a face he doesn't
  know), on the PC only: not backed up, not in the repo. The Sight page (chat window's Sight
  button, or the tray) names them: pick a name, click every picture it fits, accept his guesses
  with a tick, delete any, turn collecting off.

## 0.82.0 (2026-12-27)

- His saved Wi-Fi network can't vanish for good again: setup-system.sh keeps a root-only copy on
  the Pi (/etc/claude-tars/wifi-backup, 0600; it holds the Wi-Fi password, so it never leaves
  the Pi) and puts it back if it's missing when his program starts. The self-check says when
  it's missing, and "fix your Wi-Fi" restarts him to restore it instead of bouncing a radio
  with nothing to join.

## 0.81.2 (2026-12-26)

- The real fix for CASE ending up on TARS's body: each robot has his own backup setting now
  (TARS_URL_BACKUP for TARS, CASE_URL_BACKUP for CASE), chosen by which robot the brain is.
  0.81.1's check missed because CASE's brain is started with its own TARS_URL.

## 0.81.1 (2026-12-26)

- Fixed: TARS_URL_BACKUP is a Windows-wide setting, so CASE's brain (no body yet) fell back to
  it and connected to TARS's body: everything said was heard twice, answered twice, and TARS's
  lines showed in CASE's chat. The backup now only applies to the robot TARS_URL is about.

## 0.81.0 (2026-12-26)

- A backup address for his body: TARS_URL_BACKUP (comma-separated) lists other ways to reach
  him, like his wired address. His main address (TARS_URL) stays first; when it won't answer
  the brain tries the backups, says which one it reached him on, and goes back to the main one
  as soon as it answers again (checked every 2 minutes).

## 0.80.0 (2026-12-26)

- On his own: when the PC brain isn't talking to him, "Hey TARS" is answered by his body. He
  says what's wrong out loud (on Wi-Fi or not, his address, router, internet, how long since
  the PC talked to him, any part with a problem), and with the small offline speech model
  (Vosk, fetched by setup-system.sh) understands "check yourself", "what's your address",
  "fix your Wi-Fi", "restart yourself" and "reboot" (confirmed with "yes"). If the PC goes
  quiet for 3 minutes while he's awake, he says so once, with the reason.
- GET /selfcheck and POST /fix {"what": "wifi"} on the Pi; the PC brain understands "fix your
  Wi-Fi", "what's your address" and "restart yourself" too.

## 0.79.3 (2026-12-26)

- step_forward_lift: after the body swings out, the legs push it all the way down flat on its
  base (4a, to 45%, was a partial 55%) before they lift and come forward, as G described.

## 0.79.2 (2026-12-26)

- step_forward_lift's second half now matches gptars' TARS frame by frame: after the body
  lands, the legs lift high off the floor, swing forward through the air, and come down in
  front (they only lifted a little before, so they dragged). Still nine phases, so saved
  Step timing carries over; the last three sliders are renamed to match.

## 0.79.1 (2026-12-26)

- Fixed CASE's panel blinking: while he was running, the "is he off?" check came out undefined
  instead of false, which made the page flip his panel to its collapsed off look on every
  other refresh (every 2.5 s). Found by watching his panel's classes live.

## 0.79.0 (2026-12-26)

- Chat window layout: TARS's panel, then CASE's, then the chat (both robots on the left).
- CASE's panel no longer blinks off and on: his brain has to miss quick checks for 15 s before
  his panel says he's off (a busy brain missing one knock isn't off).
- After a boot or update, the Pi gives Wi-Fi a minute to join before logging "Lost the router",
  and the PC says plainly that his program is starting up when it refuses the connection
  (once, not every 5 s) instead of repeating "actively refused it".

## 0.78.0 (2026-12-26)

- Answer a wonder from the chat window: click a question in TARS's or CASE's Wondering panel
  and a box opens to type the answer. It goes to that robot in his own chat, marked as G's
  answer to that question, so he takes it in, takes it off his list and remembers what's
  worth keeping.

## 0.77.0 (2026-12-26)

- CASE is a permanent part of TARS's chat window: his panel and the CASE and BOTH tabs are
  always there. When his brain isn't running the panel says NOT ENABLED (with how to tick him
  on in the tray) or STARTING (ticked, still starting), the tabs are dimmed, and sending on
  them says why instead of failing. CASE's own window still has no CASE panel.

## 0.76.3 (2026-12-26)

- step_forward_lift: phase 3 (the steady push) didn't move at all (same position as 2b), so its
  Step timing slider did nothing and the thrust after the swing came at 2b's speed. The thrust
  is now phase 3's own move. A test checks that every tunable phase moves.

## 0.76.2 (2026-12-26)

- The robots tell each other what they're saying: the turn-taking note each leaves when he
  speaks now carries his words, and what the mic hears is checked against the other's note
  first (then his transcript). Only what's heard out loud is affected; their group chat,
  pictures and back-and-forth go straight between the brains as before.

## 0.76.1 (2026-12-26)

- TARS no longer takes CASE's voice for G's: when the mic picks up the other robot talking
  (CASE on the PC speakers, in their group chat), what he hears is checked against what the
  other robot said out loud in the last minute, a little misheard allowed, and ignored if it
  matches. His own-echo check got the same misheard-allowed matching.
- Speech-to-text making words up from room noise ("I hear you, I hear you, I hear you, I hear
  you", "no, no, no, no, no...") is ignored too.

## 0.76.0 (2026-12-26)

- Step timing (Endurance → Legs): a speed slider for each phase of "Step forward (body first)"
  (body up, start of the swing, the catch, the steady push, setting down, legs forward...),
  saved on his Pi as move_speeds and used from the next step. Reset puts the built-in speeds back.

## 0.75.2 (2026-12-26)

- step_forward_lift: a higher lift to start, then the swing in two parts: a firm start to tip
  him forward, and a slower finish that pushes harder as he comes over, so the legs catch him
  rather than letting him drop.

## 0.75.1 (2026-12-26)

- step_forward_lift: after the steadying push he holds it a moment, sets his body down gently,
  and only then lifts the legs a little and swings them forward. Pulling the legs straight up
  right after the push dropped him over backwards.

## 0.75.0 (2026-12-26)

- A second forward step to try, step_forward_lift ("Step forward (body first)" on Endurance →
  Legs): body up, body swings forward between the planted legs, push to steady, then the legs
  come forward under him. G's order, matching how gptars' TARS walks; the community
  step_forward swings the legs and pushes in the same keyframe. Same leg directions, and the
  Forward reach / Step height sliders and the edge sensors apply to it too.

## 0.74.0 (2026-12-26)

- Step height: a setting (`step_height`, and a slider in Endurance → Legs) for how far the
  legs push down and pull up on step_forward, step_backward and walk_forward: the rock that
  tips him onto his swinging legs. 1 is TARS-AI's; kept within the calibrated ends.

## 0.73.0 (2026-12-26)

- Forward reach: a new setting (`step_reach`, and a slider in Endurance → Legs) for how far the
  legs swing out front on step_forward and walk_forward, for more forward lean. 1 is TARS-AI's
  keyframes; heights and back swings are untouched, and nothing goes past the calibrated
  forward end. Applies straight away, no restart.

## 0.72.0 (2026-12-26)

- His own mind can move him now (G's call): move, stop and list_moves are local tools, so a
  "right turn" or "step forward" no longer has to go to Claude. He moves only when G asks,
  never in an idle moment (the tool refuses there) or because the other robot says so, and
  with no edge sensors working yet he checks it's clear before walking. Saying he moved without
  calling move() still counts as a made-up claim.

## 0.71.4 (2026-12-26)

- The Pi's startup line says which voice he's on: "voice: piper (trained)" or "(community)".

## 0.71.3 (2026-12-26)

- Moves reach Claude, who's the only one who can move him: "right turn" / "left turn" now count
  (only "turn right" did), and a go-ahead within 3 minutes of a move request ("go ahead",
  "ok do it", "you're clear") goes to Claude too, instead of to his local mind, which can't move
  and was just saying "Executing a right turn now."
- If his local mind says he's turning, stepping or walking anyway, Claude takes the reply over.

## 0.71.2 (2026-12-26)

- Fixed a crash: when speech-to-text misheard G as another language (Japanese characters), the
  voice program crashed printing it to the Windows log and restarted 30 s later. Characters the
  log can't hold now print as ? instead.

## 0.71.1 (2026-12-26)

Bug sweep fixes:
- A reply spoken on the PC's speakers (a robot with his body off, like CASE for now) now leaves
  the turn-taking note too, so the other robot's thinking lines stop landing on top of it.
- Claude's own say() tool takes turns as well (it runs in its own process, where turn-taking
  was off), and no longer errors if a line is skipped.
- Debug mode on the Pi survives a restart or reboot (it's saved in ~/.claude_tars_debug.json),
  and logs that it's still on, so a reboot can't quietly end the logging meant to catch it.
- An idle moment that was already due when G came back now knows he's just back.

## 0.71.0 (2026-12-26)

- TARS and CASE can show each other things: group_message can send a camera picture and the
  sender's sensor readings with the message, and the other robot sees the picture with the new
  shared_picture() tool (Claude and the local mind both have it). Only the latest picture per
  robot is kept, in the PC's shared folder.

## 0.70.2 (2026-12-26)

- TARS and CASE take turns out loud: each leaves a note on the PC saying how long his line will
  take. A thinking line ("Stand by.") is dropped if the other is mid-sentence, and anything
  else waits until he's done (up to 25 s).

## 0.70.1 (2026-12-26)

- Chat window: the MIND line shows which mind will answer right from the start, instead of a
  dash until the first reply after a restart.

## 0.70.0 (2026-12-26)

- Every Wi-Fi drop on the body is now logged with what things looked like: signal strength,
  router ping, power and temperature, when it went and when it came back.
- Debug mode: "debug mode on" (or "debug mode on for 6 hours") logs that reading every 15 s
  into his log on the PC (pi.log), and turns itself off after 3 hours. "Debug mode off" stops it.

## 0.69.6 (2026-12-26)

- Chat window: "WEAK SIGNAL" is now "NOT ANSWERING". It shows when the PC misses a check of the
  body (Wi-Fi drop, a restart), which isn't the radio signal itself.

## 0.69.5 (2026-12-26)

- His hello when he's switched on now carries the day itself, so the local mind stops guessing
  it from old diary lines ("since it's Thursday" on a Saturday).

## 0.69.4 (2026-12-26)

- Housemates: idle moments now know whether G is at his computer (when the keyboard or mouse
  was last used, read on the PC, nothing saved) or away. When he comes back after 30+ minutes
  away, the robot gets a moment right then to say hey. When the other robot is on, chatting
  with him is pushed as a natural thing to do, especially while G's away.
- Be good company (both robots): match G's energy, follow up on what he's working on, say when
  unsure, read the moment, one question at most.

## 0.69.3 (2026-12-26)

- TARS and CASE talk more like people: contractions always, everyday words instead of
  status-report phrases ("all good", not "my primary systems are functioning correctly"), a
  reaction before the facts, varied openings, and no reciting every system unless asked.

## 0.69.2 (2026-12-26)

- CASE's lower chassis redone Gabe's way: the pocket, the opening, the boss, the blind hole,
  the connector holes and the 4 corner screw holes all stay where they are; only the side
  walls move out 17 mm. Checked at 3,000 points against the original.

## 0.69.1 (2026-12-26)

- CASE's chassis: the middle chassis connector's screw holes (E in the upper, and the pair in
  the lower) now stay in the centre too, so the stock connector fits. Both parts checked at
  3,000 points against the originals.

## 0.69.0 (2026-12-26)

- CASE's widened chassis, redone Gabe's way: only the upper chassis's centre plate (4 screw
  bosses) stays in the centre; both chassis are cut in half and every other mount moves out
  17 mm with its wall, so the leg geometry is unchanged. Checked at 4,000 points against the
  original.

## 0.68.9 (2026-12-26)

- CASE's widened chassis, fixed: the first cut went through the upper chassis's centre servo
  mount and pulled it 34 mm wider. Now the upper is cut at +-45 mm and the lower at +-40 mm,
  where only the outside walls cross, so every mount, block and hole keeps its exact size.

## 0.68.8 (2026-12-26)

- CASE's widened body: the upper and lower chassis 34 mm wider from the centre (124 -> 158 mm)
  in cad/case-body, with the script that makes them.

## 0.68.7 (2026-12-25)

- Chat window: snapped to half the screen, CASE's panel now takes TARS's place when his tab is
  picked (it used to just disappear).
- Chat window: a BG button picks the background, the stock grid or the black hole like Endurance
  (your backdrop picture, or the drawn one). It remembers your pick.

## 0.68.6 (2026-12-25)

- Voice training starts fresh by itself when the clip list has changed: the last run's rounds
  are kept in ~/voice-train/old-runs instead of being carried on from. No more moving the
  folder aside by hand in Ubuntu.

## 0.68.5 (2026-12-25)

- Voice training page: each clip now has three choices instead of one keep box: Good, Not him,
  and Others talking. Only Good clips are trained on; the other two are saved as labels.

## 0.68.4 (2026-12-25)

- Three press-fit test caps for the sensor cradles on the twin-screen lid (ahead laser, floor
  laser, tilt sensor), with wire channels at the pin edge: hold the boards in without glue.

## 0.68.3 (2026-12-25)

- Twin-screen lid: each screen is now centred in its own half of the face (boards 11.5 mm apart,
  5.75 mm in from the ends), same height as before.
- Floor sensor hood runs down to just above the screen pocket, so the lip under its window is
  backed by solid plastic. Before, the angled window left a sliver there that broke through.
- Laser windows (both lids) moved to where the chip really is: 1.8 mm below the board's middle,
  away from the pins (from Gabe's photo). Boards go in pins up.

## 0.68.2 (2026-12-25)

- Fixed TARS going silent: since 0.66.0 the speaker code used the clock without loading it, so
  every line in his trained voice failed just before it played (self-check: "speaker: NameError").
  A new test runs a line through the real speaking path so this can't slip by again.

## 0.68.1 (2026-12-24)

- Twin-screen lid: the two 2.4" screens are spread to the ends of TARS's face (3 mm in from each
  edge) with a 17 mm bezel between them, so the glass runs 104 mm across like the film's screens.
  Each glass has its own opening now. Still built for 3.75 mm glass: measure and regenerate.

## 0.68.0 (2026-12-24)

- Voice prep can tone-match recordings: each interview's sound (bass, mids, treble) is measured
  and EQ'd towards the reference recordings (`tone_match` in clips.json), up to 9 dB a band.
  TARS's new training set uses all 7 interviews matched to the two bold ones: 267 whole-sentence
  clips, about 30 minutes, up from 64 clips and 8 minutes.
- Training's automatic length aims for 150 passes on sets of 15 minutes or more (200 below that).

## 0.67.6 (2026-12-24)
- **Training length from the clips:** Train now works out how many rounds the clips need for the vocoder to go over the sound about 200 times (Piper warns that under ~150 the word timing underfits), at least 3000. Longer, whole-sentence clips get more rounds (TARS's 64 clips: 4100).

## 0.67.5 (2026-12-24)
- **Long sentences joined back:** the pieces of one long sentence (left out in 0.67.3) are rebuilt into the whole sentence from the original recording when it's 16 s or less, with natural start and end, and trained on as one clip (TARS: 8 joined back, 64 clips, 8.3 minutes).

## 0.67.4 (2026-12-24)
- **Fix: training stopped right after copying the clips** on a fresh run: the clip-change check from 0.67.2 failed when the run folder was new, and the script quits on any failure. It now carries on.

## 0.67.3 (2026-12-24)
- **Clip starts too:** Whisper also marks the start of speech late, so clips began after the first sound. Clips now start back at real quiet (up to 0.5 s earlier, never into the clip before), as the endings already do.
- **No mid-sentence pieces in training:** a long stretch of talk split at a word leaves clips that start or end while he's still speaking. Export now leaves those out, so the voice only learns whole sentences with natural starts and stops (TARS: 56 clips, 6.5 minutes from the two bold interviews).

## 0.67.2 (2026-12-24)
- **Carry on training with fixed clips:** Train on a run that already finished goes on another 1000 rounds instead of stopping at once, and when the clips have changed (say after Fix clip endings) the trainer's clip cache is cleared so it learns from the new cuts, not the old ones.

## 0.67.1 (2026-12-24)
- **Clip endings:** a third of TARS's training clips stopped before his last sound finished (Whisper marks word ends early), so the trained voice rushed and clipped its word endings. New clips now run on until the sound has died away (up to 0.5 s more, never into the next clip), and **Fix clip endings** in Voice training re-cuts the existing clips from the original recordings and exports them, ready for a fresh training run.
- **Train on chosen recordings only:** clips.json can list train_sources; export then uses only those (TARS: the two bold interviews).

## 0.67.0 (2026-12-24)
- **"Hey CASE" wake word:** a new Wake word page in Endurance. Record yourself saying "Hey CASE" (and something else) through TARS's mic; only the sound features are kept, never the audio. Train Hey CASE runs brain/voice_train/wake.sh in WSL: thousands of generated examples in every voice on the PC plus Piper's 900-speaker LibriTTS voice, sound-alikes, "Hey TARS", half-phrases, real speech and noise as "not it", your recordings weighted up, then a small network on the same features the Pi hears. It picks its own threshold and writes a report. Put on CASE's body sends it to his Pi.
- **Pi:** wake_model chooses a trained wake word (falls back to Hey TARS if it isn't there); wake_threshold 0 uses the model's own; POST /wake_model takes the trained files. case.example.json points at hey_case.onnx.
- While a wake word trains, their own minds step off the graphics card, as for voice training.

## 0.66.3 (2026-12-24)
- **Filler lines from G's doc:** TARS's waiting, dry and taking-long lines are the ones G set in the "TARS and CASE" doc (his longer and longest lines are kept). CASE now has short waiting lines too: Stand by, Give me a second, One moment, Yeah; Thinking, Calculating, Working on it when his humor's up. TARS's own fillers.json on the PC was updated to match (backup kept).

## 0.66.2 (2026-12-24)
- **CASE's Pi settings:** pi/case.example.json, his starting tars.json: wake reply "Yes?" in an even voice, his name on the screens, twin screens on. BUILD.md says to start from it, and notes that his wake word is still "Hey TARS" until a "Hey CASE" model is trained.

## 0.66.1 (2026-12-24)
- **Left screen is a conversation thread:** each thing he says starts on a new line ("> ...") below the last and types out at his speaking pace; when the screen fills, older lines scroll off the top. Same small font as the readout.

## 0.66.0 (2026-12-24)
- **The twin 2.4" screens work:** a driver for the two Waveshare ILI9341 screens in the twin-screen lid (SPI, left on CE0, right on CE1, shared DC/RST, backlight on GPIO 18's PWM). To the rest of TARS they're one 480x320 screen; each is only sent a new picture when it changes. display_kind "twin" is the default; "fb" keeps the old single framebuffer screen.
- **Left screen types out his words** at the pace he says them (from the length of each spoken clip), with a blinking cursor; "LISTENING..." after the wake word; anything he show()s stays up.
- **Right screen is a system readout:** his name and state, honesty and humor, all four leg positions, CPU temperature and the time, over slowly scrolling columns of figures. No bars.
- **One colour**, the film's cyan by default (screens_color), small monospaced text inset from the edges. CASE's Pi can set screens_name "CASE" and his own colour.
- **Pi setup:** turns SPI on (after a reboot) and installs python3-spidev, gpiozero and lgpio if they're missing.

## 0.65.0 (2026-12-24)
- **Move speed slider:** on the Leg calibration page, 0.5x to 3x (1x = as before, a step forward in about 2.8 s; 2x about 1.4 s). Saved on his Pi (move_time_scale in tars.json) and used straight away.

## 0.64.2 (2026-12-24)
- **Leg calibration, test and margin:** ◀ here on an end backs off 10 toward neutral by itself (a tick box, on by default), so no servo is set against its stop. New test buttons on the same page: Stand, One step forward, One step back and Stop.

## 0.64.1 (2026-12-24)
- **Leg calibration tips on the page:** set the ends on the stand and back off about 10 from where it binds; set neutral with him standing on the floor; left and right numbers run opposite ways; release when done.

## 0.64.0 (2026-12-24)
- **Leg calibration as a table:** one row per servo, with columns Neutral (hold) for all four, Fully up and Fully down for the two height servos, and Front swing max and Rear swing max for the two swing servos. Each row has its own slider, ±10 and number box to move it; each setting has a number box, ◀ here (use where the servo is now) and go. Go to neutral moves all four there.
- **Neutral is where he stands:** every move's standing position (and the end of every move) is now each joint's neutral setting, not just halfway between its ends. If neutral isn't between the two ends, halfway is used, as before.

## 0.63.1 (2026-12-24)
- **Leg calibration, guided:** one joint at a time (tabs across the top, ✓ when both ends are set). Each has a plain instruction, a slider with −10/−1/+1/+10 buttons and a number box, and three big cards (Up/Down or Forward/Back, and Assembly) showing the saved value and any new one, with Set ... here and Go to buttons. Everything sits on a fixed grid so nothing skews.

## 0.63.0 (2026-12-24)
- **Leg calibration, clearer:** every saved value (each joint's two ends and its assembly position) now has its own number box. Type a new number, or press ◀ here to copy where the servo is now; changed boxes turn orange and Save says how many it will save. Dragging a slider no longer redraws the page under your finger.
- **Hold the legs after each move:** a tick box on the same page. Off (the default) the servos go limp between moves, which on his stand lets the legs swing down after a step; on, they stay at standing. Saved in tars.json.

## 0.62.0 (2026-12-24)
- **Voice training gets the graphics card:** while a voice is training, his own mind steps off the card (like gaming mode) and Claude answers, instead of the two fighting over it until his mind times out and training crawls. His mind comes back on its own a couple of minutes after training stops.

## 0.61.1 (2026-12-24)
- **Leg calibration fix:** after moving a slider, the end buttons stopped recording (the page lost the setting names), so Save always said nothing had changed. The page now keeps them, and the Pi sends them with every answer. Save's message also says what to do when nothing's set yet.

## 0.61.0 (2026-12-24)
- **Leg calibration in Endurance:** a new Leg calibration page, for TARS or CASE. Each of the four joints has a slider and a number box (0-600, TARS-AI units); the servo goes there as you drag or when you press Enter. Buttons set where it is now as that joint's Up/Down (or Forward/Back) end or its assembly position; Save writes them into tars.json on his Pi and his walking uses them straight away, no restart. Also Hold assembly position (for fitting the horns) and Release. Pi: new GET /calibration and POST /calibrate_legs.

## 0.60.0 (2026-12-24)
- **Bass and Less tin in the voice tuner:** two new sliders for the trained voices. Bass adds up to 12 dB below about 180 Hz for a bolder, fuller voice; Less tin takes up to 9 dB out of the boxy, phone-like band around 1.7 kHz. Loudness stays the same and nothing is cut off. Saved with the rest of the tune, used on the PC and sent to the body with "Use trained on body". Works for TARS and CASE.

## 0.59.6 (2026-12-24)
- **Robot chats don't stall:** once one robot is talking with the other in the group chat, every reply goes back to him, named or not (before, a reply only went across if it named him or asked a question, so conversations stopped as soon as one of them answered without saying the other's name). They still stop when one replies NOTHING, when G presses Interrupt, or at the cap on Claude's turns.

## 0.59.5 (2026-12-24)
- **Claude Coder:** the builder's chat bubble reads CLAUDE CODER, and his messages introduce him to the robots as Claude Coder.

## 0.59.4 (2026-12-24)
- **Fillers aren't conversation:** the other robot's thinking fillers ("Almost.", "Stand by.") are left out of what each robot sees of the chat, so TARS doesn't answer CASE's "Almost." as if CASE said it.

## 0.59.3 (2026-12-24)
- **Claude gets his own chat bubble:** messages from Claude the builder are written as "Claude" in the transcripts, not as G, and show in the chat window in their own color, labelled CLAUDE · BUILDER. The robots' conversation history shows them as Claude's too, so they don't take him for G.

## 0.59.2 (2026-12-24)
- **Endurance fits the screen:** three pages instead of one long scroll. Robots & settings (both units, power, behavior, Builder access, maintenance), Voice training, and People. It remembers the page you were on. Long "who he's becoming" lists and the builder log scroll inside their own cards.

## 0.59.1 (2026-12-24)
- **Builder access:** Claude can talk in the group chat with both robots, not just one at a time.

## 0.59.0 (2026-12-24)
- **Builder access:** a new Builder card in Endurance lets Claude (the one in G's claude.ai chat) in for 15 min to 2 hours: he can read both chats and settings, message TARS or CASE (marked as from him, not G), and change a few Endurance settings. G can also open it from the claude.ai chat, and a tray notice says so. Shut after every restart and update, shuts itself when time's up, Close now any time, and everything he does is logged on the card.

## 0.58.3 (2026-12-23)
- **CASE is direct, not quiet:** his character now says to give everything that matters, fully, then stop. No padding, but no clipped half-answers either. His low humor end is "just the facts" rather than bare answers.
- **They can start talking to each other on their own:** in an idle moment, when the other robot's brain is running, a new choice is to chat with him in the group chat (G can read it there, and the other may answer). Both characters now say they can start a conversation with each other any time.

## 0.58.2 (2026-12-23)
- **CASE doesn't joke:** for him the humor setting is how much he opens up. Low is bare answers; higher adds a sentence of context or a quiet observation, still brief and conservative; at the top, a dry understatement now and then. No jokes, bits or teasing at any level, and no joke tagged on when his humor goes up. TARS is unchanged.

## 0.58.1 (2026-12-23)
- **Every setting change is repeated back with "Confirmed.":** volume, mic, speaking speed, a mood's voice or speed, filler timing, as well as humor, honesty and mode. The tools hand both minds the exact line ("Volume, 40 percent. Confirmed."), and both are told to say it back whenever they change anything.

## 0.58.0 (2026-12-23)
- **Base personalities:** TARS and CASE each get a full base (one line, core traits, how they talk, humor, what they care about, with Gabe, with each other, under pressure, and what they never do), from the doc G approved. It's the same at every start.
- **Who he's becoming:** each robot keeps his own short list of how he's changed, in his own words (`becoming()`, `who_i_am_becoming()`, `drop_becoming()`, for both minds and in idle moments). It rides on top of the base; changes that would replace him, or drop his never-lines, are refused. Endurance shows each robot's list on his card, with ✕ to drop an item.

## 0.57.1 (2026-12-23)
- From G's edits: TARS drops "Affirmative." from his fillers; CASE says nothing at first, then "Still on it.", "Bear with me." or "Almost." once an answer passes 12 s; CASE's wake reply is just "Yes?" (set on his Pi: docs/BUILD.md).

## 0.57.0 (2026-12-23)
- **Fillers that get worse the longer you wait:** two more steps after the first two: at 25 s ("longer") and 45 s ("longest"), drier and darker each time ("If I had fingers, I'd be drumming them."). TARS starts with many more lines in each kind (G's file got them added, kept as fillers.json.before-more-lines).
- **CASE gets his own, and hardly any:** straight to the point. Nothing while he just thinks, "Working on it." only if it runs past 25 s, and one plain word when he looks, searches or moves. His character now says his tone stays level whatever's happening.

## 0.56.0 (2026-12-23)
- **Mood speeds in Endurance:** under the voice tuner, each of his eight moods has a tick box, a speed slider (60-150 %) and ▶ to try it with the tuner's line. Unticked, a mood just follows his tuned pace; ticked, it gets its own speed on top of it. Changes save at once on the PC and go to his body (now if he's on, or when he next connects: Endurance's settings win). Works for CASE too.

## 0.55.4 (2026-12-23)
- **Mood speeds work with the tuned pace:** with the trained voice, a mood's speed (and a line type's, like replies) now goes on top of the pace you tuned: 100 % is his tuned pace, 120 % a fifth quicker than that. Before, any mood or line speed replaced the tuned pace with the raw speed of the recordings. The community voice works as before.
- **The PC voice uses his mood speeds too:** each time his body connects, the brain keeps a copy of its mood speeds, so his voice on the PC speakers keeps them while the body's off.

## 0.55.3 (2026-12-23)
- **Chat replies are spoken with the body off:** typing to him while his body's off went down an older path that answered in the chat window only, so you heard his fillers but never his reply. That path now says the reply on the PC speakers too (with Voices on the PC on, unless muted), in his voice and speed.
- **The brain tells the PC voice the body's off** as soon as it starts waiting for him, so even the first filler after a restart doesn't sit waiting on the body and come out after the reply. It hands back to the body when he connects.

## 0.55.2 (2026-12-23)
- **Fillers come before the answer again (body off):** every line used to try the switched-off body first, and every 20 s that try waited seconds for no answer, so a filler meant to cover the wait came out after the reply. Now, once the body misses, lines go straight to the PC speakers, and a quick background check (every 10 s) notices when he's back on.

## 0.55.1 (2026-12-23)
- **One Endurance, one chat window each:** opening Endurance (or a robot's chat window) when it's already open brings that window to the front instead of opening another. The chat windows are titled "TARS chat" / "CASE chat".
- The PC voice notes in the log what it says (how long each line took to make), when it's hushed and when it's muted, to track down replies that weren't heard.

## 0.55.0 (2026-12-23)
- **Warm overdrive for the trained voice:** the old overdrive cut his voice down to 16 kHz and flattened every peak, which also chopped off the quiet ends of words (G heard it straight away). The trained voice now overdrives on a smooth curve at its own rate: the vowels grit up, the "t"s and "s"es stay. **Hard clip (TARS-AI style)** in the tuner brings back the old harsh kind. The community voice keeps the TARS-AI sound.

## 0.54.8 (2026-12-23)
- **PC speakers: a beat of quiet before and after each line** (0.25 s / 0.2 s). Many PC sound cards (USB, HDMI, Bluetooth) wake a fraction of a second late and swallowed the first syllable.

## 0.54.7 (2026-12-23)
- **"Maximum recursion depth" on Play:** with thinking sounds but no real "hmm", a "Hmm" in a line was handed back to be spoken as a word, which saw the "Hmm" again and handed it back, forever. The fallback word is now just said.

## 0.54.6 (2026-12-23)
- **The trained voice wouldn't load on Windows:** its settings file has phonetic (IPA) letters in it, and Windows read it in its old codepage instead of UTF-8, so the tuner, Hear trained and the PC fallback voice all failed with the trained voice. It's read as UTF-8 now (on the Pi too).
- **Voice panel status:** a spinner while a line is being made, moving bars while it plays, a tick when it's done, the reason in red if it fails. It only shows on the voice panel, for the robot picked there, and these buttons no longer pop up a toast at the corner.

## 0.54.5 (2026-12-23)
- **Voice buttons say what happened:** Play (tuner), Hear current/trained and Hear thinking sounds show "making it...", then "played on the PC speakers" or why they couldn't, on Endurance's voice panel, and write any error to the brain log. Before, a failure was silent.

## 0.54.4 (2026-12-23)
- **Turning down a thinking sound:** rename it (`rejected-hmm_1.wav`) and it's no longer played, and Find thinking sounds leaves it out from then on (remembered in `rejected.json`). The first harvest's only "hmm" turned out to be him singing.
- A "hmm" with no real hmm to play is said as before, instead of borrowing an "uh"; "um" and "uh" can still stand in for each other.

## 0.54.3 (2026-12-23)
- **Thinking sounds show their progress:** Endurance's voice panel shows a live line (which recording it's on, how many it found, done), and each step goes in the brain log too.

## 0.54.2 (2026-12-23)
- **Settings stopped resetting themselves (the real reason CASE kept switching off):** saving one setting opened settings.json for writing (which empties it) before reading it back, so it read nothing and wrote every other setting back to its default. Any save (switching a robot on, the shortcuts note after an update) reset the robots list to just TARS, and Whisper to small.en. Now it reads first, keeps everything, and swaps the new file in whole. G's settings were put back.

## 0.54.1 (2026-12-23)
- **CASE starts quicker after an update:** an old copy holding his lock is asked to quit straight away (it used to wait 30 s, long enough for his card to look stuck and invite a click that switched him off for good). Each time a robot's brain is switched on or off, the log says so, with the list of robots that will start next time.

## 0.54.0 (2026-12-23)
- **Memory reranker:** search_memory takes a second look at its top 20 hits. A small cross-encoder (ms-marco-MiniLM-L-6-v2, Apache 2.0, the 23 MB quantized ONNX copy) reads the question beside each one and scores how well it answers it; that decides the order, with newer memories still tipping close calls. Downloaded by itself into `.claude_tars\models\rerank` the first time, runs on the processor in a few tenths of a second, and if it's missing or fails, search works as before.

## 0.53.0 (2026-12-23)
- **Voice tuner:** Endurance's voice panel has sliders for the trained voice: overdrive, pace, flow, the gap between sentences, room, and breaks at commas. **Play** says a line (yours, or a test line with a "hmm" in it) on the PC without saving; **Save** keeps the settings in `trained-voice.json` beside the voice, so the PC uses them straight away and **Use trained on body** takes them to the Pi (the Pi checks every setting is in range).
- **Update nudge:** every two hours the tray checks GitHub. When there's newer code it pops up a notice once, adds "★ New update ready: install it now" to the top of the tray menu, and lights up Endurance's Update button.

## 0.52.0 (2026-12-23)
- **Real thinking sounds:** Piper reads a written "Hmm" or "Um" as a word, and the trained voice never learned them (its transcripts leave them out). **Find thinking sounds** (Endurance's voice panel, or tray → Voice training) listens to his recordings again with Whisper told to keep the "um"s, and cuts out up to 10 clean ones each of hmm, um and uh, only from stretches kept as his voice. From then on any "hmm", "um" or "uh" in a line plays one of them, with the same grit and room as his voice. On the PC that starts straight away; **Use trained on body** sends them to the Pi too (`/voice_upload?file=hesitations/hmm_1.wav`). **Hear thinking sounds** plays a test line. Kept beside the trained voice, personal use only, never in the repo. Run it after training: it uses the graphics card.

## 0.51.0 (2026-12-23)
- **Knows when you've stopped talking:** after "Hey TARS" the body now uses Silero VAD (a 2 MB voice detector, MIT licence, downloaded by itself the first time) to tell your voice from room noise. A fan or the TV no longer keeps him recording, a quiet word still counts, and he allows a little more room (1.1 s) for a breath mid-sentence. Without the model, loudness is used as before. `wake_vad` in tars.json turns it off.
- **Memory, newer first:** search_memory gives newer memories a little more weight (halving every 14 days), a lot more when you ask about "last time" or "recently", and shows what it found oldest first so a story reads in order.

## 0.50.2 (2026-12-23)
- **CASE really comes back after updates now:** stopping his brain only ended Windows' small Python launcher, and the real brain kept running underneath, holding his lock. So after every update the new CASE couldn't start. The tray now ends the whole process tree, and if an old copy is still holding on after two tries, it asks that copy to quit (through his lock, the same way "Stop TARS always" does) and takes over.

## 0.50.1 (2026-12-23)
- **Windows open at the right size:** Endurance and the chat window size themselves to fit what's on them when they open (never bigger than the screen, and moved back onto it if needed). You can still resize them by hand.

## 0.50.0 (2026-12-23)
- **The Control Center is now Endurance:** window title, sidebar, tray item, the chat window's button and the shortcuts. The old "TARS Control" shortcuts are swapped for "Endurance" ones by themselves (one you'd deleted stays gone).
- **Your own backdrop:** save a picture as `backdrop.jpg` (or .png/.webp) in `.claude_tars` and Endurance shows it behind the cards instead of its drawn black hole. It stays on the PC, never in the repo.

## 0.49.4 (2026-12-23)
- **CASE stays on through updates and restarts:** after an update the new copy of CASE's brain could start while the old one was still closing, see it, and quit, while the tray still thought he was on. One click then "turned him off" and forgot him. Now the new copy waits and tries again, a brain that stopped by itself shows as off, and one click turns him on. (G's settings were set back to start CASE.)
- **Cards don't flicker or stay empty:** looking for a switched-off body (CASE's `case.local`, or TARS's address) could take longer than the Control Center waited, so TARS's card blinked out and CASE's never filled. The chat app now looks for the body in the background, and the Control Center keeps each robot's last answer for 30 seconds.
- **Control Center looks:** a black hole drawn behind see-through cards (drawn once, so nothing runs while you game), TARS's name in his amber like CASE's in teal, and TARS first on the voice-training switch.
- Logs name the right robot ("Waiting for CASE to be switched on...").

## 0.49.3 (2026-12-23)
- **Control Center:** CASE's "BODY OFF · PC ONLY" and eye now dim like TARS's when his body is off, the same as in the chat window. They light up when his body answers.

## 0.49.2 (2026-12-23)
- **Trained voice settings of his own:** the trained TARS voice no longer borrows the community voice's steady beat and comma breaks, which made each word come out on its own. It gets Piper's natural timing (`voice_trained_steadiness` 0.15), one piece per sentence (`voice_trained_split_commas` off), shorter sentence gaps (0.35 s) and a little speaker overdrive (`voice_trained_drive` 1.25). Body and PC use the same settings; on the PC, `"trained_voice": {"drive": 1.4, ...}` in settings.json tries others without touching the Pi. A starting point, to tune by ear once training finishes.

## 0.49.1 (2026-12-23)
- **His own mind learns from Claude's answers now:** when the local mind replies, it gets the two or three saved Claude answers that best match the question (by BM25, plus a check that they share real words) as examples in its prompt. So the lessons start helping straight away, before any proper training.

## 0.49.0 (2026-12-23)
- **CASE mirrors TARS:** the Control Center's power column and the tray (Robots → CASE's body) give CASE the same Sleep/Wake, Update body, Recalibrate, Reboot Pi and Shut down as TARS, through his own Pi once he has one (greyed out until it answers). His card shows the same lines as TARS's (systems, today, body, voice), and his status reads AWAKE / ASLEEP / BODY OFF · PC ONLY like TARS's. The chat window gives CASE New chat and Gaming mode too.
- **Long memory, `search_memory`:** both minds can search every conversation, the whole diary and the notebook, by words (BM25) and by meaning (Ollama's nomic-embed-text, downloaded by itself), merged by reciprocal rank fusion. New conversations are indexed overnight.
- **Hearing:** `whisper_model` can be `large-v3-turbo` (far fewer mishearings on a graphics card); it drops back to small.en on the processor (gaming mode) or if the model won't load. G's PC is set to it.
- **Trained voice on the body:** compare the current and trained voices on the PC, send the trained one to the Pi and switch (Pi: `/voice_upload`, `/voice_use`), or go back. The community voice is never removed.

## 0.48.0 (2026-12-23)
- **Voices on the PC's speakers:** when a body is off (CASE: no body yet), the robot talks through the PC instead, in his trained voice if there is one, otherwise the TARS-AI community voice (TARS) or a stock Piper voice (CASE). It uses the body's own voice code; piper-tts and the voice download themselves the first time. The body takes over again when it's back.
- **MUTE** next to each robot's name in the chat window (and in the Control Center): no sound from the PC or the body, text still shows. Interrupt also stops PC speech mid-sentence.
- New **VOICE** line in each robot's telemetry: BODY, PC SPEAKERS or MUTED.
- Control Center: **Voices on the PC** switch.
- Pi: `/say` takes `silent` (muted): noted and shown on his screen, no sound.

## 0.47.0 (2026-12-23)
- Voice training: recordings with two people (an interviewer and him) are split by voice when prepared, so only his stretches become clips and nobody else's lines end up inside them. "Him" is whoever talks most, or, once you've checked 8 or more clips, whoever matches those.
- New **Redo this recording** button on each clip: cuts that recording again the new way. Its unexported clips are replaced; exported ones are kept.

## 0.46.1 (2026-12-23)
- People: renaming G keeps him marked as the owner, so he isn't listed twice (as G and by his new name). Fixed on G's PC too, where Gabe had lost the mark.

## 0.46.0 (2026-12-23)
- New **Control Center**: everything in the tray as an app window, in the chat window's style. Both robots' status; power for TARS and CASE (CASE's body buttons are ready for when he has a Pi); voice training with live progress, time left and finish time; behavior switches; people; maintenance. Risky buttons ask in the window first.
- Opens from the tray (**Control Center**), the chat window's **⚙ Control** button, or the new **TARS Control** shortcut in the Start menu and on the desktop (made once). The shortcut starts the brain if it isn't running. Closing the window leaves everything running in the tray.
- Voice training keeps a copy of its output in `voice-training\train.log` for the progress panel.

## 0.45.7 (2026-12-23)
- Voice training: holds back 5% of clips for checking, so Piper has the `val_mel` score it saves checkpoints by (with none held back it warned it couldn't find it).
- Default run is 3000 epochs (~7 hours on an RTX 4070 with ~350 clips), since Piper warned 1500 was too few vocoder passes.

## 0.45.6 (2026-12-23)
- Voice training setup: comments out Piper's `@torch.jit.script` decorators, which PyTorch doesn't have on Python 3.14 (only a speed-up).

## 0.45.5 (2026-12-23)
- Voice training buttons in the tray: the distro name is no longer in quotes (wsl.exe read the quotes as part of the name, so it said "no distribution").

## 0.45.4 (2026-12-23)
- Voice training setup shows download progress for the big PyTorch install instead of sitting silent.

## 0.45.3 (2026-12-23)

- The voice training launcher (.bat) is written with plain Windows line endings; it had doubled
  ones (\r\r\n).

## 0.45.2 (2026-12-23)

- Voice training buttons always use Ubuntu in WSL, not Docker Desktop's own small Linux
  (docker-desktop), which is often the default and has no bash: that's why nothing ran. If
  something's missing, a message box now says what, instead of failing silently.

## 0.45.1 (2026-12-23)

- Voice training buttons: the window now stays open (it runs from a small .bat with `cmd /k`),
  so you can see how setup or training went, or what went wrong. Before, the command was passed
  through cmd, start and WSL with nested quotes, got garbled, and the window closed at once. The
  tray's own WSL checks no longer flash console windows.

## 0.45.0 (2026-12-23)

- **Voice training, step two: the training itself, from the tray.** Robots → Voice training:
  - **Set up voice training (one time)**: installs Piper's trainer (piper1-gpl) in WSL, builds
    it, checks the graphics card, and downloads the English voice it fine-tunes from.
  - **Train CASE's voice (overnight)**: copies the exported clips into WSL and fine-tunes on the
    graphics card (`--model.warmstart_ckpt`, up to 1,500 epochs), in its own window; closing it
    stops, and training again carries on from the newest checkpoint.
  - **Make CASE's voice from training so far**: exports `CASE.onnx` + `.onnx.json` and a
    `sample.wav` to listen to, into `.claude_case\voice-training\model`.
  - The same for TARS, if his voice is ever retrained. Scripts in `brain/voice_train`.
- Shell scripts always check out with Linux line endings (`.gitattributes`), so they run in WSL.

## 0.44.0 (2026-12-23)

- Voice training works for TARS too, ready if his voice is ever retrained: tray → Robots →
  Voice training → "CASE's voice..." or "TARS's voice (retrain)...". Each has its own drop
  folder and dataset (`.claude_case\voice-training`, `.claude_tars\voice-training`), and the
  page switches between them (TARS's in orange, CASE's in teal). One recording batch is
  prepared at a time, since they share the speech model.

## 0.43.1 (2026-12-23)

- Voice training page: after **Export for training**, the clips you've reviewed leave the list
  (kept ones go in the dataset, unticked ones are left out), and the old "Done: N new clips"
  message clears. The list then only shows what's new since; **Exported** shows the rest. Each
  export adds to the dataset, so it keeps growing, and the top shows minutes exported and the
  running total.

## 0.43.0 (2026-12-22)

- **CASE's voice training, step one: the clips.** Tray → Robots → "CASE's voice training..."
  opens a page that does the busy work:
  - **Open drop folder**: `.claude_case\voice-training\raw`. Drop recordings of the voice in
    (wav, mp3, m4a, mp4 and more).
  - **Prepare new recordings**: each new recording is cut at the pauses into 2-15 s clips,
    evened out in loudness, and transcribed on this PC. Clips whose voice sounds unlike the
    rest (an interviewer) are unticked and flagged, using the voiceprint model from People.
  - **Review**: listen to each clip, fix its line so it matches exactly, untick bad ones;
    filters for "Not him?", "Not checked" and "Kept", and a running total of minutes kept.
  - **Export for training**: `dataset\wavs` + `metadata.csv`, the format Piper trains on.
  Training the voice itself (on the graphics card, in WSL) comes next. Personal use only.

## 0.42.0 (2026-12-22)

- TARS and CASE can start a conversation in the group chat themselves: a new tool,
  group_message(text), for both minds. It goes in the Both chat for G to see and to the other
  robot, who can answer, and on they go as usual. Before, they could only answer when someone
  spoke to them there ("I have no tool for the group chat", TARS, 19:16).
- CASE's instructions are made from TARS's: mentions of CASE in them now become TARS in his
  copy, so he reads "the group chat with TARS", not with himself.

## 0.41.1 (2026-12-22)

- "Knock, knock" after every sentence: after the knock-knock game he'd written himself a lesson
  saying "When humor level is 75%, end the response with a knock knock joke", and he follows
  his lessons in every reply. That lesson was removed from his list, and lessons can no longer
  be fixed scripts ("end every reply with...", "always tell a joke..."): lesson() refuses them,
  the nightly review is told not to write them, and any that slip in are ignored.

## 0.41.0 (2026-12-22)

- Darker humor at everyday levels (61-80%, where 75 sits): regular dry jokes now come with a
  dark streak, mock-sinister robot asides ("I'm not going anywhere. Yet.", "Both eyes. All
  night."). The full twisted style is still at 95-100. CASE stays dry.
- Variety: no knock-knock jokes unless G starts one, and no reusing a joke, or the same kind
  of joke, already made today. (A knock-knock game earlier in the day had him stuck on them.)

## 0.40.2 (2026-12-22)

- He no longer hears himself. After a spoken answer the mic stays open a few seconds for G's
  reply; if he started talking during that time (answering something typed in the chat, or a
  filler line), the mic recorded his own voice and he answered himself, round and round.
  - Pi: the follow-up recording stops the moment he starts talking (keeping anything G already
    said), and his own voice is never recorded after "Hey TARS" either.
  - PC: anything heard that closely matches what he said in the last minute (fillers too) is
    treated as his own echo and ignored ("heard his own voice" in the log). A short "yes" from
    G after his "Yes?" still counts.

## 0.40.1 (2026-12-22)

Fixes from today's logs and chats:
- CASE answered one message twice: TARS's window gave up on CASE's brain after 2 s while it was
  still checking for a body, so the message looked lost and was sent again. It now waits up
  to 15 s.
- A robot no longer copies the other's line into his own reply ("TARS: I am aware of the
  updates..." from CASE): a leading name and the repeated line are dropped.
- Banter between the robots no longer goes to Claude when the made-up-action check fires
  ("I'm initiating a protocol, CASE"); that check is for things said to G. "Initiating..."
  isn't counted as a claim any more (it's a TARS joke).
- When his body can't be reached (restarting after an update, off Wi-Fi), his tools now say so,
  instead of a bare "timed out" that he took to mean his camera had failed.

## 0.40.0 (2026-12-22)

- They take turns speaking. In the Both and Live chats, before a robot speaks he asks the
  other robot's brain whether his speaker is still playing (`/api/speaking`, from the Pi's own
  "speaker done" report) and waits until it's finished, for up to 45 s. A robot with no body
  yet (CASE, for now) never counts as speaking, so nothing waits on him.

## 0.39.3 (2026-12-22)

- Filler lines ("Working on it.", "One moment.") always show small in the chat window, from
  either robot, in his colour, instead of as full messages. They're now marked as fillers where
  they're written (the Pi's transcript, or the PC's when his body is off), so the window doesn't
  have to guess from whether he looked busy at that moment. Lines from before this update
  still show as they were.

## 0.39.2 (2026-12-22)

- His own mind is preferred again in the chats. Since the chats started carrying their history,
  the "does this need Claude?" check was reading the whole history too, so an old "walk",
  "turn" or "recorded" in it sent every reply to Claude (that's why TARS and CASE stayed on
  Claude until its 6 turns ran out). It now checks only the message being answered, and the log
  says which word sent something to Claude.

## 0.39.1 (2026-12-22)

- No turn limit when TARS and CASE talk to each other on their own minds: they carry on as long
  as they like, until one has nothing to add or you press Interrupt. Only turns Claude answers
  are capped, at 6 per conversation, so they don't use up the plan talking to each other.

## 0.39.0 (2026-12-22)

- One chat knows what was said in another. Before answering, each robot is shown the last few
  lines of his other chats today (his own, Both, Live), like a person in several group chats.
  Ask him something out loud, then text "what did you mean?", and he knows. Another robot's
  private chat with you is still never shown to him.
- His own tab shows his live talk too, marked LIVE. The Live tab still has everything said out
  loud to either of them.

## 0.38.1 (2026-12-22)

- CASE's panel no longer blinks. TARS's window used to ask CASE's brain for his details on
  every refresh and gave up after 1.5 s; CASE's brain was often slower than that, because it
  kept searching for a body he doesn't have yet. Now the window asks in the background and
  keeps his last answer (for up to 30 s), and a robot with his body off only looks for it
  every 10 s.
- With his body off, a robot's mode, humor and honesty still show (from his brain).

## 0.38.0 (2026-12-22)

- TARS and CASE can talk to each other in the Both chat. When one names the other in a reply
  (or answers him with a question), it goes to the other, who's told it's him talking, not G.
  They keep going for up to 6 turns, or until one of them has nothing to add (he replies
  NOTHING and stays quiet). Your next message starts a fresh conversation.
- **Interrupt** button above the text box in Both and Live: the back-and-forth stops at once.
- Each robot has his own thinking bubble, labelled and in his colour. In a one-to-one chat
  only that robot's shows.
- The other robot's lines passed along show once in the chat window, and the Pi notes who said
  them (an update from the tray is enough).

## 0.37.1 (2026-12-22)

- Docs brought up to date so anyone can build one the way we have it. A new front page, a
  start-to-finish build guide (`docs/BUILD.md`), and `docs/HOW-THEY-THINK.md` on the two minds,
  personality, memory, learning, idle moments, chats and who's who, where it's all kept, and
  how to get the pieces this repo leaves out. The PC and Pi readmes are refreshed (Ollama setup,
  CASE, the chat tabs, updates without SSH).
- Fixed: the nightly memory backup only ever copied TARS's folder, and CASE's brain would have
  written over TARS's zip. Now each robot backs up his own folder (`tars-memory-DATE.zip`,
  `case-memory-DATE.zip`).

## 0.37.0 (2026-12-22)

- No more SSH for updates. The Pi's system settings (the reboot/Wi-Fi permissions, Wi-Fi
  settings, the fan's PWM line, kept logs) moved into `pi/setup-system.sh`, which the service
  now runs as root every time TARS starts, right after pulling new code. So the tray's
  "Update everything now" covers them. Run `install-service.sh` once more to switch this on;
  after that it's never needed again.
- Fixed: install-service.sh only made the kept-logs folder when removing the service, not when
  installing it.

## 0.36.0 (2026-12-22)

- Group chat and Live follow names. In the Both chat, "CASE, ..." means only CASE answers
  (TARS still sees it), "TARS, ..." only TARS, and "you two" / "y'all" / "guys" / no name means
  both. Out loud, "Hey TARS, what do you two think?" gets TARS's answer and is passed on to
  CASE, who answers after him. The TARS and CASE chats stay one-to-one, even if you mention the
  other by name.
- When both answer, TARS goes first and CASE waits for him, so they don't talk over each other
  and CASE hears what TARS said.
- Who's who: in Both and Live, each robot is told who's who (G, TARS the deadpan one, CASE the
  quiet one), sees the other's lines marked with his name, and is told to speak only for
  himself.
- What you type in the Both chat is marked "group" in the transcript, so the window and both
  brains always know which chat it was. Needs the Pi update (install-service.sh).

## 0.35.0 (2026-12-22)

- Each robot keeps the chats he's in apart in his head too: his own chat with you, the Both
  group chat, and Live (out loud) each have their own conversation, Claude session included,
  and switching between them picks each back up where it was.
- Before answering, he's given that chat's last lines today, so in Both and Live he sees what
  the other robot said, and a chat carries on after a restart. Private chats stay private:
  TARS never sees your CASE-only chat, and CASE never sees yours with TARS.
- The Live tab has a mic button for each of them when CASE is on (TARS mic, CASE mic).

## 0.34.0 (2026-12-22)

- Separate chats, like group chats on a phone: TARS, CASE, Both and Live tabs at the top of the
  chat window. Each shows only its own conversation; the tab you're on is who you're talking
  to (replaces the To buttons). Live is everything said out loud and the answers, with a Mic
  button instead of a text box. A red count shows new messages in the other tabs. CASE and
  Both only appear while CASE is on.

## 0.33.0 (2026-12-22)

- TARS / CASE / Both buttons above the chat box (shown when CASE is on), so you don't have
  to type a name. The box and Send button turn teal for CASE. It remembers your pick, and a
  name typed at the start ("CASE, ...") still wins.

## 0.32.0 (2026-12-22)

- CASE gets his own column in the chat window when he's switched on: a mirror of TARS's,
  in teal. It has his status light, last look, telemetry (mode, mind, today, humor, honesty,
  floor, ahead, tilt, next idle moment), what he's wondering, his systems check and his own
  buttons (Look, Snap, Sleep, mode, Stop, Shut down). On a narrow window his column hides,
  and the chat keeps the room.

## 0.31.1 (2026-12-22)

- Wi-Fi watchdog never gives up now. Before, after 6 restarts in an hour it stopped trying,
  so after a trip outside TARS could sit offline for up to an hour once he was back in range.
  Now it waits longer between restarts while he's away (1 minute, then 2, 4, up to 5 minutes)
  and goes back to 1 minute as soon as he's on Wi-Fi again.
- NetworkManager is told to keep trying to rejoin forever (it gave up after 4 tries).
  Takes effect after running install-service.sh.

## 0.31.0 (2026-12-21)
- **TARS and CASE in one chat window.** While CASE's brain runs, TARS's window shows both: one conversation in time order, CASE's lines in teal, and a CASE panel in the side bar (state, mode, mind, today's count, humor). Start a message with "CASE," to talk to him, or "You two" for both; anything else goes to TARS. Your lines to CASE are marked "YOU → CASE". CASE's own window stays his alone.
## 0.30.0 (2026-12-21)
- Tray: a **Robots** menu. TARS is always on; **CASE** is a checkbox that starts or stops his own brain (his own folder and log, `.claude_case\brain.log`), remembered for next time, plus "Talk to CASE (chat window)". His Pi's address is `case_url` in settings.json (default `http://case.local:8080`); until his body exists, his brain just waits for it.
## 0.29.0 (2026-12-21)
- CASE's character, ready for when he's built: his own personality (the quieter one: earnest, steady, practical, with dry understated humor, leaving the sarcasm to TARS), his own humor examples and humor-up lines, and his name in every prompt both minds read. His Claude gets its own folder (`brain/robots/case`, made at start) with a CLAUDE.md built from TARS's, so how the body and tools work never drifts apart. "CASE mode" puts him in character. His brain and chat window run on their own ports, so both robots can run at once.
- Chat window: lines from either robot show as the robot, not as you.
- For TARS, nothing changes.
## 0.28.0 (2026-12-21)
- Groundwork for CASE: the PC brain now knows which robot it's running for (`tars_robot.py`, `TARS_ROBOT=case`). Each robot keeps his own notebook, diary, lessons, wondering list, voices, idle moments, transcripts, usage and training examples in his own folder (`.claude_case` for CASE); the PC's shared things (gaming mode, hearing fixes, the people they know, sound effects, Claude's status, PC settings) stay in `.claude_tars`. Nothing moves or changes for TARS.
## 0.27.0 (2026-12-21)
- "Hey TARS" feels more natural. He often recognizes "Hey TAR..." before the "-S" is out; now he waits for a short gap (0.3 s) before his "Yes?", so he doesn't answer over you. If you keep talking straight on ("Hey TARS, what time is it"), there's no "Yes?" at all: what you said is taken as the question.
## 0.26.2 (2026-12-21)
- Chat window: the "PROCESSING / THINKING / COMPUTING" sign no longer hangs under his last answer for up to two minutes. A fast reply (his own mind, or a quick command) landed before the window ever saw him "thinking", so it never cleared.
## 0.26.1 (2026-12-21)
- Local mind: never decides the camera is off from a note or an old failure; it calls look() and goes by the answer. (A "camera offline for a few days" note had him refusing to look while the camera worked.)
## 0.26.0 (2026-12-21)
- Pi: **Wi-Fi watchdog.** Every 15 s he pings the router; after a minute with no answer he turns his Wi-Fi off and on, then gives it 90 s to rejoin (at most 6 times an hour). Fixes the dropouts where he kept running ("Hey TARS" worked) but the PC couldn't find him until a power-cycle. The self-check mentions it once it has had to step in.
- `install-service.sh`: allows `nmcli radio wifi off/on` for the watchdog, and keeps the system log across reboots so a dropout can be looked into afterwards. Run it once more.
- PC: the hello after a restart waits up to 2 minutes for him to come back, so updates no longer end with a silent start.
## 0.25.1 (2026-12-21)
- Local mind: the made-up-action check no longer trips on "I see." / "I see, ..." or on just mentioning the camera ("hold it in front of my camera"). It still catches "I see a spool of solder" without a look. About a third of today's catches were these figures of speech, each costing a retry or a Claude call.
- Idle moments: with no picture, he's reminded that the time, his notebook, his wonderings and today's talk are senses too. All 19 of today's moments chose nothing because the camera was off.
## 0.25.0 (2026-12-21)
- Local mind: **watch()** too, the short video clip (frames side by side plus the motion map), so "is the printer moving?" or "watch the door" no longer has to go to Claude.
## 0.24.0 (2026-12-21)
- Tray: **Reboot TARS's Pi...** reboots the whole Pi (for a stuck camera or a sound card that dropped off), after asking. He says "Rebooting. Back in a minute." and comes back on his own.
- Pi: `POST /reboot` (`{"confirm": true}`); `install-service.sh` now allows `systemctl reboot` as well as poweroff (run it once more).
## 0.23.0 (2026-12-21)
- Voice: **at most one [beat] per reply**, the last one (where the punchline usually is); extra pauses are dropped before he speaks, from either mind. A pause after every sentence made him sound mechanical. The rules for both minds say so too.
## 0.22.4 (2026-12-21)
- PC: the nightly lessons review failed with "The filename or extension is too long": a whole day's transcript went on the command line, past Windows' limit. Long prompts now go to Claude Code through stdin.
## 0.22.3 (2026-12-21)
- CAD, upper lid: a closed hood behind the floor sensor's slanted window, so you can't see into the body through it (checked with the boards in: no line of sight gets through). The two windows now sit as a centred pair; the tilt sensor moved off to the side.
## 0.22.2 (2026-12-21)
- CAD: the distance and tilt sensors moved from the lower lid to the twin-screen upper lid, above the screens. The lower lid is where the battery straps on. Two small windows side by side; the floor sensor now aims 60° down from about 210 mm up, centred so it misses the legs. The lower lid goes back to the original. `make_sensor_lid.py` cradles take the plate thickness, angle and window size as settings.
## 0.22.1 (2026-12-21)
- Fan: fixed "Permission denied" at start-up. A newly switched-on PWM channel belongs to root for a moment until the Pi hands it to the gpio group; the fan now waits for that instead of giving up.
## 0.22.0 (2026-12-21)
- Pi: **fan control.** The fan on GPIO 13 (pin 33) follows the Pi's temperature: off under 45 °C, ramping to full at 70 °C, never below 30 % while on so it doesn't stall, a one-second kick to spin up, half speed at most while he's asleep unless he's hot. Status shows `fan`; the self-check has a "cooling fan" line.
- `install-service.sh` adds the hardware PWM line (`dtoverlay=pwm-2chan,...`) to `config.txt`: GPIO 13 for the fan, GPIO 18 for the screens' backlight later. Reboot once after.
## 0.21.0 (2026-12-21)
- Tray: **Recalibrate sensors...** re-records "upright" and the normal floor distance while he's running. Stand him upright on a flat floor first; it asks before it starts. No restart needed, and it clears a stuck "tipped over".
- Pi: `POST /calibrate_sensors` (refused while he's moving, or if the sensors aren't switched on). The sensor watch loop and calibration no longer read the sensors at the same time.

## 0.20.0 (2026-12-21)

**Loudness carries feeling**
- Each mood has its own loudness against his everyday level: anger +4 dB, surprise and fear
  +3, joy +2, curiosity +1, love -1, sadness -3. Either mind can change one with
  voice(mood=..., loudness=...), saved on the Pi. Pi: GET/POST /mood_loudness.
- [loud] and [soft] in a spoken line make just the next phrase louder (+4 dB) or quieter
  (-6 dB), until the next [beat]: "Humor setting, [beat] [loud] seventy five percent." Like
  [beat], they're never said, shown or written to the transcript.
- To leave room above, everyday speech now plays 4 dB below full (voice_base_db), after the
  grit, so the drive sounds the same. Raise the speaker volume a little to match.
- Both minds sound the same: his own mind's mood tags count again, under the same rule as
  Claude's (only for strong feelings), and it gets at most one tagged reply in three. Since
  0.9.1 only Claude's tags counted, so Claude's replies often came out in another mood's voice
  and speed.
- Lines the PC writes to the transcript no longer show [beat] or other marks.

## 0.19.0 (2026-12-20)

- Fix misheard lines in the chat window: everything G said by voice has a FIX button. Correct
  the text to what he actually said, then Save fix (or Save & ask again, so TARS answers the
  real question). The brain compares the two word by word and saves each changed bit as a
  hearing fix (as "no, I said..." does), adding the right words to his word list. Common little
  words ("it", "the") and whole new sentences aren't turned into fixes, so one correction
  can't start mangling everyday words. Every before/after pair is kept in
  `.claude_tars\hearing-corrections.jsonl` for training his speech-to-text later.

## 0.18.0 (2026-12-20)

- People can choose what he calls them. "Hey TARS, call me Gabe": he renames whoever's voice he
  just recognized for sure (and notes it in his notebook); if he isn't sure who's talking, he
  says so and changes nothing. Either mind has rename_person(); the tray's People menu has
  Rename... for each person. Voice and face carry over to the new name.
- G stays the owner whatever he's called: first in the People menu, no "are they OK with it"
  for his own relearning, and strangers are "not <his name>".

## 0.17.2 (2026-12-20)

- Learning a voice now waits until he's finished saying each line (and the echo's died away)
  before it listens. The Pi queues speech and answers at once, so it had been recording his
  own voice: the first voiceprint learned was his, not G's (cleared). Same wait before a face
  is learned. The tests now fail if he ever listens while still speaking.

## 0.17.1 (2026-12-20)

- Tray People menu: a submenu per person (G always first, even before he's learned), each with
  Relearn voice, Relearn face and Forget, then Learn someone new. Relearning anyone but G asks
  first that they're there and OK with it.

## 0.17.0 (2026-12-20)

**Knowing who's there** (opt-in, on the PC only)
- He can learn G and family, with their agreement and with them there, by voice and by face.
  Voice: he says five short lines and the person repeats them; face: a few looks while they
  face the camera. Only numbers are kept (a voiceprint, a faceprint), never recordings or
  photos, in `.claude_tars\people.json`, which stays off the OneDrive backup.
- When he knows who's talking, it's noted for him ("By voice, that was G"); someone he
  doesn't know gets a friendly hello but not G's notes or diary. The transcript names them.
  Looks and idle moments say whose faces are in view.
- Each voice gets its own cutoff, set from how alike that person's own lines were.
- Learn and forget by voice ("relearn my voice", "relearn my face", "learn my voice, I'm
  Sarah", "forget my face"), by either mind's tools (learn_voice, learn_face, forget_person,
  people), or from the tray's new **People** menu: Relearn my voice, Relearn my face, Learn
  someone new (asks their name and their OK), Forget <name>.
- Free models, downloaded on first learning into `.claude_tars\models`: WeSpeaker ResNet34
  (voices, CC-BY 4.0) via onnxruntime; YuNet + SFace (faces, OpenCV Zoo) via opencv-python.
  Needs `pip install opencv-python` on the PC. Face checks only start once a face is learned.
- The tray also gets **Gaming mode** as a checkbox. Self-check: "knowing who's there".

## 0.16.0 (2026-12-20)

- **Gaming mode**: "Hey TARS, gaming mode" or the chat window's button. His own mind is
  unloaded from the graphics card at once, speech-to-text moves to the processor, and Claude
  answers everything (idle moments limited to Claude's daily share). "Normal mode" (or "gaming
  mode off", or the button again) brings it back. Remembered across restarts. The MIND line
  shows "CLAUDE · gaming mode".
- **Nightly memory backup** to OneDrive: `OneDrive\TARS backups\tars-memory-DATE.zip` after
  3 AM, last 14 kept. Notebook, diary and archive, lessons, wondering list, seen notes,
  fillers, voices, hearing fixes, idle settings and log, settings, transcripts, training
  examples, the notebook backups, and from the Pi his pronunciations, levels and speeds. Not
  logs or sound clips. "backup_folder" in settings.json to put it elsewhere. In the self-check.
- **Too dark to see**: a picture that's almost black (lights off) comes with a note saying so,
  in looks, idle moments and clips, so he says it's dark instead of guessing.
- **TODAY** in the chat window: answers and idle moments by his own mind vs Claude today
  (hover for the share that was free). Kept in `.claude_tars\usage.json`.

## 0.15.1 (2026-12-20)

- Senses first, always: every idle moment on his own mind starts with a fresh picture taken
  for him (and his sensor readings, once fitted), and he's told to decide from what he senses
  now, not from earlier moments. On Claude, the moment's instructions say to look() first every
  time. ("Have a look if you're curious... one look is plenty" had let him choose nothing
  without looking, copying his own earlier "probably light".)
- In conversation, both minds are told to look before answering anything about what's around
  them or what's going on, instead of guessing.

## 0.15.0 (2026-12-20)

**Idle moments on his own mind**
- Every idle moment now runs on his own (free, local) mind, including the ones his eyes
  start when something changes. It can look() and use his notebook, diary, seen() and
  wondering list; saying, asking and showing still come from his CHOICE lines. Its looks are
  sent as idle, so they don't keep him awake.
- Since they're free, they come more often while his own mind is up: every 20-90 minutes, up to
  24 a day (idle.json: local_min_minutes, local_max_minutes, local_max_per_day).
  max_per_day is now Claude's share: how many a day may fall back to Claude when his own mind
  can't manage one. Claude-run moments are marked "| claude" in idle-log.txt.
- When woken by a change, he's told looking is free and to look before deciding (on Claude he
  had been choosing "nothing" without looking, six times by 10 AM).
- A local moment that describes a view without having looked does nothing instead.

## 0.14.0 (2026-12-20)

- The Pi's log is copied onto the PC for bug checks: `.claude_tars\pi.log`, next to
  brain.log. The Pi keeps its last 5000 printed lines in memory (warnings and crash
  tracebacks included, still in its own journal as before); every 30 seconds the PC fetches
  the new ones and appends them. Pi restarts are marked in the file. Kept to ~5 MB, then
  rolled over to pi.log.1. Pi: GET /log?after=<id>.

## 0.13.1 (2026-12-20)

Fixes from a full bug sweep (static checks, both test suites, and G's live logs):
- Local mind: an error from Ollama (a 500 now and then) gets one retry and no longer locks the
  local mind out for a minute; only not reaching Ollama at all does.
- Self-check: one failed local call isn't reported (or announced out loud) as a problem; two in
  a row are.
- The second-chance prompt no longer pushes for an action: after a claim without a tool, he's
  told to call the tool only if G asked for something. It had re-set his mode and humor
  unasked.
- The humor examples no longer contain action claims ("Volume... Confirmed."), which taught
  the local mind to claim things and tripped the safety net. A test keeps them claim-free.
- When the local mind fills in for Claude, the conversation carries on (it had been treated as
  a fresh one at the next question).
- Idle moments: a noticed change no longer re-rolls tomorrow's time once today's moments are
  used up, or in quiet hours.
- Motion: no longer uses Pillow's getdata(), which is being removed.
- A rule in the local mind's instructions sat under the wrong bullet.

## 0.13.0 (2026-12-20)

- He can learn how to say words: pronounce(word, say_as) for either mind. "Say hmm like hum"
  and he says it that way from then on (sounded-out spellings, or Piper [[ phonemes ]]).
  Saved on the Pi on top of the config's list (`~/.claude_tars_pronounce.json`); say_as
  empty puts a word back to plain. Pi: GET/POST /pronounce.
- Speech-to-text on the graphics card: the PC now finds the CUDA libraries installed with
  `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` (it was missing cublas64_12.dll and
  falling back to the processor). Still falls back by itself if anything's missing.

## 0.12.2 (2026-12-20)

- Turning his humor up to 80% or more (in TARS mode) gets a joke straight after the
  confirmation, darker the higher it goes: "Humor level, 85 percent. Confirmed. Airlock
  opening in five. Four. Three. Kidding. Mostly." Picked at random from a few per band, with
  timed pauses. Not when the humor goes down, or in Claude mode.

## 0.12.1 (2026-12-20)

- His own mind is shown how his humor level sounds: a few example lines for each band (dry,
  teasing, mock-ominous, fully dark), in his own words, plus the flat assistant lines to
  steer clear of ("I am functioning within normal parameters"). Gemma had been reading
  "regular dry jokes" and playing it straight.

## 0.12.0 (2026-12-20)

**Hearing G better**
- A bigger speech-to-text model, "small.en" instead of "base.en", on the graphics card when it
  can be (it falls back to the processor by itself). "whisper_model" in settings.json picks
  another: "medium.en" is more accurate again. The first start downloads it (about 500 MB).
- He's handed a word list (TARS, Claude, Gemma, PETG, Cura, servo...) so he expects them.
- He learns from corrections: when G says "no, I said...", heard_wrong(heard, meant) records
  the fix (either mind can). It's applied to everything heard after, and the meant words join
  the word list. Kept in `.claude_tars\hearing.json`, text only. The self-check shows the
  model, where it runs and how many fixes he's learned.

## 0.11.1 (2026-12-20)

- His own mind keeps speed changes: its instructions now say which tool sets which speed
  (overall: levels; a mood's: voice(mood=); a part's: voice(part=)). It had set the overall
  speed when asked for the neutral speed.
- A second chance: when the local mind says it did something without calling the tool, it's
  told so and asked again before Claude is called.
- "Current" no longer sends a question to Claude ("what's your current speed" is his to answer).

## 0.11.0 (2026-12-20)

- His own mind first: the local model now uses his tools itself (look, sensors, diagnose,
  levels, voice, personality, sounds, show, notebook, diary, lessons, wondering, fillers),
  the very same ones Claude calls. A look's picture goes to the local model, which can see.
  Only the web, walking and moving, video clips and shutting down go straight to Claude,
  plus anything the local mind hands over or makes up (claims without a real tool call).
- Larger context for the local model (16K) to fit the tool list and his memory.

## 0.10.1 (2026-12-20)

- Better clips: the camera waits 2.5 s after switching on before a clip, so exposure has
  settled (a fresh camera brightening read as 41% "movement"). Light changes are evened out
  and named separately, never counted as movement. Frames are compared at twice the detail.
- watch() also gives a motion map: the last frame darkened, with everything that changed in
  the clip in red, so a small moving thing like a print head is easy to find. He's told that
  small or slow movement may need a longer clip.

## 0.10.0 (2026-12-20)

- Collecting examples to teach his own mind: each question Claude answers instead of the
  local mind is saved with the few exchanges before it, Claude's answer, why it went to Claude
  (handed over, made something up, or needed tools) and any tools used. When the local mind
  made something up, its wrong reply is kept too. Text only, in `.claude_tars\training\`,
  one file a month, capped at 50 MB. "save_training": false stops it. The self-check's
  "teaching his own mind" line counts them; about 300 usable ones (answered from words
  alone) before training a LoRA add-on is worth trying. Nothing is trained yet.

## 0.9.1 (2026-12-20)

- Same voice from both minds: the local mind's mood tags are dropped, so its replies use the
  same reply voice and speed as Claude's (its frequent [joy]/[curiosity] tags were switching
  to moods with their own speeds).
- The local mind no longer makes things up: it had claimed self-checks, settings changes and
  views of the room it can't do. Its rules are stricter, more requests (speeds, levels,
  "check your systems", "what are you doing", video) go straight to Claude, and any local
  reply that claims an action, a view or a capability goes to Claude instead of being spoken.

## 0.9.0 (2026-12-20)

- watch(): TARS can take a short clip, 2 to 8 frames over up to 10 seconds, so he can tell
  whether something is moving (a single look() is a still, and he'd assumed nothing moved).
  He gets the frames side by side, numbered in order, plus a line on how much of the view
  changed between each pair and where (left, middle, right). The last frame becomes his
  last picture in the chat window. Pi: new GET /clip. Nothing is saved.

## 0.8.1 (2026-12-20)

- The chat window shows which mind is answering: a MIND line in Telemetry ("OWN MIND ·
  gemma4 12b" in green, "CLAUDE · Sonnet 5.5" in amber), and "PROCESSING · OWN MIND" or
  "PROCESSING · CLAUDE" while he's thinking. Idle moments and nightly jobs show there too.

## 0.8.0 (2026-12-20)

**His own mind**
- A free model runs on the PC through Ollama (Gemma 4 12B by default) and answers everyday
  talk first, with no Claude usage. Anything needing the web, the camera, moving, his memory
  tools or settings goes to Claude, and the local model hands over on its own when it isn't
  sure. Claude is caught up on what the local mind said, so the conversation stays one piece.
- Idle moments (except ones his eyes started), the end-of-conversation diary line, the nightly
  tidy and the lessons review all run locally first, with Claude as the backup.
- If Claude can't answer (usage limit, no internet, timed out), his own mind answers instead
  of going quiet, and says plainly when something needs the web or his camera.
- Settings: "local_brain" (true/false) and "local_model". The self-check shows "own mind".

## 0.7.0 (2026-12-20)

**Learning**
- Lessons: short things he's learned about talking with G, read before every reply. He adds
  them himself when something lands or flops (lesson(), drop_lesson()), and every night he
  reads the day's transcript for the signs (laughs, corrections, "too long", repeats, ignored
  questions) and rewrites the list. Kept in `.claude_tars\lessons.md`, editable.
- "Hey TARS" learns G's voice: the Pi keeps fingerprints (78 numbers a second, no audio) of
  wakes, false wakes, near misses and ordinary talk, labelled by what happened next. Each night
  the PC trains a small personal model and only sends it if it beats the stock model on
  samples it never saw, in nearly every check. It can only nudge the score, never take over.
  Shown in the self-check as "learning G's voice".

## 0.6.2 (2026-12-20)
- Screen lid: panel size and position measured off Waveshare's full-size drawing (61.0 mm
  long, 5.0 mm from the far end), so the glass sits flush where it should.

## 0.6.1 (2026-12-20)
- Screens moved down to the film's placement (glass top 59 mm below the lid top, measured
  from a film still); still clears the camera.

## 0.6.0 (2026-12-20)
- New upper lid for two 2.4" screens side by side, glass flush with the face, in place of
  the 5" portrait screen (`cad/screens`). Software for the two screens comes when they arrive.

## 0.5.0 (2026-12-19)

**Voice**
- After "Hey TARS" he answers "Yes?" / "You called?" in turn, instead of a beep.
- Sounds like the original TARS-AI build: the same speaker numbering, 16 kHz speaker grit
  (drive, adjustable), little breaks at commas, and optional reverb.
- Respellings for words the voice says wrong (fillers like "hmm").
- He picks his own voices: a mood voice for fillers, for replies and for his wake reply.
- Speeds: an overall speaking speed, plus separate speeds for fillers, replies and the wake
  reply, and for each mood ("excited at 115 percent").
- Timed pauses: [beat] and [long beat] for comic timing.
- He sets his own volume, mic level and speed by voice ("set your volume to 50 percent").

**Listening**
- Wake word tuned on real readings: hears normal talking volume, one clear hit wakes, and the
  hissy "s" in TARS no longer counts against it. The meter says why a try didn't wake him.
- Follow-up listening: after a spoken answer he keeps listening 8 seconds, so a conversation
  doesn't need "Hey TARS" every line.
- He's told whether a message was spoken or typed.

**New**
- Sound effects: drop WAV or MP3 files in `.claude_tars\sounds`, then "play the drumroll".
- Fillers only on real waits (4 s, his choice), always for looks, searches and moves.

**Fixes**
- Speech-to-text no longer crashes on a PyAV version clash.
- Diary entries no longer cut off mid-sentence (up to 700 characters).
- Sensor lid: cradles turned to match the fitted lid, floor sensor looking down.

## 0.4.0 (2026-12-18)
- Self-check of every part, body and PC, with a Systems panel in the chat window; he speaks
  up in character when something breaks or the battery runs low.
- Power, Wi-Fi and battery readings (battery once the INA260 is fitted).
- USB sound card found by itself, including when plugged in later.
- "Starting TARS" window shows whether he's updating or already up to date.
- Longer chat messages; the idle schedule survives restarts.
- Fix: the camera no longer rebuilds every 2 minutes (it looked like Wi-Fi dropouts).
- Sensor lid: smaller windows, sliding board fit, tapered floor slot.

## 0.3.0 (2026-12-17)
- His own chat window, a transcript of everything, and a tray icon.
- Always running in the background, sleep mode, nightly dreaming, automatic updates for the
  PC and the Pi.
- Camera only on demand; he notices changes with tiny glances; wondering list rated 1-10.
- Filler lines that are his to change; date and time in every reply.
- Distance and tilt sensors, and the sensor lid design.

## 0.2.0 (2026-12-16)
- Idle moments: now and then he wakes on his own and chooses what to do, or nothing.
- A diary alongside his notebook.

## 0.1.0 (2026-12-13)
- First working brain: Claude on the PC, the body on the Pi, "Hey TARS", shutting down.

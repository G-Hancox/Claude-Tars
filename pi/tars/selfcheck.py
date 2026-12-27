"""TARS checking and fixing himself from his own body: no PC needed.

When the PC brain is reachable it does the talking. When it isn't (the PC is off, the router
is acting up, he's on a new address), "Hey TARS" still works: his body answers on its own.

  * Say "Hey TARS" and anything: he tells you, out loud, what's wrong (on Wi-Fi or not, his
    address, whether the router answers, how long since the PC talked to him, and any part
    of his body with a problem).
  * With the small offline speech model installed (setup-system.sh fetches it), he also
    understands a few commands:
        "check yourself"        the self-check, out loud
        "what's your address"   his IP address
        "fix your Wi-Fi"        Wi-Fi off and on again, then says how it went (or, if his
                                saved network has gone missing, restarts to put it back)
        "restart yourself"      restarts his program (it pulls the newest code first)
        "reboot"                asks you to confirm ("Hey TARS, yes"), then reboots the Pi
  * If the PC was talking to him and then goes quiet for a few minutes, he says so once,
    with the reason, instead of just sitting there.

GET /selfcheck gives the same check as data; POST /fix {"what": ...} runs a fix.
"""
import json
import os
import re
import subprocess
import threading
import time

from . import netwatch

PC_GONE_S = 90.0       # no word from the PC this long: he's on his own and answers himself
SPEAK_UP_S = 180.0     # the PC was here and has been gone this long: say so, once
CONFIRM_S = 30.0       # "reboot" waits this long for "yes"

COMMANDS = {
    "check": ["check yourself", "self check", "run a self check", "status report", "what's wrong",
              "what is wrong", "diagnose yourself"],
    "address": ["what's your address", "what is your address", "what's your ip", "what is your ip",
                "what's your ip address", "what is your ip address", "ip address"],
    "wifi": ["fix your wifi", "fix your wi fi", "restart your wifi", "restart your wi fi",
             "reconnect", "fix the wifi", "fix the wi fi"],
    "restart": ["restart yourself", "update yourself", "restart your program", "restart"],
    "reboot": ["reboot", "reboot yourself", "reboot the pi"],
    "yes": ["yes", "yes reboot", "do it", "confirm"],
}


def command_of(text):
    """Which command these words are, or None."""
    t = " ".join(re.sub(r"[^a-z' ]", " ", str(text or "").lower().replace("-", " ")).split())
    t = re.sub(r"^(hey )?(tars|case)\b ?", "", t).strip()
    for name, phrases in COMMANDS.items():
        if t in phrases:
            return name
    for name, phrases in COMMANDS.items():          # a phrase inside a longer sentence
        if name != "yes" and any(len(p.split()) > 1 and p in t for p in phrases):
            return name
    return None


class Contact:
    """When the PC last talked to him (it asks GET /heard every few seconds when connected)."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.seen = clock, None

    def saw(self):
        self.seen = self.clock()

    def gone_for(self):
        """Seconds since the PC last talked to him; None if it never has since he started."""
        return None if self.seen is None else self.clock() - self.seen


CONTACT = Contact()


def _out(cmd, run=subprocess.run):
    try:
        return run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def network(run=subprocess.run, gateway=netwatch.default_gateway, reach=netwatch.can_reach):
    """{"ip", "ssid", "gateway", "router", "internet"}: where he is on the network right now."""
    ips = [a for a in _out(["hostname", "-I"], run).split() if a.count(".") == 3]
    ssid = _out(["iwgetid", "-r"], run) or None
    gw = gateway()
    router = bool(gw) and reach(gw)
    return {"ip": ips[0] if ips else None, "ssid": ssid, "gateway": gw, "router": router,
            "internet": bool(router and reach("1.1.1.1")), "saved_wifi": saved_wifi(run)}


def saved_wifi(run=subprocess.run):
    """Has he a saved Wi-Fi network to join? (It vanished once; setup-system.sh puts it back
    from its copy when his program starts.) None if it can't tell."""
    out = _out(["nmcli", "-t", "-f", "TYPE", "connection", "show"], run)
    return None if not out else "802-11-wireless" in out


def spoken_ip(ip):
    return " dot ".join(ip.split(".")) if ip else "nothing"


def _span(s):
    m = round(s / 60)
    return f"{round(s)} seconds" if s < 90 else f"{m} minutes" if m < 90 else f"{round(s / 3600)} hours"


def summary(net, pc_gone_s, checks=()):
    """What's wrong (or right), as he'd say it."""
    if net.get("saved_wifi") is False and not net.get("ssid"):
        words = ["My saved Wi-Fi network is missing, so I can't join. Say: Hey TARS, restart "
                 "yourself, and I'll put it back from my copy."]
    elif not net.get("ssid") and not net.get("ip"):
        words = ["I'm not on Wi-Fi at all."]
    elif not net.get("router"):
        words = [f"I'm on {net.get('ssid') or 'Wi-Fi'} at {spoken_ip(net.get('ip'))}, "
                 "but the router isn't answering me."]
    else:
        words = [f"I'm on Wi-Fi at {spoken_ip(net.get('ip'))}, and the router answers."]
        if not net.get("internet"):
            words.append("The internet doesn't, though.")
    if pc_gone_s is None:
        words.append("The PC hasn't talked to me since I started.")
    elif pc_gone_s > PC_GONE_S:
        words.append(f"The PC hasn't talked to me for {_span(pc_gone_s)}.")
    else:
        words.append("The PC is talking to me fine.")
    bad = [c for c in checks if c.get("state") == "problem" and c.get("part") != "Wi-Fi"]
    if bad:
        words.append("Problems: " + "; ".join(f"{c['part']}, {c['detail']}" for c in bad[:4]) + ".")
    else:
        words.append("The rest of me checks out.")
    if net.get("router") and pc_gone_s is not None and pc_gone_s > PC_GONE_S:
        words.append("So it's the PC's side, or the brain isn't running.")
    elif not net.get("router") and (net.get("ssid") or net.get("ip")):
        words.append("Say: Hey TARS, fix your Wi-Fi.")
    return " ".join(words)


class LocalSTT:
    """A small offline speech model (Vosk), listening only for his few commands. None of it
    is needed: without it, "Hey TARS" while he's on his own just gets the self-check."""

    def __init__(self, model_dir):
        import vosk                                    # noqa: F401 - only if installed
        vosk.SetLogLevel(-1)
        self.vosk = vosk
        self.model = vosk.Model(model_dir)
        self.grammar = json.dumps(sorted({p for ps in COMMANDS.values() for p in ps}) + ["[unk]"])

    def command(self, wav):
        import io
        import wave
        with wave.open(io.BytesIO(wav)) as w:
            rec = self.vosk.KaldiRecognizer(self.model, w.getframerate(), self.grammar)
            rec.AcceptWaveform(w.readframes(w.getnframes()))
        text = json.loads(rec.FinalResult()).get("text", "")
        return command_of(text.replace("[unk]", "").strip())


def load_stt(model_dir):
    try:
        return LocalSTT(model_dir) if os.path.isdir(model_dir) else None
    except Exception:  # noqa: BLE001 - not installed, or a broken download: carry on without
        return None


class OnHisOwn(threading.Thread):
    """Answers "Hey TARS" from his body while the PC isn't talking to him, and speaks up once
    when the PC goes quiet."""

    def __init__(self, heard, say, fix, checks, contact=CONTACT, stt=None, asleep=lambda: False,
                 net=network, clock=time.monotonic, log=print):
        super().__init__(daemon=True)
        self.heard, self.say, self.fix, self.checks = heard, say, fix, checks
        self.contact, self.stt, self.asleep, self.net = contact, stt, asleep, net
        self.clock, self.log = clock, log
        self.last = heard.latest_id() if heard else 0
        self.reboot_asked = None
        self.spoke_for = None          # the contact time he last spoke up about
        self.running = True

    def report(self):
        return summary(self.net(), self.contact.gone_for(), self.checks())

    def on_own(self):
        gone = self.contact.gone_for()
        return gone is None or gone > PC_GONE_S

    def step(self, wait=5.0):
        item = self.heard.wait_after(self.last, wait) if self.heard else None
        if item:
            self.last = item[0]
            if self.on_own():
                self.handle(item)
        self.maybe_speak_up()

    def handle(self, item):
        _id, kind, payload = item
        cmd = None
        if kind == "text":
            cmd = command_of(payload)
        elif self.stt:
            try:
                cmd = self.stt.command(payload)
            except Exception as e:  # noqa: BLE001
                self.log(f"Couldn't make out the command on my own: {e!r}")
        self.log(f"On my own (no PC): heard {'a command: ' + cmd if cmd else 'something'}.")
        if cmd == "address":
            ip = self.net().get("ip")
            return self.say(f"My address is {spoken_ip(ip)}." if ip else "I don't have an address: I'm not on Wi-Fi.")
        if cmd == "wifi" and self.net().get("saved_wifi") is False:
            self.say("My saved Wi-Fi network is missing. Restarting, so I can put it back.")
            return self.fix("restart")
        if cmd == "wifi":
            self.say("Restarting my Wi-Fi. Give me half a minute.")
            problem = self.fix("wifi")
            time.sleep(15)
            return self.say(f"That didn't work: {problem}" if problem else self.report())
        if cmd == "restart":
            self.say("Restarting. I'll pull the newest code on the way back.")
            return self.fix("restart")
        if cmd == "reboot":
            self.reboot_asked = self.clock()
            return self.say("Reboot the whole Pi? Say: Hey TARS, yes.")
        if cmd == "yes":
            if self.reboot_asked is not None and self.clock() - self.reboot_asked < CONFIRM_S:
                self.reboot_asked = None
                self.say("Rebooting. Back in a minute or two.")
                return self.fix("reboot")
            return self.say("Yes to what? I wasn't asking anything.")
        text = self.report()
        if self.stt and cmd != "check":
            text += " You can say: check yourself, fix your Wi-Fi, restart yourself, or what's your address."
        return self.say(text)

    def maybe_speak_up(self):
        """The PC was talking to him and has gone quiet: say so, once per time it goes."""
        gone, seen = self.contact.gone_for(), self.contact.seen
        if gone is None or gone < SPEAK_UP_S or self.spoke_for == seen or self.asleep():
            return
        self.spoke_for = seen
        self.log("The PC has gone quiet: saying so.")
        self.say("I've lost the PC. " + self.report())

    def run(self):
        while self.running:
            try:
                self.step()
            except Exception as e:  # noqa: BLE001 - never stop answering for good
                self.log(f"On-my-own helper hit a snag: {e!r}")
                time.sleep(5)

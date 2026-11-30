#!/usr/bin/env python3
"""Brings Claude Code back after herdr-core lost its terminal.

herdr-core keeps a terminal whose program was lost (core crash, reboot, logout, a killed shell) as a
shell in its last folder at the same address, but never runs the program again. This runs beside the
core, without the Herdr window, and every few seconds:

- Record: while Claude is the foreground program of a terminal Herdr shows (a `herdr.space` label), its
  session (~/.claude/sessions/<pid>.json), argv, folder and the terminal's own pid are kept as labels on
  that core terminal. Labels outlive a lost program and every restart.
- Revive: the terminal's own process is a bare shell again with a different pid, so the program was
  lost and the core put a shell in its place: type `command claude <its flags> --resume <session>`.
- Forget: a bare shell with the same pid means you ended Claude yourself: the labels go.

Usage: claude_revive.py [--once] [--interval SECONDS]. install.sh runs it as a launchd agent.
Standard library only; works with the macOS /usr/bin/python3 (3.9).
"""
import argparse
import fcntl
import glob
import json
import os
import shlex
import shutil
import subprocess
import sys
import time

SESSION = "claude.session"
ARGV = "claude.argv"
CWD = "claude.cwd"
PID = "claude.pid"
LABELS = (SESSION, ARGV, CWD, PID)

SHELLS = {"zsh", "bash", "fish", "sh", "dash", "ksh", "nu", "tcsh", "csh", "pwsh"}

# Claude's flags by the value they take (claude --help, 2.1.325). Anything else not starting with "-" is a
# positional prompt, sent once already: dropped, like every flag that picks a session (the revive adds
# its own --resume).
DROP = {"-c", "--continue", "--fork-session", "-p", "--print"}
DROP_VALUE = {"--session-id"}
DROP_OPTIONAL = {"-r", "--resume", "--from-pr", "--teleport", "-w", "--worktree"}
VALUE = {"--agent", "--agents", "--append-system-prompt", "--autocompact", "--debug-file", "--effort",
         "--environment", "--fallback-model", "--input-format", "--json-schema", "--max-budget-usd", "--model",
         "-n", "--name", "--output-format", "--permission-mode", "--permission-prompts", "--plugin-dir",
         "--plugin-url", "--remote-control-session-name-prefix", "--setting-sources", "--settings",
         "--system-prompt", "--system-prompt-snapshot"}
VARIADIC = {"--add-dir", "--allowedTools", "--allowed-tools", "--betas", "--disallowedTools",
            "--disallowed-tools", "--file", "--mcp-config", "--tools"}
OPTIONAL = {"-d", "--debug", "--cloud", "--prompt-suggestions", "--remote-control"}

# A just-recovered shell is seen this many ticks in a row before typing, so it reaches its prompt first.
BARE_TICKS = 2
# How long a revived terminal is left alone to start Claude before a bare shell there means "forget".
WAIT_S = 60


def is_shell(argv):
    return bool(argv) and os.path.basename(argv[0]).lstrip("-") in SHELLS


def resume_flags(argv):
    """The flags of a Claude argv worth starting it again with. A switch given twice is kept once: a shell
    alias (claude='claude --dangerously-skip-permissions') adds its flags again each time it is typed."""
    out, switches = [], set()
    n = len(argv)

    def has_value(i):
        return i + 1 < n and not argv[i + 1].startswith("-")

    i = 1
    while i < n:
        a = argv[i]
        inline = a.startswith("--") and "=" in a
        name = a.split("=", 1)[0] if inline else a
        if name in DROP:
            pass
        elif name in DROP_VALUE:
            i += 0 if inline else 1
        elif name in DROP_OPTIONAL:
            i += 1 if not inline and has_value(i) else 0
        elif a.startswith("-"):
            takes = not inline and (name in VALUE or name in VARIADIC or (name in OPTIONAL and has_value(i)))
            if takes or a not in switches:
                if not takes:
                    switches.add(a)
                out.append(a)
                if takes and name in VARIADIC:
                    while has_value(i):
                        i += 1
                        out.append(argv[i])
                elif takes and i + 1 < n:
                    i += 1
                    out.append(argv[i])
        i += 1
    return out


def revive_line(labels, cwd_now, has_transcript):
    """What to type into the recovered shell."""
    try:
        argv = json.loads(labels.get(ARGV) or "")
    except ValueError:
        argv = None
    if not isinstance(argv, list) or not argv:
        argv = ["claude"]
    # `claude --resume` refuses a session with no transcript yet (no message sent): start afresh then.
    resume = ["--resume", labels[SESSION]] if has_transcript else []
    # `command`: the recorded argv already holds what an alias added; typing it through the alias again
    # would add flags the agent didn't run with (an alias's --dangerously-skip-permissions, say).
    cmd = "command " + " ".join(shlex.quote(x) for x in [argv[0]] + resume_flags(argv) + resume)
    cwd = labels.get(CWD)
    return "cd %s && %s" % (shlex.quote(cwd), cmd) if cwd and cwd != cwd_now else cmd


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


class Revive:
    def __init__(self, hc, home):
        self.hc = hc
        self.home = home
        self.bare = {}  # address → ticks in a row its bare shell held the terminal
        self.wait = {}  # address → until when (s) a revived terminal is left alone

    def run(self, *args, input=None):
        env = dict(os.environ)
        # Without HC_TERMINAL_ID, hc sends text as typed, not wrapped as a message from a terminal.
        env.pop("HC_TERMINAL_ID", None)
        return subprocess.run([self.hc, *args], input=input, capture_output=True, text=True, timeout=20, env=env)

    def terminals(self):
        """Every live terminal with pid, foreground and labels, or None while the core can't answer."""
        req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "terminal.list", "params": {}}) + "\n"
        try:
            r = self.run("connect", input=req)
            for line in r.stdout.splitlines():
                d = json.loads(line)
                if d.get("id") == 1:
                    return d.get("result", {}).get("terminals")
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return None

    def session(self, pid):
        try:
            with open(os.path.join(self.home, ".claude", "sessions", "%d.json" % pid)) as f:
                s = json.load(f)
        except (OSError, ValueError):
            return None
        return s if isinstance(s, dict) else None

    def has_transcript(self, sid):
        return bool(glob.glob(os.path.join(self.home, ".claude", "projects", "*", glob.escape(sid) + ".jsonl")))

    def label(self, address, pairs):
        self.run("label", address, *("%s=%s" % kv for kv in pairs))

    def step(self, now):
        """One pass over the terminals. Returns where it revived Claude."""
        terms = self.terminals()
        if terms is None:
            return []
        revived = []
        for t in terms:
            addr = t.get("address", "")
            fg = t.get("foreground") or {}
            labels = t.get("labels") or {}
            if t.get("state") != "live" or "/" in addr or not labels.get("herdr.space") or not t.get("pid") or not fg.get("pid"):
                continue
            try:
                if self.record(t, fg, labels):
                    self.bare.pop(addr, None)
                    self.wait.pop(addr, None)
                    continue
                where = self.bare_shell(t, fg, labels, now)
                if where:
                    revived.append(where)
            except (OSError, subprocess.SubprocessError) as e:
                log("%s: %s" % (addr, e))
        return revived

    def record(self, t, fg, labels):
        """Claude in the foreground: keep its labels current (/clear and /resume change the session)."""
        if is_shell(fg.get("argv")):
            return False
        s = self.session(fg["pid"])
        # `claude -p` runs and SDK sessions aren't a terminal's agent.
        if not s or not s.get("sessionId") or s.get("kind", "interactive") != "interactive":
            return False
        want = {SESSION: s["sessionId"], ARGV: json.dumps(fg.get("argv") or [], separators=(",", ":")),
                CWD: s.get("cwd") or fg.get("cwd") or t.get("cwd") or "", PID: str(t["pid"])}
        changed = [(k, v) for k, v in want.items() if labels.get(k) != v]
        if changed:
            self.label(t["address"], changed)
            if any(k == SESSION for k, _ in changed):
                log("%s: recording session %s" % (t["address"], s["sessionId"]))
        return True

    def bare_shell(self, t, fg, labels, now):
        """The terminal's own shell in the foreground with a session on record: revive or forget it."""
        addr = t["address"]
        if not labels.get(SESSION) or fg["pid"] != t["pid"] or not is_shell(fg.get("argv")):
            self.bare.pop(addr, None)
            return None
        if self.wait.get(addr, 0) > now:
            return None
        self.bare[addr] = self.bare.get(addr, 0) + 1
        if self.bare[addr] < BARE_TICKS:
            return None
        del self.bare[addr]
        if labels.get(PID) == str(t["pid"]):
            # Same shell as when Claude ran: you ended it, or a revive didn't take.
            self.label(addr, [(k, "") for k in LABELS])
            log("%s: Claude ended in its own shell; forgetting session %s" % (addr, labels[SESSION]))
            return None
        line = revive_line(labels, t.get("cwd"), self.has_transcript(labels[SESSION]))
        self.wait[addr] = now + WAIT_S
        self.label(addr, [(PID, str(t["pid"]))])
        r = self.run("send", addr, line)
        if r.returncode != 0:
            raise subprocess.SubprocessError("hc send failed: %s" % (r.stderr.strip() or r.stdout.strip()))
        where = labels.get("where") or addr
        log("%s (%s): terminal was lost; typed: %s" % (addr, where, line))
        return where


def notify(places):
    text = "终端丢失后，在原来的窗口重新拉起：" + "、".join(places)
    script = "display notification %s with title %s" % (json.dumps(text), json.dumps("Claude 已恢复"))
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def find_hc():
    return os.environ.get("HC") or shutil.which("hc") or os.path.expanduser("~/.local/bin/hc")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--once", action="store_true", help="one pass, then exit")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between passes (default 5)")
    args = ap.parse_args()

    # One copy at a time: two would both type into the same shell.
    lock_path = os.path.expanduser("~/Library/Caches/claude-revive.lock")
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    lock = open(lock_path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("another claude_revive is running; exiting")
        return 1

    rv = Revive(find_hc(), os.path.expanduser("~"))
    log("watching (hc: %s)" % rv.hc)
    while True:
        places = rv.step(time.time())
        if places:
            notify(places)
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())

# Claude revive

Brings Claude Code agents back after herdr-core lost their terminals. It runs
beside the core as a launchd agent, so it works in any layout and before the
Herdr window opens: after a reboot, your agents are back in their panes on
the same conversations.

Install or update: `revive/install.sh` (copies `claude_revive.py` to
`~/.local/share/herdr-corral/` and loads `dev.herdr-corral.claude-revive`).
Remove: `revive/install.sh --remove`. Log: `~/Library/Logs/claude-revive.log`.
Tests: `python3 revive/test_claude_revive.py`.

Built on herdr-core (`hc`) 0.1.22 with Claude Code 2.1.325. Modeled on Otty's
"Restore Code Agents": its hooks record each pane's agent and session id, and
a restored pane gets `claude --resume <id>` typed into its shell.

## What it does

herdr-core keeps a terminal whose program was lost (core crash, reboot,
logout, `kill -9` of its shell) as a shell in its last folder at the same
address, but never runs the program again. Every 5s, over the live terminals
from `terminal.list` (`hc connect`) on this computer that Herdr shows (a
`herdr.space` label):

- **Record**: the foreground is not a shell and has an `interactive`
  `~/.claude/sessions/<pid>.json`: keep four labels on the core terminal,
  `claude.session` (session id), `claude.argv` (foreground argv as JSON),
  `claude.cwd` (the session's folder) and `claude.pid` (the terminal's own
  pid). Labels outlive a lost program and every restart.
- **Revive**: the terminal's own process is a shell in the foreground on two
  passes in a row, with a `claude.session` label and a pid other than
  `claude.pid`: the program was lost and the core put a shell in its place.
  Type into it with `hc send` (`HC_TERMINAL_ID` unset)
  `[cd <cwd> && ]command claude <flags> --resume <session>`, set
  `claude.pid` to the new pid, and post a macOS notification "Claude 已恢复".
  Without a transcript yet (no message sent), no `--resume`. The terminal is
  left alone for 60s to start Claude.
- **Forget**: the same, but the pid is `claude.pid`: you ended Claude yourself
  (or a revive didn't take); the four labels are removed.
- Flags kept: all but the ones that pick a session (`-r/--resume`,
  `-c/--continue`, `--session-id`, `--fork-session`, `--from-pr`,
  `--teleport`, `-w/--worktree`) and `-p/--print`; positional arguments (the
  first prompt) are dropped; a switch given twice is kept once.
- One copy at a time (`flock` on `~/Library/Caches/claude-revive.lock`).
- Not covered: Codex, other machines, and environment set on the command
  line (`FOO=1 claude`), which argv doesn't show.

## Watch out

- Herdr starts an agent from its menus as
  `zsh -lic '"$@"; exec "$0" -li' zsh claude …`: the terminal's own pid is a
  shell that runs Claude, then becomes the interactive shell with the same
  pid. A recovery shell gets a new pid. That pid tells "lost" from "you
  exited".
- Type `command claude …`: the recorded argv already holds what an alias
  added (`claude='claude --dangerously-skip-permissions'`); the alias would
  add it again, or give bypass to an agent that ran without it.
- `hc send` from a process with `HC_TERMINAL_ID` set wraps the text in
  `<hc>` tags as a message from that terminal; unset it to type plain text.
- `hc ls --json` has no pid, foreground or labels; `terminal.list` over
  `hc connect` has them, and needs no handshake. The `hc events` stream
  reports no foreground changes, so poll.
- `claude --resume <id>` refuses a session with no transcript yet.
- launchd's PATH lacks `~/.local/bin`; the plist adds it, and the script
  falls back to `~/.local/bin/hc`.

## Done when

- `kill -9` of a Claude terminal's own shell: within about 10s of the
  recovery shell, Claude is back in it on the same conversation with the
  same flags, and the log says so.
- `/exit` instead: the labels go (`hc get <t>`) and nothing is restarted.

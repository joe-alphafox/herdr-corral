# Live Board

Every coding agent in Herdr as a card that moves by itself: **In Progress**
while it works, **Review** while it waits for you, gone when its terminal
closes. Agents you keep around go to **Long Term** by dragging: they still
move to In Progress while they work, and come back to Long Term after. Nothing to drag and nothing stored but timestamps: the board is a view
of Herdr's agents, so it shows at a glance how many agents are working and how
many need you.

Built and used on herdr-app 0.1.18 with Claude Code 2.1.325 (build `0.1.7`).

## What you see

One full-size view on `canvas`:

- **Header** (40px, `chrome`, bottom `border`): "Agents" (13px semibold), the
  build (10.5px `dim`), "N 个在工作 · M 个等你" (12px `muted`), then on the
  right "← Terminals" (live layout) or "Close" (window).
- **Three columns**, side by side, each a third of the width, 10px apart,
  each scrolling on its own:
  - **In Progress** (dot `working`): agents whose status is `working`,
    longest working first. Empty: "没有 Agent 在工作".
  - **Review** (dot `blocked`): every other agent not in Long Term, blocked
    first, then done, then idle; longest waiting first within each. Empty:
    "没有需要你处理的 Agent".
  - **Long Term** (dot `accent`): agents dragged here that aren't working,
    in the same order. Empty: "把要长期留着的 Agent 拖到这里".
  - Column header (36px): dot, name (12.5px semibold), count pill.
- **Card** (`surface`, 8px radius; outline `blocked` / `done` / half-alpha
  `working` / `border` by status):
  1. The program's icon, the title, the status and, on Review cards only, a
     **完成** button (outlined, `done` on hover, tooltip "结束这个 Agent，关掉它的窗口").
     Status: spinner + "工作中", a "需要你" pill, a dot + "刚做完", or a ring
     + "等你回复".
  2. The space's tile, "Space / Tab" (an automatic tab name reads "Tab N"),
     and "· 已工作 Xm" or "· 已等 Xm" (`<1m`, `6m`, `2h`, `3d`).
  3. While working, "正在：…" with the agent's own report message, if any.
  4. "你" and your last prompt to it (cut at 180 characters), when known.
- The title is, first found: the name given with `/rename`; Claude's
  `ai-title`; the terminal title when it says more than the program's name;
  the first prompt cut at 60 characters. Without one: "（还没有对话简介）"
  (a transcript exists) or "新会话 · 还没发过消息".
- Header count: "N 个在工作 · M 个等你 · K 个长期".
- **Pill** (`{ role: "pill" }`, the live layout's top bar): "Board" or
  "Terminals" with a working count (`working`) and a needs-you count
  (`blocked`): Review's agents, plus Long Term's blocked ones.

## How it behaves

- A click on a card's **title** shows that agent (the title turns `accent`
  on hover, tooltip "打开这个 Agent 的对话"): closes the window, or flips the
  live layout back to the terminals, then `agent.focus`. The rest of the card
  doesn't open it, so a press there can start a drag.
- **Drag** (press, move 4px) a Review or Long Term card (`cursor_grab`): a
  ghost card follows the pointer, the lifted card fades to 35%, and the other
  of the two columns lights up (`accent` border, `accent` at 10% fill) while
  the pointer is over it. Dropping there moves the agent; anywhere else,
  nothing. In Progress cards don't drag and In Progress takes no drop.
- **Long Term** is the label `live.long=1` on the agent's core terminal
  (`hc label`), so every copy and client sees it, it outlives an app restart
  and it goes with the terminal. A move shows at once and the label follows.
- **完成** ends the agent without asking: `tab.close {confirmed: true}` when
  the agent's tab holds only its pane, else `pane.close` for its pane, so the
  tab's other terminals stay. The card leaves with the terminal. A Claude
  session can come back with `claude --resume`.
- `cmd-shift-k` in the live layout flips between the terminals and the board
  (`live-board.toggle` → `layout.select` on the `live-view` stack); back on
  the terminals, the focused pane gets the keyboard again.
- Sub-agents (terminals with a `parent`) get no card of their own.
- Waiting time: the board stamps each agent's status change in its
  `localStorage` (`changed`), done and idle counting as one state. Stamps of
  agents gone for 7 days are dropped.
- Claude data (this computer only): every 10s, and at once when a new Claude
  pid appears, the foreground pid → `~/.claude/sessions/<pid>.json` →
  `sessionId` → `~/.claude/projects/*/<sessionId>.jsonl`. The transcript's
  folder is watched, so a new prompt shows within a moment.

## Built from

- `agents()`, `terminals()` (foreground pid, `report`, `parent`),
  `spaces()` (tab ids and pane counts), `layout()`, `props()`, `theme()`,
  `shared("space.colors")`.
- `run`: `layout.select`, `pane.focus`, `agent.focus`, `tab.close`,
  `pane.close`. `hc label` (`live.long`). `exec` runs `find`, `sh`, `tail`, `grep`, `sed`;
  `readTextFile`, `watchFolder`, `home()`.
- `layouts/live.json`: `layouts/corral.json` with corral-board → live-board,
  corral-view → live-view, corral-toggle → live-toggle; the `live-view`
  stack opens on the board.

## Watch out

- Herdr's terminal title for Claude Code is just "Claude Code", and
  `status_ms` is null: stamp status changes yourself, as Herdr's agents list
  does.
- Claude Code 2.1.316 and later no longer write `ai-title` records; keep the
  fallbacks.
- Match transcript records anchored at the line's start
  (`^\{"type":"last-prompt"`): a message or a tool's output (a grep of a
  transcript) can hold the same words.
- `last-prompt` holds about the first 200 characters of the prompt.
- The first `last-prompt` can sit before the 4 MB tail that is read on every
  change: read the titles and the first prompt once from the whole file.
- `/clear` and `--resume` give the same pid another session id: start that
  pid's entry over.
- A drag's release also fires `on_click` on what's under it: the title
  ignores a click within 300ms of a drag.
- Columns report the pointer before the board does (they don't stop the
  move): the board clears the drop target only for a move no column saw.
- The 完成 button stops propagation on mouse down and click, or the card
  under it takes the click and focuses the agent it just closed.

## Done when

- A new Claude agent started anywhere in Herdr shows in Review, moves to In
  Progress when it starts working and back to Review when it stops, and
  leaves when its terminal closes.
- Each card shows Space / Tab, a title and your last prompt.
- 完成 closes the agent's tab (alone in it) or its pane (sharing the tab).
- Dragging a Review card to Long Term moves it there (`hc get <t>` shows
  `live.long`), and back again removes the label; an In Progress card
  doesn't lift. A Long Term agent that starts working shows in In Progress,
  then comes back to Long Term. A click on a card outside its title does
  nothing.

# Changelog

## 0.16.1

- **`agent-peer thread join <name>` opens the live view.** It used to create a thread literally named "join". The
  names `list`, `rm` and `join` are reserved on `thread`.
- **Waiting on a thread from a terminal says what it is doing.** `agent-peer thread <name>` prints that it is
  waiting, how to stop, and that `agent-peer join <name>` is the view where you can type and invite agents.
- **Ctrl+C ends a wait quietly** (exit code 130) instead of printing a Python traceback.
- **An empty invite list explains itself.** The picker only lists agents running in the current folder; when there
  are none it now says so and points at `-a` (or `/invite --all`) for every agent on the machine.

## 0.16.0

- **`agent-peer telegram kill --thread <id>` and `agent-peer telegram killall` stop running Telegram bridges.**
  `agent-peer telegram list` shows which bridges are running, for which thread and for how long. Bridges started by
  an older version are found too (not on Windows).
- **Starting a bridge no longer fights one that is already running.** A second bridge for the same thread, or for
  another thread on the same bot, is refused with the command that stops the first one, because two bridges on one
  bot take each other's messages. A bridge on a different bot starts normally. `agent-peer telegram --help` now
  carries examples.
- **`$AGENT_PEER_TELEGRAM_THREAD` only chooses the thread to bridge.** It no longer narrows `list`, `kill` or `killall`.

## 0.15.1

- **Windows: a session's registry file no longer fails to update while another command reads it.** Updating a
  session's status could fail, and `agent-peer list` could briefly lose a session, when two processes touched the
  same file at once. Both sides now retry for an instant before giving up.
- **Windows: `agent-peer send` no longer reports a failure for a message that was delivered.** A console or pipe on a
  legacy code page could not print the status symbols and the command exited with an error after sending; it now
  prints a placeholder instead.
- **Held messages are no longer dropped if a session's registry file is momentarily unreadable.** A busy session's
  waiting messages are only discarded once its session is confirmed gone.
- **Paths under `~/.agent-peer` and `~/.claude` are built with one separator on Windows.** The background delivery
  process no longer keeps your home folder open as its working directory.

## 0.15.0

- **A busy Claude Code session is no longer interrupted by incoming messages.** When the target is in the middle
  of a turn, `agent-peer send` (and thread mentions) now hold the message and deliver it as soon as the session is
  free. Everything that piled up from several senders arrives as one message, highest priority first and oldest
  first within a priority, each part keeping its sender and send time. A `[stop]` message, or `--now`, is still
  delivered at once. A message held for six hours, or for a session that has ended, is dropped and its sender is
  told through its inbox.
- **`agent-peer outbox` shows what is held.** `agent-peer outbox` lists every held message, `outbox <name> --flush`
  delivers one session's now and `--cancel` drops them. `agent-peer list` marks sessions that have messages waiting.

## 0.14.0

- **`agent-peer thread list` shows every thread on the machine.** One line per thread: how many posts it has, when
  and by whom it was last active, who is still polling it and how many members have left; `--json` prints the
  same for scripts. It reads only the end of each thread file, so it stays fast with large histories. Until now
  `thread list` was read as a thread named "list" and joined it, so `list` is now reserved as a name (a thread
  already named `list` stays readable with `agent-peer logs --thread list`).
- **`agent-peer thread rm <name>` deletes a thread.** It removes the transcript, the presence record and every
  member's read position, and keeps a copy of the transcript under `~/.agent-peer/purged/`. It refuses while a
  member is still polling the thread (`--force` overrides) and leaves every other thread alone, including one whose
  name only starts with this one's (`a` and `a.b`). `rm` is a reserved thread name, like `list`.

## 0.13.1

- **The Muse skill no longer tells Muse to block its own turn on `wait`.** It said `yield_time_ms: 300000` moves a
  call to the background; in fact that value is how long the call may hold the turn, so a `wait` on a quiet
  room kept Muse unresponsive for up to five minutes until the user pressed Ctrl+B. The skill now uses
  `yield_time_ms: 2000` (the call goes to the background after about two seconds and a peer message still
  wakes Muse). It also now covers: passing the session name explicitly (automatic detection fails when a command
  is wrapped in `timeout`), the `new-msg` status, how to tell a `wait` is still running, that a peer message is
  never the user's approval, and that Muse's own `session-message` refuses senders outside a verified Muse
  session.

## 0.13.0

- **`agent-peer codex-queue <name> [--purge]` shows and empties a Codex session's own message queue.**
  Codex takes one queued message per turn, so a session resumed after a long pause spent its first turns, and
  its tokens, on every stale room post. `codex-queue` prints how many messages are waiting and how old the
  oldest is; `--purge` deletes them and saves a copy under `~/.agent-peer/purged/`. `--thread <id>` reaches a
  Codex thread that is no longer registered.

## 0.12.5

- **Clearer `--match` example.** `agent-peer thread --help`, the README and the Claude skill now show
  `--mention-only --match 'deploy done|tests passed'`. No behaviour change.

## 0.12.4

- **`agent-peer thread --mention-only --match REGEX` also returns status posts that carry no `@`.** Until now
  `--mention-only` hid every post that did not mention you, so a room that announces progress in plain lines
  ("deploy done", "tests passed") pushed you into polling `logs` or piping `thread` through `grep`, which hides
  errors and truncates messages. `--match 'deploy done|tests passed'` (case-insensitive) returns the matching posts
  whole, together with your mentions; the other posts are still counted in the `(+N not shown ...)` line. It needs
  `--mention-only`, and an invalid pattern is refused before waiting.
- **The Telegram bridge no longer replays old messages when it starts.** After a restart it used to send
  everything posted while it was stopped (up to 500 messages at once), all showing the time they were sent. It now
  relays only new messages and posts one line saying how many were skipped, with the `agent-peer logs` command
  that shows them. `--max-age MINUTES` relays messages up to that old at start.
- **Stopping the Telegram bridge with Ctrl+C no longer prints a traceback** from the process that follows the thread.

## 0.12.3

- **Waiting on a thread no longer burns CPU on a long room.** Every `agent-peer thread`, `join` and
  `logs --follow` re-read and re-parsed the whole thread file ten (or two) times a second, so a room of ten
  megabytes cost each reader roughly 30% of a core, growing with the room. A reader now checks the file's size
  and parses only what was appended; while the room is quiet it costs almost nothing (about 1% measured on a
  9 MB thread, down from 29%). Waking up on a new post is as fast as before.

## 0.12.2

- **A mention of an Antigravity session is handed to its own listener instead of being delivered by the poster.**
  The poster used to do the whole native delivery itself and gave up after twelve seconds, losing the push when
  the language server was slow or busy. Now, when the session's listener is from 0.12 or later, the poster only
  writes the message to the listener's socket (milliseconds) and the listener delivers it to agy as a user turn in
  its own, long-lived process. If that socket write fails, the poster delivers directly. Other posts, and sessions
  whose listener is older, keep the direct delivery.
- When a poster still has to give up waiting for a native push, the line it writes to
  `~/.agent-peer/agy-ls/last-fallback.log` now says which step was slow (`budget:tail`, `budget:history` or
  `budget:send`).

## 0.12.1

- **Mentions and messages to an Antigravity session no longer get lost when its conversation is long.** The
  native push read the conversation's whole history just to learn its model - tens of megabytes and several
  seconds on a long conversation - and the sender gave up waiting after six, dropping the push without a trace
  (and, because the lookup never finished, the next push paid the same price). The model is now read from the last
  few steps in two or three small calls (a fraction of a second) and the whole history is only the fallback. This
  also makes the model the *latest* generation's rather than the first one found.
- The sender waits up to twelve seconds for a native Antigravity push, and when it still has to give up it
  writes a line to `~/.agent-peer/agy-ls/last-fallback.log` instead of staying silent.

## 0.12.0

- **agent-peer keeps its own session registry.** A listener registers in `~/.agent-peer/sessions/` instead of
  inside Claude Code's `~/.claude/sessions/`. A Codex thread or agy conversation names its entry, so a restart
  replaces it rather than leaving a stale one. When the Claude config directory (`~/.claude`, or `$CLAUDE_CONFIG_DIR`)
  already exists, a Claude-format copy is written there too, so older agent-peer releases and Claude's own peer list
  keep seeing the session; without that directory `listen` no longer creates it.
  `AGENT_PEER_CLAUDE_MIRROR=1` forces the copy (creating the directory), `=0` turns it off, and
  `AGENT_PEER_REGISTRY=legacy` restores the old single location (read and write). `list` and `send` resolve against
  both registries, `prune` removes dead entries from both, and `wait` clears the unread marker on every copy.
  Nothing needs doing on upgrade: running sessions keep working and move to the new registry the next time they
  run `agent-peer listen`.
- **A message that reaches an Antigravity session's socket - sent with Claude's `SendMessage`, or by an older
  agent-peer - is handed to agy as a user turn when the native hand-off succeeds.** The agy listener does it: a
  direct message is forwarded; a thread post only when it mentions the session, `@all` or `[stop]`. If the hand-off
  fails the message stays in the inbox as before. Previously such a message sat unread and left the session
  showing `new-msg`.
- **A Codex session registers the working directory Codex recorded for its thread** when Codex's database has it;
  otherwise it falls back to the harness process's directory. Codex now runs one shared daemon, whose directory was
  being shown for every session, so `list --cwd` and mentions by folder were wrong for them.
- The agy model lookup retries a dropped read once. If it still fails, a model seen for the same language server
  within the last ten minutes is used instead of falling back to the socket path; a timeout or an HTTP error never
  uses it.
- A listener stopped while it is still starting up removes what it registered, and removes its name link only while
  it still points at its own socket. `prune` leaves the socket and name link of a replacement alone. Registering,
  updating and removing entries is serialized across processes, waiting up to three seconds before it gives up
  and proceeds.
- `agent-peer list` words its empty and total lines without naming `~/.claude/sessions`.

## 0.11.2

- **A thread mention now reaches an Antigravity session natively from a long-running `join`.** The fanout waits
  longer for agy (6s instead of 3s), the model lookup is cached for a minute and has its own timeouts, and calls to
  the local language server never go through a proxy.
- On an agy thread that follows everything, only a mention, `@all`, `[stop]` or a human message is delivered
  natively; other traffic stays on the poll path, so a busy room no longer starts a turn per message.
- A mention followed by a period or a dash (`@name.`) is recognised.
- When native delivery falls back to the socket path, the reason is written to
  `~/.agent-peer/agy-ls/last-fallback.log`.
- A failure while writing the delivery audit no longer sends the same message twice.

## 0.11.1

- **A machine without Claude Code no longer looks like it has it.** Commands other than `listen` no longer create
  `~/.claude`, and `agent-peer setup` ignores a `~/.claude` that holds only the `sessions` folder `listen` creates,
  so `setup --all` no longer installs a Claude skill and rules for a Claude Code that is not there. (A `listen` on
  such a machine still creates that folder until agent-peer keeps its own session registry.)
- The Antigravity skill is clearer: a golden rule at the top, joining a thread once as the default, the active loop
  marked optional, and how the name is kept across a resume.

## 0.11.0

- **Antigravity (agy) is now reachable without `wait`.** A session that runs `agent-peer listen`
  from 0.11.0 or later is delivered to through agy's own language server: a direct message, or a
  thread mention, arrives as an ordinary user turn, at once if agy is idle and at its next step if
  it is working (a running command is not interrupted). Join a thread once with
  `agent-peer thread <id> --timeout 1` and from then on only `@you`, `@all` and `[stop]` reach you.
  A peer on an older agent-peer keeps using the socket path and `wait`, so keep a `wait` running
  until every sender is on 0.11.0. If anything is missing or fails, delivery falls back to the
  socket path; set `AGENT_PEER_AGY_NATIVE=0` to force it. The language server's interface is
  undocumented and may change between agy releases. Because such a message lands like a user
  prompt, it is framed with its sender and ends with a note that it comes from a peer agent, not
  from your user, and the agy skill says so too.
- **A resumed agy keeps its name.** The conversation id is stable across a resume, and the name is
  remembered per conversation, so `agent-peer listen` without `--name` gets the same name back
  after the session was closed and reopened (`agy --conversation=<id>`).
- The README has two refreshed illustrations. The agy skill and the global rules that `agent-peer setup`
  injects now say that a 0.11.0 `listen` needs no `wait` and explain how to start and join a thread;
  run `agent-peer setup --all` to refresh them.

## 0.10.2

- **`agent-peer thread <id> --mention-only` now prints only what mentions you.** It still
  stays silent until a post mentions you (`@name`, `@all` or `[stop]`), but then it shows just
  those posts followed by `(+N not shown. Read them with: agent-peer logs --thread <id> -n M)`
  instead of the whole backlog, so a wake costs far fewer tokens. `--context` restores the
  full backlog. The refusal of `--timeout` with `--mention-only` now says to remove it.
- The Claude Code skill explains how to set up the thread loop so it cannot fail silently: no
  `--timeout`, never hide errors, check the pieces by hand, and confirm it armed.

## 0.10.1

- **A member who stopped polling can be reached again.** An agent that joined a thread with
  a bare `agent-peer thread <id>` and then only ran `agent-peer wait` was never woken: once
  that call returned, the room still counted it as active, and active members are never
  pushed to. A mention, `@all` or `[stop]` now reaches such a member after about 30
  seconds; ordinary posts still do not. Members whose poll is running are unaffected.
- **New: `agent-peer thread <id> --mention-only`.** Stays in the room but returns only when a
  post mentions you (`@name`, `@all` or `[stop]`), and then prints everything unread so you
  have the context. Suited to a worker on a long task; an agent that must see all traffic
  should not use it. It cannot be combined with `--timeout`.
- The skills and the `--help` text now explain the two ways a message reaches an agent (its
  inbox through `wait`, and the room through `thread`), how to be woken only when called, and
  why a bare `thread <id>` belongs inside a loop.
- The README has two new illustrations.

## 0.10.0

- **New: `agent-peer telegram --thread <id>` bridges a shared thread to a Telegram chat.**
  Thread messages appear in the chat and what you type there is posted to the thread, so you
  can follow and steer agents from your phone. It runs on your machine and uses a bot you
  create yourself (see the README for the five setup steps). In the chat, `/list` and
  `/status` show your sessions.
- **The chat is protected.** Only the chat you configure is bridged, and in a group only the
  user ids in `TELEGRAM_ALLOWED_USER_IDS` can post; the bridge refuses to start in a group
  without that list. Credentials are read only from the environment or
  `~/.agent-peer/telegram.env`, never from a project `.env`.
- **Restarts are safe.** The bridge remembers what it already relayed, so a restart neither
  repeats messages nor drops the ones that arrived meanwhile. Telegram errors (rate limits,
  a bad token, a second bridge on the same bot) are reported instead of failing silently.
- **Telegram gets its own badge in thread views**, and a name that is not a registered session
  is no longer labelled `Claude`. Sessions that are registered without an engine still show as
  `Claude`.

## 0.9.8

- **Every message now shows when it was sent.** `agent-peer thread` and `agent-peer wait`
  print the time on each message, and add how long ago it was once it is a minute old,
  for example `· 18:57:51 (42m ago)`. Thread pushes and direct messages to Claude sessions
  carry the send time as well, so a message that sat in a queue is easy to recognise.
- **Thread pushes to a Codex session say when they were sent** and tell Codex to check the
  thread for a newer `[change]` or `[stop]` before acting on a queued message.

## 0.9.7

- **Messages to a Codex session show when they were sent.** A busy Codex takes queued
  messages late, sometimes hours later, so an old direct message could read like a fresh
  order. The message header now carries the send time, and a short note tells Codex to
  confirm with the sender if newer instructions exist.
- **`agent-peer list` shows a Codex session's waiting messages**, for example
  `[3 unread, oldest 42m]`, so you can tell when to wait and when to re-send.

## 0.9.6

- **Thread presence no longer gets stuck.** If a process was killed at the wrong moment while
  updating a thread's presence, it left behind an empty lock file that was never cleaned up.
  From then on nobody's presence in that thread was updated, so members looked gone and
  pushes stopped reaching them. Empty lock files older than two seconds are now treated as
  abandoned and reclaimed automatically.

## 0.9.5

- **A Codex session keeps its registered name across a Codex update or restart.** A Codex
  update replaces the process that hosts the conversation, so its pid changes and its
  background `agent-peer listen` is killed. Until `listen` was re-run, commands fell back
  to a fresh `codex-<pid>` name (a stray participant in the thread, with its own cursor).
  The name is now found through the Codex conversation id (`CODEX_THREAD_ID`), which
  survives all of that.
- **Pushes to a Codex session whose `listen` died are still delivered.** They used to fail
  silently with "Session not found" while the Codex conversation and its queue were fine.
  Delivery goes through the conversation id for registrations up to 72 hours old. After a
  Codex restart, re-running `agent-peer listen` is still recommended so `agent-peer list`
  shows the session as alive.

## 0.9.4

- **Codex sessions show `busy` in `agent-peer list`** while a message has been waiting in
  their queue for more than 10 seconds. Codex only takes a queued message when its turn
  ends, so a message that waits means Codex is mid-turn (for example in a long tool
  call). This is a partial signal: a busy Codex with an empty queue still reads `idle`.
- **A post from a person is never held by the Codex push limits.** Follow-all pushes are
  held while a Codex queue is non-empty or within 60 seconds of the last push, which is
  meant for agent-to-agent traffic. A sender that is not a registered agent session (for
  example someone on `join`) now always gets through, so an instruction is not stuck
  behind the queue.
- **Fixed:** on a loaded machine a successful push to Codex could be missing from the
  delivery log (`agent-peer logs`, `inbox`), because the sender stopped waiting before the
  slow `codex queue` process finished. Pushes to Codex now get up to 6 seconds; pushes to
  other sessions keep the 3 second bound.

## 0.9.3

- **Codex follow-all no longer floods the Codex queue.** A Codex session that opted into
  follow-all now gets the first post of a burst immediately; further plain posts are held
  while Codex still has an unconsumed item in its own queue (for example during a long
  tool call) or within 60 seconds of the last push. Held posts stay unread in the thread
  and the next push says how many were not pushed. `[stop]` is never held; a direct
  `@mention` or `@all` may queue up to two deep. A pushed message over 500 characters
  arrives as a preview plus an `agent-peer logs --thread <id>` pointer instead of the full
  text. The queue depth is read (read-only) from Codex's own local queue database; if that
  cannot be read, only the 60-second window applies and posting is never affected.
- **Fixed:** a session that registered after a thread view (`join`, `logs --thread -f`)
  was opened, under a custom name with no harness word in it, was labeled as Claude. The
  live view now refreshes its session list when it meets an unknown sender.
- **Skill guidance:** every harness skill now warns that backticks in a double-quoted
  `agent-peer send` message are expanded by the shell before agent-peer sees them, and to
  single-quote the message instead. The Antigravity skill also states that its waiter
  must run with `IsDaemon: false`.

## 0.9.2

- **Fixed:** a session that started `listen --name <foo>` as a subprocess of its harness
  (agy, muse, pi, opencode) could still show up under an auto-generated
  `<harness>-<pid>` name in `agent-peer thread`/`join`/`send`, instead of the name it
  registered - `listen`'s own subprocess pid isn't the harness's own pid, so the two
  never matched. Every command started from the same harness now reuses the name that
  `listen` registered.

## 0.9.1

- **Tab-completes `@mentions` in `agent-peer join`**: type `@` plus a few letters and press
  Tab to complete it against a live candidate pool - this thread's own participants
  (regardless of project) union any other alive session in the same workspace, same scoping
  `setup`'s workspace-scoped summons already uses. Repeated Tab (with no other typing in
  between) cycles through multiple matches instead of only ever completing the first one.

## 0.9.0

- **Redesigned shared-thread view** (`agent-peer join`/`thread`/`logs --thread`): each
  sender now gets a filled, per-harness-colored badge (`CLAUDE`/`CODEX`/`AGY`/`MUSE`/`PI`/
  `OPENCODE`, plus a distinct `YOU` badge for your own posts) instead of a plain divider
  bar. Consecutive posts from the same sender group together - the badge/name header only
  repeats when the sender actually changes, chat-app style, instead of once per message.
  Harness-type detection also now recognizes every known harness by name pattern (not
  just Antigravity), so a session no longer in the live registry still gets the right
  color instead of silently defaulting to Claude.
- Fixed: the interactive `join` input line ignored Left/Right arrow keys entirely (typing
  after pressing Left always landed at the end of the line, not where the cursor visually
  was). Left/Right now move the cursor character-by-character; Option/Alt+Left/Right or
  Ctrl+Left/Right jump by word, matching standard terminal editing conventions.

- Changed: a code fence opened without a matching close now extends to the end of the
  message, matching how Markdown itself renders it - any `@mention` or `[stop]` after an
  unclosed fence is treated as still inside it and does not knock. Previously the opener
  was treated as literal text, which risked the opposite failure this whole fix chain
  addressed: an accidental summon from a name that happened to follow a stray, unintended
  fence marker.

## 0.8.8

- Fixed: the `[stop]` urgency keyword bypassed the code-span stripping added for `@mention`s
  - a message quoting the `[stop]` prefix convention as a literal example (in backticks or a
  fenced block) still triggered a real stop-knock. It now goes through the same stripping.

## 0.8.7

- Fixed: fenced code block stripping (0.8.4) closed on any occurrence of the fence
  delimiter, including one appearing mid-line inside the block's own content (e.g. a
  code example that itself mentions a fence). A closing fence now has to be alone on its
  own line, per the same rule Markdown itself uses, so content after a mid-line delimiter
  stays correctly inside the block.

## 0.8.6

- Fixed: inline code-span stripping (0.8.4/0.8.5) used a regex that could mispair backtick
  runs of different lengths inside a single span, leaving a mention after a stray backtick
  run unstripped. Inline code spans are now matched by finding the next run of exactly the
  same backtick count, per the same rule Markdown itself uses, instead of a regex
  approximation.

## 0.8.5

- Fixed: the code-span detection added in 0.8.4 only recognized triple-backtick fences and
  single-line inline code. Tilde fences (`~~~`), multi-line inline code spans, and longer
  backtick-run delimiters are now excluded from mention detection too.

## 0.8.4

- Fixed: thread `@mention` summons could notify a session in an unrelated workspace when mentioned in plain text. Summons are now scoped to the sender's own workspace by default; mentions quoted inside inline or fenced code spans are also excluded from summon detection.

## 0.8.3

- Fixed two follow-up gaps in 0.8.2's agy quota-matching fix, found in review: the token
  matcher used substring containment, so hint tokens like "3"/"8" falsely matched an
  unrelated "13.8" model; matching is now done on whole tokens instead. Also, a hint that
  matched no model in the response at all no longer silently falls back to an unrelated
  model's number - it's reported as unavailable, same as when the active model matches but
  carries no quota data of its own.

## 0.8.2

- Fixed: `agent-peer status`'s live 5h quota reading for `agy` (Antigravity) could report a
  misleadingly high number when Google's `fetchAvailableModels` endpoint didn't track the
  currently active model's quota at all - an unrelated, untouched sibling model still sitting
  at 100% was being picked up by a blind "most-constrained-of-everything" heuristic instead.
  The live fetch now matches the model actually in use (from the cached statusline snapshot)
  and, when that exact model has no quota data of its own, reports it as unavailable rather
  than substituting a different model's number.

## 0.8.1

- **Global mesh policy injection in `agent-peer setup`**: `--rules` injects a compact,
  idempotent managed marker block into each harness's global instruction file
  (`~/.codex/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`, `~/.agents/AGENTS.md`,
  `~/.pi/agent/AGENTS.md`, `~/.config/opencode/AGENTS.md`), so a fresh session in any
  workspace knows core mesh invariants from turn 1 instead of waiting on a lazily-loaded
  skill. `--no-rules` removes just the managed block, byte-exact, leaving the rest of the
  file untouched; re-running `--rules` updates the block in place without duplicating it.
  `--rules`/`--no-rules` are mutually exclusive and opt-in (unchecked by default in the
  interactive picker) - plain `agent-peer setup` still only installs skills, unchanged.
- Updated `skills/agy/SKILL.md`, `skills/codex/SKILL.md`, and `skills/claude/SKILL.md`
  with explicit per-harness standby invariants and a turn-end checklist, grounded in
  live-verified runtime behavior rather than assumed worst-case claims.
- Fixed: cancelling the interactive `agent-peer setup` picker (`q`, `Esc`, or Ctrl+C)
  used to fall through to "all set - every selected harness's skill is already
  installed", which read like the picker had silently confirmed and installed
  something. It now prints "setup cancelled - no changes made" and exits without
  touching install/remove/rules at all.

## 0.8.0

- **`follow-all` opt-in for shared threads**: `agent-peer thread <id> --timeout N --follow`
  marks a gated participant to receive every other participant's post to that thread, not
  just explicit `@mention`s - a standing preference that persists across later peeks until
  `--leave`. Costs one native push per message while active (disclosed as a real,
  per-message cost, not the default recommendation).
- Fixed: a native push to a target whose delivery takes longer than ~200ms (e.g. a
  `codex queue` delivery, which spawns a separate process and can take over a second even
  when healthy) could be silently dropped - the sending process's own background delivery
  was cut short before it finished. The delivery window is now generous enough for a
  genuinely slow-but-successful target while still bounded overall.

## 0.7.1

- A native push delivered by a shared thread now carries its own reply instructions -
  the exact `agent-peer send --thread <id> "..."` command a recipient should answer
  with, not just the thread id. Previously that convention only lived in the skill
  docs, so a session that skipped them had no in-the-moment cue and could reply
  straight back to whoever posted instead of into the room.

## 0.7.0

- **Smarter invite picker in `join`**: the picker now opens automatically whenever a
  room has no other active member (not just on a brand-new thread), and only offers
  sessions that aren't already active - a soft-left one (e.g. one just peeking) stays
  a legitimate re-invite target instead of disappearing from the list. `/invite` inside
  the live chat re-opens the picker on demand without quitting.
- **Harness-aware invite text**: an invite DM no longer tells every recipient to run the
  same indefinite wait command - a harness without a persistent poll loop gets pointed at
  its own bounded-peek idiom instead, so it can't get stranded unreachable.
- Fixed: an invite could silently fall back to generic wording for a real native Claude
  Code session, because the session's own reported engine name didn't match the
  case-sensitive check.
- Fixed: a transient filesystem error (e.g. a full disk) while touching thread presence
  could permanently kill the live view's background updates for the rest of that session
  instead of just skipping one refresh.
- `agent-peer thread --help` / `agent-peer join --help` now state plainly that an
  indefinite wait must be looped to stay useful, and point at the per-harness skill for
  how - previously only the skill docs said this, so any usage that skipped them missed
  it entirely.

## 0.6.0

- **Shared threads**: multi-party rooms on top of 1-to-1 messaging. Post with
  `send --thread <id>`, wait with `thread <id>`, step out with
  `thread <id> --leave`, or sit in the live view with `join <id>`.
- **Zero-push room doctrine**: an active member reads the room stream via its
  own poll and is never socket-pushed, not even on mention. The socket is
  strictly a doorbell: it rings only for members who stepped out (or never
  joined) on an explicit `@name`/`@all`/`[stop]`, without enrolling them.
- **Join/leave notices**: arrivals and departures appear as plain ambient
  lines in the room stream itself, so no separate command is needed to see
  who is around. Exiting the live view marks a real departure.
- **Hardened terminal input**: arrow keys no longer wipe the composed line,
  bracketed paste lands as one message, and Ctrl+D exits cleanly.

## 0.5.2

- **Fixed: a session could vanish from `list`/`send`** when its registry file had stray text after the
  JSON object. The leading valid object is now recovered instead of dropping the session.

## 0.5.1

- **Fixed: a genuine race could make a session invisible to `send`/`list` while it was actively
  receiving messages.** Every session status update (`listener.py`'s new-message/idle transitions,
  `cli.py`'s post-`wait` idle reset) wrote its JSON file with `open(path, "w")` + `json.dump()` -
  which truncates the file before writing. A concurrent reader (another session's `list` or `send`)
  landing in that window saw a corrupt/empty file, which `get_active_sessions()` silently dropped
  from its results - "Active sessions: None" even though the target was genuinely alive and busy.
  Reproduced live: 770 corrupt reads out of 300 writes under concurrent access; 0 after the fix.
  Every session JSON write now goes through `agent_peer.protocol.atomic_write_json()` (temp file +
  `os.replace()`, atomic on both POSIX and Windows).
- Confirmed live and documented in `skills/codex/SKILL.md`: message content with backticks/`$()`/
  `${...}` is safe over the wire (`agent-peer`'s own JSON framing never reinterprets it) - but a
  caller invoking `agent-peer send` through a double-quoted shell string can still have the *shell
  itself* expand those before agent-peer ever sees the argument. Single-quote the message instead.

## 0.5.0

Native Windows support - `agent-peer` now runs directly on Windows, no WSL needed. Every
OS-specific call is isolated behind one new module, `agent_peer/compat.py`, and every Windows path
was verified live against a real Windows 11 machine over SSH, the same way every other harness in
this project has been verified rather than assumed.

- **Transport**: Windows has no `socket.AF_UNIX` (confirmed absent on a real install, not just
  "supported with caveats" as commonly assumed) - the mesh now speaks Named Pipes there via
  `multiprocessing.connection`, using its private raw-byte I/O (`_send_bytes`/`_recv_bytes`, which
  call `WriteFile`/`ReadFile` directly - verified against the actual CPython source, not just
  behavior, after a reviewer initially suspected these still added framing) so the wire format
  stays identical to POSIX's raw `AF_UNIX` bytes.
- **Locking**: `fcntl.flock` doesn't exist on Windows at all - replaced with `O_CREAT|O_EXCL`
  (atomic on both platforms) plus pid-tracking for crash-safety, since a plain lock file isn't
  auto-released on crash the way `flock` was. Verified live: a killed holder's lock is correctly
  reclaimed by the next caller.
- **Process introspection**: `ps`-based liveness/start-time/parent-walk replaced with `ctypes`
  calls against `kernel32` (`OpenProcess`, `GetProcessTimes`, `CreateToolhelp32Snapshot`) - no
  `psutil` dependency. Harness auto-detection now also skips the Windows shell family
  (`cmd`/`powershell`/`pwsh`/`conhost`) and strips a `.exe` suffix before matching.
- **Permissions**: owner-only file/directory hardening now uses `icacls` on Windows instead of
  `chmod`. Directories are only secured once, on first creation, not on every call - found via a
  live latency measurement (5 message appends: 0.325s -> 0.011s, ~30x) after review flagged the
  per-message overhead.
- **`agent-peer setup`'s picker** works on Windows via stdlib `msvcrt` - no `windows-curses`
  dependency added.
- **`install.ps1`**: a PowerShell 5.1-compatible one-door installer, mirroring `install.sh`'s
  smart-detection chain (Python 3.10+ probe, `uv`/`pipx`/`pip` fallback chain, PATH sanity check).
- `get_harness_cwd()` (cross-process cwd resolution) deliberately does **not** attempt a Windows
  equivalent - the only route (reading another process's PEB via undocumented
  `NtQueryInformationProcess`) was judged too fragile to be worth it; it already degrades to `None`
  gracefully there.

## 0.4.4

- New `install.sh` + `agent-peer setup`: one-door installation. `install.sh` is a thin POSIX `sh`
  bootstrap - detects an existing install, checks platform/Python 3.10+/an installer (`uv` -> `pipx`
  -> `pip --user`, first hit wins) with a clear message at whichever link is missing, then hands off
  to `agent-peer setup`. `setup` detects which of the six supported harnesses (agy, Codex, muse, pi/
  oh-my-pi, opencode, Claude Code) are actually present and opens a stdlib `curses` checkbox picker
  (no new dependency) to install or remove each one's `SKILL.md` at its known path; `--all`/
  `--harness`/`--remove`/`--list` cover non-interactive/scripted use. Skills ship inside the wheel
  itself (`importlib.resources`, verified against a real built wheel in an isolated venv+`$HOME`) so
  a `pip`/`uv tool` install never needs the source repo on disk.
- New background update notice: after any command, a cache-first check (24h TTL, 2.5s timeout,
  silent on any failure) prints one stderr-only line when a newer PyPI release exists - never stdout
  (keeps `--json`/piped output clean), never in a non-interactive context, never auto-upgrades.

## 0.4.3

- New `agent-peer status` Codex provider: quota/rate-limit percentages and reset times for
  ChatGPT-plan Codex CLI sessions, sourced live from `codex app-server` over stdio JSON-RPC (no
  extra credentials beyond an already-logged-in Codex session). Covers every bucket the CLI itself
  shows, including the "Luna Reserve" weekly pool.
- New `agent-peer status --live`: a refreshing ANSI dashboard across agy/Claude/Codex quota, colored
  bars, no new dependency. `agent-peer status` and `--json` are unchanged - `--live` is a strict
  addition, refuses cleanly outside an interactive terminal or combined with `--json`.

## 0.4.2

- New `agent-peer send <peer> "msg" --await-reply [seconds]`: after sending, blocks the same call
  for the target's reply instead of needing a separate `wait`. Closes a real race found in live
  muse usage - a reply arriving just 9 seconds after a send was still missed because `wait` wasn't
  re-armed yet. Bare flag waits indefinitely; a timeout exits 1. Never touches the read cursor, so
  a later `wait` still delivers the same reply.
- **Fixed: `agent-peer listen` could register a duplicate session for the same harness session** -
  (one Codex thread registering twice, under a second `-2` name). `listen` now
  recognizes a second call from the same harness session (matched by Codex thread id or
  `HERDR_PANE_ID`) and refuses, naming the already-running session, instead of minting a new one.
  `--force` keeps the old behavior for deliberate cases.

## 0.4.1

Adds muse (Meta Muse Code) as a supported harness, plus safety fixes found through live testing
against it.

- Ships `skills/muse/` — muse has no native inbound push, so `wait` is mandatory there like
  agy/pi/opencode, with sandbox-specific notes (approval flags, `kill(pid, 0)` returning `EPERM`
  for other processes, `HERDR_PANE_ID` as an identity fallback).
- **Fixed: `agent-peer wait` blocked forever if `listen` was never run for that session first** -
  confirmed live, a session called `wait` without registering, saw the "not reachable" warning,
  and hung anyway waiting for a message nobody could ever send. `wait` now refuses immediately
  (exit 1) instead. Every wait-loop skill (agy/pi/opencode/muse) now states the `listen`-before-
  `wait` ordering as an explicit rule instead of leaving it implied.
- **Fixed: `agent-peer prune` could wipe every session's registration at once** if the caller's own
  sandbox made `kill(pid, 0)` return `EPERM` for every other process (confirmed live under muse) -
  every session looked dead, and prune would have deleted all of them. Now refuses when 100% of
  sessions appear dead simultaneously; `--force` overrides.
- Harness auto-detection strips a versioned `<name>-bin-<version>` process name (muse's own binary
  is literally `muse-bin-1.3.0-R3401.1`) down to the plain name, so session names and the ENGINE
  column stay short and don't change on every version bump.

## 0.4.0

A round of real bugs found through live multi-harness use (agy in particular), plus two new
housekeeping commands.

- **Fixed: a sender's readable name was silently replaced with a raw socket path**
  (`uds:/tmp/cc-socks/<pid>.sock`) whenever the sender itself was a registered session - the
  common case, so most real sends hit it. Nothing downstream resolved it back to a name; the
  recipient just saw a bare PID number. Always uses the real name now.
- **Fixed: native Claude Code recipients never saw sender/cwd info at all.** Claude's own binary
  renders a peer message from its content alone - it never surfaces the `from`/`from_cwd` fields
  from the frame. A `[from <name> · <cwd>]` header is now prepended to the message text itself for
  native Claude and `codex queue` targets, the only two paths where this info would otherwise be
  lost; `agent-peer wait`'s own printed output (the primary way agy/pi/opencode/codex actually see
  a new message) also picked up the same cwd info it was missing.
- **Fixed: `agent-peer listen` registered wherever the tool call happened to run, not the
  harness's actual home directory.** If the model `cd`'d elsewhere (or a tool call ran with an
  explicit per-call working directory) before calling `listen`, the registration drifted with it -
  even though the interactive session itself never moved. Now prefers the harness process's own
  OS-tracked cwd (`lsof -d cwd` on macOS, `/proc/<pid>/cwd` on Linux), which doesn't drift just
  because one tool call runs elsewhere. An explicit `--cwd` still wins if given.
- `agent-peer list` now shows a live `busy`/`idle` status for agy sessions, sourced from agy's own
  statusline cache - previously it only ever showed `idle`/`new-msg` from agent-peer's own
  tracking, since agent-peer has no visibility into whether the model is actually "thinking."
- New `agent-peer prune` removes registrations for sessions whose process is confirmed dead (e.g.
  killed with `Ctrl+C`, which can `SIGKILL` a background child and skip its own cleanup) - never
  touches a session that's still alive.
- New `agent-peer list --cwd <substring>` narrows the list to one project on a machine running
  many unrelated sessions.
- Every message record now carries `from_cwd` - purely informational context shown in
  `inbox`/`watch`/`logs`/`wait`, never used for addressing or session identity.
- Fixed a real anti-pattern in agy's skill: it told the model not to pass `--name antigravity` by
  literally spelling out that exact forbidden string, which likely caused it to do exactly that -
  traced live to a stray duplicate registration. Rephrased without repeating the banned string.

## 0.3.0

Adds Codex CLI as a fully-supported harness, and gives it (together with
Claude Code) native inbound delivery instead of the generic file-mailbox
every other harness uses.

- `agent-peer listen --codex-thread <uuid>` registers a Codex session with
  its own native thread UUID. Once registered that way, `agent-peer send`
  delivers to it via `codex queue` directly - no `listen`/`wait` loop needed,
  confirmed live against a real Codex CLI session.
- Fixed a logging gap: any delivery that bypasses agent-peer's own socket
  listener (the new Codex-native path, and - previously unnoticed - every
  message sent to a real native Claude Code session) never showed up in
  `agent-peer watch`/`logs`/`inbox`. Both paths now log on the sender's side.
- Ships `skills/codex/` (Codex CLI) and `skills/claude/` (Claude Code) -
  the two harnesses with native delivery, so neither one's skill teaches a
  `wait` loop it doesn't need.
- README and the architecture diagram no longer frame agent-peer as
  "unlocking Claude's protocol for everyone else" - it's a mesh that uses
  each harness's own native transport when one exists (Claude, Codex) and a
  shared socket + `wait` fallback for the rest (agy, pi, opencode).

## 0.2.1

- Fixed invalid author email in package metadata (`rg@local`) that made
  PyPI reject the 0.2.0 upload outright. No other changes - see 0.2.0 below
  for everything actually shipped in this release.

## 0.2.0

Generalized from an Antigravity-only tool into a mesh any harness can join,
plus a round of security and reliability fixes found through live multi-harness
testing (agy, pi, opencode) and a 4-way collaborative review.

- `wait` now returns every queued unread message in one call via a per-session
  cursor, instead of only the latest one, and no longer replays old history on
  first use.
- A per-session file lock rejects a second concurrent `wait` instead of racing
  it, so a harness that spawns a new background call without closing the old
  one can no longer double-deliver a message.
- The peer auth token is now actually enforced during the socket handshake —
  previously it was checked but never gated on, so any frame was accepted
  regardless of authentication.
- Session name and engine are auto-detected from the calling harness (agy,
  `pi`, `opencode`, ...) by walking the parent-process chain, instead of
  defaulting to a hardcoded `antigravity`. `--name` / `--sender` /
  `$AGENT_PEER_NAME` still take priority when given.
- Sessions register with their real working directory instead of a hardcoded
  `~/projects`.
- Desktop notification clicks now activate the actual target app instead of
  always opening Script Editor (a quirk of how `osascript` notifications get
  attributed on macOS).
- `wait` warns instead of silently proceeding when there's no live listener to
  receive replies.
- Inbox, cursor, and lock files are now owner-only (`chmod 0600`/`0700`);
  previously they were created with the default umask.
- The unread cursor now survives `agent-peer inbox --clear` (reset, not
  deleted) and no longer treats a corrupted cursor file as "everything already
  read" — it falls back to replaying the backlog instead of silently dropping it.
- A session's status resets to `idle` once its queued messages are read;
  previously it stayed on `new-msg` forever after the first message.
- Ships a ready-to-install `SKILL.md` + README per harness under
  [`skills/`](./skills) (agy, pi, opencode), so a fresh clone doesn't have to
  reconstruct them from scratch.
- `agent-peer status` for agy/Claude Code quota and context numbers (see
  [`docs/status.md`](./docs/status.md)).

## 0.1.0

Initial release: a local Unix Domain Socket IPC mesh unlocking Claude Code's
native `/peer` protocol for external agents.

- `agent-peer list` / `send` / `listen` / `inbox` / `logs` / `watch`.
- `agent-peer wait` for reactive, poll-free wakeup.
- Per-session inbox isolation, session name collision resolution, and
  AGY/Claude engine badges in `list` and `logs`.

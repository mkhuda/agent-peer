import sys
import os
import argparse
import json
import time
import re

from . import compat

from .registry import get_active_sessions, is_superseded, remove_session, resolve_session, update_session
from .sender import send_message
from . import outbox
from .listener import PeerListener
from .inbox import read_inbox, clear_inbox, wait_for_message, wait_for_reply
from .native import get_native
from .thread import append_thread_message, wait_for_thread_message, leave_thread_presence, split_for_mention_only, list_threads, remove_thread
from .codex_queue import thread_cwd, queue_state, purge_queue, save_purged
from .join import run_join
from .logs import show_logs, show_thread_logs
from .agy_status import format_agy_status, get_agy_status_dict
from .claude_status import format_claude_status, get_claude_status_dict
from .codex_status import format_codex_status, get_codex_status_dict
from .protocol import get_lock_path, auto_session_name, detect_harness_identity, get_harness_cwd, SOCKET_DIR
from . import agy_live
from . import __version__
from . import harness_detect, setup_rules, setup_tui, update_check

def cmd_list(args):
    sessions = get_active_sessions()

    cwd_filter = getattr(args, "cwd", None)
    if cwd_filter:
        needle = os.path.expanduser(cwd_filter).rstrip("/").lower()
        sessions = [s for s in sessions if needle in (s.get("cwd") or "").lower()]

    if not sessions:
        print("No active sessions found." if not cwd_filter else f"No sessions found with cwd matching '{cwd_filter}'.")
        return

    print(f"{'PID':<8} {'SESSION NAME':<24} {'ENGINE':<8} {'STATUS':<8} {'ALIVE':<6} {'SOCKET':<28} {'CWD'}")
    print("-" * 110)
    outbox.revive()
    held = outbox.pending_counts()
    for s in sessions:
        pid = str(s.get("pid", ""))
        name = s.get("name") or "(untitled)"
        engine = s.get("agentType", "Claude")
        status = s.get("status") or "-"
        alive = "yes" if s.get("alive") else "no"
        sock = os.path.basename(s.get("messagingSocketPath", ""))
        cwd = s.get("cwd", "")
        # Shorten home in cwd
        home = os.path.expanduser("~")
        if cwd.startswith(home):
            cwd = "~" + cwd[len(home):]
        if len(cwd) > 30:
            cwd = "..." + cwd[-27:]
        queued = f"  [{s['queued']} unread, oldest {_short_age(s.get('queuedOldestAgeS', 0))}]" if s.get("queued") else ""
        if held.get(s.get("pid")):
            queued += f"  [{held[s['pid']]} held, waiting for it to be free]"
        print(f"{pid:<8} {name:<24} {engine:<8} {status:<8} {alive:<6} {sock:<28} {cwd}{queued}")
    print(f"\nTotal: {len(sessions)} sessions")

def _clock(ts) -> str:
    """HH:MM:SS, with the date when older than a day; empty when the record has no time."""
    if not isinstance(ts, (int, float)) or ts <= 0:
        return ""
    fmt = "%H:%M:%S" if time.time() - ts < 86400 else "%m-%d %H:%M:%S"
    age = time.time() - ts
    ago = f" ({_short_age(int(age))} ago)" if age >= 60 else ""
    return " · " + time.strftime(fmt, time.localtime(ts)) + ago


def _short_age(seconds: int) -> str:
    return f"{seconds}s" if seconds < 60 else f"{seconds // 60}m" if seconds < 3600 else f"{seconds // 3600}h"


def cmd_prune(args):
    """Remove registrations for sessions whose process is confirmed dead
    (ALIVE: no in 'list') - e.g. a listener killed with SIGKILL never got the
    chance to clean up after itself. Never touches a session still alive."""
    sessions = get_active_sessions()
    dead = [s for s in sessions if not s.get("alive")]
    if not dead:
        print("Nothing to prune - every registered session is alive.")
        return

    # A sandboxed kill(pid, 0) can EPERM for every other process, making a
    # live session look dead - refuse rather than wipe the whole registry.
    if len(dead) == len(sessions) and len(sessions) > 1 and not args.force:
        print(
            f"⚠️  All {len(sessions)} registered sessions show ALIVE: no at once - refusing to "
            "prune.\n"
            "This is more likely a sandboxed environment blocking the liveness check itself "
            "(e.g. kill(pid, 0) returning EPERM for other processes) than every session "
            "genuinely dying simultaneously. Re-run with --force if you're sure they're really "
            "all dead.",
            file=sys.stderr,
        )
        sys.exit(1)

    for s in dead:
        pid = s.get("pid")
        name = s.get("name") or "(untitled)"
        superseded = is_superseded(s.get("copies") or [], s.get("sessionId"))
        removed = remove_session(s.get("copies") or [], s.get("sessionId"))
        paths = []
        if not compat.IS_WINDOWS and not superseded and not compat.is_pid_alive(pid):  # alive now = pid reused
            # Named Pipes aren't filesystem entries - nothing to unlink, and
            # messagingSocketPath is just a pipe id there, not a real path.
            link = os.path.join(SOCKET_DIR, f"{name}.sock")
            paths.append(s.get("messagingSocketPath"))
            if os.path.islink(link) and os.readlink(link) == s.get("messagingSocketPath"):
                paths.append(link)  # a replacement listener may own this name now
        for p in paths:
            if not p:
                continue
            if os.path.exists(p) or os.path.islink(p):
                try:
                    os.unlink(p)
                    removed.append(p)
                except OSError:
                    pass
        print(f"🧹 Pruned '{name}' (PID {pid}, dead) - removed {len(removed)} file(s)")

    print(f"\nPruned {len(dead)} dead session(s).")

def cmd_codex_queue(args):
    """Show or empty the messages waiting in a Codex session's own queue."""
    if bool(args.target) == bool(args.thread):
        print("Give a Codex session name or PID, or --thread <Codex thread id>.", file=sys.stderr)
        sys.exit(2)
    if args.thread:
        thread_id, label = args.thread, args.thread
    else:
        match = [s for s in get_active_sessions()
                 if str(s.get("pid")) == args.target or (s.get("name") or "").lower() == args.target.lower()]
        codex = sorted((s for s in match if s.get("codexThreadId")), key=lambda s: not s.get("alive"))
        if not codex:
            what = "is not a Codex session with a thread" if match else "is not registered"
            print(f"'{args.target}' {what}. Check `agent-peer list`, or pass --thread <Codex thread id>.", file=sys.stderr)
            sys.exit(1)
        thread_id, label = codex[0]["codexThreadId"], codex[0].get("name") or args.target
    if not args.purge:
        state = queue_state(thread_id)
        if state is None:
            print("Cannot read the Codex queue database under ~/.codex.", file=sys.stderr)
            sys.exit(1)
        n, oldest = state
        age = f", oldest {_short_age(int(time.time() - oldest))} old" if n and oldest else ""
        print(f"{label}: {n} message(s) waiting{age}." + (f" Empty it with: agent-peer codex-queue {args.target or '--thread ' + thread_id} --purge" if n else ""))
        return
    try:
        items = purge_queue(thread_id)
    except Exception as e:
        print(f"Could not empty the Codex queue ({type(e).__name__}: {e}). Nothing was deleted; try again in a moment.", file=sys.stderr)
        sys.exit(1)
    if not items:
        print(f"{label}: queue already empty.")
        return
    path = save_purged(label, items)
    print(f"{label}: removed {len(items)} waiting message(s). Copy saved to {path}")


def cmd_outbox(args):
    """Messages held for busy Claude sessions: list, deliver now, or cancel."""
    if args.target:
        try:
            session, _, _ = resolve_session(args.target)
            pids = {session["pid"]: session.get("name") or str(session["pid"])}
        except ValueError:
            if not args.target.isdigit():
                print(f"❌ {args.target}: no such session.", file=sys.stderr)
                sys.exit(1)
            pids = {int(args.target): args.target}
    else:
        if args.flush or args.cancel:
            print("❌ --flush and --cancel need a target: agent-peer outbox <name-or-pid> --flush", file=sys.stderr)
            sys.exit(2)
        names = {s.get("pid"): s.get("name") for s in get_active_sessions()}
        pids = {pid: names.get(pid) or str(pid) for pid in outbox.pending_counts()}
    if args.cancel:
        for pid, name in pids.items():
            n = outbox.cancel(pid, args.id)
            print(f"{name}: cancelled {n} held message(s).")
        return
    if args.flush:
        for pid, name in pids.items():
            before = len(outbox.describe(pid))
            outbox.request_flush(pid)
            done = wait_until_empty(pid, 8.0)
            left = len(outbox.describe(pid))
            print(f"{name}: delivered {before - left} of {before} held message(s)." + ("" if done else f" {left} still waiting."))
        return
    shown = False
    for pid, name in pids.items():
        rows = outbox.describe(pid)
        if not rows:
            continue
        shown = True
        print(f"{name} (PID {pid}): {len(rows)} held")
        for r in rows:
            print(f"  {r['id']}  from {r['from']:<18} {r['priority']:<6} {_short_age(int(r['age_s'])):>6} ago  {r['text']}")
    if not shown:
        print("Nothing is held.")


def wait_until_empty(pid, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not outbox.describe(pid):
            return True
        time.sleep(0.1)
    return False


def cmd_send(args):
    sender = args.sender or os.environ.get("AGENT_PEER_NAME") or auto_session_name()

    if args.thread:
        if args.target is not None:
            print("❌ --thread takes the message as the sole positional argument - don't also pass a target.", file=sys.stderr)
            sys.exit(1)
        if not args.message.strip():
            print("❌ Message is empty.", file=sys.stderr)
            sys.exit(1)
        record = append_thread_message(args.thread, sender, args.message)
        print(f"✅ Posted to thread '{args.thread}' as seq {record['seq']} (from {sender})")
        return

    if args.target is None:
        print("❌ Missing target: 'agent-peer send <target> <message>', or 'agent-peer send --thread <id> <message>'.", file=sys.stderr)
        sys.exit(1)

    # Captured before delivery so a fast reply can never predate the baseline.
    sent_at = time.time()
    try:
        res = send_message(
            target=args.target,
            content=args.message,
            priority=args.priority,
            from_name=sender,
            queue=not args.now
        )
        if res.get("queued"):
            print(f"⏳ Queued for {res['target_name']} (PID {res['target_pid']}): it is busy, so this goes out when it is free (position {res['queue_position']}).")
            print(f"   Inspect: agent-peer outbox {res['target_name']}   Interrupt instead: add --now")
        else:
            print(f"✅ Delivered in {res['elapsed_ms']}ms to {res['target_name']} (PID {res['target_pid']})")
            print(f"   Socket:   {res['target_socket']}")
            print(f"   Priority: {res['priority']}")
            print(f"   From:     {res['from']}")
            print(f"   Message:  {res['message']}")
    except Exception as e:
        print(f"❌ Failed to send: {e}", file=sys.stderr)
        sys.exit(1)

    if args.await_reply is None:
        return
    # Observational only: watches the sender's own inbox for the target's
    # reply without touching the read cursor (a later `wait` still owns that).
    timeout = args.await_reply if args.await_reply > 0 else None
    reply = wait_for_reply(
        session=sender,
        from_name=res["target_name"],
        after_ts=sent_at,
        timeout=timeout
    )
    if reply:
        print(f"📬 [REPLY from {reply.get('from', 'unknown')}]: {reply.get('content')}")
        sys.exit(0)
    print(f"Timeout waiting for a reply from {res['target_name']}.")
    sys.exit(1)

def cmd_listen(args):
    name = args.name or os.environ.get("AGENT_PEER_NAME") or auto_session_name()
    # Engine is detected independently of the session name, even if --name
    # was given manually, so it always reflects the real calling harness.
    harness, harness_pid = detect_harness_identity()
    codex_thread_id = args.codex_thread or os.environ.get("CODEX_THREAD_ID")
    # A Codex thread knows its own cwd; otherwise prefer the harness process's stable cwd over ours.
    cwd = args.cwd or thread_cwd(codex_thread_id) or (get_harness_cwd(harness_pid) if harness_pid else None)
    native = get_native(harness)
    listener = PeerListener(
        name=name,
        cwd=cwd,
        agent_type=(harness.upper() if harness else None),
        codex_thread_id=codex_thread_id,
        force=args.force,
        harness_pid=harness_pid,
        extra_registration=native.listen_info(os.environ) if native else None,
        on_registered=(lambda registered: native.remember_name(os.environ, registered)) if native else None
    )
    listener.run()

def cmd_telegram(args):
    """Lazy import keeps the Telegram code off every other command's startup path."""
    from . import telegram_bridge, telegram_procs

    if args.action == "list":
        rows = telegram_procs.running(args.thread)
        if not rows:
            print("No Telegram bridge is running.")
            return
        print(f"{'THREAD':<28} {'PID':<8} {'UP':<8} NAME")
        for r in rows:
            up = _short_age(int(time.time() - r["started"])) if r.get("started") else "?"
            print(f"{r.get('thread') or '?':<28} {r['pid']:<8} {up:<8} {r.get('name') or '(started by an older version)'}")
        return
    if args.action in ("kill", "killall"):
        if args.action == "kill" and not args.thread:
            print("--thread is required. Use 'agent-peer telegram killall' to stop every bridge.", file=sys.stderr)
            sys.exit(2)
        if args.action == "killall" and args.thread:
            print("killall stops every bridge. Use 'agent-peer telegram kill --thread ID' to stop one.", file=sys.stderr)
            sys.exit(2)
        results = telegram_procs.stop(args.thread)
        if not results:
            print("No Telegram bridge is running." if not args.thread else f"No Telegram bridge is running for thread '{args.thread}'.")
            return
        for r in results:
            print(f"{r['result'].capitalize()}: bridge for '{r['thread']}' (PID {r['pid']})")
        if any(r["result"] in ("not allowed", "still running") for r in results):
            sys.exit(1)
        return
    if args.print_chat_id:
        sys.exit(telegram_bridge.print_chat_ids(args.env_file))
    thread = args.thread or os.environ.get("AGENT_PEER_TELEGRAM_THREAD")
    if not thread:
        print("--thread is required (or set AGENT_PEER_TELEGRAM_THREAD).", file=sys.stderr)
        sys.exit(2)
    sys.exit(telegram_bridge.run(thread, args.name or telegram_bridge.DEFAULT_NAME, args.env_file, args.max_age))

def cmd_inbox(args):
    session = args.session or os.environ.get("AGENT_PEER_NAME")
    if args.clear:
        clear_inbox(session=session)
        print(f"Inbox for '{session or 'all'}' cleared.")
        return

    messages = read_inbox(session=session, limit=args.limit)
    if not messages:
        target_label = f" for '{session}'" if session else ""
        print(f"Inbox{target_label} is empty.")
        return

    target_label = f" for '{session}'" if session else ""
    print(f"📬 Recent messages{target_label} ({len(messages)}):\n")
    for m in messages:
        iso = m.get("received_iso", "-")
        sender = m.get("from", "unknown")
        prio = m.get("priority", "normal")
        content = m.get("content", "")
        cwd_suffix = f" (cwd: {m['from_cwd']})" if m.get("from_cwd") else ""
        print(f"[{iso}] From: {sender}{cwd_suffix} (Priority: {prio})")
        print(f"   {content}\n")

def _refuse_if_unreachable(session: str):
    """'wait' only reads the inbox, it never opens a socket itself - if
    nobody ever ran 'listen' for this session, nobody could 'send' to it
    either, so blocking is a guaranteed dead end. Refuse rather than hang
    forever; never auto-starts a listener itself."""
    try:
        resolve_session(session)
    except Exception:
        print(f"❌ No listener running for session '{session}' - nobody can reach you via 'agent-peer send' right now, so 'wait' would block forever for nothing. Run 'agent-peer listen' first.", file=sys.stderr)
        sys.exit(1)

def _reset_status_idle(session: str):
    """Best-effort: reset status back to 'idle' after wait reads a message -
    listener.py sets 'new-msg' but never clears it on its own."""
    try:
        session_data, _, _ = resolve_session(session)
        update_session(session_data["copies"], {"status": "idle", "statusUpdatedAt": int(time.time() * 1000)}, session_data.get("sessionId"))
    except Exception:
        pass

def cmd_wait(args):
    """Wait for unread messages (backlog or next arrival), print them, exit 0 (triggering agent wakeup)."""
    timeout = args.timeout if args.timeout > 0 else None
    # No explicit --name: auto-detect the calling harness instead of falling
    # back to the merged global inbox.
    session = args.session or os.environ.get("AGENT_PEER_NAME") or auto_session_name()

    _refuse_if_unreachable(session)

    # Guard against a second concurrent 'wait' racing the same cursor - a
    # crashed holder's lock is reclaimed automatically (compat.acquire_lock).
    lock_path = get_lock_path(session)
    lock_handle = compat.acquire_lock(lock_path)
    if lock_handle is None:
        label = session or "(default)"
        print(f"❌ 'agent-peer wait' for session '{label}' is already running in another process. Close the old one before starting a new one.", file=sys.stderr)
        sys.exit(1)
    compat.secure_file(lock_path)

    try:
        msgs = wait_for_message(session=session, timeout=timeout)
        if msgs:
            for msg in msgs:
                from_label = msg.get("from", "unknown")
                cwd_suffix = f" ({msg['from_cwd']})" if msg.get("from_cwd") else ""
                print(f"📬 [NEW MESSAGE from {from_label}{cwd_suffix}{_clock(msg.get('received_at'))}]: {msg.get('content')}")
            _reset_status_idle(session)
            sys.exit(0)
        else:
            print("Timeout waiting for message.")
            sys.exit(1)
    finally:
        compat.release_lock(lock_handle)

def cmd_join(args):
    """The human-facing one-door entry - invite (on a new thread, or
    --invite) then a live two-way view. Agents keep using
    'agent-peer thread <id>' instead; this needs a real TTY."""
    # A human typing this directly (not inside an AI harness) has no
    # detectable harness identity - fall back to the OS username rather
    # than auto_session_name()'s harness-derived "agent-<pid>".
    participant = args.name or os.environ.get("AGENT_PEER_NAME") or compat.current_username() or auto_session_name()
    if not sys.stdin.isatty():
        print("❌ 'agent-peer join' needs an interactive terminal. Agents should use 'agent-peer thread <id>' instead.", file=sys.stderr)
        sys.exit(1)
    run_join(args.thread_id, participant, invite=args.invite, all_scope=args.all)

def _ago(seconds: int) -> str:
    return f"{seconds // 86400}d" if seconds >= 172800 else _short_age(seconds)


def _names(names, limit=2) -> str:
    return "-" if not names else ", ".join(names[:limit]) + (f" +{len(names) - limit}" if len(names) > limit else "")


def cmd_thread_list(args):
    """Every thread on this machine with its latest activity and who is in it."""
    threads = list_threads()
    if args.json:
        print(json.dumps(threads, indent=2))
        return
    if not threads:
        print("No threads yet. Start one with: agent-peer send --thread <name> \"message\"")
        return
    print(f"{'THREAD':<26} {'LAST #':>7}  {'LAST ACTIVITY':<22} {'ACTIVE':<40} {'LEFT'}")
    print("-" * 110)
    for t in threads:
        last = "-"
        if t["lastTs"]:
            last = f"{_ago(max(0, int(time.time() - t['lastTs'])))} ago {t['lastFrom'] or ''}".strip()
        active = _names(t["active"] + [f"{n}?" for n in t["stale"]])
        print(f"{t['thread'][:26]:<26} {t['seq']:>7}  {last[:22]:<22} {active:<40} {len(t['left']) or '-'}")
    print(f"\nTotal: {len(threads)} threads. ACTIVE = still polling; 'name?' = marked active but its process is gone; LEFT = members who stepped out.")
    print("Read one: agent-peer logs --thread <name>")


def cmd_thread_rm(args):
    """Delete one thread (a copy of its transcript is kept)."""
    if not args.target:
        print("Give the thread to remove: agent-peer thread rm <name>  (see: agent-peer thread list)", file=sys.stderr)
        sys.exit(2)
    try:
        r = remove_thread(args.target, force=args.force)
    except ValueError as e:
        print(f"❌ {e}", file=sys.stderr)
        sys.exit(1)
    print(f"🗑  Removed thread '{r['thread']}' ({r['records']} records, {r['files']} files). Copy of the transcript: {r['backup']}")
    if r["forced"]:
        print("Members still polling it will recreate it empty on their next post; tell them to stop.")
    if r.get("blocked"):
        print(f"{len(r['blocked'])} file(s) are still held open by a running member. Stop it, then run the same command again.")


def cmd_thread(args):
    """Wait for unread messages on a shared thread, print them, exit 0 -
    mirrors cmd_wait's per-caller lock guard, pointed at shared state."""
    if args.thread_id == "list" and not args.leave:  # reserved: not a thread name
        cmd_thread_list(args)
        return
    if args.thread_id == "rm" and not args.leave:  # reserved: not a thread name
        cmd_thread_rm(args)
        return
    if args.thread_id == "join" and not args.leave:  # reserved: not a thread name
        if not args.target:
            print("Give the thread to join: agent-peer join <name>  (see: agent-peer thread list)", file=sys.stderr)
            sys.exit(2)
        args.thread_id = args.target
        cmd_join(args)
        return
    if args.interactive:
        cmd_join(args)
        return
    timeout = args.timeout if args.timeout > 0 else None
    participant = args.name or os.environ.get("AGENT_PEER_NAME") or auto_session_name()

    if args.context and not args.mention_only:
        print("❌ --context only applies together with --mention-only.", file=sys.stderr)
        sys.exit(2)
    if args.match is not None and not args.mention_only:
        print("❌ --match only applies together with --mention-only.", file=sys.stderr)
        sys.exit(2)
    match = None
    if args.match is not None:
        try:
            match = re.compile(args.match, re.IGNORECASE)
        except re.error as e:
            print(f"❌ --match is not a valid regular expression ({e}). Fix the pattern and run it again.", file=sys.stderr)
            sys.exit(2)
    if args.mention_only and timeout is not None:
        print("❌ --mention-only already waits until you are mentioned; remove --timeout (a timed call is a peek, and each timeout would wake you for nothing).", file=sys.stderr)
        sys.exit(2)

    if args.leave:
        if leave_thread_presence(args.thread_id, participant):
            print(f"Left thread '{args.thread_id}' - banter will no longer push you, but @mentions still knock. Rejoin anytime: agent-peer thread {args.thread_id}")
        else:
            print(f"Not present in thread '{args.thread_id}' - nothing to leave.")
        return

    lock_path = get_lock_path(f"thread.{args.thread_id}.{participant}")
    lock_handle = compat.acquire_lock(lock_path)
    if lock_handle is None:
        print(f"❌ 'agent-peer thread {args.thread_id}' for '{participant}' is already running in another process. Close the old one before starting a new one.", file=sys.stderr)
        sys.exit(1)
    compat.secure_file(lock_path)

    try:
        if timeout is None and sys.stdin.isatty() and sys.stderr.isatty():
            print(f"Waiting for new messages in '{args.thread_id}' as '{participant}' (Ctrl+C to stop). "
                  f"To type and invite agents instead: agent-peer join {args.thread_id}", file=sys.stderr)
        follow = True if args.follow else None
        msgs = wait_for_thread_message(args.thread_id, participant, timeout=timeout, follow=follow, mention_only=args.mention_only, match=match)
        if msgs:
            hidden = span = 0
            if args.mention_only and not args.context:
                msgs, hidden, span = split_for_mention_only(msgs, participant, match)
            for msg in msgs:
                print(f"📬 [{args.thread_id} #{msg.get('seq')} from {msg.get('from', 'unknown')}{_clock(msg.get('ts'))}]: {msg.get('content')}")
            if hidden:
                print(f"(+{hidden} not shown. Read them with: agent-peer logs --thread {args.thread_id} -n {span})")
            sys.exit(0)
        else:
            print("Timeout waiting for a thread message.")
            sys.exit(1)
    finally:
        compat.release_lock(lock_handle)

def cmd_logs(args):
    """View full detailed message logs with color formatting and live tail."""
    limit = 0 if args.all else args.limit
    if args.thread:
        show_thread_logs(
            args.thread,
            limit=limit,
            follow=args.follow,
            query=args.query,
            raw=args.raw,
            no_color=args.no_color,
            viewer=args.viewer,
        )
        return
    show_logs(
        limit=limit,
        session=args.session,
        follow=args.follow,
        query=args.query,
        raw=args.raw,
        no_color=args.no_color
    )

def cmd_status(args):
    """Show quota/context status across every provider agent-peer bridges (agy, Claude, Codex)."""
    providers = [args.provider] if args.provider else ["agy", "claude", "codex"]

    if args.live:
        if args.json:
            print("❌ --live and --json are mutually exclusive.", file=sys.stderr)
            sys.exit(1)
        if not sys.stdout.isatty():
            print("❌ --live needs an interactive terminal. Use --json for scripts/cron instead.", file=sys.stderr)
            sys.exit(1)
        from .status_tui import run_live
        run_live(providers if args.provider else None, interval=args.interval, no_color=args.no_color)
        return

    if args.json:
        out = {}
        if "agy" in providers:
            out["agy"] = get_agy_status_dict()
        if "claude" in providers:
            out["claude"] = get_claude_status_dict()
        if "codex" in providers:
            out["codex"] = get_codex_status_dict()
        print(json.dumps(out, indent=2))
        return

    sections = []
    if "agy" in providers:
        sections.append(f"── agy (Antigravity) ──────────────────────\n{format_agy_status(as_json=False)}")
    if "claude" in providers:
        sections.append(f"── claude (Claude Code) ────────────────────\n{format_claude_status(as_json=False)}")
    if "codex" in providers:
        sections.append(f"── codex (Codex CLI) ───────────────────────\n{format_codex_status(as_json=False)}")
    print("\n\n".join(sections))

def cmd_agy_live_5h(args):
    """Internal plumbing for statusline.sh's own self-refresh, not meant
    to be run directly."""
    result, error = agy_live.fetch_live_5h_quota()
    print(json.dumps({"result": result, "error": error}))
    sys.exit(1 if error else 0)

def cmd_watch(args):
    """Watch incoming peer messages in real-time (live stream)."""
    args.follow = True
    cmd_logs(args)

def cmd_setup(args):
    """One-door skill installer: detect harnesses, pick, copy SKILL.md files."""
    entries = harness_detect.detect_all()
    by_id = {e["id"]: e for e in entries}

    if args.list:
        for e in entries:
            state = e["evidence"] if e["installed"] else "not detected"
            have = "skill installed" if e["skill_present"] else "skill missing"
            rules_have = "rules injected" if e.get("rules_present") else "rules absent"
            print(f"{e['id']:10} {e['label']:22} {state} [{have}] [{rules_have}]")
        return

    rules_opt_in = getattr(args, "rules", False)

    if getattr(args, "no_rules", False) and not (args.all or args.harness):
        rule_targets = {e["id"] for e in entries if e.get("rules_present") or e["installed"]}
        rules_res = setup_rules.remove_rules(sorted(rule_targets))
        for hid in rules_res["removed"]:
            print(f"removed rules for {hid}: {by_id[hid]['rules_target']}")
        for hid in rules_res["missing"]:
            print(f"no rules to remove for {hid}")
        return

    if args.harness:
        unknown = [h for h in args.harness if h not in by_id]
        if unknown:
            print(f"unknown harness: {', '.join(unknown)} (choose from: {', '.join(by_id)})", file=sys.stderr)
            sys.exit(2)
        selected = set(args.harness)
        initial = set()
    elif args.all:
        selected = {e["id"] for e in entries if e["installed"]}
        initial = set()
    else:
        try:
            selected, tui_rules = setup_tui.pick_harnesses(entries)
            if tui_rules:
                rules_opt_in = True
        except RuntimeError as exc:
            print(f"agent-peer setup: {exc}", file=sys.stderr)
            sys.exit(2)
        if selected is None:
            print("setup cancelled - no changes made")
            return
        initial = setup_tui._initial_checked(entries)

    if getattr(args, "no_rules", False):
        rule_targets = selected if args.harness else {e["id"] for e in entries if e["installed"] or e.get("rules_present")}
        rules_res = setup_rules.remove_rules(sorted(rule_targets))
        for hid in rules_res["removed"]:
            print(f"removed rules for {hid}: {by_id[hid]['rules_target']}")
        for hid in rules_res["missing"]:
            print(f"no rules to remove for {hid}")
        if not args.remove:
            return

    if args.remove:
        skill_targets = selected if args.harness else {e["id"] for e in entries if e["skill_present"]}
        result = setup_tui.remove_skills(sorted(skill_targets))
        for hid in result["removed"]:
            print(f"removed {hid}: {by_id[hid]['target']}")
        for hid in result["missing"]:
            print(f"nothing to remove for {hid}")
        if rules_opt_in:
            rule_targets = selected if args.harness else {e["id"] for e in entries if e.get("rules_present") or e["skill_present"]}
            rules_res = setup_rules.remove_rules(sorted(rule_targets))
            for hid in rules_res["removed"]:
                print(f"removed rules for {hid}: {by_id[hid]['rules_target']}")
        return

    to_install = sorted(selected - initial) if not (args.all or args.harness) else sorted(selected)
    to_remove = sorted((initial - selected) & {e["id"] for e in entries if e["skill_present"]})
    if to_remove:
        result = setup_tui.remove_skills(to_remove)
        for hid in result["removed"]:
            print(f"removed {hid}: {by_id[hid]['target']}")
    if not to_install and not to_remove and not rules_opt_in:
        print("all set - every selected harness's skill is already installed")
        return
    if to_install:
        result = setup_tui.install_skills(to_install)
        for hid in result["installed"]:
            print(f"installed {hid}: {by_id[hid]['target']}")
        for hid in result["skipped"]:
            print(f"skipped {hid}: bundled skill not found in this install", file=sys.stderr)

    if rules_opt_in:
        rules_targets = sorted(selected)
        if not rules_targets:
            rules_targets = sorted({e["id"] for e in entries if e["installed"]})
        rules_res = setup_rules.install_rules(rules_targets)
        for hid in rules_res["installed"]:
            print(f"injected rules for {hid}: {by_id[hid]['rules_target']}")

def _tolerate_unencodable_output():
    """A Windows console or pipe on a legacy code page raises on the status symbols; print a placeholder instead."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def main():
    _tolerate_unencodable_output()
    parser = argparse.ArgumentParser(
        prog="agent-peer",
        description="Local IPC mesh for AI coding agents (Claude Code, Codex CLI, Antigravity, pi, opencode) - send messages and wake up any peer session, no polling"
    )
    parser.add_argument("-v", "--version", action="version", version=f"agent-peer {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # list
    p_list = subparsers.add_parser("list", help="List all active Claude Code / Agent sessions")
    p_list.add_argument("--cwd", default=None, help="Only show sessions whose working directory contains this substring (e.g. a project folder name)")
    p_list.set_defaults(func=cmd_list)

    # prune
    p_prune = subparsers.add_parser("prune", help="Remove registrations for sessions whose process is confirmed dead (ALIVE: no)")
    p_prune.add_argument("--force", action="store_true", help="Proceed even if every registered session shows ALIVE: no at once (normally refused - likely a sandboxed liveness check, not real)")
    p_prune.set_defaults(func=cmd_prune)

    p_cq = subparsers.add_parser("codex-queue", help="Show or empty the messages waiting in a Codex session's own queue")
    p_cq.add_argument("target", nargs="?", help="Codex session name or PID (see `agent-peer list`)")
    p_cq.add_argument("--thread", help="Codex thread id, for a session that is no longer registered")
    p_cq.add_argument("--purge", action="store_true", help="Delete every waiting message; a copy is saved under ~/.agent-peer/purged/")
    p_cq.set_defaults(func=cmd_codex_queue)

    p_ob = subparsers.add_parser("outbox", help="Messages held for busy Claude sessions: list them, deliver them now, or cancel them")
    p_ob.add_argument("target", nargs="?", help="Session name or PID; omit to list every held message")
    p_ob.add_argument("--flush", action="store_true", help="Deliver the held messages now, even though the session is busy")
    p_ob.add_argument("--cancel", action="store_true", help="Drop the held messages without delivering them")
    p_ob.add_argument("--id", default=None, help="With --cancel: only the message with this id")
    p_ob.set_defaults(func=cmd_outbox)

    # send
    p_send = subparsers.add_parser("send", help="Send a real-time message to a session")
    p_send.add_argument("target", nargs="?", default=None, help="Target session name or PID (e.g. projects-00, fe, 22748) - omit when using --thread")
    p_send.add_argument("message", help="Message text to send")
    p_send.add_argument("--priority", choices=["now", "next", "later"], default="now", help="Delivery priority (default: now)")
    p_send.add_argument("--now", action="store_true", help="Deliver at once even if the target is a busy Claude session (default: hold the message until it is free; a message starting with [stop] is never held)")
    p_send.add_argument("--sender", default=None, help="Sender identity name (default: $AGENT_PEER_NAME, else auto-detected from the calling harness, e.g. agy-<pid>, pi-<pid>)")
    p_send.add_argument("--await-reply", nargs="?", const=0.0, default=None, type=float, metavar="SECONDS", help="After delivering, block until the target replies (first message from them past send-time, exit 0) or the timeout lapses (exit 1). Bare flag waits indefinitely; does not consume the read cursor.")
    p_send.add_argument("--thread", default=None, metavar="ID", help="Post to a shared thread instead of one recipient - every participant running 'agent-peer thread <ID>' sees it. No target positional with this flag.")
    p_send.set_defaults(func=cmd_send)

    # listen
    p_listen = subparsers.add_parser("listen", help="Start UDS listener to receive messages from peers")
    p_listen.add_argument("--name", default=None, help="Session name to register in Claude registry (default: $AGENT_PEER_NAME, else auto-detected from the calling harness, e.g. agy-<pid>, pi-<pid>)")
    p_listen.add_argument("--codex-thread", default=None, help="This Codex session's own thread UUID (default: $CODEX_THREAD_ID). When set, 'agent-peer send' to this session delivers via native 'codex queue' instead of the file-based inbox.")
    p_listen.add_argument("--cwd", default=None, help="Working directory to register (default: the calling harness process's own cwd via lsof/procfs, not wherever this specific command happens to run - falls back to os.getcwd() if that's unavailable)")
    p_listen.add_argument("--force", action="store_true", help="Allow a second listener from this same harness session (default refuses, naming the already-running session instead of minting a '-2' dupe)")
    p_listen.set_defaults(func=cmd_listen)

    # telegram
    p_telegram = subparsers.add_parser(
        "telegram",
        help="Bridge a shared thread to a Telegram chat, both directions (blocks until Ctrl+C); list or stop running bridges",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Mirror one shared thread into one Telegram chat, in both directions. The command keeps running until Ctrl+C.",
        epilog="""examples:
  agent-peer telegram --thread dev-room       start a bridge for one thread
  agent-peer telegram list                    show the bridges that are running
  agent-peer telegram kill --thread dev-room  stop that thread's bridge
  agent-peer telegram killall                 stop every running bridge

Bridges that share one bot compete for the messages sent to it, so run one bridge per bot and
stop it with 'kill' before bridging another thread.""",
    )
    p_telegram.add_argument("action", nargs="?", choices=["list", "kill", "killall"], help="list: show the running bridges; kill: stop one (needs --thread); killall: stop every bridge. Omit to start a bridge.")
    p_telegram.add_argument("--thread", default=None, metavar="ID", help="Thread to bridge (or $AGENT_PEER_TELEGRAM_THREAD); with list, show only this thread; with kill, the bridge to stop")
    p_telegram.add_argument("--name", default=None, help="This bridge's identity in the thread (default: telegram-bridge)")
    p_telegram.add_argument("--env-file", default=None, metavar="PATH", help="File with TELEGRAM_BOT_KEY, TELEGRAM_CHAT_ID (default: ~/.agent-peer/telegram.env)")
    p_telegram.add_argument("--max-age", type=float, default=0, metavar="MINUTES", help="Relay thread messages up to this many minutes old when the bridge starts (default: 0, only new messages; skipped ones are counted in one line)")
    p_telegram.add_argument("--print-chat-id", action="store_true", help="Print chat and user ids with pending messages, then exit (message the bot once first)")
    p_telegram.set_defaults(func=cmd_telegram)

    # inbox
    p_inbox = subparsers.add_parser("inbox", help="View received messages")
    p_inbox.add_argument("--name", "--session", dest="session", default=None, help="Filter inbox by session name or PID (default: all)")
    p_inbox.add_argument("--limit", type=int, default=20, help="Number of messages to show (default: 20)")
    p_inbox.add_argument("--clear", action="store_true", help="Clear all messages in inbox")
    p_inbox.set_defaults(func=cmd_inbox)

    # wait
    p_wait = subparsers.add_parser("wait", help="Wait for next incoming message and exit 0 (reactive agent trigger)")
    p_wait.add_argument("--name", "--session", dest="session", default=None, help="Wait specifically for messages sent to this session name or PID (default: $AGENT_PEER_NAME, else auto-detected from the calling harness, e.g. agy-<pid>, pi-<pid>)")
    p_wait.add_argument("--timeout", type=float, default=0, help="Timeout in seconds (0 = wait indefinitely)")
    p_wait.set_defaults(func=cmd_wait)

    # thread - shared multi-party discussion
    p_thread = subparsers.add_parser("thread", help="Wait on a shared thread - a discussion several sessions can post into freely, not just one recipient at a time", epilog="Presence note: an indefinite wait holds active room presence only while this command keeps running - loop it continuously (see skills/<your-harness>/SKILL.md for the exact per-harness idiom).")
    p_thread.add_argument("thread_id", help="Thread name (e.g. dev-sync, arch-review) - shared by everyone who posts/waits on it, nothing to create first. `thread list` shows every thread on this machine and `thread rm <name>` deletes one (the names 'list', 'rm' and 'join' are reserved)")
    p_thread.add_argument("target", nargs="?", help="With `thread rm` or `thread join`: the thread to delete or join")
    p_thread.add_argument("--json", action="store_true", help="With `thread list`: print machine-readable JSON")
    p_thread.add_argument("--force", action="store_true", help="With `thread rm`: delete even while a member is still polling it")
    p_thread.add_argument("--name", default=None, help="This participant's identity in the thread (default: $AGENT_PEER_NAME, else auto-detected from the calling harness)")
    p_thread.add_argument("--timeout", type=float, default=0, help="Timeout in seconds (0 = wait indefinitely - only safe when this call itself is looped: a finished bare call leaves you marked active with no poll behind it; a bounded timeout is just a peek)")
    p_thread.add_argument("--leave", action="store_true", help="Step out: banter stops pushing you but @mentions still knock (cursor kept - rejoin replays the backlog)")
    p_thread.add_argument("--follow", action="store_true", help="Opt in to follow-all: every other participant's post knocks while you're gated, not just @mentions - costs one push per message, standing until --leave (see skills/codex/SKILL.md for the cost trade-off)")
    p_thread.add_argument("--mention-only", action="store_true", help="Stay in the room but return only when a post mentions you (@name, @all or [stop]); prints just those posts plus a line saying how many others were left out and the `logs -n` command that shows them. Not for agents that must see all traffic.")
    p_thread.add_argument("--match", metavar="REGEX", default=None, help="With --mention-only: also return posts whose text matches this regular expression (case-insensitive), e.g. --match 'deploy done|tests passed'. Mentions still count; system lines never match")
    p_thread.add_argument("--context", action="store_true", help="With --mention-only: print every unread post, not just the mentions")
    p_thread.add_argument("-i", "--interactive", action="store_true", help="Human live view instead of a one-shot wait - alias for 'agent-peer join'")
    p_thread.add_argument("-I", "--invite", action="store_true", help="With --interactive: always show the invite picker, even rejoining an existing thread")
    p_thread.add_argument("-a", "--all", action="store_true", help="With --interactive: scope the invite picker mesh-wide instead of just this workspace")
    p_thread.set_defaults(func=cmd_thread)

    # join - the human one-door entry: invite + live two-way view
    p_join = subparsers.add_parser("join", help="Interactive live view of a shared thread for a human foreman - invites agents on a new thread, reads/sends in one screen", epilog="Presence note: the live view only stays live while this process runs - agents holding active presence must loop their thread call per skills/<harness>/SKILL.md, not rely on a single one-shot call.")
    p_join.add_argument("thread_id", help="Thread name (e.g. dev-sync, arch-review) - shared by everyone who posts/waits on it, nothing to create first")
    p_join.add_argument("--name", default=None, help="This participant's identity in the thread (default: $AGENT_PEER_NAME, else auto-detected from the calling harness)")
    p_join.add_argument("-I", "--invite", action="store_true", help="Always show the invite picker, even rejoining an existing thread")
    p_join.add_argument("-a", "--all", action="store_true", help="Scope the invite picker mesh-wide instead of just this workspace")
    p_join.set_defaults(func=cmd_join)

    # logs / log
    p_logs = subparsers.add_parser("logs", aliases=["log"], help="View formatted full message logs directly in terminal")
    p_logs.add_argument("-n", "--limit", type=int, default=20, help="Number of messages to display (default: 20)")
    p_logs.add_argument("-a", "--all", action="store_true", help="Show all message history without limit")
    p_logs.add_argument("-f", "-w", "--follow", "--watch", dest="follow", action="store_true", help="Live stream / watch new messages in real-time (like tail -f)")
    p_logs.add_argument("-s", "--name", "--session", dest="session", default=None, help="Filter messages by session name or PID")
    p_logs.add_argument("-q", "--grep", "--query", dest="query", default=None, help="Search messages containing keyword")
    p_logs.add_argument("--thread", default=None, metavar="ID", help="View a shared thread's transcript instead of the mesh inbox - shows who's currently present, supports -f/--follow")
    p_logs.add_argument("--as", dest="viewer", default=None, metavar="NAME", help="With --thread: highlight this participant's own messages (double divider, different accent, '(you)' badge)")
    p_logs.add_argument("--raw", action="store_true", help="Output raw unformatted JSON lines")
    p_logs.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")
    p_logs.set_defaults(func=cmd_logs)

    # status
    p_status = subparsers.add_parser("status", help="Show quota/context status for agy, Claude Code, and/or Codex")
    p_status.add_argument("--provider", choices=["agy", "claude", "codex"], help="Limit to one provider (default: all)")
    p_status.add_argument("--json", action="store_true", help="Machine-readable JSON instead of formatted text")
    p_status.add_argument("--live", action="store_true", help="Refreshing ANSI dashboard instead of a one-shot printout (requires a TTY)")
    p_status.add_argument("--interval", type=float, default=20.0, help="Seconds between refreshes in --live mode (default: 20)")
    p_status.add_argument("--no-color", action="store_true", help="Disable ANSI color codes in --live mode")
    p_status.set_defaults(func=cmd_status)

    # agy-live-5h: plumbing statusline.sh calls for its own throttled refresh;
    # `agent-peer status` doesn't need this, it calls agy_live directly.
    p_agy_live = subparsers.add_parser("agy-live-5h", help="(internal) one-shot live 5h quota fetch, used by statusline.sh")
    p_agy_live.set_defaults(func=cmd_agy_live_5h)

    # setup
    p_setup = subparsers.add_parser("setup", help="Detect installed harnesses and install/remove their agent-peer skills")
    p_setup.add_argument("--all", action="store_true", help="Install skills for all detected harnesses without the interactive picker")
    p_setup.add_argument("--harness", action="append", default=[], metavar="ID", help="Install this harness's skill (repeatable; use with --remove to uninstall)")
    rules_group = p_setup.add_mutually_exclusive_group()
    rules_group.add_argument("--rules", action="store_true", help="Inject mesh discipline into user-global instruction files (~/.codex/AGENTS.md, ~/.claude/CLAUDE.md, etc.)")
    rules_group.add_argument("--no-rules", action="store_true", help="Remove injected mesh discipline from user-global instruction files without touching installed skills")
    p_setup.add_argument("--remove", action="store_true", help="Remove instead of install")
    p_setup.add_argument("--list", action="store_true", help="Show detection results without changing anything")
    p_setup.set_defaults(func=cmd_setup)

    # watch
    p_watch = subparsers.add_parser("watch", help="Watch incoming peer messages in real-time (live stream)")
    p_watch.add_argument("-n", "--limit", type=int, default=10, help="Number of recent messages to show (default: 10)")
    p_watch.add_argument("-a", "--all", action="store_true", help="Show all previous messages before watching")
    p_watch.add_argument("-s", "--name", "--session", dest="session", default=None, help="Filter messages by session name or PID")
    p_watch.add_argument("-q", "--grep", "--query", dest="query", default=None, help="Search messages containing keyword")
    p_watch.add_argument("--raw", action="store_true", help="Output raw unformatted JSON lines")
    p_watch.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")
    p_watch.set_defaults(func=cmd_watch)

    args = parser.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        sys.exit(130)
    finally:
        # Background update notice: stderr only, TTY only, cache-first - never
        # blocks a real command on network and never auto-upgrades (0022 Step 6).
        # finally so it still runs on the many command paths that sys.exit()
        # directly (send/wait/prune and others) instead of returning plainly.
        update_check.maybe_notify(__version__)

if __name__ == "__main__":
    main()

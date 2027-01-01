"""A person typing thread commands by hand: 'thread join', a waiting hint, a clean Ctrl+C, and an explained empty invite list."""

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

from tests.helpers import REPO_ROOT, isolated_env, isolated_home, run_cli, skip_on_windows, wait_until


class ThreadHumanEntryTest(unittest.TestCase):
    def setUp(self):
        self._cm = isolated_home()
        self.home = self._cm.__enter__()

    def tearDown(self):
        self._cm.__exit__(None, None, None)

    def thread_names(self):
        out = run_cli(["thread", "list", "--json"], self.home).stdout
        return [t["thread"] for t in json.loads(out)]

    def test_thread_join_opens_the_live_view_instead_of_creating_a_thread_named_join(self):
        p = run_cli(["thread", "join", "room-a", "--name", "me"], self.home)
        self.assertEqual(p.returncode, 1)
        self.assertIn("needs an interactive terminal", p.stderr)
        self.assertNotIn("join", self.thread_names())

    def test_thread_join_without_a_thread_says_what_to_give(self):
        p = run_cli(["thread", "join"], self.home)
        self.assertEqual(p.returncode, 2)
        self.assertIn("agent-peer join <name>", p.stderr)

    def test_help_lists_join_as_a_reserved_name(self):
        self.assertIn("'join'", run_cli(["thread", "--help"], self.home).stdout)

    @skip_on_windows("needs a POSIX pseudo-terminal")
    def test_waiting_on_a_terminal_says_how_to_stop_and_where_the_live_view_is_and_ctrl_c_is_quiet(self):
        import pty
        master, slave = pty.openpty()
        proc = subprocess.Popen(
            [sys.executable, "-m", "agent_peer", "thread", "room-a", "--name", "me", "--mention-only"],
            cwd=REPO_ROOT, env=isolated_env(self.home), stdin=slave, stdout=subprocess.PIPE, stderr=slave,
        )
        os.close(slave)
        try:
            seen = b""
            deadline = time.time() + 10
            while b"agent-peer join room-a" not in seen and time.time() < deadline:
                try:
                    seen += os.read(master, 4096)
                except OSError:
                    break
            self.assertIn(b"Waiting for new messages in 'room-a' as 'me'", seen)
            self.assertIn(b"agent-peer join room-a", seen)
            proc.send_signal(signal.SIGINT)
            self.assertTrue(wait_until(lambda: proc.poll() is not None, timeout=10), "Ctrl+C did not stop the wait")
            with contextlib.suppress(OSError):
                seen += os.read(master, 4096)
            self.assertEqual(proc.returncode, 130)
            self.assertNotIn(b"Traceback", seen)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            proc.stdout.close()
            os.close(master)

    def test_a_wait_without_a_terminal_prints_no_hint(self):
        p = run_cli(["thread", "room-a", "--name", "me", "--timeout", "1"], self.home)
        self.assertNotIn("Waiting for new messages", p.stderr)


class EmptyInviteListTest(unittest.TestCase):
    def invite(self, candidates, all_scope):
        from agent_peer import join
        out = io.StringIO()
        with mock.patch.object(join, "_candidate_sessions", return_value=candidates), \
             mock.patch.object(join, "read_thread_presence", return_value={"busy-one": {"left": False}}), \
             contextlib.redirect_stdout(out):
            result = join.invite_agents("room-a", "me", all_scope=all_scope)
        return result, out.getvalue()

    def test_an_empty_workspace_says_so_and_points_at_the_machine_wide_list(self):
        result, text = self.invite([], all_scope=False)
        self.assertEqual(result, [])
        self.assertIn("No agents are running in this workspace", text)
        self.assertIn("-a", text)

    def test_an_empty_machine_says_so(self):
        self.assertIn("No other agents are running on this machine", self.invite([], all_scope=True)[1])

    def test_agents_who_are_all_in_the_thread_already_are_not_reported_as_missing(self):
        already = [{"name": "busy-one", "agentType": "CLAUDE", "cwd": "/x"}]
        self.assertIn("already in this thread", self.invite(already, all_scope=False)[1])


if __name__ == "__main__":
    unittest.main()

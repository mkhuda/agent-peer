"""agent-peer telegram list / kill / killall: find the running bridges through their pid files and stop them."""

import json
import os
import subprocess
import sys
import time
import unittest

from tests.helpers import REPO_ROOT, isolated_env, isolated_home, run_cli, skip_on_windows, wait_until

SLEEPER = [sys.executable, "-c", "import time; time.sleep(120)"]


def _start_token(pid):
    from agent_peer.protocol import get_proc_start
    return get_proc_start(pid)


class TelegramProcsTest(unittest.TestCase):
    def setUp(self):
        self._cm = isolated_home()
        self.home = self._cm.__enter__()
        self.children = []

    def tearDown(self):
        for c in self.children:
            if c.poll() is None:
                c.kill()
            c.wait(timeout=5)
            for pipe in (c.stdout, c.stderr):
                if pipe:
                    pipe.close()
        self._cm.__exit__(None, None, None)

    def bridge(self, thread, token="auto", name="telegram-bridge", bot=None):
        """A stand-in bridge: a live process plus the pid file a real bridge writes."""
        child = subprocess.Popen(SLEEPER, env=isolated_env(self.home))
        self.children.append(child)
        d = os.path.join(self.home, ".agent-peer")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f"telegram.{thread}.pid"), "w", encoding="utf-8") as fh:
            json.dump({"pid": child.pid, "thread": thread, "name": name, "bot": bot, "started": time.time(),
                       "start_token": _start_token(child.pid) if token == "auto" else token}, fh)
        return child

    def pid_file(self, thread):
        return os.path.join(self.home, ".agent-peer", f"telegram.{thread}.pid")

    def test_nothing_running_says_so(self):
        for action in (["list"], ["kill", "--thread", "room-a"], ["killall"]):
            out = run_cli(["telegram", *action], self.home)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("No Telegram bridge is running", out.stdout)

    def test_list_shows_each_running_bridge(self):
        a, b = self.bridge("room-a"), self.bridge("room-b")
        out = run_cli(["telegram", "list"], self.home).stdout
        self.assertIn("room-a", out)
        self.assertIn(str(a.pid), out)
        self.assertIn("room-b", out)
        self.assertIn(str(b.pid), out)

    def test_killall_stops_every_bridge_and_removes_its_pid_file(self):
        a, b = self.bridge("room-a"), self.bridge("room-b")
        out = run_cli(["telegram", "killall"], self.home)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("room-a", out.stdout)
        self.assertIn("room-b", out.stdout)
        self.assertTrue(wait_until(lambda: a.poll() is not None and b.poll() is not None, timeout=10))
        self.assertFalse(os.path.exists(self.pid_file("room-a")))
        self.assertFalse(os.path.exists(self.pid_file("room-b")))

    def test_kill_with_a_thread_stops_only_that_bridge(self):
        a, b = self.bridge("room-a"), self.bridge("room-b")
        out = run_cli(["telegram", "kill", "--thread", "room-a"], self.home)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(wait_until(lambda: a.poll() is not None, timeout=10))
        self.assertIsNone(b.poll(), "the other bridge must keep running")
        self.assertTrue(os.path.exists(self.pid_file("room-b")))

    def test_kill_without_a_thread_and_killall_with_one_are_refused(self):
        a = self.bridge("room-a")
        for argv, hint in ((["kill"], "killall"), (["killall", "--thread", "room-a"], "kill --thread")):
            out = run_cli(["telegram", *argv], self.home)
            self.assertEqual(out.returncode, 2)
            self.assertIn(hint, out.stderr)
        time.sleep(0.3)
        self.assertIsNone(a.poll(), "a refused command must stop nothing")

    def test_the_thread_environment_variable_does_not_narrow_killall(self):
        a, b = self.bridge("room-a"), self.bridge("room-b")
        run_cli(["telegram", "killall"], self.home, env_extra={"AGENT_PEER_TELEGRAM_THREAD": "room-a"})
        self.assertTrue(wait_until(lambda: a.poll() is not None and b.poll() is not None, timeout=10))

    def test_a_recycled_pid_is_never_signalled(self):
        child = self.bridge("room-a", token="a-different-process-start")
        out = run_cli(["telegram", "killall"], self.home)
        self.assertIn("No Telegram bridge is running", out.stdout)
        time.sleep(0.5)
        self.assertIsNone(child.poll(), "a process that is not the recorded bridge must be left alone")
        self.assertFalse(os.path.exists(self.pid_file("room-a")), "the stale pid file is cleaned up")

    def test_a_pid_file_of_a_dead_process_is_cleaned_up(self):
        child = self.bridge("room-a")
        child.kill()
        child.wait(timeout=5)
        out = run_cli(["telegram", "list"], self.home)
        self.assertIn("No Telegram bridge is running", out.stdout)
        self.assertFalse(os.path.exists(self.pid_file("room-a")))

    def test_starting_a_second_bridge_for_the_same_thread_is_refused(self):
        self.bridge("room-a")
        env_file = os.path.join(self.home, "tg.env")
        with open(env_file, "w", encoding="utf-8") as fh:
            fh.write("TELEGRAM_BOT_KEY=x\nTELEGRAM_CHAT_ID=123\n")
        os.chmod(env_file, 0o600)
        out = run_cli(["telegram", "--thread", "room-a", "--env-file", env_file], self.home)
        self.assertEqual(out.returncode, 1)
        self.assertIn("already running", out.stderr)
        self.assertIn("kill --thread room-a", out.stderr)

    def env_file(self, bot_key):
        path = os.path.join(self.home, f"tg-{bot_key}.env")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"TELEGRAM_BOT_KEY={bot_key}\nTELEGRAM_CHAT_ID=123\n")
        os.chmod(path, 0o600)
        return path

    def test_a_bridge_for_another_thread_on_the_same_bot_is_refused_with_the_kill_command(self):
        from agent_peer.telegram_procs import bot_id
        a = self.bridge("dev-room", bot=bot_id("shared-bot"))
        out = run_cli(["telegram", "--thread", "new-room", "--env-file", self.env_file("shared-bot")], self.home)
        self.assertEqual(out.returncode, 1)
        self.assertIn("dev-room", out.stderr)
        self.assertIn("agent-peer telegram kill --thread dev-room", out.stderr)
        self.assertIsNone(a.poll())
        self.assertFalse(os.path.exists(self.pid_file("new-room")))

    @skip_on_windows("the real bridge is stopped gracefully with SIGTERM and cleans up its own child")
    def test_a_bridge_on_a_different_bot_starts_without_complaint(self):
        from agent_peer.telegram_procs import bot_id
        self.bridge("dev-room", bot=bot_id("first-bot"))
        code = (
            "import sys\n"
            f"sys.path.insert(0, {REPO_ROOT!r})\n"
            "from agent_peer import telegram_bridge as tb\n"
            "tb._api = lambda *a, **k: {'ok': True, 'result': []}\n"
            f"sys.exit(tb.run('new-room', 'bridge', {self.env_file('second-bot')!r}, 0))\n"
        )
        proc = subprocess.Popen([sys.executable, "-c", code], env=isolated_env(self.home), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.children.append(proc)
        self.assertTrue(wait_until(lambda: os.path.exists(self.pid_file("new-room")), timeout=10), "the second bridge never started")
        run_cli(["telegram", "kill", "--thread", "new-room"], self.home)
        self.assertTrue(wait_until(lambda: proc.poll() is not None, timeout=10))
        self.assertNotIn("Bridge for thread", proc.stderr.read().decode("utf-8", "replace"))

    @skip_on_windows("bridges without a pid file are found through the POSIX process table")
    def test_a_bridge_started_by_an_older_version_is_found_and_stopped(self):
        old = subprocess.Popen(SLEEPER + ["agent-peer", "telegram", "--thread", "legacy-room"], env=isolated_env(self.home))
        self.children.append(old)
        self.assertIn("legacy-room", run_cli(["telegram", "list"], self.home).stdout)
        out = run_cli(["telegram", "kill", "--thread", "legacy-room"], self.home)
        self.assertIn("legacy-room", out.stdout)
        self.assertTrue(wait_until(lambda: old.poll() is not None, timeout=10))

    def test_help_explains_the_management_commands(self):
        out = run_cli(["telegram", "--help"], self.home).stdout
        for text in ("killall", "list", "agent-peer telegram kill --thread", "one bridge per bot"):
            self.assertIn(text, out)

    @skip_on_windows("the real bridge is stopped gracefully with SIGTERM and cleans up its own child")
    def test_killall_stops_a_real_bridge_and_its_pid_file_goes_away(self):
        env_file = os.path.join(self.home, "tg.env")
        with open(env_file, "w", encoding="utf-8") as fh:
            fh.write("TELEGRAM_BOT_KEY=x\nTELEGRAM_CHAT_ID=123\n")
        os.chmod(env_file, 0o600)
        code = (
            "import sys\n"
            f"sys.path.insert(0, {REPO_ROOT!r})\n"
            "from agent_peer import telegram_bridge as tb\n"
            "tb._api = lambda *a, **k: {'ok': True, 'result': []}\n"
            f"sys.exit(tb.run('room-real', 'bridge', {env_file!r}, 0))\n"
        )
        proc = subprocess.Popen([sys.executable, "-c", code], env=isolated_env(self.home), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.children.append(proc)
        self.assertTrue(wait_until(lambda: os.path.exists(self.pid_file("room-real")), timeout=10), "the bridge never wrote its pid file")
        out = run_cli(["telegram", "killall"], self.home)
        self.assertIn("room-real", out.stdout)
        self.assertTrue(wait_until(lambda: proc.poll() is not None, timeout=10))
        self.assertFalse(os.path.exists(self.pid_file("room-real")))


if __name__ == "__main__":
    unittest.main()

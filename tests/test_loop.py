"""Regression checks for the Codex and Claude Code hook contracts. No accounts or network."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]


class LoopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name) / "sample project"
        self.cwd.mkdir()
        self.session = str(uuid.uuid4())
        self.env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
        self.env.update(HOME=tmp.name, USERPROFILE=tmp.name, TEMP=tmp.name, TMP=tmp.name,
                        TMPDIR=tmp.name)
        self.clients = {
            "codex": {"CODEX_THREAD_ID": self.session},
            "claude": {"CLAUDE_CODE_SESSION_ID": self.session},
        }

    def run_script(self, script, *args, host=None, event=None, fail=False):
        env = self.env.copy()
        for key, fields in self.clients.items():
            if host in (key, "both"):
                env.update(fields)
        cmd = [sys.executable, "-I", "-S", "-B", ROOT / "scripts" / script, *args]
        result = subprocess.run(
            cmd, cwd=self.cwd, env=env, capture_output=True, timeout=10,
            input=json.dumps(event).encode() if event else b"",
        )
        if fail:
            self.assertNotEqual(result.returncode, 0)
            return
        self.assertEqual(result.returncode, 0, script)
        return json.loads(result.stdout)

    def control(self, *args, host="claude", fail=False):
        return self.run_script("stop_gate.py", *args, host=host, fail=fail)

    def journal(self, task, *args):
        return self.run_script("rounds.py", task, *args)

    def start(self, task="demo", host="claude", limit=20):
        self.journal(task, "init", "--checks", "unit", "build", "--limit", str(limit))
        self.assertEqual(self.control("arm", task, host=host)["state"], "active")

    def event(self, kind="Stop", host="claude", **extra):
        data = dict(hook_event_name=kind, cwd=str(self.cwd), session_id=self.session,
                    stop_hook_active=False)
        data.update(extra)
        action = "claude-hook" if host == "claude" else "hook"
        return self.run_script("stop_gate.py", action, event=data, host=host)

    def test_lock_contention_and_recovery(self):
        self.start()
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        state = next((self.cwd / ".ralph-loop").glob("*.state")).resolve()
        with gate["lock"](state):
            # A concurrent Stop must not mutate the gate or hold up the client.
            self.assertEqual(self.event(), {})
            self.control("cancel", fail=True)
            self.assertEqual(self.control("status")["stops"], 0)
        self.assertTrue(self.event())
        self.assertEqual(self.control("cancel")["state"], "cancelled")

    def test_check_count_limit(self):
        checks = [f"case{i}" for i in range(80)]
        self.run_script("rounds.py", "demo", "init", "--checks", *checks, "extra", fail=True)
        self.journal("demo", "init", "--checks", *checks)
        self.assertEqual(self.control("arm", "demo")["state"], "active")

    def test_codex_verified_with_session_fallback(self):
        self.clients["codex"] = {"CODEX_SESSION_ID": self.session}
        self.start(host="codex")
        self.assertEqual(self.event(host="codex", turn_id="one")["decision"], "block")
        self.journal("demo", "record", "--passed", "unit", "build")
        self.assertEqual(self.event(host="codex", turn_id="one", stop_hook_active=True), {})
        self.assertEqual(self.control("status", host="codex")["state"], "verified")

    def test_inactive(self):
        self.assertEqual(self.event(), {})
        self.assertFalse((self.cwd / ".ralph-loop").exists())
        self.control("status", host=None, fail=True)

    def test_isolation(self):
        self.start("first", "codex")
        self.assertEqual(self.control("status")["state"], "inactive")
        self.start("second")
        self.control("status", host="both", fail=True)
        for host, task in [("codex", "first"), ("claude", "second")]:
            self.assertEqual(self.control("status", "--host", host, host="both")["task"], task)
        self.assertEqual(self.event(session_id=str(uuid.uuid4())), {})
        self.assertEqual(self.event(cwd=str(self.cwd.parent)), {})
        self.assertEqual(self.event(agent_id="child"), {})
        self.assertEqual(self.event("SubagentStop"), {})
        self.assertEqual(self.control("status")["stops"], 0)

    def test_codex_turn(self):
        self.start("first", "codex")
        self.assertEqual(self.event(host="codex", turn_id="turn1")["decision"], "block")
        self.assertEqual(self.event(host="codex", turn_id="turn2"), {})
        self.assertEqual(self.control("status", host="codex")["state"], "new-turn")
        self.start("second", "codex")
        self.assertEqual(self.event(host="codex"), {})
        self.assertEqual(self.control("status", host="codex")["state"], "no-turn")

    def test_claude_retry_then_success(self):
        self.start()
        self.journal("demo", "record", "--passed", "unit")
        response = self.event(prompt_id="p")["hookSpecificOutput"]
        self.assertEqual(response["hookEventName"], "Stop")
        self.assertIn("RALPH_RETRY demo 1/20", response["additionalContext"])
        self.assertIn("build", response["additionalContext"])
        self.journal("demo", "record", "--passed", "unit", "build")
        self.assertEqual(self.event(prompt_id="p", stop_hook_active=True), {})
        self.assertEqual(self.control("status")["state"], "verified")

    def test_stalled(self):
        self.start()
        self.assertTrue(self.event())
        self.assertTrue(self.event(stop_hook_active=True))
        self.assertEqual(self.event(stop_hook_active=True), {})
        self.assertEqual(self.control("status")["state"], "stalled")

    def test_budget(self):
        self.start(limit=2)
        self.assertTrue(self.event())
        self.assertEqual(self.event(stop_hook_active=True), {})
        self.assertEqual(self.control("status")["state"], "exhausted")

    def test_new_prompt(self):
        self.start()
        self.assertTrue(self.event(prompt_id="one"))
        self.assertEqual(self.event(prompt_id="two"), {})
        self.assertEqual(self.control("status")["state"], "new-turn")

    def test_release(self):
        cases = [("Interrupt", "user", "cancelled"), ("SessionStart", "resume", "reset"),
                 ("SessionStart", "clear", "reset"), ("SessionEnd", "", "reset"),
                 ("StopFailure", "", "failed")]
        for i, (event, source, expected) in enumerate(cases):
            with self.subTest(event=event, source=source):
                self.start(f"case{i}")
                self.assertEqual(self.event(event, source=source), {})
                self.assertEqual(self.control("status")["state"], expected)

    def test_cancel_and_block(self):
        self.start()
        self.assertEqual(self.control("cancel")["state"], "cancelled")
        self.assertEqual(self.event(), {})
        self.start("external")
        self.journal("external", "block", "--reason", "approval")
        self.assertEqual(self.event(), {})
        self.assertEqual(self.control("status")["state"], "blocked")

    def test_corrupt_journal(self):
        self.start()
        (self.cwd / ".ralph-loop/demo.json").write_text("{", encoding="utf8")
        self.assertEqual(self.event(), {})
        self.assertEqual(self.control("status")["state"], "invalid")


if __name__ == "__main__":
    unittest.main()

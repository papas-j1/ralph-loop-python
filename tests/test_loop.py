"""Regression checks for the Codex and Claude Code hook contracts. No accounts or network."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch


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
        state = gate["paths"](str(self.cwd), self.session, "claude")
        with gate["lock"](state):
            # A concurrent Stop must not mutate the gate or hold up the client.
            self.assertEqual(self.event(), {})
            self.assertEqual(self.control("status")["stops"], 0)
        self.assertTrue(self.event())
        self.assertEqual(self.control("cancel")["state"], "cancelled")

    def test_interrupt_before_first_stop_with_busy_lock(self):
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        for host in ("codex", "claude"):
            with self.subTest(host=host):
                self.start("interrupted-" + host, host)
                state = gate["paths"](str(self.cwd), self.session, host)
                with gate["lock"](state):
                    self.assertEqual(self.event("Interrupt", host=host), {})
                # No intervening status query should be needed to release a new turn.
                self.assertEqual(self.event(host=host, turn_id="new", prompt_id="new"), {})
                self.assertEqual(self.control("status", host=host)["state"], "cancelled")
                self.start("fresh-" + host, host)
                self.assertTrue(self.event(host=host, turn_id="fresh", prompt_id="fresh"))

    def test_cancel_with_busy_lock(self):
        self.start()
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        state = gate["paths"](str(self.cwd), self.session, "claude")
        with gate["lock"](state):
            self.control("cancel")
        self.assertEqual(self.control("status")["state"], "cancelled")
        self.assertEqual(self.event(prompt_id="new"), {})

    def test_legacy_history_follows_task_across_hosts(self):
        # v1.1.0 kept Stop counts only in the per-session gate, not the journal.
        self.journal("demo", "init", "--checks", "unit", "build")
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        state = gate["paths"](str(self.cwd), self.session, "codex")
        legacy = dict(root=str(self.cwd.resolve()), task="demo", turn="old",
                      state="cancelled", checks=["unit", "build"], limit=20,
                      stops=1, expires=1, recent=[["build", "unit"]])
        state.write_text(json.dumps(legacy), encoding="utf8")
        self.assertEqual(self.control("arm", "demo")["stops"], 1)
        self.assertIn("2/20", json.dumps(self.event(prompt_id="new")))
        self.control("cancel")
        self.assertEqual(self.control("arm", "demo", host="codex")["stops"], 2)
        self.assertEqual(self.event(host="codex", turn_id="new"), {})
        self.assertEqual(self.control("status", host="codex")["state"], "stalled")

    def test_legacy_terminal_gate_cannot_be_restarted_elsewhere(self):
        self.journal("demo", "init", "--checks", "unit", "--limit", "2")
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        state = gate["paths"](str(self.cwd), self.session, "claude")
        state.write_text(json.dumps(dict(root=str(self.cwd.resolve()), task="demo",
                                        state="exhausted", turn=None, checks=["unit"],
                                        limit=2, stops=2, expires=1, recent=[["unit"]])),
                         encoding="utf8")
        self.control("arm", "demo", host="codex", fail=True)

    def test_cancel_visible_to_external_reader_during_busy_stop(self):
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        for host in ("codex", "claude"):
            with self.subTest(host=host):
                self.start("race-" + host, host=host)
                state = gate["paths"](str(self.cwd), self.session, host)
                with gate["lock"](state):
                    if host == "codex":
                        self.assertEqual(self.control("cancel", host=host)["state"], "cancelled")
                    else:
                        self.assertEqual(self.event("Interrupt", host=host), {})
                    # Check the persisted state without calling status first.
                    self.assertEqual(json.loads(state.read_bytes())["state"], "cancelled")

    def test_legacy_history_kept_before_replacing_session_gate(self):
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        state = gate["paths"](str(self.cwd), self.session, "claude")
        for stops in (0, 1):
            with self.subTest(stops=stops):
                task = f"legacy{stops}"
                self.journal(task, "init", "--checks", "unit")
                state.write_text(json.dumps(dict(root=str(self.cwd.resolve()), task=task,
                                            state="cancelled", turn=None, checks=["unit"],
                                            limit=20, stops=stops, expires=1,
                                            recent=[["unit"]] * stops)), encoding="utf8")
                self.start(f"fresh{stops}")
                self.control("cancel")
                self.assertEqual(self.control("arm", task)["stops"], stops)
                self.control("cancel")

    def test_conflicting_legacy_counts_block_only_the_old_task(self):
        self.journal("old", "init", "--checks", "unit")
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        for count, host in enumerate(("codex", "claude"), 1):
            path = gate["paths"](str(self.cwd), self.session, host)
            legacy = dict(root=str(self.cwd.resolve()), task="old", turn="first",
                          state="cancelled", checks=["unit"], limit=20,
                          stops=count, expires=1, recent=[["unit"]] * count)
            path.write_text(json.dumps(legacy), encoding="utf8")
        self.control("arm", "old", fail=True)
        self.start("unrelated")
        self.assertTrue(self.event(prompt_id="new"))
        self.control("cancel")
        # Overwriting one of the session gates must not revive the old task.
        self.control("arm", "old", host="codex", fail=True)

    def test_inflight_stop_cannot_undo_cancel_or_rearm(self):
        self.start(host="codex")
        gate = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))
        state = gate["paths"](str(self.cwd), self.session, "codex")
        before = json.loads(state.read_bytes())
        original = gate["journal"]

        def cancel_during_read(*args):
            result = original(*args)
            self.control("cancel", host="codex")
            return result

        event = dict(hook_event_name="Stop", cwd=str(self.cwd), session_id=self.session,
                     turn_id="one", stop_hook_active=False)
        with patch.dict(gate["hook"].__globals__, journal=cancel_during_read):
            self.assertEqual(gate["hook"](event), {})
        self.assertEqual(json.loads(state.read_bytes())["state"], "cancelled")
        current = self.control("arm", "demo", host="codex")
        self.assertEqual(current["stops"], 0)
        self.assertNotEqual(current["activation"], before["activation"])
        gate["cancel"](state, before)
        self.assertEqual(json.loads(state.read_bytes()), current)

    def test_check_count_limit(self):
        checks = [f"case{i}" for i in range(80)]
        self.run_script("rounds.py", "demo", "init", "--checks", *checks, "extra", fail=True)
        self.journal("demo", "init", "--checks", *checks)
        self.assertEqual(self.control("arm", "demo")["state"], "active")

    def test_maximum_journal_through_last_allowed_round(self):
        # Exercise the real on-disk serializer without starting 200 subprocesses.
        record = runpy.run_path(str(ROOT / "scripts" / "rounds.py"))["main"]
        hook = runpy.run_path(str(ROOT / "scripts" / "stop_gate.py"))["hook"]
        checks = [f"c{i:02d}" + "x" * 60 for i in range(80)]
        for host in ("codex", "claude"):
            with self.subTest(host=host):
                self.journal(host, "init", "--checks", *checks, "--limit", "50")
                self.control("arm", host, host=host)
                event = dict(hook_event_name="Stop", cwd=str(self.cwd), session_id=self.session,
                             turn_id="one", prompt_id="one")
                env = self.env | self.clients[host]
                with contextlib.chdir(self.cwd), patch.dict(os.environ, env, clear=True):
                    for n in range(1, 51):
                        passed = checks if n == 50 else [checks[n % 2]]
                        argv = ["rounds.py", host, "record", "--passed", *passed]
                        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                            record()
                        response = hook(dict(event, stop_hook_active=n > 1), host)
                        if n < 50:
                            self.assertIn("RALPH_RETRY", json.dumps(response), f"round {n}")
                        else:
                            self.assertEqual(response, {})
                self.assertEqual(self.control("status", host=host)["state"], "verified")

    def test_oversized_journal_releases_gate(self):
        self.start()
        journal = self.cwd / ".ralph-loop/demo.json"
        # Keep the JSON valid so the size limit alone must reject it.
        journal.write_bytes(journal.read_bytes().ljust(512 * 1024 + 1, b" "))
        self.assertEqual(self.event(), {})
        self.assertEqual(self.control("status")["state"], "invalid")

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

    def test_stop_budget_survives_task_and_session_switch(self):
        for host, state, limit in (("claude", "stalled", 20), ("codex", "exhausted", 2)):
            with self.subTest(host=host, state=state):
                # Only Stop events are counted here. No record was submitted by the agent.
                self.start(state, host=host, limit=limit)
                self.assertTrue(self.event(host=host, turn_id="one"))
                if state == "stalled":
                    self.assertTrue(self.event(host=host, turn_id="one", stop_hook_active=True))
                self.assertEqual(self.event(host=host, turn_id="one", stop_hook_active=True), {})
                self.assertEqual(self.control("status", host=host)["state"], state)
                self.start("other-" + state, host=host)
                self.control("cancel", host=host)
                with self.subTest(session="new"):
                    key = "CODEX_THREAD_ID" if host == "codex" else "CLAUDE_CODE_SESSION_ID"
                    with patch.dict(self.clients[host], {key: str(uuid.uuid4())}):
                        self.control("arm", state, host=host, fail=True)
                        self.assertEqual(self.control("status", host=host)["state"], "inactive")
                with self.subTest(session="same"):
                    self.control("arm", state, host=host, fail=True)

    def test_stop_history_across_hosts(self):
        self.start()
        self.assertTrue(self.event())
        self.control("cancel")
        self.assertEqual(self.control("arm", "demo", host="codex")["stops"], 1)
        self.assertIn("2/20", self.event(host="codex", turn_id="new")["reason"])
        self.assertEqual(self.event(host="codex", turn_id="new", stop_hook_active=True), {})
        self.assertEqual(self.control("status", host="codex")["state"], "stalled")
        self.control("arm", "demo", fail=True)

    def test_corrupt_stop_history_does_not_restart_budget(self):
        self.start()
        self.assertTrue(self.event())
        budget = self.cwd / ".ralph-loop/task-demo.budget"
        data = json.loads(budget.read_bytes())
        data["recent"] = []
        budget.write_text(json.dumps(data), encoding="utf8")
        self.assertEqual(self.event(stop_hook_active=True), {})
        self.assertEqual(self.control("status")["state"], "invalid")
        self.control("arm", "demo", fail=True)

    def test_claude_resume_keeps_budget_and_binds_new_prompt(self):
        for i, prompt in enumerate((None, "second")):
            with self.subTest(prompt=prompt):
                task = f"resume{i}"
                self.start(task)
                self.assertTrue(self.event(prompt_id="first"))
                self.journal(task, "block", "--reason", "approval")
                self.control("cancel")
                self.journal(task, "resume")
                self.assertEqual(self.control("arm", task)["stops"], 1)
                self.assertTrue(self.event(prompt_id=prompt))
                self.assertEqual(self.control("status")["stops"], 2)
                self.assertEqual(self.event(prompt_id="changed"), {})
                self.assertEqual(self.control("status")["state"], "new-turn")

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

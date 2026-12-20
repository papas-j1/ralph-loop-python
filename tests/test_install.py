"""Exercise the installer with temporary profiles. No client or credentials required."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-I", "-S", "-B"]


class InstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / "local project"
        self.project.mkdir()
        self.source = ROOT
        self.env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home),
                        TEMP=str(self.home), TMP=str(self.home))
        self.codex = self.home / ".codex/hooks.json"
        self.claude = self.home / ".claude/settings.json"
        self.skill = self.home / ".codex/skills/ralph-loop"

    def install(self, *args, fail=False):
        result = subprocess.run([*PY, self.source / "install.py", *args], cwd=self.home,
                                env=self.env, timeout=15, capture_output=True)
        self.assertEqual(result.returncode, int(fail), result.stderr)
        return result.stdout

    def test_dry_run(self):
        before = list(self.home.rglob("*"))
        self.install("--dry-run")
        self.assertEqual(before, list(self.home.rglob("*")))

    def test_merge_and_uninstall(self):
        self.claude.parent.mkdir()
        original = {"settings": 10, "hooks": {"Stop": [{"hooks": [{"type": "command",
                    "command": "existing-command"}]}], "SessionEnd": []}}
        self.claude.write_text(json.dumps(original), encoding="utf8")
        self.install()
        data = json.loads(self.claude.read_bytes())
        self.assertEqual(len(data["hooks"]["Stop"]), 2)
        self.assertEqual(data["hooks"]["Stop"][0], original["hooks"]["Stop"][0])
        self.assertEqual(len(json.loads(self.codex.read_bytes())["hooks"]), 3)
        self.assertEqual(len(data["hooks"]), 5)
        self.assertEqual((self.skill / "scripts/rounds.py").read_bytes(),
                         (ROOT / "scripts/rounds.py").read_bytes())
        backups = list((self.home / ".ralph-loop-verified/backups").rglob("*settings.json"))
        self.assertEqual([p.read_bytes() for p in backups], [json.dumps(original).encode()])
        self.assertIn(b"No changes", self.install())
        data["other"] = True
        self.claude.write_text(json.dumps(data), encoding="utf8")
        self.install("uninstall")
        self.assertEqual(json.loads(self.claude.read_bytes()), dict(original, other=True))
        self.assertFalse(self.codex.exists())
        self.assertFalse(self.skill.exists())
        self.assertIn(b"No changes", self.install("uninstall"))

    def test_installed_hooks(self):
        self.install("--project", self.project)
        self.assertFalse(self.codex.exists())
        self.assertFalse(self.claude.exists())
        session = str(uuid.uuid4())
        for host, directory, config, var in (
            ("codex", ".agents/skills/ralph-loop", ".codex/hooks.json", "CODEX_THREAD_ID"),
            ("claude", ".claude/skills/ralph-loop-verified", ".claude/settings.json",
             "CLAUDE_CODE_SESSION_ID"),
        ):
            skill = self.project / directory
            self.assertIn("name: " + skill.name, (skill / "SKILL.md").read_text(encoding="utf8"))
            self.assertFalse((skill / ".claude-plugin").exists())
            env = dict(self.env, **{var: session})
            for args in (["rounds.py", host, "init", "--checks", "sample"],
                         ["stop_gate.py", "arm", host]):
                subprocess.run([*PY, skill / "scripts" / args[0], *args[1:]],
                               cwd=self.project, env=env, check=True, timeout=10, capture_output=True)
            action = json.loads((self.project / config).read_bytes())["hooks"]["Stop"][0]["hooks"][0]
            command = action["command"]
            if host == "claude":
                command = [command, *action["args"]]
            elif os.name != "nt":
                command = shlex.split(command)
            event = dict(hook_event_name="Stop", session_id=session, cwd=str(self.project),
                         stop_hook_active=False)
            if host == "codex":
                event["turn_id"] = "first"
            result = subprocess.run(command, input=json.dumps(event).encode(), cwd=self.project,
                                    env=env, check=True, timeout=10, capture_output=True)
            self.assertIn(f"RALPH_RETRY {host}".encode(), result.stdout)

    @unittest.skipUnless(os.name == "nt" and re.fullmatch(
        r"[A-Za-z]:/[A-Za-z0-9._/-]+", Path(sys.executable).as_posix()), "Windows simple path")
    def test_codex_windows_shell_and_legacy_update(self):
        self.install("--target", "codex", "--project", self.project)
        cfg = self.project / ".codex/hooks.json"
        current = json.loads(cfg.read_bytes())
        exe = Path(sys.executable).as_posix()
        legacy = json.loads(cfg.read_bytes())
        for groups in legacy["hooks"].values():
            action = groups[0]["hooks"][0]
            self.assertTrue(action["command"].startswith(exe + " -I "))
            action["command"] = action["command"].replace(exe, f'"{exe}"', 1)
        cfg.write_text(json.dumps(legacy), encoding="utf8")
        self.install("--target", "codex", "--project", self.project)
        self.assertEqual(json.loads(cfg.read_bytes()), current)
        self.assertIn(b"No changes", self.install("--target", "codex", "--project", self.project))
        command = current["hooks"]["Stop"][0]["hooks"][0]["command"]
        shells = [[shutil.which("pwsh") or shutil.which("powershell"),
                   "-NoProfile", "-NonInteractive", "-Command", command],
                  f'cmd.exe /D /C "{command}"']
        # PowerShell uses PATHEXT to recognize the native Python executable.
        shell_env = dict(self.env)
        shell_env.update({k: os.environ[k] for k in ("COMSPEC", "PATH", "PATHEXT")
                          if k in os.environ})
        for args in shells:
            cp = subprocess.run(args, cwd=self.project, env=shell_env, input=b"{}",
                                timeout=12, capture_output=True)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertEqual(json.loads(cp.stdout), {})
        legacy["hooks"]["Stop"].extend(current["hooks"]["Stop"])
        cfg.write_text(json.dumps(legacy), encoding="utf8")
        self.install("--target", "codex", "--project", self.project, fail=True)
        self.assertEqual(json.loads(cfg.read_bytes()), legacy)

    @unittest.skipUnless(os.name == "nt", "Windows shell launch")
    def test_windows_quoted_python_and_legacy_update(self):
        # Use a real isolated interpreter at each path. Verify stdin reaches the
        # hook, since an empty hook response alone could mask a launch error.
        env = dict(self.env)
        env.update({k: os.environ[k] for k in ("COMSPEC", "PATH", "PATHEXT") if k in os.environ})
        for folder in ("Python env", "파이썬", "한글 (test)"):
            with self.subTest(folder=folder):
                venv = self.home / folder
                subprocess.run([sys.executable, "-I", "-B", "-m", "venv", "--without-pip", venv],
                               cwd=self.home, env=env, capture_output=True, timeout=30, check=True)
                exe = venv / "Scripts/python.exe"
                project = venv / "한글 project"
                project.mkdir()
                py = [exe, "-I", "-S", "-B"]
                cmd = [*py, ROOT / "install.py", "--target", "codex", "--project", project]
                subprocess.run(cmd, cwd=project, env=env, capture_output=True, timeout=15, check=True)
                cfg = project / ".codex/hooks.json"
                current = cfg.read_bytes()
                old = json.loads(current)
                scripts = project / ".agents/skills/ralph-loop/scripts"
                gate = (scripts / "stop_gate.py").as_posix()
                for groups in old["hooks"].values():
                    groups[0]["hooks"][0]["command"] = f'"{exe.as_posix()}" -I -S -B "{gate}" hook'
                cfg.write_text(json.dumps(old), encoding="utf8")
                self.assertNotEqual(json.loads(current), old)
                subprocess.run(cmd, cwd=project, env=env, capture_output=True, timeout=15, check=True)
                self.assertEqual(json.loads(cfg.read_bytes()), json.loads(current))
                unchanged = subprocess.run(cmd, cwd=project, env=env, capture_output=True,
                                           timeout=15, check=True)
                self.assertIn(b"No changes", unchanged.stdout)
                command = json.loads(current)["hooks"]["Stop"][0]["hooks"][0]["command"]
                shells = [[shutil.which(name), "-NoProfile", "-NonInteractive", "-Command", command]
                          for name in ("powershell", "pwsh") if shutil.which(name)]
                self.assertTrue(shells)
                shells.extend([f'cmd.exe /D /C "{command}"', command])
                for i, launch in enumerate(shells):
                    session = str(uuid.uuid4())
                    task = f"sample{i}"
                    local = dict(env, CODEX_THREAD_ID=session)
                    for args in ([scripts / "rounds.py", task, "init", "--checks", "unit"],
                                 [scripts / "stop_gate.py", "arm", task]):
                        subprocess.run([*py, *args], cwd=project, env=local, timeout=10,
                                       check=True, capture_output=True)
                    event = dict(hook_event_name="Stop", session_id=session, cwd=str(project),
                                 turn_id="one", stop_hook_active=False)
                    result = subprocess.run(launch, cwd=project, env=local, timeout=12,
                                            input=json.dumps(event).encode(), capture_output=True)
                    self.assertEqual(result.returncode, 0)
                    self.assertIn(f"RALPH_RETRY {task} ", json.loads(result.stdout)["reason"])
                subprocess.run([*cmd, "uninstall"], cwd=project, env=env, capture_output=True,
                               timeout=15, check=True)
                self.assertFalse(cfg.exists())

        for char in ("$", "`", "&", "^", "%", "!"):
            with self.subTest(unsupported=char):
                project = self.home / ("unsupported" + char)
                project.mkdir()
                self.install("--target", "codex", "--project", project, fail=True)
                self.assertFalse(list(project.iterdir()))

    @unittest.skipUnless(os.name == "nt", "Windows legacy paths")
    def test_windows_previous_paths_remain_removable(self):
        self.install("--target", "codex", "--project", self.project)
        project = self.home / "R&D"
        self.project.rename(project)
        cfg = project / ".codex/hooks.json"
        config = json.loads(cfg.read_bytes())
        gate = project / ".agents/skills/ralph-loop/scripts/stop_gate.py"
        exe = Path(sys.executable).as_posix()
        if not re.fullmatch(r"[A-Za-z]:/[A-Za-z0-9._/-]+", exe):
            exe = f'"{exe}"'
        for groups in config["hooks"].values():
            groups[0]["hooks"][0]["command"] = f'{exe} -I -S -B "{gate.as_posix()}" hook'
        original = json.dumps(config).encode()
        config["hooks"]["Stop"][0]["hooks"][0]["command"] += " changed"
        modified = json.dumps(config).encode()
        cfg.write_bytes(modified)
        args = ["uninstall", "--target", "codex", "--project", project]
        self.install(*args, fail=True)
        self.assertEqual(cfg.read_bytes(), modified)
        cfg.write_bytes(original)
        self.install(*args)
        self.assertFalse(cfg.exists())
        self.assertFalse(gate.exists())

    def test_invalid_config_stops_both(self):
        self.claude.parent.mkdir()
        for raw in (b"broken", b'{"hooks":null}', b'{"hooks":{},"hooks":{}}'):
            self.claude.write_bytes(raw)
            self.install(fail=True)
            self.assertFalse(self.codex.exists())
            self.assertEqual(self.claude.read_bytes(), raw)

    def test_managed_update(self):
        self.install("--target", "codex")
        hooks = self.codex.read_bytes()
        self.source = self.home / "release"
        for name in ("install.py", "SKILL.md", "NOTICE", "LICENSE", "scripts/rounds.py",
                     "scripts/stop_gate.py", "agents/openai.yaml"):
            dest = self.source / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        with (self.source / "SKILL.md").open("ab") as stream:
            stream.write(b"\nUpdated release\n")
        self.install("--target", "codex")
        self.assertEqual(self.codex.read_bytes(), hooks)
        self.assertEqual((self.source / "SKILL.md").read_bytes(), (self.skill / "SKILL.md").read_bytes())
        self.assertIn(b"No changes", self.install("--target", "codex"))

    def test_modified_file_preserved(self):
        self.install("--target", "codex")
        self.assertFalse(self.claude.exists())
        path = self.skill / "SKILL.md"
        path.write_bytes(b"user edits")
        self.install(fail=True)
        self.install("uninstall", fail=True)
        self.assertEqual(path.read_bytes(), b"user edits")

    def test_uninstall_preserves_unrelated_directory(self):
        self.install("--target", "claude")
        folder = self.home / ".claude/skills/ralph-loop-verified/agents"
        folder.mkdir()
        self.install("uninstall", "--target", "claude")
        self.assertTrue(folder.is_dir())

    def test_unmanaged_install_preserved(self):
        self.skill.mkdir(parents=True)
        (self.skill / "SKILL.md").write_bytes(b"legacy")
        self.install(fail=True)
        self.assertFalse(self.codex.exists())
        self.assertEqual((self.skill / "SKILL.md").read_bytes(), b"legacy")

    def test_changed_hook_preserved(self):
        self.install("--target", "claude")
        self.assertFalse(self.codex.exists())
        data = json.loads(self.claude.read_bytes())
        data["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 10
        self.claude.write_text(json.dumps(data), encoding="utf8")
        self.install("uninstall", "--target", "claude", fail=True)
        self.assertEqual(json.loads(self.claude.read_bytes()), data)


if __name__ == "__main__":
    unittest.main()

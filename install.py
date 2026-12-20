"""Install Ralph Loop Verified skills and merge hooks without granting trust."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile


SOURCE = Path(__file__).resolve().parent
STAMP = ".ralph-install.json"
PAYLOAD = ("SKILL.md", "scripts/stop_gate.py", "scripts/rounds.py", "LICENSE", "NOTICE")
EVENTS = {"Stop": 3, "Interrupt": 1, "SessionStart": 2, "StopFailure": 5, "SessionEnd": 5}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    # Do not follow links, including links in parent directories of a project.
    require(not path.is_symlink() and path.resolve() == path, f"Linked path: {path}")
    return path.read_bytes() if path.exists() else None


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def decode(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON keys. Resolve them first.")
        return result

    result = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(result, dict), "Expected a JSON object.")
    return result


def hook_groups(client, executable, script, *, windows_format="current"):
    args = ["-I", "-S", "-B", str(script)]
    if client == "claude":
        command = {"command": executable, "args": [*args, "claude-hook"]}
    else:
        if os.name == "nt":
            # Historical formats are for matching managed hooks only. Never
            # apply the relaxed path rules to a new command.
            forbidden = '"%!\n\r'
            if windows_format == "current":
                forbidden += '$`^&|<>\u201c\u201d\u201e'
            for part in (executable, str(script)):
                require(not set(part) & set(forbidden), "Unsupported Windows path.")
            exe = Path(executable).as_posix()
            simple = r"[A-Za-z]:/[A-Za-z0-9._/-]+"
            if windows_format != "current" or re.fullmatch(simple, exe):
                # Keep existing commands stable and recognize the old quoted form.
                if windows_format == "quoted" or not re.fullmatch(simple, exe):
                    exe = f'"{exe}"'
                value = f'{exe} -I -S -B "{script.as_posix()}" hook'
            else:
                # PowerShell treats a leading quoted path as a string. CALL accepts
                # a quoted executable, preserves stdin and needs native separators.
                cmd = Path(os.environ.get("SystemRoot", "")) / "System32/cmd.exe"
                require(re.fullmatch(simple, cmd.as_posix()) and cmd.is_file(),
                        "Expected a simple absolute path to the Windows command processor.")
                # PowerShell drops quotes around whitespace-free native arguments.
                require("(" not in exe or " " in exe, "Unsupported Windows executable path.")
                value = f'{cmd} /d /c call "{Path(executable)}" -I -S -B "{script}" hook'
        else:
            value = shlex.join([executable, *args, "hook"])
        command = {"command": value}
    groups = {}
    for event, timeout in EVENTS.items():
        if client == "codex" and event in ("StopFailure", "SessionEnd"):
            continue
        action = dict(command, type="command", timeout=5 if client == "claude" else timeout)
        groups[event] = {"hooks": [action]}
        if event == "SessionStart":
            groups[event]["matcher"] = "^(resume|clear)$"
    return groups


def locations(client, project):
    if client == "claude":
        root = project / ".claude" if project else Path(
            os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        skill = root / "skills/ralph-loop-verified"
        config = root / "settings.json"
    else:
        root = project / ".codex" if project else Path(
            os.getenv("CODEX_HOME") or Path.home() / ".codex")
        skill = (project / ".agents" if project else root) / "skills/ralph-loop"
        config = root / "hooks.json"
    require(root.is_absolute(), "Configuration root must be absolute.")
    return skill, config


def merge_config(client, config, raw, skill, previous, remove):
    data = decode(raw) if raw is not None else {}
    hooks = data.setdefault("hooks", {})
    require(isinstance(hooks, dict), f"Unexpected hooks in {config}")
    gate = skill / "scripts/stop_gate.py"
    old = legacy = {}
    if previous:
        if client == "codex" and os.name == "nt":
            legacy = hook_groups(client, previous["python"], gate, windows_format="quoted")
            try:
                old = hook_groups(client, previous["python"], gate)
            except ValueError:
                # A v1.1.0 path can be removed or migrated even if it is no
                # longer supported for new installations.
                old = hook_groups(client, previous["python"], gate, windows_format="1.1.0")
        else:
            old = legacy = hook_groups(client, previous["python"], gate)
    groups = old if remove else hook_groups(client, sys.executable, gate)
    for event, group in groups.items():
        entries = hooks.setdefault(event, [])
        require(isinstance(entries, list), f"Unexpected {event} in {config}")
        if event in old:
            matches = [i for i, entry in enumerate(entries)
                       if entry == old[event] or entry == legacy[event]]
            require(len(matches) == 1,
                    f"Missing, duplicate or modified {event} hook in {config}")
            pos = matches[0]
            entries.pop(pos)
        else:
            pos = len(entries)
        for entry in entries:
            require(isinstance(entry, dict), f"Invalid {event} group in {config}")
            for item in entry.get("hooks", []):
                require(isinstance(item, dict), f"Invalid {event} hook in {config}")
                command = str(item.get("command", "")) + str(item.get("args", ""))
                require("stop_gate.py" not in command.lower(),
                        f"Existing stop_gate.py hook in {config}. Review it manually.")
        if not remove:
            entries.insert(pos, group)
        elif not entries and event not in previous["empty_events"]:
            hooks.pop(event)
    if not hooks and remove and not previous["had_hooks"]:
        data.pop("hooks")
    if not data and remove and not previous["had_config"]:
        return None
    return raw if raw is not None and data == decode(raw) else encode(data)


def plan(client, project, remove):
    skill, config = locations(client, project)
    marker = skill / STAMP
    marker_data = read(marker)
    if marker_data is None:
        require(not skill.exists(), f"Unmanaged skill exists: {skill}. No changes made.")
        if remove:
            return {}
    previous = decode(marker_data) if marker_data else None
    if marker_data is not None:
        require(previous and previous.get("client") == client, f"Invalid manifest: {marker}")
    raw = read(config)
    if previous:
        state = previous.copy()
    else:
        settings = decode(raw) if raw is not None else {}
        hooks = settings.get("hooks", {})
        require(isinstance(hooks, dict), f"Unexpected hooks in {config}")
        state = {"client": client, "had_config": raw is not None, "had_hooks": "hooks" in settings,
                 "empty_events": [e for e in EVENTS if hooks.get(e) == []]}
    files = PAYLOAD + (("agents/openai.yaml",) if client == "codex" else ())
    changes = {}
    hashes = {}
    for name in files:
        path = skill / name
        current = read(path)
        if previous:
            require(current is not None and previous["files"][name] == hashlib.sha256(current).hexdigest(),
                    f"Missing or locally modified file: {path}. No changes made.")
        new = None
        if not remove:
            new = (SOURCE / name).read_bytes()
            if name == "SKILL.md" and client == "claude":
                new = new.replace(b"name: ralph-loop\n", b"name: ralph-loop-verified\n", 1)
                new = new.replace(b"name: ralph-loop\r\n", b"name: ralph-loop-verified\r\n", 1)
            hashes[name] = hashlib.sha256(new).hexdigest()
        changes[path] = (current, new)
    state.update(files=hashes, python=sys.executable)
    changes[marker] = (marker_data, None if remove else encode(state))
    changes[config] = (raw, merge_config(client, config, raw, skill, previous, remove))
    return {path: pair for path, pair in changes.items() if pair[0] != pair[1]}


def write(path, content):
    if content is None:
        path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def create_parents(path, created):
    missing = []
    for parent in path.parents:
        if parent.exists():
            break
        missing.append(parent)
    for parent in reversed(missing):
        parent.mkdir()  # Do not claim directories created by a concurrent install.
        created.append(parent)


def apply(changes):
    # Never copy a user's settings into a working repository or log their contents.
    backup = None
    done = []
    created = []
    try:
        for index, (path, (before, after)) in enumerate(changes.items()):
            require(read(path) == before, f"Concurrent edit: {path}")
            if before is not None:
                if backup is None:
                    root = Path.home() / ".ralph-loop-verified/backups"
                    root.mkdir(mode=0o700, parents=True, exist_ok=True)
                    backup = Path(tempfile.mkdtemp(dir=root))
                    print("Private backup:", backup)
                write(backup / f"{index:02}-{path.name}", before)
            if after is not None:
                create_parents(path, created)
            write(path, after)
            done.append(path)
    except Exception:
        for path in reversed(done):
            before, after = changes[path]
            if read(path) == after:
                write(path, before)
        for folder in reversed(created):
            try:
                folder.rmdir()  # Leave concurrent files and pre-existing parents alone.
            except OSError:
                pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "uninstall"), nargs="?", default="install")
    parser.add_argument("--target", choices=("codex", "claude", "both"), default="both")
    parser.add_argument("--project", type=Path, help="Scope changes to this existing project.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if sys.version_info < (3, 12):
        parser.exit(1, "Ralph Loop Verified requires Python 3.12 or newer.\n")
    clients = ("codex", "claude") if args.target == "both" else (args.target,)
    try:
        project = args.project.expanduser().resolve(strict=True) if args.project else None
        require(not project or project.is_dir(), "Choose an existing project directory.")
        remove = args.action == "uninstall"
        changes = {}
        managed = []
        for client in clients:
            edits = plan(client, project, remove)
            if edits:
                managed.append(client)
            changes.update(edits)
        for path, (before, after) in changes.items():
            print("Remove" if after is None else "Create" if before is None else "Update", path)
        if not changes:
            print("No changes needed.")
        elif args.dry_run:
            print("Dry run. No files changed.")
        else:
            apply(changes)
            if remove:
                for client in managed:
                    skill, _ = locations(client, project)
                    folders = [skill / "scripts"]
                    if client == "codex":
                        folders.append(skill / "agents")
                    for folder in [*folders, skill]:
                        try:
                            folder.rmdir()  # Only empty directories.
                        except OSError:
                            pass
            print("Done. Restart the client and review the hook definitions before use.")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, "Install operation stopped: " + str(exc) + "\n")


if __name__ == "__main__":
    # Redirected Windows output may use an encoding that cannot display the
    # install path. Escape unrepresentable characters only in the log.
    sys.stdout.reconfigure(errors="backslashreplace")
    main()

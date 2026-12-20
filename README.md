# Ralph Loop Verified

[한국어](README.ko.md) · [Skill](SKILL.md) · [Tests](tests) · [License](LICENSE)

A Windows, macOS and Linux skill for running bounded verification loops in **OpenAI Codex** and **Claude Code**. The agent records which checks passed. If work is still pending when it tries to stop, the hook sends the missing check names back to the same session.

**v1.1.2 · [Verification scope](#verification-scope)** — Keep retry limits across upgrades and make cancellation visible to other tools while a Stop is in progress.

```text
Explicit request → define checks → run checks → record results → Stop
                           ↑                                      │
                           └── RALPH_RETRY with pending checks ───┤
                                                                  └── release
```

**What “verified” means** — the latest recorded round covers every required check. The hook trusts that record. It cannot prove a test ran or that a deployment succeeded. A loop can also end without passing.

**Before installing** — These steps are for standalone Python installations. If another tool already routes events to the Python hook, avoid registering it twice. Finish active tasks before updating and restart both clients afterwards.

## Install

Use **Python 3.12 or newer** and Git. The installer has no third-party dependencies. Review [install.py](install.py), [the gate](scripts/stop_gate.py) and the proposed changes first. Use a trusted checkout **outside** the skill folders and your working project. The installer copies files and merges settings without granting trust.

### Windows · PowerShell

```powershell
git clone https://github.com/papas-j1/ralph-loop-python.git
cd ralph-loop-python
python -I -S -B install.py --dry-run
python -I -S -B install.py
```

### macOS and Linux · terminal

```sh
git clone https://github.com/papas-j1/ralph-loop-python.git
cd ralph-loop-python
python3 -I -S -B install.py --dry-run
python3 -I -S -B install.py
```

The default installs for **both clients** in your user profile. Pick **one scope per client**. These alternatives use `python` for brevity. Substitute `python3` on macOS and Linux.

| Goal | Command |
| --- | --- |
| Codex only | `python -I -S -B install.py --target codex` |
| Claude Code only | `python -I -S -B install.py --target claude` |
| One existing project | `python -I -S -B install.py --project "/absolute/path/to/project"` |
| Update | Run `git pull --ff-only` here, then repeat the original install command |
| Remove | `python -I -S -B install.py uninstall` with the original target and scope |

Use `--dry-run` with any action. Close active loops first. Keep the Python interpreter at its installed location. The installer records its absolute path. On a fresh machine, install there instead of copying generated settings.

| Client | Default user files | Project files |
| --- | --- | --- |
| Codex | `~/.codex/skills/ralph-loop`, `~/.codex/hooks.json` | `.agents/skills/ralph-loop`, `.codex/hooks.json` |
| Claude Code | `~/.claude/skills/ralph-loop-verified`, `~/.claude/settings.json` | `.claude/skills/ralph-loop-verified`, `.claude/settings.json` |

Custom user roots follow `CODEX_HOME` and `CLAUDE_CONFIG_DIR`. The installer preserves unrelated entries in standard JSON. Before replacing existing files it saves private backups in `~/.ralph-loop-verified/backups/`. **Backups can contain sensitive settings.** Keep them private. Review version control changes in project mode, especially absolute paths and installation metadata.

**Existing manual install?** The installer stops on an unmanaged destination, conflicting gate or local edits. Keep that setup until you have backed it up. For a previous Git clone, move it out of the skill directory and remove only its old Ralph hook entries before adopting the installer. If Codex already works, you can install only the Claude target.

### Update Codex hooks on Windows

PowerShell can interpret a quoted Python executable at the start of a hook command as a string. With the earlier installer, a loop could appear active but end at the first response.

1. Finish any active loops, then run `git pull --ff-only` in the cloned repository.
2. Preview the original installation command with `--dry-run`, then run it without `--dry-run`. Keep the original `--target` and `--project` options.
3. In Codex **Settings → Hooks** or the terminal's built-in `/hooks` command, review the `Stop`, `Interrupt` and `SessionStart` entries that run `stop_gate.py`. Codex skips a `modified` hook until you trust it again. Verify the paths and commands before approving them. Check that all three are enabled and `trusted`.
4. Start a **new local conversation**, invoke the skill and check the [retry evidence](#verification-scope). The installer leaves trust decisions to you.

For drive-letter paths containing only ASCII letters, digits, dots, underscores, hyphens and path separators after the drive prefix, the installer leaves the Python executable unquoted. The [script path stays quoted](examples/codex-hooks.json). Migration accepts exact matches for managed commands and refuses duplicates or local edits.

**Spaces and Korean characters** — When necessary, the installer uses Windows `cmd.exe /d /c call` to launch a quoted Python executable. Tests covered spaces, Korean characters and spaces with parentheses in PowerShell and Command Prompt. New commands reject shell-sensitive characters such as `&`, `%`, `!` and `$`. Choose a simple drive path if a path is rejected.

## Use in a local session

Start a fresh session in your trusted working project. Check that the skill and its hooks have loaded. Installing the files does not start a loop. Only request a loop for a specific bounded task.

### Codex · desktop and terminal

Review and trust the exact definitions for `Stop`, `Interrupt` and `SessionStart`. In the desktop app use **Settings → Hooks** when available. In the terminal use the built-in `/hooks` command. Select the installed skill from the picker if the name is qualified. [Codex hooks guide](https://developers.openai.com/codex/hooks/)

```text
$ralph-loop Fix the parser tests. Verify the parser and the full suite. Limit to 6 rounds. Do not publish or deploy.
```

### Claude Code · desktop Code tab and terminal

Open the **local** Code session in the same project. Review any project trust prompt and check the installed hooks. Select the exact skill name before pressing Enter. [Desktop settings](https://code.claude.com/docs/en/desktop) · [Stop hooks](https://code.claude.com/docs/en/hooks#stop)

```text
/ralph-loop-verified Fix the parser tests. Verify the parser and the full suite. Limit to 6 rounds. Do not publish or deploy.
```

**Optional session-only plugin.** If you skipped the Claude installer and have Python 3.12+ as `python` on PATH, launch `claude --plugin-dir "/absolute/path/to/ralph-loop-python"` from the project and invoke `/codex-ralph:ralph-loop`. Do not combine the plugin and the installed Claude hooks. Anthropic's `/ralph-loop` is a separate plugin.

Codex uses `CODEX_THREAD_ID` or `CODEX_SESSION_ID` and expects `turn_id`. Claude Code uses `CLAUDE_CODE_SESSION_ID`, optional `prompt_id` and a Stop response with `additionalContext`. Both use a local task journal. No jq or completion phrase is required.

## Verification scope

### v1.1.2 changes and tests

| Scenario | Behavior in v1.1.2 |
| --- | --- |
| Resuming an older task | If the task has no `.budget` file, the gate recovers the Stop count and recent pending checks from a matching session record in the same project. An exhausted task stays closed. |
| Conflicting histories | If the counts from multiple sessions cannot be combined safely, the gate refuses to resume that task. A new task with a different ID can still start. |
| Cancelling during Stop | Cancellation is saved independently of the session lock. Other tools can read `cancelled` from the state file without calling `status` first. A stale Stop cannot overwrite a new activation. |

**Updating** — Finish active tasks first. For standalone Python installations managed by the installer, run `git pull --ff-only` in the clone. Preview the original installation command with `--dry-run`, then run it again with the same options and without `--dry-run`. Restart the clients and review the hooks. Keep the project's `.ralph-loop/` directory. Deleted history cannot be recovered.

**Verification** — All [42 automated tests](tests) passed on Windows with Python 3.12.10. Six tests for history migration and cancellation supplement the original 36. See [GitHub Actions](https://github.com/papas-j1/ralph-loop-python/actions/workflows/tests.yml) for results by platform. The live desktop observations below come from earlier trials.

### v1.1.1 changes and tests

Windows · Python 3.12.10 · [36 local tests](tests) passed with zero failures or skips. We used temporary profiles and simulated sessions.

**[GitHub Actions for bc0185f](https://github.com/papas-j1/ralph-loop-python/actions/runs/50593043952)** — 36 tests passed on Windows, 33 on macOS and 33 on Ubuntu. macOS and Ubuntu each skipped three Windows-only tests. All three jobs used simulated sessions.

| Fix | Verified behavior |
| --- | --- |
| Long journals | A task with 80 check IDs of 63 characters completed on round 50. Journals above 512 KiB are rejected. |
| Cancellation | A busy lock no longer loses an interrupt. Cancellation applies only to the matching activation. |
| Retry limits | Stop counts and recent failures follow the task across sessions and clients in the same project. Claude Code binds the first prompt again after an explicit resume. |
| Windows launch | Python paths with spaces or Korean characters delivered Stop input and returned a retry. Tests also covered removal of old commands and protection of edited hooks. |
| Install recovery | A settings write failure rolls back changes and removes only newly created empty directories. Existing settings and concurrent files survive. |

`.ralph-loop/task-<task>.budget` stores the Stop history. Give each new task its own ID. Keep existing records intact when a task reaches its limit.

### v1.1.1 · Windows desktop retry check · 20 December 2026

**Live sessions** — We tested a local build whose Stop hook code differed from the public v1.1.1 tag. After restarting both apps, we opened a fresh local conversation in each. We left one check pending and recorded it as passed only after the same conversation received a retry request.

| App | First attempt to finish | Automatic retries | Final journal and gate states |
| --- | --- | --- | --- |
| Codex desktop | Blocked | 1 | Both `verified` |
| Claude Desktop · Code tab | Blocked | 1 | Both `verified` |

**[Public tag v1.1.1](https://github.com/papas-j1/ralph-loop-python/tree/v1.1.1)** — We separately supplied simulated `Stop` events for each client to the tagged Python scripts. Both returned `RALPH_RETRY` on the first attempt. After we recorded the passing check, the next Stop left both the journal and the gate in the `verified` state. This check ran without the desktop apps.

### v1.1.0 · Live Windows desktop sessions

In each app, we deliberately left one check pending. The `Stop` hook blocked the first attempt to finish. We recorded the check as passed only after the same conversation received `RALPH_RETRY`.

| App | Installation tested | Observed result |
| --- | --- | --- |
| Codex desktop 26.1215.4371.0 | User installation tested in a fresh conversation after correcting Python path quoting and reviewing hook trust. | One retry, then `verified` in both the journal and the gate |
| Claude Desktop 19.39161.4.0 · Code tab | User installation invoked with `/ralph-loop-verified` after removing the project-specific hooks. | One retry, then `verified` in both the journal and the gate |

**What to check after installation** — A task that already passes can finish without retrying. To check the retry path, look for `RALPH_RETRY` in the same conversation while a check is pending. In these trials, `.ralph-loop/<task>.json` contained one passing round, and the session's `gate-*.state` had `stops` set to 1. Both files ended with `state` set to `verified`.

### v1.1.0 · Automated tests and installation checks

[GitHub Actions results for installer fix e7e0c15](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648) · [Latest runs](https://github.com/papas-j1/ralph-loop-python/actions/workflows/tests.yml)

| Runner | Python | Passed | Skipped |
| --- | --- | --- | --- |
| Windows | 3.12 | [23](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648/job/155834426559) | None |
| macOS | 3.12 | [22](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648/job/155834427042) | 1 Windows-only test |
| Linux · Ubuntu | 3.12 | [22](https://github.com/papas-j1/ralph-loop-python/actions/runs/50504353648/job/155834426979) | 1 Windows-only test |

All 22 shared tests passed on each of three operating systems. One additional Windows test brought the total to **67 passing executions**. It ran the hook command through PowerShell and Command Prompt and checked migration of the old command, repeat installation without changes and duplicate rejection. The shared suite used synthetic sessions to check installation, updates, conflict handling, removal, file locking and both Stop protocols. Live app conversations on macOS and Linux were outside the test scope.

- **Windows installer** — From a fresh public clone in a temporary user profile, we previewed the changes, installed both clients, confirmed that reinstalling made no changes, then removed the installation twice to check repeatability.
- **Claude Code on Windows with mock responses** — The project installation with the bundled 2.1.353 engine and the session-only plugin with terminal version 2.1.337 each completed two retries before stopping.

These tests cover local retries and termination. They do not establish cloud behavior or a model's ability to fix arbitrary failures.

## Limits and cancellation

| Condition | Behavior |
| --- | --- |
| No matching activation | Allow the response to end |
| Pending checks within budget | Ask the same session to continue |
| All checks recorded as passing | Release as verified |
| Three identical consecutive pending sets | Stop as stalled |
| Round or stop limit reached | Stop as exhausted. The default is 20 and the maximum is 50 |
| Cancelled, blocked, expired, invalid or changed state | Release without claiming success |

One activation lasts at most four hours. Recorded rounds and Stop attempts have separate counters. A client may end a turn earlier. If a decision or approval is needed, stop the loop first. Repeated model calls may consume usage.

Ask the agent to cancel or run these commands **inside the initiating session**, in the original project directory. The example uses a default Codex user installation on Windows. For Claude Code set the gate path to `$HOME/.claude/skills/ralph-loop-verified/scripts/stop_gate.py`. For project installs use the corresponding project skill path. On macOS and Linux use the same commands with `gate="..."` and `python3`. Run the last command only to cancel.

```powershell
$gate = "$HOME/.codex/skills/ralph-loop/scripts/stop_gate.py"
python -I -S -B "$gate" status
python -I -S -B "$gate" cancel
```

When both clients' environment variables are present, append `--host codex` or `--host claude`. Never invent a session ID. An active status confirms local state only.

## Local data and testing

- Exclude `.ralph-loop/` from version control **in each working project**. It contains local paths, request identifiers and check history. Use distinct task IDs across clients, a single writer per task and up to 80 unique check names. Do not put secrets or user messages in these identifiers.
- Use trusted working directories. The hook reads local files and does not authenticate journals. Missing or broken hooks can allow an early stop. Review the evidence before accepting work.
- From the skill directory, run the offline regression suite. It uses temporary directories and synthetic sessions. No model account is needed. The optional second command validates the plugin manifest.

```powershell
python -I -S -B -m unittest discover -s tests -v
claude plugin validate . --strict
```

## Origins and license

Inspired by [Geoffrey Huntley's Ralph technique](https://ghuntley.com/ralph/) and [Anthropic's Ralph Loop plugin for Claude Code](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/ralph-loop) (v1.0.1, [Apache-2.0](https://github.com/anthropics/claude-plugins-official/blob/main/plugins/ralph-loop/LICENSE)). This implementation adds a Python check journal, per-client session handling and bounded retries.

Maintained by [papas-j1](https://github.com/papas-j1) with assistance from OpenAI Codex. This community project is not affiliated with or endorsed by Anthropic or OpenAI.

Distributed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.

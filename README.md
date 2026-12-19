# Ralph Loop Verified

[한국어](README.ko.md) · [Skill](SKILL.md) · [Tests](tests) · [License](LICENSE)

A Windows, macOS and Linux skill for running bounded verification loops in **OpenAI Codex** and **Claude Code**. The agent records which checks passed. If work is still pending when it tries to stop, the hook sends the missing check names back to the same session.

```text
Explicit request → define checks → run checks → record results → Stop
                           ↑                                      │
                           └── RALPH_RETRY with pending checks ───┤
                                                                  └── release
```

**What “verified” means** — the latest recorded round covers every required check. The hook trusts that record. It cannot prove a test ran or that a deployment succeeded. A loop can also end without passing.

## Install

Use **Python 3.12 or newer** and Git. The installer has no third-party dependencies. Review [install.py](install.py), [the gate](scripts/stop_gate.py) and the proposed changes first. Use a trusted checkout **outside** the skill folders and your working project. The installer copies files and merges settings without granting trust.

### Windows · PowerShell

```powershell
git clone https://github.com/papas-j1/ralph-loop-verified.git
cd ralph-loop-verified
python -I -S -B install.py --dry-run
python -I -S -B install.py
```

### macOS and Linux · terminal

```sh
git clone https://github.com/papas-j1/ralph-loop-verified.git
cd ralph-loop-verified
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

**Optional session-only plugin.** If you skipped the Claude installer and have Python 3.12+ as `python` on PATH, launch `claude --plugin-dir "/absolute/path/to/ralph-loop-verified"` from the project and invoke `/codex-ralph:ralph-loop`. Do not combine the plugin and the installed Claude hooks. Anthropic's `/ralph-loop` is a separate plugin.

Codex uses `CODEX_THREAD_ID` or `CODEX_SESSION_ID` and expects `turn_id`. Claude Code uses `CLAUDE_CODE_SESSION_ID`, optional `prompt_id` and a Stop response with `additionalContext`. Both use a local task journal. No jq or completion phrase is required.

## Verification scope

[Windows, macOS and Linux results](https://github.com/papas-j1/ralph-loop-verified/actions/runs/50497321605) · [Latest runs](https://github.com/papas-j1/ralph-loop-verified/actions/workflows/tests.yml)

| Environment | Evidence |
| --- | --- |
| Windows, macOS, Ubuntu | 22 offline tests per runner on Python 3.12. Includes installation, upgrades, conflict handling, removal, generated hook commands, locking and both Stop protocols. |
| Codex desktop on Windows | The pre-existing Windows installation sent one real retry after the first attempted response. The next response recorded the check and released with `verified`. The new installer was tested separately. |
| Claude Code on Windows | The 2.1.353 engine bundled with Claude Desktop loaded a project installation and completed two retries with local mock responses. The session-only plugin also passed on CLI 2.1.337. |
| Claude Desktop Code tab on Windows | The project installer was used in a live local session. The first Stop triggered one retry. The task journal and the gate both reached `verified` after the check passed. |

These results cover local execution. CI uses synthetic sessions. It does not verify desktop clients on macOS, Linux client availability, cloud execution or a model's ability to fix arbitrary failures.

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

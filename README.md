# Ralph Loop Verified

[한국어](README.ko.md) · [Skill](SKILL.md) · [Tests](tests/test_loop.py) · [License](LICENSE)

A Windows skill for running bounded verification loops in **OpenAI Codex** and **Claude Code**. The agent records which checks passed. If work is still pending when it tries to stop, the hook sends the missing check names back to the same session.

```text
Explicit request → define checks → run checks → record results → Stop
                           ↑                                      │
                           └── RALPH_RETRY with pending checks ───┤
                                                                  └── release
```

**What “verified” means** — the latest recorded round covers every required check. The hook trusts that record. It cannot prove a test ran or that a deployment succeeded. A loop can also end without passing.

## Install on Windows

Use Python 3.12, Git, and a local client with command hooks. These examples use PowerShell. Review [the scripts](scripts) and [the Claude Code manifest](.claude-plugin/plugin.json) first. Start in a trusted project. Keep the skill outside the project being edited.

```powershell
$skill = "$HOME/.codex/skills/ralph-loop"
git clone https://github.com/papas-j1/ralph-loop-verified.git $skill
```

If that folder already exists, inspect it first. Use a separate destination for evaluation and adjust the paths below. Each client needs its own hook setup.

### Claude Code

Make sure `python.exe` on PATH is the intended interpreter. From your project directory, load the folder for this session.

```powershell
claude --plugin-dir "$HOME/.codex/skills/ralph-loop"
```

Confirm that the `codex-ralph` plugin and its hooks are loaded. Invoke the plugin skill in Claude Code.

```text
/codex-ralph:ralph-loop Fix the failing parser tests. Check the parser and full suite. Limit to 6 rounds. Do not publish or deploy.
```

The plugin uses `CLAUDE_CODE_SESSION_ID`, optional `prompt_id` and a Stop response with `additionalContext`. It needs neither jq nor a completion phrase. Do not activate another Ralph loop in the same session. [Claude Code hook reference](https://code.claude.com/docs/en/hooks#stop)

### Codex

1. Open [examples/codex-hooks.json](examples/codex-hooks.json). Replace both placeholder paths in each command with absolute paths to a trusted Python executable and the installed script. Keep the trailing `hook` argument.
2. Merge the entries for `Stop`, `Interrupt`, and `SessionStart` into your user hooks file. The default is `$HOME/.codex/hooks.json`. Preserve other entries and avoid duplicates.
3. Start a new session. Review and trust the exact hook definitions following the [Codex hooks guide](https://developers.openai.com/codex/hooks/). Select the installed Ralph Loop skill if its displayed name is qualified.

```text
$ralph-loop Fix the failing parser tests. Check the parser and full suite. Limit to 6 rounds. Do not publish or deploy.
```

Codex uses `CODEX_THREAD_ID` or `CODEX_SESSION_ID` and expects `turn_id` on Stop. Installing the skill alone does not enable enforcement.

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

Ask the agent to cancel or run these commands **inside the initiating session**, in the original project directory. Run the second command only to cancel.

```powershell
$gate = "$HOME/.codex/skills/ralph-loop/scripts/stop_gate.py"
python -I -S -B $gate status
python -I -S -B $gate cancel
```

When both clients' environment variables are present, append `--host codex` or `--host claude`. Never invent a session ID. An active status confirms local state only.

## Local data and testing

- Exclude `.ralph-loop/` from version control **in each working project**. It contains local paths, request identifiers and check history. Use distinct task IDs across clients, a single writer per task and up to 80 unique check names. Do not put secrets or user messages in these identifiers.
- Use trusted working directories. The hook reads local files and does not authenticate journals. Missing or broken hooks can allow an early stop. Review the evidence before accepting work.
- From the skill directory, run the offline regression suite. It uses temporary directories and synthetic sessions. No model account is needed. The optional second command validates the plugin manifest.

```powershell
python -I -S -B tests/test_loop.py -v
claude plugin validate . --strict
```

## Origins and license

Inspired by [Geoffrey Huntley's Ralph technique](https://ghuntley.com/ralph/) and [Anthropic's Ralph Loop plugin for Claude Code](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/ralph-loop) (v1.0.1, [Apache-2.0](https://github.com/anthropics/claude-plugins-official/blob/main/plugins/ralph-loop/LICENSE)). This implementation adds a Python check journal, per-client session handling and bounded retries.

Maintained by [papas-j1](https://github.com/papas-j1) with assistance from OpenAI Codex. This community project is not affiliated with or endorsed by Anthropic or OpenAI.

Distributed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.

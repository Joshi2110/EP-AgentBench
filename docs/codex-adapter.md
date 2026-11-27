# Codex adapter

`src/epbench/codex_backend.py` runs one fresh, noninteractive Codex CLI session per attempt. The
attempt pipeline in `evaluation.py` is backend-agnostic. A backend is any object with
`prepare(workspace, control, model, unreadable) -> Launch`, which returns a command that writes
Codex-style JSONL events on stdout. Three backends ship: `codex_backend` (live),
`offline_backend.ScriptedBackend` and `offline_backend.ReplayBackend` (offline). The tests use
the same contract with mocks (`tests/test_evaluation.py`).

## Versions

| Item | Value |
| --- | --- |
| Codex CLI used for Experiments 01 and 02 | `codex-cli 0.154.0-alpha.6.2`, recorded in every report as `agent.version` |
| Codex CLI in this audit environment | Not installed. No live run was made (see *Not run*) |
| Docs consulted | [Non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode.md), 2026-11-27 |

## Launch

```text
codex exec --json --ephemeral --ignore-rules --skip-git-repo-check --color never \
  --model <MODEL> --cd <workspace> -
```

The prompt arrives on stdin (`-`). The official page documents these flags: `--json` (stdout
becomes JSONL), `--ephemeral` (no persisted session files), `--ignore-rules` (skip execpolicy
`.rules` files), `--skip-git-repo-check`, and `-` (read the prompt from stdin). `--model`,
`--cd` and `--color` are not on that page and are left to the flag reference. The adapter does
not rely on the docs for any of them. Before every launch it runs `codex exec --help` and
refuses to start if any required flag is missing.

The adapter builds a private `CODEX_HOME` holding only a copy of `auth.json` and a generated
`config.toml`:

```toml
approval_policy = "never"
default_permissions = "evaluation"
web_search = "disabled"
project_doc_max_bytes = 0
[shell_environment_policy]   # inherit = "none"; PATH, HOME, TMPDIR set explicitly
[permissions.evaluation.filesystem]   # ":minimal" read, ":workspace_roots" write, interpreter read
[permissions.evaluation.network]      # enabled = false
```

The named permission profile and `codex sandbox -P <profile>` come from the installed alpha
build. **They are not described on the non-interactive docs page.** The adapter does not trust
them blindly. Before the agent starts, a probe runs under the same profile and must show all of
the following:

- the workspace is writable;
- `epbench` cannot be imported;
- the verifier, the grader, the attempt record, and both copies of the credentials cannot be
  read;
- the network is down.

If any of these fails, the attempt is recorded as `infrastructure_error` and no agent is
launched. Re-verify after every Codex upgrade (`tests/test_isolation.py` runs this live when
Codex is installed).

## Trace capture

Every stdout and stderr line is stored in `trace.jsonl` with a timestamp. Credentials found in
`auth.json`, `sk-…` keys and bearer tokens are redacted before they are written. The documented
event types are `thread.started`, `turn.started`, `turn.completed`, `turn.failed`, `item.*` and
`error`. The adapter derives the following from them:

| Field | Source | Caveat |
| --- | --- | --- |
| `execution.status` | `turn.completed` / `turn.failed` / exit code / wall clock | A malformed stream or a missing `thread.started` is an infrastructure error |
| `execution.tool_calls` | Unique IDs of `command_execution`, `file_change`, `mcp_tool_call`, `web_search` items | Hidden or internal calls are not observable |
| `execution.usage` (new in 0.5.1) | Sum of `turn.completed.usage` fields, exactly as reported | The docs show `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens`. The recorded traces also contain `cache_write_input_tokens`. No cost is inferred |
| `evidence` (new in 0.5.1) | `trace_audit.audit` over `command_execution` items | Analysis-side only. The agent never sees it |
| `agent.model_observed` | Always `null` | No event reports the served model |

## Budgets

The only enforced budget is wall-clock time (`--seconds`). When it runs out, the process group
is killed and partial work is kept. That is agent behaviour, so the attempt still counts.
The docs describe no token or turn budget for `codex exec`, so none is offered. The number of
attempts is set by the caller, for example the committed schedule in
`scripts/collect_experiment02.py`, which stops cleanly when quota runs out and resumes at the
same slot.

## Live run (needs credentials and spends quota)

```bash
codex login                       # file-based credentials in ~/.codex/auth.json
export EPBENCH_CODEX=$(which codex)   # optional; otherwise PATH, then the ChatGPT app bundle
epbench evaluate hall-transport --out attempts/live --model <MODEL> --seconds 900 --protocol baseline
```

Choose `--out` outside `/tmp`, because the minimal profile can read `/tmp`. Each attempt writes
`report.json`, `manifest.json`, `trace.jsonl`, `prompt.txt`, `backend-config.toml`,
`changes.patch`, `initial/` and `workspace/`.

## Not run

No live Codex trial was executed during this upgrade. Codex is not installed in the audit
environment, and spending credits needs the owner's approval. The integration boundary is
tested offline instead:

- the mock-backend tests in `tests/test_evaluation.py`;
- the scripted agents in `tests/test_offline_pipeline.py`;
- byte-level replays of archived live attempts, which reproduce the prompt, files, score, tool
  calls and evidence of the original Codex runs.

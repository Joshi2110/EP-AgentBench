# Upgrade report: `codex-portfolio-upgrade`

| | |
| --- | --- |
| Original commit | `a0f11a289bb6af828deff884f61591fc2ee4d7e2` (`main`, clean working tree) |
| Branch | `codex-portfolio-upgrade`, not pushed; for the owner's review |
| History | Preserved. No rewrite, no force push, no deletions of historical results |
| Version | 0.5.0 → 0.5.1 |

## Baseline before any change

`python -m pip install -e . && python -m unittest discover -s tests` on Linux, Python 3.13:
261 tests, **8 failures and errors**, 50 skipped.

- **7 EP-Agent tests** (8 failures counting subtests) fail on any non-macOS host. EP-Agent
  correctly refuses to execute code without `sandbox-exec`. The CI matrix includes
  `ubuntu-latest`, so it could not pass there.
- The CLI tests also fail unless the venv's `bin` is on `PATH`. This is environmental: they
  pass once the environment is activated.

No live-model or Codex test could run because Codex is not installed. Those tests skip
themselves.

## What changed

| Area | Change |
| --- | --- |
| Grader security | The worker runs with `-I -S -B`, a three-variable environment and rlimits (CPU, address space, file size, core). **Found:** graded code could import `epbench`, including its verifiers, and read the grader's environment, including any API keys. No historical solution used either path. All 60 Experiment 02 workspaces re-grade to their archived scores under the new worker |
| Offline agents | `ScriptedBackend` (checked-in action scripts whose commands really execute) and `ReplayBackend` / `epbench replay` (re-run an archived attempt through the current pipeline). Same `Launch` contract as Codex |
| Records | `manifest.json` per attempt, with commit, dirty flag, config, prompt hash, task hashes, backend and host. `report.evidence` (trace audit). `execution.usage` (backend-reported tokens). `schema.validate_report` for record invariants. `epbench list --json` and `schemas/*.json` |
| Results | `scripts/analyze_results.py` regenerates every Experiment 02 number, table and SVG figure from the raw records. `--check` compares byte for byte; `--regrade` re-grades the 60 workspaces |
| Tests | Adversarial grader tests: partial repairs, a fabricated profile, a forged result file, planted files, symlinks, a hang, a memory bomb, and the import and environment leaks. The last two fail on the old grader. End-to-end scripted-agent and replay tests. An analysis reproducibility test. macOS-only EP-Agent tests skip elsewhere |
| CI | A new `offline-quickstart` job: wheel install in a fresh venv, scripted agents with asserted outcomes, a replay, and `analyze_results.py --check` |
| Docs | New README. `docs/reference.md` holds the previous operating detail, unchanged. Also new: research report, claims audit, walkthrough, Codex adapter, Experiment 03 pre-registration draft (**not run**), `CITATION.cff` |

Changed files: 41 (30 added, 11 modified). Run `git diff --stat a0f11a2..codex-portfolio-upgrade`
for the full list. Historical documents (`docs/results/experiment-0*.md`, the rows file,
pre-registrations) and all raw records are byte-identical to the original commit.

## Tests actually run and their outcomes

| Command | Environment | Outcome |
| --- | --- | --- |
| `python -m unittest discover -s tests` | Linux, Python 3.13, editable install | 281 tests OK, 57 skipped |
| Same | Fresh clone of the branch, Python 3.10.20 (uv), editable install | 281 tests OK, 57 skipped |
| Same, run from `/tmp` | Python 3.13, wheel install | 281 tests OK, 57 skipped |
| README quickstart, verbatim | Fresh clone, Python 3.10.20 | Outputs match the README exactly |
| `python scripts/analyze_results.py --check` | Both | Up to date |
| `python scripts/analyze_results.py --regrade` | Python 3.13 | 60/60 scores and 60/60 file hashes match the archive |
| Adversarial import and environment tests against the **original** grader | Python 3.13 | Both fail, as intended |

**Not run:** macOS CI cells, Python 3.11, 3.12 and 3.14 (left to GitHub Actions), any live Codex
attempt, and EP-Agent's MLX paths. All skips are visible in the test output.

## Verified findings

The full account is in [research-report.md](research-report.md).

- Experiment 02 reproduces from raw data. Run order matched the committed random schedule.
  Solved: 30/30 and 30/30. Supported: 6/30 → 24/30. Overstated: 15/30 → 0/30. Attributable rate:
  0.402 → 1.000. Runtime: +21.8 s [10.8, 32.3]. Tool calls: +7.87 [6.83, 8.90].
- **New, exploratory:** traces always contained token usage. Structured verification about
  doubled input tokens (+127k per attempt) and added about 15% to output tokens.
- **New, sensitivity:** the frozen parser misses 6 punctuated summary lines. Crediting them gives
  a baseline rate of 0.513, and the conclusion is unchanged.
- **Errata:** there are 258 verdict lines, not 256 (256 is the number of verdict-emitting
  commands). The event-ID coding table promised by the pre-registration was not committed.

## CV and outreach claims that must be corrected

See [claims-audit.md](claims-audit.md). In short:

- "13 independent verifier tests": they are correlated cases, and the repository says so.
- "solved 20/20 tasks": it was 20 attempts on one task. Use 60/60 attempts across 3 tasks.
- "25% supported / 30% overstated": these are Experiment 01 numbers (5/20 and 6/20, raw data
  not in the repo), attached to the 60-run study. That study shows 6/30 and 15/30 at baseline,
  and 24/30 and 0/30 with structured verification.
- "frontier coding agent": the model was requested as `gpt-5.6-luna`; the served model is
  unverified.

## Limitations and open items for the owner

- **Publication policy conflict.** `artifacts/ep-agent/README.md` says that directory "belongs
  only to the private research repository" and must not go into the sanitized publication
  snapshot. It is in the public GitHub repository. Nothing was removed, because that would
  rewrite history. A pattern scan of the tracked files found no API keys or tokens. 192 files
  contain local absolute paths (`/Users/josh/...`).
- No new tasks were added. They are designed in the Experiment 03 draft but deliberately not
  built before review.
- Grading still does not block the network. Untrusted code should be graded inside a
  container or VM.

## Reproduce

```bash
git checkout codex-portfolio-upgrade
python3 -m venv .venv && . .venv/bin/activate && python -m pip install -e .
python -m unittest discover -s tests
python scripts/analyze_results.py --check        # regenerate, compare with committed outputs
python scripts/analyze_results.py --regrade      # executes archived agent code: use a sandbox
epbench evaluate hall-transport --backend scripted --out runs \
  --agent-script examples/agents/hall-transport/fix-masked-checks.json
epbench replay attempts/experiment-02/<attempt_id> --out runs
```

## Portfolio summary (about 150 words)

> EP-AgentBench is an evaluation harness for coding agents on scientific debugging tasks. It
> separates whether an agent solved the task from whether its own verification claims are backed
> by evidence. I built isolated noninteractive Codex runs with a verified permission profile,
> independent physics verifiers that check governing relations rather than stored outputs,
> structured trace capture, run manifests, and an offline scripted and replay pipeline that
> reproduces archived runs byte for byte in CI. In a pre-registered, randomized study of 60
> attempts (3 tasks × 2 prompting conditions), the agent solved every task. At baseline, only
> 6/30 final responses were backed by its recorded execution and 15/30 overstated it. A
> three-sentence structured-verification instruction raised this to 24/30 supported and 0/30
> overstated, at a cost of about 22 s, 8 tool calls and twice the input tokens per attempt.
> Auditing the harness also surfaced and fixed a grader leak, in which graded code could import
> the verifier.

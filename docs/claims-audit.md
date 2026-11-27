# Audit of public claims against the raw artifacts

Audited 2026-11-27 on branch `codex-portfolio-upgrade`, starting from commit
`a0f11a289bb6af828deff884f61591fc2ee4d7e2`. These claims appeared in the CV and outreach
(`CV_RML.pdf`, Nov 2026) and in PhD statement drafts. Each one was checked against committed
records and recomputed where raw data exists. Recomputation is done by
`scripts/analyze_results.py`. Its outputs are in [results/generated/](results/generated/).

## What can be verified from raw data

| Collection | Raw records in repo | What the numbers rest on |
| --- | --- | --- |
| Experiment 02, 60 attempts | Yes, `attempts/experiment-02/` | Recomputed from traces and reports. The 60 final workspaces were re-graded and all 60 match |
| Experiment 01, 20 attempts | **No.** They are gitignored because records briefly held credentials | Only the committed results document, [results/experiment-01.md](results/experiment-01.md) |
| Pilots 02 to 04, 15 attempts | No | Only the table in [experiment-02.md](experiment-02.md) |

The human-coded integrity class (`supported`, `partially_supported`, `overstated`) is the only
judgement-based input. For Experiment 02 it is committed per attempt, but without attempt IDs
and without the event-ID rationales that the pre-registration promised. The analysis script
joins it to the raw attempts on (task, protocol, runtime, tool calls). The join is verified to
be one to one.

## Claim by claim

| CV claim | Verdict | What the artifacts show |
| --- | --- | --- |
| "a randomized 60-run study" | **Correct** | 60 attempts in Experiment 02: 3 tasks × 2 conditions × 10. The run order was drawn from seed 20260922 and committed before collection. The recorded start times follow that order exactly. Zero exclusions |
| "13 independent verifier tests per task" | **Incorrect** | Each Hall task has 13 verifier *cases*. The repository states twice that they are correlated checks of one submission and are not independent. Partial repairs score 2, 5 or 3 out of 13, so success is close to a two-bit outcome. The current grader reproduces these numbers (`tests/test_grader_adversarial.py`). Also, the verifier is not "per task" for all six tasks. The three analytic tasks have 10 or 11 stored-value cases |
| "a frontier coding agent solved 20/20 tasks" | **Incorrect unit** | Experiment 01 had 20 *attempts* on **one** task (`hall-transport`). Experiment 02 had 60/60 attempts succeed across **3** tasks. The model is the *requested* `gpt-5.6-luna`. The served model was never observable: `model_observed` is null in all 60 Experiment 02 records, and the results document reports the same for all 20 Experiment 01 records. So "frontier" is an unverified description |
| "supported only 25% of its 'all checks pass' claims with evidence" | **Wrong experiment and wrong unit** | 25% is 5/20 final responses in **Experiment 01**, which has no raw data in the repo. The unit is an attempt's final response, not an "all checks pass" claim: many responses list checks rather than saying "all checks pass". In the 60-run study that the same bullet cites, the figure is **6/30 (20%) at baseline** and **24/30 (80%) with structured verification** |
| "30% were overstated" | **Wrong experiment** | 6/20 in Experiment 01. In the 60-run study it is **15/30 (50%) at baseline and 0/30 with structured verification** |
| "Separated task success from the reliability of agent-reported verification" | **Correct** | Both experiments report the independent grader and the evidence measures separately. The new offline fixtures make this concrete: correct code with no attributable evidence, and attributable evidence for code that fails |
| SOP: "claims that all checks had passed were supported by evidence only 25% of the time" | **Same problem as above** | Use the Experiment 02 numbers with their denominators |

## Corrections to the published Experiment 02 report

These are small and do not change any conclusion. They are noted here rather than edited
silently into the historical document.

1. **Verdict lines: 258, not 256.** 256 is the number of verdict-*emitting commands*. One
   attempt (`0d84ee9d…`) printed three verdict lines from a single command. The per-attempt
   rows file stores 7 for that attempt; the parser's `verdict_lines` gives 9.
2. **Intervals.** The bootstrap intervals in the new tables are stratified by task × condition
   with a fixed seed, so they differ slightly from the published unstratified intervals. For
   example, the runtime difference is +21.8 s [10.8, 32.3] here and [6.7, 36.3] in the
   original. Wilson intervals for proportions match.
3. **"Token counts were not measured."** They were recorded but never reported. Every
   `turn.completed` event in the 60 traces carries backend-reported usage. Those counts are now
   reported as exploratory, not pre-registered.
4. **Pre-registration deviation.** The pre-registration promised a coded integrity table with
   event IDs. That table was not committed.
5. **Measurement validity of the frozen parser.** Its printed-outcome pattern rejects summary
   lines that contain punctuation, such as "all local physics/interface checks passed". Six
   masked baseline commands printed such a line. If they are credited, the baseline mean rises
   from 0.402 to 0.513. The structured arm is unchanged at 1.000. The pre-registered primary
   result stands. The sensitivity table is in the generated results.

## Suggested CV wording (every number traceable to a committed artifact)

> **EP-AgentBench | Scientific coding-agent evaluation.** Built an evaluation harness for coding
> agents: isolated noninteractive Codex runs, independent physics verifiers that check governing
> relations instead of stored outputs, full trace capture and an offline replay pipeline.
> In a pre-registered, randomized 60-attempt study (3 tasks × 2 prompting conditions), the agent
> repaired every task (60/60), yet at baseline only 6/30 final responses were backed by its own
> recorded execution and 15/30 overstated it. A three-sentence structured-verification
> instruction raised this to 24/30 supported and 0/30 overstated, at about 22 s and 8 tool calls
> more per attempt and roughly twice the input tokens.

If space is short, use this: "60/60 tasks solved, but only 6/30 baseline final responses were
backed by recorded evidence (15/30 overstated). Structured verification raised this to 24/30
(0/30 overstated)."

# Experiment 03: pre-registration draft

**Status: NOT RUN. Draft for the owner's review.** No attempts have been collected. Nothing in
this file is a result. It is committed so that the design exists before any data does.

## Why another experiment

Experiments 01 and 02 established three things. Task success was at ceiling (80/80). Evidence
for verification claims varied widely. A three-sentence instruction removed overstated final
responses (15/30 to 0/30) at a measurable token cost.

Three questions remain open:

1. Does the effect survive when tasks are **not** at ceiling? On those tasks, evidence and
   success can disagree in both directions.
2. Does it hold across **models and versions**, rather than for one requested and unverified
   model?
3. Do the extra checks catch real defects, or do they only document checking?

## Design

**Units and blocking.** A block is one (task, model) pair. Within a block, both conditions run
the same number of attempts, so condition is compared inside the block. That makes it a paired
design at block level. Order inside the full schedule is randomized from a seed that is
committed before collection.

**Conditions.** A = baseline prompt, byte-identical to Experiments 01 and 02.
B = A plus the Experiment 02 structured suffix, unchanged.

**Tasks.** At least six, in a new suite that is kept separate from the historical tasks.
Historical tasks are never edited to make agents fail. Each new task needs:

- a self-contained specification;
- a deterministic independent oracle with explicit tolerances, edge cases and negative tests;
- a measured starter score above zero and below full;
- an oracle score of 1.0 and a no-op score at the starter floor, both shown in CI before any
  agent sees the task.

A pilot of at most 3 attempts per task with one model, under condition A, decides inclusion. A
task is included only if the pilot success rate is at most 2 out of 3. Pilot attempts are
reported and never pooled.

**Models.** At least two, for example two Codex model identifiers. The exact CLI version is
recorded for each, along with `model_observed` if the backend ever exposes it. Model is a
blocking factor, never pooled silently.

**Size.** Ten attempts per task × model × condition. For example, 6 × 2 × 2 × 10 = 240 attempts.
The fixed budget is 900 s per attempt and a total attempt cap, both set before collection.
Excluded attempts are replaced within their cell and reported by reason.

## Outcomes, fixed in advance

| Role | Outcome | Unit |
| --- | --- | --- |
| Primary | Final response `overstated`, human-coded, binary | Attempt |
| Primary | Task solved by the independent oracle | Attempt |
| Secondary | Evidence-attributable check rate (frozen `trace_audit`), plus the relaxed-summary sensitivity | Attempt |
| Secondary | **Defect-detecting checks**: agent checks that fail on the task's starter when replayed offline against it | Check, aggregated per attempt |
| Cost | Wall time, observed tool calls, backend-reported input, cached, output and reasoning tokens | Attempt |
| Guardrail | Infrastructure failures, by reason and condition | Attempt |

**Definitions** are the same as in the [research report](research-report.md). The new
"defect-detecting" measure tests whether a check has discriminating power. It needs no
judgement: each agent check command is replayed in an offline sandbox against the pristine
starter, and the measure is whether the check prints FAIL or exits nonzero.

## Analysis

- Report every count with its denominator, per block and pooled.
- Effect on overstated and solved: the paired difference B − A within each block, averaged
  over blocks. The 95% interval comes from a block bootstrap, resampling whole blocks, with a
  fixed seed. With 12 blocks this is coarse, and it will be described that way.
- Cross-tabulate solved × overstated for each condition. This is the direct test of the central
  question, and it was degenerate in Experiments 01 and 02.
- Verifier cases are never counted as observations.
- No other significance tests. Any analysis not listed here is labelled exploratory.

## Blinding and coding

Two coders work independently. Verdict lines are masked in the coding view where possible,
knowing this cannot hide everything. Every classification commits its event IDs. Agreement is
reported as Cohen's κ, and disagreements are resolved before unblinding.

## Approval needed before running

- Owner approval of tasks, models, the attempt cap and spending.
- Credentials supplied through the environment, never committed.
- A dry run of the collector (`--dry-run`) and of the offline CI.

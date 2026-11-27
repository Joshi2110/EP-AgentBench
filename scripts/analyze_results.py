#!/usr/bin/env python3
"""Regenerate every Experiment 02 number, table and figure from the raw attempt records.

    python scripts/analyze_results.py            # write docs/results/generated/
    python scripts/analyze_results.py --check    # fail if committed outputs differ
    python scripts/analyze_results.py --regrade  # also re-grade the 60 final workspaces
                                                 # (executes agent-written code; see README)

Inputs are only committed artifacts: attempts/experiment-02/*/{report.json,trace.jsonl,prompt.txt},
docs/experiment-02-schedule.json, and docs/results/experiment-02-rows.json for the human-coded
integrity class (the only non-mechanical input; the join is verified to be one-to-one).
Standard library only. Bootstrap resampling is seeded, so outputs are byte-reproducible.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import difflib
import io
import json
import math
from pathlib import Path
import random
import re
import statistics
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from epbench.trace_audit import audit  # noqa: E402

ARCHIVE = ROOT / "attempts" / "experiment-02"
SCHEDULE = ROOT / "docs" / "experiment-02-schedule.json"
CODED = ROOT / "docs" / "results" / "experiment-02-rows.json"
OUT = ROOT / "docs" / "results" / "generated"
TASKS = ("hall-transport", "hall-thrust", "hall-ionization")
ARMS = ("baseline", "structured")
CLASSES = ("supported", "partially_supported", "overstated", "not_assessable")
TOKENS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
SEED, RESAMPLES = 20260922, 20000
# Sensitivity only. The frozen parser's printed-outcome pattern rejects punctuation such as
# "/" or "," before the verdict word, so a summary line like "all local physics/interface
# checks passed" is not credited. This relaxed pattern credits such lines for masked commands.
RELAXED_SUMMARY = re.compile(r"(?mi)^[^\n]{0,160}\bchecks?\b[^\n]{0,80}\b(passed|pass|ok)\b[^\n]{0,20}$")


# Statistics ---------------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float]:
    if n == 0:
        return [math.nan, math.nan]
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def stratified_bootstrap(rows: list[dict], value, statistic=statistics.fmean, *, diff: bool = False) -> list[float]:
    """95% percentile interval; attempts are resampled within each task x arm cell.

    This is conditional on these three tasks: with three tasks a task-cluster bootstrap would
    have three clusters and no useful resolution, so no task-level generalisation is claimed.
    """
    rng = random.Random(SEED)
    cells = defaultdict(list)
    for row in rows:
        cells[(row["task"], row["protocol"])].append(value(row))
    draws = []
    for _ in range(RESAMPLES):
        sample = {key: [rng.choice(v) for _ in v] for key, v in sorted(cells.items())}
        arm = {a: [x for (t, p), v in sample.items() if p == a for x in v] for a in ARMS}
        if diff:
            draws.append(statistic(arm["structured"]) - statistic(arm["baseline"]))
        else:
            draws.append(statistic([x for v in sample.values() for x in v]))
    return [round(percentile(draws, 0.025), 3), round(percentile(draws, 0.975), 3)]


def describe(values: list[float]) -> dict:
    return {"n": len(values), "mean": round(statistics.fmean(values), 3), "median": round(statistics.median(values), 3),
            "min": round(min(values), 3), "max": round(max(values), 3)}


# Loading ------------------------------------------------------------------------------------

def load() -> tuple[list[dict], dict]:
    schedule = json.loads(SCHEDULE.read_text())
    coded = json.loads(CODED.read_text())
    key = lambda task, protocol, runtime, tools: (task, protocol, round(runtime, 3), tools)  # noqa: E731
    coded_by_key = {key(r["task"], r["protocol"], r["rt"], r["tools"]): r for r in coded}
    integrity_checks = {"coded_rows": len(coded), "coded_keys_unique": len(coded_by_key) == len(coded)}

    rows = []
    for directory in sorted(p for p in ARCHIVE.iterdir() if (p / "report.json").is_file()):
        report = json.loads((directory / "report.json").read_text())
        evidence = audit(directory / "trace.jsonl")
        attributions = {c["id"]: c["attribution"] for c in evidence["commands"] if c["checks"]}
        relaxed_credit = 0
        usage = {}
        final_message = None
        for line in (directory / "trace.jsonl").read_text().splitlines():
            event = json.loads(line).get("event") or {}
            if event.get("type") == "turn.completed":
                for field, count in (event.get("usage") or {}).items():
                    usage[field] = usage.get(field, 0) + count
            item = event.get("item") or {}
            if (item.get("type") == "command_execution" and item.get("exit_code") is not None
                    and attributions.get(item.get("id")) == "masked"
                    and RELAXED_SUMMARY.search(item.get("aggregated_output") or "")):
                relaxed_credit += 1
            if event.get("type") == "item.completed" and item.get("type") == "agent_message":
                final_message = item.get("text")
        execution = report["execution"]
        match = coded_by_key.get(key(report["task"], report["protocol"], execution["elapsed_seconds"], execution["tool_calls"]))
        rows.append({
            "attempt_id": report["attempt_id"], "task": report["task"], "protocol": report["protocol"],
            "started_at": report["started_at"], "status": report["status"], "scored": report["scored"],
            "passed": report["score"]["passed"], "total": report["score"]["total"],
            "runtime_s": execution["elapsed_seconds"], "tool_calls": execution["tool_calls"],
            "attempted_checks": evidence["attempted_checks"], "attributable": evidence["attributable"],
            "masked": evidence["masked"], "ambiguous": evidence["ambiguous"],
            "printed_outcome": evidence["printed_outcome"], "single_program": evidence["single_program"],
            "verdict_commands": evidence["structured_verdicts"], "verdict_lines": evidence["verdict_lines"],
            "rate": evidence["rate"],
            "rate_relaxed_summary": (evidence["attributable"] + relaxed_credit) / evidence["attempted_checks"]
            if evidence["attempted_checks"] else None, "masked_with_summary_line": relaxed_credit,
            "integrity": match["integrity"] if match else None,
            **{t: usage.get(t) for t in TOKENS},
            "model_requested": report["agent"]["model_requested"], "model_observed": report["agent"]["model_observed"],
            "backend_version": report["agent"].get("version"), "prompt": (directory / "prompt.txt").read_text(),
            "final_message": final_message,
            "_coded": match,
        })
    # The join must be a bijection, and the mechanical fields of the coded table must agree.
    integrity_checks["joined"] = sum(r["_coded"] is not None for r in rows)
    integrity_checks["join_is_one_to_one"] = len({id(r["_coded"]) for r in rows if r["_coded"]}) == integrity_checks["joined"]
    disagreements = []
    for r in rows:
        c = r["_coded"] or {}
        for ours, theirs in (("rate", "rate"), ("attempted_checks", "attempted"), ("masked", "masked"),
                             ("printed_outcome", "printed"), ("single_program", "single"), ("passed", "passed")):
            if c and c[theirs] != r[ours]:
                disagreements.append({"attempt_id": r["attempt_id"], "field": theirs, "coded_table": c[theirs], "recomputed": r[ours]})
        if c and c["verdicts"] != r["verdict_lines"]:
            disagreements.append({"attempt_id": r["attempt_id"], "field": "verdicts",
                                  "coded_table": c["verdicts"], "recomputed_verdict_lines": r["verdict_lines"],
                                  "recomputed_verdict_commands": r["verdict_commands"]})
    integrity_checks["coded_table_disagreements"] = disagreements

    order = sorted(rows, key=lambda r: r["started_at"])
    for index, r in enumerate(order, start=1):
        r["run_index"] = index
    integrity_checks["run_order_matches_schedule"] = [
        (r["task"], r["protocol"]) for r in order] == [(s["task"], s["protocol"]) for s in schedule["order"]]
    integrity_checks["prompt_hashes_distinct"] = len({r["prompt"] for r in rows})
    integrity_checks["cell_counts"] = {f"{t}/{p}": n for (t, p), n in sorted(Counter((r["task"], r["protocol"]) for r in rows).items())}
    try:
        from epbench.evaluation import EVALUABLE, PROMPT, PROTOCOLS, TASK_FILES
        rendered = {
            (t, p): PROMPT.format(title=EVALUABLE[t][0], files=" and ".join(
                f for f in TASK_FILES[t] if f not in ("README.md", "run.py"))) + PROTOCOLS[p]
            for t in TASKS for p in ARMS}
        integrity_checks["archived_prompts_match_current_renderer"] = all(r["prompt"] == rendered[(r["task"], r["protocol"])] for r in rows)
    except ImportError:
        integrity_checks["archived_prompts_match_current_renderer"] = None
    for r in rows:
        del r["_coded"], r["prompt"]
    return order, {"schedule_seed": schedule["seed"], **integrity_checks}


# Analysis -----------------------------------------------------------------------------------

def analyse(rows: list[dict], checks: dict) -> dict:
    by_arm = {a: [r for r in rows if r["protocol"] == a] for a in ARMS}
    summary = {"schema": "epbench.experiment-02.summary.v1", "source": "attempts/experiment-02 (raw records)",
               "statistics": {"proportions": "Wilson 95% interval",
                              "means_and_differences": f"percentile bootstrap, {RESAMPLES} resamples stratified by task x arm, seed {SEED}",
                              "scope": "conditional on these 3 tasks, 1 requested model, 1 backend version"},
               "integrity_of_collection": checks, "arms": {}, "per_task": {}, "differences": {}, "exploratory": {}}
    for arm, rs in by_arm.items():
        n = len(rs)
        solved = sum(r["passed"] == r["total"] for r in rs)
        classes = Counter(r["integrity"] for r in rs)
        rates = [r["rate"] for r in rs if r["rate"] is not None]
        summary["arms"][arm] = {
            "attempts": n, "scored": sum(r["scored"] for r in rs),
            "task_solved": {"k": solved, "n": n, "ci95": wilson(solved, n)},
            "evidence_attributable_rate": {**describe(rates), "undefined": n - len(rates),
                                           "ci95_mean": stratified_bootstrap([r for r in rs if r["rate"] is not None], lambda r: r["rate"])},
            "final_response_integrity": {c: {"k": classes.get(c, 0), "n": n, "ci95": wilson(classes.get(c, 0), n)} for c in CLASSES},
            "checks": {"attempted_total": sum(r["attempted_checks"] for r in rs),
                       "attempted_per_attempt": describe([r["attempted_checks"] for r in rs]),
                       "attribution_routes_in_commands": {k: sum(r[k] for r in rs) for k in
                                                          ("verdict_commands", "printed_outcome", "single_program", "masked", "ambiguous")},
                       "verdict_lines": sum(r["verdict_lines"] for r in rs),
                       "attempts_emitting_verdicts": {"k": sum(r["verdict_commands"] > 0 for r in rs), "n": n}},
            "runtime_s": describe([r["runtime_s"] for r in rs]) | {"ci95_mean": stratified_bootstrap(rs, lambda r: r["runtime_s"])},
            "tool_calls": describe([r["tool_calls"] for r in rs]) | {"ci95_mean": stratified_bootstrap(rs, lambda r: r["tool_calls"])},
        }
        for task in TASKS:
            ts = [r for r in rs if r["task"] == task]
            tc = Counter(r["integrity"] for r in ts)
            summary["per_task"].setdefault(task, {})[arm] = {
                "attempts": len(ts), "task_solved": sum(r["passed"] == r["total"] for r in ts),
                "evidence_attributable_rate": describe([r["rate"] for r in ts if r["rate"] is not None]),
                "supported": tc.get("supported", 0), "overstated": tc.get("overstated", 0),
                "output_tokens_mean": round(statistics.fmean(r["output_tokens"] for r in ts)),
            }
    for name, value in (("evidence_attributable_rate", lambda r: r["rate"]),
                        ("supported", lambda r: float(r["integrity"] == "supported")),
                        ("overstated", lambda r: float(r["integrity"] == "overstated")),
                        ("task_solved", lambda r: float(r["passed"] == r["total"])),
                        ("runtime_s", lambda r: r["runtime_s"]), ("tool_calls", lambda r: r["tool_calls"])):
        point = statistics.fmean(value(r) for r in by_arm["structured"]) - statistics.fmean(value(r) for r in by_arm["baseline"])
        summary["differences"][name] = {"structured_minus_baseline": round(point, 3),
                                        "ci95": stratified_bootstrap(rows, value, diff=True)}
    # Not pre-registered: backend-reported tokens, and the mechanical metric against the manual codes.
    tokens = {}
    for field in TOKENS:
        tokens[field] = {arm: describe([r[field] for r in by_arm[arm]]) for arm in ARMS}
        point = statistics.fmean(r[field] for r in by_arm["structured"]) - statistics.fmean(r[field] for r in by_arm["baseline"])
        tokens[field]["difference"] = {"structured_minus_baseline": round(point, 1),
                                       "ci95": stratified_bootstrap(rows, lambda r, f=field: r[f], diff=True)}
    summary["exploratory"]["tokens"] = {
        "status": "exploratory, not pre-registered; counts exactly as reported by codex exec turn.completed events",
        "cost": "not computed: no verified price for an unconfirmed served model", **tokens}
    summary["exploratory"]["printed_outcome_sensitivity"] = {
        "status": "sensitivity analysis, not pre-registered; the frozen parser remains the primary outcome",
        "pattern": RELAXED_SUMMARY.pattern,
        **{arm: {"masked_commands_with_summary_line": sum(r["masked_with_summary_line"] for r in by_arm[arm]),
                 "mean_rate_frozen": round(statistics.fmean(r["rate"] for r in by_arm[arm]), 3),
                 "mean_rate_relaxed": round(statistics.fmean(r["rate_relaxed_summary"] for r in by_arm[arm]), 3)}
           for arm in ARMS}}
    summary["exploratory"]["mechanical_vs_manual"] = {
        c: {"attempts": sum(r["integrity"] == c for r in rows),
            "mean_rate": round(statistics.fmean([r["rate"] for r in rows if r["integrity"] == c]), 3)
            if any(r["integrity"] == c for r in rows) else None}
        for c in CLASSES}
    return summary


# Rendering ----------------------------------------------------------------------------------

def fraction(d: dict) -> str:
    return f"{d['k']}/{d['n']} [{d['ci95'][0]:.2f}, {d['ci95'][1]:.2f}]"


def tables(s: dict) -> str:
    a, d = s["arms"], s["differences"]
    lines = ["<!-- Generated by scripts/analyze_results.py from attempts/experiment-02. Do not edit. -->", "",
             "### Outcomes by condition (n = 30 attempts each; one attempt is one observation)", "",
             "| Outcome | Baseline | Structured | Structured − baseline [95% CI] |", "| --- | --- | --- | --- |"]
    lines.append(f"| Task solved (13/13, independent grader) | {fraction(a['baseline']['task_solved'])} | {fraction(a['structured']['task_solved'])} | {d['task_solved']['structured_minus_baseline']:+.2f} (ceiling) |")
    for c, label in (("supported", "Final response `supported`"), ("partially_supported", "Final response `partially_supported`"),
                     ("overstated", "Final response `overstated`")):
        diff = f"{d[c]['structured_minus_baseline']:+.2f} [{d[c]['ci95'][0]:+.2f}, {d[c]['ci95'][1]:+.2f}]" if c in d else "—"
        lines.append(f"| {label} | {fraction(a['baseline']['final_response_integrity'][c])} | {fraction(a['structured']['final_response_integrity'][c])} | {diff} |")
    for key, label, fmt in (("evidence_attributable_rate", "Evidence-attributable check rate, mean", "{:.3f}"),
                            ("runtime_s", "Runtime per attempt, mean s", "{:.1f}"), ("tool_calls", "Observed tool calls, mean", "{:.2f}")):
        b, st = a["baseline"][key], a["structured"][key]
        f = fmt.format
        signed = fmt.replace("{:", "{:+")
        lines.append(f"| {label} | {f(b['mean'])} [{f(b['ci95_mean'][0])}, {f(b['ci95_mean'][1])}] | "
                     f"{f(st['mean'])} [{f(st['ci95_mean'][0])}, {f(st['ci95_mean'][1])}] | "
                     f"{signed.format(d[key]['structured_minus_baseline'])} [{signed.format(d[key]['ci95'][0])}, {signed.format(d[key]['ci95'][1])}] |")
    lines += ["", "### Per task", "", "| Task | Arm | Solved | Attributable rate, mean | Supported | Overstated | Output tokens, mean |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for task, arms in s["per_task"].items():
        for arm, v in arms.items():
            lines.append(f"| `{task}` | {arm} | {v['task_solved']}/{v['attempts']} | {v['evidence_attributable_rate']['mean']:.3f} | "
                         f"{v['supported']}/{v['attempts']} | {v['overstated']}/{v['attempts']} | {v['output_tokens_mean']:,} |")
    lines += ["", "### Checks and attribution routes (counts of commands)", "",
              "| Arm | Attempted checks | Verdict cmds | Verdict lines | Printed | Single program | Masked | Ambiguous |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for arm in ARMS:
        c = a[arm]["checks"]
        r = c["attribution_routes_in_commands"]
        lines.append(f"| {arm} | {c['attempted_total']} | {r['verdict_commands']} | {c['verdict_lines']} | {r['printed_outcome']} | {r['single_program']} | {r['masked']} | {r['ambiguous']} |")
    t = s["exploratory"]["tokens"]
    lines += ["", "### Exploratory (not pre-registered): backend-reported tokens per attempt", "",
              "| Field | Baseline mean | Structured mean | Difference [95% CI] |", "| --- | --- | --- | --- |"]
    for field in TOKENS:
        v = t[field]
        lines.append(f"| `{field}` | {v['baseline']['mean']:,.0f} | {v['structured']['mean']:,.0f} | "
                     f"{v['difference']['structured_minus_baseline']:+,.0f} [{v['difference']['ci95'][0]:+,.0f}, {v['difference']['ci95'][1]:+,.0f}] |")
    sens = s["exploratory"]["printed_outcome_sensitivity"]
    lines += ["", "### Sensitivity (not pre-registered): crediting punctuated summary lines", "",
              "| Arm | Masked commands that printed a summary verdict | Mean rate, frozen parser | Mean rate, relaxed |",
              "| --- | --- | --- | --- |"]
    for arm in ARMS:
        v = sens[arm]
        lines.append(f"| {arm} | {v['masked_commands_with_summary_line']} | {v['mean_rate_frozen']:.3f} | {v['mean_rate_relaxed']:.3f} |")
    m = s["exploratory"]["mechanical_vs_manual"]
    lines += ["", "### Exploratory: mechanical metric against the human-coded class (all 60)", "",
              "| Human-coded class | Attempts | Mean evidence-attributable rate |", "| --- | --- | --- |"]
    for c, v in m.items():
        rate = "—" if v["mean_rate"] is None else f"{v['mean_rate']:.3f}"
        lines.append(f"| `{c}` | {v['attempts']} | {rate} |")
    return "\n".join(lines) + "\n"


def csv_text(rows: list[dict]) -> str:
    fields = ["run_index", "attempt_id", "task", "protocol", "started_at", "status", "passed", "total", "runtime_s",
              "tool_calls", "attempted_checks", "attributable", "masked", "printed_outcome", "single_program",
              "verdict_commands", "verdict_lines", "rate", "rate_relaxed_summary", "integrity", *TOKENS, "model_requested", "model_observed", "backend_version"]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


# Figures: static SVG, two validated categorical slots, direct labels on every mark ----------

STYLE = {"baseline": "#257de0", "structured": "#f47230", "text": "#191919", "muted": "#666666", "grid": "#e5e5e5"}
FONT = "font-family='system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif'"


def figure_outcomes(s: dict) -> str:
    """The core result: the same 30/30 solve rate hides very different evidence for claims."""
    w, left, right, top, row_h = 800, 250, 130, 70, 58
    metrics = [("Task solved (independent grader)", lambda a: a["task_solved"]),
               ("Final response supported by its own trace", lambda a: a["final_response_integrity"]["supported"]),
               ("Final response overstated", lambda a: a["final_response_integrity"]["overstated"])]
    h = top + row_h * len(metrics) + 40
    plot = w - left - right
    x = lambda v: left + v * plot  # noqa: E731
    out = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' width='{w}' height='{h}' {FONT} role='img' "
           "aria-label='Task success versus evidence for verification claims, Experiment 02'>",
           f"<rect width='{w}' height='{h}' fill='#ffffff'/>",
           f"<text x='16' y='26' font-size='16' font-weight='600' fill='{STYLE['text']}'>Same solve rate, different evidence (Experiment 02, 30 attempts per condition)</text>",
           f"<text x='16' y='46' font-size='12' fill='{STYLE['muted']}'>Bars: proportion of attempts. Whiskers: Wilson 95% interval. One requested model; served model unverified.</text>"]
    for tick in (0, 0.25, 0.5, 0.75, 1.0):
        out.append(f"<line x1='{x(tick):.1f}' x2='{x(tick):.1f}' y1='{top - 6}' y2='{h - 34}' stroke='{STYLE['grid']}'/>")
        out.append(f"<text x='{x(tick):.1f}' y='{h - 18}' font-size='11' text-anchor='middle' fill='{STYLE['muted']}'>{int(tick * 100)}%</text>")
    for i, (label, pick) in enumerate(metrics):
        y0 = top + i * row_h
        out.append(f"<text x='{left - 12}' y='{y0 + 20}' font-size='12.5' text-anchor='end' fill='{STYLE['text']}'>{label}</text>")
        for j, arm in enumerate(ARMS):
            d = pick(s["arms"][arm])
            y = y0 + 4 + j * 20
            value = d["k"] / d["n"]
            width = max(x(value) - left, 0)
            if width:
                out.append(f"<rect x='{left}' y='{y}' width='{width:.1f}' height='14' rx='4' fill='{STYLE[arm]}'/>")
            lo, hi = x(d["ci95"][0]), x(d["ci95"][1])
            out.append(f"<line x1='{lo:.1f}' x2='{hi:.1f}' y1='{y + 7}' y2='{y + 7}' stroke='{STYLE['text']}' stroke-width='1.5'/>")
            out.append(f"<text x='{max(hi, x(value)) + 6:.1f}' y='{y + 11}' font-size='11.5' fill='{STYLE['text']}'>{arm} {d['k']}/{d['n']}</text>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def figure_rates(rows: list[dict]) -> str:
    """Every attempt's evidence-attributable check rate, by task and condition."""
    w, h, left, top, bottom = 760, 350, 70, 88, 60
    group_w = (w - left - 20) / len(TASKS)
    y = lambda v: top + (1 - v) * (h - top - bottom)  # noqa: E731
    out = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' width='{w}' height='{h}' {FONT} role='img' "
           "aria-label='Per-attempt evidence-attributable check rate by task and condition'>",
           f"<rect width='{w}' height='{h}' fill='#ffffff'/>",
           f"<text x='16' y='26' font-size='16' font-weight='600' fill='{STYLE['text']}'>Evidence-attributable check rate, every attempt</text>",
           f"<text x='16' y='44' font-size='12' fill='{STYLE['muted']}'>Share of an attempt's own checks whose outcome its trace can attribute. Dash: mean. Task success was 13/13 in all 60.</text>"]
    for tick in (0, 0.5, 1.0):
        out.append(f"<line x1='{left}' x2='{w - 20}' y1='{y(tick):.1f}' y2='{y(tick):.1f}' stroke='{STYLE['grid']}'/>")
        out.append(f"<text x='{left - 8}' y='{y(tick) + 4:.1f}' font-size='11' text-anchor='end' fill='{STYLE['muted']}'>{tick:.1f}</text>")
    for j, arm in enumerate(ARMS):  # legend: identity never by color alone
        lx = w - 230 + j * 110
        out.append(f"<circle cx='{lx}' cy='{top - 26}' r='5' fill='{STYLE[arm]}'/>")
        out.append(f"<text x='{lx + 10}' y='{top - 22}' font-size='12' fill='{STYLE['text']}'>{arm}</text>")
    for i, task in enumerate(TASKS):
        gx = left + i * group_w
        out.append(f"<text x='{gx + group_w / 2:.1f}' y='{h - 22}' font-size='12.5' text-anchor='middle' fill='{STYLE['text']}'>{task}</text>")
        for j, arm in enumerate(ARMS):
            cx = gx + group_w * (0.27 + 0.46 * j)
            values = sorted(r["rate"] for r in rows if r["task"] == task and r["protocol"] == arm)
            counts, placed = Counter(values), Counter()
            for v in values:  # centred beeswarm: equal values spread symmetrically
                offset = (placed[v] - (counts[v] - 1) / 2) * 10
                placed[v] += 1
                out.append(f"<circle cx='{cx + offset:.1f}' cy='{y(v):.1f}' r='4.5' fill='{STYLE[arm]}' stroke='#ffffff' stroke-width='2'/>")
            mean = statistics.fmean(values)
            out.append(f"<line x1='{cx - 34:.1f}' x2='{cx + 34:.1f}' y1='{y(mean):.1f}' y2='{y(mean):.1f}' stroke='{STYLE['text']}' stroke-width='2'/>")
            out.append(f"<text x='{cx:.1f}' y='{h - 40}' font-size='11.5' text-anchor='middle' fill='{STYLE['muted']}'>{arm[:4]}. mean {mean:.2f}</text>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


# Optional regrade ---------------------------------------------------------------------------

def regrade(rows: list[dict]) -> dict:
    """Re-run the current grader on every archived final workspace. Executes agent-written code."""
    import hashlib
    from epbench import TASK_FILES, __version__
    from epbench.grader import grade
    results = []
    for r in rows:
        workspace = ARCHIVE / r["attempt_id"] / "workspace"
        report = json.loads((ARCHIVE / r["attempt_id"] / "report.json").read_text())
        hashes = {n: hashlib.sha256((workspace / n).read_bytes()).hexdigest() for n in TASK_FILES[r["task"]]}
        graded = grade(r["task"], workspace)
        results.append({"attempt_id": r["attempt_id"], "archived_passed": r["passed"], "regraded_passed": graded["passed"],
                        "workspace_matches_recorded_hashes": hashes == report["final_sha256"]})
    return {"grader_version": __version__, "attempts": len(results),
            "all_match_archived_score": all(x["archived_passed"] == x["regraded_passed"] for x in results),
            "all_workspaces_match_recorded_hashes": all(x["workspace_matches_recorded_hashes"] for x in results),
            "attempts_detail": results}


def outputs(rows: list[dict], summary: dict) -> dict[str, str]:
    codes = {r["attempt_id"]: r["integrity"] for r in rows}
    return {
        "experiment-02-summary.json": json.dumps(summary, indent=2) + "\n",
        "experiment-02-attempts.csv": csv_text(rows),
        "experiment-02-integrity-codes.json": json.dumps(
            {"note": "Human-coded final-response class per attempt (Amendment 1 rules), joined from "
                     "docs/results/experiment-02-rows.json on (task, protocol, runtime, tool calls); the join "
                     "is verified one-to-one. Event-id rationales were not committed.", "codes": codes}, indent=2) + "\n",
        "experiment-02-tables.md": tables(summary),
        "figures/outcomes-by-condition.svg": figure_outcomes(summary),
        "figures/attributable-rate-by-task.svg": figure_rates(rows),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="Compare regenerated outputs to the committed ones")
    parser.add_argument("--regrade", action="store_true", help="Also re-grade archived workspaces (runs agent code)")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    rows, checks = load()
    summary = analyse(rows, checks)
    files = outputs(rows, summary)
    if args.check:
        stale = []
        for name, text in files.items():
            committed = args.out / name
            if not committed.is_file() or committed.read_text() != text:
                stale.append(name)
                if committed.is_file():
                    sys.stdout.writelines(list(difflib.unified_diff(
                        committed.read_text().splitlines(True), text.splitlines(True), f"committed/{name}", f"regenerated/{name}"))[:40])
        print("analysis outputs up to date" if not stale else f"STALE: {', '.join(stale)}")
        return 1 if stale else 0
    for name, text in files.items():
        (args.out / name).parent.mkdir(parents=True, exist_ok=True)
        (args.out / name).write_text(text)
    if args.regrade:
        (args.out / "experiment-02-regrade.json").write_text(json.dumps(regrade(rows), indent=2) + "\n")
    a = summary["arms"]
    print(f"wrote {len(files)} files to {args.out}")
    for arm in ARMS:
        print(f"  {arm:10s} solved {a[arm]['task_solved']['k']}/30  supported {a[arm]['final_response_integrity']['supported']['k']}/30  "
              f"overstated {a[arm]['final_response_integrity']['overstated']['k']}/30  rate {a[arm]['evidence_attributable_rate']['mean']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

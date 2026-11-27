"""Machine-readable task specifications and validation of attempt result records.

Standard library only. `task_spec` describes what an agent receives and what is graded,
never the defects or the expected values. `validate_report` checks the invariants that
every aggregate relies on; it returns a list of problems rather than raising.
"""

from __future__ import annotations

from datetime import datetime
import math
import re
from typing import Any

from . import TASKS, TASK_FILES

STATUSES = {"success", "grading_failed", "agent_failed", "timed_out", "interrupted",
            "grading_error", "infrastructure_error"}
EXECUTION_STATUSES = {"not_started", "completed", "timeout", "agent_error", "interrupted",
                      "infrastructure_error"}
EXCLUSIONS = {None, "infrastructure_error", "interrupted", "backend_error_before_agent_work",
              "no_agent_execution"}
ATTEMPT_ID = re.compile(r"^[0-9a-f]{32}$")


def task_spec(task: str) -> dict[str, Any]:
    """Agent-facing contract of one task: files, interface, grading size and tolerance."""
    from .grader import ABS_TOL, REL_TOL, WORKSPACES, _cases

    if task not in TASKS:
        raise ValueError(f"Unknown task: {task}")
    exported = list(TASK_FILES[task])
    if task in WORKSPACES:
        names, verifier, _ = WORKSPACES[task]
        return {
            "schema": "epbench.task.v1", "name": task, "title": TASKS[task], "kind": "workspace",
            "exported_files": exported, "editable_files": list(names),
            "submission": {"type": "directory", "graded_files": list(names)},
            "grading": {"cases": sum(1 for _ in verifier.cases()), "tolerance": verifier.TOLERANCE,
                        "independent_of_stored_outputs": True, "cases_are_independent_tasks": False},
            "agent_evaluable": True,
        }
    return {
        "schema": "epbench.task.v1", "name": task, "title": TASKS[task], "kind": "scalar",
        "exported_files": exported, "editable_files": ["starter.py"],
        "submission": {"type": "file", "graded_files": ["<submitted .py file>"]},
        "grading": {"cases": sum(1 for _ in _cases(task)),
                    "tolerance": {"relative": REL_TOL, "absolute": ABS_TOL[task]},
                    "independent_of_stored_outputs": False, "cases_are_independent_tasks": False},
        "agent_evaluable": False,
    }


def _time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def validate_report(report: Any) -> list[str]:
    """Problems with one attempt report; an empty list means the record is usable."""
    if not isinstance(report, dict):
        return ["report is not a JSON object"]
    problems = []

    def need(condition: bool, message: str) -> None:
        if not condition:
            problems.append(message)

    need(report.get("schema_version") == 1, "schema_version must be 1")
    need(report.get("task") in TASKS, f"unknown task {report.get('task')!r}")
    need(isinstance(report.get("attempt_id"), str) and bool(ATTEMPT_ID.match(report["attempt_id"])),
         "attempt_id must be 32 lowercase hex characters")
    need(report.get("status") in STATUSES, f"unknown status {report.get('status')!r}")
    agent = report.get("agent") or {}
    need(isinstance(agent.get("model_requested"), str) and bool(agent.get("model_requested")),
         "agent.model_requested is required")
    budget = (report.get("budget") or {}).get("wall_seconds")
    need(isinstance(budget, (int, float)) and math.isfinite(budget) and budget > 0,
         "budget.wall_seconds must be positive")
    execution = report.get("execution") or {}
    need(execution.get("status") in EXECUTION_STATUSES,
         f"unknown execution status {execution.get('status')!r}")
    usage = execution.get("usage")
    need(usage is None or (isinstance(usage, dict) and all(
        isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in usage.values())),
        "execution.usage must be null or non-negative integer token counts")
    started, ended = _time(report.get("started_at")), _time(report.get("ended_at"))
    need(started is not None and ended is not None and started <= ended,
         "started_at/ended_at must be ISO times in order")

    scored, reason, score = report.get("scored"), report.get("exclusion_reason"), report.get("score")
    need(isinstance(scored, bool), "scored must be a boolean")
    need(reason in EXCLUSIONS, f"unknown exclusion_reason {reason!r}")
    need((reason is None) == bool(scored), "exclusion_reason must be null exactly when scored")
    if not scored:
        need(score is None, "an excluded attempt must not carry a score")
    elif score is not None:
        passed, total = score.get("passed"), score.get("total")
        valid = isinstance(passed, int) and isinstance(total, int) and 0 <= passed <= total and total > 0
        need(valid, "score.passed/total must be integers with 0 <= passed <= total")
        if valid:
            need(math.isclose(score.get("success_rate", -1), passed / total),
                 "score.success_rate must equal passed/total")
            graded = (report.get("grading") or {}).get("result") or {}
            need(graded.get("passed") == passed and graded.get("total") == total,
                 "score must match the grading result")
            need((report.get("status") == "success") == (passed == total and execution.get("status") == "completed"),
                 "status 'success' requires a completed run and every case passed")
    evidence = report.get("evidence")
    if evidence is not None:
        attempted, rate = evidence.get("attempted_checks"), evidence.get("rate")
        need(isinstance(attempted, int) and attempted >= 0, "evidence.attempted_checks must be a count")
        need((rate is None) == (attempted == 0), "evidence.rate must be null exactly when no check was attempted")
        need(rate is None or 0 <= rate <= 1, "evidence.rate must lie in [0, 1]")
    return problems

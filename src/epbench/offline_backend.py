"""Offline backends behind the same `prepare() -> Launch` contract as the Codex CLI.

They need no credentials, no network and no model, so the full attempt pipeline
(export, agent process, trace capture, grading, report) runs in CI. They provide no
isolation: scripts are trusted, checked-in fixtures, and a replay restores files an
archived attempt already produced.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shlex
import sys

from .codex_backend import Launch

AGENT = Path(__file__).with_name("_offline_agent.py")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class _Offline:
    mode = ""

    def __init__(self, source: Path):
        self.source = Path(source).resolve()

    def _launch(self, workspace: Path, control: Path, model: str, metadata: dict) -> Launch:
        runtime = control / "bin"
        runtime.mkdir(mode=0o755)
        # Agent-run commands get an interpreter without site-packages, like the Codex profile.
        for name in ("python", "python3"):
            wrapper = runtime / name
            wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -S "$@"\n')
            wrapper.chmod(0o755)
        environment = {"PATH": f"{runtime}:/usr/bin:/bin", "HOME": str(workspace),
                       "TMPDIR": str(workspace), "LANG": "C.UTF-8", "PYTHONNOUSERSITE": "1"}
        command = [sys.executable, "-I", "-S", "-B", str(AGENT), self.mode, str(self.source)]
        return Launch(command, environment, {
            "name": f"offline-{self.mode}", "version": "epbench-offline-1", "model_requested": model,
            "model_observed": None, "isolation": "none: trusted offline fixture, not a sandbox",
            "config": f"# offline {self.mode} agent; no permission profile\n", **metadata,
        })


class ScriptedBackend(_Offline):
    """Runs a checked-in action script; its commands really execute in the workspace."""

    mode = "scripted"

    def prepare(self, workspace: Path, control: Path, model: str, unreadable: list[Path]) -> Launch:
        script = json.loads(self.source.read_text(encoding="utf-8"))
        if not isinstance(script.get("actions"), list) or not script.get("name"):
            raise ValueError(f"Agent script needs a name and an actions list: {self.source}")
        return self._launch(workspace, control, model, {
            "script": {"name": script["name"], "path": str(self.source), "sha256": _sha256(self.source)}})


class ReplayBackend(_Offline):
    """Re-emits an archived attempt's events and restores its final submission files."""

    mode = "replay"

    def prepare(self, workspace: Path, control: Path, model: str, unreadable: list[Path]) -> Launch:
        for name in ("report.json", "trace.jsonl"):
            if not (self.source / name).is_file():
                raise ValueError(f"Not an attempt record (missing {name}): {self.source}")
        original = json.loads((self.source / "report.json").read_text(encoding="utf-8"))
        return self._launch(workspace, control, model, {"replay_of": {
            "attempt_id": original.get("attempt_id"), "trace_sha256": _sha256(self.source / "trace.jsonl"),
            "original_agent": original.get("agent")}})

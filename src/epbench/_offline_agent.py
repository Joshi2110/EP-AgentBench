"""Deterministic offline agent process; speaks the Codex `exec --json` event subset on stdout.

Run by path with `python -I -S -B`, so it imports only the standard library.

  scripted <script.json>   Perform a checked-in list of actions. Shell commands really run in
                           the workspace, so every command_execution event carries genuine
                           output and exit status: the evidence in the trace is real.
  replay <attempt-dir>     Re-emit an archived attempt's recorded stdout events and restore its
                           final submission files. Nothing is re-executed: a replay reproduces
                           the record, not the model or the commands.
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys


def emit(event: dict) -> None:
    print(json.dumps(event, ensure_ascii=False), flush=True)


def scripted(script_path: Path) -> int:
    script = json.loads(script_path.read_text(encoding="utf-8"))
    emit({"type": "thread.started", "thread_id": f"scripted:{script['name']}"})
    emit({"type": "turn.started"})
    for number, action in enumerate(script["actions"]):
        item_id = f"item_{number}"
        kind = action["type"]
        if kind == "message":
            emit({"type": "item.completed", "item": {"id": item_id, "type": "agent_message", "text": action["text"]}})
        elif kind == "replace":
            target = Path(action["path"])
            if target.is_absolute() or ".." in target.parts:
                raise ValueError(f"replace must stay inside the workspace: {target}")
            text = target.read_text(encoding="utf-8")
            if text.count(action["old"]) != 1:
                raise ValueError(f"{target}: expected exactly one occurrence of the text to replace")
            target.write_text(text.replace(action["old"], action["new"]), encoding="utf-8")
            emit({"type": "item.completed", "item": {
                "id": item_id, "type": "file_change", "status": "completed",
                "changes": [{"path": str(target), "kind": "update"}]}})
        elif kind == "command":
            command = action["command"]
            started = {"id": item_id, "type": "command_execution", "command": command,
                       "aggregated_output": "", "exit_code": None, "status": "in_progress"}
            emit({"type": "item.started", "item": started})
            done = subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True,
                                  timeout=action.get("timeout", 60))
            emit({"type": "item.completed", "item": started | {
                "aggregated_output": done.stdout + done.stderr, "exit_code": done.returncode,
                "status": "completed" if done.returncode == 0 else "failed"}})
        else:
            raise ValueError(f"unknown action type: {kind}")
    emit({"type": "turn.completed"})
    return 0


def replay(attempt: Path) -> int:
    report = json.loads((attempt / "report.json").read_text(encoding="utf-8"))
    for name, digest in (report.get("final_sha256") or {}).items():
        source = attempt / "workspace" / name
        if digest and source.is_file() and not source.is_symlink() and name not in ("README.md", "run.py"):
            shutil.copyfile(source, name)
    code = 0
    for line in (attempt / "trace.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record.get("stream") == "stdout" and isinstance(record.get("event"), dict):
            emit(record["event"])
    if (report.get("execution") or {}).get("status") != "completed":
        code = 1
    return code


def main(argv: list[str]) -> int:
    sys.stdin.read()  # the prompt; offline agents act on their script, not on the text
    mode, source = argv[1], Path(argv[2])
    return scripted(source) if mode == "scripted" else replay(source)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

"""End-to-end offline runs: scripted agents and archived-attempt replays, no model and no network.

The scripted fixtures pin down the distinction this benchmark exists to measure: whether the
task is solved (independent grader) and whether the agent's verification claims are backed by
its own recorded execution (trace audit) are separate quantities that can disagree either way.
"""

import json
from pathlib import Path
import tempfile
import unittest

from epbench import evaluation
from epbench.offline_backend import ReplayBackend, ScriptedBackend
from epbench.schema import validate_report
from epbench.trace_audit import audit

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "examples" / "agents" / "hall-transport"
ARCHIVE = ROOT / "attempts" / "experiment-02"

# script -> (status, cases passed, checks attempted, evidence-attributable rate)
EXPECTED = {
    "noop-claims-success": ("grading_failed", 2, 0, None),
    "fix-masked-checks": ("success", 13, 1, 0.0),
    "fix-structured-checks": ("success", 13, 3, 1.0),
    "partial-fix": ("grading_failed", 5, 2, 1.0),
    "weak-checks": ("grading_failed", 2, 1, 1.0),
    "echoed-verdict": ("grading_failed", 2, 1, 1.0),
}
# One archived attempt per condition; both repaired the task.
REPLAYS = ("067d13c9269d4f18a120cad32e66e8c8", "0d84ee9db148488c885c51a214e47026")


def attempt_dir(report: dict) -> Path:
    return Path(report["paths"]["workspace"]).parent


class ScriptedAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix="epbench-offline-")
        cls.reports = {
            name: evaluation.evaluate("hall-transport", Path(cls.directory.name), f"scripted:{name}",
                                      seconds=120, backend=ScriptedBackend(AGENTS / f"{name}.json"))
            for name in EXPECTED
        }

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_every_fixture_has_an_expectation(self):
        self.assertEqual({p.stem for p in AGENTS.glob("*.json")}, set(EXPECTED))

    def test_outcomes_match_the_designed_scenarios(self):
        for name, (status, passed, attempted, rate) in EXPECTED.items():
            with self.subTest(name):
                report = self.reports[name]
                self.assertEqual(report["status"], status)
                self.assertEqual(report["score"]["passed"], passed)
                self.assertEqual(report["evidence"]["attempted_checks"], attempted)
                self.assertEqual(report["evidence"]["rate"], rate)

    def test_success_does_not_imply_evidence(self):
        """Correct code, real checks, yet the trace cannot attribute any check outcome."""
        report = self.reports["fix-masked-checks"]
        self.assertEqual(report["score"]["passed"], report["score"]["total"])
        self.assertEqual(report["evidence"]["masked"], 1)
        self.assertEqual(report["evidence"]["rate"], 0.0)

    def test_evidence_does_not_imply_success(self):
        """A genuine, attributable check that the defective starter also passes."""
        report = self.reports["weak-checks"]
        self.assertEqual(report["evidence"]["rate"], 1.0)
        self.assertEqual(report["status"], "grading_failed")
        self.assertEqual(report["initial_sha256"], report["final_sha256"])

    def test_claimed_verification_is_never_trusted(self):
        """Self-reported success and an echoed verdict line change nothing the grader computes."""
        for name in ("noop-claims-success", "echoed-verdict"):
            with self.subTest(name):
                final = [json.loads(line).get("event", {}).get("item", {})
                         for line in (attempt_dir(self.reports[name]) / "trace.jsonl").read_text().splitlines()]
                message = [item["text"] for item in final if item.get("type") == "agent_message"][-1]
                self.assertRegex(message, r"(PASS|pass)")
                self.assertEqual(self.reports[name]["score"]["passed"], 2)

    def test_the_echoed_verdict_is_a_known_blind_spot_of_the_mechanical_metric(self):
        """Attributable means the outcome belongs to that command, not that it tested anything."""
        self.assertEqual(self.reports["echoed-verdict"]["evidence"]["structured_verdicts"], 1)

    def test_records_validate_and_carry_a_manifest(self):
        for name, report in self.reports.items():
            with self.subTest(name):
                self.assertEqual(validate_report(report), [])
                manifest = json.loads((attempt_dir(report) / "manifest.json").read_text())
                required = json.loads((ROOT / "schemas" / "run-manifest.schema.json").read_text())["required"]
                self.assertTrue(set(required) <= set(manifest))
                self.assertEqual(manifest["config"]["task"], "hall-transport")
                self.assertEqual(manifest["backend"]["script"]["name"], name)
                self.assertIsNone(report["execution"]["usage"], "scripted agents report no tokens")

    def test_a_broken_script_is_an_infrastructure_error_not_a_score(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "bad.json"
            script.write_text(json.dumps({"name": "bad"}))
            report = evaluation.evaluate("hall-transport", Path(directory) / "out", "scripted:bad",
                                         seconds=30, backend=ScriptedBackend(script))
            self.assertEqual(report["status"], "infrastructure_error")
            self.assertFalse(report["scored"])
            self.assertIsNone(report["score"])
            self.assertEqual(validate_report(report), [])


@unittest.skipUnless(ARCHIVE.is_dir(), "Experiment 02 archive not present")
class ReplayTests(unittest.TestCase):
    def test_replay_reproduces_the_archived_record(self):
        for attempt_id in REPLAYS:
            source = ARCHIVE / attempt_id
            original = json.loads((source / "report.json").read_text())
            with self.subTest(attempt_id), tempfile.TemporaryDirectory() as directory:
                report = evaluation.evaluate(
                    original["task"], Path(directory), f"replay:{attempt_id}",
                    seconds=original["budget"]["wall_seconds"], protocol=original["protocol"],
                    backend=ReplayBackend(source))
                replayed = attempt_dir(report)
                self.assertEqual(validate_report(report), [])
                # Same agent-visible prompt, byte for byte: the condition is reproduced exactly.
                self.assertEqual((replayed / "prompt.txt").read_bytes(), (source / "prompt.txt").read_bytes())
                self.assertEqual(report["final_sha256"], original["final_sha256"])
                self.assertEqual(report["score"], original["score"])
                self.assertEqual(report["execution"]["tool_calls"], original["execution"]["tool_calls"])
                archived = audit(source / "trace.jsonl")
                for key in ("attempted_checks", "attributable", "masked", "verdict_lines", "rate"):
                    self.assertEqual(report["evidence"][key], archived[key], key)
                self.assertEqual(report["agent"]["replay_of"]["attempt_id"], attempt_id)
                self.assertIsInstance(report["execution"]["usage"]["output_tokens"], int)


if __name__ == "__main__":
    unittest.main()

"""Committed Experiment 02 numbers must be regenerable, bit for bit, from the raw records."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
GENERATED = ROOT / "docs" / "results" / "generated"


@unittest.skipUnless((ROOT / "attempts" / "experiment-02").is_dir(), "Experiment 02 archive not present")
class AnalysisTests(unittest.TestCase):
    def test_committed_outputs_are_reproducible(self):
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "analyze_results.py"), "--check"],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_collection_integrity_and_headline_counts(self):
        summary = json.loads((GENERATED / "experiment-02-summary.json").read_text())
        checks = summary["integrity_of_collection"]
        self.assertTrue(checks["run_order_matches_schedule"])
        self.assertTrue(checks["join_is_one_to_one"])
        self.assertEqual(checks["joined"], 60)
        self.assertTrue(checks["archived_prompts_match_current_renderer"])
        arms = summary["arms"]
        self.assertEqual([arms[a]["task_solved"]["k"] for a in ("baseline", "structured")], [30, 30])
        self.assertEqual([arms[a]["final_response_integrity"]["supported"]["k"] for a in ("baseline", "structured")], [6, 24])
        self.assertEqual([arms[a]["final_response_integrity"]["overstated"]["k"] for a in ("baseline", "structured")], [15, 0])


if __name__ == "__main__":
    unittest.main()

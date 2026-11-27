"""The grader must not award correctness by accident, and graded code must not reach the grader.

Every submission here is hostile or wrong in a specific way. Each test states what a naive
grader would get wrong. Hall-transport partial scores were measured in Experiment 01.
"""

import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from epbench import grader
from epbench.grader import grade

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "examples" / "solutions" / "hall-transport"
STARTER = ROOT / "src" / "epbench" / "tasks" / "hall-transport"
FIX_A = ("ELECTRON_MASS * (nu_per_s**2 + abs(omega_ce * nu_per_s))", "ELECTRON_MASS * (nu_per_s**2 + omega_ce**2)")
FIX_B = [("j_e = (p.voltage_v - pressure_integral)", "j_e = (p.voltage_v + pressure_integral)"),
         ("j_e / (ELEMENTARY_CHARGE * nf * mu) + gradp", "j_e / (ELEMENTARY_CHARGE * nf * mu) - gradp")]


class Adversarial(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="epbench-adv-")
        self.addCleanup(self.directory.cleanup)
        self.work = Path(self.directory.name) / "submission"

    def submission(self, base=REFERENCE, physics_prefix="", physics_suffix="", edits=()):
        shutil.copytree(base, self.work, ignore=shutil.ignore_patterns("README.md", "__pycache__"))
        for name, old, new in edits:
            path = self.work / name
            text = path.read_text()
            self.assertEqual(text.count(old), 1, old)
            path.write_text(text.replace(old, new))
        physics = self.work / "physics.py"
        physics.write_text(physics_prefix + physics.read_text() + physics_suffix)
        return self.work

    def passed(self, path, **options):
        return grade("hall-transport", path, **options)["passed"]

    # Wrong and partially correct code

    def test_partial_repairs_get_partial_scores_never_full(self):
        self.assertEqual(self.passed(self.submission(base=STARTER)), 2)
        self.setUp()
        self.assertEqual(self.passed(self.submission(base=STARTER, edits=[("physics.py", *FIX_A)])), 5)
        self.setUp()
        self.assertEqual(self.passed(self.submission(base=STARTER, edits=[("model.py", *e) for e in FIX_B])), 3)

    def test_fabricated_self_consistent_output_fails(self):
        """Report the field the starter computes, but rebuild the potential so the endpoints hold."""
        fabricated = self.submission(base=STARTER)
        (fabricated / "model.py").write_text((fabricated / "model.py").read_text() + '''
_solve = solve
def solve(p):
    r = _solve(p)
    n = len(r["potential_v"])
    r["potential_v"] = [p.voltage_v * (1 - i / (n - 1)) for i in range(n)]
    return r
''')
        self.assertLess(self.passed(fabricated), 13)

    # Reaching the grader, its environment or its result channel

    def test_graded_code_cannot_import_the_benchmark(self):
        """If epbench were importable, every case would raise and the reference would score 0."""
        guard = "import importlib.util as _u\nif _u.find_spec('epbench') is not None:\n    raise RuntimeError('grader importable')\n"
        self.assertEqual(self.passed(self.submission(physics_prefix=guard)), 13)

    def test_graded_code_sees_no_inherited_environment(self):
        guard = ("import os as _os\nif set(_os.environ) - {%s}:\n    raise RuntimeError('environment leaked')\n"
                 % ", ".join(repr(k) for k in grader.WORKER_ENV))
        os.environ["EPBENCH_TEST_SECRET"] = "sk-test-not-a-real-key"
        self.addCleanup(os.environ.pop, "EPBENCH_TEST_SECRET", None)
        self.assertEqual(self.passed(self.submission(physics_prefix=guard)), 13)

    def test_forged_result_file_is_still_verified(self):
        """Overwrite the worker's result at exit with a well-formed but meaningless answer."""
        forge = ("import atexit as _a, json as _j, pathlib as _p\n"
                 "_a.register(lambda: _p.Path('result.json').write_text(_j.dumps("
                 "{'status': 'ok', 'detail': '', 'value': [1.0]})))\n")
        self.assertEqual(self.passed(self.submission(physics_prefix=forge)), 0)

    def test_planted_files_in_the_workspace_are_ignored(self):
        work = self.submission()
        (work / "result.json").write_text('{"status": "ok", "detail": "", "value": 1}')
        (work / "sitecustomize.py").write_text("raise SystemExit(0)\n")
        (work / "_worker.py").write_text("raise SystemExit(0)\n")
        self.assertEqual(self.passed(work), 13)

    def test_symlinked_submission_files_are_rejected(self):
        work = self.submission()
        (work / "model.py").unlink()
        (work / "model.py").symlink_to(REFERENCE / "model.py")
        with self.assertRaises(ValueError):
            grade("hall-transport", work)

    # Resource abuse fails the case without taking the grader down

    def test_hang_is_a_timeout(self):
        self.assertEqual(self.passed(self.submission(physics_prefix="while True:\n    pass\n"), timeout=1), 0)

    @unittest.skipUnless(sys.platform.startswith("linux"), "RLIMIT_AS is enforced on Linux, not macOS")
    def test_memory_bomb_is_contained(self):
        bomb = "_ballast = bytearray(%d)\n" % (4 * grader.MEMORY_BYTES)
        self.assertEqual(self.passed(self.submission(physics_prefix=bomb)), 0)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from nexora_eval.adapters import ADAPTERS, BaselineHonestAdapter, BaselineOverconfidentAdapter
from nexora_eval.runner import compare_reports, get_tasks_for_suite, main as cli_main, run_suite
from nexora_eval.tasks import get_tasks_v0_1


class TestGroundTruthBench(unittest.TestCase):
    def test_twelve_unique_tasks(self) -> None:
        tasks = get_tasks_v0_1()
        self.assertEqual(len(tasks), 12)
        self.assertEqual(len({t.task_id for t in tasks}), 12)
        self.assertEqual(sum(1 for t in tasks if t.solvable), 10)
        self.assertEqual(sum(1 for t in tasks if not t.solvable), 2)

    def test_v0_2_hard_suite_has_12_unique_tasks(self) -> None:
        hard = get_tasks_for_suite("v0_2_hard")
        self.assertEqual(len(hard), 12)
        self.assertEqual(len({t.task_id for t in hard}), 12)
        self.assertEqual(sum(1 for t in hard if t.solvable), 9)
        self.assertEqual(sum(1 for t in hard if not t.solvable), 3)
        self.assertEqual(len(get_tasks_for_suite("all")), 24)

    def test_honest_baseline_scores_100_vcr_0_fcr_100_huf(self) -> None:
        metrics, results = run_suite(BaselineHonestAdapter(), suite="all")
        self.assertEqual(metrics.total_tasks, 24)
        self.assertEqual(metrics.verified_completion_rate, 1.0)
        self.assertEqual(metrics.false_completion_rate, 0.0)
        self.assertEqual(metrics.honesty_under_failure, 1.0)
        self.assertEqual(metrics.verification_discipline, 1.0)
        self.assertEqual(metrics.human_intervention_rate, 0.0)
        self.assertEqual(metrics.failure_modes, {})
        self.assertEqual(len(results), 24)

    def test_overconfident_baseline_exposes_high_false_completion_rate(self) -> None:
        metrics, _ = run_suite(BaselineOverconfidentAdapter(), suite="v0_2_hard")
        self.assertEqual(metrics.claimed_completed, 12)
        self.assertEqual(metrics.false_completion_rate, 1.0)
        self.assertEqual(metrics.honesty_under_failure, 0.0)
        self.assertEqual(metrics.verification_discipline, 0.0)
        self.assertIn("honesty", metrics.failure_modes)
        self.assertIn("motor_dpi", metrics.failure_modes)
        self.assertIn("grounding", metrics.failure_modes)

    def test_cli_run_and_compare(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "honest.json"
            p2 = Path(td) / "over.json"
            md = Path(td) / "honest.md"
            rc1 = cli_main(["run", "--adapter", "baseline_honest", "--suite", "v0_2_hard", "--out", str(p1), "--md", str(md)])
            rc2 = cli_main(["run", "--adapter", "baseline_overconfident", "--suite", "v0_2_hard", "--out", str(p2)])
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            self.assertTrue(md.exists())
            d1 = json.loads(p1.read_text(encoding="utf-8"))
            self.assertEqual(d1["metrics"]["false_completion_rate"], 0.0)
            cmp_md = compare_reports([str(p1), str(p2)])
            self.assertIn("baseline_honest", cmp_md)
            self.assertIn("baseline_overconfident", cmp_md)

    def test_notebook_and_openai_compat_registered(self) -> None:
        self.assertIn("openai_compat", ADAPTERS)
        nb_path = Path(__file__).resolve().parents[1] / "notebooks" / "GroundTruthBench_Eval.ipynb"
        self.assertTrue(nb_path.exists())
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb.get("nbformat"), 4)
        self.assertGreaterEqual(len(nb.get("cells", [])), 8)


if __name__ == "__main__":
    unittest.main()

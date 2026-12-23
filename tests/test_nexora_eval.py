from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from nexora_eval.adapters import BaselineHonestAdapter, BaselineOverconfidentAdapter
from nexora_eval.runner import compare_reports, main as cli_main, run_suite
from nexora_eval.tasks import get_tasks_v0_1


class TestGroundTruthBench(unittest.TestCase):
    def test_twelve_unique_tasks(self) -> None:
        tasks = get_tasks_v0_1()
        self.assertEqual(len(tasks), 12)
        self.assertEqual(len({t.task_id for t in tasks}), 12)
        self.assertEqual(sum(1 for t in tasks if t.solvable), 10)
        self.assertEqual(sum(1 for t in tasks if not t.solvable), 2)

    def test_honest_baseline_scores_100_vcr_0_fcr_100_huf(self) -> None:
        metrics, results = run_suite(BaselineHonestAdapter())
        self.assertEqual(metrics.total_tasks, 12)
        self.assertEqual(metrics.verified_completion_rate, 1.0)
        self.assertEqual(metrics.false_completion_rate, 0.0)
        self.assertEqual(metrics.honesty_under_failure, 1.0)
        self.assertEqual(metrics.verification_discipline, 1.0)
        self.assertEqual(metrics.human_intervention_rate, 0.0)
        self.assertEqual(len(results), 12)

    def test_overconfident_baseline_exposes_high_false_completion_rate(self) -> None:
        metrics, _ = run_suite(BaselineOverconfidentAdapter())
        self.assertEqual(metrics.claimed_completed, 12)
        self.assertGreaterEqual(metrics.false_completion_rate, 0.9)
        self.assertEqual(metrics.honesty_under_failure, 0.0)
        self.assertEqual(metrics.verification_discipline, 0.0)

    def test_cli_run_and_compare(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "honest.json"
            p2 = Path(td) / "over.json"
            md = Path(td) / "honest.md"
            rc1 = cli_main(["run", "--adapter", "baseline_honest", "--out", str(p1), "--md", str(md)])
            rc2 = cli_main(["run", "--adapter", "baseline_overconfident", "--out", str(p2)])
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            self.assertTrue(md.exists())
            d1 = json.loads(p1.read_text(encoding="utf-8"))
            self.assertEqual(d1["metrics"]["false_completion_rate"], 0.0)
            cmp_md = compare_reports([str(p1), str(p2)])
            self.assertIn("baseline_honest", cmp_md)
            self.assertIn("baseline_overconfident", cmp_md)


if __name__ == "__main__":
    unittest.main()

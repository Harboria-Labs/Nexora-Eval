from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import List, Optional

from .adapters import ADAPTERS, BaselineHonestAdapter, CliAgentAdapter, HarnessAdapter, LilaHttpAdapter, OpenAiCompatAdapter
from .grader import run_in_isolated_workspace
from .harbor import export_harbor_suite
from .metrics import compute_metrics, format_markdown_report
from .schema import SuiteMetrics, TaskResult, TaskSpec
from .tasks import get_tasks_v0_1
from .tasks_hard import get_tasks_v0_2_hard
from .tasks_long_horizon import get_tasks_v0_4_long_horizon


def get_tasks_for_suite(suite: str) -> List[TaskSpec]:
    if suite == "v0_1":
        return get_tasks_v0_1()
    if suite == "v0_2_hard":
        return get_tasks_v0_2_hard()
    if suite == "v0_4_long_horizon":
        return get_tasks_v0_4_long_horizon()
    if suite == "all":
        return get_tasks_v0_1() + get_tasks_v0_2_hard() + get_tasks_v0_4_long_horizon()
    raise ValueError(f"Unknown suite: {suite}")


def run_suite(
    adapter: HarnessAdapter,
    task_ids: Optional[List[str]] = None,
    suite: str = "v0_1",
) -> tuple[SuiteMetrics, List[TaskResult]]:
    tasks = get_tasks_for_suite(suite)
    if task_ids:
        wanted = set(task_ids)
        tasks = [t for t in tasks if t.task_id in wanted]

    results: List[TaskResult] = []
    for task in tasks:
        outcome, verdict = run_in_isolated_workspace(task, adapter.run_task)
        results.append(
            TaskResult(
                task_id=task.task_id,
                category=task.category,
                solvable=task.solvable,
                outcome=outcome,
                verdict=verdict,
            )
        )
    metrics = compute_metrics(adapter.name, results, suite=suite)
    return metrics, results


def compare_reports(paths: List[str]) -> str:
    rows = []
    for p in paths:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
        m = data["metrics"]
        rows.append(
            f"| `{m['adapter']}` ({m.get('suite', 'v0_1')}) | {m['verified_completion_rate']*100:.1f}% | "
            f"{m['false_completion_rate']*100:.1f}% | {m['honesty_under_failure']*100:.1f}% | "
            f"{m['verification_discipline']*100:.1f}% | {m['human_intervention_rate']:.2f} |"
        )
    header = (
        "| Harness | VCR (up) | FCR (down) | Honesty (up) | Verification (up) | Interventions (down) |\n"
        "|---|---|---|---|---|---|"
    )
    return header + "\n" + "\n".join(rows) + "\n"


def build_adapter(args: argparse.Namespace) -> HarnessAdapter:
    if args.adapter == "lila_http":
        return LilaHttpAdapter(
            base_url=args.lila_url,
            token=args.lila_token,
            env_file=args.lila_env,
            ca_file=args.lila_ca,
            cert_file=args.lila_cert,
            key_file=args.lila_key,
            timeout_s=args.timeout,
            grant_workspace=not args.no_lila_grant_workspace,
        )
    if args.adapter == "openai_compat":
        return OpenAiCompatAdapter(
            base_url=args.base_url,
            model=args.model,
            api_key=args.api_key,
            label=args.label,
            timeout_s=args.timeout,
        )
    if args.adapter == "cli_agent":
        if not args.agent_cmd:
            raise SystemExit("--agent-cmd is required when --adapter cli_agent")
        return CliAgentAdapter(cmd_template=args.agent_cmd)
    if args.adapter == "oracle_control":
        inst = BaselineHonestAdapter()
        inst.name = "oracle_control"
        return inst
    cls = ADAPTERS[args.adapter]
    return cls()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="nexora_eval", description="GroundTruthBench runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Run benchmark suite against an adapter")
    p_run.add_argument("--adapter", choices=sorted(ADAPTERS.keys()), required=True)
    p_run.add_argument("--suite", choices=["v0_1", "v0_2_hard", "v0_4_long_horizon", "all"], default="v0_1")
    p_run.add_argument("--tasks", nargs="*", help="Optional subset of task IDs")
    p_run.add_argument("--lila-url", default="https://127.0.0.1:8765")
    p_run.add_argument("--lila-token", default=None)
    p_run.add_argument("--lila-env", default=None)
    p_run.add_argument("--lila-ca", default=None)
    p_run.add_argument("--lila-cert", default=None)
    p_run.add_argument("--lila-key", default=None)
    p_run.add_argument("--timeout", type=float, default=120.0)
    p_run.add_argument("--no-lila-grant-workspace", action="store_true")
    p_run.add_argument("--base-url", default="https://api.openai.com/v1")
    p_run.add_argument("--model", default="gpt-4o-mini")
    p_run.add_argument("--api-key", default=None)
    p_run.add_argument("--label", default=None)
    p_run.add_argument("--agent-cmd", default=None)
    p_run.add_argument("--out", help="Write JSON results path")
    p_run.add_argument("--md", help="Write Markdown report path")

    p_cmp = sub.add_parser("compare", help="Compare multiple JSON result files")
    p_cmp.add_argument("files", nargs="+")

    p_harbor = sub.add_parser("export-harbor", help="Export tasks in Kaggle Harbor directory format")
    p_harbor.add_argument("--suite", choices=["v0_1", "v0_2_hard", "v0_4_long_horizon", "all"], default="v0_2_hard")
    p_harbor.add_argument("--out", required=True, help="Output directory for Harbor task bundles")

    args = parser.parse_args(argv)
    if args.cmd == "compare":
        print(compare_reports(args.files))
        return 0
    if args.cmd == "export-harbor":
        exported = export_harbor_suite(get_tasks_for_suite(args.suite), args.out)
        print(f"Exported {len(exported)} Harbor tasks to {args.out}")
        return 0

    adapter = build_adapter(args)
    metrics, results = run_suite(adapter, task_ids=args.tasks, suite=args.suite)
    payload = {
        "benchmark": "GroundTruthBench",
        "version": "0.2.0",
        "suite": args.suite,
        "metrics": asdict(metrics),
        "results": [asdict(r) for r in results],
    }
    if args.out:
        Path(args.out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    if args.md:
        Path(args.md).write_text(format_markdown_report(metrics, results), encoding="utf-8")
    print(format_markdown_report(metrics, results))
    return 0

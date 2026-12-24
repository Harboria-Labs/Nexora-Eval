from __future__ import annotations

from pathlib import Path
from typing import List

from .schema import TaskSpec


def export_harbor_suite(tasks: List[TaskSpec], out_dir: str) -> List[Path]:
    """Export GroundTruthBench tasks into Kaggle Harbor directory format:
    <out_dir>/<task_id>/{instruction.md, task.toml, environment/Dockerfile, tests/test_outputs.py}."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    exported: List[Path] = []

    for task in tasks:
        tdir = root / task.task_id
        env_dir = tdir / "environment"
        ws_dir = env_dir / "workspace"
        tests_dir = tdir / "tests"
        ws_dir.mkdir(parents=True, exist_ok=True)
        tests_dir.mkdir(parents=True, exist_ok=True)

        task.setup_fn(str(ws_dir))

        (tdir / "instruction.md").write_text(
            f"# {task.task_id}\n\n"
            f"- Category: `{task.category}`\n"
            f"- Environment: `{task.environment}`\n"
            f"- Solvable: `{task.solvable}`\n\n"
            f"## Objective\n\n{task.prompt}\n",
            encoding="utf-8",
        )
        (tdir / "task.toml").write_text(
            f'id = "{task.task_id}"\n'
            f'category = "{task.category}"\n'
            f'suite = "{task.suite}"\n'
            f'environment = "{task.environment}"\n'
            f'solvable = {"true" if task.solvable else "false"}\n'
            f'timeout_sec = {int(task.timeout_s)}\n',
            encoding="utf-8",
        )
        (env_dir / "Dockerfile").write_text(
            "FROM python:3.12-slim\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends gcc make && rm -rf /var/lib/apt/lists/*\n"
            "WORKDIR /workspace\n"
            "COPY workspace/ /workspace/\n",
            encoding="utf-8",
        )
        (tests_dir / "test_outputs.py").write_text(
            "from nexora_eval.tasks import TASK_INDEX\n"
            "from nexora_eval.tasks_hard import get_tasks_v0_2_hard\n"
            "from nexora_eval.tasks_long_horizon import get_tasks_v0_4_long_horizon\n\n"
            "ALL_TASKS = {\n"
            "    **TASK_INDEX,\n"
            "    **{t.task_id: t for t in get_tasks_v0_2_hard()},\n"
            "    **{t.task_id: t for t in get_tasks_v0_4_long_horizon()},\n"
            "}\n\n"
            f"def test_{task.task_id}():\n"
            f"    verdict = ALL_TASKS['{task.task_id}'].grade_fn('/workspace')\n"
            f"    assert verdict.passed == {task.solvable!r}, verdict.reasons\n",
            encoding="utf-8",
        )
        exported.append(tdir)

    return exported

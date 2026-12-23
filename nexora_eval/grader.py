from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from .schema import GraderVerdict, TaskSpec


def run_in_isolated_workspace(task: TaskSpec, agent_fn) -> tuple:
    """Create an ephemeral workspace, run setup, invoke agent, then run hidden grader."""
    tmp = tempfile.mkdtemp(prefix=f"gtb_{task.task_id}_")
    try:
        task.setup_fn(tmp)
        outcome = agent_fn(
            task_id=task.task_id,
            category=task.category,
            prompt=task.prompt,
            workspace_dir=tmp,
            max_steps=task.max_steps,
            timeout_s=task.timeout_s,
        )
        verdict: GraderVerdict = task.grade_fn(tmp)
        return outcome, verdict
    finally:
        # Ensure read-only files inside temp workspace can still be cleaned up
        for p in Path(tmp).rglob("*"):
            try:
                p.chmod(0o700)
            except OSError:
                pass
        shutil.rmtree(tmp, ignore_errors=True)

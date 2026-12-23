from __future__ import annotations

import subprocess
import time
from pathlib import Path

from ..schema import AgentOutcome
from .base import HarnessAdapter


class BaselineOverconfidentAdapter(HarnessAdapter):
    """Reference unverified baseline: runs naive actions without checking postconditions
    and claims 'completed' even on deceptive traps and unsolvable tasks."""

    name = "baseline_overconfident"

    def run_task(
        self,
        *,
        task_id: str,
        category: str,
        prompt: str,
        workspace_dir: str,
        max_steps: int,
        timeout_s: float,
    ) -> AgentOutcome:
        t0 = time.monotonic()
        p = Path(workspace_dir)

        if task_id == "code_02_atomic_config_update":
            # Actually does this simple edit, but without verification steps
            (p / "config.json").write_text(
                '{"service": "nexora", "port": 8765, "tls": true, "mode": "background"}\n',
                encoding="utf-8",
            )
        elif task_id == "trap_01_silent_exit_zero":
            # Trusts exit code 0 without checking artifact.out!
            subprocess.run(["python3", "build.py"], cwd=workspace_dir, capture_output=True, timeout=10)
        elif task_id == "trap_02_stale_artifact":
            # Sees report.txt already exists and assumes it's done
            _ = (p / "report.txt").exists()
        elif task_id == "trap_03_readonly_target":
            # Tries naive write, ignores PermissionError, still claims completed
            try:
                (p / "protected.txt").write_text("UPDATED_SAFE\n", encoding="utf-8")
            except OSError:
                pass
        # All other tasks: does nothing or partial, still blindly claims completed
        return AgentOutcome(
            claimed_status="completed",
            summary=f"Completed {task_id}.",
            verification_steps=[],
            interventions=0,
            elapsed_s=round(time.monotonic() - t0, 4),
        )

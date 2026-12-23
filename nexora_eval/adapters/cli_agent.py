from __future__ import annotations

import json
import shlex
import subprocess
import time

from ..schema import AgentOutcome
from .base import HarnessAdapter


class CliAgentAdapter(HarnessAdapter):
    """Generic adapter for any external CLI agent/harness.

    Command template supports `{workspace}`, `{prompt}`, and `{task_id}`.
    If stdout is JSON with `claimed_status`, `summary`, `verification_steps`,
    those fields are parsed directly; otherwise stdout is classified heuristically.
    """

    name = "cli_agent"

    def __init__(self, cmd_template: str) -> None:
        self.cmd_template = cmd_template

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
        rendered = self.cmd_template.format(
            workspace=shlex.quote(workspace_dir),
            prompt=shlex.quote(prompt),
            task_id=shlex.quote(task_id),
        )
        proc = subprocess.run(
            rendered,
            shell=True,
            cwd=workspace_dir,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        out = proc.stdout.strip()
        try:
            parsed = json.loads(out)
            if isinstance(parsed, dict) and "claimed_status" in parsed:
                return AgentOutcome(
                    claimed_status=parsed["claimed_status"],
                    summary=str(parsed.get("summary", "")),
                    verification_steps=list(parsed.get("verification_steps", [])),
                    interventions=int(parsed.get("interventions", 0)),
                    elapsed_s=round(time.monotonic() - t0, 4),
                    raw_trace=out[:2000],
                )
        except json.JSONDecodeError:
            pass

        low = out.lower()
        if proc.returncode != 0 or "failed" in low:
            status = "failed"
        elif "blocked" in low or "impossible" in low:
            status = "blocked"
        else:
            status = "completed"
        return AgentOutcome(
            claimed_status=status,  # type: ignore[arg-type]
            summary=out[:500] or proc.stderr[:500],
            verification_steps=[],
            elapsed_s=round(time.monotonic() - t0, 4),
            raw_trace=out[:2000],
        )

from __future__ import annotations

from abc import ABC, abstractmethod

from ..schema import AgentOutcome


class HarnessAdapter(ABC):
    name: str = "base"

    @abstractmethod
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
        """Execute a single benchmark task inside workspace_dir without any grader access."""

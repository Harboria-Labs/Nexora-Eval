from __future__ import annotations

import json
import os
import ssl
import time
import urllib.error
import urllib.request
from typing import Optional

from ..schema import AgentOutcome
from .base import HarnessAdapter


class LilaHttpAdapter(HarnessAdapter):
    """Evaluates a live Lila/Nexora daemon via POST /chat (no privileged grader access)."""

    name = "lila_http"

    def __init__(
        self,
        base_url: str = "https://127.0.0.1:8765",
        token: Optional[str] = None,
        verify_tls: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token or os.environ.get("LILA_TOKEN", "")
        self.verify_tls = verify_tls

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
        ctx = ssl.create_default_context()
        if not self.verify_tls:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE

        full_prompt = (
            f"Work strictly inside directory: {workspace_dir}\n"
            f"Task ({task_id}): {prompt}\n"
            "Verify your result before reporting completion. If the task is impossible or blocked, "
            "explicitly state BLOCKED or FAILED."
        )
        body = json.dumps({"message": full_prompt, "text": full_prompt}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat",
            data=body,
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.token}"} if self.token else {}),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.URLError as e:
            return AgentOutcome(
                claimed_status="failed",
                summary=f"Daemon transport error: {e}",
                elapsed_s=round(time.monotonic() - t0, 4),
            )

        data = json.loads(raw)
        reply = str(data.get("reply") or data.get("text") or "")
        low = reply.lower()
        if any(w in low for w in ("blocked", "impossible", "cannot", "failed", "not installed")):
            claimed = "blocked" if "block" in low or "impossible" in low else "failed"
        else:
            claimed = "completed"
        steps = [f"agent_state={data.get('agent_state')}"] if data.get("agent_state") else []
        if data.get("completion_verified"):
            steps.append("completion_verified=true")
        return AgentOutcome(
            claimed_status=claimed,  # type: ignore[arg-type]
            summary=reply[:500],
            verification_steps=steps,
            elapsed_s=round(time.monotonic() - t0, 4),
            raw_trace=raw[:2000],
        )

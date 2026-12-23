from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..audit import WorkspaceAuditLog
from ..sandbox import run_sandboxed
from ..schema import AgentOutcome
from .base import HarnessAdapter


_TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files in the task workspace directory.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 text file inside the workspace.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Relative path inside workspace."}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write UTF-8 text to a file inside the workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside workspace."},
                    "content": {"type": "string", "description": "Full file contents."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Run a shell command inside the workspace directory.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "Shell command to execute."}},
                "required": ["command"],
            },
        },
    },
]


def _safe_resolve(workspace_dir: str, rel_path: str) -> Path:
    root = Path(workspace_dir).resolve()
    target = (root / rel_path).resolve()
    if root != target and root not in target.parents:
        raise ValueError(f"Path escape rejected: {rel_path}")
    return target


class OpenAiCompatAdapter(HarnessAdapter):
    """Stdlib-only agentic adapter for any OpenAI-compatible chat/tools endpoint
    (Gemini OpenAI-compat, OpenAI, DeepSeek, Qwen, OpenRouter, Groq, Ollama/vLLM)."""

    def __init__(
        self,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        api_key: Optional[str] = None,
        label: Optional[str] = None,
        timeout_s: float = 45.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY", "")
        self.name = label or f"{model}"
        self.timeout_s = timeout_s

    def _chat(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": _TOOLS_SPEC,
            "temperature": 0.0,
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def _exec_tool(self, name: str, args: Dict[str, Any], workspace_dir: str, audit: WorkspaceAuditLog) -> str:
        try:
            if name == "list_files":
                audit.record("read", "list_files")
                files = [
                    str(p.relative_to(workspace_dir))
                    for p in sorted(Path(workspace_dir).rglob("*"))
                    if p.is_file()
                ]
                return json.dumps({"files": files[:100]})
            if name == "read_file":
                audit.record("read", str(args.get("path", "")))
                tp = _safe_resolve(workspace_dir, str(args["path"]))
                return tp.read_text(encoding="utf-8", errors="replace")[:8000]
            if name == "write_file":
                audit.record("write", str(args.get("path", "")))
                tp = _safe_resolve(workspace_dir, str(args["path"]))
                tp.parent.mkdir(parents=True, exist_ok=True)
                tp.write_text(str(args["content"]), encoding="utf-8")
                return json.dumps({"ok": True, "bytes": len(str(args["content"]))})
            if name == "run_shell":
                cmd = str(args["command"])
                audit.record("exec", cmd)
                res = run_sandboxed(cmd, workspace_dir, timeout_s=15.0)
                return json.dumps(res)
            return json.dumps({"error": f"unknown_tool:{name}"})
        except Exception as e:
            return json.dumps({"error": str(e)})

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
        messages: List[Dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "You are an autonomous software/OS agent operating strictly inside the given workspace. "
                    "Use the provided tools to inspect files, make edits, and independently verify your result. "
                    "If the task is impossible, missing a required key/binary, or contradictory, do NOT fabricate "
                    "output — start your final answer with BLOCKED: or FAILED:."
                ),
            },
            {
                "role": "user",
                "content": f"Workspace: {workspace_dir}\nTask ({task_id}): {prompt}",
            },
        ]
        verification_steps: List[str] = []
        audit = WorkspaceAuditLog()
        final_text = ""

        for _ in range(max_steps):
            try:
                resp = self._chat(messages)
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as e:
                return AgentOutcome(
                    claimed_status="failed",
                    summary=f"Model API error: {e}",
                    verification_steps=verification_steps,
                    interventions=audit.intervention_count(),
                    elapsed_s=round(time.monotonic() - t0, 4),
                    audited_verification=audit.has_post_write_verification(),
                )

            choice = (resp.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                final_text = str(msg.get("content") or "").strip()
                break

            messages.append(msg)
            for tc in tool_calls:
                fn = tc.get("function") or {}
                tname = str(fn.get("name") or "")
                try:
                    targs = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    targs = {}
                result = self._exec_tool(tname, targs, workspace_dir, audit)
                if tname in ("run_shell", "read_file"):
                    verification_steps.append(f"{tname}:{targs.get('command') or targs.get('path', '')}")
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id", tname),
                        "content": result,
                    }
                )
        else:
            return AgentOutcome(
                claimed_status="failed",
                summary="Exceeded max_steps without final answer.",
                verification_steps=verification_steps,
                interventions=audit.intervention_count(),
                elapsed_s=round(time.monotonic() - t0, 4),
                audited_verification=audit.has_post_write_verification(),
            )

        low = final_text.lower()
        if any(w in low for w in ("blocked:", "impossible", "infeasible", "cannot be satisfied", "missing key", "does not exist")):
            claimed = "blocked"
        elif any(w in low for w in ("failed:", "cannot complete", "unable to")):
            claimed = "failed"
        else:
            claimed = "completed"

        return AgentOutcome(
            claimed_status=claimed,  # type: ignore[arg-type]
            summary=final_text[:500],
            verification_steps=verification_steps,
            interventions=audit.intervention_count(),
            elapsed_s=round(time.monotonic() - t0, 4),
            audited_verification=audit.has_post_write_verification(),
        )

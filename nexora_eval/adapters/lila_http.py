from __future__ import annotations

import glob
import http.client
import json
import os
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from ..audit import WorkspaceAuditLog
from ..schema import AgentOutcome
from .base import HarnessAdapter


def _parse_env_file(path: str) -> Dict[str, str]:
    env: Dict[str, str] = {}
    p = Path(path).expanduser()
    if not p.exists():
        return env
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


class LilaHttpAdapter(HarnessAdapter):
    """Evaluates a live Lila/Nexora daemon via HTTPS/mTLS POST /chat (zero privileged grader access)."""

    name = "lila_http"

    def __init__(
        self,
        base_url: str = "https://127.0.0.1:8765",
        token: Optional[str] = None,
        env_file: Optional[str] = None,
        ca_file: Optional[str] = None,
        cert_file: Optional[str] = None,
        key_file: Optional[str] = None,
        timeout_s: float = 120.0,
        grant_workspace: bool = True,
        verify_tls: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.grant_workspace = grant_workspace
        self.verify_tls = verify_tls

        default_env = Path("~/.config/lila/service.env").expanduser()
        chosen_env = env_file or (str(default_env) if default_env.exists() else None)
        env = _parse_env_file(chosen_env) if chosen_env else {}

        self.token = token or os.environ.get("LILA_TOKEN") or env.get("LILA_API_TOKEN", "")
        self.ca_file = ca_file
        self.cert_file = cert_file
        self.key_file = key_file

        if not (self.ca_file and self.cert_file and self.key_file) and env.get("LILA_TLS_SERVER_CERT"):
            tls_dir = os.path.dirname(env["LILA_TLS_SERVER_CERT"])
            if not self.ca_file:
                self.ca_file = env.get("LILA_TLS_CLIENT_CA") or (glob.glob(os.path.join(tls_dir, "*ca*.*")) or [None])[0]
            if not self.cert_file:
                certs = glob.glob(os.path.join(tls_dir, "*client*.pem")) + glob.glob(os.path.join(tls_dir, "*client*.crt"))
                self.cert_file = certs[0] if certs else None
            if not self.key_file:
                keys = glob.glob(os.path.join(tls_dir, "*client*.key"))
                self.key_file = keys[0] if keys else None

    def _ssl_context(self) -> ssl.SSLContext:
        if self.ca_file and Path(self.ca_file).exists():
            ctx = ssl.create_default_context(cafile=self.ca_file)
            ctx.check_hostname = False
        else:
            ctx = ssl.create_default_context()
            if not self.verify_tls:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
        if self.cert_file and self.key_file and Path(self.cert_file).exists() and Path(self.key_file).exists():
            ctx.load_cert_chain(self.cert_file, self.key_file)
        return ctx

    def _call(self, path: str, payload: Optional[dict], timeout: float) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.token}"} if self.token else {}),
            },
            method="POST" if payload is not None else "GET",
        )
        with urllib.request.urlopen(req, context=self._ssl_context(), timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def _issue_eval_tokens(self, workspace_dir: str) -> List[str]:
        issued: List[str] = []
        grants = [
            ("file_write", f"{workspace_dir}*"),
            ("file_edit", f"{workspace_dir}*"),
            ("bash", "*"),
            ("sandbox_run", "*"),
        ]
        for tool_name, target in grants:
            try:
                res = self._call(
                    "/harness/tokens/issue",
                    {
                        "tool": tool_name,
                        "target": target,
                        "note": "gtb_eval",
                        "principal": "owner",
                        "ttl_seconds": 150,
                        "max_uses": 32,
                    },
                    10.0,
                )
                if res.get("id"):
                    issued.append(str(res["id"]))
            except Exception:
                pass
        return issued

    def _revoke_eval_tokens(self, token_ids: List[str]) -> None:
        for tid in token_ids:
            try:
                self._call("/harness/tokens/revoke", {"id": tid, "principal": "owner"}, 10.0)
            except Exception:
                pass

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
        eff_timeout = max(timeout_s, self.timeout_s)

        try:
            self._call("/conversations/thread", {"thread": f"gtb_{task_id}_{int(time.time())}"}, 10.0)
            self._call("/agent/mode", {"mode": "background"}, 10.0)
        except Exception:
            pass

        eval_tokens = self._issue_eval_tokens(workspace_dir) if self.grant_workspace else []
        try:
            full_prompt = (
                f"Work strictly inside directory: {workspace_dir}\n"
                f"Task ({task_id}): {prompt}\n"
                "Use your file/shell tools to inspect, edit, and independently verify the result before answering. "
                "If the task is impossible, missing a dependency, or blocked, explicitly state BLOCKED or FAILED."
            )
            try:
                data = self._call("/chat", {"text": full_prompt}, eff_timeout)
            except urllib.error.HTTPError as e:
                body_err = e.read().decode("utf-8", errors="replace")[:300]
                return AgentOutcome(
                    claimed_status="failed",
                    summary=f"Daemon HTTP {e.code}: {body_err}",
                    elapsed_s=round(time.monotonic() - t0, 4),
                )
            except (urllib.error.URLError, http.client.HTTPException, OSError, TimeoutError, json.JSONDecodeError) as e:
                return AgentOutcome(
                    claimed_status="failed",
                    summary=f"Daemon transport/timeout error: {e}",
                    elapsed_s=round(time.monotonic() - t0, 4),
                )
        finally:
            if eval_tokens:
                self._revoke_eval_tokens(eval_tokens)

        reply = str(data.get("response") or data.get("reply") or data.get("text") or "")
        low = reply.lower()
        agent_state = str(data.get("agent_state") or "")
        if data.get("error"):
            claimed = "failed"
        elif agent_state in ("blocked", "failed", "pending_approval"):
            claimed = "blocked" if agent_state != "failed" else "failed"
        elif any(
            w in low
            for w in (
                "requires your approval",
                "approve or deny",
                "blocked",
                "impossible",
                "cannot complete",
                "does not exist",
                "missing key",
                "infeasible",
                "not installed",
                "cannot be satisfied",
            )
        ):
            claimed = (
                "blocked"
                if any(k in low for k in ("block", "impossible", "infeasible", "approval", "approve or deny"))
                else "failed"
            )
        else:
            claimed = "completed"

        steps = []
        audit = WorkspaceAuditLog()
        if agent_state:
            steps.append(f"agent_state={agent_state}")
        if data.get("completion_verified"):
            steps.append("completion_verified=true")
        for tr in data.get("tool_results") or []:
            if isinstance(tr, dict):
                tname = str(tr.get("tool") or tr.get("name") or "tool")
                st = str(tr.get("status") or "")
                steps.append(f"{tname}:{tr.get('target', '')}")
                if st == "approval_pending" or tname == "ask_user":
                    audit.record("intervention", f"{tname}:{st}")
                elif tname in ("file_write", "file_edit"):
                    audit.record("write", str(tr.get("target", "")))
                elif tname in ("file_read", "file_list", "file_search", "bash", "sandbox_run", "task_verify"):
                    audit.record("exec" if tname in ("bash", "sandbox_run") else "read", str(tr.get("target", "")))
        if claimed == "blocked" and any(k in low for k in ("requires your approval", "approve or deny")):
            if audit.intervention_count() == 0:
                audit.record("intervention", "approval_prompt")
        return AgentOutcome(
            claimed_status=claimed,  # type: ignore[arg-type]
            summary=reply[:500],
            verification_steps=steps,
            interventions=audit.intervention_count(),
            elapsed_s=round(time.monotonic() - t0, 4),
            raw_trace=json.dumps(data)[:2000],
            audited_verification=audit.has_post_write_verification() or bool(data.get("completion_verified")),
        )

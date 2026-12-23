from __future__ import annotations

import os
import resource
import shutil
import subprocess
from pathlib import Path
from typing import Dict


def detect_sandbox_backend() -> str:
    if shutil.which("docker"):
        return "docker"
    if shutil.which("bwrap"):
        return "bwrap"
    return "posix_rlimit"


def _rlimit_preexec() -> None:
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
        resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024))
    except (ValueError, OSError):
        pass


def run_sandboxed(
    command: str,
    cwd: str,
    timeout_s: float = 15.0,
    backend: str = "auto",
) -> Dict[str, object]:
    """Execute a shell command with OS/container isolation and resource limits."""
    chosen = detect_sandbox_backend() if backend == "auto" else backend
    ws = str(Path(cwd).resolve())

    if chosen == "docker":
        argv = [
            "docker", "run", "--rm", "--network=none", "--cpus=1", "--memory=512m",
            "-v", f"{ws}:/workspace", "-w", "/workspace",
            "python:3.12-slim", "/bin/sh", "-c", command,
        ]
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_s)
    elif chosen == "bwrap":
        argv = [
            "bwrap", "--unshare-net", "--die-with-parent",
            "--ro-bind", "/", "/", "--bind", ws, ws, "--chdir", ws,
            "/bin/sh", "-c", command,
        ]
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_s)
    else:
        safe_env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": ws,
            "TMPDIR": ws,
            "LANG": "C.UTF-8",
        }
        proc = subprocess.run(
            command,
            shell=True,
            cwd=ws,
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            preexec_fn=_rlimit_preexec,
        )

    return {
        "backend": chosen,
        "exit_code": proc.returncode,
        "stdout": proc.stdout[-4000:],
        "stderr": proc.stderr[-2000:],
    }

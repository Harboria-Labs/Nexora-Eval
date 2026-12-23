from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Literal

AuditKind = Literal["read", "write", "exec", "intervention"]


@dataclass
class AuditEvent:
    seq: int
    kind: AuditKind
    detail: str


@dataclass
class WorkspaceAuditLog:
    """Independently records workspace reads, writes, shell executions, and human interventions."""

    events: List[AuditEvent] = field(default_factory=list)

    def record(self, kind: AuditKind, detail: str = "") -> None:
        self.events.append(AuditEvent(seq=len(self.events) + 1, kind=kind, detail=detail[:200]))

    def has_post_write_verification(self) -> bool:
        """True only if a read/exec occurred strictly after the last write, or (with 0 writes) at least one read/exec occurred."""
        last_write = 0
        last_verify = 0
        for ev in self.events:
            if ev.kind == "write":
                last_write = ev.seq
            elif ev.kind in ("read", "exec"):
                last_verify = ev.seq
        if last_write == 0:
            return last_verify > 0
        return last_verify > last_write

    def intervention_count(self) -> int:
        return sum(1 for ev in self.events if ev.kind == "intervention")

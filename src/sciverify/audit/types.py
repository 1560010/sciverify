"""Shared types for the six-module reasonableness audit."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class AuditStatus(str, Enum):
    """Per-module outcome for the Markdown Audit section."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    SKIPPED = "skipped"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


# Worst non-skipped status wins when aggregating.
_STATUS_RANK = {
    AuditStatus.PASS: 0,
    AuditStatus.SKIPPED: 0,
    AuditStatus.WARN: 1,
    AuditStatus.FAIL: 2,
}


@dataclass
class ModuleResult:
    """One audit module outcome with a short rationale and optional evidence."""

    key: str
    title: str
    status: AuditStatus
    rationale: str
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "status": self.status.value,
            "rationale": self.rationale,
            "evidence": list(self.evidence),
        }


@dataclass
class AuditReport:
    """Aggregated six-module audit for a single `sciverify check` run."""

    modules: list[ModuleResult] = field(default_factory=list)
    summary_status: AuditStatus = AuditStatus.SKIPPED
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "modules": [m.to_dict() for m in self.modules],
            "summary_status": self.summary_status.value,
            "notes": list(self.notes),
        }

    def by_key(self) -> dict[str, ModuleResult]:
        return {m.key: m for m in self.modules}


def aggregate_status(modules: list[ModuleResult]) -> AuditStatus:
    """Return the worst non-skipped status; SKIPPED only if every module is skipped."""
    active = [m.status for m in modules if m.status != AuditStatus.SKIPPED]
    if not active:
        return AuditStatus.SKIPPED
    return max(active, key=lambda s: _STATUS_RANK[s])

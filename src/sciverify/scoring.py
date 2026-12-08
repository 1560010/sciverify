"""Headline score (得分) driven primarily by data / number-fraud signals."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Any

from sciverify.audit.types import AuditReport, AuditStatus, ModuleResult

logger = logging.getLogger(__name__)

_STATUS_SCORE = {
    AuditStatus.PASS: 92.0,
    AuditStatus.WARN: 62.0,
    AuditStatus.FAIL: 28.0,
    AuditStatus.SKIPPED: 55.0,
}


@dataclass
class CheckScore:
    """User-facing scores. ``score`` is the headline and equals ``data_score``."""

    score: float
    data_score: float
    method_score: float
    label_zh: str = "得分"
    label_en: str = "score"
    data_note: str = ""
    method_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _status_base(status: AuditStatus) -> float:
    return _STATUS_SCORE.get(status, 50.0)


def _refine_from_number_relations(nr: ModuleResult | None, base: float) -> tuple[float, str]:
    """Adjust data score using 文内数字关系 evidence density."""
    if nr is None:
        return base, "无文内数字关系模块；得分偏保守。"

    fails = sum(1 for e in nr.evidence if e.startswith("[fail]"))
    warns = sum(1 for e in nr.evidence if e.startswith("[warn]"))
    fraudish = sum(
        1
        for e in nr.evidence
        if any(
            k in e
            for k in (
                "duplicate_row",
                "column_correlation",
                "duplicated_pattern",
                "impossible_pct",
                "round_number_cluster",
                "table_column_sum",
                "percent_of",
                "sum_equation",
                "diff_equation",
            )
        )
        and (e.startswith("[fail]") or e.startswith("[warn]"))
    )

    score = base
    score -= min(40.0, fails * 12.0)
    score -= min(20.0, warns * 4.0)
    if fraudish:
        score -= min(15.0, fraudish * 3.0)
    score = max(0.0, min(100.0, round(score, 1)))

    note = (
        f"数据得分主要反映文内数字造假嫌疑信号（status={nr.status.value}, "
        f"fail={fails}, warn={warns}）。"
    )
    return score, note


def compute_scores(audit: AuditReport) -> CheckScore:
    """Headline score ≈ data score; method is a secondary sub-score only."""
    by = audit.by_key()
    data = by.get("data")
    method = by.get("method")
    nr = by.get("number_relations")

    data_base = _status_base(data.status if data else AuditStatus.SKIPPED)
    # Prefer NR-driven refinement when NR ran; data module already folds NR status.
    data_score, data_note = _refine_from_number_relations(nr, data_base)
    if data and data.status == AuditStatus.FAIL and data_score > 40:
        data_score = min(data_score, 35.0)
        data_note += " 数据模块为失败，已压低得分。"

    method_score = _status_base(method.status if method else AuditStatus.SKIPPED)
    method_note = (
        f"方法合理性子分（status={(method.status.value if method else 'skipped')}）；"
        "不覆盖数据得分。"
    )

    result = CheckScore(
        score=data_score,
        data_score=data_score,
        method_score=round(method_score, 1),
        data_note=data_note,
        method_note=method_note,
    )
    logger.info(
        "Scores headline=%.1f data=%.1f method=%.1f",
        result.score,
        result.data_score,
        result.method_score,
    )
    return result

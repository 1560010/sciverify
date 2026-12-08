"""Tests for headline 得分 / data-focused scoring."""

from __future__ import annotations

from sciverify.audit.types import AuditReport, AuditStatus, ModuleResult
from sciverify.scoring import compute_scores


def _audit(*modules: ModuleResult) -> AuditReport:
    return AuditReport(modules=list(modules), summary_status=AuditStatus.WARN)


def test_headline_score_equals_data_score() -> None:
    audit = _audit(
        ModuleResult("data", "数据", AuditStatus.WARN, "suspicious"),
        ModuleResult("method", "方法", AuditStatus.PASS, "ok"),
        ModuleResult(
            "number_relations",
            "文内数字关系",
            AuditStatus.WARN,
            "dup",
            evidence=["[warn] duplicate_row: copy", "[pass] sum_equation: ok"],
        ),
    )
    scores = compute_scores(audit)
    assert scores.score == scores.data_score
    assert scores.label_zh == "得分"
    assert scores.label_en == "score"
    assert scores.method_score > scores.data_score  # method pass should not dominate
    assert "造假" in scores.data_note or "数字" in scores.data_note


def test_fail_number_relations_lowers_score() -> None:
    soft = compute_scores(
        _audit(
            ModuleResult("data", "数据", AuditStatus.PASS, "ok"),
            ModuleResult("method", "方法", AuditStatus.PASS, "ok"),
            ModuleResult("number_relations", "文内数字关系", AuditStatus.PASS, "ok", evidence=[]),
        )
    )
    hard = compute_scores(
        _audit(
            ModuleResult("data", "数据", AuditStatus.FAIL, "bad"),
            ModuleResult("method", "方法", AuditStatus.PASS, "ok"),
            ModuleResult(
                "number_relations",
                "文内数字关系",
                AuditStatus.FAIL,
                "bad",
                evidence=[
                    "[fail] sum_equation: 1+1=3",
                    "[fail] duplicate_row: copy",
                    "[fail] impossible_pct: 150%",
                ],
            ),
        )
    )
    assert hard.score < soft.score
    assert hard.score <= 35.0

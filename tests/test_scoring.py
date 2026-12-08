"""Tests for headline 得分 from number-relations findings."""

from __future__ import annotations

from sciverify.audit.types import AuditReport, AuditStatus, ModuleResult
from sciverify.scoring import compute_scores


def _audit(*modules: ModuleResult) -> AuditReport:
    return AuditReport(modules=list(modules), summary_status=AuditStatus.WARN)


def test_score_from_number_relations() -> None:
    soft = compute_scores(
        _audit(
            ModuleResult(
                "number_relations",
                "文内数字关系",
                AuditStatus.PASS,
                "ok",
                evidence=["[pass] sum_equation: ok"],
            ),
        )
    )
    hard = compute_scores(
        _audit(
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
    assert soft.label_zh == "得分"
    assert soft.label_en == "score"
    assert hard.score < soft.score
    assert hard.score <= 35.0
    assert "数字" in hard.note


def test_warn_findings_lower_score() -> None:
    clean = compute_scores(
        _audit(
            ModuleResult("number_relations", "文内数字关系", AuditStatus.PASS, "ok", evidence=[]),
        )
    )
    warn = compute_scores(
        _audit(
            ModuleResult(
                "number_relations",
                "文内数字关系",
                AuditStatus.WARN,
                "dup",
                evidence=["[warn] duplicate_row: copy", "[warn] column_correlation: r≈1"],
            ),
        )
    )
    assert warn.score < clean.score

"""Orchestrate the default numbers-focused reasonableness audit.

Default modules: 数据 (Data), 方法 (Method), 文内数字关系 (number_relations).
Results / Conclusion / Robustness / Code reproduce stay implemented but are
not run on the default `sciverify check` / web path unless opted in later.

Headline score (得分) is computed separately and is driven mainly by Data /
number-relation fraud signals.
"""

from __future__ import annotations

import logging

from sciverify.audit.modules import audit_data, audit_method
from sciverify.audit.number_relations import audit_number_relations
from sciverify.audit.types import AuditReport, aggregate_status
from sciverify.evidence.transparency import TransparencyResult
from sciverify.parser.pdf_parser import PaperParse
from sciverify.reproduce.runner import ReproduceResult

logger = logging.getLogger(__name__)

# Default audit keys for the numbers-focused path (stable order).
DEFAULT_AUDIT_KEYS = ("data", "method", "number_relations")


def run_audit(
    paper: PaperParse,
    transparency: TransparencyResult,
    reproduce: ReproduceResult | None = None,
) -> AuditReport:
    """Run the default heuristic audit modules and aggregate a summary status.

    ``reproduce`` is accepted for API compatibility with the check pipeline but
    is unused on the default numbers-focused path (no Code reproduce / Results
    modules). Data status is informed by 文内数字关系 findings.
    """
    del reproduce  # unused on default path; kept for caller compatibility
    number_relations = audit_number_relations(paper)
    modules = [
        audit_data(paper, transparency, number_relations=number_relations),
        audit_method(paper, transparency),
        number_relations,
    ]
    summary = aggregate_status(modules)
    notes = [
        "启发式 MVP — 默认仅跑数字相关路径（数据 / 方法 / 文内数字关系）。",
        "Headline 得分 mainly reflects data / number-fraud suspicion (not transparency).",
        "Statuses: pass / warn / fail / skipped.",
        "文内数字关系 checks internal ratios/sums/%/R²–β–p and fabrication heuristics "
        "(duplicate rows, column correlation, impossible %); no external ground truth.",
        "非默认模块（结果 / 结论 / 稳健性 / 代码复现）未纳入本次报告。",
    ]
    report = AuditReport(modules=modules, summary_status=summary, notes=notes)
    logger.info(
        "Audit summary=%s modules=%s",
        summary.value,
        {m.key: m.status.value for m in modules},
    )
    return report

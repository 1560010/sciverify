"""Orchestrate the default number-relations audit.

Default path runs only 文内数字关系 (number_relations). Other modules remain
importable but are not called from `sciverify check` / the web UI.
"""

from __future__ import annotations

import logging
from typing import Any

from sciverify.audit.number_relations import audit_number_relations
from sciverify.audit.types import AuditReport, aggregate_status
from sciverify.parser.pdf_parser import PaperParse

logger = logging.getLogger(__name__)

# Default audit keys for the minimal number-check path (stable order).
DEFAULT_AUDIT_KEYS = ("number_relations",)


def run_audit(
    paper: PaperParse,
    transparency: Any = None,
    reproduce: Any = None,
) -> AuditReport:
    """Run the number-relations module only.

    ``transparency`` / ``reproduce`` are accepted for API compatibility with
    older callers but are unused on the default path.
    """
    del transparency, reproduce
    number_relations = audit_number_relations(paper)
    modules = [number_relations]
    summary = aggregate_status(modules)
    notes = [
        "启发式 MVP — 默认仅检查文内数字关系（比率 / 差值 / 表格列相关 / 重复模式等）。",
        "Statuses: pass / warn / fail / skipped.",
        "无外部真值；仅检查论文内部数字一致性与可疑模式。",
    ]
    report = AuditReport(modules=modules, summary_status=summary, notes=notes)
    logger.info(
        "Audit summary=%s modules=%s",
        summary.value,
        {m.key: m.status.value for m in modules},
    )
    return report

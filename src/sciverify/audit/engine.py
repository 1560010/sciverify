"""Orchestrate the reasonableness audit (six modules + internal number relations)."""

from __future__ import annotations

import logging

from sciverify.audit.modules import (
    audit_code_reproduce,
    audit_conclusion,
    audit_data,
    audit_method,
    audit_results,
    audit_robustness,
)
from sciverify.audit.number_relations import audit_number_relations
from sciverify.audit.types import AuditReport, aggregate_status
from sciverify.evidence.transparency import TransparencyResult
from sciverify.parser.pdf_parser import PaperParse
from sciverify.reproduce.runner import ReproduceResult

logger = logging.getLogger(__name__)


def run_audit(
    paper: PaperParse,
    transparency: TransparencyResult,
    reproduce: ReproduceResult,
) -> AuditReport:
    """Run heuristic audit modules and aggregate a summary status."""
    modules = [
        audit_data(paper, transparency),
        audit_method(paper, transparency),
        audit_code_reproduce(reproduce, paper),
        audit_results(paper, reproduce),
        audit_conclusion(paper, transparency),
        audit_robustness(paper),
        # Practical credibility path without external reference datasets.
        audit_number_relations(paper),
    ]
    summary = aggregate_status(modules)
    notes = [
        "Heuristic MVP — no LLM/API keys required.",
        "Statuses: pass / warn / fail / skipped.",
        "文内数字关系 checks internal ratios/sums/%/R²–β–p consistency only (no external ground truth).",
    ]
    report = AuditReport(modules=modules, summary_status=summary, notes=notes)
    logger.info(
        "Audit summary=%s modules=%s",
        summary.value,
        {m.key: m.status.value for m in modules},
    )
    return report

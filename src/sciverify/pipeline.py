"""Shared `sciverify check` pipeline used by the CLI and web UI.

Minimal path: parse PDF → 文内数字关系 → score → Markdown report.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sciverify.audit import run_audit
from sciverify.audit.types import AuditReport
from sciverify.parser import parse_pdf
from sciverify.parser.pdf_parser import PaperParse
from sciverify.report.markdown import render_markdown_report, write_report
from sciverify.scoring import CheckScore, compute_scores

logger = logging.getLogger(__name__)


@dataclass
class CheckResult:
    """Structured outcome of one number-relations check run."""

    paper: PaperParse
    audit: AuditReport
    scores: CheckScore
    markdown: str
    pdf_path: Path
    report_path: Path | None = None
    json_path: Path | None = None
    source_label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "paper": self.paper.to_dict(),
            "audit": self.audit.to_dict(),
            "scores": self.scores.to_dict(),
            "score": self.scores.score,
            "report_path": str(self.report_path) if self.report_path else None,
            "json_path": str(self.json_path) if self.json_path else None,
            "pdf_path": str(self.pdf_path),
            "source_label": self.source_label,
        }


def run_check(
    pdf: str | Path,
    *,
    out_path: str | Path | None = None,
    json_out: str | Path | None = None,
    # Kept for call-site compatibility; ignored on the minimal path.
    repo_url: str | None = None,
    timeout: int = 180,
    attempt_reproduce: bool = False,
) -> CheckResult:
    """Parse a local PDF and run only 文内数字关系 checks."""
    del repo_url, timeout, attempt_reproduce

    source = str(pdf)
    pdf_path = Path(source)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    logger.info("Starting number-relations check on %s", pdf_path)
    paper = parse_pdf(pdf_path)
    audit = run_audit(paper)
    scores = compute_scores(audit)
    markdown = render_markdown_report(
        paper,
        pdf_path=pdf_path,
        audit=audit,
        scores=scores,
    )

    report_path: Path | None = None
    if out_path is not None:
        destination = Path(out_path)
        write_report(markdown, destination)
        report_path = destination

    result = CheckResult(
        paper=paper,
        audit=audit,
        scores=scores,
        markdown=markdown,
        pdf_path=pdf_path,
        report_path=report_path,
        source_label=pdf_path.name,
    )

    if json_out is not None:
        json_path = Path(json_out)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        payload = result.to_dict()
        payload["report_path"] = str(report_path) if report_path else None
        json_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        logger.info("Wrote JSON to %s", json_path)
        result.json_path = json_path

    return result

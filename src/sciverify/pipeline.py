"""Shared `sciverify check` pipeline used by the CLI and web UI."""

from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sciverify.audit import run_audit
from sciverify.audit.types import AuditReport
from sciverify.evidence import check_transparency
from sciverify.evidence.transparency import TransparencyResult
from sciverify.parser import parse_pdf
from sciverify.parser.pdf_parser import PaperParse
from sciverify.report.markdown import render_markdown_report, write_report
from sciverify.reproduce import reproduce_repo
from sciverify.reproduce.runner import ReproduceResult
from sciverify.resolve import looks_like_doi_or_url, resolve_paper_to_pdf
from sciverify.scoring import CheckScore, compute_scores

logger = logging.getLogger(__name__)


@dataclass
class CheckResult:
    """Structured outcome of one check run."""

    paper: PaperParse
    transparency: TransparencyResult
    reproduce: ReproduceResult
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
            "transparency": self.transparency.to_dict(),
            "reproduce": self.reproduce.to_dict(),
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
    repo_url: str | None = None,
    out_path: str | Path | None = None,
    json_out: str | Path | None = None,
    timeout: int = 180,
    attempt_reproduce: bool = True,
) -> CheckResult:
    """Parse PDF → evidence → optional reproduce → audit → scores → Markdown report.

    ``pdf`` may be a local PDF path, or a DOI / paper webpage / PDF URL (resolved
    to a temporary PDF when needed).
    """
    source = str(pdf)
    source_path = Path(source)
    tmp_dir: tempfile.TemporaryDirectory[str] | None = None
    source_label = source

    try:
        if source_path.is_file():
            pdf_path = source_path
        elif looks_like_doi_or_url(source):
            tmp_dir = tempfile.TemporaryDirectory(prefix="sciverify-resolve-")
            pdf_path = Path(tmp_dir.name) / "paper.pdf"
            resolve_paper_to_pdf(source, pdf_path)
            source_label = source
        else:
            raise FileNotFoundError(f"PDF not found: {source_path}")

        logger.info("Starting check on %s", pdf_path)
        paper = parse_pdf(pdf_path)
        transparency = check_transparency(paper)

        effective_repo = repo_url if attempt_reproduce else None
        if effective_repo:
            logger.info("Reproduce target from --repo: %s", effective_repo)
        elif paper.code_links:
            logger.info(
                "Code link(s) found in PDF (not auto-run): %s",
                ", ".join(paper.code_links[:3]),
            )

        if attempt_reproduce:
            reproduce = reproduce_repo(effective_repo, timeout=timeout)
        else:
            reproduce = reproduce_repo(None, timeout=timeout)

        audit = run_audit(paper, transparency, reproduce)
        scores = compute_scores(audit)
        markdown = render_markdown_report(
            paper,
            transparency,
            reproduce,
            pdf_path=pdf_path,
            audit=audit,
            scores=scores,
        )

        report_path: Path | None = None
        if out_path is not None:
            destination = Path(out_path)
            write_report(markdown, destination)
            report_path = destination

        json_path: Path | None = None
        result = CheckResult(
            paper=paper,
            transparency=transparency,
            reproduce=reproduce,
            audit=audit,
            scores=scores,
            markdown=markdown,
            pdf_path=pdf_path,
            report_path=report_path,
            source_label=source_label,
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
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()

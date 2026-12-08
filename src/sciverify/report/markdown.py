"""Render a Markdown credibility/reproducibility report via Jinja2."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from sciverify.audit.types import AuditReport
from sciverify.evidence.transparency import TransparencyResult
from sciverify.parser.pdf_parser import PaperParse
from sciverify.reproduce.runner import ReproduceResult
from sciverify.scoring import CheckScore

logger = logging.getLogger(__name__)

_TEMPLATE_DIR = Path(__file__).parent / "templates"


def render_markdown_report(
    paper: PaperParse,
    transparency: TransparencyResult,
    reproduce: ReproduceResult,
    *,
    pdf_path: str | Path,
    audit: AuditReport | None = None,
    scores: CheckScore | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    """Fill the Markdown template and return the report string."""
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(enabled_extensions=()),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("report.md.j2")
    context = {
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "pdf_path": str(pdf_path),
        "paper": paper,
        "transparency": transparency,
        "reproduce": reproduce,
        "audit": audit,
        "scores": scores,
        "extra": extra or {},
    }
    report = template.render(**context)
    logger.info("Rendered Markdown report (%d chars)", len(report))
    return report


def write_report(report: str, out_path: str | Path) -> Path:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    logger.info("Wrote report to %s", path)
    return path

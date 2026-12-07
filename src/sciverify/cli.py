"""SciVerify CLI: `sciverify check paper.pdf --repo https://github.com/...`"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import click

from sciverify import __version__
from sciverify.audit import run_audit
from sciverify.evidence import check_transparency
from sciverify.parser import parse_pdf
from sciverify.report.markdown import render_markdown_report, write_report
from sciverify.reproduce import reproduce_repo

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format=LOG_FORMAT)


@click.group()
@click.version_option(__version__, prog_name="sciverify")
def main() -> None:
    """Credibility and reproducibility checks for scientific papers."""


@main.command("check")
@click.argument("pdf", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--repo", "repo_url", default=None, help="GitHub/git HTTPS URL to clone and run.")
@click.option(
    "--out",
    "out_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Write Markdown report to this path (default: <pdf>.sciverify.md).",
)
@click.option("--json-out", "json_out", type=click.Path(path_type=Path), default=None, help="Also write structured JSON.")
@click.option("--timeout", default=180, show_default=True, help="Seconds for clone/install/run.")
@click.option("-v", "--verbose", is_flag=True, help="Debug logging.")
def check_cmd(
    pdf: Path,
    repo_url: str | None,
    out_path: Path | None,
    json_out: Path | None,
    timeout: int,
    verbose: bool,
) -> None:
    """Parse PDF, score transparency, audit reasonableness, optionally reproduce, write a report."""
    _setup_logging(verbose)
    log = logging.getLogger("sciverify.cli")

    log.info("Starting check on %s", pdf)
    paper = parse_pdf(pdf)
    transparency = check_transparency(paper)

    # Only auto-run when user passed --repo. PDF code links are reported but not executed.
    effective_repo = repo_url
    if effective_repo:
        log.info("Reproduce target from --repo: %s", effective_repo)
    elif paper.code_links:
        log.info("Code link(s) found in PDF (not auto-run): %s", ", ".join(paper.code_links[:3]))

    reproduce = reproduce_repo(effective_repo, timeout=timeout)
    audit = run_audit(paper, transparency, reproduce)

    report = render_markdown_report(paper, transparency, reproduce, pdf_path=pdf, audit=audit)
    destination = out_path or pdf.with_suffix(pdf.suffix + ".sciverify.md")
    write_report(report, destination)

    if json_out:
        payload = {
            "paper": paper.to_dict(),
            "transparency": transparency.to_dict(),
            "reproduce": reproduce.to_dict(),
            "audit": audit.to_dict(),
            "report_path": str(destination),
        }
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("Wrote JSON to %s", json_out)

    click.echo(f"Transparency score: {transparency.score}/100")
    click.echo(f"Audit summary: {audit.summary_status}")
    click.echo(f"Reproduce: attempted={reproduce.attempted} success={reproduce.success} backend={reproduce.backend}")
    click.echo(f"Report: {destination}")

    # Non-zero only when user explicitly asked to reproduce and clone failed.
    if repo_url and reproduce.attempted and reproduce.error == "git clone failed":
        sys.exit(2)


if __name__ == "__main__":
    main()

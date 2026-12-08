"""SciVerify CLI: `sciverify check paper.pdf`"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import click

from sciverify import __version__
from sciverify.pipeline import run_check

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format=LOG_FORMAT)


@click.group()
@click.version_option(__version__, prog_name="sciverify")
def main() -> None:
    """Check in-paper numeric relations for scientific PDFs."""


@main.command("check")
@click.argument("paper", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--out",
    "out_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Write Markdown report to this path (default: <stem>.sciverify.md).",
)
@click.option("--json-out", "json_out", type=click.Path(path_type=Path), default=None, help="Also write structured JSON.")
@click.option("-v", "--verbose", is_flag=True, help="Debug logging.")
def check_cmd(
    paper: Path,
    out_path: Path | None,
    json_out: Path | None,
    verbose: bool,
) -> None:
    """Parse a local PDF and check 文内数字关系 (ratios, tables, correlations)."""
    _setup_logging(verbose)

    destination = out_path if out_path is not None else paper.with_suffix(paper.suffix + ".sciverify.md")

    try:
        result = run_check(
            paper,
            out_path=destination,
            json_out=json_out,
        )
    except FileNotFoundError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)

    click.echo(f"得分 / score: {result.scores.score}/100")
    click.echo(f"Audit summary: {result.audit.summary_status}")
    nr = result.audit.by_key().get("number_relations")
    if nr:
        click.echo(f"文内数字关系: {nr.status.value} — {nr.rationale}")
    click.echo(f"Report: {destination}")


if __name__ == "__main__":
    main()

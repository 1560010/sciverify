"""SciVerify CLI: `sciverify check paper.pdf --repo https://github.com/...`"""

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

    destination = out_path or pdf.with_suffix(pdf.suffix + ".sciverify.md")
    result = run_check(
        pdf,
        repo_url=repo_url,
        out_path=destination,
        json_out=json_out,
        timeout=timeout,
    )

    click.echo(f"Transparency score: {result.transparency.score}/100")
    click.echo(f"Audit summary: {result.audit.summary_status}")
    click.echo(
        f"Reproduce: attempted={result.reproduce.attempted} "
        f"success={result.reproduce.success} backend={result.reproduce.backend}"
    )
    click.echo(f"Report: {destination}")

    # Non-zero only when user explicitly asked to reproduce and clone failed.
    if repo_url and result.reproduce.attempted and result.reproduce.error == "git clone failed":
        sys.exit(2)


if __name__ == "__main__":
    main()

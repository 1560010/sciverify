"""SciVerify CLI: `sciverify check paper.pdf|DOI|URL --repo https://github.com/...`"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import click

from sciverify import __version__
from sciverify.pipeline import run_check
from sciverify.resolve import ResolveError

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format=LOG_FORMAT)


@click.group()
@click.version_option(__version__, prog_name="sciverify")
def main() -> None:
    """Credibility checks for scientific papers (data / method / number relations)."""


@main.command("check")
@click.argument("paper", type=str)
@click.option("--repo", "repo_url", default=None, help="GitHub/git HTTPS URL to clone and run.")
@click.option(
    "--out",
    "out_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Write Markdown report to this path (default: <stem>.sciverify.md).",
)
@click.option("--json-out", "json_out", type=click.Path(path_type=Path), default=None, help="Also write structured JSON.")
@click.option("--timeout", default=180, show_default=True, help="Seconds for clone/install/run.")
@click.option("-v", "--verbose", is_flag=True, help="Debug logging.")
def check_cmd(
    paper: str,
    repo_url: str | None,
    out_path: Path | None,
    json_out: Path | None,
    timeout: int,
    verbose: bool,
) -> None:
    """Parse a local PDF, DOI, or paper URL; score data fraud signals; write a report."""
    _setup_logging(verbose)

    local = Path(paper)
    if out_path is not None:
        destination = out_path
    elif local.is_file():
        destination = local.with_suffix(local.suffix + ".sciverify.md")
    else:
        destination = Path("sciverify-report.md")

    try:
        result = run_check(
            paper,
            repo_url=repo_url,
            out_path=destination,
            json_out=json_out,
            timeout=timeout,
        )
    except ResolveError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)
    except FileNotFoundError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)

    click.echo(f"得分 / score: {result.scores.score}/100 (data={result.scores.data_score}, method={result.scores.method_score})")
    click.echo(f"Audit summary: {result.audit.summary_status}")
    if result.reproduce.attempted:
        click.echo(
            f"Reproduce: attempted={result.reproduce.attempted} "
            f"success={result.reproduce.success} backend={result.reproduce.backend}"
        )
    click.echo(f"Report: {destination}")

    if repo_url and result.reproduce.attempted and result.reproduce.error == "git clone failed":
        sys.exit(2)


if __name__ == "__main__":
    main()

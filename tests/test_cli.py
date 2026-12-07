from pathlib import Path

from click.testing import CliRunner

from sciverify.cli import main

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_check_cli_writes_report(tmp_path: Path) -> None:
    out = tmp_path / "report.md"
    json_out = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(
        main,
        ["check", str(FIXTURE), "--out", str(out), "--json-out", str(json_out)],
    )
    assert result.exit_code == 0, result.output
    assert out.is_file()
    assert "Transparency score" in out.read_text(encoding="utf-8")
    assert json_out.is_file()
    assert "Transparency score" in result.output

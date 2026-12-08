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
    report_text = out.read_text(encoding="utf-8")
    assert "Score (得分)" in report_text
    assert "Transparency score" not in report_text
    assert "数据" in report_text
    assert json_out.is_file()
    import json

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert "audit" in payload
    assert "scores" in payload
    assert payload["score"] == payload["scores"]["data_score"]
    keys = [m["key"] for m in payload["audit"]["modules"]]
    assert keys == ["data", "method", "number_relations"]
    titles = [m["title"] for m in payload["audit"]["modules"]]
    assert titles == ["数据", "方法", "文内数字关系"]
    assert "文内数字关系" in report_text
    assert "Robustness" not in report_text
    assert "Code reproduce" not in report_text
    assert "得分" in result.output or "score" in result.output.lower()
    assert "Audit summary" in result.output

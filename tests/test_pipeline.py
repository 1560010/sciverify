"""Shared check pipeline used by CLI and web."""

from __future__ import annotations

from pathlib import Path

from sciverify.pipeline import run_check

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_run_check_returns_audit_and_markdown(tmp_path: Path) -> None:
    out = tmp_path / "out.md"
    json_out = tmp_path / "out.json"
    result = run_check(FIXTURE, out_path=out, json_out=json_out)
    assert result.scores.score == result.scores.data_score
    assert [m.key for m in result.audit.modules] == ["data", "method", "number_relations"]
    assert {m.title for m in result.audit.modules} == {"数据", "方法", "文内数字关系"}
    assert "Score (得分)" in result.markdown
    assert "Transparency score" not in result.markdown
    assert "数据" in result.markdown
    assert out.is_file()
    assert json_out.is_file()

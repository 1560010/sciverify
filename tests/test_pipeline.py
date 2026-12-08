"""Shared check pipeline used by CLI and web."""

from __future__ import annotations

from pathlib import Path

from sciverify.pipeline import run_check

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_run_check_number_relations_only(tmp_path: Path) -> None:
    out = tmp_path / "out.md"
    json_out = tmp_path / "out.json"
    result = run_check(FIXTURE, out_path=out, json_out=json_out)
    assert [m.key for m in result.audit.modules] == ["number_relations"]
    assert result.audit.modules[0].title == "文内数字关系"
    assert "Score (得分)" in result.markdown
    assert "Transparency score" not in result.markdown
    assert "文内数字关系" in result.markdown
    assert "transparency" not in result.to_dict()
    assert "reproduce" not in result.to_dict()
    assert out.is_file()
    assert json_out.is_file()


def test_run_check_missing_pdf_raises() -> None:
    try:
        run_check("/tmp/does-not-exist-sciverify.pdf")
        assert False, "expected FileNotFoundError"
    except FileNotFoundError:
        pass

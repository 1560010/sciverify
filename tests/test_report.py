from pathlib import Path

from sciverify.audit import run_audit
from sciverify.evidence import check_transparency
from sciverify.parser import parse_pdf
from sciverify.report import render_markdown_report
from sciverify.reproduce.runner import ReproduceResult

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_render_markdown_contains_score() -> None:
    from sciverify.scoring import compute_scores

    paper = parse_pdf(FIXTURE)
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped", notes=["n/a"])
    audit = run_audit(paper, transparency, reproduce)
    scores = compute_scores(audit)
    md = render_markdown_report(
        paper, transparency, reproduce, pdf_path=FIXTURE, audit=audit, scores=scores
    )
    assert "Score (得分)" in md
    assert "Transparency score" not in md
    assert str(scores.score) in md or f"{scores.score}" in md
    assert "SciVerify Report" in md
    assert "数据" in md
    assert "方法" in md
    assert "文内数字关系" in md
    assert "Code reproduce" not in md
    assert "Robustness" not in md
    assert "Conclusion" not in md

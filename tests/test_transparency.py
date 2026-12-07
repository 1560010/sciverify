from pathlib import Path

from sciverify.evidence import check_transparency
from sciverify.parser import parse_pdf

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_transparency_scores_sample_high() -> None:
    paper = parse_pdf(FIXTURE)
    result = check_transparency(paper)
    assert result.score >= 50
    keys = {i.key: i.present for i in result.items}
    assert keys["code_link"] is True
    assert keys["random_seed"] is True

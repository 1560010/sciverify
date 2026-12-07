from pathlib import Path

from sciverify.parser import parse_pdf

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_parse_sample_pdf_extracts_title_and_links() -> None:
    paper = parse_pdf(FIXTURE)
    assert paper.page_count >= 1
    assert "Transparent" in paper.title or "Experiment" in paper.title
    assert paper.code_links, "expected GitHub link extraction"
    assert any("github.com" in u for u in paper.code_links)
    assert paper.methods or paper.sections.get("methods")
    assert paper.result_claims, "expected at least one claim-like sentence"

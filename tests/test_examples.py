import json
from pathlib import Path

from sciverify.evidence import check_transparency
from sciverify.parser import parse_pdf

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CATALOG = EXAMPLES / "papers" / "catalog.json"
LOW = EXAMPLES / "low_transparency.pdf"
HIGH = EXAMPLES / "sample_paper.pdf"


def test_papers_catalog_has_public_entries() -> None:
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    papers = data["papers"]
    assert len(papers) >= 3
    public = [p for p in papers if p.get("pdf_url")]
    assert len(public) >= 2
    for p in public:
        assert p["pdf_url"].startswith("https://arxiv.org/pdf/")
        assert p["local_filename"].startswith("pdfs/")
        assert p["expected_transparency_themes"]
        assert p["limits"]
        assert "license_note" in p


def test_fetch_papers_script_exists_and_is_runnable_help() -> None:
    script = EXAMPLES / "papers" / "fetch_papers.py"
    assert script.is_file()
    text = script.read_text(encoding="utf-8")
    assert "catalog.json" in text
    assert "urllib.request" in text


def test_low_transparency_fixture_scores_lower_than_sample() -> None:
    low = check_transparency(parse_pdf(LOW))
    high = check_transparency(parse_pdf(HIGH))
    assert high.score > low.score
    assert low.score < 50
    # Opaque fixture should miss several evidence-chain items.
    assert {"code_link", "random_seed", "environment_spec"} <= set(low.missing)

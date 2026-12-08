"""FastAPI web UI smoke tests for the minimal number-relations path."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from sciverify.web.app import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_index_page_chinese_minimal() -> None:
    client = TestClient(create_app())
    resp = client.get("/")
    assert resp.status_code == 200
    assert "上传" in resp.text
    assert "SciVerify" in resp.text
    assert "文内数字关系" in resp.text
    assert "DOI" not in resp.text
    assert "repo_url" not in resp.text
    assert "透明度" not in resp.text
    assert "六项" not in resp.text


def test_upload_pdf_shows_score_and_findings() -> None:
    client = TestClient(create_app())
    with FIXTURE.open("rb") as fh:
        resp = client.post(
            "/check",
            files={"pdf_file": ("sample_paper.pdf", fh, "application/pdf")},
            follow_redirects=False,
        )
    assert resp.status_code == 303
    loc = resp.headers["location"]
    assert loc.startswith("/report/")

    page = client.get(loc)
    assert page.status_code == 200
    assert "得分" in page.text
    assert "文内数字关系" in page.text
    assert "透明度" not in page.text
    assert "代码复现" not in page.text
    assert "数字可信度审计" not in page.text

    token = loc.rsplit("/", 1)[-1]
    md = client.get(f"/report/{token}/download.md")
    assert md.status_code == 200
    assert "Score (得分)" in md.text
    assert "Transparency score" not in md.text
    assert "文内数字关系" in md.text


def test_check_requires_pdf() -> None:
    client = TestClient(create_app())
    resp = client.post("/check")
    assert resp.status_code == 400
    assert "请上传" in resp.text

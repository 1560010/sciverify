"""FastAPI web UI smoke tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from sciverify.resolve import DownloadError, validate_paper_url
from sciverify.web.app import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_validate_paper_url_rejects_localhost() -> None:
    try:
        validate_paper_url("http://127.0.0.1/secret.pdf")
        assert False, "expected DownloadError"
    except DownloadError:
        pass


def test_index_page_chinese() -> None:
    client = TestClient(create_app())
    resp = client.get("/")
    assert resp.status_code == 200
    assert "上传" in resp.text
    assert "SciVerify" in resp.text
    assert "DOI" in resp.text
    assert "文内数字关系" in resp.text or "数据得分" in resp.text
    assert "透明度" not in resp.text
    assert "六项" not in resp.text


def test_upload_pdf_shows_report_and_markdown_download() -> None:
    client = TestClient(create_app())
    with FIXTURE.open("rb") as fh:
        resp = client.post(
            "/check",
            files={"pdf_file": ("sample_paper.pdf", fh, "application/pdf")},
            data={"paper_url": "", "repo_url": ""},
            follow_redirects=False,
        )
    assert resp.status_code == 303
    loc = resp.headers["location"]
    assert loc.startswith("/report/")

    page = client.get(loc)
    assert page.status_code == 200
    assert "得分" in page.text
    assert "透明度" not in page.text
    assert "数据" in page.text
    assert "方法" in page.text
    assert "文内数字关系" in page.text
    assert "Robustness" not in page.text
    assert "数字可信度审计" not in page.text  # old six-module framing removed

    token = loc.rsplit("/", 1)[-1]
    md = client.get(f"/report/{token}/download.md")
    assert md.status_code == 200
    assert "Score (得分)" in md.text
    assert "Transparency score" not in md.text
    assert "数据" in md.text


def test_check_requires_input() -> None:
    client = TestClient(create_app())
    resp = client.post("/check", data={"paper_url": "", "repo_url": ""})
    assert resp.status_code == 400
    assert "请上传" in resp.text

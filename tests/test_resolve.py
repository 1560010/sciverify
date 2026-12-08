"""Tests for DOI / paper URL → PDF resolution helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from sciverify.resolve import (
    DownloadError,
    ResolveError,
    download_pdf,
    looks_like_doi_or_url,
    normalize_doi,
    resolve_paper_to_pdf,
    validate_paper_url,
)


def test_normalize_doi_variants() -> None:
    assert normalize_doi("10.48550/arXiv.1706.03762") == "10.48550/arXiv.1706.03762"
    assert normalize_doi("doi:10.1038/nature14539") == "10.1038/nature14539"
    assert normalize_doi("https://doi.org/10.1038/nature14539") == "10.1038/nature14539"
    assert normalize_doi("https://dx.doi.org/10.1000/xyz123") == "10.1000/xyz123"
    assert normalize_doi("doi.org/10.1000/xyz123") == "10.1000/xyz123"
    assert normalize_doi("https://example.com/paper") is None
    assert normalize_doi("") is None


def test_looks_like_doi_or_url() -> None:
    assert looks_like_doi_or_url("10.1234/foo.bar")
    assert looks_like_doi_or_url("https://arxiv.org/abs/1706.03762")
    assert not looks_like_doi_or_url("/tmp/local.pdf")
    assert not looks_like_doi_or_url("not a doi")


def test_validate_paper_url_rejects_localhost() -> None:
    with pytest.raises(DownloadError):
        validate_paper_url("http://127.0.0.1/secret.pdf")


def test_resolve_arxiv_doi_uses_pdf_shortcut(tmp_path: Path) -> None:
    dest = tmp_path / "paper.pdf"
    pdf_bytes = b"%PDF-1.4 fake"

    def fake_download(url: str, dest_path: Path, *, max_bytes: int = 0) -> Path:
        assert "arxiv.org/pdf/1706.03762.pdf" in url
        dest_path.write_bytes(pdf_bytes)
        return dest_path

    with (
        patch("sciverify.resolve._unpaywall_pdf_url", return_value=None),
        patch("sciverify.resolve.download_pdf", side_effect=fake_download),
    ):
        out = resolve_paper_to_pdf("10.48550/arXiv.1706.03762", dest)
    assert out == dest
    assert dest.read_bytes().startswith(b"%PDF")


def test_resolve_landing_page_citation_pdf(tmp_path: Path) -> None:
    dest = tmp_path / "paper.pdf"
    html = '''<html><head>
      <meta name="citation_pdf_url" content="https://example.com/files/paper.pdf" />
    </head></html>'''

    class FakeResp:
        status_code = 200
        headers = {"content-type": "text/html"}
        content = html.encode()
        text = html
        url = "https://example.com/article/1"

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.get.return_value = FakeResp()

    calls: list[str] = []

    def fake_download(url: str, dest_path: Path, *, max_bytes: int = 0) -> Path:
        calls.append(url)
        if url.endswith(".pdf"):
            dest_path.write_bytes(b"%PDF-1.4 ok")
            return dest_path
        raise DownloadError("not a pdf")

    with (
        patch("sciverify.resolve.httpx.Client", return_value=fake_client),
        patch("sciverify.resolve.validate_paper_url", side_effect=lambda u: u),
        patch("sciverify.resolve.download_pdf", side_effect=fake_download),
        patch("sciverify.resolve._host_is_private", return_value=False),
    ):
        out = resolve_paper_to_pdf("https://example.com/article/1", dest)

    assert out.read_bytes().startswith(b"%PDF")
    assert any(c.endswith("paper.pdf") for c in calls)


def test_resolve_fails_bilingual_when_no_pdf(tmp_path: Path) -> None:
    dest = tmp_path / "paper.pdf"
    with (
        patch("sciverify.resolve._unpaywall_pdf_url", return_value=None),
        patch("sciverify.resolve._discover_pdf_from_landing", return_value=[]),
        patch("sciverify.resolve.download_pdf", side_effect=DownloadError("nope")),
    ):
        with pytest.raises(ResolveError) as ei:
            resolve_paper_to_pdf("10.9999/not.a.real.doi", dest)
    msg = str(ei.value)
    assert "无法获取 PDF" in msg
    assert "Could not obtain a PDF" in msg

"""FastAPI web UI: upload PDF or paste DOI/URL → SciVerify check report."""

from __future__ import annotations

import logging
import re
import secrets
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from sciverify import __version__
from sciverify.pipeline import CheckResult, run_check
from sciverify.resolve import DownloadError, ResolveError, resolve_paper_to_pdf

logger = logging.getLogger(__name__)

_PKG_DIR = Path(__file__).resolve().parent
_TEMPLATES = Jinja2Templates(directory=str(_PKG_DIR / "templates"))
_STATIC = _PKG_DIR / "static"

# In-memory report store keyed by short token (process-local; fine for MVP demo).
_REPORTS: dict[str, dict[str, Any]] = {}
_MAX_STORED = 32

_STATUS_ZH = {
    "pass": "通过",
    "warn": "警告",
    "fail": "失败",
    "skipped": "跳过",
}


def _status_zh(status: Any) -> str:
    key = getattr(status, "value", str(status))
    return _STATUS_ZH.get(key, key)


_TEMPLATES.env.filters["status_zh"] = _status_zh


def create_app() -> FastAPI:
    app = FastAPI(
        title="SciVerify Web",
        description="上传论文 PDF，或粘贴 DOI / 论文网页 URL，在浏览器中查看得分与数字可信度检查（数据 · 方法 · 文内数字关系）。",
        version=__version__,
    )

    if _STATIC.is_dir():
        app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return _TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {"version": __version__, "error": None},
        )

    @app.post("/check", response_model=None)
    async def check(
        request: Request,
        pdf_file: UploadFile | None = File(None),
        paper_url: str | None = Form(None),
        repo_url: str | None = Form(None),
    ) -> Response:
        work = Path(tempfile.mkdtemp(prefix="sciverify-web-"))
        try:
            pdf_path = await _resolve_pdf(work, pdf_file, paper_url)
            repo = (repo_url or "").strip() or None
            result = run_check(
                pdf_path,
                repo_url=repo,
                attempt_reproduce=True,
                timeout=180,
            )
            token = _store_result(result, source_label=_source_label(pdf_file, paper_url))
            return RedirectResponse(url=f"/report/{token}", status_code=303)
        except (DownloadError, ResolveError) as exc:
            return _TEMPLATES.TemplateResponse(
                request,
                "index.html",
                {"version": __version__, "error": str(exc)},
                status_code=400,
            )
        except Exception as exc:  # noqa: BLE001 — show friendly page
            logger.exception("Check failed")
            return _TEMPLATES.TemplateResponse(
                request,
                "index.html",
                {"version": __version__, "error": f"检查失败：{exc}"},
                status_code=500,
            )
        finally:
            shutil.rmtree(work, ignore_errors=True)

    @app.get("/report/{token}", response_class=HTMLResponse)
    async def report_page(request: Request, token: str) -> HTMLResponse:
        payload = _REPORTS.get(token)
        if not payload:
            raise HTTPException(status_code=404, detail="报告不存在或已过期，请重新上传。")
        return _TEMPLATES.TemplateResponse(
            request,
            "result.html",
            {
                "version": __version__,
                "token": token,
                **payload["view"],
            },
        )

    @app.get("/report/{token}/download.md")
    async def download_md(token: str) -> PlainTextResponse:
        payload = _REPORTS.get(token)
        if not payload:
            raise HTTPException(status_code=404, detail="报告不存在或已过期。")
        title = re.sub(r"[^\w\-]+", "_", payload["view"]["title"] or "sciverify")[:60]
        filename = f"{title or 'sciverify'}-report.md"
        return PlainTextResponse(
            payload["markdown"],
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    return app


async def _resolve_pdf(
    work: Path,
    pdf_file: UploadFile | None,
    paper_url: str | None,
) -> Path:
    has_file = pdf_file is not None and bool(pdf_file.filename)
    url = (paper_url or "").strip()
    if has_file and url:
        raise ResolveError(
            "请只选择「上传 PDF」或「粘贴 DOI / 论文链接」其中一种方式。",
            "Use either file upload or DOI/URL paste, not both.",
        )
    if not has_file and not url:
        raise ResolveError(
            "请上传 PDF 文件，或粘贴 DOI / 论文网页 / PDF 链接。",
            "Upload a PDF, or paste a DOI / paper webpage / PDF URL.",
        )

    dest = work / "paper.pdf"
    if has_file:
        assert pdf_file is not None
        data = await pdf_file.read()
        if len(data) > 50 * 1024 * 1024:
            raise ResolveError("上传文件过大（上限 50 MB）。", "Upload exceeds 50 MB limit.")
        if not data.startswith(b"%PDF"):
            raise ResolveError(
                "上传内容不是有效的 PDF（缺少 %PDF 文件头）。",
                "Upload is not a valid PDF (missing %PDF header).",
            )
        dest.write_bytes(data)
        return dest

    return resolve_paper_to_pdf(url, dest)


def _source_label(pdf_file: UploadFile | None, paper_url: str | None) -> str:
    if pdf_file and pdf_file.filename:
        return pdf_file.filename
    return (paper_url or "").strip() or "paper.pdf"


def _store_result(result: CheckResult, *, source_label: str) -> str:
    token = secrets.token_urlsafe(12)
    by = result.audit.by_key()
    data_mod = by.get("data")
    method_mod = by.get("method")
    nr = by.get("number_relations")
    # Nested presentation: number_relations evidence under Data.
    view = {
        "title": result.paper.title or "（未提取到标题）",
        "source_label": source_label,
        "page_count": result.paper.page_count,
        "doi": result.paper.doi,
        "score": result.scores.score,
        "data_score": result.scores.data_score,
        "method_score": result.scores.method_score,
        "data_note": result.scores.data_note,
        "method_note": result.scores.method_note,
        "audit_summary": result.audit.summary_status,
        "data_module": data_mod,
        "method_module": method_mod,
        "number_relations": nr,
        "reproduce": result.reproduce,
    }
    _REPORTS[token] = {"markdown": result.markdown, "view": view}
    while len(_REPORTS) > _MAX_STORED:
        oldest = next(iter(_REPORTS))
        _REPORTS.pop(oldest, None)
    return token


app = create_app()

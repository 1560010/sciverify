"""FastAPI web UI: upload PDF → 文内数字关系 score + findings."""

from __future__ import annotations

import logging
import re
import secrets
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from sciverify import __version__
from sciverify.pipeline import CheckResult, run_check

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
        title="SciVerify",
        description="上传论文 PDF，检查文内数字关系是否一致或可疑。",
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
    ) -> Response:
        work = Path(tempfile.mkdtemp(prefix="sciverify-web-"))
        try:
            pdf_path = await _save_upload(work, pdf_file)
            result = run_check(pdf_path)
            token = _store_result(result, source_label=_source_label(pdf_file))
            return RedirectResponse(url=f"/report/{token}", status_code=303)
        except ValueError as exc:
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


async def _save_upload(work: Path, pdf_file: UploadFile | None) -> Path:
    if pdf_file is None or not pdf_file.filename:
        raise ValueError("请上传 PDF 文件。")

    data = await pdf_file.read()
    if len(data) > 50 * 1024 * 1024:
        raise ValueError("上传文件过大（上限 50 MB）。")
    if not data.startswith(b"%PDF"):
        raise ValueError("上传内容不是有效的 PDF（缺少 %PDF 文件头）。")

    dest = work / "paper.pdf"
    dest.write_bytes(data)
    return dest


def _source_label(pdf_file: UploadFile | None) -> str:
    if pdf_file and pdf_file.filename:
        return pdf_file.filename
    return "paper.pdf"


def _store_result(result: CheckResult, *, source_label: str) -> str:
    token = secrets.token_urlsafe(12)
    nr = result.audit.by_key().get("number_relations")
    findings: list[dict[str, str]] = []
    if nr:
        for line in nr.evidence:
            status = "info"
            if line.startswith("[fail]"):
                status = "fail"
            elif line.startswith("[warn]"):
                status = "warn"
            elif line.startswith("[pass]"):
                status = "pass"
            findings.append({"status": status, "text": line})

    view = {
        "title": result.paper.title or "（未提取到标题）",
        "source_label": source_label,
        "page_count": result.paper.page_count,
        "score": result.scores.score,
        "score_note": result.scores.note,
        "audit_summary": result.audit.summary_status,
        "number_relations": nr,
        "findings": findings,
    }
    _REPORTS[token] = {"markdown": result.markdown, "view": view}
    while len(_REPORTS) > _MAX_STORED:
        oldest = next(iter(_REPORTS))
        _REPORTS.pop(oldest, None)
    return token


app = create_app()

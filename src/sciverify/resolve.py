"""Resolve DOI / paper webpage URL / direct PDF URL into a local PDF file.

Best-effort free path (no paid APIs required):
1. Bare DOI or doi.org URL → normalize DOI
2. Unpaywall OA PDF (optional polite email via SCIVERIFY_UNPAYWALL_EMAIL)
3. Known publisher shortcuts (arXiv abs→pdf, etc.)
4. Landing-page HTML scrape for citation_pdf_url / obvious PDF links
5. Direct download when the URL already returns a PDF

Limitations: paywalled publisher pages often have no free PDF; Unpaywall only
helps for open-access works; HTML heuristics miss many sites.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import socket
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

logger = logging.getLogger(__name__)

DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # 50 MiB
_PDF_MAGIC = b"%PDF"
_USER_AGENT = "SciVerify/0.1 (+https://github.com/1560010/sciverify)"

# DOI: 10.xxxx/... — trailing punctuation stripped by normalize.
_DOI_BODY = r"10\.\d{4,9}/[^\s<>\"']+"
_BARE_DOI_RE = re.compile(rf"^(?:doi:\s*)?({_DOI_BODY})$", re.I)
_DOI_IN_TEXT_RE = re.compile(
    rf"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)({_DOI_BODY})",
    re.I,
)
_CITATION_PDF_META_RE = re.compile(
    r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]+content=["\']([^"\']+)["\']',
    re.I,
)
_CITATION_PDF_META_REV_RE = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']citation_pdf_url["\']',
    re.I,
)
_HREF_PDF_RE = re.compile(
    r'href=["\']([^"\']+\.pdf[^"\']*)["\']',
    re.I,
)


class DownloadError(ValueError):
    """User-facing download / URL validation failure."""


class ResolveError(DownloadError):
    """User-facing bilingual failure when a PDF cannot be obtained."""

    def __init__(self, zh: str, en: str) -> None:
        self.zh = zh
        self.en = en
        super().__init__(f"{zh} / {en}")


def _host_is_private(hostname: str) -> bool:
    """Return True if hostname resolves only to loopback/link-local/private addresses."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise DownloadError(f"无法解析主机名：{hostname}") from exc

    if not infos:
        raise DownloadError(f"无法解析主机名：{hostname}")

    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return True
    return False


def validate_paper_url(url: str) -> str:
    """Normalize and validate a paper URL before fetching."""
    raw = (url or "").strip()
    if not raw:
        raise DownloadError("请提供 DOI、论文网页或 PDF 的 URL。")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise DownloadError("仅支持 http / https URL。")
    if not parsed.hostname:
        raise DownloadError("URL 缺少主机名。")
    if parsed.hostname.lower() in {"localhost", "metadata.google.internal"}:
        raise DownloadError("不允许访问本地或元数据地址。")
    if _host_is_private(parsed.hostname):
        raise DownloadError("不允许下载内网 / 私有地址上的文件。")
    return raw


def download_pdf(url: str, dest: Path, *, max_bytes: int = DEFAULT_MAX_BYTES) -> Path:
    """Fetch URL into dest; require PDF magic bytes and size limit."""
    safe_url = validate_paper_url(url)
    dest.parent.mkdir(parents=True, exist_ok=True)

    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "application/pdf,*/*",
    }
    timeout = httpx.Timeout(60.0, connect=15.0)
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
            with client.stream("GET", safe_url) as resp:
                if resp.status_code >= 400:
                    raise DownloadError(f"下载失败（HTTP {resp.status_code}）。")
                final_host = urlparse(str(resp.url)).hostname
                if final_host and (
                    final_host.lower() in {"localhost", "metadata.google.internal"}
                    or _host_is_private(final_host)
                ):
                    raise DownloadError("重定向目标不允许（内网 / 本地地址）。")

                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise DownloadError(f"文件过大（上限 {max_bytes // (1024 * 1024)} MB）。")
                    chunks.append(chunk)
                data = b"".join(chunks)
    except httpx.HTTPError as exc:
        raise DownloadError(f"下载出错：{exc}") from exc

    if not data.startswith(_PDF_MAGIC):
        raise DownloadError("下载内容不是有效的 PDF（缺少 %PDF 文件头）。")

    dest.write_bytes(data)
    logger.info("Downloaded %d bytes from %s → %s", len(data), safe_url, dest)
    return dest


def normalize_doi(raw: str) -> str | None:
    """Return a bare DOI (10.xxxx/...) or None if input is not DOI-like."""
    text = (raw or "").strip()
    if not text:
        return None
    m = _BARE_DOI_RE.match(text.rstrip(" .;,)]"))
    if m:
        return _clean_doi(m.group(1))
    m = _DOI_IN_TEXT_RE.search(text)
    if m:
        return _clean_doi(m.group(1))
    if text.lower().startswith("doi.org/"):
        return normalize_doi("https://" + text)
    return None


def _clean_doi(doi: str) -> str:
    return doi.rstrip(" .;,)]>\"'")


def looks_like_doi_or_url(value: str) -> bool:
    """True when value is a DOI or http(s) URL (not a local path)."""
    text = (value or "").strip()
    if not text:
        return False
    if normalize_doi(text):
        return True
    parsed = urlparse(text)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def resolve_paper_to_pdf(
    source: str,
    dest: Path,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    unpaywall_email: str | None = None,
) -> Path:
    """Resolve DOI / webpage / PDF URL into ``dest`` (must end up as a PDF).

    Raises :class:`ResolveError` with Chinese + English text on failure.
    """
    raw = (source or "").strip()
    if not raw:
        raise ResolveError(
            "请提供 DOI、论文网页链接，或可下载的 PDF URL。",
            "Provide a DOI, paper webpage URL, or downloadable PDF URL.",
        )

    doi = normalize_doi(raw)
    candidates: list[str] = []

    if doi:
        logger.info("Resolved input as DOI %s", doi)
        candidates.extend(_pdf_candidates_for_doi(doi, email=unpaywall_email))
    else:
        try:
            url = validate_paper_url(raw)
        except DownloadError as exc:
            raise ResolveError(str(exc), str(exc)) from exc
        candidates.append(url)
        if not _url_looks_like_pdf(url):
            for u in _discover_pdf_from_landing(url):
                if u not in candidates:
                    candidates.append(u)

    errors: list[str] = []
    for cand in candidates:
        try:
            logger.info("Trying PDF candidate: %s", cand)
            return download_pdf(cand, dest, max_bytes=max_bytes)
        except DownloadError as exc:
            logger.info("Candidate failed (%s): %s", cand, exc)
            errors.append(f"{cand}: {exc}")

    detail = "; ".join(errors[:4]) if errors else "no candidates"
    raise ResolveError(
        f"无法获取 PDF（已尝试 DOI/开放获取/出版商页面解析）。详情：{detail}",
        f"Could not obtain a PDF (tried DOI / OA / publisher page parsing). Detail: {detail}",
    )


def _url_looks_like_pdf(url: str) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith(".pdf") or "/pdf" in path


def _pdf_candidates_for_doi(doi: str, *, email: str | None) -> list[str]:
    out: list[str] = []
    arxiv = _arxiv_id_from_doi(doi)
    if arxiv:
        out.append(f"https://arxiv.org/pdf/{arxiv}.pdf")

    oa = _unpaywall_pdf_url(doi, email=email)
    if oa:
        out.append(oa)

    doi_url = f"https://doi.org/{doi}"
    out.append(doi_url)
    for u in _discover_pdf_from_landing(doi_url):
        if u not in out:
            out.append(u)
    return out


def _arxiv_id_from_doi(doi: str) -> str | None:
    m = re.match(r"10\.48550/(?:arXiv\.|arxiv\.)(.+)$", doi, re.I)
    if m:
        return m.group(1)
    return None


def _unpaywall_email(explicit: str | None) -> str:
    return (
        (explicit or "").strip()
        or os.environ.get("SCIVERIFY_UNPAYWALL_EMAIL", "").strip()
        or "sciverify@users.noreply.github.com"
    )


def _unpaywall_pdf_url(doi: str, *, email: str | None) -> str | None:
    mail = _unpaywall_email(email)
    api = f"https://api.unpaywall.org/v2/{doi}"
    headers = {"User-Agent": _USER_AGENT}
    timeout = httpx.Timeout(20.0, connect=10.0)
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
            resp = client.get(api, params={"email": mail})
            if resp.status_code >= 400:
                logger.info("Unpaywall HTTP %s for %s", resp.status_code, doi)
                return None
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.info("Unpaywall lookup failed for %s: %s", doi, exc)
        return None

    best = data.get("best_oa_location") or {}
    url = best.get("url_for_pdf") or best.get("url")
    if isinstance(url, str) and url.startswith("http"):
        return url
    for loc in data.get("oa_locations") or []:
        u = loc.get("url_for_pdf") or loc.get("url")
        if isinstance(u, str) and u.startswith("http"):
            return u
    return None


def _discover_pdf_from_landing(url: str) -> list[str]:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in {"arxiv.org", "www.arxiv.org"}:
        m = re.search(r"/abs/([^/?#]+)", parsed.path)
        if m:
            return [f"https://arxiv.org/pdf/{m.group(1)}.pdf"]

    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/pdf,*/*",
    }
    timeout = httpx.Timeout(30.0, connect=12.0)
    try:
        safe = validate_paper_url(url)
        with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
            resp = client.get(safe)
            if resp.status_code >= 400:
                return []
            ctype = (resp.headers.get("content-type") or "").lower()
            final = str(resp.url)
            if "pdf" in ctype or resp.content[:4] == b"%PDF":
                return [final]
            try:
                validate_paper_url(final)
            except DownloadError:
                return []
            if len(resp.content) > 2 * 1024 * 1024:
                return []
            html = resp.text
    except (httpx.HTTPError, DownloadError, UnicodeDecodeError) as exc:
        logger.info("Landing fetch failed for %s: %s", url, exc)
        return []

    found: list[str] = []
    for pat in (_CITATION_PDF_META_RE, _CITATION_PDF_META_REV_RE):
        m = pat.search(html)
        if m:
            found.append(urljoin(final, m.group(1).strip()))
    for m in _HREF_PDF_RE.finditer(html):
        href = urljoin(final, m.group(1).strip())
        if href not in found:
            found.append(href)
        if len(found) >= 6:
            break

    base_host = urlparse(final).hostname or ""
    found.sort(key=lambda u: 0 if urlparse(u).hostname == base_host else 1)
    return found

"""Download a remote PDF for the web UI (with basic SSRF / size guards)."""

from __future__ import annotations

import ipaddress
import logging
import socket
from pathlib import Path
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # 50 MiB
_PDF_MAGIC = b"%PDF"


class DownloadError(ValueError):
    """User-facing download / URL validation failure."""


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
        raise DownloadError("请提供论文 PDF 的 URL。")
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
        "User-Agent": "SciVerify/0.1 (+https://github.com/1560010/sciverify)",
        "Accept": "application/pdf,*/*",
    }
    timeout = httpx.Timeout(60.0, connect=15.0)
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
            with client.stream("GET", safe_url) as resp:
                if resp.status_code >= 400:
                    raise DownloadError(f"下载失败（HTTP {resp.status_code}）。")
                # Re-check final hop host after redirects.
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

"""Back-compat re-exports for PDF download helpers (canonical: sciverify.resolve)."""

from __future__ import annotations

from sciverify.resolve import (
    DEFAULT_MAX_BYTES,
    DownloadError,
    ResolveError,
    download_pdf,
    resolve_paper_to_pdf,
    validate_paper_url,
)

__all__ = [
    "DEFAULT_MAX_BYTES",
    "DownloadError",
    "ResolveError",
    "download_pdf",
    "resolve_paper_to_pdf",
    "validate_paper_url",
]

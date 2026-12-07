#!/usr/bin/env python3
"""Download public example PDFs listed in catalog.json into examples/papers/pdfs/.

Binaries are intentionally not committed (multi-MB). Re-run this script when you
want to exercise `sciverify check` on real arXiv PDFs.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "catalog.json"
PDF_DIR = ROOT / "pdfs"


def main() -> int:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    ok = 0
    skipped = 0
    failed = 0

    for paper in catalog["papers"]:
        url = paper.get("pdf_url")
        if not url:
            print(f"skip  {paper['id']}: bundled / no pdf_url")
            skipped += 1
            continue

        dest = ROOT / paper["local_filename"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and dest.stat().st_size > 10_000:
            print(f"have  {paper['id']}: {dest} ({dest.stat().st_size} bytes)")
            ok += 1
            continue

        print(f"get   {paper['id']}: {url}")
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "sciverify-examples/0.1 (research; +https://github.com/1560010/sciverify)"},
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            dest.write_bytes(data)
            print(f"wrote {dest} ({len(data)} bytes)")
            ok += 1
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"fail  {paper['id']}: {exc}", file=sys.stderr)
            failed += 1

    print(f"done: ok={ok} skipped={skipped} failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

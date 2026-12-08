"""Run with: python -m sciverify.web"""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    host = os.environ.get("SCIVERIFY_WEB_HOST", "127.0.0.1")
    port = int(os.environ.get("SCIVERIFY_WEB_PORT", "8000"))
    uvicorn.run("sciverify.web.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()

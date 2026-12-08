# SciVerify

Open-source CLI **and browser UI** that turns a scientific paper PDF (or DOI / paper webpage URL) into an explainable credibility report.

MVP focus: a **data-first score (得分)** driven mainly by **文内数字关系** / fabrication-suspicion heuristics in tables and numbers, plus a **方法** reasonableness check. Default `sciverify check` / web reports surface **数据**, **方法**, and **文内数字关系** only (Results / Conclusion / Robustness / Code reproduce stay off the default path). Heuristics only — no paid API keys required.

## Install

```bash
cd sciverify   # or your clone path
python -m pip install -e ".[dev]"
```

Requires **Python 3.11+**. Docker is preferred for optional `--repo` reproduce when the CLI and daemon are available; otherwise SciVerify falls back to `subprocess` + a throwaway venv.

## Web UI (browser)

Upload a PDF **or** paste a DOI / publisher page / PDF URL, then view **得分**, 数据 / 方法, and 文内数字关系 in the browser (Markdown download included). Chinese labels by default.

```bash
uvicorn sciverify.web.app:app --host 127.0.0.1 --port 8000
# or: python -m sciverify.web
```

Open http://127.0.0.1:8000 .

## CLI usage

```bash
# Local PDF
sciverify check examples/sample_paper.pdf

# DOI or paper URL (best-effort resolve → PDF)
sciverify check '10.48550/arXiv.1706.03762'
sciverify check 'https://doi.org/10.48550/arXiv.1706.03762'
sciverify check 'https://arxiv.org/abs/1706.03762'

# Optional reproduce + outputs
sciverify check examples/sample_paper.pdf --repo https://github.com/OWNER/REPO \
  --out report.md --json-out report.json -v
```

## DOI / URL → PDF resolution (limitations)

SciVerify tries, in order: direct PDF download → Unpaywall open-access PDF (free) → doi.org / landing-page `citation_pdf_url` and obvious `.pdf` links → known shortcuts (e.g. arXiv abs→pdf).

| Limitation | Notes |
|------------|--------|
| Paywalls | Many publisher HTML pages have no free PDF; resolution fails with a clear 中/EN error. |
| Unpaywall | Uses the free API; set `SCIVERIFY_UNPAYWALL_EMAIL` to your contact email (polite use). Only helps for OA works. |
| HTML scrape | Misses sites without meta PDF tags or obvious links. |
| SSRF guard | Blocks localhost / private IPs. |

No paid DOI→PDF API key is required for the default path.

## What it does

1. **Resolve input** → local PDF (upload, path, DOI, or webpage URL)  
2. **Parse PDF** (PyMuPDF) → title, methods excerpt, claims, links  
3. **Audit (default)** → **数据** (fabrication / number suspicion; drives **得分**), **方法** (reasonableness), **文内数字关系** (evidence feeding data)  
4. **Markdown / JSON report** (+ optional `--repo` reproduce)  
5. **Web UI** → same pipeline via FastAPI

## Tests

```bash
pytest -q
```

## Layout

```
src/sciverify/{parser,evidence,audit,reproduce,report,resolve,scoring,pipeline,cli,web}/
examples/   tests/   docker/
```

## Status

Default path is numbers-focused: headline **得分 ≈ data score**, not a transparency checklist. LLM client remains stubbed; external numeric ground truth is out of scope.

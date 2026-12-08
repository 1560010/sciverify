# SciVerify

Open-source CLI **and browser UI** that turns a scientific paper PDF (optional code repo URL) into an explainable credibility / reproducibility report.

MVP focus: **method transparency**, whether a linked repo can be cloned and run, and a **numbers-focused reasonableness audit** — **数据 (Data)**, **方法 (Method)**, and **文内数字关系** (internal numeric consistency — ratios, sums, percentages, R²/β/p clusters — without external reference data). Default `sciverify check` / web reports omit Results, Conclusion, Robustness, and Code reproduce. Heuristics only — no API keys required for the default path.

## Install

```bash
cd sciverify   # or your clone path
python -m pip install -e ".[dev]"
```

Requires **Python 3.11+**. Docker is preferred for reproduce when the CLI and daemon are available; otherwise SciVerify falls back to `subprocess` + a throwaway venv (with a clear log line when Docker is skipped).

## Web UI (browser)

Upload a PDF or paste a paper PDF URL, then view transparency score, audit table, and 文内数字关系 in the browser (Markdown download included). Chinese labels by default.

```bash
# either entrypoint
uvicorn sciverify.web.app:app --host 127.0.0.1 --port 8000

# or
python -m sciverify.web
# same as: sciverify-web
```

Open http://127.0.0.1:8000 .

Optional Docker image for the web service only:

```bash
docker build -f docker/web.Dockerfile -t sciverify-web .
docker run --rm -p 8000:8000 sciverify-web
```

Durable public hosting is not bundled: deploy the FastAPI app yourself (or keep using local `uvicorn`). Temporary Cursor/Grok Build app hosting is aimed at static/frontend apps, so this Python service is best run locally or on your own host.

## CLI usage

```bash
# 1) Parse + transparency + audit report
sciverify check examples/sample_paper.pdf

# 2) Also clone/run a code repo
sciverify check examples/sample_paper.pdf --repo https://github.com/OWNER/REPO

# 3) Custom outputs + verbose logs
sciverify check examples/sample_paper.pdf --out report.md --json-out report.json -v
```

## Paper examples

| Example | Command | Transparency themes | Notes / limits |
|---------|---------|---------------------|----------------|
| Local high-transparency fixture | `sciverify check examples/sample_paper.pdf` | Code/data availability, seed, environment signals | Synthetic 1-page PDF for offline CI |
| Local low-transparency fixture | `sciverify check examples/low_transparency.pdf` | Missing code/data/seed/env; proprietary methods language | Still heuristic — not a peer review |
| Public arXiv (Attention, 1706.03762) | `python examples/papers/fetch_papers.py` then `sciverify check examples/papers/pdfs/arxiv-1706.03762.pdf` | Methods-heavy; weak code/data/seed pins in-PDF | PDF ~2.2 MB, not vendored; see `examples/papers/catalog.json` |
| Public arXiv (DDPM, 2006.11239) + optional repo | fetch, then `sciverify check …/arxiv-2006.11239.pdf --repo https://github.com/hojonathanho/diffusion` | Methods + possible code-availability signals | Shallow clone only; GPU/heavy deps may fail — success ≠ numeric match |

More detail: [`examples/README.md`](examples/README.md).

## What it does

1. **Parse PDF** (PyMuPDF) → title, methods excerpt, result-like claims, data/code URLs  
2. **Transparency check** → code / data / seed / software version / environment declarations  
3. **Reproduce** (optional `--repo`) → `git clone`, then Docker when usable (repo `Dockerfile`, else `docker/` sandbox image), else venv + guessed entrypoint (`main.py`, `demo.py`, …)  
4. **Reasonableness audit (default)** → three modules — **数据** / **方法** / **文内数字关系** — each `pass` / `warn` / `fail` / `skipped` with a short rationale; shown as an **Audit** section in the Markdown report (and in `--json-out`). Results / Conclusion / Robustness / Code reproduce are not included on the default path  
5. **Markdown report** (+ optional JSON)  
6. **Web UI** → same numbers-focused pipeline via FastAPI (`sciverify.pipeline.run_check`)

## Docker reproduce

- **Preferred:** Docker CLI + running daemon.
- **Repo Dockerfile:** build/run that image.
- **No Dockerfile:** build the SciVerify sandbox from [`docker/Dockerfile`](docker/Dockerfile), mount the clone at `/work`, install `requirements.txt` if present, run a guessed entrypoint.
- **Unavailable:** log the reason (`docker` missing or daemon unreachable) and fall back to venv.
- Override asset location with `SCIVERIFY_DOCKER_DIR` if needed.

Smoke-check Docker yourself with `docker info`; SciVerify does the same probe before choosing a backend.

## Tests

```bash
pytest -q
```

No API keys are required. Docker-dependent cases skip cleanly when Docker is not available.

## Layout

```
src/sciverify/{parser,evidence,audit,reproduce,report,llm,pipeline.py,cli.py,web/}
examples/          # fixtures, sample repo, public-paper catalog + fetch helper
tests/
docker/            # reproduce sandbox + optional web.Dockerfile
```

## Status

Post-MVP: end-to-end `sciverify check`, browser upload UI, documented paper examples, optional Docker→venv reproduce via `--repo`, and a default numbers-focused Audit section (数据 / 方法 / 文内数字关系) that does not require external datasets. LLM client remains stubbed; external numeric ground-truth comparison and the extra audit modules (Results / Conclusion / Robustness / Code reproduce) are intentionally out of the default path.

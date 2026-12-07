# SciVerify

Open-source CLI that turns a scientific paper PDF (optional code repo URL) into an explainable credibility / reproducibility report.

MVP focus: **method transparency**, whether a linked repo can be cloned and run, and whether the evidence chain looks complete. Heuristics only — no API keys required for the default path.

## Install

```bash
cd F:\SciVerify   # or your clone path
python -m pip install -e ".[dev]"
```

Requires **Python 3.11+**. Docker is preferred for reproduce when available; otherwise SciVerify falls back to `subprocess` + a throwaway venv.

## Usage

```bash
# 1) Parse + transparency report only
sciverify check examples/sample_paper.pdf

# 2) Also clone/run a code repo
sciverify check examples/sample_paper.pdf --repo https://github.com/OWNER/REPO

# 3) Custom outputs + verbose logs
sciverify check examples/sample_paper.pdf --out report.md --json-out report.json -v
```

More notes: see `examples/README.md`.

## What it does

1. **Parse PDF** (PyMuPDF) → title, methods excerpt, result-like claims, data/code URLs  
2. **Transparency check** → code / data / seed / software version / environment declarations  
3. **Reproduce** (optional `--repo`) → `git clone`, then Docker if a Dockerfile exists, else venv + guessed entrypoint (`main.py`, `demo.py`, …)  
4. **Markdown report** (+ optional JSON)

## Tests

```bash
pytest -q
```

## Layout

```
src/sciverify/{parser,evidence,reproduce,report,llm,cli.py}
examples/   # sample PDF + tiny runnable repo
tests/
docker/     # optional sandbox image stub
```

## Status

MVP skeleton: end-to-end `sciverify check` works offline. LLM client is stubbed; numeric result comparison is not implemented yet.

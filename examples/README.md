# Examples

Offline fixtures ship in this folder. Multi-megabyte public PDFs are **not** committed; metadata + a fetch helper live under `papers/`.

## Layout

| Path | Purpose |
|------|---------|
| `sample_paper.pdf` | Tiny high-transparency fixture (always available) |
| `low_transparency.pdf` | Tiny opaque-methods fixture for contrast |
| `sample_repo/` | Minimal Python repo for `--repo` / venv reproduce |
| `papers/catalog.json` | Metadata for public arXiv demos |
| `papers/fetch_papers.py` | Download public PDFs into `papers/pdfs/` (gitignored) |

## 1. High-transparency local fixture

```bash
pip install -e ".[dev]"
sciverify check examples/sample_paper.pdf -v
```

**Expected themes:** code + data availability language, random seed, software/environment signals → relatively high transparency score.

**Limits:** Synthetic one-page PDF for CI/offline demos, not a real publication.

## 2. Low-transparency local fixture

```bash
sciverify check examples/low_transparency.pdf -v
```

**Expected themes:** proprietary/omitted methods language, missing code/data/seed/environment declarations → lower score and a longer missing-item list.

**Limits:** Still heuristic keyword matching; do not treat the score as a peer-review judgment.

## 3. Public arXiv PDFs (download first)

```bash
python examples/papers/fetch_papers.py
# then, for example:
sciverify check examples/papers/pdfs/arxiv-1706.03762.pdf -v
sciverify check examples/papers/pdfs/arxiv-2006.11239.pdf \
  --repo https://github.com/hojonathanho/diffusion -v
```

| Paper | What to expect | Caveats |
|-------|----------------|---------|
| Attention Is All You Need (`1706.03762`) | Methods-heavy text; weak code/data/seed pins in the PDF | Classic paper; any `--repo` would be a third-party reimplementation |
| Denoising Diffusion Probabilistic Models (`2006.11239`) | Methods + possible code-availability signals | Official/third-party repos often need heavy deps/GPU; SciVerify only does shallow clone + guessed entrypoint |

Full license / size notes: `papers/catalog.json`.

## 4. Reproduce a tiny local repo (venv or Docker)

Point `--repo` at a git URL. For a guaranteed offline path, make a throwaway git repo from `sample_repo/` or use any small public Python repo with `main.py`.

```bash
# Optional: also write JSON
sciverify check examples/sample_paper.pdf \
  --repo https://github.com/psf/requests \
  --out out/report.md --json-out out/report.json -v
```

**Docker path:** if Docker CLI + daemon are available, SciVerify prefers Docker — the target repo's `Dockerfile` when present, otherwise the sandbox image built from `docker/`. If Docker is missing or the daemon is down, logs say so and the run falls back to a throwaway venv.

**Limits of reproduce:** success means the process started and exited 0, not that paper metrics were reproduced numerically.

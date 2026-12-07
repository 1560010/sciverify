# Examples

## 1. Check a local sample PDF (no repo)

```bash
pip install -e ".[dev]"
sciverify check examples/sample_paper.pdf
```

## 2. Check PDF and attempt to run a code repo

```bash
sciverify check examples/sample_paper.pdf --repo https://github.com/psf/requests
```

For a guaranteed local succeed/fail path, point `--repo` at a tiny public Python repo that has `main.py` or `requirements.txt`.

## 3. JSON + Markdown outputs

```bash
sciverify check examples/sample_paper.pdf --out out/report.md --json-out out/report.json -v
```

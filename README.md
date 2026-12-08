# SciVerify

上传一篇科学论文 PDF，检查**文内数字关系**是否一致或可疑（比率、差值、表格列相关、重复模式等）。

默认路径只做这一件事：解析 PDF → 跑 `number_relations` 启发式 → 给出得分与问题列表。

## Install

```bash
cd sciverify
python -m pip install -e ".[dev]"
```

Requires **Python 3.11+**.

## Web UI

```bash
uvicorn sciverify.web.app:app --host 127.0.0.1 --port 8000
# or: python -m sciverify.web
```

Open http://127.0.0.1:8000/ ，上传 PDF，查看得分与发现的关系/问题。

## CLI

```bash
sciverify check paper.pdf
sciverify check paper.pdf --out report.md --json-out report.json -v
```

## What it does

1. 解析 PDF 文本与表格样数字  
2. 检查文内数字关系（比率、差值、列相关、重复行/模式、不可能百分比等）  
3. 输出得分 + 关系/问题列表（Markdown / JSON / 网页）

## Tests

```bash
pytest -q
```

## Status

v1 cut：仅本地 PDF 上传/路径；无透明度分、无方法/数据模块 UI、无 DOI 解析、无代码复现。

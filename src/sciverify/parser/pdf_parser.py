"""PDF → structured paper fields via PyMuPDF heuristics (no API key required)."""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import fitz  # pymupdf

logger = logging.getLogger(__name__)

# Section headings common in research PDFs (order matters for greedy split).
_SECTION_PATTERNS = [
    ("abstract", re.compile(r"^\s*(abstract)\s*$", re.I | re.M)),
    ("introduction", re.compile(r"^\s*(1\.?\s*)?(introduction)\s*$", re.I | re.M)),
    ("methods", re.compile(r"^\s*(\d+\.?\s*)?(methods?|materials?\s+and\s+methods|methodology)\s*$", re.I | re.M)),
    ("results", re.compile(r"^\s*(\d+\.?\s*)?(results?|findings)\s*$", re.I | re.M)),
    ("discussion", re.compile(r"^\s*(\d+\.?\s*)?(discussion|conclusion|conclusions)\s*$", re.I | re.M)),
    ("data_availability", re.compile(r"^\s*(data\s+availability|code\s+availability|availability\s+of\s+data)\s*$", re.I | re.M)),
    ("references", re.compile(r"^\s*(references|bibliography)\s*$", re.I | re.M)),
]

_URL_RE = re.compile(r"https?://[^\s\)\]>,\"']+", re.I)
_GITHUB_RE = re.compile(r"https?://(?:www\.)?github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", re.I)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b", re.I)
_CLAIM_RE = re.compile(
    r"(?:we\s+(?:find|show|demonstrate|observe|report)|our\s+results?\s+(?:show|indicate|suggest)|"
    r"significantly\s+(?:higher|lower|improved|increased|decreased)|p\s*[<≤=]\s*0\.\d+)",
    re.I,
)


@dataclass
class PaperParse:
    """Structured extraction from a paper PDF."""

    title: str
    abstract: str = ""
    methods: str = ""
    result_claims: list[str] = field(default_factory=list)
    data_links: list[str] = field(default_factory=list)
    code_links: list[str] = field(default_factory=list)
    doi: str | None = None
    page_count: int = 0
    raw_text_preview: str = ""
    full_text: str = ""
    sections: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_pdf(path: str | Path) -> PaperParse:
    """Extract title, methods, claims, and data/code URLs from a PDF."""
    pdf_path = Path(path)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    logger.info("Parsing PDF: %s", pdf_path)
    doc = fitz.open(pdf_path)
    try:
        pages = [page.get_text("text") for page in doc]
        page_count = doc.page_count
    finally:
        doc.close()

    full_text = "\n".join(pages)
    title = _guess_title(pages[0] if pages else "")
    sections = _split_sections(full_text)
    abstract = sections.get("abstract", "")[:4000]
    methods = sections.get("methods", "")[:8000]
    if not methods:
        # Fallback: grab paragraphs mentioning experiment/model/algorithm.
        methods = _heuristic_methods(full_text)

    urls = _URL_RE.findall(full_text)
    github = sorted(set(_GITHUB_RE.findall(full_text)))
    data_links = sorted(
        {
            u.rstrip(".,;")
            for u in urls
            if any(k in u.lower() for k in ("zenodo", "figshare", "dryad", "osf.io", "dataverse", "doi.org", "huggingface.co/datasets"))
        }
    )
    # Treat remaining non-github http links as potential data if they look like repos/archives.
    code_links = github[:]
    for u in urls:
        cleaned = u.rstrip(".,;")
        if "github.com" in cleaned.lower():
            continue
        if any(k in cleaned.lower() for k in ("gitlab", "bitbucket", "sourceforge", "codeberg")):
            code_links.append(cleaned)

    claims = _extract_claims(sections.get("results", "") or full_text)
    doi_match = _DOI_RE.search(full_text)
    doi = doi_match.group(0) if doi_match else None

    # Cap retained full text so audit modules can scan numbers without huge JSON dumps.
    full_cap = 200_000
    parsed = PaperParse(
        title=title,
        abstract=abstract,
        methods=methods,
        result_claims=claims,
        data_links=data_links,
        code_links=sorted(set(code_links)),
        doi=doi,
        page_count=page_count,
        raw_text_preview=full_text[:1500],
        full_text=full_text[:full_cap],
        sections={k: v[:2000] for k, v in sections.items()},
    )
    logger.info(
        "Parsed title=%r pages=%d claims=%d code_links=%d data_links=%d",
        parsed.title,
        parsed.page_count,
        len(parsed.result_claims),
        len(parsed.code_links),
        len(parsed.data_links),
    )
    return parsed


def _guess_title(first_page: str) -> str:
    lines = [ln.strip() for ln in first_page.splitlines() if ln.strip()]
    # Prefer text above Abstract / Introduction; avoid grabbing body sentences.
    cut = len(lines)
    for i, ln in enumerate(lines):
        if re.match(r"^(abstract|introduction|\d+\.\s*introduction)\b", ln, re.I):
            cut = i
            break
    header = lines[:cut] if cut else lines[:8]
    skip = re.compile(r"^(authors?:|arxiv|doi:|http)", re.I)
    candidates = [ln for ln in header if len(ln) > 10 and not skip.match(ln)]
    if candidates:
        # First substantial header line is usually the title on simple PDFs.
        return candidates[0][:300]
    fallback = [ln for ln in lines[:12] if len(ln) > 15 and not ln.lower().startswith("arxiv")]
    return (fallback[0] if fallback else (lines[0] if lines else "Untitled"))[:300]


def _split_sections(text: str) -> dict[str, str]:
    hits: list[tuple[int, str]] = []
    for name, pat in _SECTION_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append((m.start(), name))
    hits.sort()
    sections: dict[str, str] = {}
    for i, (start, name) in enumerate(hits):
        end = hits[i + 1][0] if i + 1 < len(hits) else len(text)
        # Drop the heading line itself.
        body = text[start:end]
        body = re.sub(r"^[^\n]*\n", "", body, count=1).strip()
        sections[name] = body
    return sections


def _heuristic_methods(text: str) -> str:
    chunks: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        if re.search(r"\b(we\s+(used|trained|implemented|measured)|algorithm|experiment|hyperparameter|dataset)\b", para, re.I):
            chunks.append(para.strip())
        if len(chunks) >= 5:
            break
    return "\n\n".join(chunks)[:8000]


def _extract_claims(text: str) -> list[str]:
    claims: list[str] = []
    for para in re.split(r"(?<=[.!?])\s+", text):
        para = para.strip()
        if len(para) < 40 or len(para) > 500:
            continue
        if _CLAIM_RE.search(para):
            claims.append(para)
        if len(claims) >= 10:
            break
    return claims

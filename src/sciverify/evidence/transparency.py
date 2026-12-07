"""Heuristic transparency / evidence-chain checklist over parsed paper fields."""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sciverify.parser.pdf_parser import PaperParse

logger = logging.getLogger(__name__)

_SEED_RE = re.compile(r"\b(random\s+seed|seed\s*=\s*\d+|fixed\s+seed|numpy\.random\.seed|torch\.manual_seed)\b", re.I)
_VERSION_RE = re.compile(
    r"\b(python\s*3\.\d+|pytorch\s*[\d.]+|tensorflow\s*[\d.]+|numpy\s*[\d.]+|"
    r"r\s*version\s*[\d.]+|scikit-learn\s*[\d.]+|cuda\s*[\d.]+)\b",
    re.I,
)
_DATA_RE = re.compile(r"\b(dataset|data\s+available|supplementary\s+data|zenodo|figshare|dryad|osf)\b", re.I)
_CODE_RE = re.compile(r"\b(source\s+code|github\.com|code\s+available|repository|gitlab)\b", re.I)
_ENV_RE = re.compile(r"\b(requirements\.txt|environment\.yml|dockerfile|conda|pip\s+install|docker)\b", re.I)


@dataclass
class ChecklistItem:
    key: str
    present: bool
    detail: str
    evidence: str = ""


@dataclass
class TransparencyResult:
    score: float  # 0–100
    items: list[ChecklistItem] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "items": [asdict(i) for i in self.items],
            "missing": self.missing,
            "recommendations": self.recommendations,
        }


def check_transparency(paper: PaperParse) -> TransparencyResult:
    """Score whether code/data/seed/software versions appear declared."""
    blob = "\n".join(
        [
            paper.abstract,
            paper.methods,
            paper.raw_text_preview,
            " ".join(paper.result_claims),
            " ".join(paper.data_links),
            " ".join(paper.code_links),
            " ".join(paper.sections.values()),
        ]
    )

    items = [
        ChecklistItem(
            key="code_link",
            present=bool(paper.code_links) or bool(_CODE_RE.search(blob)),
            detail="Public code repository linked or mentioned",
            evidence=(paper.code_links[0] if paper.code_links else _first_match(_CODE_RE, blob)),
        ),
        ChecklistItem(
            key="data_link",
            present=bool(paper.data_links) or bool(_DATA_RE.search(blob)),
            detail="Data availability statement or dataset link",
            evidence=(paper.data_links[0] if paper.data_links else _first_match(_DATA_RE, blob)),
        ),
        ChecklistItem(
            key="random_seed",
            present=bool(_SEED_RE.search(blob)),
            detail="Random seed / deterministic setup declared",
            evidence=_first_match(_SEED_RE, blob),
        ),
        ChecklistItem(
            key="software_version",
            present=bool(_VERSION_RE.search(blob)),
            detail="Software / library versions declared",
            evidence=_first_match(_VERSION_RE, blob),
        ),
        ChecklistItem(
            key="environment_spec",
            present=bool(_ENV_RE.search(blob)),
            detail="Environment / dependency file mentioned",
            evidence=_first_match(_ENV_RE, blob),
        ),
        ChecklistItem(
            key="methods_section",
            present=bool(paper.methods.strip()),
            detail="Methods text extracted",
            evidence=paper.methods[:160].replace("\n", " "),
        ),
    ]

    present_n = sum(1 for i in items if i.present)
    score = round(100.0 * present_n / len(items), 1)
    missing = [i.key for i in items if not i.present]
    recommendations = _recommendations(missing)

    result = TransparencyResult(score=score, items=items, missing=missing, recommendations=recommendations)
    logger.info("Transparency score=%.1f missing=%s", score, missing)
    return result


def _first_match(pat: re.Pattern[str], text: str) -> str:
    m = pat.search(text)
    if not m:
        return ""
    start = max(0, m.start() - 40)
    end = min(len(text), m.end() + 40)
    return text[start:end].replace("\n", " ").strip()


def _recommendations(missing: list[str]) -> list[str]:
    tips = {
        "code_link": "Add a public GitHub/GitLab URL and pin a release or commit SHA.",
        "data_link": "Deposit datasets on Zenodo/OSF/Figshare and cite the DOI in the paper.",
        "random_seed": "Report the random seed(s) used for training and evaluation splits.",
        "software_version": "List key library versions (Python, PyTorch/TF, CUDA, etc.).",
        "environment_spec": "Ship requirements.txt, environment.yml, or a Dockerfile.",
        "methods_section": "Expand the methods section with enough detail to re-implement the pipeline.",
    }
    return [tips[k] for k in missing if k in tips]

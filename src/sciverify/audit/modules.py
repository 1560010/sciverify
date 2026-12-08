"""Heuristic implementations for reasonableness audit modules.

Default `sciverify check` / web path only runs 数据 + 方法 + 文内数字关系.
Results / Conclusion / Robustness / Code reproduce remain here for optional
or future opt-in use; they are not wired into the default engine.

No API keys required. Modules reuse parser + evidence + reproduce outputs.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from sciverify.audit.types import AuditStatus, ModuleResult
from sciverify.evidence.transparency import TransparencyResult
from sciverify.parser.pdf_parser import PaperParse
from sciverify.reproduce.runner import ReproduceResult

logger = logging.getLogger(__name__)

# --- shared text helpers ----------------------------------------------------

_UNIT_RE = re.compile(
    r"\b("
    r"mg|kg|mm|cm|m|km|ms|s|Hz|kHz|MHz|GHz|°C|℃|K|"
    r"percent|%|ppm|bp|nt|aa|"
    r"accuracy|precision|recall|F1|AUC|RMSE|MAE|BLEU|perplexity"
    r")\b",
    re.I,
)
_STAT_RE = re.compile(
    r"\b("
    r"t-?test|anova|chi-?square|wilcoxon|mann-?whitney|regression|"
    r"confidence\s+interval|bayesian|bootstrap|permutation\s+test|"
    r"p\s*[<≤=]\s*0\.\d+|p-?value|significant(ly)?"
    r")\b",
    re.I,
)
_FORMULA_RE = re.compile(
    r"("
    r"[=≈≤≥]\s*[\d.]+|"
    r"\\frac\{|"
    r"\b(loss|objective|likelihood|gradient)\s*[=:]|"
    r"\b(mean|variance|std(?:ev)?)\s*[=\(]"
    r")",
    re.I,
)
_FIGURE_RE = re.compile(r"\b(fig(?:ure)?\.?\s*\d+|table\s*\d+|plot|heatmap|scatterplot)\b", re.I)
_OVERCLAIM_RE = re.compile(
    r"\b("
    r"prove[sd]?|definitively|irrefutably|always|never|causally\s+proves|"
    r"guarantees?|universally|without\s+exception|the\s+only\s+explanation"
    r")\b",
    re.I,
)
_HEDGE_RE = re.compile(
    r"\b("
    r"suggest(?:s|ed)?|may|might|appear(?:s|ed)?|consistent\s+with|"
    r"preliminary|limitations?|further\s+work|cautiously|possibly|"
    r"we\s+hypothesize|correlat(?:e|ion)"
    r")\b",
    re.I,
)
_ROBUST_RE = re.compile(
    r"\b("
    r"sensitivity\s+analysis|ablation|robust(?:ness)?|"
    r"hyperparameter\s+(sweep|search|grid)|leave-?one-?out|"
    r"cross-?validation|bootstrap|perturbation|noise\s+injection|"
    r"alternative\s+(seed|split|threshold|parameter)"
    r")\b",
    re.I,
)
_PARAM_RE = re.compile(
    r"\b("
    r"hyperparameter|learning\s+rate|batch\s+size|threshold|"
    r"regularization|dropout|epoch|seed|k\s*=\s*\d+"
    r")\b",
    re.I,
)
_PROPRIETARY_RE = re.compile(
    r"\b("
    r"proprietary|cannot\s+be\s+shared|private\s+data|omitted\s+due\s+to\s+space|"
    r"black[\s-]?box|trade\s*secret|confidential"
    r")\b",
    re.I,
)
_DATA_HOST_RE = re.compile(
    r"(zenodo|figshare|dryad|osf\.io|dataverse|huggingface\.co/datasets|doi\.org)",
    re.I,
)
_ARTIFACT_GLOBS = (
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.svg",
    "*.pdf",
    "*.csv",
    "*.tsv",
    "figures/**/*",
    "plots/**/*",
    "results/**/*",
    "output/**/*",
)


def _paper_blob(paper: PaperParse) -> str:
    return "\n".join(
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


def _snip(text: str, pat: re.Pattern[str], *, pad: int = 48) -> str:
    m = pat.search(text)
    if not m:
        return ""
    start = max(0, m.start() - pad)
    end = min(len(text), m.end() + pad)
    return text[start:end].replace("\n", " ").strip()


def _evidence_list(*parts: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        if not p:
            continue
        key = p.strip()
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


# --- modules ----------------------------------------------------------------


def audit_data(
    paper: PaperParse,
    transparency: TransparencyResult,
    number_relations: ModuleResult | None = None,
) -> ModuleResult:
    """Data: primarily fabrication suspicion from in-paper numbers; availability secondary."""
    blob = _paper_blob(paper)
    data_item = next((i for i in transparency.items if i.key == "data_link"), None)
    has_link = bool(paper.data_links)
    has_host = any(_DATA_HOST_RE.search(u) for u in paper.data_links)
    mentions_data = bool(data_item and data_item.present) or bool(
        re.search(r"\b(dataset|data\s+available|supplementary\s+data)\b", blob, re.I)
    )
    proprietary = bool(_PROPRIETARY_RE.search(blob))
    evidence = _evidence_list(
        *(paper.data_links[:3]),
        data_item.evidence if data_item and data_item.evidence else "",
        _snip(blob, _PROPRIETARY_RE) if proprietary else "",
    )

    # Primary driver: 文内数字关系 / fraud-suspicion signals.
    nr_status = number_relations.status if number_relations else None
    if number_relations and number_relations.evidence:
        for line in number_relations.evidence[:6]:
            evidence.append(f"数字关系: {line}")

    if nr_status == AuditStatus.FAIL:
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.FAIL,
            rationale=(
                "文内数字关系发现不一致或造假嫌疑信号（重复行/不可能比例/算术矛盾等）；"
                "数据得分以下调为主。"
            ),
            evidence=evidence,
        )
    if nr_status == AuditStatus.WARN:
        # Soft availability still mentioned but does not override numeric suspicion.
        avail = ""
        if proprietary and not has_link:
            avail = " 另：数据疑似专有且无公开链接。"
        elif not mentions_data and not has_link:
            avail = " 另：未见数据可用性声明。"
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.WARN,
            rationale=(
                "文内数字存在可疑模式（相关/重复/过圆整等），需人工复核造假风险。" + avail
            ),
            evidence=evidence,
        )

    # Fallback when numeric checks passed or were skipped: light availability heuristics.
    if nr_status == AuditStatus.PASS:
        if proprietary and not has_link:
            return ModuleResult(
                key="data",
                title="数据",
                status=AuditStatus.WARN,
                rationale=(
                    "数字关系未见硬性矛盾，但数据疑似专有/未公开；可用性偏弱。"
                ),
                evidence=evidence,
            )
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.PASS,
            rationale=(
                "文内数字关系未见明显造假嫌疑"
                + ("; public data URL present." if has_link and has_host else "。")
            ),
            evidence=evidence,
        )

    # NR skipped / absent — availability-only path (legacy soft signals).
    if has_link and has_host and not proprietary:
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.PASS,
            rationale="Public archive/data URL found; numeric fraud checks skipped or thin.",
            evidence=evidence,
        )
    if proprietary and not has_link:
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.FAIL,
            rationale="Data appears withheld or proprietary with no public access link.",
            evidence=evidence,
        )
    if has_link and not has_host:
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.WARN,
            rationale="Data URL present but not a recognized public archive host.",
            evidence=evidence,
        )
    if mentions_data and not has_link:
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.WARN,
            rationale="Dataset mentioned without an extractable public data URL.",
            evidence=evidence,
        )
    if not mentions_data and not has_link:
        return ModuleResult(
            key="data",
            title="数据",
            status=AuditStatus.WARN,
            rationale=(
                "数字检查信号不足，且未见数据可用性声明；无法确认数据可信度。"
            ),
            evidence=evidence,
        )
    return ModuleResult(
        key="data",
        title="数据",
        status=AuditStatus.WARN,
        rationale="Partial data signals; verify authenticity and completeness manually.",
        evidence=evidence,
    )


def audit_method(paper: PaperParse, transparency: TransparencyResult) -> ModuleResult:
    """Method: are formulas, units, and statistical methods reasonably declared?"""
    methods = paper.methods or paper.sections.get("methods", "")
    # Prefer methods text for opacity checks; scan paper-wide for stats/units/formulas.
    full = _paper_blob(paper)
    blob = methods or full
    has_methods = bool(methods.strip())
    has_stats = bool(_STAT_RE.search(full))
    has_units = bool(_UNIT_RE.search(full))
    has_formula = bool(_FORMULA_RE.search(full))
    proprietary = bool(_PROPRIETARY_RE.search(blob))
    soft_ver = next((i for i in transparency.items if i.key == "software_version"), None)
    evidence = _evidence_list(
        methods[:200].replace("\n", " ") if methods else "",
        _snip(full, _STAT_RE),
        _snip(full, _UNIT_RE),
        _snip(full, _FORMULA_RE),
        soft_ver.evidence if soft_ver and soft_ver.evidence else "",
    )

    if not has_methods:
        return ModuleResult(
            key="method",
            title="方法",
            status=AuditStatus.FAIL,
            rationale="No methods text extracted; cannot assess formulas, units, or stats.",
            evidence=evidence,
        )
    if proprietary and not (has_stats or has_formula):
        return ModuleResult(
            key="method",
            title="方法",
            status=AuditStatus.FAIL,
            rationale="Methods language looks opaque/proprietary with little statistical detail.",
            evidence=evidence,
        )

    signals = sum([has_stats, has_units, has_formula, bool(soft_ver and soft_ver.present)])
    if signals >= 2:
        return ModuleResult(
            key="method",
            title="方法",
            status=AuditStatus.PASS,
            rationale="Methods text includes multiple of: stats language, units/metrics, formulas, software versions.",
            evidence=evidence,
        )
    if signals == 1:
        return ModuleResult(
            key="method",
            title="方法",
            status=AuditStatus.WARN,
            rationale="Methods present but thin on formulas/units/statistical detail.",
            evidence=evidence,
        )
    return ModuleResult(
        key="method",
        title="方法",
        status=AuditStatus.WARN,
        rationale="Methods section found without clear stats, units, formula, or version signals.",
        evidence=evidence,
    )


def audit_code_reproduce(reproduce: ReproduceResult, paper: PaperParse) -> ModuleResult:
    """Code reproduce: wrap/extend the existing reproduce module outcome."""
    evidence = _evidence_list(
        reproduce.repo_url or "",
        f"backend={reproduce.backend}" if reproduce.backend else "",
        reproduce.command or "",
        reproduce.error or "",
        *(paper.code_links[:2]),
        *reproduce.notes[:3],
    )

    if not reproduce.attempted:
        if paper.code_links:
            return ModuleResult(
                key="code_reproduce",
                title="Code reproduce",
                status=AuditStatus.SKIPPED,
                rationale=(
                    "Code link(s) found in the PDF but reproduce was not run "
                    "(pass --repo to attempt a re-run)."
                ),
                evidence=evidence,
            )
        return ModuleResult(
            key="code_reproduce",
            title="Code reproduce",
            status=AuditStatus.SKIPPED,
            rationale="No --repo provided and no code URL to auto-run; reproduce skipped.",
            evidence=evidence,
        )

    if reproduce.success:
        return ModuleResult(
            key="code_reproduce",
            title="Code reproduce",
            status=AuditStatus.PASS,
            rationale=f"Clone/run succeeded via {reproduce.backend} backend.",
            evidence=evidence,
        )

    # Attempted but failed
    if reproduce.error == "git clone failed":
        status = AuditStatus.FAIL
        rationale = "git clone failed; analysis workflow could not be re-run."
    elif "entrypoint" in (reproduce.error or "").lower():
        status = AuditStatus.WARN
        rationale = "Repo cloned but no runnable entrypoint was guessed."
    else:
        status = AuditStatus.FAIL
        rationale = f"Reproduce attempt failed ({reproduce.error or 'unknown error'})."
    return ModuleResult(
        key="code_reproduce",
        title="Code reproduce",
        status=status,
        rationale=rationale,
        evidence=evidence,
    )


def _repo_artifacts(reproduce: ReproduceResult) -> list[str]:
    """List figure/table-like artifacts under a successful clone workdir."""
    if not reproduce.workdir:
        return []
    root = Path(reproduce.workdir) / "repo"
    if not root.is_dir():
        root = Path(reproduce.workdir)
    if not root.is_dir():
        return []
    found: list[str] = []
    for pattern in _ARTIFACT_GLOBS:
        for path in root.glob(pattern):
            if path.is_file() and path.suffix.lower() in {
                ".png",
                ".jpg",
                ".jpeg",
                ".svg",
                ".pdf",
                ".csv",
                ".tsv",
            }:
                # Skip nested venv / site-packages noise.
                parts = {p.lower() for p in path.parts}
                if parts & {"site-packages", ".sciverify-venv", ".git", "node_modules"}:
                    continue
                found.append(str(path.relative_to(root)))
                if len(found) >= 12:
                    return found
    return found


def audit_results(paper: PaperParse, reproduce: ReproduceResult) -> ModuleResult:
    """Results: can core charts/tables plausibly be regenerated?"""
    blob = _paper_blob(paper)
    figure_hits = _FIGURE_RE.findall(blob)
    claims = paper.result_claims
    artifacts = _repo_artifacts(reproduce) if reproduce.attempted else []
    evidence = _evidence_list(
        *(claims[:2]),
        _snip(blob, _FIGURE_RE),
        *(f"artifact:{a}" for a in artifacts[:5]),
        f"reproduce_success={reproduce.success}" if reproduce.attempted else "",
    )

    if not claims and not figure_hits:
        return ModuleResult(
            key="results",
            title="Results",
            status=AuditStatus.SKIPPED,
            rationale="No figure/table references or result-like claims detected to regenerate.",
            evidence=evidence,
        )

    if reproduce.attempted and reproduce.success and artifacts:
        return ModuleResult(
            key="results",
            title="Results",
            status=AuditStatus.PASS,
            rationale=(
                "Reproduce succeeded and plot/table-like artifacts were found in the repo; "
                "numeric equality with the paper is not verified."
            ),
            evidence=evidence,
        )
    if reproduce.attempted and reproduce.success:
        return ModuleResult(
            key="results",
            title="Results",
            status=AuditStatus.WARN,
            rationale=(
                "Reproduce succeeded but no chart/table artifacts were found; "
                "core figures may not be regenerable from the guessed entrypoint."
            ),
            evidence=evidence,
        )
    if reproduce.attempted and not reproduce.success:
        return ModuleResult(
            key="results",
            title="Results",
            status=AuditStatus.FAIL,
            rationale="Paper claims figures/results but the reproduce attempt failed.",
            evidence=evidence,
        )
    # No reproduce attempt: heuristic-only
    if figure_hits or claims:
        return ModuleResult(
            key="results",
            title="Results",
            status=AuditStatus.WARN,
            rationale=(
                "Result/figure claims detected, but regeneration was not attempted "
                "(provide --repo to check artifacts)."
            ),
            evidence=evidence,
        )
    return ModuleResult(
        key="results",
        title="Results",
        status=AuditStatus.SKIPPED,
        rationale="Insufficient signals to audit result regeneration.",
        evidence=evidence,
    )


def audit_conclusion(paper: PaperParse, transparency: TransparencyResult) -> ModuleResult:
    """Conclusion: do claims exceed the supporting evidence?"""
    discussion = paper.sections.get("discussion", "") or ""
    blob = "\n".join([discussion, " ".join(paper.result_claims), paper.abstract])
    if not blob.strip():
        blob = _paper_blob(paper)

    overclaims = list(_OVERCLAIM_RE.finditer(blob))
    hedges = list(_HEDGE_RE.finditer(blob))
    has_claims = bool(paper.result_claims)
    score = transparency.score
    evidence = _evidence_list(
        discussion[:200].replace("\n", " ") if discussion else "",
        *(paper.result_claims[:2]),
        _snip(blob, _OVERCLAIM_RE),
        _snip(blob, _HEDGE_RE),
        f"transparency_score={score}",
    )

    if not has_claims and not discussion.strip():
        return ModuleResult(
            key="conclusion",
            title="Conclusion",
            status=AuditStatus.SKIPPED,
            rationale="No discussion/conclusion or result claims available to audit.",
            evidence=evidence,
        )

    if overclaims and score < 50:
        return ModuleResult(
            key="conclusion",
            title="Conclusion",
            status=AuditStatus.FAIL,
            rationale=(
                "Strong/absolute language found while transparency evidence is weak "
                f"(score {score}/100)."
            ),
            evidence=evidence,
        )
    if overclaims and not hedges:
        return ModuleResult(
            key="conclusion",
            title="Conclusion",
            status=AuditStatus.WARN,
            rationale="Absolute phrasing without hedging; conclusions may overreach the evidence.",
            evidence=evidence,
        )
    if score < 40 and has_claims:
        return ModuleResult(
            key="conclusion",
            title="Conclusion",
            status=AuditStatus.WARN,
            rationale=(
                f"Result claims present but transparency score is low ({score}/100); "
                "support for conclusions looks incomplete."
            ),
            evidence=evidence,
        )
    if hedges or score >= 50:
        return ModuleResult(
            key="conclusion",
            title="Conclusion",
            status=AuditStatus.PASS,
            rationale="Conclusions appear hedged and/or backed by a reasonable transparency trail.",
            evidence=evidence,
        )
    return ModuleResult(
        key="conclusion",
        title="Conclusion",
        status=AuditStatus.WARN,
        rationale="Unable to confirm that conclusions stay within evidence support.",
        evidence=evidence,
    )


def audit_robustness(paper: PaperParse) -> ModuleResult:
    """Robustness: do conclusions mention holding under parameter changes?"""
    blob = _paper_blob(paper)
    robust = bool(_ROBUST_RE.search(blob))
    params = bool(_PARAM_RE.search(blob))
    evidence = _evidence_list(_snip(blob, _ROBUST_RE), _snip(blob, _PARAM_RE))

    if robust:
        return ModuleResult(
            key="robustness",
            title="Robustness",
            status=AuditStatus.PASS,
            rationale="Sensitivity/ablation/robustness language detected in the paper text.",
            evidence=evidence,
        )
    if params:
        return ModuleResult(
            key="robustness",
            title="Robustness",
            status=AuditStatus.WARN,
            rationale=(
                "Parameters/hyperparameters mentioned without sensitivity or ablation analysis."
            ),
            evidence=evidence,
        )
    return ModuleResult(
        key="robustness",
        title="Robustness",
        status=AuditStatus.WARN,
        rationale="No sensitivity analysis, ablation, or robustness checks detected.",
        evidence=evidence,
    )

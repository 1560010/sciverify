"""Tests for number-relations-only default audit."""

from __future__ import annotations

from pathlib import Path

from sciverify.audit import AuditStatus, aggregate_status, run_audit
from sciverify.audit.engine import DEFAULT_AUDIT_KEYS
from sciverify.audit.modules import (
    audit_code_reproduce,
    audit_conclusion,
    audit_results,
    audit_robustness,
)
from sciverify.audit.types import ModuleResult
from sciverify.evidence import check_transparency
from sciverify.parser import parse_pdf
from sciverify.parser.pdf_parser import PaperParse
from sciverify.report import render_markdown_report
from sciverify.reproduce.runner import ReproduceResult

FIXTURE = Path(__file__).parent / "fixtures" / "sample_paper.pdf"


def test_aggregate_status_worst_wins() -> None:
    modules = [
        ModuleResult("a", "A", AuditStatus.PASS, "ok"),
        ModuleResult("b", "B", AuditStatus.WARN, "maybe"),
        ModuleResult("c", "C", AuditStatus.SKIPPED, "n/a"),
    ]
    assert aggregate_status(modules) == AuditStatus.WARN

    modules.append(ModuleResult("d", "D", AuditStatus.FAIL, "bad"))
    assert aggregate_status(modules) == AuditStatus.FAIL

    assert aggregate_status([ModuleResult("x", "X", AuditStatus.SKIPPED, "n/a")]) == AuditStatus.SKIPPED


def test_run_audit_default_is_number_relations_only() -> None:
    paper = parse_pdf(FIXTURE)
    audit = run_audit(paper)

    assert len(audit.modules) == 1
    keys = [m.key for m in audit.modules]
    assert keys == list(DEFAULT_AUDIT_KEYS)
    assert keys == ["number_relations"]
    assert audit.modules[0].title == "文内数字关系"
    assert audit.summary_status in {
        AuditStatus.PASS,
        AuditStatus.WARN,
        AuditStatus.FAIL,
        AuditStatus.SKIPPED,
    }

    by = audit.by_key()
    assert set(by) == {"number_relations"}
    for removed in ("data", "method", "code_reproduce", "results", "conclusion", "robustness"):
        assert removed not in by


def test_run_audit_flags_inconsistent_numbers() -> None:
    paper = PaperParse(
        title="Fabricated-looking",
        full_text="We claim 10 + 10 = 50 and accuracy share was 150%.",
        data_links=["https://zenodo.org/record/1"],
    )
    audit = run_audit(paper)
    by = audit.by_key()
    assert by["number_relations"].status == AuditStatus.FAIL


def test_optional_modules_still_callable() -> None:
    """Non-default helpers remain importable; default path does not call them."""
    paper = PaperParse(title="t", code_links=["https://github.com/x/y"])
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(
        attempted=True,
        success=True,
        backend="venv",
        repo_url="https://github.com/x/y",
        command="python main.py",
        notes=["ok"],
    )
    assert audit_code_reproduce(reproduce, paper).status == AuditStatus.PASS
    assert audit_results(paper, reproduce).status in {
        AuditStatus.PASS,
        AuditStatus.WARN,
        AuditStatus.FAIL,
        AuditStatus.SKIPPED,
    }
    robust = PaperParse(
        title="t",
        methods="We ran a sensitivity analysis and ablation over learning rate.",
        result_claims=["Our results show stable gains under leave-one-out."],
    )
    assert audit_robustness(robust).status == AuditStatus.PASS
    assert audit_conclusion(robust, transparency).status in {
        AuditStatus.PASS,
        AuditStatus.WARN,
        AuditStatus.FAIL,
        AuditStatus.SKIPPED,
    }


def test_audit_in_markdown_and_json_shape() -> None:
    from sciverify.scoring import compute_scores

    paper = parse_pdf(FIXTURE)
    audit = run_audit(paper)
    scores = compute_scores(audit)
    md = render_markdown_report(paper, pdf_path=FIXTURE, audit=audit, scores=scores)
    assert "Score (得分)" in md
    assert "文内数字关系" in md
    assert "Transparency score" not in md
    assert "Robustness" not in md
    assert "Code reproduce" not in md
    assert "Conclusion" not in md

    payload = audit.to_dict()
    assert payload["summary_status"] in {"pass", "warn", "fail", "skipped"}
    assert len(payload["modules"]) == 1
    assert payload["modules"][0]["key"] == "number_relations"

"""Tests for numbers-focused default audit (数据 / 方法 / 文内数字关系)."""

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
LOW = Path(__file__).resolve().parents[1] / "examples" / "low_transparency.pdf"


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


def test_run_audit_default_is_numbers_focused() -> None:
    paper = parse_pdf(FIXTURE)
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped", notes=["n/a"])
    audit = run_audit(paper, transparency, reproduce)

    assert len(audit.modules) == 3
    keys = [m.key for m in audit.modules]
    assert keys == list(DEFAULT_AUDIT_KEYS)
    assert keys == ["data", "method", "number_relations"]
    assert [m.title for m in audit.modules] == ["数据", "方法", "文内数字关系"]
    assert all(isinstance(m.status, AuditStatus) for m in audit.modules)
    assert audit.summary_status in {
        AuditStatus.PASS,
        AuditStatus.WARN,
        AuditStatus.FAIL,
        AuditStatus.SKIPPED,
    }

    by = audit.by_key()
    assert by["data"].status == AuditStatus.PASS
    assert by["method"].status == AuditStatus.PASS
    assert by["number_relations"].title == "文内数字关系"
    assert by["number_relations"].status in {
        AuditStatus.PASS,
        AuditStatus.WARN,
        AuditStatus.FAIL,
        AuditStatus.SKIPPED,
    }
    for removed in ("code_reproduce", "results", "conclusion", "robustness"):
        assert removed not in by


def test_run_audit_low_transparency_flags_data() -> None:
    paper = parse_pdf(LOW)
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped")
    audit = run_audit(paper, transparency, reproduce)
    by = audit.by_key()
    # Data is driven mainly by number-relation fraud signals; thin/low papers
    # without hard numeric fails land as warn (not a transparency checklist).
    assert by["data"].status in {AuditStatus.WARN, AuditStatus.FAIL}
    assert set(by) == {"data", "method", "number_relations"}


def test_data_module_follows_number_relation_failures() -> None:
    paper = PaperParse(
        title="Fabricated-looking",
        full_text="We claim 10 + 10 = 50 and accuracy share was 150%.",
        data_links=["https://zenodo.org/record/1"],
    )
    transparency = check_transparency(paper)
    audit = run_audit(paper, transparency, ReproduceResult(attempted=False, success=False, backend="skipped"))
    by = audit.by_key()
    assert by["number_relations"].status == AuditStatus.FAIL
    assert by["data"].status == AuditStatus.FAIL


def test_optional_modules_still_callable() -> None:
    """Removed-from-default helpers remain importable for opt-in / future use."""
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

    fail_repro = ReproduceResult(
        attempted=True,
        success=False,
        backend="none",
        repo_url="https://github.com/x/y",
        error="git clone failed",
    )
    assert audit_code_reproduce(fail_repro, paper).status == AuditStatus.FAIL

    results_paper = PaperParse(
        title="t",
        result_claims=["We find that accuracy significantly improved (p < 0.01)."],
        methods="Figure 1 shows the ROC curve.",
    )
    assert audit_results(results_paper, reproduce).status in {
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
    assert audit_conclusion(robust, check_transparency(robust)).status in {
        AuditStatus.PASS,
        AuditStatus.WARN,
        AuditStatus.FAIL,
        AuditStatus.SKIPPED,
    }


def test_results_pass_with_artifacts(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "figures").mkdir(parents=True)
    (repo / "figures" / "fig1.png").write_bytes(b"\x89PNG\r\n")
    paper = PaperParse(
        title="t",
        result_claims=["We find that accuracy significantly improved (p < 0.01)."],
        methods="Figure 1 shows the ROC curve.",
    )
    reproduce = ReproduceResult(
        attempted=True,
        success=True,
        backend="venv",
        workdir=str(tmp_path),
    )
    assert audit_results(paper, reproduce).status == AuditStatus.PASS


def test_audit_in_markdown_and_json_shape() -> None:
    from sciverify.scoring import compute_scores

    paper = parse_pdf(FIXTURE)
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped", notes=["n/a"])
    audit = run_audit(paper, transparency, reproduce)
    scores = compute_scores(audit)
    md = render_markdown_report(
        paper, transparency, reproduce, pdf_path=FIXTURE, audit=audit, scores=scores
    )
    assert "Score (得分)" in md
    assert "| Module | Status | Rationale | Evidence |" in md
    assert "数据" in md and "方法" in md and "文内数字关系" in md
    assert "Robustness" not in md
    assert "Code reproduce" not in md
    assert "Conclusion" not in md
    assert "Transparency score" not in md

    payload = audit.to_dict()
    assert payload["summary_status"] in {"pass", "warn", "fail", "skipped"}
    assert len(payload["modules"]) == 3
    assert {m["status"] for m in payload["modules"]} <= {"pass", "warn", "fail", "skipped"}
    assert "文内数字关系" in md

"""Tests for six-module reasonableness audit scoring/status aggregation."""

from __future__ import annotations

from pathlib import Path

from sciverify.audit import AuditStatus, aggregate_status, run_audit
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


def test_run_audit_sample_paper_has_core_modules_plus_numbers() -> None:
    paper = parse_pdf(FIXTURE)
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped", notes=["n/a"])
    audit = run_audit(paper, transparency, reproduce)

    assert len(audit.modules) == 7
    keys = [m.key for m in audit.modules]
    assert keys == [
        "data",
        "method",
        "code_reproduce",
        "results",
        "conclusion",
        "robustness",
        "number_relations",
    ]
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
    assert by["code_reproduce"].status == AuditStatus.SKIPPED
    assert by["results"].status == AuditStatus.WARN  # claims present, no --repo
    assert by["conclusion"].status == AuditStatus.PASS
    # sample paper has seed/params language but no sensitivity analysis
    assert by["robustness"].status == AuditStatus.WARN
    assert by["number_relations"].title == "文内数字关系"
    assert by["number_relations"].status in {
        AuditStatus.PASS,
        AuditStatus.WARN,
        AuditStatus.FAIL,
        AuditStatus.SKIPPED,
    }


def test_run_audit_low_transparency_flags_data() -> None:
    paper = parse_pdf(LOW)
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped")
    audit = run_audit(paper, transparency, reproduce)
    by = audit.by_key()
    assert by["data"].status == AuditStatus.FAIL
    assert by["conclusion"].status in {AuditStatus.WARN, AuditStatus.FAIL}


def test_code_reproduce_wraps_success() -> None:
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
    audit = run_audit(paper, transparency, reproduce)
    assert audit.by_key()["code_reproduce"].status == AuditStatus.PASS


def test_code_reproduce_fail_on_clone_error() -> None:
    paper = PaperParse(title="t")
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(
        attempted=True,
        success=False,
        backend="none",
        repo_url="https://github.com/x/y",
        error="git clone failed",
    )
    audit = run_audit(paper, transparency, reproduce)
    assert audit.by_key()["code_reproduce"].status == AuditStatus.FAIL


def test_results_pass_with_artifacts(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "figures").mkdir(parents=True)
    (repo / "figures" / "fig1.png").write_bytes(b"\x89PNG\r\n")
    paper = PaperParse(
        title="t",
        result_claims=["We find that accuracy significantly improved (p < 0.01)."],
        methods="Figure 1 shows the ROC curve.",
    )
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(
        attempted=True,
        success=True,
        backend="venv",
        workdir=str(tmp_path),
    )
    audit = run_audit(paper, transparency, reproduce)
    assert audit.by_key()["results"].status == AuditStatus.PASS


def test_robustness_pass_on_sensitivity_language() -> None:
    paper = PaperParse(
        title="t",
        methods="We ran a sensitivity analysis and ablation over learning rate.",
        result_claims=["Our results show stable gains under leave-one-out."],
    )
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped")
    audit = run_audit(paper, transparency, reproduce)
    assert audit.by_key()["robustness"].status == AuditStatus.PASS


def test_audit_in_markdown_and_json_shape() -> None:
    paper = parse_pdf(FIXTURE)
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped", notes=["n/a"])
    audit = run_audit(paper, transparency, reproduce)
    md = render_markdown_report(paper, transparency, reproduce, pdf_path=FIXTURE, audit=audit)
    assert "## Audit" in md
    assert "| Module | Status | Rationale | Evidence |" in md
    assert "Data" in md and "Robustness" in md

    payload = audit.to_dict()
    assert payload["summary_status"] in {"pass", "warn", "fail", "skipped"}
    assert len(payload["modules"]) == 7
    assert {m["status"] for m in payload["modules"]} <= {"pass", "warn", "fail", "skipped"}
    assert "文内数字关系" in md

"""Tests for internal numeric-relation consistency (文内数字关系)."""

from __future__ import annotations

from sciverify.audit import AuditStatus, analyze_number_relations, audit_number_relations, run_audit
from sciverify.evidence import check_transparency
from sciverify.parser.pdf_parser import PaperParse
from sciverify.report import render_markdown_report
from sciverify.reproduce.runner import ReproduceResult


def test_percent_of_detects_inconsistency() -> None:
    text = "The treated arm was 25% of 200 = 40 patients in the analysis set."
    result = analyze_number_relations(text)
    fails = [f for f in result.findings if f.kind == "percent_of" and f.status == AuditStatus.FAIL]
    assert fails, result.findings
    assert fails[0].expected == 50.0
    assert fails[0].observed == 40.0


def test_percent_of_passes_when_consistent() -> None:
    text = "Responders were 25% of 200 = 50 patients overall."
    result = analyze_number_relations(text)
    hits = [f for f in result.findings if f.kind == "percent_of"]
    assert hits and hits[0].status == AuditStatus.PASS


def test_part_total_pct_and_sum() -> None:
    text = "We enrolled 40 out of 200 (20%). Also 12 + 8 = 20 in the pooled arm."
    result = analyze_number_relations(text)
    assert any(f.kind == "part_total_pct" and f.status == AuditStatus.PASS for f in result.findings)
    assert any(f.kind == "sum_equation" and f.status == AuditStatus.PASS for f in result.findings)


def test_sum_equation_fail() -> None:
    text = "Budget identity check: 10 + 15 = 30 dollars were allocated."
    result = analyze_number_relations(text)
    fails = [f for f in result.findings if f.kind == "sum_equation" and f.status == AuditStatus.FAIL]
    assert fails


def test_relative_change_pct() -> None:
    text = "Accuracy increased from 50 to 75 (50%)."
    result = analyze_number_relations(text)
    assert any(f.kind == "relative_change_pct" and f.status == AuditStatus.PASS for f in result.findings)

    bad = analyze_number_relations("Accuracy increased from 50 to 75 (10%).")
    assert any(f.kind == "relative_change_pct" and f.status == AuditStatus.FAIL for f in bad.findings)


def test_r2_p_beta_clusters() -> None:
    text = (
        "Linear regression shows a weak but significant dependence "
        "(R2 = 0.02–0.15, p < 0.01). The path coefficient was β = −0.37, p < 0.001."
    )
    result = analyze_number_relations(text)
    assert any(f.kind == "r2_bounds" and f.status == AuditStatus.PASS for f in result.findings)
    assert any(f.kind == "p_bounds" and f.status == AuditStatus.PASS for f in result.findings)
    assert any(f.kind == "beta_magnitude" and f.status == AuditStatus.PASS for f in result.findings)

    bad = analyze_number_relations("We report R2 = 1.40 and β = 4.2 with p = 1.5.")
    assert any(f.kind == "r2_bounds" and f.status == AuditStatus.FAIL for f in bad.findings)
    assert any(f.kind == "p_bounds" and f.status == AuditStatus.FAIL for f in bad.findings)
    assert any(f.kind == "beta_magnitude" and f.status == AuditStatus.FAIL for f in bad.findings)


def test_range_order_fail() -> None:
    text = "Temperatures spanned 12–5 °C during the night transect."
    result = analyze_number_relations(text)
    assert any(f.kind == "range_order" and f.status == AuditStatus.FAIL for f in result.findings)


def test_doi_hyphens_not_flagged_as_ranges() -> None:
    text = (
        "See https://doi.org/10.1186/s13717-016-0063-3 and "
        "https://doi.org/10.1007/s00382-015-2741-8 for climate forcing. "
        "R2 = 0.12, p < 0.01."
    )
    result = analyze_number_relations(text)
    assert not any(f.kind == "range_order" and f.status == AuditStatus.FAIL for f in result.findings)


def test_table_column_sum() -> None:
    text = """
Group A   10  20  30
Group B   5   15  25
Total     15  35  55
"""
    result = analyze_number_relations(text)
    assert any(f.kind == "table_column_sum" and f.status == AuditStatus.PASS for f in result.findings)

    bad = analyze_number_relations(
        """
Group A   10  20  30
Group B   5   15  25
Total     15  30  55
"""
    )
    assert any(f.kind == "table_column_sum" and f.status == AuditStatus.FAIL for f in bad.findings)


def test_pct_partition() -> None:
    text = "The sample was composed of A (40%), B (35%), and C (25%) respectively."
    result = analyze_number_relations(text)
    assert any(f.kind == "pct_partition" and f.status == AuditStatus.PASS for f in result.findings)

    warn = analyze_number_relations(
        "The sample was composed of A (40%), B (35%), and C (15%) respectively."
    )
    assert any(f.kind == "pct_partition" and f.status == AuditStatus.WARN for f in warn.findings)


def test_audit_module_on_paper_and_report_label() -> None:
    paper = PaperParse(
        title="Fixture",
        full_text=(
            "Results. Accuracy increased from 40 to 50 (25%). "
            "R2 = 0.42, p < 0.01, β = +0.19. "
            "We enrolled 50 out of 200 (25%)."
        ),
        result_claims=["Accuracy increased from 40 to 50 (25%)."],
    )
    mod = audit_number_relations(paper)
    assert mod.key == "number_relations"
    assert mod.title == "文内数字关系"
    assert mod.status == AuditStatus.PASS
    assert mod.evidence

    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped")
    audit = run_audit(paper, transparency, reproduce)
    assert audit.by_key()["number_relations"].status == AuditStatus.PASS
    md = render_markdown_report(paper, transparency, reproduce, pdf_path="x.pdf", audit=audit)
    assert "文内数字关系" in md


def test_module_fail_propagates_to_summary() -> None:
    paper = PaperParse(
        title="Bad nums",
        full_text="We claim 10 + 10 = 50 and R2 = 2.5 with p = 2.",
    )
    transparency = check_transparency(paper)
    reproduce = ReproduceResult(attempted=False, success=False, backend="skipped")
    audit = run_audit(paper, transparency, reproduce)
    assert audit.by_key()["number_relations"].status == AuditStatus.FAIL
    assert audit.summary_status == AuditStatus.FAIL


def test_duplicate_table_rows_flagged() -> None:
    text = """
Group A   10  20  30  40
Group B   10  20  30  40
Group C   11  21  31  41
"""
    result = analyze_number_relations(text)
    assert any(f.kind == "duplicate_row" and f.status == AuditStatus.FAIL for f in result.findings)


def test_column_correlation_warn() -> None:
    # Col2 = 2 * Col1 exactly across rows → near-perfect correlation.
    text = """
R1   1  2  9
R2   2  4  8
R3   3  6  7
R4   4  8  6
R5   5  10 5
"""
    result = analyze_number_relations(text)
    assert any(f.kind == "column_correlation" and f.status == AuditStatus.WARN for f in result.findings)


def test_impossible_share_percentage() -> None:
    text = "The proportion of responders accounted for 150% of the cohort."
    result = analyze_number_relations(text)
    assert any(f.kind == "impossible_pct" and f.status == AuditStatus.FAIL for f in result.findings)


def test_duplicated_number_pattern() -> None:
    seq = "12.1 13.2 14.3 15.4"
    text = f"Table values were {seq} in site A. Later we reuse {seq} for site B without change."
    result = analyze_number_relations(text)
    assert any(f.kind == "duplicated_pattern" for f in result.findings)

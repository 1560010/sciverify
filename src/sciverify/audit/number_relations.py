"""Internal numeric-relation consistency checks (no external ground truth).

Heuristic-first: extract numbers from paper text and flag inconsistent or
unsupported *internal* relations — ratios, differences, sums, percentages of
totals, R²/β/p bound clusters, table-row arithmetic — plus fabrication-suspicion
signals (duplicate rows, near-perfect column correlation, duplicated patterns,
impossible percentages, over-round table clusters).
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from typing import Iterable

from sciverify.audit.types import AuditStatus, ModuleResult
from sciverify.parser.pdf_parser import PaperParse

logger = logging.getLogger(__name__)

MODULE_KEY = "number_relations"
MODULE_TITLE = "文内数字关系"

# Relative tolerance for arithmetic comparisons.
_REL_TOL = 0.08
_ABS_TOL = 0.15

_NUM = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_NUM_RE = re.compile(_NUM)
_STANDALONE_PCT_RE = re.compile(rf"(?<![\d.])({_NUM})\s*%")
_RANGE_RE = re.compile(
    rf"(?P<a>{_NUM})\s*(?:–|-|—|to)\s*(?P<b>{_NUM})\s*(?P<unit>%|°C|℃|W/m²|W/m2|mm|cm|m)?",
    re.I,
)
_PCT_OF_RE = re.compile(
    rf"(?P<pct>{_NUM})\s*%\s+of\s+(?P<total>{_NUM})",
    re.I,
)
_PART_IS_PCT_RE = re.compile(
    rf"(?P<part>{_NUM})\s*(?:out\s+of|of|/)\s*(?P<total>{_NUM})\s*\((?P<pct>{_NUM})\s*%\)",
    re.I,
)
_FROM_TO_PCT_RE = re.compile(
    rf"(?:from|increased\s+from|decreased\s+from|rose\s+from|fell\s+from)\s+"
    rf"(?P<a>{_NUM})\s*(?:%|)\s*(?:to|→)\s*(?P<b>{_NUM})\s*(?:%|)\s*"
    rf"\((?P<pct>[+-]?{_NUM})\s*%\)",
    re.I,
)
_SUM_EQ_RE = re.compile(
    rf"(?P<a>{_NUM})\s*\+\s*(?P<b>{_NUM})\s*(?:\+\s*(?P<c>{_NUM})\s*)?=\s*(?P<total>{_NUM})",
)
_DIFF_EQ_RE = re.compile(
    rf"(?P<a>{_NUM})\s*(?:−|-|–)\s*(?P<b>{_NUM})\s*=\s*(?P<diff>{_NUM})",
)
_AVG_RE = re.compile(
    rf"(?:average|mean)\s+(?:of\s+)?(?P<a>{_NUM})\s+and\s+(?P<b>{_NUM})\s*(?:is|=|:)\s*(?P<avg>{_NUM})",
    re.I,
)
_R2_RE = re.compile(
    rf"\bR\s*(?:2|²)\s*=\s*(?P<a>{_NUM})(?:\s*(?:–|-|—|to)\s*(?P<b>{_NUM}))?",
    re.I,
)
_P_RE = re.compile(
    rf"\bp\s*(?P<op>[<≤≤=]|<=)?\s*(?P<val>{_NUM})",
    re.I,
)
_BETA_RE = re.compile(
    rf"(?:β|beta)\s*=\s*(?P<sign>[+−-]?)?\s*(?P<val>{_NUM})",
    re.I,
)
# Table-ish lines: several numbers separated mostly by whitespace/tabs.
_TABLE_ROW_RE = re.compile(
    rf"^(?P<label>[^\d]{{0,40}}?)(?P<nums>(?:\s*{_NUM}\s*){{3,12}})$",
    re.M,
)
_TOTAL_LABEL_RE = re.compile(r"\b(total|sum|合计|总计)\b", re.I)


@dataclass
class RelationFinding:
    """One internal numeric check with a local evidence snippet."""

    kind: str
    status: AuditStatus
    message: str
    snippet: str = ""
    expected: float | None = None
    observed: float | None = None

    def evidence_line(self) -> str:
        bits = [f"[{self.status.value}] {self.kind}: {self.message}"]
        if self.expected is not None and self.observed is not None:
            bits.append(f"(expected≈{self.expected:g}, observed={self.observed:g})")
        if self.snippet:
            bits.append(f"— {self.snippet}")
        return " ".join(bits)


@dataclass
class NumberRelationsResult:
    findings: list[RelationFinding] = field(default_factory=list)
    numbers_seen: int = 0

    @property
    def fails(self) -> list[RelationFinding]:
        return [f for f in self.findings if f.status == AuditStatus.FAIL]

    @property
    def warns(self) -> list[RelationFinding]:
        return [f for f in self.findings if f.status == AuditStatus.WARN]


def _parse_num(raw: str) -> float:
    return float(raw.replace(",", "").replace("−", "-").replace("–", "-"))


def _near(a: float, b: float, *, rel: float = _REL_TOL, abs_tol: float = _ABS_TOL) -> bool:
    scale = max(abs(a), abs(b), 1.0)
    return abs(a - b) <= max(abs_tol, rel * scale)


def _snip(text: str, start: int, end: int, *, pad: int = 36) -> str:
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    return " ".join(text[a:b].split())


def _paper_text(paper: PaperParse) -> str:
    """Prefer full extracted text; fall back to concatenated fields."""
    if paper.full_text.strip():
        return paper.full_text.replace("\u00ad", "")
    parts = [
        paper.abstract,
        paper.methods,
        paper.raw_text_preview,
        " ".join(paper.result_claims),
        *paper.sections.values(),
    ]
    return "\n".join(p for p in parts if p).replace("\u00ad", "")


def _in_url_or_doi(text: str, start: int, end: int) -> bool:
    window = text[max(0, start - 40) : min(len(text), end + 40)]
    if re.search(r"(https?://|doi\.org|\bdoi:|10\.\d{4,})", window, re.I):
        return True
    # DOI/path fragments: digits continuing with hyphens on either side (e.g. 016-0063-3).
    left = text[max(0, start - 1) : start]
    right = text[end : end + 1]
    if left in "-–—" or right in "-–—":
        return True
    if re.search(r"\d", left) or re.search(r"\d", right):
        return True
    return False


def _check_ranges(text: str, out: list[RelationFinding]) -> None:
    for m in _RANGE_RE.finditer(text):
        if _in_url_or_doi(text, m.start(), m.end()):
            continue
        a = _parse_num(m.group("a"))
        b = _parse_num(m.group("b"))
        unit = (m.group("unit") or "").lower()
        sep = m.group(0)[len(m.group("a")) :].lstrip()[:1]
        # ASCII hyphen without a unit is usually a catalog/DOI/page token, not a quantity range.
        if sep == "-" and not unit and "." not in m.group("a") and "." not in m.group("b"):
            nearby = text[max(0, m.start() - 24) : m.end() + 24]
            if not re.search(r"\b(range|spanned|between|from|to|≈|~)\b", nearby, re.I):
                continue
        if a > b and not (a < 0 <= b):  # allow -5–3 style
            if unit or abs(a) < 1000:
                out.append(
                    RelationFinding(
                        kind="range_order",
                        status=AuditStatus.FAIL,
                        message=f"Range lower bound {a:g} exceeds upper bound {b:g}",
                        snippet=_snip(text, m.start(), m.end()),
                        expected=a,
                        observed=b,
                    )
                )


def _check_percent_of(text: str, out: list[RelationFinding]) -> None:
    for m in _PCT_OF_RE.finditer(text):
        pct = _parse_num(m.group("pct"))
        total = _parse_num(m.group("total"))
        # Look for an explicit result nearby: "X% of Y (=|is|:)? Z"
        window = text[m.end() : m.end() + 40]
        m2 = re.match(rf"\s*(?:=|is|:|≈|~)?\s*({_NUM})", window, re.I)
        if not m2:
            continue
        observed = _parse_num(m2.group(1))
        expected = total * pct / 100.0
        status = AuditStatus.PASS if _near(expected, observed) else AuditStatus.FAIL
        out.append(
            RelationFinding(
                kind="percent_of",
                status=status,
                message=(
                    f"{pct:g}% of {total:g} {'matches' if status == AuditStatus.PASS else 'does not match'} {observed:g}"
                ),
                snippet=_snip(text, m.start(), m.end() + m2.end()),
                expected=expected,
                observed=observed,
            )
        )


def _check_part_total_pct(text: str, out: list[RelationFinding]) -> None:
    for m in _PART_IS_PCT_RE.finditer(text):
        part = _parse_num(m.group("part"))
        total = _parse_num(m.group("total"))
        pct = _parse_num(m.group("pct"))
        if total == 0:
            out.append(
                RelationFinding(
                    kind="part_total_pct",
                    status=AuditStatus.FAIL,
                    message="Part/total percentage uses a zero total",
                    snippet=_snip(text, m.start(), m.end()),
                )
            )
            continue
        expected = 100.0 * part / total
        status = AuditStatus.PASS if _near(expected, pct, abs_tol=1.0) else AuditStatus.FAIL
        out.append(
            RelationFinding(
                kind="part_total_pct",
                status=status,
                message=(
                    f"{part:g}/{total:g} reported as {pct:g}% "
                    f"({'ok' if status == AuditStatus.PASS else 'inconsistent'})"
                ),
                snippet=_snip(text, m.start(), m.end()),
                expected=expected,
                observed=pct,
            )
        )


def _check_from_to_pct(text: str, out: list[RelationFinding]) -> None:
    for m in _FROM_TO_PCT_RE.finditer(text):
        a = _parse_num(m.group("a"))
        b = _parse_num(m.group("b"))
        pct = _parse_num(m.group("pct"))
        if a == 0:
            continue
        expected = 100.0 * (b - a) / a
        status = AuditStatus.PASS if _near(expected, pct, abs_tol=1.5) else AuditStatus.FAIL
        out.append(
            RelationFinding(
                kind="relative_change_pct",
                status=status,
                message=(
                    f"Change {a:g}→{b:g} reported as {pct:g}% "
                    f"({'ok' if status == AuditStatus.PASS else 'inconsistent'})"
                ),
                snippet=_snip(text, m.start(), m.end()),
                expected=expected,
                observed=pct,
            )
        )


def _check_sum_diff_avg(text: str, out: list[RelationFinding]) -> None:
    for m in _SUM_EQ_RE.finditer(text):
        a = _parse_num(m.group("a"))
        b = _parse_num(m.group("b"))
        c = _parse_num(m.group("c")) if m.group("c") else 0.0
        total = _parse_num(m.group("total"))
        expected = a + b + c
        status = AuditStatus.PASS if _near(expected, total) else AuditStatus.FAIL
        out.append(
            RelationFinding(
                kind="sum_equation",
                status=status,
                message=f"Sum {a:g}+{b:g}" + (f"+{c:g}" if m.group("c") else "") + f" = {total:g}",
                snippet=_snip(text, m.start(), m.end()),
                expected=expected,
                observed=total,
            )
        )
    for m in _DIFF_EQ_RE.finditer(text):
        a = _parse_num(m.group("a"))
        b = _parse_num(m.group("b"))
        diff = _parse_num(m.group("diff"))
        expected = a - b
        status = AuditStatus.PASS if _near(expected, diff) else AuditStatus.FAIL
        out.append(
            RelationFinding(
                kind="diff_equation",
                status=status,
                message=f"Difference {a:g}−{b:g} = {diff:g}",
                snippet=_snip(text, m.start(), m.end()),
                expected=expected,
                observed=diff,
            )
        )
    for m in _AVG_RE.finditer(text):
        a = _parse_num(m.group("a"))
        b = _parse_num(m.group("b"))
        avg = _parse_num(m.group("avg"))
        expected = (a + b) / 2.0
        status = AuditStatus.PASS if _near(expected, avg) else AuditStatus.FAIL
        out.append(
            RelationFinding(
                kind="average",
                status=status,
                message=f"Average of {a:g} and {b:g} reported as {avg:g}",
                snippet=_snip(text, m.start(), m.end()),
                expected=expected,
                observed=avg,
            )
        )


def _check_stat_clusters(text: str, out: list[RelationFinding]) -> None:
    for m in _R2_RE.finditer(text):
        a = _parse_num(m.group("a"))
        b_raw = m.group("b")
        vals = [a]
        if b_raw:
            vals.append(_parse_num(b_raw))
        bad = [v for v in vals if v < -0.05 or v > 1.05]
        if bad:
            out.append(
                RelationFinding(
                    kind="r2_bounds",
                    status=AuditStatus.FAIL,
                    message=f"R² value(s) outside [0,1]: {', '.join(f'{v:g}' for v in bad)}",
                    snippet=_snip(text, m.start(), m.end()),
                    observed=bad[0],
                )
            )
        elif b_raw and vals[0] > vals[1]:
            out.append(
                RelationFinding(
                    kind="r2_range_order",
                    status=AuditStatus.FAIL,
                    message=f"R² range {vals[0]:g}–{vals[1]:g} is not ascending",
                    snippet=_snip(text, m.start(), m.end()),
                    expected=vals[0],
                    observed=vals[1],
                )
            )
        else:
            out.append(
                RelationFinding(
                    kind="r2_bounds",
                    status=AuditStatus.PASS,
                    message=f"R² in-range: {m.group(0).replace(chr(10), ' ')}",
                    snippet=_snip(text, m.start(), m.end()),
                )
            )

    for m in _P_RE.finditer(text):
        val = _parse_num(m.group("val"))
        op = m.group("op") or "="
        if val < 0 or val > 1:
            out.append(
                RelationFinding(
                    kind="p_bounds",
                    status=AuditStatus.FAIL,
                    message=f"p-value {op}{val:g} outside [0,1]",
                    snippet=_snip(text, m.start(), m.end()),
                    observed=val,
                )
            )
        elif val == 0 and op in {"=", ""}:
            out.append(
                RelationFinding(
                    kind="p_bounds",
                    status=AuditStatus.WARN,
                    message="Exact p=0 is usually a reporting artifact (underflow)",
                    snippet=_snip(text, m.start(), m.end()),
                    observed=val,
                )
            )
        else:
            out.append(
                RelationFinding(
                    kind="p_bounds",
                    status=AuditStatus.PASS,
                    message=f"p {op}{val:g} within [0,1]",
                    snippet=_snip(text, m.start(), m.end()),
                )
            )

    for m in _BETA_RE.finditer(text):
        sign = m.group("sign") or ""
        val = _parse_num(m.group("val"))
        if sign in {"−", "-"}:
            val = -abs(val)
        elif sign == "+":
            val = abs(val)
        if abs(val) > 3.0:
            out.append(
                RelationFinding(
                    kind="beta_magnitude",
                    status=AuditStatus.FAIL,
                    message=f"Standardized β={val:g} is extreme (|β|>3)",
                    snippet=_snip(text, m.start(), m.end()),
                    observed=val,
                )
            )
        elif abs(val) > 1.0:
            out.append(
                RelationFinding(
                    kind="beta_magnitude",
                    status=AuditStatus.WARN,
                    message=f"Standardized β={val:g} exceeds |1| (possible but uncommon)",
                    snippet=_snip(text, m.start(), m.end()),
                    observed=val,
                )
            )
        else:
            out.append(
                RelationFinding(
                    kind="beta_magnitude",
                    status=AuditStatus.PASS,
                    message=f"β={val:g} within typical standardized range",
                    snippet=_snip(text, m.start(), m.end()),
                )
            )


def _check_table_rows(text: str, out: list[RelationFinding]) -> None:
    """If a 'total' row sits near other numeric rows, compare column sums (heuristic)."""
    rows: list[tuple[str, list[float], int, int]] = []
    for m in _TABLE_ROW_RE.finditer(text):
        label = (m.group("label") or "").strip()
        nums = [_parse_num(x) for x in _NUM_RE.findall(m.group("nums"))]
        if len(nums) < 3:
            continue
        # Skip lines that look like prose (too many words in label).
        if len(label.split()) > 8:
            continue
        rows.append((label, nums, m.start(), m.end()))

    if len(rows) < 2:
        return

    # Group nearby rows (within 400 chars) that share the same column count.
    i = 0
    while i < len(rows):
        label, nums, start, end = rows[i]
        group = [rows[i]]
        j = i + 1
        while j < len(rows) and rows[j][2] - end < 400 and len(rows[j][1]) == len(nums):
            group.append(rows[j])
            end = rows[j][3]
            j += 1
        i = j
        if len(group) < 3:
            continue
        totals = [g for g in group if _TOTAL_LABEL_RE.search(g[0])]
        parts = [g for g in group if not _TOTAL_LABEL_RE.search(g[0])]
        if not totals or len(parts) < 2:
            continue
        total_nums = totals[-1][1]
        ncols = len(total_nums)
        col_sums = [0.0] * ncols
        for _, pnums, _, _ in parts:
            for c in range(ncols):
                col_sums[c] += pnums[c]
        mismatches = []
        for c in range(ncols):
            if not _near(col_sums[c], total_nums[c], abs_tol=0.5):
                mismatches.append((c, col_sums[c], total_nums[c]))
        snippet = _snip(text, group[0][2], group[-1][3], pad=10)
        if mismatches:
            c, exp, obs = mismatches[0]
            out.append(
                RelationFinding(
                    kind="table_column_sum",
                    status=AuditStatus.FAIL,
                    message=(
                        f"Table total row does not match column sum "
                        f"(col {c + 1}: parts={exp:g} vs total={obs:g}; "
                        f"{len(mismatches)} column(s) off)"
                    ),
                    snippet=snippet[:220],
                    expected=exp,
                    observed=obs,
                )
            )
        else:
            out.append(
                RelationFinding(
                    kind="table_column_sum",
                    status=AuditStatus.PASS,
                    message=f"Table total row matches sum of {len(parts)} part rows ({ncols} cols)",
                    snippet=snippet[:220],
                )
            )


def _check_pct_cluster_sum(text: str, out: list[RelationFinding]) -> None:
    """Flag nearby percentages that claim to partition a whole but do not ~100%."""
    # e.g. "A (40%), B (35%), and C (25%)" with partition language nearby.
    pct_iter = list(re.finditer(rf"({_NUM})\s*%", text))
    used: set[int] = set()
    for i, m in enumerate(pct_iter):
        if i in used:
            continue
        cluster = [m]
        for j in range(i + 1, len(pct_iter)):
            if pct_iter[j].start() - cluster[-1].end() > 80:
                break
            cluster.append(pct_iter[j])
        if len(cluster) < 3:
            continue
        window = text[max(0, cluster[0].start() - 50) : cluster[-1].end() + 30]
        if not re.search(
            r"\b(respectively|account(?:ed|ing)?\s+for|composed\s+of|share|split|breakdown)\b",
            window,
            re.I,
        ):
            continue
        vals = [_parse_num(c.group(1)) for c in cluster]
        for idx in range(i, i + len(cluster)):
            used.add(idx)
        total = sum(vals)
        if 95.0 <= total <= 105.0:
            out.append(
                RelationFinding(
                    kind="pct_partition",
                    status=AuditStatus.PASS,
                    message=f"Percentage partition sums to {total:g}%",
                    snippet=_snip(text, cluster[0].start(), cluster[-1].end()),
                    expected=100.0,
                    observed=total,
                )
            )
        elif 80.0 <= total <= 120.0:
            out.append(
                RelationFinding(
                    kind="pct_partition",
                    status=AuditStatus.WARN,
                    message=f"Percentage partition near a whole but sums to {total:g}% (expected ~100)",
                    snippet=_snip(text, cluster[0].start(), cluster[-1].end()),
                    expected=100.0,
                    observed=total,
                )
            )
        # Else: likely independent rates, not a partition — skip.


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 4 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mx) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - my) ** 2 for y in ys))
    if den_x < 1e-12 or den_y < 1e-12:
        return None
    return num / (den_x * den_y)


def _extract_table_groups(text: str) -> list[list[tuple[str, list[float], int, int]]]:
    """Reuse table-row parsing to group nearby equal-width numeric rows."""
    rows: list[tuple[str, list[float], int, int]] = []
    for m in _TABLE_ROW_RE.finditer(text):
        label = (m.group("label") or "").strip()
        nums = [_parse_num(x) for x in _NUM_RE.findall(m.group("nums"))]
        if len(nums) < 3:
            continue
        if len(label.split()) > 8:
            continue
        rows.append((label, nums, m.start(), m.end()))
    if len(rows) < 2:
        return []

    groups: list[list[tuple[str, list[float], int, int]]] = []
    i = 0
    while i < len(rows):
        _, nums, _, end = rows[i]
        group = [rows[i]]
        j = i + 1
        while j < len(rows) and rows[j][2] - end < 400 and len(rows[j][1]) == len(nums):
            group.append(rows[j])
            end = rows[j][3]
            j += 1
        i = j
        if len(group) >= 3:
            groups.append(group)
    return groups


def _check_fabrication_tables(text: str, out: list[RelationFinding]) -> None:
    """Flag duplicate rows, near-perfect column correlation, round-number clusters."""
    for group in _extract_table_groups(text):
        snippet = _snip(text, group[0][2], group[-1][3], pad=10)[:220]
        # Duplicate numeric rows (excluding total labels).
        body = [g for g in group if not _TOTAL_LABEL_RE.search(g[0])]
        seen: dict[tuple[float, ...], str] = {}
        for label, nums, _, _ in body:
            key = tuple(round(n, 6) for n in nums)
            if key in seen:
                out.append(
                    RelationFinding(
                        kind="duplicate_row",
                        status=AuditStatus.FAIL,
                        message=(
                            f"Table rows look duplicated ({seen[key]!r} vs {label!r}); "
                            "possible fabricated copy-paste"
                        ),
                        snippet=snippet,
                    )
                )
                break
            seen[key] = label or "(unnamed)"

        if len(body) >= 4:
            ncols = len(body[0][1])
            # Near-perfect correlation between column pairs → suspicion when
            # labels do not suggest derived quantities.
            for c1 in range(ncols):
                for c2 in range(c1 + 1, ncols):
                    xs = [r[1][c1] for r in body]
                    ys = [r[1][c2] for r in body]
                    r = _pearson(xs, ys)
                    if r is None:
                        continue
                    if abs(r) >= 0.995 and len({round(x, 6) for x in xs}) >= 3:
                        out.append(
                            RelationFinding(
                                kind="column_correlation",
                                status=AuditStatus.WARN,
                                message=(
                                    f"Columns {c1 + 1} and {c2 + 1} are nearly perfectly "
                                    f"correlated (r≈{r:.4f}); check if values were fabricated "
                                    "or one column is a trivial transform"
                                ),
                                snippet=snippet,
                                observed=r,
                            )
                        )

            # Over-abundance of round multiples of 5/10 in a numeric table.
            flat = [n for _, nums, _, _ in body for n in nums]
            if len(flat) >= 12:
                roundish = sum(1 for n in flat if abs(n) >= 10 and abs(n % 5) < 1e-9)
                ratio = roundish / len(flat)
                if ratio >= 0.85:
                    out.append(
                        RelationFinding(
                            kind="round_number_cluster",
                            status=AuditStatus.WARN,
                            message=(
                                f"{ratio:.0%} of table values are multiples of 5 "
                                f"({roundish}/{len(flat)}); unusually round for raw measurements"
                            ),
                            snippet=snippet,
                            observed=ratio,
                        )
                    )


def _check_duplicated_number_patterns(text: str, out: list[RelationFinding]) -> None:
    """Flag the same multi-number sequence repeating in separate passages."""
    seqs: list[tuple[tuple[float, ...], int, int]] = []
    for m in re.finditer(rf"(?:{_NUM}[\s,;|/]+){{3,}}{_NUM}", text):
        nums = tuple(_parse_num(x) for x in _NUM_RE.findall(m.group(0)))
        if len(nums) < 4:
            continue
        # Avoid DOI/URL windows only (not every digit neighbor — sequences are numeric).
        window = text[max(0, m.start() - 24) : min(len(text), m.end() + 24)]
        if re.search(r"(https?://|doi\.org|\bdoi:)", window, re.I):
            continue
        seqs.append((nums, m.start(), m.end()))

    seen: dict[tuple[float, ...], int] = {}
    for nums, start, end in seqs:
        if nums in seen:
            prev = seen[nums]
            # Require a clear gap so the same table row is not double-counted.
            if abs(start - prev) > 40:
                out.append(
                    RelationFinding(
                        kind="duplicated_pattern",
                        status=AuditStatus.WARN,
                        message=(
                            f"Identical {len(nums)}-number sequence repeats in distant passages; "
                            "possible fabricated reuse"
                        ),
                        snippet=_snip(text, start, end),
                    )
                )
                return
        else:
            seen[nums] = start


def _check_impossible_percentages(text: str, out: list[RelationFinding]) -> None:
    """Flag share-like percentages clearly above 100% with partition language."""
    for m in _STANDALONE_PCT_RE.finditer(text):
        pct = _parse_num(m.group(1))
        if pct <= 100.5:
            continue
        window = text[max(0, m.start() - 60) : m.end() + 40]
        # Growth rates like "increased 150%" are OK — skip those first.
        if re.search(
            r"\b(increas\w*|decreas\w*|rose|fell|growth|change|提升|下降)\b",
            window,
            re.I,
        ):
            continue
        if re.search(
            r"\b(share|proportion|percent\s+of|account(?:ed|ing)?\s+for|"
            r"accuracy|sensitivity|specificity|recall|precision|AUC|"
            r"占比|比例|百分比)\b",
            window,
            re.I,
        ):
            out.append(
                RelationFinding(
                    kind="impossible_pct",
                    status=AuditStatus.FAIL,
                    message=f"Reported share/accuracy-like percentage {pct:g}% exceeds 100%",
                    snippet=_snip(text, m.start(), m.end()),
                    observed=pct,
                )
            )


def analyze_number_relations(text: str) -> NumberRelationsResult:
    """Run all internal numeric heuristics on free text."""
    cleaned = text.replace("\u00ad", "")
    numbers_seen = len(_NUM_RE.findall(cleaned))
    findings: list[RelationFinding] = []
    # Always run single-token fraud checks (e.g. impossible share %).
    _check_impossible_percentages(cleaned, findings)
    if numbers_seen < 2:
        return NumberRelationsResult(findings=findings, numbers_seen=numbers_seen)

    _check_ranges(cleaned, findings)
    _check_percent_of(cleaned, findings)
    _check_part_total_pct(cleaned, findings)
    _check_from_to_pct(cleaned, findings)
    _check_sum_diff_avg(cleaned, findings)
    _check_stat_clusters(cleaned, findings)
    _check_table_rows(cleaned, findings)
    _check_pct_cluster_sum(cleaned, findings)
    _check_fabrication_tables(cleaned, findings)
    _check_duplicated_number_patterns(cleaned, findings)
    return NumberRelationsResult(findings=findings, numbers_seen=numbers_seen)


def _aggregate_module_status(result: NumberRelationsResult) -> AuditStatus:
    if result.fails:
        return AuditStatus.FAIL
    if result.numbers_seen < 2 and not result.findings:
        return AuditStatus.SKIPPED
    # Only count actionable checks (ignore pure PASS noise for warn threshold).
    actionable = [f for f in result.findings if f.status != AuditStatus.PASS]
    if actionable:
        return AuditStatus.WARN
    if not result.findings:
        return AuditStatus.WARN  # numbers present but no checkable relations
    return AuditStatus.PASS


def audit_number_relations(paper: PaperParse) -> ModuleResult:
    """Module entry: internal numeric consistency without external datasets."""
    text = _paper_text(paper)
    result = analyze_number_relations(text)
    status = _aggregate_module_status(result)

    fails = result.fails
    warns = result.warns
    passes = [f for f in result.findings if f.status == AuditStatus.PASS]

    if status == AuditStatus.SKIPPED:
        rationale = "Too few numeric tokens extracted to check internal relations."
    elif status == AuditStatus.FAIL:
        rationale = (
            f"Found {len(fails)} inconsistent internal numeric relation(s) "
            f"({len(warns)} warn, {len(passes)} consistent; {result.numbers_seen} numbers scanned)."
        )
    elif status == AuditStatus.WARN and not result.findings:
        rationale = (
            f"Extracted {result.numbers_seen} numbers but no checkable internal relations "
            "(ratios/sums/%/R²–β–p clusters); manual review still needed."
        )
    elif status == AuditStatus.WARN:
        rationale = (
            f"No hard inconsistencies; {len(warns)} suspicious relation(s) "
            f"({len(passes)} consistent; {result.numbers_seen} numbers scanned)."
        )
    else:
        rationale = (
            f"Internal numeric relations look consistent "
            f"({len(passes)} checks passed; {result.numbers_seen} numbers scanned). "
            "No external ground truth used."
        )

    # Prefer fail/warn evidence first, then a few passes.
    ordered: Iterable[RelationFinding] = list(fails) + list(warns) + passes
    evidence: list[str] = []
    for f in ordered:
        line = f.evidence_line()
        if line not in evidence:
            evidence.append(line)
        if len(evidence) >= 12:
            break

    logger.info(
        "Number relations status=%s numbers=%d findings=%d",
        status.value,
        result.numbers_seen,
        len(result.findings),
    )
    return ModuleResult(
        key=MODULE_KEY,
        title=MODULE_TITLE,
        status=status,
        rationale=rationale,
        evidence=evidence,
    )

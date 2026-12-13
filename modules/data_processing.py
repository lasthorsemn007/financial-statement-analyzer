"""Core data model and processing: periods, number parsing, label mapping,
sign normalisation and construction of a standardised company dataset.

Design rules (financial accuracy first):
* Missing values stay NaN. Nothing is ever zero-filled or invented.
* Every value carries a source tag (Reported / User-entered / Calculated / Fictional sample).
* Uncertain label mappings are never applied silently; they require confirmation.
* Expense items are stored as positive magnitudes; any sign conversion is logged.
"""
from __future__ import annotations

import copy
import difflib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

import numpy as np
import pandas as pd

import config as C

# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


@dataclass(frozen=True)
class Period:
    kind: str                 # "annual" | "quarterly"
    fiscal_year: int
    quarter: Optional[int] = None
    end_date: Optional[date] = None
    estimate: bool = False    # label carried an "E"/"Budget"/"Forecast" marker

    @property
    def label(self) -> str:
        base = f"FY{self.fiscal_year}" if self.kind == "annual" else f"FY{self.fiscal_year} Q{self.quarter}"
        return base + (" (E)" if self.estimate else "")

    @property
    def sort_key(self):
        return (self.fiscal_year, self.quarter or 0)


def _year4(y: int) -> int:
    return y + 2000 if y < 100 else y


def parse_period(value, fye_month: int = 12) -> Optional[Period]:
    """Parse a column/row header into a Period. Returns None if it is not a period."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        d = pd.Timestamp(value).date()
        return Period("annual", d.year, None, d)   # kind refined later by spacing
    if isinstance(value, (int, np.integer)) or (isinstance(value, (float, np.floating)) and float(value).is_integer()):
        y = int(value)
        return Period("annual", y) if 1950 <= y <= 2100 else None
    s = str(value).strip()
    if not s or len(s) > 30:
        return None
    low = s.lower().replace("fiscal year", "fy").replace("fiscal", "fy")
    est = bool(re.search(r"\b(budget|forecast|projected|proj|plan)\b", low)) or bool(re.search(r"\d{2,4}\s*e$", low))
    low = re.sub(r"\b(actual|audited|unaudited|budget|forecast|projected|proj|plan)\b", "", low).strip()
    low = re.sub(r"(?<=\d)\s*[ae]$", "", low).strip()

    # Quarterly patterns: Q1 2022, 2022 Q1, Q1-22, 1Q22, FY2022 Q1
    m = re.fullmatch(r"(?:fy\s*)?q([1-4])[\s\-_/']*(?:fy\s*)?(\d{2}|\d{4})", low) \
        or re.fullmatch(r"([1-4])q[\s\-_/']*(\d{2}|\d{4})", low)
    if m:
        return Period("quarterly", _year4(int(m.group(2))), int(m.group(1)), None, est)
    m = re.fullmatch(r"(?:fy\s*)?(\d{4}|\d{2})[\s\-_/]*q([1-4])", low)
    if m:
        return Period("quarterly", _year4(int(m.group(1))), int(m.group(2)), None, est)

    # Annual: 2021, FY2021, FY 21, FY21
    m = re.fullmatch(r"fy\s*'?(\d{4}|\d{2})", low)
    if m:
        return Period("annual", _year4(int(m.group(1))), None, None, est)
    m = re.fullmatch(r"(\d{4})(?:\.0)?", low)
    if m and 1950 <= int(m.group(1)) <= 2100:
        return Period("annual", int(m.group(1)), None, None, est)

    # Month-year: Dec-21, Dec 2021, December 2021
    m = re.fullmatch(r"([a-z]{3})[a-z]*[\s\-_/']*(\d{2}|\d{4})", low)
    if m and m.group(1) in MONTHS:
        y, mo = _year4(int(m.group(2))), MONTHS[m.group(1)]
        d = (pd.Timestamp(year=y, month=mo, day=1) + pd.offsets.MonthEnd(0)).date()
        return Period("annual", y, None, d, est)

    # Full dates
    if re.search(r"\d{1,4}[\-/\.]\d{1,2}[\-/\.]\d{1,4}", low):
        try:
            d = pd.to_datetime(s, errors="raise").date()
            return Period("annual", d.year, None, d, est)
        except Exception:
            return None
    return None


def refine_date_periods(periods: list[Period]) -> tuple[list[Period], Optional[int]]:
    """Periods parsed from end dates are classified annual vs quarterly by their
    spacing, and converted to fiscal-year/quarter labels. Returns (periods, fye_month)."""
    dated = [p for p in periods if p.end_date is not None]
    if len(dated) < 1:
        return periods, None
    ds = sorted({p.end_date for p in dated})
    gaps = [(pd.Timestamp(b) - pd.Timestamp(a)).days for a, b in zip(ds, ds[1:])]
    quarterly = bool(gaps) and float(np.median(gaps)) < 200
    # Fiscal year end month: most common month among annual ends, or the max-quarter month
    fye_month = pd.Series([d.month for d in ds]).mode().iloc[0] if not quarterly else None
    out = []
    for p in periods:
        if p.end_date is None:
            out.append(p)
            continue
        d = p.end_date
        if quarterly:
            # fiscal quarter assuming calendar-aligned fiscal quarters ending Mar/Jun/Sep/Dec offset
            out.append(Period("quarterly", d.year, (d.month - 1) // 3 + 1, d, p.estimate))
        else:
            out.append(Period("annual", d.year, None, d, p.estimate))
    return out, (int(fye_month) if fye_month else None)


def fiscal_year_end_date(fiscal_year: int, fye_month: int) -> date:
    return (pd.Timestamp(year=fiscal_year, month=fye_month, day=1) + pd.offsets.MonthEnd(0)).date()


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------
_NULL_TOKENS = {"", "-", "--", "—", "–", "n/a", "na", "nan", "none", "null", "nm", "n.m.", "#n/a", "#value!", "#div/0!"}


def parse_number(v) -> float:
    """Parse a financial cell. Returns NaN for blanks / dashes / text. Never returns 0 for missing."""
    if v is None:
        return np.nan
    if isinstance(v, bool):
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)):
        return float(v) if not pd.isna(v) else np.nan
    s = str(v).strip().lower()
    if s in _NULL_TOKENS:
        return np.nan
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    if s.endswith("-") and len(s) > 1:
        neg, s = True, s[:-1]
    s = re.sub(r"(usd|eur|gbp|cad|aud|\$|€|£|¥)", "", s).replace(",", "").replace(" ", "")
    if s.startswith("-"):
        neg, s = (not neg), s[1:]
    mult = 1.0
    if s and s[-1] in "kmb" and re.fullmatch(r"[\d.]+[kmb]", s):
        mult = {"k": 1e3, "m": 1e6, "b": 1e9}[s[-1]]
        s = s[:-1]
    if s.endswith("%"):
        return np.nan  # percentages are not statement values
    try:
        val = float(s) * mult
    except ValueError:
        return np.nan
    return -val if neg else val


# ---------------------------------------------------------------------------
# Label mapping
# ---------------------------------------------------------------------------
def normalize_label(s) -> str:
    s = str(s).lower().strip()
    s = s.replace("’", "").replace("'", "").replace("–", "-").replace("—", "-")
    s = re.sub(r"\(.*?\)", lambda m: m.group(0) if "cash flow" in m.group(0) else "", s)
    s = re.sub(r"[^a-z0-9&/ \-]", " ", s)
    s = s.replace("-", " ")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(less|add|plus)\s*:?\s*", "", s)
    return s


_IGNORE = {normalize_label(x) for x in C.IGNORE_LABELS}
_ALIAS_INDEX: dict[str, str] = {}
for _k, (_stmt, _lbl, _exp, _aliases) in C.FIELDS.items():
    for _a in _aliases + [_lbl]:
        _ALIAS_INDEX.setdefault(normalize_label(_a), _k)

STATEMENT_KEYWORDS = {
    C.INCOME_STATEMENT: ["income statement", "profit and loss", "p&l", "profit & loss", "statement of operations",
                         "statement of income", "income"],
    C.BALANCE_SHEET: ["balance sheet", "statement of financial position", "financial position", "balance"],
    C.CASH_FLOW: ["cash flow", "cash flows", "statement of cash flows", "cashflow", "cash"],
}


def detect_statement(text: str) -> Optional[str]:
    t = str(text).lower()
    for stmt in (C.CASH_FLOW, C.BALANCE_SHEET, C.INCOME_STATEMENT):  # cash first: "cash flow" beats "income"
        for kw in STATEMENT_KEYWORDS[stmt]:
            if kw in t and (len(kw) > 6 or t.strip() == kw):
                return stmt
    return None


def map_label(label, statement_hint: Optional[str] = None) -> tuple[Optional[str], str, float]:
    """Map a raw label to a canonical field.

    Returns (field_key | None, confidence, score) where confidence is
    'exact' (alias match), 'fuzzy' (similar wording - needs confirmation) or 'none'.
    """
    norm = normalize_label(label)
    if not norm or norm in _IGNORE:
        return None, "none", 0.0
    key = _ALIAS_INDEX.get(norm)
    conf, score = ("exact", 1.0) if key else (None, 0.0)
    if key is None:
        match = difflib.get_close_matches(norm, list(_ALIAS_INDEX.keys()), n=1, cutoff=C.MAPPING_FUZZY_CUTOFF)
        if match:
            key = _ALIAS_INDEX[match[0]]
            conf, score = "fuzzy", difflib.SequenceMatcher(None, norm, match[0]).ratio()
    if key is None:
        return None, "none", 0.0
    # Same wording on income statement vs cash-flow statement
    if statement_hint == C.CASH_FLOW and key in C.CASH_FLOW_TWINS:
        key = C.CASH_FLOW_TWINS[key]
    if statement_hint and statement_hint != C.FIELD_STATEMENT[key] and key not in C.CASH_FLOW_TWINS.values():
        # e.g. "Cash" found on an income statement sheet - downgrade to needs-confirmation
        if conf == "exact" and key not in ("net_income",):
            conf = "fuzzy"
            score = min(score, 0.9)
    return key, conf, round(score, 3)


# ---------------------------------------------------------------------------
# Dataset
# ---------------------------------------------------------------------------
@dataclass
class CompanyDataset:
    name: str
    industry: str = ""
    currency: str = "USD"
    fye_month: int = 12
    period_type: str = "annual"
    is_sample: bool = False
    notes: str = ""
    company_id: Optional[int] = None                     # database id once saved
    values: pd.DataFrame = field(default_factory=pd.DataFrame)   # index=period label, cols=fields
    sources: pd.DataFrame = field(default_factory=pd.DataFrame)  # same shape, source tags
    periods: dict = field(default_factory=dict)          # label -> Period
    raw: dict = field(default_factory=dict)              # sheet -> original DataFrame
    processing_log: list = field(default_factory=list)
    adjustments: list = field(default_factory=list)      # list[dict] EBITDA adjustments
    provenance: dict = field(default_factory=dict)       # (period, field) -> where the value came from
    documents: list = field(default_factory=list)        # uploaded source documents (metadata)

    # ---- helpers ----
    def ordered_periods(self) -> list[str]:
        return sorted(self.values.index, key=lambda l: self.periods[l].sort_key if l in self.periods else (0, 0))

    def get(self, field_key: str, period: str) -> float:
        if field_key not in self.values.columns or period not in self.values.index:
            return np.nan
        v = self.values.at[period, field_key]
        return float(v) if pd.notna(v) else np.nan

    def series(self, field_key: str) -> pd.Series:
        idx = self.ordered_periods()
        if field_key not in self.values.columns:
            return pd.Series(np.nan, index=idx, dtype=float)
        return self.values.loc[idx, field_key].astype(float)

    def source(self, field_key: str, period: str) -> str:
        try:
            v = self.sources.at[period, field_key]
            return v if isinstance(v, str) and v else ""
        except KeyError:
            return ""

    def set_value(self, period: str, field_key: str, value: float, source: str, note: Optional[str] = None):
        if note:
            self.provenance[(period, field_key)] = note
        else:
            self.provenance.pop((period, field_key), None)
        if period not in self.values.index:
            self.values.loc[period] = np.nan
            self.sources.loc[period] = ""
        if field_key not in self.values.columns:
            self.values[field_key] = np.nan
            self.sources[field_key] = ""
        self.values.at[period, field_key] = value
        self.sources.at[period, field_key] = source if pd.notna(value) else ""

    def copy(self) -> "CompanyDataset":
        return copy.deepcopy(self)

    # ---- serialisation (database + session) ----
    def to_records(self) -> list[dict]:
        out = []
        for p in self.values.index:
            for f in self.values.columns:
                v = self.values.at[p, f]
                if pd.notna(v):
                    out.append({"period": p, "field": f, "value": float(v), "source": self.source(f, p),
                                "provenance": self.provenance.get((p, f), "")})
        return out

    def period_meta(self) -> list[dict]:
        return [{"label": l, "kind": p.kind, "fiscal_year": p.fiscal_year, "quarter": p.quarter,
                 "end_date": p.end_date.isoformat() if p.end_date else None, "estimate": p.estimate}
                for l, p in self.periods.items()]


def empty_frame(periods: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    vals = pd.DataFrame(np.nan, index=periods, columns=C.FIELD_KEYS, dtype=float)
    srcs = pd.DataFrame("", index=periods, columns=C.FIELD_KEYS, dtype=object)
    return vals, srcs


def dataset_from_records(meta: dict, records: list[dict], period_meta: list[dict]) -> CompanyDataset:
    periods = {}
    for pm in period_meta:
        periods[pm["label"]] = Period(pm["kind"], int(pm["fiscal_year"]), pm.get("quarter"),
                                      date.fromisoformat(pm["end_date"]) if pm.get("end_date") else None,
                                      bool(pm.get("estimate", False)))
    labels = sorted(periods, key=lambda l: periods[l].sort_key)
    vals, srcs = empty_frame(labels)
    ds = CompanyDataset(values=vals, sources=srcs, periods=periods, **meta)
    for r in records:
        if r["period"] in periods and r["field"] in C.FIELD_KEYS:
            ds.set_value(r["period"], r["field"], float(r["value"]), r.get("source") or C.SRC_REPORTED,
                         r.get("provenance") or None)
    return ds


# ---------------------------------------------------------------------------
# Sign handling, derivations, de-duplication
# ---------------------------------------------------------------------------
def normalize_expense_signs(ds: CompanyDataset) -> list[str]:
    """Expenses are stored as positive magnitudes. If an expense line is entered
    entirely as negatives (common in statements), convert and log it. Mixed signs
    are left untouched and flagged, since a negative expense can be genuine
    (e.g. a tax benefit)."""
    msgs = []
    for f in C.EXPENSE_FIELDS:
        if f not in ds.values.columns:
            continue
        s = ds.values[f].dropna()
        if s.empty:
            continue
        if (s <= 0).all() and (s < 0).any():
            ds.values[f] = -ds.values[f]
            msgs.append(f"{C.FIELD_LABELS[f]}: values were entered as negatives; converted to positive "
                        f"magnitudes (the app stores expenses as positive amounts).")
        elif (s < 0).any() and (s > 0).any():
            msgs.append(f"{C.FIELD_LABELS[f]}: mixed positive and negative values "
                        f"({', '.join(str(p) for p in s[s < 0].index)} negative). Left as entered - review "
                        f"whether these are genuine credits/benefits or sign errors.")
    ds.processing_log.extend(msgs)
    return msgs


def _close(a: float, b: float) -> bool:
    if pd.isna(a) or pd.isna(b):
        return False
    return abs(a - b) <= max(C.TOLERANCE_ABS, C.TOLERANCE_REL * max(abs(a), abs(b)))


def resolve_opex_definition(ds: CompanyDataset) -> list[str]:
    """Detect whether reported operating expenses already include D&A.
    If GP - Opex == Operating income (rather than GP - Opex - D&A), opex includes D&A.
    In that case the app restates opex excluding D&A so D&A is not counted twice."""
    msgs = []
    for p in ds.values.index:
        gp, ox, da, oi = (ds.get("gross_profit", p), ds.get("operating_expenses", p),
                          ds.get("depreciation_amortization", p), ds.get("operating_income", p))
        if pd.isna(gp):
            gp = ds.get("revenue", p) - ds.get("cogs", p)
        if any(pd.isna(x) for x in (gp, ox, da, oi)) or da == 0:
            continue
        if _close(gp - ox, oi) and not _close(gp - ox - da, oi):
            ds.set_value(p, "operating_expenses", ox - da, C.SRC_CALCULATED, f"Restated: reported opex {ox:,.0f} less D&A {da:,.0f}")
            msgs.append(f"{p}: reported operating expenses ({ox:,.0f}) appear to include D&A "
                        f"(gross profit - opex = operating income). Restated to {ox - da:,.0f} excluding D&A "
                        f"to avoid counting D&A twice in EBITDA.")
    ds.processing_log.extend(msgs)
    return msgs


def derive_missing(ds: CompanyDataset) -> list[str]:
    """Fill only items that are pure arithmetic identities of reported values.
    Each derived value is tagged 'Calculated'. Nothing is estimated."""
    msgs = []
    for p in ds.values.index:
        da, cda = ds.get("depreciation_amortization", p), ds.get("cf_depreciation_amortization", p)
        if pd.isna(da) and pd.notna(cda):
            ds.set_value(p, "depreciation_amortization", cda, C.SRC_CALCULATED,
                         "Taken from D&A on the cash flow statement (not shown on the income statement)")
            msgs.append(f"{p}: D&A was not on the income statement; the cash flow statement figure is used for EBITDA.")
        rev, cogs, gp = ds.get("revenue", p), ds.get("cogs", p), ds.get("gross_profit", p)
        if pd.isna(gp) and pd.notna(rev) and pd.notna(cogs):
            ds.set_value(p, "gross_profit", rev - cogs, C.SRC_CALCULATED, "Calculated: Revenue - COGS")
            msgs.append(f"{p}: Gross profit calculated as Revenue - COGS.")
        elif pd.isna(cogs) and pd.notna(rev) and pd.notna(gp):
            ds.set_value(p, "cogs", rev - gp, C.SRC_CALCULATED, "Calculated: Revenue - Gross profit")
            msgs.append(f"{p}: COGS calculated as Revenue - Gross profit.")
        cfo, capex, fcf = ds.get("operating_cash_flow", p), ds.get("capex", p), ds.get("free_cash_flow", p)
        if pd.isna(fcf) and pd.notna(cfo) and pd.notna(capex):
            ds.set_value(p, "free_cash_flow", cfo - capex, C.SRC_CALCULATED, "Calculated: Operating cash flow - Capex")
            msgs.append(f"{p}: Free cash flow calculated as Operating cash flow - Capital expenditures.")
        gp = ds.get("gross_profit", p)
        ox, da, oi = ds.get("operating_expenses", p), ds.get("depreciation_amortization", p), ds.get("operating_income", p)
        if pd.isna(oi) and all(pd.notna(x) for x in (gp, ox, da)):
            ds.set_value(p, "operating_income", gp - ox - da, C.SRC_CALCULATED, "Calculated: Gross profit - Opex - D&A")
            msgs.append(f"{p}: Operating income calculated as Gross profit - Opex - D&A.")
        elif pd.isna(ox) and all(pd.notna(x) for x in (gp, oi, da)):
            ds.set_value(p, "operating_expenses", gp - oi - da, C.SRC_CALCULATED, "Calculated: Gross profit - Operating income - D&A")
            msgs.append(f"{p}: Operating expenses (excl. D&A) calculated as Gross profit - Operating income - D&A.")
    ds.processing_log.extend(msgs)
    return msgs


def finalize_dataset(ds: CompanyDataset) -> CompanyDataset:
    """Standard post-processing applied to every dataset (uploaded, manual, sample)."""
    for f in C.FIELD_KEYS:
        if f not in ds.values.columns:
            ds.values[f] = np.nan
            ds.sources[f] = ""
    ds.values = ds.values[C.FIELD_KEYS].astype(float)
    ds.sources = ds.sources[C.FIELD_KEYS]
    order = ds.ordered_periods()
    ds.values, ds.sources = ds.values.loc[order], ds.sources.loc[order]
    normalize_expense_signs(ds)
    resolve_opex_definition(ds)
    derive_missing(ds)
    return ds


# ---------------------------------------------------------------------------
# Building a dataset from a reviewed, long-format extraction
# ---------------------------------------------------------------------------
def build_dataset_from_mapping(long_df: pd.DataFrame, mapping: pd.DataFrame, meta: dict,
                               source_tag: str = C.SRC_REPORTED, raw: Optional[dict] = None
                               ) -> tuple[Optional[CompanyDataset], list[str]]:
    """long_df columns: sheet, row_label, statement, period(Period), value
    mapping columns: sheet, row_label, field, include
    Returns (dataset, errors). Conflicting duplicates are errors and stop the build."""
    errors: list[str] = []
    m = mapping[mapping["include"] & mapping["field"].notna() & (mapping["field"] != "")]
    keys = ["sheet", "statement", "row_label"]
    left = long_df.assign(statement=long_df["statement"].fillna(""))
    right = m.assign(statement=m["statement"].fillna("") if "statement" in m.columns else "")
    merged = left.merge(right[keys + ["field"]], on=keys, how="inner")
    merged = merged[merged["value"].notna()]
    if merged.empty:
        return None, ["No values remain after mapping. Include at least one mapped line item."]
    kinds = {p.kind for p in merged["period"]}
    if len(kinds) > 1:
        want = meta.get("period_type", "annual")
        dropped = merged[[p.kind != want for p in merged["period"]]]
        merged = merged[[p.kind == want for p in merged["period"]]]
        errors.append(f"INFO: Both annual and quarterly columns were found. Only {want} periods were imported; "
                      f"{dropped['period'].map(lambda p: p.label).nunique()} other period(s) were excluded "
                      f"to avoid mixing period lengths.")
    merged = merged.assign(plabel=merged["period"].map(lambda p: p.label))
    log = []
    # Duplicate detection: same field & period mapped from more than one row
    for (pl, f), grp in merged.groupby(["plabel", "field"]):
        if len(grp) > 1:
            vals = grp["value"].unique()
            where = "; ".join(f"'{r.row_label}' on {r.sheet}" for r in grp.itertuples())
            if len(vals) == 1:
                log.append(f"{pl} {C.FIELD_LABELS[f]}: identical value supplied by {where}; counted once.")
            else:
                errors.append(f"{pl} {C.FIELD_LABELS[f]}: conflicting values from {where} "
                              f"({', '.join(f'{v:,.0f}' for v in vals)}). Exclude one of these rows or remap it.")
    # Duplicate reporting periods (e.g. two '2021' columns on one sheet)
    for (sh, rl, pl), grp in merged.groupby(["sheet", "row_label", "plabel"]):
        if len(grp) > 1 and grp["value"].nunique() > 1:
            errors.append(f"Duplicate reporting period {pl} on sheet '{sh}' for '{rl}' with different values.")
    if any(not e.startswith("INFO") for e in errors):
        return None, errors
    periods = {}
    for p in merged["period"]:
        if p.end_date is None and p.kind == "annual":
            p = Period(p.kind, p.fiscal_year, None, fiscal_year_end_date(p.fiscal_year, meta.get("fye_month", 12)), p.estimate)
        periods.setdefault(p.label, p)
    labels = sorted(periods, key=lambda l: periods[l].sort_key)
    vals, srcs = empty_frame(labels)
    ds = CompanyDataset(values=vals, sources=srcs, periods=periods, raw=raw or {}, **meta)
    has_src, has_prov = "source" in merged.columns, "provenance" in merged.columns
    for r in merged.drop_duplicates(["plabel", "field"]).itertuples():
        src = (getattr(r, "source") or source_tag) if has_src else source_tag
        note = (getattr(r, "provenance") or None) if has_prov else f"{r.sheet}: '{r.row_label}'"
        ds.set_value(r.plabel, r.field, float(r.value), src, note)
    ds.processing_log.extend(log)
    if any(p.estimate for p in periods.values()):
        ds.processing_log.append("Some periods are labelled as estimates/budget (marked '(E)'); "
                                 "they are kept separate from actual periods.")
    finalize_dataset(ds)
    return ds, errors


def build_dataset_from_wide(meta: dict, table: pd.DataFrame, source_tag: str) -> CompanyDataset:
    """table: index = field keys, columns = fiscal years (int). Used by manual entry and the sample."""
    periods = {}
    for y in table.columns:
        p = Period("annual", int(y), None, fiscal_year_end_date(int(y), meta.get("fye_month", 12)))
        periods[p.label] = p
    labels = sorted(periods, key=lambda l: periods[l].sort_key)
    vals, srcs = empty_frame(labels)
    ds = CompanyDataset(values=vals, sources=srcs, periods=periods, **meta)
    for f in table.index:
        if f not in C.FIELD_KEYS:
            continue
        for y in table.columns:
            v = table.at[f, y]
            v = parse_number(v)
            if pd.notna(v):
                ds.set_value(f"FY{int(y)}", f, float(v), source_tag)
    finalize_dataset(ds)
    return ds


def statement_table(ds: CompanyDataset, statement: str, periods: Optional[list[str]] = None,
                    with_sources: bool = False) -> pd.DataFrame:
    periods = periods or ds.ordered_periods()
    fields = C.STATEMENT_FIELDS[statement]
    df = ds.values.loc[periods, fields].T
    df.index = [C.FIELD_LABELS[f] for f in fields]
    if with_sources:
        s = ds.sources.loc[periods, fields].T
        s.index = df.index
        return df, s
    return df


def manual_entry_template(years: list[int], previous: Optional[CompanyDataset] = None) -> pd.DataFrame:
    """Editable grid: rows = canonical fields, columns = FY labels. Pre-filled from an existing dataset."""
    cols = [f"FY{y}" for y in years]
    df = pd.DataFrame(np.nan, index=C.FIELD_KEYS, columns=cols, dtype=float)
    if previous is not None:
        for c in cols:
            if c in previous.values.index:
                df[c] = previous.values.loc[c, C.FIELD_KEYS].values
    return df


def build_manual_dataset(meta: dict, grid: pd.DataFrame, previous: Optional[CompanyDataset] = None) -> CompanyDataset:
    """Create/update a dataset from the manual-entry grid.

    * Changed or new cells are tagged User-entered; unchanged cells keep their original source.
    * Previously *calculated* values the user did not touch are dropped and re-derived from the
      (possibly edited) inputs, so derived figures never go stale.
    """
    grid = grid.apply(lambda col: col.map(parse_number)).dropna(axis=1, how="all")   # years left empty are not created
    periods = {}
    for c in grid.columns:
        y = int(str(c).replace("FY", ""))
        periods[f"FY{y}"] = Period("annual", y, None, fiscal_year_end_date(y, meta.get("fye_month", 12)))
    labels = sorted(periods, key=lambda l: periods[l].sort_key)
    vals, srcs = empty_frame(labels)
    keep = {k: meta[k] for k in ("name", "industry", "currency", "fye_month", "period_type", "is_sample", "notes",
                                 "company_id") if k in meta}
    ds = CompanyDataset(values=vals, sources=srcs, periods=periods, **keep)
    if previous is not None:
        ds.adjustments = [a for a in previous.adjustments if a["period"] in periods]
        ds.raw = previous.raw
        ds.processing_log = [m for m in previous.processing_log if "converted" in m]
    for f in grid.index:
        if f not in C.FIELD_KEYS:
            continue
        for c in grid.columns:
            p = f"FY{int(str(c).replace('FY', ''))}"
            v = parse_number(grid.at[f, c])
            old = previous.get(f, p) if previous is not None else np.nan
            old_src = previous.source(f, p) if previous is not None else ""
            if pd.isna(v):
                continue
            if pd.notna(old) and abs(old - v) < 1e-6:
                if old_src == C.SRC_CALCULATED:
                    continue           # re-derive below
                ds.set_value(p, f, v, old_src or C.SRC_USER)
            else:
                ds.set_value(p, f, v, C.SRC_USER)
    finalize_dataset(ds)
    return ds


# ---------------------------------------------------------------------------
# Adding years / replacing data for an existing company
# ---------------------------------------------------------------------------
def merge_into(existing: CompanyDataset, incoming: CompanyDataset, mode: str = "add") -> tuple[CompanyDataset, dict]:
    """Combine newly imported data with an existing company.

    mode="add":     new periods are added; blank cells in existing periods are filled; existing reported or
                    user-entered values are NEVER changed (differences are listed as conflicts, not applied).
    mode="replace": values present in the new import overwrite the same period/line item (the caller must
                    obtain the user's confirmation first). Cells the new import does not contain are kept.
    Calculated values are always re-derived after the merge so they reflect the final inputs.
    """
    if existing.period_type != incoming.period_type:
        raise ValueError(f"Cannot combine {incoming.period_type} data with this company's {existing.period_type} data.")
    report = {"new_periods": [], "filled": [], "conflicts": [], "replaced": [], "unchanged": 0}
    merged = existing.copy()
    # drop previous derived values - they are recomputed from the merged inputs
    for p in merged.values.index:
        for f in merged.values.columns:
            if merged.sources.at[p, f] == C.SRC_CALCULATED:
                merged.values.at[p, f] = np.nan
                merged.sources.at[p, f] = ""
                merged.provenance.pop((p, f), None)
    for p in incoming.ordered_periods():
        if p not in merged.periods:
            merged.periods[p] = incoming.periods[p]
            report["new_periods"].append(p)
        for f in C.FIELD_KEYS:
            new = incoming.get(f, p)
            if pd.isna(new) or incoming.source(f, p) == C.SRC_CALCULATED:
                continue
            old = merged.get(f, p)
            note = incoming.provenance.get((p, f))
            if pd.isna(old):
                merged.set_value(p, f, new, incoming.source(f, p), note)
                if p not in report["new_periods"]:
                    report["filled"].append((p, f))
            elif abs(old - new) < 0.5:
                report["unchanged"] += 1
            elif mode == "replace":
                merged.set_value(p, f, new, incoming.source(f, p), note)
                report["replaced"].append((p, f, old, new))
            else:
                report["conflicts"].append((p, f, old, new))
    order = sorted(merged.periods, key=lambda l: merged.periods[l].sort_key)
    merged.values = merged.values.reindex(order)
    merged.sources = merged.sources.reindex(order).fillna("")
    merged.raw = {**existing.raw, **incoming.raw}
    merged.documents = list(existing.documents) + [d for d in incoming.documents
                                                    if d not in existing.documents]
    merged.processing_log = list(dict.fromkeys(existing.processing_log + incoming.processing_log))
    finalize_dataset(merged)
    return merged, report


def overlap_preview(existing: CompanyDataset, incoming: CompanyDataset) -> pd.DataFrame:
    rows = []
    for p in incoming.ordered_periods():
        if p not in existing.periods:
            continue
        for f in C.FIELD_KEYS:
            new, old = incoming.get(f, p), existing.get(f, p)
            if pd.notna(new) and pd.notna(old) and abs(old - new) >= 0.5 and incoming.source(f, p) != C.SRC_CALCULATED \
                    and existing.source(f, p) != C.SRC_CALCULATED:
                rows.append({"Period": p, "Line item": C.FIELD_LABELS[f], "Current value": old, "New value": new,
                             "Difference": new - old})
    return pd.DataFrame(rows)

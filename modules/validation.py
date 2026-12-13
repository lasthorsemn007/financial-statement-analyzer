"""Automated data-validation checks. Each check returns Issue objects; nothing is
auto-corrected here - the user decides what to do with each finding."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

import config as C
from modules.data_processing import CompanyDataset, _close
from modules.financial_calculations import prior_period


@dataclass
class Issue:
    severity: str      # "Error" | "Warning" | "Info"
    category: str
    period: str
    message: str

    def as_dict(self):
        return {"Severity": self.severity, "Check": self.category, "Period": self.period, "Detail": self.message}


def _fmt(v):
    return f"{v:,.0f}" if pd.notna(v) else "n/a"


def validate(ds: CompanyDataset) -> list[Issue]:
    out: list[Issue] = []
    g = ds.get
    periods = ds.ordered_periods()
    if not periods:
        return [Issue("Error", "Periods", "-", "No reporting periods in the dataset.")]

    # Missing categories (per statement)
    for stmt, fields in C.STATEMENT_FIELDS.items():
        present = [f for f in fields if ds.values[f].notna().any()]
        if not present:
            out.append(Issue("Warning", "Missing statement", "All",
                             f"No {stmt} data provided. Metrics that depend on it cannot be calculated."))
            continue
        for f in fields:
            miss = [p for p in periods if pd.isna(g(f, p))]
            if miss and len(miss) == len(periods):
                out.append(Issue("Info", "Missing category", "All", f"{C.FIELD_LABELS[f]} not provided."))
            elif miss:
                out.append(Issue("Warning", "Missing category", ", ".join(miss),
                                 f"{C.FIELD_LABELS[f]} missing for some periods (left blank, not assumed to be zero)."))

    # Core identities
    for p in periods:
        rev, cogs, gp = g("revenue", p), g("cogs", p), g("gross_profit", p)
        if all(pd.notna(x) for x in (rev, cogs, gp)) and not _close(rev - cogs, gp):
            out.append(Issue("Error", "Gross profit check", p,
                             f"Revenue - COGS = {_fmt(rev - cogs)} but gross profit = {_fmt(gp)}."))
        ox, da, oi = g("operating_expenses", p), g("depreciation_amortization", p), g("operating_income", p)
        if all(pd.notna(x) for x in (gp, ox, da, oi)) and not _close(gp - ox - da, oi):
            out.append(Issue("Warning", "Operating income check", p,
                             f"Gross profit - opex - D&A = {_fmt(gp - ox - da)} but operating income = {_fmt(oi)}. "
                             f"There may be other operating items (e.g. other income) or a classification difference."))
        ie, tx, ni = g("interest_expense", p), g("taxes", p), g("net_income", p)
        if all(pd.notna(x) for x in (oi, ie, tx, ni)) and not _close(oi - ie - tx, ni):
            out.append(Issue("Info", "Net income bridge", p,
                             f"Operating income - interest - taxes = {_fmt(oi - ie - tx)} vs net income {_fmt(ni)}. "
                             f"Difference of {_fmt(ni - (oi - ie - tx))} suggests other non-operating items."))
        # Balance sheet
        ta, tl, eq = g("total_assets", p), g("total_liabilities", p), g("shareholders_equity", p)
        if all(pd.notna(x) for x in (ta, tl, eq)):
            if not _close(ta, tl + eq):
                out.append(Issue("Error", "Balance sheet balance", p,
                                 f"Total assets {_fmt(ta)} do not equal liabilities + equity {_fmt(tl + eq)} "
                                 f"(difference {_fmt(ta - tl - eq)})."))
        else:
            out.append(Issue("Info", "Balance sheet balance", p,
                             "Assets = Liabilities + Equity could not be checked (missing totals)."))
        ca, cl = g("current_assets", p), g("current_liabilities", p)
        if pd.notna(ca) and pd.notna(ta) and ca > ta + C.TOLERANCE_ABS:
            out.append(Issue("Error", "Balance sheet structure", p, "Current assets exceed total assets."))
        if pd.notna(cl) and pd.notna(tl) and cl > tl + C.TOLERANCE_ABS:
            out.append(Issue("Error", "Balance sheet structure", p, "Current liabilities exceed total liabilities."))
        comps = [g(f, p) for f in ("cash", "accounts_receivable", "inventory")]
        if pd.notna(ca) and all(pd.notna(c) for c in comps) and sum(comps) > ca + C.TOLERANCE_ABS:
            out.append(Issue("Error", "Balance sheet structure", p,
                             "Cash + receivables + inventory exceed total current assets."))
        if pd.notna(eq) and eq < 0:
            out.append(Issue("Warning", "Negative equity", p, f"Shareholders' equity is negative ({_fmt(eq)})."))
        # Cash flow
        cfo, capex, fcf = g("operating_cash_flow", p), g("capex", p), g("free_cash_flow", p)
        if all(pd.notna(x) for x in (cfo, capex, fcf)) and not _close(cfo - capex, fcf):
            out.append(Issue("Error", "Free cash flow check", p,
                             f"CFO - capex = {_fmt(cfo - capex)} but free cash flow = {_fmt(fcf)}."))
        cni, cda, cwc = g("cf_net_income", p), g("cf_depreciation_amortization", p), g("change_working_capital", p)
        if all(pd.notna(x) for x in (cni, cda, cwc, cfo)) and not _close(cni + cda + cwc, cfo):
            out.append(Issue("Warning", "Operating cash flow build", p,
                             f"Net income + D&A + change in working capital = {_fmt(cni + cda + cwc)} vs reported CFO "
                             f"{_fmt(cfo)}. Other non-cash items may exist."))
        if pd.notna(cni) and pd.notna(ni) and not _close(cni, ni):
            out.append(Issue("Error", "Cross-statement check", p,
                             f"Net income on the cash flow statement ({_fmt(cni)}) differs from the income statement ({_fmt(ni)})."))
        if pd.notna(cda) and pd.notna(da) and not _close(cda, da):
            out.append(Issue("Warning", "Cross-statement check", p,
                             f"D&A on the cash flow statement ({_fmt(cda)}) differs from the income statement ({_fmt(da)})."))
        cfi = g("investing_cash_flow", p)
        if pd.notna(cfi) and pd.notna(capex) and capex > 0 and cfi > 0 and capex > cfi:
            out.append(Issue("Info", "Cash flow signs", p,
                             "Investing cash flow is positive although capex was spent - check asset sales or sign conventions."))
        # Cash roll-forward
        pp = prior_period(ds, p)
        cff = g("financing_cash_flow", p)
        if pp and all(pd.notna(x) for x in (g("cash", p), g("cash", pp), cfo, cfi, cff)):
            net = cfo + cfi + cff
            delta = g("cash", p) - g("cash", pp)
            if not _close(net, delta):
                out.append(Issue("Warning", "Cash roll-forward", p,
                                 f"CFO + CFI + CFF = {_fmt(net)} but cash changed by {_fmt(delta)} "
                                 f"(FX effects or restricted cash could explain a difference)."))
        if ds.periods[p].estimate:
            out.append(Issue("Info", "Estimate period", p, "This period is labelled as an estimate / budget, not actual results."))

    # Period sequence
    kinds = {ds.periods[p].kind for p in periods}
    if len(kinds) > 1:
        out.append(Issue("Error", "Period mix", "All", "Annual and quarterly periods are mixed in one dataset."))
    years = sorted({ds.periods[p].fiscal_year for p in periods if ds.periods[p].kind == "annual"})
    gaps = [b for a, b in zip(years, years[1:]) if b - a > 1]
    if gaps:
        out.append(Issue("Warning", "Period gaps", "All",
                         f"Missing fiscal year(s) before {', '.join(f'FY{y}' for y in gaps)}; growth is not "
                         f"calculated across gaps."))
    for msg in ds.processing_log:
        out.append(Issue("Info", "Processing note", "-", msg))
    return out


def issues_frame(issues: list[Issue]) -> pd.DataFrame:
    if not issues:
        return pd.DataFrame(columns=["Severity", "Check", "Period", "Detail"])
    order = {"Error": 0, "Warning": 1, "Info": 2}
    df = pd.DataFrame([i.as_dict() for i in issues])
    return df.sort_values("Severity", key=lambda s: s.map(order), kind="stable").reset_index(drop=True)

"""All financial metric calculations.

Every metric returns NaN (never 0) when it cannot be calculated, and the reason
is recorded so the UI and reports can say *why* a figure is unavailable.
Growth rates are only computed between comparable periods (consecutive fiscal
years, or the same quarter one year earlier) and never across a negative or zero base.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

import config as C
from modules.data_processing import CompanyDataset

# key: (label, unit, formula)
METRICS = {
    # Income statement
    "revenue": ("Revenue", "$", "Reported revenue"),
    "revenue_growth": ("Revenue Growth", "%", "(Revenue - Prior Revenue) / Prior Revenue x 100"),
    "cogs": ("Cost of Goods Sold", "$", "Reported COGS"),
    "gross_profit": ("Gross Profit", "$", "Revenue - COGS"),
    "gross_profit_growth": ("Gross Profit Growth", "%", "(GP - Prior GP) / Prior GP x 100"),
    "gross_margin": ("Gross Profit Margin", "%", "Gross Profit / Revenue x 100"),
    "operating_expenses": ("Operating Expenses (excl. D&A)", "$", "Reported opex excluding D&A"),
    "opex_growth": ("Operating Expense Growth", "%", "(Opex - Prior Opex) / Prior Opex x 100"),
    "opex_pct_revenue": ("Opex as % of Revenue", "%", "Operating Expenses / Revenue x 100"),
    "depreciation_amortization": ("Depreciation & Amortization", "$", "Reported D&A"),
    "ebitda": ("EBITDA", "$", "Operating Income + D&A"),
    "ebitda_growth": ("EBITDA Growth", "%", "(EBITDA - Prior EBITDA) / Prior EBITDA x 100"),
    "ebitda_margin": ("EBITDA Margin", "%", "EBITDA / Revenue x 100"),
    "operating_income": ("Operating Income", "$", "Reported operating income (EBIT)"),
    "operating_margin": ("Operating Margin", "%", "Operating Income / Revenue x 100"),
    "net_income": ("Net Income", "$", "Reported net income"),
    "net_income_growth": ("Net Income Growth", "%", "(NI - Prior NI) / Prior NI x 100"),
    "net_margin": ("Net Profit Margin", "%", "Net Income / Revenue x 100"),
    # Balance sheet
    "cash": ("Cash Position", "$", "Cash & cash equivalents"),
    "working_capital": ("Working Capital", "$", "Current Assets - Current Liabilities"),
    "current_ratio": ("Current Ratio", "x", "Current Assets / Current Liabilities"),
    "quick_ratio": ("Quick Ratio", "x", "(Current Assets - Inventory) / Current Liabilities"),
    "total_debt": ("Total Debt", "$", "Short-Term Debt + Long-Term Debt"),
    "net_debt": ("Net Debt", "$", "Total Debt - Cash"),
    "debt_to_equity": ("Debt-to-Equity", "x", "Total Debt / Shareholders' Equity"),
    "debt_to_ebitda": ("Total Debt / EBITDA", "x", "Total Debt / EBITDA (annual periods only)"),
    "total_assets_change": ("Change in Total Assets", "$", "Total Assets - Prior Total Assets"),
    "total_liabilities_change": ("Change in Total Liabilities", "$", "Total Liabilities - Prior Total Liabilities"),
    "equity_change": ("Change in Equity", "$", "Equity - Prior Equity"),
    # Cash flow
    "operating_cash_flow": ("Operating Cash Flow", "$", "Reported CFO"),
    "investing_cash_flow": ("Investing Cash Flow", "$", "Reported CFI"),
    "financing_cash_flow": ("Financing Cash Flow", "$", "Reported CFF"),
    "capex": ("Capital Expenditures", "$", "Reported capex (positive = cash spent)"),
    "free_cash_flow": ("Free Cash Flow", "$", "Operating Cash Flow - Capital Expenditures"),
    "cfo_growth": ("Operating Cash Flow Growth", "%", "(CFO - Prior CFO) / Prior CFO x 100"),
    "fcf_growth": ("Free Cash Flow Growth", "%", "(FCF - Prior FCF) / Prior FCF x 100"),
    "cfo_to_net_income": ("Operating Cash Flow / Net Income", "x", "CFO / Net Income"),
    "fcf_margin": ("FCF Margin", "%", "Free Cash Flow / Revenue x 100"),
    "fcf_conversion": ("FCF / EBITDA", "%", "Free Cash Flow / EBITDA x 100"),
    "capex_pct_revenue": ("Capex as % of Revenue", "%", "Capital Expenditures / Revenue x 100"),
}
METRIC_LABELS = {k: v[0] for k, v in METRICS.items()}
METRIC_UNITS = {k: v[1] for k, v in METRICS.items()}

IS_METRICS = ["revenue", "revenue_growth", "cogs", "gross_profit", "gross_profit_growth", "gross_margin",
              "operating_expenses", "opex_growth", "opex_pct_revenue", "depreciation_amortization",
              "operating_income", "operating_margin", "ebitda", "ebitda_growth", "ebitda_margin",
              "net_income", "net_income_growth", "net_margin"]
BS_METRICS = ["cash", "working_capital", "current_ratio", "quick_ratio", "total_debt", "net_debt",
              "debt_to_equity", "debt_to_ebitda", "total_assets_change", "total_liabilities_change", "equity_change"]
CF_METRICS = ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capex", "free_cash_flow",
              "cfo_growth", "fcf_growth", "cfo_to_net_income", "fcf_margin", "fcf_conversion", "capex_pct_revenue"]


def safe_div(a: float, b: float) -> float:
    if a is None or b is None or pd.isna(a) or pd.isna(b) or b == 0:
        return np.nan
    return float(a) / float(b)


def prior_period(ds: CompanyDataset, label: str) -> Optional[str]:
    """Comparable prior period: previous fiscal year (annual) or the same quarter one
    year earlier (quarterly). Never a period of a different length or estimate status."""
    p = ds.periods.get(label)
    if p is None:
        return None
    for l, q in ds.periods.items():
        if q.kind != p.kind or q.estimate != p.estimate:
            continue
        if p.kind == "annual" and q.fiscal_year == p.fiscal_year - 1:
            return l
        if p.kind == "quarterly" and q.fiscal_year == p.fiscal_year - 1 and q.quarter == p.quarter:
            return l
    return None


@dataclass
class MetricResult:
    values: pd.DataFrame                    # index=metric key, columns=period labels
    reasons: dict = field(default_factory=dict)  # (metric, period) -> why NaN

    def get(self, metric: str, period: str) -> float:
        try:
            v = self.values.at[metric, period]
            return float(v) if pd.notna(v) else np.nan
        except KeyError:
            return np.nan

    def row(self, metric: str) -> pd.Series:
        return self.values.loc[metric].astype(float)

    def reason(self, metric: str, period: str) -> str:
        return self.reasons.get((metric, period), "")

    def table(self, metrics: list[str], periods: Optional[list[str]] = None) -> pd.DataFrame:
        periods = periods or list(self.values.columns)
        t = self.values.loc[metrics, periods].copy()
        t.index = [METRIC_LABELS[m] for m in metrics]
        return t


def _growth(cur: float, prev: float) -> tuple[float, str]:
    if pd.isna(prev):
        return np.nan, "No comparable prior period"
    if pd.isna(cur):
        return np.nan, "Current value missing"
    if prev <= 0:
        return np.nan, "Not meaningful: prior-period base is zero or negative"
    return (cur - prev) / prev * 100.0, ""


def compute_metrics(ds: CompanyDataset, periods: Optional[list[str]] = None) -> MetricResult:
    periods = periods or ds.ordered_periods()
    vals = pd.DataFrame(np.nan, index=list(METRICS), columns=periods, dtype=float)
    reasons: dict = {}
    g = ds.get

    def need(metric, period, **inputs):
        missing = [C.FIELD_LABELS.get(k, k) for k, v in inputs.items() if pd.isna(v)]
        if missing:
            reasons[(metric, period)] = "Missing: " + ", ".join(missing)
            return False
        return True

    def put(metric, period, value, why_if_nan="Division by zero or undefined"):
        vals.at[metric, period] = value
        if pd.isna(value) and (metric, period) not in reasons:
            reasons[(metric, period)] = why_if_nan

    ebitda_cache = {}
    for p in periods:
        rev, cogs, gp = g("revenue", p), g("cogs", p), g("gross_profit", p)
        ox, da, oi, ni = g("operating_expenses", p), g("depreciation_amortization", p), g("operating_income", p), g("net_income", p)
        for k, v in (("revenue", rev), ("cogs", cogs), ("gross_profit", gp), ("operating_expenses", ox),
                     ("depreciation_amortization", da), ("operating_income", oi), ("net_income", ni)):
            if need(k, p, **{k: v}):
                put(k, p, v)
        ebitda = oi + da if need("ebitda", p, operating_income=oi, depreciation_amortization=da) else np.nan
        ebitda_cache[p] = ebitda
        put("ebitda", p, ebitda)
        for m, num, nk in (("gross_margin", gp, "gross_profit"), ("ebitda_margin", ebitda, "ebitda"),
                           ("operating_margin", oi, "operating_income"), ("net_margin", ni, "net_income"),
                           ("opex_pct_revenue", ox, "operating_expenses")):
            if need(m, p, revenue=rev, **{nk: num}):
                put(m, p, safe_div(num, rev) * 100, "Revenue is zero")
        # Balance sheet
        ca, cl, inv = g("current_assets", p), g("current_liabilities", p), g("inventory", p)
        cash, eq = g("cash", p), g("shareholders_equity", p)
        std, ltd = g("short_term_debt", p), g("long_term_debt", p)
        if need("cash", p, cash=cash):
            put("cash", p, cash)
        if need("working_capital", p, current_assets=ca, current_liabilities=cl):
            put("working_capital", p, ca - cl)
        if need("current_ratio", p, current_assets=ca, current_liabilities=cl):
            put("current_ratio", p, safe_div(ca, cl), "Current liabilities are zero")
        if need("quick_ratio", p, current_assets=ca, inventory=inv, current_liabilities=cl):
            put("quick_ratio", p, safe_div(ca - inv, cl), "Current liabilities are zero")
        td = std + ltd if need("total_debt", p, short_term_debt=std, long_term_debt=ltd) else np.nan
        put("total_debt", p, td)
        if need("net_debt", p, total_debt=td, cash=cash):
            put("net_debt", p, td - cash)
        if need("debt_to_equity", p, total_debt=td, shareholders_equity=eq):
            if eq <= 0:
                reasons[("debt_to_equity", p)] = "Not meaningful: shareholders' equity is zero or negative"
            else:
                put("debt_to_equity", p, safe_div(td, eq))
        if ds.periods[p].kind != "annual":
            reasons[("debt_to_ebitda", p)] = "Only calculated for annual periods (quarterly EBITDA is not annualised)"
        elif need("debt_to_ebitda", p, total_debt=td, ebitda=ebitda):
            if ebitda <= 0:
                reasons[("debt_to_ebitda", p)] = "Not meaningful: EBITDA is zero or negative"
            else:
                put("debt_to_ebitda", p, safe_div(td, ebitda))
        # Cash flow
        cfo, cfi, cff, capex = g("operating_cash_flow", p), g("investing_cash_flow", p), g("financing_cash_flow", p), g("capex", p)
        fcf = g("free_cash_flow", p)
        for k, v in (("operating_cash_flow", cfo), ("investing_cash_flow", cfi), ("financing_cash_flow", cff),
                     ("capex", capex), ("free_cash_flow", fcf)):
            if need(k, p, **{k: v}):
                put(k, p, v)
        if need("cfo_to_net_income", p, operating_cash_flow=cfo, net_income=ni):
            if ni <= 0:
                reasons[("cfo_to_net_income", p)] = "Not meaningful: net income is zero or negative"
            else:
                put("cfo_to_net_income", p, safe_div(cfo, ni))
        if need("fcf_margin", p, free_cash_flow=fcf, revenue=rev):
            put("fcf_margin", p, safe_div(fcf, rev) * 100, "Revenue is zero")
        if need("fcf_conversion", p, free_cash_flow=fcf, ebitda=ebitda):
            if ebitda <= 0:
                reasons[("fcf_conversion", p)] = "Not meaningful: EBITDA is zero or negative"
            else:
                put("fcf_conversion", p, safe_div(fcf, ebitda) * 100)
        if need("capex_pct_revenue", p, capex=capex, revenue=rev):
            put("capex_pct_revenue", p, safe_div(capex, rev) * 100, "Revenue is zero")

    # Period-over-period items
    for p in periods:
        pp = prior_period(ds, p)
        prev_ebitda = ebitda_cache.get(pp) if pp in ebitda_cache else (
            g("operating_income", pp) + g("depreciation_amortization", pp) if pp else np.nan)
        pairs = {
            "revenue_growth": ("revenue",), "gross_profit_growth": ("gross_profit",),
            "opex_growth": ("operating_expenses",), "net_income_growth": ("net_income",),
            "cfo_growth": ("operating_cash_flow",), "fcf_growth": ("free_cash_flow",),
        }
        for m, (f,) in pairs.items():
            v, why = _growth(g(f, p), g(f, pp) if pp else np.nan)
            vals.at[m, p] = v
            if why:
                reasons[(m, p)] = why
        v, why = _growth(ebitda_cache.get(p, np.nan), prev_ebitda if pp else np.nan)
        vals.at["ebitda_growth", p] = v
        if why:
            reasons[("ebitda_growth", p)] = why
        for m, f in (("total_assets_change", "total_assets"), ("total_liabilities_change", "total_liabilities"),
                     ("equity_change", "shareholders_equity")):
            if pp is None:
                reasons[(m, p)] = "No comparable prior period"
            elif need(m, p, **{f: g(f, p)}) and need(m, p, **{"prior " + C.FIELD_LABELS[f]: g(f, pp)}):
                vals.at[m, p] = g(f, p) - g(f, pp)
    return MetricResult(vals, reasons)


def cagr(first: float, last: float, years: float) -> float:
    if pd.isna(first) or pd.isna(last) or first <= 0 or last <= 0 or years <= 0:
        return np.nan
    return ((last / first) ** (1 / years) - 1) * 100


def headline(ds: CompanyDataset, mr: MetricResult, period: str) -> dict:
    keys = ["revenue", "revenue_growth", "ebitda", "ebitda_margin", "gross_profit", "gross_margin",
            "net_income", "net_margin", "free_cash_flow", "operating_cash_flow"]
    return {k: mr.get(k, period) for k in keys}

"""Cash flow statement analysis: tables and cash-generation commentary."""
from __future__ import annotations

import pandas as pd

import config as C
from modules.data_processing import CompanyDataset, statement_table
from modules.financial_calculations import METRIC_UNITS, MetricResult
from modules.formatting import money_words, pct, ratio

RATIO_ROWS = ["free_cash_flow", "cfo_growth", "fcf_growth", "cfo_to_net_income", "fcf_margin", "fcf_conversion",
              "capex_pct_revenue"]


def tables(ds: CompanyDataset, mr: MetricResult, periods: list[str]):
    stmt, src = statement_table(ds, C.CASH_FLOW, periods, with_sources=True)
    ratios = mr.table(RATIO_ROWS, periods)
    units = [METRIC_UNITS[m] for m in RATIO_ROWS]
    return stmt, src, ratios, units


def commentary(ds: CompanyDataset, mr: MetricResult, periods: list[str]) -> list[str]:
    out = []
    last = periods[-1]
    cfo, capex, fcf = mr.get("operating_cash_flow", last), mr.get("capex", last), mr.get("free_cash_flow", last)
    if pd.isna(cfo):
        return [f"Operating cash flow is not available for {last}; cash generation cannot be assessed."]
    gen = "generated" if cfo > 0 else "consumed"
    out.append(f"In {last} the company {gen} {money_words(abs(cfo))} of cash from operations.")
    if pd.notna(capex) and pd.notna(fcf):
        share = capex / cfo * 100 if cfo > 0 else float("nan")
        out.append(f"After {money_words(capex)} of capital expenditures"
                   + (f" ({pct(share)} of operating cash flow)" if pd.notna(share) else "")
                   + f", {money_words(abs(fcf))} {'remained as free cash flow' if fcf >= 0 else 'of free cash flow was consumed (negative FCF)'}.")
    conv = mr.get("cfo_to_net_income", last)
    if pd.notna(conv):
        out.append(f"Operating cash flow was {ratio(conv)} net income"
                   + (" - earnings are converting into cash." if conv >= 1 else
                      " - part of reported earnings has not yet converted into cash (often working-capital build)."))
    neg = [p for p in periods if pd.notna(mr.get("operating_cash_flow", p)) and mr.get("operating_cash_flow", p) < 0]
    if neg:
        out.append(f"Operating cash flow was negative in {', '.join(neg)}.")
    cfi, cff = mr.get("investing_cash_flow", last), mr.get("financing_cash_flow", last)
    if pd.notna(cff):
        out.append(f"Financing cash flow of {money_words(cff)} reflects "
                   + ("net repayments/distributions to lenders and owners." if cff < 0 else "net new funding raised."))
    f = mr.row("free_cash_flow")[periods].dropna()
    if len(f) > 1:
        out.append(f"Free cash flow {'improved' if f.iloc[-1] > f.iloc[0] else 'weakened'} from {money_words(f.iloc[0])} "
                   f"({f.index[0]}) to {money_words(f.iloc[-1])} ({f.index[-1]}).")
    return out

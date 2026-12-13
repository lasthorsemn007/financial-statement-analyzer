"""Income statement analysis: tables and written commentary."""
from __future__ import annotations

import pandas as pd

import config as C
from modules.data_processing import CompanyDataset, statement_table
from modules.financial_calculations import IS_METRICS, METRIC_UNITS, MetricResult
from modules.formatting import money_words, pct

RATIO_ROWS = ["revenue_growth", "gross_profit_growth", "gross_margin", "ebitda", "ebitda_growth", "ebitda_margin",
              "opex_growth", "opex_pct_revenue", "operating_margin", "net_income_growth", "net_margin"]


def tables(ds: CompanyDataset, mr: MetricResult, periods: list[str]):
    stmt, src = statement_table(ds, C.INCOME_STATEMENT, periods, with_sources=True)
    ratios = mr.table(RATIO_ROWS, periods)
    units = [METRIC_UNITS[m] for m in RATIO_ROWS]
    return stmt, src, ratios, units


def commentary(ds: CompanyDataset, mr: MetricResult, periods: list[str]) -> list[str]:
    out = []
    first, last = periods[0], periods[-1]
    r0, r1 = mr.get("revenue", first), mr.get("revenue", last)
    if pd.notna(r0) and pd.notna(r1) and len(periods) > 1:
        g = [mr.get("revenue_growth", p) for p in periods[1:]]
        g = [x for x in g if pd.notna(x)]
        if g:
            out.append(f"Revenue moved from {money_words(r0)} in {first} to {money_words(r1)} in {last}; "
                       f"year-over-year growth ranged from {pct(min(g))} to {pct(max(g))}.")
    gm = mr.row("gross_margin")[periods].dropna()
    if len(gm) > 1:
        d = gm.iloc[-1] - gm.iloc[0]
        kept = "more" if d > 0.05 else "less" if d < -0.05 else "about the same share"
        out.append(f"Gross profit margin was {pct(gm.iloc[-1])} in {gm.index[-1]} versus {pct(gm.iloc[0])} in "
                   f"{gm.index[0]}: the company kept {kept} of each revenue dollar after direct costs.")
    elif len(gm):
        out.append(f"Gross profit margin was {pct(gm.iloc[-1])} in {gm.index[-1]}.")
    em = mr.row("ebitda_margin")[periods].dropna()
    eb = mr.row("ebitda")[periods].dropna()
    if len(eb):
        out.append(f"EBITDA (operating income + D&A) was {money_words(eb.iloc[-1])} in {eb.index[-1]}, an EBITDA margin of "
                   f"{pct(em.iloc[-1]) if len(em) else 'n/a'}. EBITDA approximates operating cash earnings before "
                   f"financing, taxes and non-cash charges.")
    ox = mr.row("opex_pct_revenue")[periods].dropna()
    if len(ox) > 1:
        direction = "fell" if ox.iloc[-1] < ox.iloc[0] - 0.1 else "rose" if ox.iloc[-1] > ox.iloc[0] + 0.1 else "was broadly unchanged"
        out.append(f"Operating expenses (excluding D&A) as a share of revenue {direction} "
                   f"({pct(ox.iloc[0])} to {pct(ox.iloc[-1])}).")
    nm = mr.row("net_margin")[periods].dropna()
    if len(nm):
        out.append(f"Net profit margin was {pct(nm.iloc[-1])} in {nm.index[-1]}, after interest and taxes.")
    missing = [C.FIELD_LABELS[f] for f in C.STATEMENT_FIELDS[C.INCOME_STATEMENT]
               if ds.values.loc[periods, f].isna().all()]
    if missing:
        out.append("Not provided: " + ", ".join(missing) + ". Metrics depending on these items are shown as n/a.")
    return out

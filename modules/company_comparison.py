"""Multi-company comparison on consistent periods and definitions."""
from __future__ import annotations

import calendar

import numpy as np
import pandas as pd

import config as C
from modules.data_processing import CompanyDataset
from modules.financial_calculations import METRIC_LABELS, METRIC_UNITS, compute_metrics

COMPARE_METRICS = ["revenue", "revenue_growth", "gross_margin", "ebitda", "ebitda_margin", "operating_margin",
                   "net_margin", "total_debt", "debt_to_equity", "free_cash_flow", "working_capital"]


def common_periods(datasets: list[CompanyDataset]) -> list[str]:
    """Period labels present in every dataset (same period type only)."""
    if not datasets:
        return []
    sets = [set(d.ordered_periods()) for d in datasets]
    common = set.intersection(*sets)
    ref = datasets[0]
    return sorted(common, key=lambda l: ref.periods[l].sort_key)


def comparability_notes(datasets: list[CompanyDataset], periods: list[str]) -> list[dict]:
    notes = []
    kinds = {d.name: d.period_type for d in datasets}
    if len(set(kinds.values())) > 1:
        notes.append({"Type": "Reporting period", "Severity": "Error",
                      "Detail": "Companies use different period types (" + ", ".join(f"{k}: {v}" for k, v in kinds.items())
                                + "). Only identical period labels are compared."})
    fye = {d.name: d.fye_month for d in datasets}
    if len(set(fye.values())) > 1:
        notes.append({"Type": "Fiscal year end", "Severity": "Warning",
                      "Detail": "Fiscal years end in different months ("
                                + ", ".join(f"{k}: {calendar.month_name[v]}" for k, v in fye.items())
                                + "). 'FY2024' therefore covers different 12-month windows; growth and margins are "
                                  "comparable as annual figures but not perfectly time-aligned."})
    cur = {d.currency for d in datasets}
    if len(cur) > 1:
        notes.append({"Type": "Currency", "Severity": "Error",
                      "Detail": f"Different currencies ({', '.join(cur)}). Dollar amounts are not comparable without conversion."})
    allp = set().union(*[set(d.ordered_periods()) for d in datasets])
    excluded = sorted(allp - set(periods))
    if excluded:
        notes.append({"Type": "Reporting period", "Severity": "Info",
                      "Detail": f"Periods not available for every company were excluded: {', '.join(excluded)}."})
    for d in datasets:
        if any("include D&A" in m for m in d.processing_log):
            notes.append({"Type": "Accounting classification", "Severity": "Warning",
                          "Detail": f"{d.name}: reported operating expenses included D&A and were restated to exclude it."})
        calc = (d.sources.loc[[p for p in periods if p in d.sources.index]] == C.SRC_CALCULATED).sum().sum()
        if calc:
            notes.append({"Type": "Data source", "Severity": "Info",
                          "Detail": f"{d.name}: {int(calc)} value(s) in the compared periods were calculated by the app "
                                    f"from other reported figures."})
        if d.is_sample:
            notes.append({"Type": "Data source", "Severity": "Info", "Detail": f"{d.name} is fictional sample data."})
        if any(d.periods[p].estimate for p in periods if p in d.periods):
            notes.append({"Type": "Reporting period", "Severity": "Warning",
                          "Detail": f"{d.name}: some compared periods are estimates/budget."})
    return notes


def comparison_table(datasets: list[CompanyDataset], period: str, metrics=None) -> tuple[pd.DataFrame, list[dict]]:
    """Rows = metrics, columns = companies, for one period. Also returns missing-data notes."""
    metrics = metrics or COMPARE_METRICS
    data, missing = {}, []
    for d in datasets:
        mr = compute_metrics(d)
        col = []
        for m in metrics:
            v = mr.get(m, period) if period in mr.values.columns else np.nan
            if pd.isna(v):
                missing.append({"Type": "Missing information", "Severity": "Warning",
                                "Detail": f"{d.name} - {METRIC_LABELS[m]} ({period}): "
                                          f"{mr.reason(m, period) or 'period not available'}"})
            col.append(v)
        data[d.name] = col
    df = pd.DataFrame(data, index=metrics)
    return df, missing


def comparison_long(datasets: list[CompanyDataset], periods: list[str], metric: str) -> pd.DataFrame:
    rows = []
    for d in datasets:
        mr = compute_metrics(d)
        for p in periods:
            rows.append({"Company": d.name, "Period": p, "Value": mr.get(metric, p)})
    return pd.DataFrame(rows)


def labelled(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    units = [METRIC_UNITS[m] for m in df.index]
    out = df.copy()
    out.index = [METRIC_LABELS[m] for m in df.index]
    return out, units

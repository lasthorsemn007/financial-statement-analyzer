"""Balance sheet analysis: tables, liquidity & leverage commentary."""
from __future__ import annotations

import pandas as pd

import config as C
from modules.data_processing import CompanyDataset, statement_table
from modules.financial_calculations import METRIC_UNITS, MetricResult
from modules.formatting import money, money_words, ratio

RATIO_ROWS = ["working_capital", "current_ratio", "quick_ratio", "total_debt", "net_debt", "debt_to_equity",
              "debt_to_ebitda", "cash", "total_assets_change", "total_liabilities_change", "equity_change"]


def tables(ds: CompanyDataset, mr: MetricResult, periods: list[str]):
    stmt, src = statement_table(ds, C.BALANCE_SHEET, periods, with_sources=True)
    ratios = mr.table(RATIO_ROWS, periods)
    units = [METRIC_UNITS[m] for m in RATIO_ROWS]
    return stmt, src, ratios, units


def balance_check(ds: CompanyDataset, periods: list[str]) -> pd.DataFrame:
    rows = []
    for p in periods:
        ta, tl, eq = ds.get("total_assets", p), ds.get("total_liabilities", p), ds.get("shareholders_equity", p)
        diff = ta - (tl + eq) if all(pd.notna(x) for x in (ta, tl, eq)) else float("nan")
        rows.append({"Period": p, "Total Assets": money(ta), "Liabilities + Equity": money(tl + eq) if pd.notna(tl) and pd.notna(eq) else "n/a",
                     "Difference": money(diff), "Status": "Balanced" if pd.notna(diff) and abs(diff) < 1 else
                     ("Cannot check" if pd.isna(diff) else "Does not balance")})
    return pd.DataFrame(rows)


def commentary(ds: CompanyDataset, mr: MetricResult, periods: list[str]) -> list[str]:
    out, concerns = [], []
    last = periods[-1]
    wc, cr, qr = mr.get("working_capital", last), mr.get("current_ratio", last), mr.get("quick_ratio", last)
    if pd.notna(wc):
        out.append(f"Working capital was {money_words(wc)} in {last}, with a current ratio of {ratio(cr)}"
                   + (f" and a quick ratio of {ratio(qr)}." if pd.notna(qr) else "."))
        if wc < 0:
            concerns.append(f"Liquidity concern: current liabilities exceed current assets in {last}.")
        elif pd.notna(cr) and cr < C.RISK_THRESHOLDS["current_ratio_review"]:
            concerns.append(f"Liquidity watch: current ratio of {ratio(cr)} leaves a thin buffer.")
    else:
        out.append(f"Working capital cannot be calculated for {last}: {mr.reason('working_capital', last)}.")
    td, de, nd, debitda = (mr.get("total_debt", last), mr.get("debt_to_equity", last),
                           mr.get("net_debt", last), mr.get("debt_to_ebitda", last))
    if pd.notna(td):
        txt = f"Total debt was {money_words(td)}"
        if pd.notna(nd):
            txt += f" ({'net cash of ' + money_words(-nd) if nd < 0 else 'net debt of ' + money_words(nd)} after cash)"
        txt += f"; debt-to-equity was {ratio(de)}" if pd.notna(de) else f"; debt-to-equity n/a ({mr.reason('debt_to_equity', last)})"
        if pd.notna(debitda):
            txt += f" and total debt was {ratio(debitda)} EBITDA"
        out.append(txt + ".")
        if pd.notna(de) and de >= C.RISK_THRESHOLDS["debt_to_equity_review"]:
            concerns.append(f"Leverage concern: debt-to-equity of {ratio(de)}.")
        if pd.notna(debitda) and debitda >= C.RISK_THRESHOLDS["debt_to_ebitda_review"]:
            concerns.append(f"Leverage concern: debt of {ratio(debitda)} EBITDA.")
    else:
        out.append(f"Total debt cannot be determined for {last}: {mr.reason('total_debt', last)}.")
    tds = mr.row("total_debt")[periods].dropna()
    if len(tds) > 1:
        out.append(f"Debt {'decreased' if tds.iloc[-1] < tds.iloc[0] else 'increased' if tds.iloc[-1] > tds.iloc[0] else 'was unchanged'} "
                   f"from {money_words(tds.iloc[0])} ({tds.index[0]}) to {money_words(tds.iloc[-1])} ({tds.index[-1]}).")
    eq = ds.get("shareholders_equity", last)
    if pd.notna(eq) and eq <= 0:
        concerns.append(f"Shareholders' equity is {'negative' if eq < 0 else 'zero'} in {last}.")
    if not concerns:
        concerns.append("No liquidity or leverage concerns identified from the data provided (thresholds in Risk Assessment).")
    return out + concerns

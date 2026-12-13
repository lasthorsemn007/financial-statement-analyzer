"""Financial risk assessment.

Produces a table of indicators. Each finding is classified as:
* "Warning sign"            - the metric itself shows a financial weakness
* "Requires investigation"  - not necessarily negative, but should be examined
* "No concern identified"   - nothing notable in the data provided
* "Insufficient data"       - the metric could not be calculated
No overall score is produced, and no buy / don't-buy conclusion is drawn.
Thresholds are heuristics (config.RISK_THRESHOLDS) and are displayed to the user.
"""
from __future__ import annotations

import pandas as pd

import config as C
from modules.data_processing import CompanyDataset
from modules.financial_calculations import MetricResult
from modules.formatting import money, pct, ratio

T = C.RISK_THRESHOLDS
WARNING, REVIEW, OK, NODATA = "Warning sign", "Requires investigation", "No concern identified", "Insufficient data"


def _f(indicator, result, cls, explanation, metric, why="", investigate=""):
    return {"Financial Indicator": indicator, "Result": result, "Classification": cls,
            "Explanation": explanation, "Metric": metric, "Why it may matter": why, "What to investigate": investigate}


def _series(mr, metric, periods):
    return mr.row(metric)[periods].dropna()


def assess(ds: CompanyDataset, mr: MetricResult, periods: list[str]) -> list[dict]:
    out = []
    last = periods[-1]

    # 1 Revenue growth
    g = _series(mr, "revenue_growth", periods)
    if g.empty:
        out.append(_f("Revenue Growth", "Review", NODATA, "Revenue growth could not be calculated for the selected periods.",
                      "Revenue growth: n/a", "Growth trend is a primary driver of valuation.",
                      "Provide at least two comparable periods of revenue."))
    else:
        declines = [p for p in g.index if g[p] < 0]
        latest = g.iloc[-1]
        metric = f"Latest revenue growth ({g.index[-1]}): {pct(latest, signed=True)}; range {pct(g.min())} to {pct(g.max())}"
        if latest < 0 and len(declines) >= 2:
            out.append(_f("Revenue Growth", "Negative", WARNING, f"Revenue declined in {len(declines)} periods, including the latest.",
                          metric, "Sustained revenue decline can indicate lost customers, pricing pressure or market contraction.",
                          "Customer-level revenue, churn, pricing history and backlog."))
        elif latest < 0:
            out.append(_f("Revenue Growth", "Negative", WARNING, "Revenue declined in the most recent period.", metric,
                          "A recent decline may signal a change in trajectory.",
                          "Whether the decline is one-off (lost contract, timing) or the start of a trend."))
        elif declines:
            out.append(_f("Revenue Growth", "Review", REVIEW, f"Revenue grew in the latest period but declined in {', '.join(declines)}.",
                          metric, "Volatile revenue makes earnings harder to forecast.", "Causes of the earlier decline and revenue concentration."))
        elif g.max() - g.min() > 15:
            out.append(_f("Revenue Growth", "Positive", REVIEW, "Revenue grew every year, but growth rates varied widely.", metric,
                          "Large swings in growth can reflect one-off contracts or acquisitions.", "Organic vs. acquired growth; one-off contracts."))
        else:
            out.append(_f("Revenue Growth", "Positive", OK, "Revenue grew in every comparable period.", metric))

    # 2/3 Margins
    for metric_key, name in (("gross_margin", "Gross Profit Margin"), ("ebitda_margin", "EBITDA Margin")):
        s = _series(mr, metric_key, periods)
        if len(s) < 2:
            out.append(_f(name, "Review", NODATA, f"{name} trend could not be measured.", f"{name}: n/a",
                          "Margin trend indicates pricing power and cost control.", "Provide revenue, COGS, operating income and D&A."))
            continue
        chg = s.iloc[-1] - s.iloc[0]
        metric = f"{s.index[0]}: {pct(s.iloc[0])} -> {s.index[-1]}: {pct(s.iloc[-1])} ({chg:+.1f} pts)"
        if chg <= -T["margin_change_pts_warning"]:
            out.append(_f(name, "Declining", WARNING, f"{name} fell by {abs(chg):.1f} percentage points.", metric,
                          "Material margin erosion reduces earnings and may persist.", "Cost inflation, pricing, product/customer mix, one-off costs."))
        elif chg <= -T["margin_change_pts_review"]:
            out.append(_f(name, "Declining", REVIEW, f"{name} declined by {abs(chg):.1f} percentage points.", metric,
                          "A gradual decline can compound over time.", "Line-item cost trends versus revenue."))
        elif chg >= T["margin_change_pts_warning"]:
            out.append(_f(name, "Improving", REVIEW, f"{name} improved substantially (+{chg:.1f} pts).", metric,
                          "Unusually fast margin expansion should be confirmed as sustainable.",
                          "Whether improvement reflects one-offs, reclassifications or cost deferrals."))
        elif chg >= T["margin_change_pts_review"]:
            out.append(_f(name, "Improving", OK, f"{name} improved by {chg:.1f} percentage points.", metric))
        else:
            out.append(_f(name, "Stable", OK, f"{name} stayed within {T['margin_change_pts_review']:.0f} pts of its starting level.", metric))

    # 4 Operating expenses
    og, rg = _series(mr, "opex_growth", periods), _series(mr, "revenue_growth", periods)
    common = og.index.intersection(rg.index)
    if common.empty:
        out.append(_f("Operating Expenses", "Review", NODATA, "Opex growth vs revenue growth could not be compared.",
                      "n/a", "", "Provide operating expenses for at least two periods."))
    else:
        gap = og[common] - rg[common]
        faster = [p for p in common if gap[p] > T["opex_growth_gap_pts"]]
        metric = f"Latest opex growth {pct(og[common[-1]], signed=True)} vs revenue growth {pct(rg[common[-1]], signed=True)}"
        if len(faster) >= 2 or (faster and faster[-1] == common[-1]):
            out.append(_f("Operating Expenses", "Growing faster than revenue", REVIEW,
                          f"Opex grew more than {T['opex_growth_gap_pts']:.0f} pts faster than revenue in {', '.join(faster)}.",
                          metric, "If sustained, cost growth ahead of revenue erodes operating margins.",
                          "Headcount, rent and discretionary spend; whether costs are investment for growth or inefficiency."))
        else:
            out.append(_f("Operating Expenses", "In line / slower than revenue", OK,
                          "Operating expenses did not grow materially faster than revenue.", metric))

    # 5 Debt levels
    de, debitda, td = mr.get("debt_to_equity", last), mr.get("debt_to_ebitda", last), mr.get("total_debt", last)
    if pd.isna(td):
        out.append(_f("Debt Levels", "Review", NODATA, f"Total debt could not be determined for {last}: {mr.reason('total_debt', last)}.",
                      "Total debt: n/a", "Leverage determines financial flexibility and refinancing risk.",
                      "Obtain debt schedules (all loans, lines of credit, leases)."))
    else:
        metric = f"{last}: total debt {money(td)}, debt/equity {ratio(de)}, debt/EBITDA {ratio(debitda)}"
        eq = ds.get("shareholders_equity", last)
        if (pd.notna(eq) and eq <= 0) or (pd.notna(de) and de >= T["debt_to_equity_warning"]) or \
                (pd.notna(debitda) and debitda >= T["debt_to_ebitda_warning"]):
            out.append(_f("Debt Levels", "High", WARNING, "Leverage is high relative to equity and/or EBITDA.", metric,
                          "High leverage increases default and refinancing risk and limits capacity for acquisition financing.",
                          "Debt maturities, covenants, interest rates, personal guarantees."))
        elif (pd.notna(de) and de >= T["debt_to_equity_review"]) or (pd.notna(debitda) and debitda >= T["debt_to_ebitda_review"]):
            out.append(_f("Debt Levels", "Review", REVIEW, "Leverage is moderate-to-elevated.", metric,
                          "Existing debt affects how much new financing a buyer can raise.",
                          "Debt terms, covenants, whether debt is repaid at closing."))
        else:
            out.append(_f("Debt Levels", "Modest", OK,
                          "Leverage is modest relative to equity and EBITDA.", metric,
                          "", "Confirm all debt-like items (leases, deferred payments) are captured."))

    # 6 Working capital / 7 Liquidity
    wc, cr = mr.get("working_capital", last), mr.get("current_ratio", last)
    wcs = _series(mr, "working_capital", periods)
    if pd.isna(wc):
        out.append(_f("Working Capital", "Review", NODATA, f"Working capital not available: {mr.reason('working_capital', last)}.", "n/a",
                      "Working capital funds day-to-day operations.", "Provide current assets and current liabilities."))
    elif wc < 0:
        out.append(_f("Working Capital", "Negative", WARNING, f"Current liabilities exceed current assets in {last}.",
                      f"{last}: {money(wc)}", "Negative working capital can strain the ability to pay near-term obligations.",
                      "Payables ageing, near-term debt maturities, customer prepayments."))
    elif len(wcs) >= 2 and wcs.iloc[-1] < wcs.iloc[0]:
        out.append(_f("Working Capital", "Review", REVIEW, "Working capital is positive but has declined over the period.",
                      f"{wcs.index[0]}: {money(wcs.iloc[0])} -> {last}: {money(wc)}", "A shrinking buffer may tighten liquidity.",
                      "Receivable collection, inventory levels and payables trends."))
    else:
        out.append(_f("Working Capital", "Positive", OK, "Working capital is positive and not declining.", f"{last}: {money(wc)}",
                      "", "Normalised working-capital target (peg) for a transaction."))
    if pd.isna(cr):
        out.append(_f("Liquidity", "Review", NODATA, "Current ratio not available.", "n/a", "", "Provide current assets and liabilities."))
    elif cr < T["current_ratio_warning"]:
        out.append(_f("Liquidity", "Weak", WARNING, f"Current ratio below {T['current_ratio_warning']:.1f}x.", f"{last}: {ratio(cr)}",
                      "The company may not cover short-term obligations from current assets.", "13-week cash forecast, credit line availability."))
    elif cr < T["current_ratio_review"]:
        out.append(_f("Liquidity", "Review", REVIEW, f"Current ratio between {T['current_ratio_warning']:.1f}x and {T['current_ratio_review']:.1f}x.",
                      f"{last}: {ratio(cr)}", "A thin liquidity cushion.", "Seasonality of cash and short-term funding."))
    else:
        out.append(_f("Liquidity", "Adequate", OK, f"Current ratio of {ratio(cr)}.", f"{last}: {ratio(cr)} (quick ratio {ratio(mr.get('quick_ratio', last))})"))

    # 8 Free cash flow
    f = _series(mr, "free_cash_flow", periods)
    if f.empty:
        out.append(_f("Free Cash Flow", "Review", NODATA, "Free cash flow not available.", "n/a",
                      "Cash generation funds debt service and distributions.", "Provide operating cash flow and capex."))
    else:
        neg = [p for p in f.index if f[p] < 0]
        metric = f"{f.index[-1]}: {money(f.iloc[-1])}" + (f"; {f.index[0]}: {money(f.iloc[0])}" if len(f) > 1 else "")
        if f.iloc[-1] < 0:
            out.append(_f("Free Cash Flow", "Negative", WARNING, f"Free cash flow is negative in the latest period ({', '.join(neg)} negative).",
                          metric, "Negative FCF means operations and capex are consuming cash.", "Capex plans (maintenance vs growth), working-capital build, funding sources."))
        elif neg or (len(f) > 1 and f.iloc[-1] < f.iloc[0]):
            out.append(_f("Free Cash Flow", "Review", REVIEW, "Free cash flow is positive now but has been negative or has declined.",
                          metric, "Inconsistent cash generation affects debt capacity.", "Capex timing and working capital swings."))
        else:
            out.append(_f("Free Cash Flow", "Positive", OK, "Free cash flow is positive in every period shown.", metric))

    # 9 Cash flow vs net income
    c = _series(mr, "cfo_to_net_income", periods)
    if c.empty:
        out.append(_f("Cash Flow vs Net Income", "Review", NODATA, "Operating cash flow / net income not available "
                      f"({mr.reason('cfo_to_net_income', last) or 'missing data'}).", "n/a",
                      "Tests whether earnings convert to cash.", "Provide operating cash flow and net income."))
    else:
        latest = c.iloc[-1]
        metric = f"{c.index[-1]}: {ratio(latest)}; average {ratio(c.mean())}"
        if latest < T["cfo_to_ni_warning"]:
            out.append(_f("Cash Flow vs Net Income", "Weak conversion", WARNING, "Operating cash flow is far below net income.", metric,
                          "Earnings not backed by cash can indicate aggressive revenue recognition or working-capital build.",
                          "Receivables ageing, revenue recognition policy, accruals."))
        elif latest < T["cfo_to_ni_review"]:
            out.append(_f("Cash Flow vs Net Income", "Review", REVIEW, "Operating cash flow is below net income.", metric,
                          "Partial cash conversion.", "Working capital movements in the period."))
        elif latest > 3:
            out.append(_f("Cash Flow vs Net Income", "Review", REVIEW, "Operating cash flow is much larger than net income.", metric,
                          "Usually reflects high non-cash charges (D&A) or thin net income; can also reflect working-capital release that may not repeat.",
                          "Composition of operating cash flow; sustainability of working-capital inflows."))
        else:
            out.append(_f("Cash Flow vs Net Income", "Adequate", OK, "Earnings are converting into operating cash flow.", metric))
    return out


def findings_frame(findings: list[dict], columns=None) -> pd.DataFrame:
    cols = columns or ["Financial Indicator", "Result", "Classification", "Explanation"]
    return pd.DataFrame(findings)[cols]


def counts(findings: list[dict]) -> dict:
    out = {WARNING: 0, REVIEW: 0, OK: 0, NODATA: 0}
    for f in findings:
        out[f["Classification"]] += 1
    return out

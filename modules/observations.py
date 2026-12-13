"""Automated Key Financial Observations.

Every sentence is generated from computed metrics and only when the data
supports it. If inputs are missing, the observation is skipped (or the gap is
stated) rather than guessed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from modules.financial_calculations import MetricResult, cagr, prior_period
from modules.data_processing import CompanyDataset
from modules.formatting import money_words, pct

STABLE_MARGIN_RANGE = 1.5   # pts: max-min range treated as "relatively stable"


def _valid(series: pd.Series) -> pd.Series:
    return series.dropna()


def _direction_counts(ds, mr, metric_growth, periods):
    vals = [mr.get(metric_growth, p) for p in periods]
    vals = [v for v in vals if pd.notna(v)]
    up = sum(v > 0 for v in vals)
    down = sum(v < 0 for v in vals)
    return up, down, len(vals)


def generate(ds: CompanyDataset, mr: MetricResult, periods: list[str]) -> dict:
    """Returns {'observations': [str], 'summary': str, 'investigate': [str]}"""
    obs, investigate = [], []
    if len(periods) < 2:
        return {"observations": ["At least two comparable reporting periods are needed to identify trends."],
                "summary": "", "investigate": []}
    first, last = periods[0], periods[-1]
    span = f"{first}-{last}"
    rev = mr.row("revenue")[periods]
    years = ds.periods[last].fiscal_year - ds.periods[first].fiscal_year if ds.periods[last].kind == "annual" else None

    # Revenue trend
    up, down, n = _direction_counts(ds, mr, "revenue_growth", periods)
    rev_trend = None
    if n:
        c = cagr(rev[first], rev[last], years) if years else np.nan
        cagr_txt = f" (compound annual growth of {pct(c)})" if pd.notna(c) else ""
        if up == n:
            rev_trend = "up"
            obs.append(f"Revenue increased in every year of the reporting period ({span}), from "
                       f"{money_words(rev[first])} to {money_words(rev[last])}{cagr_txt}.")
        elif down == n:
            rev_trend = "down"
            obs.append(f"Revenue decreased in every year of the reporting period ({span}), from "
                       f"{money_words(rev[first])} to {money_words(rev[last])}.")
            investigate.append("Drivers of the consistent revenue decline (volume, pricing, customer losses).")
        else:
            rev_trend = "mixed"
            dn = [p for p in periods if pd.notna(mr.get("revenue_growth", p)) and mr.get("revenue_growth", p) < 0]
            obs.append(f"Revenue growth was uneven: revenue rose in {up} of {n} comparable years and declined in "
                       f"{', '.join(dn) if dn else 'none'}.")
            investigate.append(f"Reasons for the revenue decline in {', '.join(dn)}." if dn else
                               "Revenue volatility across the period.")
    else:
        obs.append("Revenue growth could not be measured (revenue missing or no comparable prior periods).")

    # Gross profit alongside revenue
    gp_up, gp_down, gn = _direction_counts(ds, mr, "gross_profit_growth", periods)
    if gn and n:
        same = all(np.sign(mr.get("gross_profit_growth", p)) == np.sign(mr.get("revenue_growth", p))
                   for p in periods if pd.notna(mr.get("gross_profit_growth", p)) and pd.notna(mr.get("revenue_growth", p)))
        if rev_trend == "up" and gp_up == gn:
            obs.append("Gross profit also increased alongside revenue in every year.")
        elif same:
            obs.append("Gross profit moved in the same direction as revenue in each year.")
        else:
            div = [p for p in periods if pd.notna(mr.get("gross_profit_growth", p)) and pd.notna(mr.get("revenue_growth", p))
                   and np.sign(mr.get("gross_profit_growth", p)) != np.sign(mr.get("revenue_growth", p))]
            obs.append(f"Gross profit did not follow revenue in {', '.join(div)}, indicating a change in gross margin.")
            investigate.append(f"Cost of goods sold and pricing in {', '.join(div)}.")

    # Margins
    def margin_obs(metric, name):
        s = _valid(mr.row(metric)[periods])
        if len(s) < 2:
            return None
        rng = s.max() - s.min()
        chg = s.iloc[-1] - s.iloc[0]
        if rng < 0.05:
            return "stable", f"{name} was unchanged at {pct(s.iloc[-1])} throughout the period."
        if rng <= STABLE_MARGIN_RANGE:
            return "stable", f"{name} remained relatively stable, between {pct(s.min())} and {pct(s.max())}."
        if chg > 0:
            return "up", f"{name} expanded from {pct(s.iloc[0])} to {pct(s.iloc[-1])} ({chg:+.1f} pts)."
        return "down", f"{name} contracted from {pct(s.iloc[0])} to {pct(s.iloc[-1])} ({chg:+.1f} pts)."

    gm = margin_obs("gross_margin", "Gross profit margin")
    em = margin_obs("ebitda_margin", "EBITDA margin")
    nm = margin_obs("net_margin", "Net profit margin")
    for r in (gm, em, nm):
        if r:
            obs.append(r[1])
    if gm and gm[0] == "down":
        investigate.append("Causes of gross margin compression (input costs, pricing, product mix).")
    if em and em[0] == "down":
        investigate.append("Whether the EBITDA margin decline is structural or temporary.")

    # EBITDA level
    eb = _valid(mr.row("ebitda")[periods])
    if len(eb) >= 2:
        eu, ed, en = _direction_counts(ds, mr, "ebitda_growth", periods)
        verb = "improved" if eb.iloc[-1] > eb.iloc[0] else ("declined" if eb.iloc[-1] < eb.iloc[0] else "was unchanged")
        every = " and rose every year" if en and eu == en else (" and fell every year" if en and ed == en else "")
        obs.append(f"EBITDA {verb} from {money_words(eb.iloc[0])} in {eb.index[0]} to {money_words(eb.iloc[-1])} "
                   f"in {eb.index[-1]}{every}.")
    elif eb.empty:
        obs.append("EBITDA could not be calculated (operating income or D&A missing).")

    # Opex vs revenue
    ox = _valid(mr.row("operating_expenses")[periods])
    if len(ox) >= 2 and pd.notna(rev[ox.index[0]]) and pd.notna(rev[ox.index[-1]]) and ox.iloc[0] > 0 and rev[ox.index[0]] > 0:
        og = (ox.iloc[-1] / ox.iloc[0] - 1) * 100
        rg = (rev[ox.index[-1]] / rev[ox.index[0]] - 1) * 100
        if abs(og - rg) <= 2:
            obs.append(f"Operating expenses (excl. D&A) grew broadly in line with revenue over the period "
                       f"({pct(og)} vs {pct(rg)} cumulative).")
        elif og > rg:
            obs.append(f"Operating expenses grew faster than revenue over the period ({pct(og)} vs {pct(rg)} cumulative).")
            investigate.append("Which operating expense lines are growing faster than revenue, and whether they are recurring.")
        else:
            obs.append(f"Operating expenses grew more slowly than revenue ({pct(og)} vs {pct(rg)} cumulative), "
                       f"indicating operating leverage.")

    # Cash flow
    fcf = _valid(mr.row("free_cash_flow")[periods])
    if len(fcf) >= 2:
        neg = [p for p in fcf.index if fcf[p] < 0]
        if fcf.iloc[-1] > fcf.iloc[0]:
            obs.append(f"Free cash flow improved from {money_words(fcf.iloc[0])} to {money_words(fcf.iloc[-1])}.")
        elif fcf.iloc[-1] < fcf.iloc[0]:
            obs.append(f"Free cash flow weakened from {money_words(fcf.iloc[0])} to {money_words(fcf.iloc[-1])}.")
            investigate.append("Drivers of declining free cash flow (capex intensity, working capital, earnings).")
        if neg:
            obs.append(f"Free cash flow was negative in {', '.join(neg)}.")
    elif fcf.empty:
        obs.append("Free cash flow could not be assessed (operating cash flow or capex missing).")
    conv = _valid(mr.row("cfo_to_net_income")[periods])
    if len(conv):
        avg = conv.mean()
        if avg >= 1:
            obs.append(f"Operating cash flow exceeded net income on average ({avg:.2f}x), indicating earnings are "
                       f"backed by cash.")
        else:
            obs.append(f"Operating cash flow averaged {avg:.2f}x net income, below 1.0x.")
            investigate.append("Why reported earnings are not fully converting into operating cash flow.")

    # Growth vs profitability relationship
    if rev_trend == "up" and em:
        if em[0] == "stable":
            rel = "the company maintained its margins while expanding"
        elif em[0] == "up":
            rel = "growth has been accompanied by improving profitability"
        else:
            rel = "growth has come with lower profitability"
            investigate.append("Whether revenue growth is being bought through pricing, discounts or higher costs.")
        obs.append(f"The relationship between revenue growth and profitability suggests that {rel}.")

    # Summary paragraph (only from supported facts)
    parts = []
    if rev_trend == "up":
        parts.append("Revenue increased consistently throughout the reporting period.")
    elif rev_trend == "down":
        parts.append("Revenue declined throughout the reporting period.")
    elif rev_trend == "mixed":
        parts.append("Revenue performance was uneven across the reporting period.")
    if gn and rev_trend == "up" and gp_up == gn:
        parts.append("Gross profit also increased alongside revenue")
        if len(eb) >= 2:
            parts[-1] += f", while EBITDA {'improved' if eb.iloc[-1] > eb.iloc[0] else 'declined'} from " \
                         f"{money_words(eb.iloc[0])} to {money_words(eb.iloc[-1])}."
        else:
            parts[-1] += "."
    elif len(eb) >= 2:
        parts.append(f"EBITDA moved from {money_words(eb.iloc[0])} to {money_words(eb.iloc[-1])}.")
    if em:
        if em[0] == "stable" and rev_trend == "up":
            parts.append("Profitability remained relatively stable, suggesting that the company maintained its margins "
                         "while expanding.")
        elif em[0] == "stable":
            parts.append("EBITDA margins were relatively stable.")
        elif em[0] == "up":
            parts.append("EBITDA margins expanded over the period.")
        else:
            parts.append("EBITDA margins contracted over the period, which warrants further review.")
    if not investigate and rev_trend == "up":
        investigate.append("Whether operating expenses can continue to scale in line with revenue as the company grows.")
    investigate.append("Quality of earnings: confirm reported figures against source documents (bank statements, tax returns, audited accounts).")
    return {"observations": obs, "summary": " ".join(parts), "investigate": investigate}

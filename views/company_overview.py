"""01 Company Overview - landing dashboard."""
import calendar

import streamlit as st

from modules import ui, visualizations as viz
from modules.financial_calculations import METRIC_UNITS, prior_period
from modules.formatting import money as _money, pct
from modules.validation import validate

TABLE_METRICS = ["revenue", "revenue_growth", "gross_profit", "gross_margin", "ebitda", "ebitda_growth",
                 "ebitda_margin", "operating_income", "operating_margin", "net_income", "net_margin", "free_cash_flow"]


def render(ds, periods, mr):
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    with c2:
        focus = st.selectbox("Reporting period for KPIs", periods[::-1], key=f"ov_focus_{ds.name}")
    with c1:
        ui.page_header(ds.name, f"{ds.industry or 'Industry not specified'} · {ds.currency} · fiscal year ends "
                       f"{calendar.month_name[ds.fye_month]}", ds, hero=True,
                       chips=[f"{periods[0]} – {periods[-1]}", f"{len(periods)} {ds.period_type} periods",
                              f"KPIs: {focus}"])
    g = mr.get
    row = lambda m: [mr.get(m, p) for p in periods]

    def money(v):   # shorter figures for very large companies ($478.83B instead of $478,834,000,000)
        return _money(v, short=True) if v is not None and v == v and abs(v) >= 1e8 else _money(v)
    fcf = g("free_cash_flow", focus)
    pp = prior_period(ds, focus)
    ui.kpi_grid([
        {"label": "Annual revenue" if ds.period_type == "annual" else "Revenue", "value": money(g("revenue", focus)),
         "delta": g("revenue_growth", focus), "sub": f"vs {pp}" if pp else "no prior period", "spark": row("revenue")},
        {"label": "Revenue growth", "value": pct(g("revenue_growth", focus), signed=True),
         "sub": f"vs {pp}" if pp else mr.reason("revenue_growth", focus), "spark": row("revenue_growth")},
        {"label": "EBITDA", "value": money(g("ebitda", focus)), "delta": g("ebitda_growth", focus),
         "sub": "Operating income + D&A", "spark": row("ebitda")},
        {"label": "EBITDA margin", "value": pct(g("ebitda_margin", focus)), "sub": "EBITDA / Revenue",
         "spark": row("ebitda_margin")},
        {"label": "Gross profit", "value": money(g("gross_profit", focus)), "delta": g("gross_profit_growth", focus),
         "sub": "Revenue − COGS", "spark": row("gross_profit")},
        {"label": "Gross profit margin", "value": pct(g("gross_margin", focus)), "sub": "Gross profit / Revenue",
         "spark": row("gross_margin")},
        {"label": "Net income", "value": money(g("net_income", focus)), "delta": g("net_income_growth", focus),
         "sub": f"Net margin {pct(g('net_margin', focus))}", "spark": row("net_income")},
        {"label": "Free cash flow", "value": money(fcf), "delta": g("fcf_growth", focus),
         "sub": "Operating cash flow − Capex", "spark": row("free_cash_flow")},
    ])
    if ds.notes:
        st.caption(ds.notes)

    a, b = ui.chart_columns(2)
    with a:
        ui.chart(viz.growth_bars(mr, "revenue_growth", periods, "Historical revenue growth"))
    with b:
        ui.chart(viz.growth_bars(mr, "ebitda_growth", periods, "Historical EBITDA growth"))
    a, b = ui.chart_columns(2)
    with a:
        ui.chart(viz.bars(mr, ["revenue", "ebitda"], periods, "Revenue and EBITDA"))
    with b:
        ui.chart(viz.bars(mr, ["gross_profit"], periods, "Gross profit trend"))
    ui.chart(viz.lines(mr, ["gross_margin", "ebitda_margin", "operating_margin", "net_margin"], periods,
                              "Profitability trends (margins)"))

    st.markdown("### Financial summary")
    ui.show_table(mr.table(TABLE_METRICS, periods), [METRIC_UNITS[m] for m in TABLE_METRICS])

    issues = validate(ds)
    errs = [i for i in issues if i.severity == "Error"]
    warns = [i for i in issues if i.severity == "Warning"]
    label = (f"Data validation: {len(errs)} error(s), {len(warns)} warning(s)" if errs or warns
             else "Data validation: all checks passed")
    with st.expander(label, expanded=bool(errs)):
        from modules.validation import issues_frame
        df = issues_frame(issues)
        if df.empty:
            st.success("Gross profit, operating income, balance sheet, cash flow and cross-statement checks passed.")
        else:
            st.dataframe(df, width="stretch", hide_index=True)

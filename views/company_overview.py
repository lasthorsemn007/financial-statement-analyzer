"""01 Company Overview - landing dashboard."""
import calendar

import pandas as pd
import streamlit as st

from modules import ui, visualizations as viz
from modules.financial_calculations import METRIC_UNITS, prior_period
from modules.formatting import money, pct
from modules.validation import validate

TABLE_METRICS = ["revenue", "revenue_growth", "gross_profit", "gross_margin", "ebitda", "ebitda_growth",
                 "ebitda_margin", "operating_income", "operating_margin", "net_income", "net_margin", "free_cash_flow"]


def render(ds, periods, mr):
    ui.page_header("Company Overview", f"{ds.industry or 'Industry not specified'} · {ds.currency} · "
                   f"fiscal year ends {calendar.month_name[ds.fye_month]}", ds)
    c1, c2 = st.columns([3, 1])
    with c2:
        focus = st.selectbox("Reporting period for KPIs", periods[::-1], key=f"ov_focus_{ds.name}")
    with c1:
        st.markdown(f"### {ds.name}")
        st.caption(f"Analysis window: {periods[0]} – {periods[-1]} ({len(periods)} {ds.period_type} periods)")
    if ds.notes:
        st.caption(ds.notes)

    g = mr.get
    row1 = st.columns(4)
    with row1[0]:
        ui.kpi("Annual revenue" if ds.period_type == "annual" else "Revenue", money(g("revenue", focus)),
               *ui.growth_sub(g("revenue_growth", focus)))
    with row1[1]:
        gr = g("revenue_growth", focus)
        ui.kpi("Revenue growth", pct(gr, signed=True),
               f"vs {prior_period(ds, focus)}" if prior_period(ds, focus) else mr.reason("revenue_growth", focus))
    with row1[2]:
        ui.kpi("EBITDA", money(g("ebitda", focus)), *ui.growth_sub(g("ebitda_growth", focus)))
    with row1[3]:
        ui.kpi("EBITDA margin", pct(g("ebitda_margin", focus)), "EBITDA / Revenue")
    st.write("")
    row2 = st.columns(4)
    with row2[0]:
        ui.kpi("Gross profit", money(g("gross_profit", focus)), *ui.growth_sub(g("gross_profit_growth", focus)))
    with row2[1]:
        ui.kpi("Gross profit margin", pct(g("gross_margin", focus)), "Gross profit / Revenue")
    with row2[2]:
        ui.kpi("Net income", money(g("net_income", focus)), f"Net margin {pct(g('net_margin', focus))}")
    with row2[3]:
        f = g("free_cash_flow", focus)
        ui.kpi("Free cash flow", money(f), "Operating cash flow − Capex", "neg" if pd.notna(f) and f < 0 else "")

    st.write("")
    a, b = st.columns(2)
    with a:
        st.plotly_chart(viz.growth_bars(mr, "revenue_growth", periods, "Historical revenue growth"), width="stretch")
    with b:
        st.plotly_chart(viz.growth_bars(mr, "ebitda_growth", periods, "Historical EBITDA growth"), width="stretch")
    a, b = st.columns(2)
    with a:
        st.plotly_chart(viz.bars(mr, ["revenue", "ebitda"], periods, "Revenue and EBITDA"), width="stretch")
    with b:
        st.plotly_chart(viz.bars(mr, ["gross_profit"], periods, "Gross profit trend"), width="stretch")
    st.plotly_chart(viz.lines(mr, ["gross_margin", "ebitda_margin", "operating_margin", "net_margin"], periods,
                              "Profitability trends (margins)"), width="stretch")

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

"""03 Financial Performance - interactive charts and Key Financial Observations."""
import streamlit as st

from modules import observations, ui, visualizations as viz
from modules.financial_calculations import METRIC_LABELS, METRIC_UNITS

PRESETS = {
    "Revenue growth": ("growth", "revenue_growth"),
    "EBITDA growth": ("growth", "ebitda_growth"),
    "Gross profit growth": ("growth", "gross_profit_growth"),
    "Gross profit margin": ("line", ["gross_margin"]),
    "EBITDA margin": ("line", ["ebitda_margin"]),
    "Operating expense trend": ("bar", ["operating_expenses"]),
    "Opex as % of revenue": ("line", ["opex_pct_revenue"]),
    "Net income trend": ("bar", ["net_income"]),
    "Free cash flow trend": ("bar", ["free_cash_flow"]),
}
CUSTOM_CHOICES = [m for m in METRIC_LABELS]


def render(ds, periods, mr):
    ui.page_header("Financial Performance", "Trends over the selected reporting periods (change the range in the sidebar)", ds)
    sel = st.multiselect("Charts to display", list(PRESETS), default=list(PRESETS), key="perf_presets")
    cols = st.columns(2)
    for i, name in enumerate(sel):
        kind, m = PRESETS[name]
        with cols[i % 2]:
            if kind == "growth":
                fig = viz.growth_bars(mr, m, periods, name)
            elif kind == "line":
                fig = viz.lines(mr, m, periods, name, height=320)
            else:
                fig = viz.bars(mr, m, periods, name, height=320)
            st.plotly_chart(fig, width="stretch", key=f"perf_{name}")

    st.markdown("### Custom chart")
    c1, c2 = st.columns([3, 1])
    with c1:
        chosen = st.multiselect("Metrics (same unit only - one axis per chart)", CUSTOM_CHOICES,
                                default=["revenue", "operating_expenses"], format_func=lambda m: METRIC_LABELS[m],
                                key="perf_custom")
    with c2:
        style = st.radio("Style", ["Bars", "Lines"], horizontal=True, key="perf_style")
    if chosen:
        units = {METRIC_UNITS[m] for m in chosen}
        if len(units) > 1:
            st.warning("Selected metrics use different units ($, %, x). Choose metrics with the same unit so they "
                       "share one axis, or chart them separately.")
        else:
            f = viz.bars if style == "Bars" else viz.lines
            st.plotly_chart(f(mr, chosen, periods, ", ".join(METRIC_LABELS[m] for m in chosen)), width="stretch")
            ui.show_table(mr.table(chosen, periods), [METRIC_UNITS[m] for m in chosen])

    st.markdown("### Key Financial Observations")
    res = observations.generate(ds, mr, periods)
    if res["summary"]:
        st.info(res["summary"])
    ui.bullet_list(res["observations"])
    st.caption("Observations are generated only from the figures shown above; patterns that the data does not "
               "support are not stated.")

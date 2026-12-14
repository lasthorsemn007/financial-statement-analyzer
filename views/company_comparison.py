"""06 Company Comparison."""
import pandas as pd
import streamlit as st

from modules import ui, visualizations as viz
from modules.company_comparison import (COMPARE_METRICS, common_periods, comparability_notes, comparison_long,
                                        comparison_table, labelled)
from modules.financial_calculations import METRIC_LABELS, METRIC_UNITS

from modules import theme


def _sev_colors():
    p = theme.palette()
    return {"Error": p["bad_bg"], "Warning": p["warn_bg"], "Info": p["info_bg"]}


def render(db):
    ui.page_header("Company Comparison", "Side-by-side metrics on identical reporting periods")
    ss = st.session_state
    saved = db.list_companies()
    if not saved.empty:
        loaded_ids = {d.company_id for d in ss.companies.values() if d.company_id}
        avail = saved[~saved["id"].isin(loaded_ids)]
        if not avail.empty:
            with st.expander("Add saved companies from the database to the workspace"):
                pick = st.multiselect("Saved companies", avail["id"].tolist(),
                                      format_func=lambda i: avail.set_index("id").at[i, "Company"])
                if st.button("Load selected") and pick:
                    for cid in pick:
                        ui.add_company(db.load_company(int(cid)), make_active=False)
                    st.rerun()
    if len(ss.companies) < 2:
        st.info("Load at least two companies to compare (the sidebar sample button loads two fictional companies).")
        return
    keys = st.multiselect("Companies", list(ss.companies), default=list(ss.companies)[:3],
                          format_func=lambda k: ss.companies[k].name, key="cmp_companies")
    if len(keys) < 2:
        st.info("Select two or more companies.")
        return
    dss = [ss.companies[k] for k in keys]
    if len({d.period_type for d in dss}) > 1:
        st.error("Selected companies use different period types (annual vs quarterly) and cannot be compared on the "
                 "same periods.")
        return
    periods = common_periods(dss)
    if not periods:
        st.error("The selected companies share no reporting periods. Comparison is not possible without consistent periods.")
        return
    c1, c2 = st.columns([1, 3])
    with c1:
        period = st.selectbox("Reporting period", periods[::-1], key="cmp_period")
    with c2:
        metrics = st.multiselect("Metrics", COMPARE_METRICS, default=COMPARE_METRICS,
                                 format_func=lambda m: METRIC_LABELS[m], key="cmp_metrics")
    if not metrics:
        return
    table, missing = comparison_table(dss, period, metrics)
    lt, units = labelled(table)
    st.markdown(f"### Side-by-side – {period}")
    ui.show_table(lt, units)

    chart_metric = st.selectbox("Chart metric", metrics, format_func=lambda m: METRIC_LABELS[m], key="cmp_chart")
    a, b = ui.chart_columns(2)
    with a:
        long1 = comparison_long(dss, [period], chart_metric)
        ui.chart(viz.comparison_bars(long1, chart_metric, 360), key="cmp1")
    with b:
        longn = comparison_long(dss, periods, chart_metric)
        fig = viz.comparison_bars(longn, chart_metric, 360)
        fig.update_layout(title_text=f"{METRIC_LABELS[chart_metric]} across common periods")
        ui.chart(fig, key="cmpn")

    st.markdown("### Comparability notes")
    notes = comparability_notes(dss, periods) + missing
    if notes:
        nd = pd.DataFrame(notes)[["Severity", "Type", "Detail"]]
        st.dataframe(nd.style.apply(lambda r: [f"background-color: {_sev_colors()[r['Severity']]}"] * len(r), axis=1),
                     width="stretch", hide_index=True)
    else:
        st.success("Same period type, fiscal year end and currency; no missing metrics for the selected period.")
    st.caption("All companies use the application's standard definitions (e.g. EBITDA = operating income + D&A; "
               "operating expenses exclude D&A). Only reporting periods present for every selected company are compared.")

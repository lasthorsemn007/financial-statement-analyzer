"""05 Risk Assessment."""
import pandas as pd
import streamlit as st

import config as C
from modules import risk_assessment as ra, ui

from modules import theme


def _colors():
    p = theme.palette()
    return {ra.WARNING: p["bad_bg"], ra.REVIEW: p["warn_bg"], ra.OK: p["good_bg"], ra.NODATA: p["info_bg"]}


def render(ds, periods, mr):
    ui.page_header("Risk Assessment", f"Financial indicators for {periods[0]} – {periods[-1]}", ds)
    findings = ra.assess(ds, mr, periods)
    n = ra.counts(findings)
    ui.kpi_grid([{"label": k, "value": str(n[k]), "sub": "indicators"}
                 for k in (ra.WARNING, ra.REVIEW, ra.OK, ra.NODATA)])
    st.caption("No overall score is assigned and no conclusion is drawn about whether the company is a good or bad "
               "acquisition: financial statements alone cannot support that judgement. **Warning sign** = the metric "
               "itself shows a weakness. **Requires investigation** = worth examining, not necessarily negative.")

    df = ra.findings_frame(findings, ["Financial Indicator", "Result", "Classification", "Explanation", "Metric"])
    st.dataframe(df.style.apply(lambda r: [f"background-color: {_colors()[r['Classification']]}"] * len(r), axis=1),
                 width="stretch", hide_index=True)

    flagged = [f for f in findings if f["Classification"] in (ra.WARNING, ra.REVIEW)]
    if flagged:
        st.markdown("### Details for flagged indicators")
        for f in sorted(flagged, key=lambda x: x["Classification"] != ra.WARNING):
            with st.expander(f"{f['Classification']}: {f['Financial Indicator']} – {f['Result']}",
                             expanded=f["Classification"] == ra.WARNING):
                st.markdown(f"**1. Metric behind the finding:** {f['Metric']}")
                st.markdown(f"**2. Why it may matter:** {f['Why it may matter'] or '—'}")
                st.markdown(f"**3. What an analyst should investigate:** {f['What to investigate'] or '—'}")
    else:
        st.success("No warning signs or investigation items were triggered by the data provided.")

    with st.expander("Heuristic thresholds used"):
        t = pd.DataFrame([{"Threshold": k.replace("_", " "), "Value": v} for k, v in C.RISK_THRESHOLDS.items()])
        st.dataframe(t, width="stretch", hide_index=True)
        st.caption("These are screening heuristics, not industry benchmarks. Adjust them in config.py.")

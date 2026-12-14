"""07 Generate Reports - PDF, Excel and CSV exports."""
from datetime import date

import streamlit as st

from modules import report_generation as rg, ui
from modules.formatting import money


def render(ds, periods, mr, db):
    ui.page_header("Download reports", f"Financial analysis report for {periods[0]} – {periods[-1]}", ds)
    ss = st.session_state
    others = [k for k in ss.companies if ss.companies[k] is not ds]
    peers_keys = st.multiselect("Include peer comparison with (optional)", others,
                                format_func=lambda k: ss.companies[k].name, key="rep_peers")
    peers = [ss.companies[k] for k in peers_keys]
    content = rg.build_content(ds, periods, peers or None)

    st.markdown("### Report preview")
    with st.container(border=True):
        st.markdown("**1. Company overview**")
        ui.bullet_list(content["overview"])
        st.markdown("**2. Executive summary**")
        for p in content["exec_summary"]:
            st.write(p)
        st.markdown("**9. Key financial observations**")
        ui.bullet_list(content["obs"]["observations"])
        st.markdown("**10. Areas requiring further investigation**")
        ui.bullet_list(list(dict.fromkeys(content["obs"]["investigate"])))
        st.markdown("**11. Overall financial assessment**")
        for p in content["overall"]:
            st.write(p)
        st.caption("The PDF also contains sections 3-8: historical performance, the three statement analyses with "
                   "tables and charts, EBITDA adjustments with bridge, and the risk assessment table.")

    base = f"{rg.safe_filename(ds.name)}_{periods[0]}-{periods[-1]}_{date.today():%Y%m%d}"
    st.markdown("### Downloads")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Build PDF report", type="primary", width="stretch"):
            with st.spinner("Rendering PDF..."):
                ss["pdf_bytes"] = (base, rg.to_pdf(content))
            _record(db, ds, "PDF", base + ".pdf", periods)
        if ss.get("pdf_bytes") and ss["pdf_bytes"][0] == base:
            st.download_button("Download PDF", ss["pdf_bytes"][1], file_name=base + ".pdf", mime="application/pdf",
                               width="stretch")
    with c2:
        if st.button("Build Excel workbook", type="primary", width="stretch"):
            with st.spinner("Building workbook..."):
                ss["xlsx_bytes"] = (base, rg.to_excel(content, peers or None))
            _record(db, ds, "Excel", base + ".xlsx", periods)
        if ss.get("xlsx_bytes") and ss["xlsx_bytes"][0] == base:
            st.download_button("Download Excel", ss["xlsx_bytes"][1], file_name=base + ".xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
    st.markdown("**CSV exports**")
    d1, d2, d3 = st.columns(3)
    with d1:
        st.download_button("Calculated metrics (CSV)", rg.metrics_csv(mr, periods), file_name=base + "_metrics.csv",
                           mime="text/csv", width="stretch")
    with d2:
        st.download_button("Standardized statements (CSV)", rg.standardized_csv(ds, periods),
                           file_name=base + "_standardized.csv", mime="text/csv", width="stretch")
    with d3:
        st.download_button("Historical summary (CSV)", rg.summary_csv(mr, periods), file_name=base + "_summary.csv",
                           mime="text/csv", width="stretch")
    if ds.company_id is None:
        st.caption("Tip: save this company in Saved companies (or tick 'Save it' when uploading) to keep a history of generated reports.")
    else:
        hist = db.list_reports(ds.company_id)
        if not hist.empty:
            with st.expander(f"Report history ({len(hist)})"):
                st.dataframe(hist, width="stretch", hide_index=True)


def _record(db, ds, kind, name, periods):
    if ds.company_id is not None:
        db.record_report(ds.company_id, kind, name, periods)

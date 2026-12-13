"""Financial Statement Analyzer - Streamlit entry point.

Run:  streamlit run app.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st

import config as C
from modules import ui
from modules.database import Database
from modules.financial_calculations import compute_metrics
from modules.sample_data import load_sample

st.set_page_config(page_title=C.APP_NAME, page_icon=":bar_chart:", layout="wide", initial_sidebar_state="expanded")


@st.cache_resource
def get_db() -> Database:
    return Database()


def _nav():
    """Sidebar navigation grouped into Data / Analysis / Reporting."""
    ss = st.session_state
    ss.setdefault("page", "overview")
    for group, items in C.NAV_GROUPS:
        st.markdown(f'<div class="nav-group">{group}</div>', unsafe_allow_html=True)
        for key, label in items:
            active = ss.page == key
            if st.button(label, key=f"nav_{key}", type="primary" if active else "tertiary", width="stretch"):
                ss.page = key
                st.rerun()
            if key == "statements" and active:
                ss.setdefault("statement", C.STATEMENT_SUBNAV[0])
                for sub in C.STATEMENT_SUBNAV:
                    if st.button(f"↳ {sub}", key=f"nav_sub_{sub}",
                                 type="secondary" if ss.statement == sub else "tertiary", width="stretch"):
                        ss.statement = sub
                        st.rerun()
    return ss.page


def main():
    ui.inject_css()
    ui.init_state()
    db = get_db()
    ss = st.session_state

    with st.sidebar:
        st.markdown(f'<div class="app-brand">{C.APP_NAME.upper()}</div>', unsafe_allow_html=True)
        if st.button("Load fictional sample companies", width="stretch",
                     help="Loads two fictional companies (5 years each) to explore every feature."):
            ui.add_company(load_sample("A"), make_active=True)
            ui.add_company(load_sample("B"), make_active=False)
            ui.flash("Loaded two fictional sample companies. All figures are illustrative.")
            st.rerun()

        ds = None
        if ss.companies:
            keys = list(ss.companies)
            names = [ss.companies[k].name for k in keys]
            idx = keys.index(ss.active) if ss.active in keys else 0
            chosen = st.selectbox("Company", names, index=idx)
            ss.active = keys[names.index(chosen)]
            ds = ss.companies[ss.active]
            plist = ds.ordered_periods()
            if len(plist) >= 2:
                rng = st.select_slider("Reporting periods", options=plist, value=(plist[0], plist[-1]),
                                       key=f"range_{ss.active}_{'_'.join(plist)}")
                periods = plist[plist.index(rng[0]): plist.index(rng[1]) + 1]
            else:
                periods = plist
                st.caption(f"Reporting period: {', '.join(plist) or 'none'}")
        else:
            periods = []
            st.caption("No company loaded.")
        page = _nav()
        st.markdown("---")
        st.caption("Values are tagged Reported, PDF, OCR, User-entered, Calculated or Fictional sample. "
                   "Missing data is never treated as zero.")

    ui.show_flash()
    mr = compute_metrics(ds, periods) if ds is not None and periods else None

    from views import (company_comparison, company_database, company_overview, ebitda_adjustments,
                       financial_performance, financial_statements, generate_reports, risk_assessment, upload_data)
    if page == "upload":
        upload_data.render(db)
        return
    if page == "database":
        company_database.render(db)
        return
    if page == "comparison":
        company_comparison.render(db)
        return
    if ds is None:
        ui.page_header(C.PAGES[page][4:])
        ui.no_company_notice()
        return
    if not periods:
        ui.page_header(C.PAGES[page][4:], ds=ds)
        st.warning("This company has no reporting periods.")
        return
    if page == "overview":
        company_overview.render(ds, periods, mr)
    elif page == "statements":
        {"Income Statement": financial_statements.render_income,
         "Balance Sheet": financial_statements.render_balance,
         "Cash Flow Statement": financial_statements.render_cash_flow}[ss.get("statement", "Income Statement")](ds, periods, mr)
    elif page == "performance":
        financial_performance.render(ds, periods, mr)
    elif page == "ebitda":
        ebitda_adjustments.render(ds, periods, mr, db)
    elif page == "risk":
        risk_assessment.render(ds, periods, mr)
    elif page == "reports":
        generate_reports.render(ds, periods, mr, db)


main()

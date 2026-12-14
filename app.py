"""Financial Diligence Tool - Streamlit entry point.

Run:  streamlit run app.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st

import config as C
from modules import theme, ui
from modules.database import Database
from modules.financial_calculations import compute_metrics
from modules.sample_data import load_sample

st.set_page_config(page_title=C.APP_NAME, page_icon=":bar_chart:", layout="wide",
                   initial_sidebar_state="collapsed" if theme.is_mobile() else "expanded")

THEME_CHOICES = ["Light", "Dark", "System"]
LAYOUT_CHOICES = ["Auto", "Desktop", "Phone"]


@st.cache_resource
def get_db() -> Database:
    return Database()


def _load_samples():
    ui.add_company(load_sample("A"), make_active=True)
    ui.add_company(load_sample("B"), make_active=False)
    ui.flash("Loaded two fictional sample companies. All figures are illustrative.")


def _appearance(prefix: str):
    """Light / Dark / System theme switch and Auto / Desktop / Phone layout."""
    ss = st.session_state
    current = ss.get("theme_pref") or ("Dark" if theme.mode() == "dark" else "Light")
    choice = st.segmented_control("Theme", THEME_CHOICES, default=current, key=f"{prefix}_theme",
                                  help="Switches the whole app between light and dark. Your open companies are kept.")
    if choice and choice != current:
        ss["theme_pref"] = choice
        ss["_switch_theme"] = choice
    lay = st.segmented_control("Layout", LAYOUT_CHOICES, default=ss.get("layout_choice", "Auto"),
                               key=f"{prefix}_layout",
                               help="Auto uses the phone layout on phones and the desktop layout elsewhere.")
    if lay and lay != ss.get("layout_choice", "Auto"):
        ss["layout_choice"] = lay
        st.rerun()


def _company_selector(label="Company"):
    ss = st.session_state
    if not ss.companies:
        return None, []
    keys = list(ss.companies)
    names = [ss.companies[k].name for k in keys]
    idx = keys.index(ss.active) if ss.active in keys else 0
    chosen = st.selectbox(label, names, index=idx)
    ss.active = keys[names.index(chosen)]
    ds = ss.companies[ss.active]
    plist = ds.ordered_periods()
    if len(plist) >= 2:
        rng = st.select_slider("Reporting periods", options=plist, value=(plist[0], plist[-1]),
                               key=f"range_{ss.active}_{'_'.join(plist)}")
        return ds, plist[plist.index(rng[0]): plist.index(rng[1]) + 1]
    return ds, plist


def _sidebar_nav():
    ss = st.session_state
    for group, items in C.NAV_GROUPS:
        st.markdown(f'<div class="nav-group">{group}</div>', unsafe_allow_html=True)
        for key, label in items:
            active = ss.page == key
            if st.button(label, key=f"nav_{key}", type="primary" if active else "tertiary", width="stretch",
                         icon=C.NAV_ICONS.get(key)):
                ss.page = key
                st.rerun()
            if key == "statements" and active:
                for sub in C.STATEMENT_SUBNAV:
                    if st.button(f"   {sub}", key=f"nav_sub_{sub}", icon=":material/subdirectory_arrow_right:",
                                 type="secondary" if ss.statement == sub else "tertiary", width="stretch"):
                        ss.statement = sub
                        st.rerun()


def _mobile_top():
    """Phone layout: compact brand bar, page picker, company/period pickers and settings in place
    of the sidebar."""
    ss = st.session_state
    labels = [label for _, items in C.NAV_GROUPS for _, label in items]
    keys = [k for _, items in C.NAV_GROUPS for k, _ in items]
    st.markdown(f'<div class="fsa-mobile-bar"><span class="brand">{C.APP_NAME.upper()}</span></div>',
                unsafe_allow_html=True)
    with st.container(key="mtop"):
        c1, c2 = st.columns([6, 1], vertical_alignment="center")
        with c1:
            pick = st.selectbox("Go to", labels, index=keys.index(ss.page), key=f"m_nav_{ss.page}",
                                label_visibility="collapsed")
            if keys[labels.index(pick)] != ss.page:
                ss.page = keys[labels.index(pick)]
                st.rerun()
        with c2:
            with st.popover("", icon=":material/settings:", width="stretch"):
                _appearance("m")
    if not ss.companies and ss.page not in ("upload", "database", "home"):
        st.button("Load fictional sample companies", on_click=_load_samples, key="m_samples", type="primary",
                  width="stretch")
    ds, periods = None, []
    if ss.companies:
        with st.expander(f"Company: {ui.active_dataset().name if ui.active_dataset() else ''}", expanded=False):
            ds, periods = _company_selector()
        if ds is None:
            ds = ui.active_dataset()
            periods = ds.ordered_periods() if ds else []
    if ss.page == "statements":
        sub = st.segmented_control("Statement", C.STATEMENT_SUBNAV, default=ss.statement, key="m_stmt",
                                   label_visibility="collapsed")
        if sub and sub != ss.statement:
            ss.statement = sub
            st.rerun()
    return ds, periods


def main():
    theme.restore_workspace()
    ui.init_state()
    ss = st.session_state
    ss.setdefault("page", "home")
    ss.setdefault("statement", C.STATEMENT_SUBNAV[0])
    ui.inject_css()
    db = get_db()
    mobile = theme.is_mobile()

    with st.sidebar:
        st.markdown(f'<div class="app-brand">{C.APP_NAME.upper()}</div>'
                    '<div class="app-tag">Upload. Check. Understand.</div>', unsafe_allow_html=True)
        ds, periods = None, []
        if not mobile and ss.companies:
            with st.container(border=True, key="sb_company"):
                ds, periods = _company_selector()
        _sidebar_nav()
        st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)
        with st.expander("Appearance", expanded=False, icon=":material/palette:"):
            _appearance("s")
        st.button("Load sample companies", width="stretch", on_click=_load_samples, key="load_samples",
                  icon=":material/science:", type="tertiary",
                  help="Loads two fictional companies (5 years each) to explore every feature.")

    if mobile:
        ds, periods = _mobile_top()

    if ss.pop("_switch_theme", None):
        theme.save_workspace()
        theme.switch_theme(ss["theme_pref"])
        st.stop()

    ui.show_flash()
    page = ss.page
    mr = compute_metrics(ds, periods) if ds is not None and periods else None

    from views import (company_comparison, company_database, company_overview, ebitda_adjustments,
                       financial_performance, financial_statements, generate_reports, home, risk_assessment,
                       upload_data)
    try:
        if page == "home":
            home.render(db)
        elif page == "upload":
            upload_data.render(db)
        elif page == "database":
            company_database.render(db)
        elif page == "comparison":
            company_comparison.render(db)
        elif ds is None:
            ui.page_header(C.PAGES[page])
            ui.no_company_notice()
        elif not periods:
            ui.page_header(C.PAGES[page], ds=ds)
            st.warning("This company has no reporting periods.")
        elif page == "overview":
            company_overview.render(ds, periods, mr)
        elif page == "statements":
            {"Income Statement": financial_statements.render_income,
             "Balance Sheet": financial_statements.render_balance,
             "Cash Flow Statement": financial_statements.render_cash_flow}[ss.statement](ds, periods, mr)
        elif page == "performance":
            financial_performance.render(ds, periods, mr)
        elif page == "ebitda":
            ebitda_adjustments.render(ds, periods, mr, db)
        elif page == "risk":
            risk_assessment.render(ds, periods, mr)
        elif page == "reports":
            generate_reports.render(ds, periods, mr, db)
    finally:
        theme.save_workspace()


main()

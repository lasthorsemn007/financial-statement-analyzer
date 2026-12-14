"""Home - the starting point.

Before any data: a simple, three-step upload (one box for PDF, Excel or CSV).
After data is in: "what would you like to do?" option tiles plus headline numbers.
"""
from __future__ import annotations

import calendar
import html

import pandas as pd
import streamlit as st

import config as C
from modules import theme, ui
from modules.database import NameConflict
from modules.financial_calculations import compute_metrics
from modules.formatting import money, pct
from modules.quick_import import preview_table, quick_import
from modules.sample_data import load_sample

TILES = [
    ("overview", ":material/dashboard:", "Overview", "The big picture: sales, profit and cash at a glance."),
    ("statements", ":material/table_chart:", "Financial statements",
     "The full income statement, balance sheet and cash flow, year by year."),
    ("performance", ":material/trending_up:", "Trends", "Charts showing how the business has changed over time."),
    ("ebitda", ":material/tune:", "Adjust earnings",
     "Take out one-off costs to see the company's 'normal' earnings (EBITDA)."),
    ("risk", ":material/flag:", "Red flags", "Check for warning signs like shrinking margins or too much debt."),
    ("comparison", ":material/compare_arrows:", "Compare companies", "Put two or more companies side by side."),
    ("reports", ":material/description:", "Download a report", "Get a PDF, Excel or CSV report you can share."),
]


def render(db):
    ss = st.session_state
    ds = ui.active_dataset()
    if ss.get("home_result") or ds is None:
        _start(db, first=ds is None)
        if ds is not None:
            st.divider()
            _hub(ds)
    else:
        _hub(ds)
        with st.expander("Add another company or more years of data", icon=":material/add_circle:"):
            _upload_card(db)


# ---------------------------------------------------------------------------
# Start: upload
# ---------------------------------------------------------------------------
def _start(db, first: bool):
    if first:
        ui.page_header("Understand a company's finances in minutes",
                       "Upload an annual report, Excel or CSV file. We'll pull out the numbers, check them, "
                       "and show you the results.", hero=True)
        if not theme.is_mobile():
            _steps()
    _upload_card(db)
    if first and theme.is_mobile():
        _steps()


def _steps():
    steps = [("1", "Upload a file", "An annual report (PDF), or a spreadsheet of the company's numbers."),
             ("2", "Check what we found", "We show you the years and key numbers we read, in plain view."),
             ("3", "Explore the results", "Dashboards, trends, red flags and a downloadable report.")]
    st.markdown('<div class="fsa-steps">' + "".join(
        f'<div class="fsa-step" style="animation-delay:{i * 70}ms"><div class="num">{n}</div>'
        f'<div><div class="t">{html.escape(t)}</div><div class="d">{html.escape(d)}</div></div></div>'
        for i, (n, t, d) in enumerate(steps)) + "</div>", unsafe_allow_html=True)


def _upload_card(db):
    ss = st.session_state
    res = ss.get("home_result")
    with st.container(border=True, key="home_upload"):
        if res is None:
            st.markdown("#### Upload your file")
            c1, c2 = st.columns([3, 2])
            name = c1.text_input("Company name", placeholder="e.g. Apple", key="home_name")
            fye = c2.selectbox("When does its financial year end?", list(range(1, 13)), index=11, key="home_fye",
                               format_func=lambda m: calendar.month_name[m],
                               help="Most companies end in December. Apple ends in September, Microsoft in June. "
                                    "It's written at the top of the annual report.")
            ss.setdefault("home_up_v", 0)
            up = st.file_uploader("Drop a file here, or click to choose one",
                                  type=["pdf", "xlsx", "xls", "csv"], key=f"home_up_{ss.home_up_v}",
                                  help="PDF annual reports and 10-K filings, Excel workbooks and CSV files all work.")
            b1, b2, b3 = st.columns([1.2, 1.2, 1.4])
            go = b1.button("Read my file", type="primary", icon=":material/auto_awesome:", width="stretch",
                           disabled=up is None, key="home_go")
            b2.button("Try with sample data", icon=":material/science:", width="stretch", key="home_sample",
                      on_click=_load_samples)
            if b3.button("Type the numbers in instead", icon=":material/edit:", width="stretch", key="home_manual"):
                ss.page = "upload"
                ui.flash("Open the 'Manual Entry' tab to type the numbers in.", "info")
                st.rerun()
            if go and up is not None:
                if not name.strip():
                    st.error("Please type the company's name first.")
                    return
                bar = st.progress(0.0, text="Reading your file...")
                r = quick_import(up.name, up.getvalue(), {"name": name.strip(), "fye_month": fye, "industry": "",
                                                          "currency": "USD", "period_type": "annual"},
                                 progress=lambda f, t: bar.progress(min(f, 1.0), text="Reading " + t))
                bar.empty()
                r["name"], r["fye"], r["file"] = name.strip(), fye, up.name
                ss["home_result"] = r
                st.rerun()
        else:
            _result(db, res)


def _load_samples():
    ui.add_company(load_sample("A"), make_active=True)
    ui.add_company(load_sample("B"), make_active=False)
    ui.flash("Loaded two fictional sample companies. All figures are made up for demonstration.")


def _result(db, r):
    ss = st.session_state
    if r.get("error"):
        st.markdown(f"#### We couldn't finish reading {html.escape(r['file'])}")
        st.error(r["error"])
        for d in r.get("details", [])[:5]:
            st.caption("• " + d)
        c1, c2 = st.columns(2)
        if c1.button("Check line by line", type="primary", icon=":material/fact_check:", width="stretch",
                     key="home_review"):
            _handoff(r)
        if c2.button("Try another file", icon=":material/restart_alt:", width="stretch", key="home_reset"):
            _reset()
        return
    ds = r["ds"]
    st.markdown(f"#### Here's what we found in {html.escape(r['file'])}")
    st.markdown("".join(f'<div class="fsa-found ok">✓ {html.escape(s)}</div>' for s in r["summary"])
                + "".join(f'<div class="fsa-found warn">! {html.escape(w)}</div>' for w in r["warnings"]),
                unsafe_allow_html=True)
    st.caption("Key numbers - check a couple against your file:")
    ui.show_table(preview_table(ds), "$", index_label="Line")
    clash = r["name"] in [d.name for d in ss.companies.values()] or db.find_by_name(r["name"])
    if clash:
        st.warning(f"You already have a company called '{r['name']}'. Click 'Start over' and use a different name, "
                   f"or use 'Check line by line' to add these years to it.")
    save = st.checkbox("Save it so it's still here next time", value=True, key="home_save")
    c1, c2, c3 = st.columns([1.6, 1.2, 1])
    if c1.button("Looks right - show me the results", type="primary", icon=":material/check_circle:",
                 width="stretch", disabled=bool(clash), key="home_ok"):
        from views.upload_data import _store_docs
        ds.name = r["name"]
        ds.documents = _store_docs(ds.name, [r["doc"]])
        ui.add_company(ds)
        if save:
            try:
                db.save_company(ds)
            except NameConflict:
                pass
        ss.pop("home_result", None)
        ss.home_up_v = ss.get("home_up_v", 0) + 1
        ui.flash(f"'{ds.name}' is ready. Choose what you'd like to see below.")
        ss.page = "home"
        st.rerun()
    if c2.button("Check line by line", icon=":material/fact_check:", width="stretch", key="home_review"):
        _handoff(r)
    if c3.button("Start over", icon=":material/restart_alt:", width="stretch", key="home_reset"):
        _reset()


def _handoff(r):
    """Send the same file to the detailed Upload page, pre-filled."""
    ss = st.session_state
    ss["handoff"] = {"name": r["file"], "bytes": r["doc"]["_bytes"], "kind": r["kind"]}
    ss["tgt_mode"] = "A new company"
    ss["tgt_name"] = r["name"]
    ss["tgt_fye"] = r["fye"]
    ss.pop("home_result", None)
    ss.page = "upload"
    ui.flash("Your file is loaded here for a line-by-line check. Click 'Extract' (PDF) or review the matches "
             "(Excel/CSV), then build and approve.", "info")
    st.rerun()


def _reset():
    ss = st.session_state
    ss.pop("home_result", None)
    ss.home_up_v = ss.get("home_up_v", 0) + 1
    st.rerun()


# ---------------------------------------------------------------------------
# Hub: options after data is loaded
# ---------------------------------------------------------------------------
def _hub(ds):
    ss = st.session_state
    periods = ds.ordered_periods()
    last = periods[-1] if periods else ""
    ui.page_header(f"{ds.name} is ready", "Pick what you'd like to look at. You can switch companies in the "
                   "menu at any time.", ds, hero=True,
                   chips=[f"{periods[0]} – {last}" if periods else "no periods", f"{len(periods)} years",
                          f"Year ends {calendar.month_name[ds.fye_month]}"])
    if periods:
        mr = compute_metrics(ds, periods)
        big = lambda v: money(v, short=True) if pd.notna(v) and abs(v) >= 1e8 else money(v)
        ui.kpi_grid([
            {"label": f"Sales ({last})", "value": big(mr.get("revenue", last)), "delta": mr.get("revenue_growth", last),
             "sub": "money coming in", "spark": [mr.get("revenue", p) for p in periods]},
            {"label": f"Profit ({last})", "value": big(mr.get("net_income", last)),
             "delta": mr.get("net_income_growth", last), "sub": "net income",
             "spark": [mr.get("net_income", p) for p in periods]},
            {"label": "Profit margin", "value": pct(mr.get("net_margin", last)), "sub": "profit per $ of sales",
             "spark": [mr.get("net_margin", p) for p in periods]},
            {"label": "Free cash flow", "value": big(mr.get("free_cash_flow", last)),
             "delta": mr.get("fcf_growth", last), "sub": "cash left after investment",
             "spark": [mr.get("free_cash_flow", p) for p in periods]},
        ])
    st.markdown("#### What would you like to do?")
    n = 1 if theme.is_mobile() else 4
    for i in range(0, len(TILES), n):
        cols = st.columns(n)
        for col, (key, icon, title, desc) in zip(cols, TILES[i:i + n]):
            with col, st.container(border=True, key=f"tile_{key}"):
                st.markdown(f'<div class="fsa-tile-t">{html.escape(title)}</div>'
                            f'<div class="fsa-tile-d">{html.escape(desc)}</div>', unsafe_allow_html=True)
                if st.button("Open", icon=icon, key=f"open_{key}", width="stretch"):
                    ss.page = key
                    st.rerun()

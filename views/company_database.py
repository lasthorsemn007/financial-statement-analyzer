"""02 Company Database - saved companies and analysis history (importing lives in 01 Upload Company Data)."""
import pandas as pd
import streamlit as st

from modules import observations, risk_assessment, ui
from modules.database import NameConflict
from modules.financial_calculations import compute_metrics


def render(db):
    ui.page_header("Saved companies", "Companies you have saved, their documents, and saved analysis snapshots")
    st.caption("To import new statements, add reporting years or replace data, use Home or Upload & review.")
    tabs = st.tabs(["Saved Companies", "Analysis History"])
    with tabs[0]:
        _saved_tab(db)
    with tabs[1]:
        _history_tab(db)


def _saved_tab(db):
    ss = st.session_state
    ds = ui.active_dataset()
    if ds is not None:
        st.markdown(f"**Active company:** {ds.name} " + ("(saved, id %d)" % ds.company_id if ds.company_id else "(not saved)"))
        c1, c2 = st.columns([1, 3])
        with c1:
            if st.button("Save / update active company", type="primary"):
                try:
                    db.save_company(ds)
                    ui.flash(f"Saved '{ds.name}'.")
                    st.rerun()
                except NameConflict as e:
                    st.session_state["conflict"] = str(e)
        if st.session_state.get("conflict"):
            st.warning(st.session_state["conflict"] + " Replacing it overwrites that saved company's statements and "
                       "adjustments (its saved analyses and report history are kept).")
            if st.button("Replace the saved company with this one"):
                db.save_company(ds, replace_existing_name=True)
                st.session_state.pop("conflict")
                ui.flash(f"Replaced saved record for '{ds.name}'.")
                st.rerun()
    st.markdown("#### Saved companies")
    df = db.list_companies()
    if df.empty:
        st.caption("No companies saved yet.")
        return
    st.dataframe(df.drop(columns=["id"]), width="stretch", hide_index=True)
    pick = st.selectbox("Select a saved company", df["id"].tolist(),
                        format_func=lambda i: df.set_index("id").at[i, "Company"], key="db_pick")
    c1, c2, _ = st.columns([1, 1, 3])
    with c1:
        if st.button("Open in workspace"):
            ui.add_company(db.load_company(int(pick)))
            ui.flash("Company loaded from the database.")
            st.rerun()
    with c2:
        if st.button("Delete from database"):
            st.session_state["confirm_delete"] = int(pick)
    if st.session_state.get("confirm_delete") == int(pick):
        st.error(f"Permanently delete '{df.set_index('id').at[pick, 'Company']}' and all of its saved analyses and "
                 f"report records? This cannot be undone.")
        if st.button("Yes, delete permanently"):
            db.delete_company(int(pick))
            for k, d in list(ss.companies.items()):
                if d.company_id == int(pick):
                    d.company_id = None
            st.session_state.pop("confirm_delete")
            ui.flash("Deleted.")
            st.rerun()


def _history_tab(db):
    ds = ui.active_dataset()
    if ds is not None and ds.periods:
        st.markdown(f"#### Save a snapshot of the current analysis – {ds.name}")
        if ds.company_id is None:
            st.caption("Save the company first (Saved Companies tab) to store analyses.")
        else:
            note = st.text_input("Note (optional)", key="hist_note")
            if st.button("Save analysis snapshot", type="primary"):
                periods = ds.ordered_periods()
                mr = compute_metrics(ds, periods)
                obs = observations.generate(ds, mr, periods)
                risks = risk_assessment.assess(ds, mr, periods)
                db.save_analysis(ds.company_id, periods, mr.values, obs["observations"], risks, note)
                ui.flash("Analysis snapshot saved.")
                st.rerun()
    hist = db.list_analyses()
    st.markdown("#### Previous analyses")
    if hist.empty:
        st.caption("No saved analyses.")
        return
    st.dataframe(hist.drop(columns=["id"]), width="stretch", hide_index=True)
    aid = st.selectbox("Open analysis", hist["id"].tolist(),
                       format_func=lambda i: f"{hist.set_index('id').at[i, 'Company']} – {hist.set_index('id').at[i, 'Saved']}",
                       key="hist_pick")
    a = db.load_analysis(int(aid))
    st.caption(f"Saved {a['created_at']:%Y-%m-%d %H:%M} UTC · periods {', '.join(a['periods'])}")
    from modules.financial_calculations import METRIC_LABELS, METRIC_UNITS
    met = a["metrics"]
    keys = [k for k in met.index if k in METRIC_LABELS]
    t = met.loc[keys]
    t.index = [METRIC_LABELS[k] for k in keys]
    ui.show_table(t, [METRIC_UNITS[k] for k in keys])
    st.markdown("**Observations at the time**")
    ui.bullet_list(a["observations"])
    st.markdown("**Risk findings at the time**")
    st.dataframe(pd.DataFrame(a["risks"])[["Financial Indicator", "Result", "Classification", "Explanation"]],
                 width="stretch", hide_index=True)

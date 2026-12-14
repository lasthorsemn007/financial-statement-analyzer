"""04 EBITDA Adjustments - normalisation calculator with bridge."""
import pandas as pd
import streamlit as st

from modules import ui, visualizations as viz
from modules.ebitda_adjustments import CATEGORIES, STATUSES, bridge, can_verify, check_adjustment
from modules.formatting import money, pct


def render(ds, periods, mr, db=None):
    ui.page_header("EBITDA Adjustments", "Normalising reported EBITDA for one-time, nonrecurring and owner items", ds)
    st.caption("Reported EBITDA is calculated from the statements and is never changed. Adjustments are your "
               "assertions: none are added automatically, and each stays **Unverified** until a supporting "
               "document is recorded. Positive amounts are add-backs; negative amounts reduce EBITDA.")
    period = st.selectbox("Reporting period", periods[::-1], key="adj_period")
    b = bridge(ds, period, ds.adjustments)
    if pd.isna(b["reported_ebitda"]):
        st.error(f"Reported EBITDA cannot be calculated for {period} (operating income or D&A missing), so adjustments "
                 f"cannot be applied.")
        return

    ui.kpi_grid([
        {"label": "Reported EBITDA", "value": money(b["reported_ebitda"]), "sub": f"Margin {pct(b['reported_margin'])}"},
        {"label": "Total adjustments", "value": money(b["total_adjustments"]), "sub": f"{len(b['items'])} item(s)"},
        {"label": "Adjusted EBITDA (all entered)", "value": money(b["adjusted_ebitda_all"]),
         "sub": f"Margin {pct(b['adjusted_margin_all'])}"},
        {"label": "Verified adjustments", "value": money(b["total_verified"]),
         "sub": f"Unverified {money(b['total_unverified'])}"},
        {"label": "Adjusted EBITDA (verified only)", "value": money(b["adjusted_ebitda_verified"]),
         "sub": f"Margin {pct(b['adjusted_margin_verified'])}"},
    ])

    st.markdown("### Add an adjustment")
    with st.form("add_adj", clear_on_submit=False):
        a1, a2, a3 = st.columns([1.2, 3, 1.2])
        with a1:
            cat = st.selectbox("Category", CATEGORIES)
        with a2:
            desc = st.text_input("Description (required)", placeholder="e.g. Legal fees for one-off lawsuit settled in FY2025")
        with a3:
            amt = st.number_input("Amount (+ add-back / − deduction)", value=0.0, step=1000.0, format="%.0f")
        confirm = st.checkbox("I have checked this expense is not already excluded from EBITDA or entered elsewhere")
        submitted = st.form_submit_button("Add adjustment", type="primary")
    if submitted:
        new = {"period": period, "category": cat, "description": desc.strip(), "amount": float(amt),
               "status": "Unverified", "support": ""}
        errors, warnings = check_adjustment(new, ds.adjustments, ds)
        for e in errors:
            st.error(e)
        for w in warnings:
            st.warning(w)
        if not errors and warnings and not confirm:
            st.info("Review the warnings above, tick the confirmation box, and submit again to add this adjustment.")
        elif not errors:
            ds.adjustments.append(new)
            _persist(db, ds)
            ui.flash(f"Added unverified adjustment: {new['description']} ({money(new['amount'])}).")
            st.rerun()

    st.markdown(f"### Adjustments for {period}")
    items = [(i, a) for i, a in enumerate(ds.adjustments) if a["period"] == period]
    if not items:
        st.caption("No adjustments entered for this period.")
    else:
        df = pd.DataFrame([{"Category": a["category"], "Description": a["description"], "Amount": a["amount"],
                            "Status": a["status"], "Supporting document": a.get("support", ""), "Remove": False}
                           for _, a in items])
        edited = st.data_editor(
            df, hide_index=True, width="stretch", key=f"adj_editor_{period}_{len(items)}",
            disabled=["Category", "Description", "Amount"],
            column_config={
                "Amount": st.column_config.NumberColumn(format="dollar"),
                "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True),
                "Supporting document": st.column_config.TextColumn(help="Reference to the document that supports the add-back (invoice, contract, payroll record)."),
                "Remove": st.column_config.CheckboxColumn(),
            })
        if st.button("Apply changes to adjustments"):
            remove, msgs = [], []
            for (i, a), (_, r) in zip(items, edited.iterrows()):
                if r["Remove"]:
                    remove.append(i)
                    continue
                a["support"] = (r["Supporting document"] or "").strip()
                if r["Status"] == "Verified" and not can_verify(a):
                    a["status"] = "Unverified"
                    msgs.append(f"'{a['description']}' kept Unverified: record a supporting document first.")
                else:
                    a["status"] = r["Status"]
            for i in sorted(remove, reverse=True):
                ds.adjustments.pop(i)
            _persist(db, ds)
            for m in msgs:
                ui.flash(m, "warning")
            ui.flash("Adjustments updated.")
            st.rerun()

    ui.chart(viz.ebitda_bridge(b))
    rows = [{"Line": "Reported EBITDA", "Amount": money(b["reported_ebitda"]), "Status": "Calculated from statements"}]
    rows += [{"Line": f"  {a['category']}: {a['description']}", "Amount": money(a["amount"]), "Status": a["status"]}
             for a in b["items"]]
    rows += [{"Line": "Total adjustments", "Amount": money(b["total_adjustments"]), "Status": ""},
             {"Line": "Adjusted EBITDA (all entered)", "Amount": money(b["adjusted_ebitda_all"]),
              "Status": "Includes unverified items" if b["total_unverified"] else "All verified"},
             {"Line": "Adjusted EBITDA (verified only)", "Amount": money(b["adjusted_ebitda_verified"]), "Status": ""}]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    if b["rejected"]:
        st.caption(f"{len(b['rejected'])} rejected adjustment(s) are kept for the record but excluded from totals.")
    st.caption("Double-counting safeguards: identical adjustments are rejected; similar descriptions, matching amounts, "
               "and items already outside EBITDA (D&A, interest, taxes) are flagged; total add-backs cannot exceed the "
               "period's recorded COGS and operating expenses.")


def _persist(db, ds):
    """Saved companies keep their adjustments in the database automatically."""
    if db is not None and ds.company_id is not None:
        db.save_company(ds)

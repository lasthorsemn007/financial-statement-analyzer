"""Upload & review - every way of getting data in: PDF annual reports (with OCR),
Excel/CSV, manual entry; review, correction, validation, export, and approval into a new
or existing company (adding years or, after confirmation, replacing values)."""
from __future__ import annotations

import calendar
import hashlib
from datetime import date, datetime

import pandas as pd
import streamlit as st

import config as C
from modules import pdf_extraction as px
from modules import report_generation as rg
from modules import ui
from modules.data_processing import (build_dataset_from_mapping, build_manual_dataset, manual_entry_template,
                                     merge_into, overlap_preview, statement_table)
from modules.database import NameConflict
from modules.file_upload import (UploadError, extract_long, mapping_summary, missing_core_fields, propose_mapping,
                                 read_upload)
from modules.validation import issues_frame, validate

LABEL_TO_KEY = {v: k for k, v in C.FIELD_LABELS.items()}
FIELD_OPTIONS = [""] + [C.FIELD_LABELS[k] for k in C.FIELD_KEYS]
MODE_ADD = "Add new years only - never change existing values"
MODE_REPLACE = "Replace existing values where the new data differs (asks for confirmation)"


def render(db):
    ui.page_header("Upload & review", "The detailed importer: check every line, fix numbers, add years to a "
                   "company or replace data. For a quick upload, use Home.")
    target = _target_section(db)
    st.markdown("#### 2. Import data")
    tabs = st.tabs(["PDF Annual Report / 10-K", "Excel / CSV", "Manual Entry", "Uploaded Documents"])
    with tabs[0]:
        _pdf_tab(db, target)
    with tabs[1]:
        _excel_tab(db, target)
    with tabs[2]:
        _manual_tab(db, target)
    with tabs[3]:
        _documents_tab(db, target)


# ---------------------------------------------------------------------------
# Target company
# ---------------------------------------------------------------------------
def _target_section(db) -> dict:
    ss = st.session_state
    st.markdown("#### 1. Which company is this data for?")
    has = bool(ss.companies)
    mode = st.radio("Import into", ["A new company", "An existing company"], horizontal=True, key="tgt_mode")
    if mode == "An existing company":
        saved = db.list_companies()
        loaded_ids = {d.company_id for d in ss.companies.values() if d.company_id}
        avail = saved[~saved["id"].isin(loaded_ids)] if not saved.empty else saved
        if not avail.empty:
            with st.expander("Open a saved company from the database"):
                pick = st.selectbox("Saved company", avail["id"].tolist(), key="tgt_dbpick",
                                    format_func=lambda i: avail.set_index("id").at[i, "Company"])
                if st.button("Open", key="tgt_dbopen"):
                    ui.add_company(db.load_company(int(pick)))
                    st.rerun()
        if not has:
            st.info("No companies are loaded yet. Choose 'A new company', or open a saved one above.")
            return {"mode": "none"}
        keys = list(ss.companies)
        names = [ss.companies[k].name for k in keys]
        default = keys.index(ss.active) if ss.active in keys else 0
        name = st.selectbox("Company", names, index=default, key="tgt_company")
        key = keys[names.index(name)]
        ds = ss.companies[key]
        st.caption(f"{ds.industry or 'Industry not set'} · {ds.currency} · fiscal year ends "
                   f"{calendar.month_name[ds.fye_month]} · periods {', '.join(ds.ordered_periods()) or 'none'}"
                   + (" · saved in database" if ds.company_id else " · not saved"))
        merge_mode = st.radio("If a period already exists", [MODE_ADD, MODE_REPLACE], key="tgt_merge")
        return {"mode": "existing", "key": key, "ds": ds, "merge": "replace" if merge_mode == MODE_REPLACE else "add",
                "meta": {"name": ds.name, "industry": ds.industry, "currency": ds.currency, "fye_month": ds.fye_month,
                         "period_type": ds.period_type}}
    c1, c2, c3, c4 = st.columns([2.2, 2, 1, 1.2])
    with c1:
        name = st.text_input("Company name", key="tgt_name")
    with c2:
        industry = st.text_input("Industry", key="tgt_ind")
    with c3:
        currency = st.text_input("Currency", value="USD", key="tgt_cur")
    with c4:
        fye = st.selectbox("Fiscal year ends", list(range(1, 13)), key="tgt_fye",
                           format_func=lambda m: calendar.month_name[m],
                           **({} if "tgt_fye" in st.session_state else {"index": 11}))
    ptype = st.radio("Period type", ["annual", "quarterly"], horizontal=True, key="tgt_ptype",
                     help="Annual and quarterly figures are never mixed in one company.")
    name = name.strip()
    clash = None
    if name and (name in [d.name for d in ss.companies.values()] or db.find_by_name(name)):
        clash = (f"A company named '{name}' already exists. To add years or replace its data, choose "
                 f"'An existing company'; otherwise use a different name.")
        st.warning(clash)
    return {"mode": "new", "clash": clash, "meta": {"name": name, "industry": industry.strip(),
            "currency": currency.strip().upper() or "USD", "fye_month": fye, "period_type": ptype}}


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _pdf_tab(db, target):
    ss = st.session_state
    ok, msg = px.ocr_status()
    st.caption(("OCR available - " + msg) if ok else ("OCR unavailable - " + msg))
    with st.expander("No PDF handy? Download a fictional sample annual report"):
        pdf = _sample_pdf_cached()
        c1, c2 = st.columns(2)
        c1.download_button("Sample annual report (text PDF)", pdf, "meridian_ridge_annual_report_fictional.pdf",
                           "application/pdf", width="stretch")
        c2.download_button("Same report as a scanned PDF (needs OCR)", _sample_scan_cached(),
                           "meridian_ridge_annual_report_SCANNED_fictional.pdf", "application/pdf", width="stretch")
    ss.setdefault("pdf_uploader_v", 0)
    files = st.file_uploader("Annual reports, 10-K filings or financial statement PDFs", type=["pdf"],
                             accept_multiple_files=True, key=f"pdf_up_{ss.pdf_uploader_v}")
    hand = ss.get("handoff") if ss.get("handoff", {}).get("kind") == "pdf" else None
    if not files and hand:
        st.info(f"Using the file you uploaded on Home: **{hand['name']}**")
        if st.button("Use a different file", key="pdf_hand_clear"):
            ss.pop("handoff", None)
            st.rerun()
        data = [(hand["name"], hand["bytes"])]
    elif not files:
        ss.pop("pdf_ex", None)
        st.caption("Upload one or more PDFs. Statement pages are located automatically; scanned pages are read with OCR.")
        return
    else:
        data = [(f.name, f.getvalue()) for f in files]
    sig = hashlib.md5(b"".join(n.encode() + d[:2048] + str(len(d)).encode() for n, d in data)).hexdigest()
    ex_state = ss.get("pdf_ex") if ss.get("pdf_ex", {}).get("sig") == sig else None

    status = []
    for n, d in data:
        info = ex_state["ex"].files.get(n) if ex_state else None
        if info is None:
            s = "Uploaded - not yet extracted"
        elif info["errors"] and not info["pages"]:
            s = "Error: " + info["errors"][0]
        else:
            nt = sum(1 for b in ex_state["ex"].blocks if b.file == n)
            s = (f"Extracted: {info['pages']} pages, {nt} table(s)"
                 + (f", {len(info['ocr_pages'])} page(s) via OCR" if info["ocr_pages"] else "")
                 + (f", {len(info['scanned_pages']) - len(info['ocr_pages'])} scanned page(s) skipped"
                    if len(info["scanned_pages"]) > len(info["ocr_pages"]) else "")
                 + (f" - {len(info['errors'])} warning(s)" if info["errors"] else ""))
        status.append({"File": n, "Size": f"{len(d) / 1024:,.0f} KB", "Status": s})
    st.dataframe(pd.DataFrame(status), width="stretch", hide_index=True)
    c1, c2, c3 = st.columns([1.3, 1.3, 3])
    use_ocr = c3.checkbox("Use OCR for scanned pages", value=ok, disabled=not ok, key="pdf_ocr")
    if c1.button("Extract financial statements", type="primary", width="stretch", key="pdf_go"):
        bar = st.progress(0.0, text="Reading PDF...")
        ex = px.extract_pdfs(data, fye_month=target.get("meta", {}).get("fye_month", 12), use_ocr=use_ocr,
                             progress=lambda f, t: bar.progress(min(f, 1.0), text=t))
        bar.empty()
        ss["pdf_ex"] = {"sig": sig, "ex": ex, "v": 0, "files": dict(data)}
        ss.pop("cand_pdf", None)
        st.rerun()
    if c2.button("Remove all PDFs", width="stretch", key="pdf_clear"):
        ss.pdf_uploader_v += 1
        ss.pop("pdf_ex", None)
        ss.pop("cand_pdf", None)
        st.rerun()
    if not ex_state:
        return
    ex = ex_state["ex"]
    for n, info in ex.files.items():
        for e in info["errors"]:
            st.warning(f"{n}: {e}")
    for m in ex.messages:
        st.info(m)
    if not ex.blocks:
        return

    st.markdown("##### Step A - Tables found")
    st.caption("Each table with fiscal-year columns is listed. Primary statements are included; summary, supplemental "
               "and note tables are excluded. Correct the statement type, units (as printed, e.g. 'in thousands') or "
               "fiscal periods here, then apply. Applying resets any line-item edits below.")
    bf = px.blocks_frame(ex)
    edited_b = st.data_editor(
        bf, hide_index=True, width="stretch", key=f"pdf_blocks_{ex_state['sig']}_{ex_state['v']}",
        disabled=[c for c in bf.columns if c not in ("Include", "Statement", "Units", "Columns (fiscal periods)")],
        column_config={
            "Include": st.column_config.CheckboxColumn(),
            "Statement": st.column_config.SelectboxColumn(options=px.STATEMENTS + [px.OTHER], required=True, width="medium"),
            "Units": st.column_config.SelectboxColumn(options=list(px.UNIT_FACTORS), required=True),
            "Columns (fiscal periods)": st.column_config.TextColumn(help="Comma-separated, left to right, e.g. FY2025, FY2024"),
            "Notes": st.column_config.TextColumn(width="large")})
    if st.button("Apply table settings", key="pdf_apply_blocks"):
        errs = px.apply_block_edits(ex, edited_b)
        for e in errs:
            ui.flash(e, "error")
        ex_state["v"] += 1
        ss.pop("cand_pdf", None)
        st.rerun()

    st.markdown("##### Step B - Review and correct line items")
    rows = px.rows_frame(ex)
    if rows.empty:
        st.warning("No line items in the included tables. Include at least one statement table above.")
        return
    periods = px.included_periods(ex)
    nflag = int((rows["Flags"] != "").sum())
    st.caption(f"{int(rows['Include'].sum())} of {len(rows)} lines are selected for import. Values are shown in full "
               f"{target.get('meta', {}).get('currency', 'USD')} after applying each table's units. Edit any value, change the "
               f"standard field, untick Include to remove a row. Blank = not provided (never zero). "
               f"{nflag} line(s) carry a flag.")
    edited_r = st.data_editor(
        rows, hide_index=True, width="stretch", height=min(36 * (len(rows) + 1), 720),
        key=f"pdf_rows_{ex_state['sig']}_{ex_state['v']}",
        disabled=["Row", "Table", "Page", "Statement", "Label in PDF", "Section", "Match", "Flags"],
        column_config={
            "Include": st.column_config.CheckboxColumn(),
            "Standard field": st.column_config.SelectboxColumn(options=FIELD_OPTIONS, width="medium"),
            "Flags": st.column_config.TextColumn(width="large"),
            **{p: st.column_config.NumberColumn(p, format="localized") for p in periods}})
    ocr_flags = edited_r[edited_r["Include"] & edited_r["Flags"].str.contains("OCR", na=False)]
    uncertain = edited_r[edited_r["Include"] & edited_r["Flags"].str.contains("Uncertain", na=False)]
    sel = edited_r[edited_r["Include"]]
    if not sel.empty:
        dup = sel[sel["Standard field"] != ""].groupby(["Statement", "Standard field"]).size()
        dup = dup[dup > 1]
        if not dup.empty:
            st.warning("More than one included row maps to: " + ", ".join(f"{f} ({s})" for (s, f) in dup.index)
                       + ". Identical values are counted once; different values will stop the build.")
    confirm_ocr = True
    if len(ocr_flags):
        confirm_ocr = st.checkbox(f"I have checked the {len(ocr_flags)} included OCR-flagged line(s) against the PDF",
                                  key="pdf_ocr_ok")
    if len(uncertain):
        st.caption(f"{len(uncertain)} included line(s) had uncertain matches that you confirmed by ticking Include.")
    if st.button("Build standardized statements", type="primary", key="pdf_build", disabled=not confirm_ocr):
        meta = target.get("meta", {})
        if target["mode"] == "none" or (target["mode"] == "new" and not meta.get("name")):
            st.error("Choose the company in section 1 first (enter a name for a new company).")
        else:
            long_df, mapping, raw = px.to_long(ex, edited_r, rows)
            if long_df.empty:
                st.error("No values selected.")
            else:
                ds, errors = build_dataset_from_mapping(long_df, mapping, {**meta, "period_type": meta.get("period_type", "annual")},
                                                        raw=raw)
                for e in errors:
                    (st.info if e.startswith("INFO") else st.error)(e.replace("INFO: ", ""))
                if ds is not None:
                    docs = []
                    for n, d in data:
                        info = ex.files.get(n, {})
                        docs.append({"file_name": n, "kind": "PDF annual report", "pages": info.get("pages"),
                                     "summary": f"{sum(1 for b in ex.blocks if b.file == n and b.include)} statement table(s); "
                                                f"{len(info.get('ocr_pages', []))} OCR page(s)", "_bytes": d})
                    ss["cand_pdf"] = {"ds": ds, "docs": docs}
    if ss.get("cand_pdf"):
        _review_and_approve(db, target, "cand_pdf")


@st.cache_data(show_spinner=False)
def _sample_pdf_cached():
    from modules.sample_pdf import annual_report_pdf
    return annual_report_pdf()


@st.cache_data(show_spinner=False)
def _sample_scan_cached():
    from modules.sample_pdf import scanned_copy
    return scanned_copy(_sample_pdf_cached())


# ---------------------------------------------------------------------------
# Excel / CSV
# ---------------------------------------------------------------------------
def _excel_tab(db, target):
    ss = st.session_state
    meta = target.get("meta", {})
    up = st.file_uploader("Financial statements (.xlsx, .xls or .csv)", type=["xlsx", "xls", "csv"],
                          key=f"imp_file_{ss.get('xl_uploader_v', 0)}")
    st.caption("Sample files: data/sample_company/. Periods may run across columns or down rows; statements can be on "
               "separate sheets or one sheet with section headings.")
    hand = ss.get("handoff") if ss.get("handoff", {}).get("kind") == "sheet" else None
    if up is None and hand:
        st.info(f"Using the file you uploaded on Home: **{hand['name']}**")
        if st.button("Use a different file", key="xl_hand_clear"):
            ss.pop("handoff", None)
            st.rerun()
        fname, fbytes = hand["name"], hand["bytes"]
    elif up is None:
        ss.pop("imp", None)
        return
    else:
        fname, fbytes = up.name, up.getvalue()
    sig = (fname, len(fbytes), meta.get("fye_month", 12))
    if ss.get("imp", {}).get("sig") != sig:
        try:
            sheets = read_upload(fname, fbytes)
            long_df, notes = extract_long(sheets, meta.get("fye_month", 12))
        except UploadError as e:
            st.error(str(e))
            return
        ss["imp"] = {"sig": sig, "sheets": sheets, "long": long_df, "notes": notes, "mapping": propose_mapping(long_df),
                     "bytes": fbytes, "name": fname}
        ss.pop("cand_xl", None)
    imp = ss["imp"]
    with st.expander("Original uploaded data (kept unchanged for reference)"):
        for name, df in imp["sheets"].items():
            st.markdown(f"**{name}**")
            st.dataframe(df.astype(object).where(df.notna(), "").astype(str), width="stretch")
    for n in imp["notes"]:
        st.caption("• " + n)
    s = mapping_summary(imp["mapping"])
    st.write(f"**{s['exact']}** exact matches · **{s['fuzzy']}** uncertain matches needing confirmation · "
             f"**{s['unmapped']}** unmapped labels")
    if s["unconfirmed_fuzzy"]:
        st.warning(f"{s['unconfirmed_fuzzy']} uncertain mapping(s) are excluded until you tick **Include** to confirm them.")
    m = imp["mapping"].copy()
    m["Standard field"] = m["field"].map(lambda k: C.FIELD_LABELS.get(k, ""))
    view = m[["sheet", "statement", "row_label", "example_value", "confidence", "Standard field", "include"]]
    edited = st.data_editor(
        view, hide_index=True, width="stretch", key=f"map_editor_{hash(imp['sig'])}",
        disabled=["sheet", "statement", "row_label", "example_value", "confidence"],
        column_config={"sheet": "Sheet", "statement": "Section", "row_label": "Label in file",
                       "example_value": st.column_config.NumberColumn("First value", format="localized"),
                       "confidence": "Match", "include": st.column_config.CheckboxColumn("Include"),
                       "Standard field": st.column_config.SelectboxColumn(options=FIELD_OPTIONS, width="large")})
    mapping = imp["mapping"].copy()
    mapping["field"] = edited["Standard field"].map(lambda l: LABEL_TO_KEY.get(l, "")).values
    mapping["include"] = edited["include"].values & (mapping["field"] != "")
    miss = missing_core_fields(mapping)
    if miss:
        st.info("Core items not mapped: " + ", ".join(miss) + ". They stay blank (not zero); dependent metrics show n/a.")
    if st.button("Build standardized statements", type="primary", key="imp_build"):
        if target["mode"] == "none" or (target["mode"] == "new" and not meta.get("name")):
            st.error("Choose the company in section 1 first (enter a name for a new company).")
        else:
            ds, errors = build_dataset_from_mapping(imp["long"], mapping, meta, raw=imp["sheets"])
            for e in errors:
                (st.info if e.startswith("INFO") else st.error)(e.replace("INFO: ", ""))
            if ds is not None:
                ss["cand_xl"] = {"ds": ds, "docs": [{"file_name": imp["name"], "kind": "Excel/CSV upload",
                                                     "pages": None, "summary": f"{len(imp['sheets'])} sheet(s)",
                                                     "_bytes": imp["bytes"]}]}
    if ss.get("cand_xl"):
        _review_and_approve(db, target, "cand_xl")


# ---------------------------------------------------------------------------
# Review, export and approve (shared)
# ---------------------------------------------------------------------------
def _review_and_approve(db, target, cand_key):
    ss = st.session_state
    cand = ss[cand_key]
    ds = cand["ds"]
    st.markdown("##### Step C - Standardized statements, validation and approval")
    st.success(f"Standardized {int(ds.values.notna().sum().sum())} values across {len(ds.periods)} period(s): "
               f"{', '.join(ds.ordered_periods())}.")
    t = st.tabs([C.INCOME_STATEMENT, C.BALANCE_SHEET, C.CASH_FLOW, "Validation", "Source trace"])
    for i, stmt in enumerate((C.INCOME_STATEMENT, C.BALANCE_SHEET, C.CASH_FLOW)):
        with t[i]:
            tbl, src = statement_table(ds, stmt, with_sources=True)
            ui.show_table(tbl, "$", sources=src, key=f"{cand_key}_{i}")
            ui.source_legend()
    with t[3]:
        iss = issues_frame(validate(ds))
        if iss.empty:
            st.success("All validation checks passed.")
        else:
            st.dataframe(iss, width="stretch", hide_index=True)
    with t[4]:
        tr = pd.DataFrame([{"Period": p, "Line item": C.FIELD_LABELS[f], "Value": ds.get(f, p), "Source": ds.source(f, p),
                            "Where it came from": ds.provenance.get((p, f), "")}
                           for p in ds.ordered_periods() for f in C.FIELD_KEYS if pd.notna(ds.get(f, p))])
        st.dataframe(tr, width="stretch", hide_index=True)

    st.markdown("**Export the reviewed data**")
    base = rg.safe_filename(ds.name or "company")
    e = st.columns(4)
    e[0].download_button("Income statement (CSV)", rg.statement_csv(ds, C.INCOME_STATEMENT),
                         f"{base}_income_statement.csv", "text/csv", width="stretch", key=f"{cand_key}_csv1")
    e[1].download_button("Balance sheet (CSV)", rg.statement_csv(ds, C.BALANCE_SHEET),
                         f"{base}_balance_sheet.csv", "text/csv", width="stretch", key=f"{cand_key}_csv2")
    e[2].download_button("Cash flow statement (CSV)", rg.statement_csv(ds, C.CASH_FLOW),
                         f"{base}_cash_flow_statement.csv", "text/csv", width="stretch", key=f"{cand_key}_csv3")
    e[3].download_button("All statements (XLSX)", rg.statements_xlsx(ds), f"{base}_financial_statements.xlsx",
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch",
                         key=f"{cand_key}_xlsx")

    st.markdown("**Approve and import**")
    if target["mode"] == "new":
        if target.get("clash"):
            st.error(target["clash"])
            return
        save = st.checkbox("Also save to the database", value=True, key=f"{cand_key}_save")
        if st.button("Approve and import as a new company", type="primary", key=f"{cand_key}_go"):
            ds.documents = _store_docs(ds.name, cand["docs"])
            ui.add_company(ds)
            if save:
                try:
                    db.save_company(ds)
                except NameConflict as ex:
                    ui.flash(f"Imported to the workspace but not saved: {ex}", "warning")
            _done(cand_key, f"Imported '{ds.name}'. The dashboard and every analysis page now use this data.")
    elif target["mode"] == "existing":
        existing = target["ds"]
        if existing.period_type != ds.period_type:
            st.error(f"This import is {ds.period_type}; '{existing.name}' holds {existing.period_type} data. "
                     f"They cannot be combined.")
            return
        new_p = [p for p in ds.ordered_periods() if p not in existing.periods]
        ov = overlap_preview(existing, ds)
        st.write(f"New period(s) to add: **{', '.join(new_p) or 'none'}**. "
                 f"Existing periods also in this import: **{', '.join(p for p in ds.ordered_periods() if p in existing.periods) or 'none'}**.")
        confirm = True
        if not ov.empty:
            st.dataframe(ov.style.format({"Current value": "{:,.0f}", "New value": "{:,.0f}", "Difference": "{:+,.0f}"}),
                         width="stretch", hide_index=True)
            if target["merge"] == "add":
                st.info(f"{len(ov)} value(s) differ from what '{existing.name}' already holds. With 'Add new years only' "
                        f"they will NOT be changed. Choose the replace option in section 1 to overwrite them.")
            else:
                confirm = st.checkbox(f"I confirm overwriting these {len(ov)} existing value(s) for '{existing.name}'",
                                      key=f"{cand_key}_confirm")
        if st.button(f"Approve and import into '{existing.name}'", type="primary", key=f"{cand_key}_go",
                     disabled=not confirm):
            try:
                merged, rep = merge_into(existing, ds, target["merge"])
            except ValueError as ex:
                st.error(str(ex))
                return
            merged.documents = list(existing.documents) + _store_docs(existing.name, cand["docs"])
            ss.companies[target["key"]] = merged
            ss.active = target["key"]
            if merged.company_id is not None:
                db.save_company(merged)
            _done(cand_key, f"Updated '{existing.name}': {len(rep['new_periods'])} period(s) added, "
                            f"{len(rep['filled'])} blank value(s) filled, {len(rep['replaced'])} value(s) replaced, "
                            f"{len(rep['conflicts'])} differing value(s) left unchanged."
                            + (" Saved to the database." if merged.company_id is not None else ""))
    else:
        st.error("Choose the company in section 1.")


def _store_docs(company: str, docs: list[dict]) -> list[dict]:
    folder = C.UPLOAD_DIR / rg.safe_filename(company or "company")
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for d in docs:
        path = folder / f"{stamp}_{d['file_name']}"
        try:
            path.write_bytes(d["_bytes"])
            stored = str(path.relative_to(C.BASE_DIR))
        except OSError:
            stored = ""
        out.append({k: v for k, v in d.items() if k != "_bytes"} | {"stored_path": stored,
                                                                     "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M")})
    return out


def _done(cand_key, msg):
    ss = st.session_state
    ss.pop(cand_key, None)
    ss.pop("pdf_ex", None)
    ss.pop("imp", None)
    ss.pop("handoff", None)
    ss["pdf_uploader_v"] = ss.get("pdf_uploader_v", 0) + 1     # clear the uploaders
    ss["xl_uploader_v"] = ss.get("xl_uploader_v", 0) + 1
    ui.flash(msg)
    ss.page = "overview"
    st.rerun()


# ---------------------------------------------------------------------------
# Manual entry
# ---------------------------------------------------------------------------
def _manual_tab(db, target):
    ss = st.session_state
    if target["mode"] == "none":
        st.info("Choose the company in section 1.")
        return
    prev = target["ds"] if target["mode"] == "existing" else None
    meta = target["meta"]
    if (prev is not None and prev.period_type != "annual") or (prev is None and meta.get("period_type") == "quarterly"):
        st.warning("Manual entry supports annual periods only.")
        return
    if prev is not None:
        years_existing = [prev.periods[p].fiscal_year for p in prev.ordered_periods()]
        c1, c2 = st.columns(2)
        before = c1.number_input("Add reporting years before the first one", 0, 10, 0, key="man_before")
        extra = c2.number_input("Add reporting years after the last one", 0, 10, 0, key="man_extra")
        years = list(range(years_existing[0] - before, years_existing[0])) + years_existing + \
            list(range(years_existing[-1] + 1, years_existing[-1] + 1 + extra))
        st.caption(f"Editing '{prev.name}'. Changed cells are tagged User-entered; untouched cells keep their source.")
    else:
        c1, c2 = st.columns(2)
        first = c1.number_input("First fiscal year", 1990, 2100, date.today().year - 3, key="man_first")
        n = c2.number_input("Number of years", 1, 15, 3, key="man_n")
        years = list(range(int(first), int(first) + int(n)))
    st.caption("Enter expenses (COGS, opex, D&A, interest, taxes, capex) as positive amounts. Leave unknown cells blank - "
               "blanks are never treated as zero. Gross profit, operating income, opex and FCF are calculated if left "
               "blank and their inputs are present.")
    grid = manual_entry_template(years, prev)
    grid.insert(0, "Line item", [C.FIELD_LABELS[k] for k in grid.index])
    grid.insert(0, "Statement", [C.FIELD_STATEMENT[k] for k in grid.index])
    edited = st.data_editor(
        grid, width="stretch", height=min(38 * (len(grid) + 1), 1100), hide_index=True,
        disabled=["Statement", "Line item"], key=f"man_grid_{target.get('key', 'new')}_{years[0]}_{len(years)}",
        column_config={f"FY{y}": st.column_config.NumberColumn(f"FY{y}", format="localized") for y in years})
    save = st.checkbox("Also save to the database", value=prev.company_id is not None if prev else True, key="man_save")
    if st.button("Save entries", type="primary", key="man_go"):
        if prev is None and (not meta["name"] or target.get("clash")):
            st.error(target.get("clash") or "Enter a company name in section 1.")
            return
        g = edited.drop(columns=["Statement", "Line item"])
        g.index = C.FIELD_KEYS
        if g.isna().all().all():
            st.error("No values entered.")
            return
        full_meta = {**meta, "is_sample": prev.is_sample if prev else False, "notes": prev.notes if prev else "",
                     "company_id": prev.company_id if prev else None}
        ds = build_manual_dataset(full_meta, g, prev)
        if prev is not None:
            ds.documents = prev.documents
            ss.companies[target["key"]] = ds
            ss.active = target["key"]
        else:
            ui.add_company(ds)
        if save:
            try:
                db.save_company(ds)
            except NameConflict as e:
                ui.flash(f"Workspace updated but not saved: {e}", "warning")
        ui.flash(f"Saved manual entries for '{ds.name}'.")
        st.rerun()


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def _documents_tab(db, target):
    ds = target.get("ds") if target["mode"] == "existing" else ui.active_dataset()
    if ds is None:
        st.info("Select an existing company in section 1 to see its uploaded documents.")
        return
    st.markdown(f"**Documents uploaded for {ds.name}**")
    if not ds.documents:
        st.caption("No documents recorded for this company (sample, manual or pre-existing data).")
        return
    df = pd.DataFrame(ds.documents)
    cols = [c for c in ["file_name", "kind", "pages", "summary", "uploaded_at", "stored_path"] if c in df.columns]
    st.dataframe(df[cols].rename(columns={"file_name": "File", "kind": "Type", "pages": "Pages", "summary": "Extraction",
                                          "uploaded_at": "Uploaded", "stored_path": "Stored at"}),
                 width="stretch", hide_index=True)
    idx = st.selectbox("Document", range(len(ds.documents)), format_func=lambda i: ds.documents[i]["file_name"],
                       key="doc_pick")
    path = C.BASE_DIR / ds.documents[idx].get("stored_path", "") if ds.documents[idx].get("stored_path") else None
    c1, c2 = st.columns(2)
    if path and path.exists():
        c1.download_button("Download original", path.read_bytes(), ds.documents[idx]["file_name"], width="stretch")
    if c2.button("Remove document record", width="stretch", key="doc_rm"):
        ds.documents.pop(idx)
        if ds.company_id is not None:
            db.save_company(ds)
        ui.flash("Document record removed. Financial data imported from it is kept; edit or replace it if needed.")
        st.rerun()

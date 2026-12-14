"""One-step import used by the Home screen.

Takes one file (PDF, Excel or CSV), runs the same extraction and safeguards as the
detailed Upload page, and returns a ready dataset plus a plain-English summary. Only
confident matches are used; anything uncertain is left out (never guessed) and reported,
so the user can open the detailed review if something is missing.
"""
from __future__ import annotations

import pandas as pd

import config as C
from modules import pdf_extraction as px
from modules.data_processing import build_dataset_from_mapping
from modules.file_upload import UploadError, extract_long, propose_mapping, read_upload
from modules.validation import validate

KEY_LINES = [("revenue", "Revenue (sales)"), ("net_income", "Net income (profit)"),
             ("total_assets", "Total assets"), ("operating_cash_flow", "Cash from operations")]


def quick_import(file_name: str, data: bytes, meta: dict, progress=None) -> dict:
    """Returns {"ds", "summary": [str], "warnings": [str], "error": str|None, "kind", "doc"}."""
    kind = "pdf" if file_name.lower().endswith(".pdf") else "sheet"
    out = {"ds": None, "summary": [], "warnings": [], "error": None, "kind": kind,
           "doc": {"file_name": file_name, "kind": "PDF annual report" if kind == "pdf" else "Excel/CSV upload",
                   "pages": None, "summary": "", "_bytes": data}}
    try:
        if kind == "pdf":
            ex = px.extract_pdfs([(file_name, data)], fye_month=meta.get("fye_month", 12), progress=progress)
            info = ex.files.get(file_name, {})
            out["doc"]["pages"] = info.get("pages")
            if info.get("errors") and not info.get("pages"):
                out["error"] = "We couldn't open this PDF. It may be damaged or password-protected."
                return out
            for m in ex.messages:
                if "skipped" in m:
                    out["warnings"].append("Some pages are scanned images and the text reader (OCR) isn't installed, "
                                           "so they were skipped.")
                elif "OCR" in m:
                    out["warnings"].append("Some pages were scanned images, so we read them with OCR. "
                                           "Double-check the numbers against the PDF.")
            if any(b.period_kind == "year-to-date" for b in ex.blocks):
                out["warnings"].append("This looks like a quarterly report (10-Q). Its 'six/nine months' columns were "
                                       "skipped. For full-year analysis, upload the annual report (10-K).")
            rows = px.rows_frame(ex)
            if rows.empty:
                out["error"] = ("We couldn't find financial statements in this PDF. Make sure it's an annual report "
                                "or financial statements (not just a presentation), or try the detailed upload.")
                return out
            long_df, mapping, raw = px.to_long(ex, rows, rows)
            skipped = int((rows["Match"] == "Needs confirmation").sum())
            units = sorted({b.unit for b in ex.blocks if b.include})
            out["doc"]["summary"] = f"{sum(1 for b in ex.blocks if b.include)} statement table(s)"
        else:
            sheets = read_upload(file_name, data)
            long_df, _ = extract_long(sheets, meta.get("fye_month", 12))
            mapping = propose_mapping(long_df)
            skipped = int((mapping["confidence"] == "Needs confirmation").sum())
            raw, units = sheets, []
            out["doc"]["summary"] = f"{len(sheets)} sheet(s)"
        if long_df.empty or not mapping["include"].any():
            out["error"] = "We couldn't recognise any line items in this file. Try the detailed upload to match them by hand."
            return out
        ds, errors = build_dataset_from_mapping(long_df, mapping, {**meta, "period_type": meta.get("period_type", "annual")},
                                                raw=raw)
    except UploadError as e:
        out["error"] = str(e)
        return out
    except Exception as e:  # unexpected file content
        out["error"] = f"Something went wrong reading this file ({e}). Try the detailed upload instead."
        return out
    hard = [e for e in errors if not e.startswith("INFO")]
    if ds is None:
        out["error"] = ("The file lists the same item more than once with different numbers, so we need you to pick "
                        "the right one. Use 'Check line by line' to fix it.")
        out["details"] = hard
        return out
    periods = ds.ordered_periods()
    found = [s for s in (C.INCOME_STATEMENT, C.BALANCE_SHEET, C.CASH_FLOW)
             if ds.values.loc[:, C.STATEMENT_FIELDS[s]].notna().any().any()]
    out["ds"] = ds
    out["found"] = found
    out["summary"].append(f"Years found: {', '.join(periods)}")
    out["summary"].append("Statements found: " + (", ".join(found) if found else "none"))
    if units and units != ["dollars"]:
        out["summary"].append(f"Numbers were shown in {', '.join(units)} and have been converted to full dollars.")
    missing = [s for s in (C.INCOME_STATEMENT, C.BALANCE_SHEET, C.CASH_FLOW) if s not in found]
    if missing:
        out["warnings"].append(f"Not found: {', '.join(missing)}. Pages that need it will show 'n/a'.")
    if skipped:
        out["warnings"].append(f"{skipped} line(s) had unclear names and were left out rather than guessed. "
                               f"Use 'Check line by line' if something important is missing.")
    errs = [i for i in validate(ds) if i.severity == "Error"]
    if errs:
        out["warnings"].append(f"{len(errs)} consistency check(s) failed (for example, totals that don't add up). "
                               f"See the Validation section on the Overview.")
    return out


def preview_table(ds) -> pd.DataFrame:
    periods = ds.ordered_periods()
    rows = {label: [ds.get(f, p) for p in periods] for f, label in KEY_LINES}
    return pd.DataFrame(rows, index=periods).T

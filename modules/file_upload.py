"""Reading uploaded Excel / CSV files and extracting line items into a long table
(sheet, row_label, statement, period, value) for user review and mapping.

Supported layouts
* Wide, periods across columns (most common): a header row of years/dates, labels in a text column.
* Wide, periods down rows (transposed): first column holds periods, line items across the top.
* Long / tidy: columns like [line_item, period, value].
Several statements may live on one sheet (section headers such as "Balance Sheet"
are detected and used as context) or on separate worksheets.
"""
from __future__ import annotations

import io
from typing import Optional

import numpy as np
import pandas as pd

import config as C
from modules.data_processing import (Period, detect_statement, map_label, parse_number, parse_period,
                                     refine_date_periods)


class UploadError(Exception):
    pass


def read_upload(file_name: str, data: bytes) -> dict[str, pd.DataFrame]:
    """Return {sheet_name: raw DataFrame (no header inference)}. Original data is kept untouched."""
    name = file_name.lower()
    bio = io.BytesIO(data)
    try:
        if name.endswith(".xlsx") or name.endswith(".xlsm"):
            sheets = pd.read_excel(bio, sheet_name=None, header=None, engine="openpyxl")
        elif name.endswith(".xls"):
            sheets = pd.read_excel(bio, sheet_name=None, header=None, engine="xlrd")
        elif name.endswith(".csv") or name.endswith(".txt"):
            text = data.decode("utf-8-sig", errors="replace")
            sep = ";" if text.count(";") > text.count(",") else ","
            sheets = {"CSV": pd.read_csv(io.StringIO(text), header=None, sep=sep, dtype=object,
                                         skip_blank_lines=False, engine="python")}
        else:
            raise UploadError("Unsupported file type. Upload .xlsx, .xls or .csv.")
    except UploadError:
        raise
    except Exception as e:  # corrupt file, wrong engine, etc.
        raise UploadError(f"Could not read the file: {e}") from e
    sheets = {str(k): v.dropna(how="all").dropna(axis=1, how="all") for k, v in sheets.items()}
    sheets = {k: v for k, v in sheets.items() if not v.empty}
    if not sheets:
        raise UploadError("The file contains no data.")
    return sheets


def _find_header_row(df: pd.DataFrame, fye_month: int, max_scan: int = 20) -> tuple[Optional[int], dict]:
    best_row, best_cols = None, {}
    for i in range(min(max_scan, len(df))):
        cols = {}
        for j, v in enumerate(df.iloc[i].tolist()):
            p = parse_period(v, fye_month)
            if p is not None:
                cols[j] = p
        if len(cols) > len(best_cols):
            best_row, best_cols = i, cols
    return best_row, best_cols


def _find_label_col(df: pd.DataFrame, start_row: int, period_cols: dict) -> int:
    best, best_n = 0, -1
    for j in range(df.shape[1]):
        if j in period_cols:
            continue
        col = df.iloc[start_row:, j]
        n = sum(isinstance(v, str) and pd.isna(parse_number(v)) for v in col)
        if n > best_n:
            best, best_n = j, n
    return best


def _long_tidy(df: pd.DataFrame, sheet: str, fye_month: int) -> Optional[pd.DataFrame]:
    """Detect tidy layout: a header row containing 'period'/'year' and 'value'/'amount' columns."""
    head = [str(x).strip().lower() for x in df.iloc[0].tolist()]
    pcol = next((i for i, h in enumerate(head) if h in ("period", "year", "fiscal year", "fy", "date")), None)
    vcol = next((i for i, h in enumerate(head) if h in ("value", "amount", "usd", "total")), None)
    lcol = next((i for i, h in enumerate(head) if h in ("line item", "line_item", "item", "account",
                                                         "metric", "category", "label", "field")), None)
    if pcol is None or vcol is None or lcol is None:
        return None
    scol = next((i for i, h in enumerate(head) if h in ("statement", "section")), None)
    rows = []
    for r in df.iloc[1:].itertuples(index=False):
        p = parse_period(r[pcol], fye_month)
        if p is None or pd.isna(r[lcol]):
            continue
        stmt = detect_statement(r[scol]) if scol is not None and pd.notna(r[scol]) else detect_statement(sheet)
        rows.append({"sheet": sheet, "row_label": str(r[lcol]).strip(), "statement": stmt, "period": p,
                     "raw_value": r[vcol], "value": parse_number(r[vcol])})
    return pd.DataFrame(rows) if rows else None


def extract_long(sheets: dict[str, pd.DataFrame], fye_month: int = 12) -> tuple[pd.DataFrame, list[str]]:
    """Convert raw sheets into one long table. Returns (long_df, notes)."""
    out, notes = [], []
    for sheet, df in sheets.items():
        df = df.reset_index(drop=True)
        df.columns = range(df.shape[1])
        tidy = _long_tidy(df, sheet, fye_month)
        if tidy is not None:
            out.append(tidy)
            notes.append(f"'{sheet}': long/tidy layout detected ({len(tidy)} values).")
            continue
        hdr, pcols = _find_header_row(df, fye_month)
        transposed = False
        t = df.T.reset_index(drop=True)
        t.columns = range(t.shape[1])
        thdr, tpcols = _find_header_row(t, fye_month)
        if len(tpcols) > len(pcols):
            df, hdr, pcols, transposed = t, thdr, tpcols, True
        if hdr is None or not pcols:
            notes.append(f"'{sheet}': no reporting periods (years, FY labels, quarters or dates) found; sheet skipped.")
            continue
        # classify dated periods (annual vs quarterly)
        plist = list(pcols.values())
        refined, inferred_fye = refine_date_periods(plist)
        pcols = dict(zip(pcols.keys(), refined))
        if inferred_fye and inferred_fye != fye_month:
            notes.append(f"'{sheet}': period end dates suggest a fiscal year ending in month {inferred_fye}.")
        labels = [p.label for p in pcols.values()]
        dups = {l for l in labels if labels.count(l) > 1}
        if dups:
            notes.append(f"'{sheet}': duplicate reporting period column(s) {sorted(dups)} - review before importing.")
        lcol = _find_label_col(df, hdr + 1, pcols)
        context = detect_statement(sheet)
        n = 0
        rows = []
        for i in range(hdr + 1, len(df)):
            label = df.iat[i, lcol]
            if pd.isna(label) or str(label).strip() == "":
                continue
            label = str(label).strip()
            nums = {j: parse_number(df.iat[i, j]) for j in pcols}
            if all(pd.isna(v) for v in nums.values()):
                st = detect_statement(label)
                if st:
                    context = st          # section header row
                continue
            for j, p in pcols.items():
                rows.append({"sheet": sheet, "row_label": label, "statement": context, "period": p,
                             "raw_value": df.iat[i, j], "value": nums[j]})
                n += 1
        if rows:
            out.append(pd.DataFrame(rows))
        notes.append(f"'{sheet}': {'transposed ' if transposed else ''}layout with {len(pcols)} period(s) "
                     f"({', '.join(sorted(set(labels)))}) and {n} values.")
    if not out:
        raise UploadError("No financial values could be extracted. Make sure the file has a row or column of "
                          "reporting periods (e.g. 2021, FY2022, Q1 2023, 12/31/2023).")
    long_df = pd.concat(out, ignore_index=True)
    return long_df, notes


def propose_mapping(long_df: pd.DataFrame) -> pd.DataFrame:
    """One row per distinct (sheet, label) with a suggested field and confidence.
    Exact alias matches are included by default; fuzzy suggestions are NOT included
    until the user confirms them; unknown labels are left unmapped."""
    rows = []
    long_df = long_df.assign(statement=long_df["statement"].fillna(""))
    for (sheet, stmt, label), grp in long_df.groupby(["sheet", "statement", "row_label"], sort=False):
        stmt = stmt or None
        key, conf, score = map_label(label, stmt)
        sample = grp["value"].dropna()
        rows.append({
            "sheet": sheet, "row_label": label, "statement": stmt or "",
            "field": key or "", "confidence": {"exact": "Exact match", "fuzzy": "Needs confirmation",
                                               "none": "Unmapped"}[conf],
            "score": score, "include": conf == "exact",
            "example_value": float(sample.iloc[0]) if not sample.empty else np.nan,
        })
    m = pd.DataFrame(rows)
    # If the same field is suggested by more than one *exact* row with different statements,
    # keep both included - conflicting values are caught later as duplicates.
    return m


def mapping_summary(mapping: pd.DataFrame) -> dict:
    return {
        "exact": int((mapping["confidence"] == "Exact match").sum()),
        "fuzzy": int((mapping["confidence"] == "Needs confirmation").sum()),
        "unmapped": int((mapping["confidence"] == "Unmapped").sum()),
        "unconfirmed_fuzzy": int(((mapping["confidence"] == "Needs confirmation") & ~mapping["include"]).sum()),
    }


def missing_core_fields(mapping: pd.DataFrame) -> list[str]:
    used = set(mapping.loc[mapping["include"], "field"])
    return [C.FIELD_LABELS[f] for f in C.CORE_FIELDS if f not in used]

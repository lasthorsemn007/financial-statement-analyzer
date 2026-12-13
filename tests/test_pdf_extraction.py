"""PDF extraction, OCR, review/correction, merging (adding years / replacing) and exports."""
import io
import math

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

import config as C
from modules import pdf_extraction as px
from modules import report_generation as rg
from modules.data_processing import build_dataset_from_mapping, merge_into
from modules.database import Database
from modules.financial_calculations import compute_metrics
from modules.sample_data import load_sample
from modules.sample_pdf import annual_report_pdf, scanned_copy
from modules.validation import validate

META = {"name": "PDF Co", "fye_month": 12, "period_type": "annual"}


def _build(ex, rows=None, edited=None, meta=META):
    rows = px.rows_frame(ex) if rows is None else rows
    edited = rows if edited is None else edited
    long_df, mapping, raw = px.to_long(ex, edited, rows)
    return build_dataset_from_mapping(long_df, mapping, meta, raw=raw)


@pytest.fixture(scope="module")
def text_pdf():
    return annual_report_pdf()


@pytest.fixture(scope="module")
def text_ex(text_pdf):
    return px.extract_pdfs([("report.pdf", text_pdf)])


def _mini_pdf(lines_by_page):
    """lines_by_page: list of pages; each page a list of (x, y, text, align) tuples."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for page in lines_by_page:
        for x, y, t, align in page:
            c.setFont("Helvetica", 9)
            (c.drawRightString if align == "r" else c.drawString)(x, y, t)
        c.showPage()
    c.save()
    return buf.getvalue()


# ---------------- text-layer extraction ----------------
def test_statements_located_and_classified(text_ex):
    b = {x.id: x for x in text_ex.blocks}
    stmts = [(x.statement, x.basis) for x in text_ex.blocks if x.include]
    assert (C.INCOME_STATEMENT, "title") in stmts
    assert (C.BALANCE_SHEET, "title") in stmts
    assert sum(1 for s, _ in stmts if s == C.CASH_FLOW) == 2          # statement continues onto a second page
    others = [x for x in text_ex.blocks if x.statement == px.OTHER]
    assert len(others) == 2 and not any(x.include for x in others)      # MD&A summary + supplemental table
    assert all(x.unit == "thousands" for x in text_ex.blocks)
    assert text_ex.files["report.pdf"]["scanned_pages"] == []


def test_multiple_tables_on_one_page(text_ex):
    page6 = [x for x in text_ex.blocks if 6 in x.pages]
    assert len(page6) == 2


def test_values_match_source_figures(text_ex):
    ds, errors = _build(text_ex)
    assert ds is not None, errors
    mr = compute_metrics(ds)
    assert ds.get("revenue", "FY2025") == 9_000_000           # printed 9,000 in thousands
    assert mr.get("ebitda", "FY2025") == 1_260_000
    assert mr.get("ebitda", "FY2023") == 930_000
    assert ds.get("capex", "FY2025") == 300_000               # printed (300) -> stored as positive spend
    assert ds.get("investing_cash_flow", "FY2025") == -300_000  # sign preserved for flows
    assert ds.get("financing_cash_flow", "FY2024") == -305_000  # from the continuation page
    assert ds.get("total_assets", "FY2025") == 4_044_000
    assert math.isnan(ds.get("total_assets", "FY2023"))      # balance sheet shows two years only
    assert [i for i in validate(ds) if i.severity == "Error"] == []


def test_duplicates_from_summary_tables_excluded(text_ex):
    rows = px.rows_frame(text_ex)
    rev = rows[rows["Standard field"] == "Revenue"]
    assert rev["Include"].sum() == 1
    assert (rows.loc[rows["Include"], "Statement"] != px.OTHER).all()


def test_opex_total_preferred_and_restated(text_ex):
    ds, _ = _build(text_ex)
    assert ds.get("operating_expenses", "FY2025") == 2_340_000       # total opex less D&A
    assert ds.source("operating_expenses", "FY2025") == C.SRC_CALCULATED


def test_dash_is_flagged_not_zero(text_ex):
    rows = px.rows_frame(text_ex)
    r = rows[rows["Label in PDF"].str.startswith("Other income")].iloc[0]
    assert pd.isna(r["FY2025"]) and "Dash printed" in r["Flags"]


def test_provenance_traces_to_page(text_ex):
    ds, _ = _build(text_ex)
    note = ds.provenance[("FY2025", "revenue")]
    assert "page 3" in note and "9,000" in note and "thousands" in note
    assert ds.source("revenue", "FY2025") == C.SRC_PDF
    assert any(k.startswith("PDF extract") for k in ds.raw)


# ---------------- review / correction ----------------
def test_user_corrections_are_tagged(text_ex):
    rows = px.rows_frame(text_ex)
    edited = rows.copy()
    i = edited.index[(edited["Standard field"] == "Revenue") & edited["Include"]][0]
    edited.at[i, "FY2025"] = 9_100_000
    j = edited.index[edited["Standard field"] == "Inventory"][0]
    edited.at[j, "Include"] = False                                # remove a row
    ds, _ = _build(text_ex, rows, edited)
    assert ds.get("revenue", "FY2025") == 9_100_000
    assert ds.source("revenue", "FY2025") == C.SRC_USER
    assert "corrected by user" in ds.provenance[("FY2025", "revenue")]
    assert math.isnan(ds.get("inventory", "FY2025"))


def test_change_category_and_units(text_pdf):
    ex = px.extract_pdfs([("r.pdf", text_pdf)])
    bf = px.blocks_frame(ex)
    bs = bf.index[bf["Statement"] == C.BALANCE_SHEET][0]
    bf.at[bs, "Units"] = "millions"
    assert px.apply_block_edits(ex, bf) == []
    rows = px.rows_frame(ex)
    cash = rows[rows["Standard field"] == "Cash & Cash Equivalents"].iloc[0]
    assert cash["FY2025"] == 699_000_000
    # re-categorise a line
    rows.loc[rows["Label in PDF"] == "Property and equipment, net", ["Standard field", "Include"]] = ["", False]
    bad = bf.copy()
    bad.at[bs, "Columns (fiscal periods)"] = "FY2025"                 # wrong count -> rejected
    assert px.apply_block_edits(ex, bad)


def test_correct_fiscal_years(text_pdf):
    ex = px.extract_pdfs([("r.pdf", text_pdf)])
    bf = px.blocks_frame(ex)
    bs = bf.index[bf["Statement"] == C.BALANCE_SHEET][0]
    bf.at[bs, "Columns (fiscal periods)"] = "FY2026, FY2025"
    assert px.apply_block_edits(ex, bf) == []
    assert "FY2026" in px.included_periods(ex)


def test_conflicting_duplicates_stop_build(text_ex):
    rows = px.rows_frame(text_ex)
    dup = rows.index[rows["Label in PDF"] == "Selling, general and administrative"][0]
    rows.at[dup, "Include"] = True                     # both opex rows now included with different values
    ds, errors = _build(text_ex, rows, rows)
    assert ds is None and any("conflicting" in e for e in errors)


# ---------------- OCR ----------------
@pytest.mark.skipif(not px.ocr_status()[0], reason="Tesseract not installed")
def test_scanned_pdf_ocr_matches_text(text_pdf, text_ex):
    scan = scanned_copy(text_pdf)
    ex = px.extract_pdfs([("scan.pdf", scan)])
    info = ex.files["scan.pdf"]
    assert info["text_pages"] == 0 and len(info["ocr_pages"]) == 6
    assert all(b.method == "ocr" for b in ex.blocks)
    ds_o, err = _build(ex)
    ds_t, _ = _build(text_ex)
    assert ds_o is not None, err
    for f in ("revenue", "net_income", "total_assets", "operating_cash_flow", "capex"):
        assert ds_o.get(f, "FY2025") == ds_t.get(f, "FY2025"), f
    assert ds_o.source("revenue", "FY2025") == C.SRC_OCR


def test_scanned_pdf_without_ocr_is_reported(text_pdf):
    ex = px.extract_pdfs([("scan.pdf", scanned_copy(text_pdf))], use_ocr=False)
    assert ex.rows == []
    assert ex.files["scan.pdf"]["scanned_pages"] == [1, 2, 3, 4, 5, 6]
    assert any("skipped" in m for m in ex.messages)


def test_ocr_digit_cleanup():
    assert px._clean_token("1,2O4", True) == "1,204"
    assert px._clean_token("(3S0)", True) == "(350)"
    assert px._clean_token("1,2O4", False) == "1,2O4"


# ---------------- layouts, units, periods, errors ----------------
def test_millions_dates_header_and_da_from_cash_flow():
    p1 = [(72, 700, "CONSOLIDATED STATEMENTS OF INCOME", "l"), (72, 686, "(in millions)", "l"),
          (430, 660, "June 30, 2025", "r"), (530, 660, "June 30, 2024", "r"),
          (72, 640, "Total revenue", "l"), (430, 640, "1,250.5", "r"), (530, 640, "1,100.0", "r"),
          (72, 626, "Cost of revenue", "l"), (430, 626, "750.0", "r"), (530, 626, "700.0", "r"),
          (72, 612, "Operating income", "l"), (430, 612, "200.0", "r"), (530, 612, "150.0", "r"),
          (72, 598, "Net income", "l"), (430, 598, "120.0", "r"), (530, 598, "(10.0)", "r")]
    p2 = [(72, 700, "CONSOLIDATED STATEMENTS OF CASH FLOWS", "l"), (72, 686, "(in millions)", "l"),
          (430, 660, "2025", "r"), (530, 660, "2024", "r"),
          (72, 640, "Net income", "l"), (430, 640, "120.0", "r"), (530, 640, "(10.0)", "r"),
          (72, 626, "Depreciation and amortization", "l"), (430, 626, "40.0", "r"), (530, 626, "38.0", "r")]
    ex = px.extract_pdfs([("m.pdf", _mini_pdf([p1, p2]))], fye_month=6)
    assert all(b.unit == "millions" for b in ex.blocks)
    ds, err = _build(ex, meta={**META, "fye_month": 6})
    assert ds.get("revenue", "FY2025") == 1_250_500_000
    assert ds.get("net_income", "FY2024") == -10_000_000          # parentheses -> negative
    assert ds.get("depreciation_amortization", "FY2025") == 40_000_000
    assert ds.source("depreciation_amortization", "FY2025") == C.SRC_CALCULATED   # taken from the CF statement
    assert compute_metrics(ds).get("ebitda", "FY2025") == 240_000_000


def test_units_not_stated_flagged():
    p = [(72, 700, "BALANCE SHEETS", "l"), (430, 660, "2025", "r"), (530, 660, "2024", "r"),
         (72, 640, "Total assets", "l"), (430, 640, "5,000", "r"), (530, 640, "4,000", "r")]
    ex = px.extract_pdfs([("u.pdf", _mini_pdf([p]))])
    b = ex.blocks[0]
    assert b.unit == "dollars" and "not stated" in b.unit_basis
    assert any("Units not stated" in n for n in b.notes)


def test_quarterly_and_ytd_columns():
    p = [(72, 700, "CONDENSED STATEMENTS OF OPERATIONS (in thousands)", "l"),
         (430, 672, "Three Months Ended March 31,", "r"),
         (430, 660, "2025", "r"), (530, 660, "2024", "r"),
         (72, 640, "Revenue", "l"), (430, 640, "500", "r"), (530, 640, "450", "r")]
    ex = px.extract_pdfs([("q.pdf", _mini_pdf([p]))], fye_month=12)
    b = ex.blocks[0]
    assert b.period_kind == "quarterly" and [c.label for c in b.columns] == ["FY2025 Q1", "FY2024 Q1"]
    ds, _ = _build(ex, meta={**META, "period_type": "quarterly"})
    assert compute_metrics(ds).get("revenue_growth", "FY2025 Q1") == pytest.approx(500 / 450 * 100 - 100)
    p2 = [(72, 700, "STATEMENTS OF OPERATIONS (in thousands)", "l"), (430, 672, "Nine Months Ended September 30,", "r"),
          (430, 660, "2025", "r"), (530, 660, "2024", "r"), (72, 640, "Revenue", "l"), (430, 640, "1,500", "r"),
          (530, 640, "1,400", "r")]
    ex2 = px.extract_pdfs([("ytd.pdf", _mini_pdf([p2]))])
    assert ex2.blocks[0].period_kind == "year-to-date" and not ex2.blocks[0].include


def test_prose_with_years_is_not_a_table():
    p = [(72, 700, "In 2025 we expanded into two new regions, compared with 2024 when growth slowed.", "l")]
    ex = px.extract_pdfs([("prose.pdf", _mini_pdf([p]))])
    assert ex.rows == [] and ex.blocks == []
    assert any("No financial tables" in m for m in ex.messages)


def test_corrupted_pdf_handled():
    ex = px.extract_pdfs([("broken.pdf", b"%PDF-1.4 garbage")])
    assert ex.files["broken.pdf"]["errors"]
    assert ex.rows == []


def test_missing_metric_left_blank(text_ex):
    ds, _ = _build(text_ex)
    assert math.isnan(ds.get("short_term_debt", "FY2023"))
    assert "Missing" in compute_metrics(ds).reason("current_ratio", "FY2023")


# ---------------- exports ----------------
def test_statement_exports(text_ex):
    ds, _ = _build(text_ex)
    wb = load_workbook(io.BytesIO(rg.statements_xlsx(ds)))
    assert wb.sheetnames[:3] == ["Income Statement", "Balance Sheet", "Cash Flow Statement"]
    assert "Source Trace" in wb.sheetnames
    for stmt in (C.INCOME_STATEMENT, C.BALANCE_SHEET, C.CASH_FLOW):
        df = pd.read_csv(io.BytesIO(rg.statement_csv(ds, stmt)))
        assert list(df["Line item"]) == [C.FIELD_LABELS[f] for f in C.STATEMENT_FIELDS[stmt]]
    is_df = pd.read_csv(io.BytesIO(rg.statement_csv(ds, C.INCOME_STATEMENT)))
    assert is_df.set_index("Line item").at["Revenue", "FY2025"] == 9_000_000


# ---------------- integration: adding years, replacing, multiple companies ----------------
def test_add_years_without_overwriting(text_ex):
    pdf_ds, _ = _build(text_ex)
    sample = load_sample("A")              # FY2021-FY2025 in exact dollars
    merged, rep = merge_into(pdf_ds, sample, "add")
    assert rep["new_periods"] == ["FY2021", "FY2022"]
    assert merged.ordered_periods() == ["FY2021", "FY2022", "FY2023", "FY2024", "FY2025"]
    assert merged.get("cash", "FY2025") == 699_000                    # PDF value kept (sample: 699,062)
    assert merged.get("cash", "FY2023") == sample.get("cash", "FY2023")  # blank filled
    assert rep["conflicts"]                                            # differences reported, not applied
    mr = compute_metrics(merged)
    assert mr.get("ebitda", "FY2021") == 700_000 and mr.get("ebitda", "FY2025") == 1_260_000
    assert not math.isnan(mr.get("revenue_growth", "FY2023"))          # growth now spans the added years


def test_replace_mode_overwrites(text_ex):
    pdf_ds, _ = _build(text_ex)
    sample = load_sample("A")
    merged, rep = merge_into(pdf_ds, sample, "replace")
    assert merged.get("cash", "FY2025") == 699_062
    assert rep["replaced"]


def test_merge_rejects_period_mismatch(text_ex):
    pdf_ds, _ = _build(text_ex)
    q = pdf_ds.copy()
    q.period_type = "quarterly"
    with pytest.raises(ValueError):
        merge_into(pdf_ds, q)


def test_multiple_companies_isolated_in_database(text_ex, tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'x.db'}")
    a, _ = _build(text_ex, meta={**META, "name": "Alpha (PDF)"})
    a.documents = [{"file_name": "report.pdf", "kind": "PDF annual report", "pages": 6, "summary": "", "stored_path": "",
                    "uploaded_at": "2026-01-01"}]
    b = load_sample("B")
    ida, idb = db.save_company(a), db.save_company(b)
    la = db.load_company(ida)
    assert la.provenance[("FY2025", "revenue")].startswith("report.pdf")
    assert la.documents[0]["file_name"] == "report.pdf"
    assert db.load_company(idb).documents == []
    merged, _ = merge_into(la, load_sample("A"), "add")
    db.save_company(merged)
    assert db.load_company(ida).ordered_periods()[0] == "FY2021"
    assert db.load_company(idb).get("revenue", "FY2025") == 8_400_000


def test_old_database_is_migrated(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE financial_values (id INTEGER PRIMARY KEY, company_id INTEGER, period VARCHAR(30), "
                "field VARCHAR(60), value FLOAT, source VARCHAR(30))")
    con.commit()
    con.close()
    Database(f"sqlite:///{path}")
    cols = [r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(financial_values)")]
    assert "provenance" in cols

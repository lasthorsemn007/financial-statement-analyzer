"""Upload / extraction tests across different spreadsheet layouts."""
import io

import numpy as np
import pandas as pd
import pytest

import config as C
from modules.data_processing import build_dataset_from_mapping
from modules.file_upload import UploadError, extract_long, propose_mapping, read_upload
from modules.financial_calculations import compute_metrics
from modules.sample_data import write_sample_files
from modules.validation import validate

META = {"name": "Upload Co", "fye_month": 12, "period_type": "annual"}


def _build(name, data, meta=META, confirm_all=False):
    sheets = read_upload(name, data)
    long_df, notes = extract_long(sheets, meta.get("fye_month", 12))
    m = propose_mapping(long_df)
    if confirm_all:
        m["include"] = m["field"] != ""
    ds, errors = build_dataset_from_mapping(long_df, m, meta, raw=sheets)
    return ds, errors, m, notes


@pytest.fixture(scope="module")
def sample_files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sample")
    return {p.name: p for p in write_sample_files(folder)}


def test_sample_xlsx_upload_reproduces_sample(sample_files):
    p = sample_files["meridian_ridge_fictional.xlsx"]
    ds, errors, m, _ = _build(p.name, p.read_bytes())
    assert not [e for e in errors if not e.startswith("INFO")]
    assert (m["confidence"] == "Exact match").all(), m[m["confidence"] != "Exact match"]
    mr = compute_metrics(ds)
    assert mr.get("ebitda", "FY2021") == 700_000 and mr.get("ebitda", "FY2025") == 1_260_000
    assert ds.get("cf_net_income", "FY2023") == ds.get("net_income", "FY2023")
    assert [i for i in validate(ds) if i.severity == "Error"] == []
    assert set(ds.raw) == {"About", "Income Statement", "Balance Sheet", "Cash Flow"}
    assert ds.source("revenue", "FY2021") == C.SRC_REPORTED


def test_sample_csv_upload(sample_files):
    p = sample_files["meridian_ridge_fictional.csv"]
    ds, errors, m, _ = _build(p.name, p.read_bytes())
    assert ds is not None
    assert compute_metrics(ds).get("free_cash_flow", "FY2025") == 469_000


def test_messy_csv_negative_expenses_and_aliases():
    csv = """Acme Widgets - Profit & Loss,,,
USD,,,
Line item,FY2022,FY2023,FY2024
Net Sales,"1,000,000","1,100,000","1,250,000"
Cost of sales,"(600,000)","(650,000)","(720,000)"
SG&A,"(200,000)","(210,000)","(230,000)"
Depreciation,"(50,000)","(55,000)","(60,000)"
Operating profit,"150,000","185,000","240,000"
Interest expense,(10000),(9000),(8000)
Income tax expense,(35000),(44000),(58000)
Net income,"105,000","132,000","174,000"
"""
    ds, errors, m, _ = _build("acme.csv", csv.encode())
    assert ds.get("cogs", "FY2022") == 600_000           # converted to positive magnitude
    assert any("negatives" in msg for msg in ds.processing_log)
    assert ds.get("gross_profit", "FY2024") == 530_000
    assert ds.source("gross_profit", "FY2024") == C.SRC_CALCULATED
    assert compute_metrics(ds).get("ebitda", "FY2024") == 300_000
    assert np.isnan(ds.get("cash", "FY2024"))           # not provided -> NaN, never zero


def test_transposed_layout():
    df = pd.DataFrame({"Year": [2022, 2023], "Revenue": [500, 600], "COGS": [300, 350],
                       "Operating Income": [80, 100], "D&A": [20, 25]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    ds, errors, *_ = _build("t.xlsx", buf.getvalue())
    assert ds.get("revenue", "FY2023") == 600
    assert compute_metrics(ds).get("ebitda", "FY2023") == 125


def test_tidy_long_layout():
    csv = "line_item,period,value\nRevenue,2023,100\nRevenue,2024,130\nNet income,2023,10\nNet income,2024,12\n"
    ds, *_ = _build("long.csv", csv.encode())
    assert compute_metrics(ds).get("revenue_growth", "FY2024") == pytest.approx(30.0)


def test_single_sheet_with_sections_maps_cash_flow_twins():
    csv = """Item,2023,2024
Income Statement,,
Revenue,1000,1200
Net income,100,120
Cash Flow Statement,,
Net income,100,120
Depreciation and amortization,30,35
Net cash provided by operating activities,140,160
Capital expenditures,-40,-50
"""
    ds, errors, m, _ = _build("s.csv", csv.encode())
    assert ds.get("cf_net_income", "FY2024") == 120
    assert ds.get("capex", "FY2024") == 50
    assert ds.get("free_cash_flow", "FY2024") == 110


def test_uncertain_mapping_excluded_until_confirmed():
    csv = "Item,2023,2024\nRevenues from services,100,120\nCost of goods,60,70\n"
    ds, errors, m, _ = _build("u.csv", csv.encode())
    row = m[m["row_label"] == "Revenues from services"].iloc[0]
    assert row["confidence"] != "Exact match" and not row["include"]
    if ds is not None:
        assert np.isnan(ds.get("revenue", "FY2024"))
    ds2, *_ = _build("u.csv", csv.encode(), confirm_all=True)
    if m.loc[m["row_label"] == "Revenues from services", "field"].iloc[0] == "revenue":
        assert ds2.get("revenue", "FY2024") == 120


def test_conflicting_duplicates_block_build():
    csv = "Item,2023\nRevenue,100\nTotal revenue,110\n"
    ds, errors, *_ = _build("d.csv", csv.encode())
    assert ds is None and any("conflicting" in e for e in errors)


def test_identical_duplicates_counted_once():
    csv = "Item,2023\nRevenue,100\nTotal revenue,100\n"
    ds, errors, *_ = _build("d2.csv", csv.encode())
    assert ds.get("revenue", "FY2023") == 100


def test_opex_including_da_restated():
    csv = "Item,2023\nRevenue,1000\nCOGS,600\nOperating expenses,250\nD&A,50\nOperating income,150\n"
    ds, *_ = _build("o.csv", csv.encode())
    assert ds.get("operating_expenses", "FY2023") == 200
    assert ds.source("operating_expenses", "FY2023") == C.SRC_CALCULATED
    assert compute_metrics(ds).get("ebitda", "FY2023") == 200


def test_quarterly_growth_uses_same_quarter_prior_year():
    csv = "Item,Q1 2023,Q2 2023,Q1 2024,Q2 2024\nRevenue,100,110,120,99\n"
    ds, *_ = _build("q.csv", csv.encode(), meta={**META, "period_type": "quarterly"})
    mr = compute_metrics(ds)
    assert mr.get("revenue_growth", "FY2024 Q1") == pytest.approx(20.0)
    assert mr.get("revenue_growth", "FY2024 Q2") == pytest.approx(-10.0)
    assert np.isnan(mr.get("revenue_growth", "FY2023 Q2"))      # never sequential quarter


def test_mixed_annual_quarterly_only_selected_imported():
    csv = "Item,2023,Q1 2024\nRevenue,400,110\n"
    ds, errors, *_ = _build("mix.csv", csv.encode())
    assert ds.ordered_periods() == ["FY2023"]
    assert any("quarterly" in e for e in errors)


def test_fiscal_year_end_dates():
    df = pd.DataFrame([["Revenue", 100, 120], ["Net income", 10, 12]],
                      columns=["Item", pd.Timestamp("2023-06-30"), pd.Timestamp("2024-06-30")])
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    sheets = read_upload("f.xlsx", buf.getvalue())
    long_df, notes = extract_long(sheets, 12)
    assert any("month 6" in n for n in notes)
    assert {p.label for p in long_df["period"]} == {"FY2023", "FY2024"}


def test_unreadable_files():
    with pytest.raises(UploadError):
        read_upload("x.pdf", b"%PDF")
    with pytest.raises(UploadError):
        sheets = read_upload("x.csv", b"just,text\nno,numbers\n")
        extract_long(sheets)

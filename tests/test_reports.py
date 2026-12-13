"""Report export, comparison and database tests."""
import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from modules import report_generation as rg
from modules.company_comparison import common_periods, comparability_notes, comparison_table
from modules.database import Database, NameConflict
from modules.financial_calculations import compute_metrics
from modules.sample_data import load_sample


@pytest.fixture(scope="module")
def content():
    a, b = load_sample("A"), load_sample("B")
    return rg.build_content(a, a.ordered_periods(), peers=[b]), b


def test_pdf_export(content):
    c, _ = content
    pdf = rg.to_pdf(c)
    assert pdf[:4] == b"%PDF" and len(pdf) > 50_000


def test_excel_export_has_required_sheets(content):
    c, b = content
    wb = load_workbook(io.BytesIO(rg.to_excel(c, [b])))
    required = {"Financial Summary", "Standardized Data", "Income Statement Analysis", "Balance Sheet Analysis",
                "Cash Flow Analysis", "Financial Ratios", "EBITDA Adjustments", "Company Comparison"}
    assert required <= set(wb.sheetnames)
    assert any(s.startswith("Original") for s in wb.sheetnames)
    ws = wb["Financial Summary"]
    vals = [c.value for row in ws.iter_rows() for c in row]
    assert 1_260_000 in vals and 700_000 in vals


def test_csv_exports(content):
    c, _ = content
    ds, mr, periods = c["ds"], c["mr"], c["periods"]
    m = pd.read_csv(io.BytesIO(rg.metrics_csv(mr, periods)), index_col=0)
    assert m.loc["ebitda", "FY2025"] == 1_260_000
    s = pd.read_csv(io.BytesIO(rg.standardized_csv(ds, periods)))
    assert set(s["source"]) >= {"Fictional sample"}
    h = pd.read_csv(io.BytesIO(rg.summary_csv(mr, periods)), index_col=0)
    assert h.loc["Revenue", "FY2021"] == 5_000_000


def test_report_text_supported_by_data(content):
    c, _ = content
    assert "EBITDA improved from $700,000 to $1.26 million" in c["obs"]["summary"]
    b = load_sample("B")
    cb = rg.build_content(b, b.ordered_periods())
    assert "increased alongside revenue" not in cb["obs"]["summary"]   # B's gross profit fell in later years
    assert "contracted" in cb["obs"]["summary"]


def test_comparison_accuracy():
    a, b = load_sample("A"), load_sample("B")
    periods = common_periods([a, b])
    assert periods == a.ordered_periods()
    t, missing = comparison_table([a, b], "FY2025")
    assert t.at["revenue", a.name] == 9_000_000 and t.at["revenue", b.name] == 8_400_000
    assert t.at["ebitda_margin", b.name] == pytest.approx(790_000 / 8_400_000 * 100)
    notes = comparability_notes([a, b], periods)
    assert any(n["Type"] == "Fiscal year end" for n in notes)


def test_database_roundtrip_and_isolation():
    db = Database("sqlite:///:memory:")
    a, b = load_sample("A"), load_sample("B")
    ida, idb = db.save_company(a), db.save_company(b)
    assert ida != idb
    la = db.load_company(ida)
    assert la.get("revenue", "FY2025") == 9_000_000
    assert la.source("revenue", "FY2025") == "Fictional sample"
    assert len(la.adjustments) == 3
    assert compute_metrics(la).get("ebitda", "FY2021") == 700_000
    # update A only
    la.values.at["FY2025", "revenue"] = 9_500_000.0
    db.save_company(la)
    assert db.load_company(ida).get("revenue", "FY2025") == 9_500_000
    assert db.load_company(idb).get("revenue", "FY2025") == 8_400_000        # untouched
    # new company with a duplicate name is refused unless explicitly replacing
    dup = load_sample("B")
    with pytest.raises(NameConflict):
        db.save_company(dup)
    # analyses and report records
    mr = compute_metrics(la)
    aid = db.save_analysis(ida, la.ordered_periods(), mr.values, ["obs"], [{"x": 1}], "first")
    assert db.load_analysis(aid)["metrics"].loc["ebitda", "FY2021"] == 700_000
    db.record_report(ida, "PDF", "x.pdf", ["FY2025"])
    assert len(db.list_reports(ida)) == 1
    assert len(db.list_companies()) == 2
    db.delete_company(idb)
    assert len(db.list_companies()) == 1

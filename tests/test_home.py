"""Home screen: one-step import and the options hub."""
from pathlib import Path

import config as C
from modules.quick_import import preview_table, quick_import
from modules.sample_data import write_sample_files
from modules.sample_pdf import annual_report_pdf

META = {"name": "Quick Co", "fye_month": 12, "currency": "USD", "industry": "", "period_type": "annual"}


def test_quick_import_pdf():
    r = quick_import("report.pdf", annual_report_pdf(), META)
    assert r["error"] is None
    ds = r["ds"]
    assert ds.get("revenue", "FY2025") == 9_000_000
    assert set(r["found"]) == {C.INCOME_STATEMENT, C.BALANCE_SHEET, C.CASH_FLOW}
    assert any("thousands" in s for s in r["summary"])
    assert preview_table(ds).loc["Revenue (sales)", "FY2025"] == 9_000_000


def test_quick_import_excel_and_csv(tmp_path):
    files = {p.name: p for p in write_sample_files(tmp_path)}
    for name in ("meridian_ridge_fictional.xlsx", "meridian_ridge_fictional.csv"):
        r = quick_import(name, files[name].read_bytes(), META)
        assert r["error"] is None, r["error"]
        assert r["ds"].get("revenue", "FY2021") == 5_000_000


def test_quick_import_bad_files():
    r = quick_import("broken.pdf", b"%PDF-1.4 nonsense", META)
    assert r["error"] and r["ds"] is None
    r = quick_import("notes.csv", b"hello,world\nno,numbers\n", META)
    assert r["error"]


def test_quick_import_conflict_sends_to_review():
    r = quick_import("d.csv", b"Item,2023\nRevenue,100\nTotal revenue,110\n", META)
    assert r["ds"] is None and "pick" in r["error"]


def test_home_and_hub_render(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(C, "DATABASE_URL", f"sqlite:///{tmp_path / 'h.db'}")
    at = AppTest.from_file(str(Path(C.BASE_DIR) / "app.py"), default_timeout=60).run()
    assert not at.exception and not at.error
    assert any("finances in minutes" in m.value for m in at.markdown)       # upload start screen
    at.button(key="home_sample").click().run()
    assert not at.exception
    assert any("is ready" in m.value for m in at.markdown)                  # options hub
    at.button(key="open_risk").click().run()
    assert not at.exception and at.session_state["page"] == "risk"

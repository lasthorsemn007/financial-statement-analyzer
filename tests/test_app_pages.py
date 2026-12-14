"""Headless UI smoke test: loads the sample companies and renders every page with
Streamlit's AppTest, failing on any exception or error message."""
from pathlib import Path

import pytest

import config as C

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture()
def app(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(C, "DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    at.sidebar.button(key="load_samples").click().run()
    assert not at.exception
    return at


def test_every_page_renders(app):
    at = app
    for key in C.PAGES:
        at.sidebar.button(key=f"nav_{key}").click().run()
        assert not at.exception, (key, at.exception)
        assert not at.error, (key, [e.value for e in at.error])
        if key == "statements":
            for sub in C.STATEMENT_SUBNAV:
                at.sidebar.button(key=f"nav_sub_{sub}").click().run()
                assert not at.exception, (sub, at.exception)


def test_navigation_groups():
    assert [g for g, _ in C.NAV_GROUPS] == ["Start", "Data", "Analysis", "Reporting"]
    assert C.PAGES["home"] == "Home" and "upload" in C.PAGES and set(C.NAV_ICONS) == set(C.PAGES)


def test_upload_page_without_companies(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(C, "DATABASE_URL", f"sqlite:///{tmp_path / 'e.db'}")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.button(key="nav_upload").click().run()
    assert not at.exception and not at.error


def test_switch_company_and_periods(app):
    at = app
    at.sidebar.selectbox[0].set_value("Alder Point Logistics (Fictional Sample)").run()
    assert not at.exception
    sl = at.sidebar.select_slider[0]
    sl.set_range("FY2023", "FY2025").run()
    assert not at.exception
    at.sidebar.button(key="nav_risk").click().run()   # risk page on the narrowed range
    assert not at.exception

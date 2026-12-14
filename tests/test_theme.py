"""Appearance: themes, phone/desktop layout, sparklines, themed tables and charts."""
import re
from pathlib import Path

import config as C
from modules import theme


def test_both_palettes_complete():
    assert set(theme.PALETTES["light"]) == set(theme.PALETTES["dark"])
    for p in theme.PALETTES.values():
        assert len(p["series"]) == 6
        assert all(re.fullmatch(r"#[0-9A-Fa-f]{6}", p[k]) for k in ("bg", "surface", "text", "good", "bad"))


def test_config_defines_light_and_dark_themes():
    text = (Path(C.BASE_DIR) / ".streamlit" / "config.toml").read_text()
    assert "[theme.light]" in text and "[theme.dark]" in text


def test_sparkline_svg():
    from modules.ui import sparkline
    svg = sparkline([1, 2, 3, 2.5, 4])
    assert svg.startswith("<svg") and "path" in svg
    assert sparkline([1]) == "" and sparkline([None, float("nan")]) == ""


def test_layout_override(monkeypatch):
    import streamlit as st
    monkeypatch.setattr(st, "session_state", {"layout_choice": "Phone"})
    assert theme.layout() == "mobile"
    monkeypatch.setattr(st, "session_state", {"layout_choice": "Desktop"})
    assert theme.layout() == "desktop"


def test_charts_follow_theme():
    from modules import visualizations as viz
    from modules.financial_calculations import compute_metrics
    from modules.sample_data import load_sample
    ds = load_sample("A")
    fig = viz.bars(compute_metrics(ds), ["revenue", "ebitda"], ds.ordered_periods(), "t")
    assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert fig.data[0].marker.color == theme.PALETTES["light"]["series"][0]


def test_dark_and_phone_pages_render(tmp_path, monkeypatch):
    """Every page renders in the phone layout too."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(C, "DATABASE_URL", f"sqlite:///{tmp_path / 't.db'}")
    app = str(Path(C.BASE_DIR) / "app.py")
    at = AppTest.from_file(app, default_timeout=60)
    at.session_state["layout_choice"] = "Phone"
    at.run()
    assert not at.exception
    at.button(key="load_samples").click().run()
    assert not at.exception
    for key in C.PAGES:
        at.session_state["page"] = key
        at.run()
        assert not at.exception, (key, at.exception)
        assert not at.error, (key, [e.value for e in at.error])

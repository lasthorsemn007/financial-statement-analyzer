"""Shared Streamlit UI helpers: styling, KPI cards, tables with source highlighting,
session-state access."""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

import config as C
from modules.formatting import by_unit, money, pct

CSS = f"""
<style>
:root {{ --navy: {C.COLORS['navy']}; --slate: {C.COLORS['slate']}; --line: {C.COLORS['grid']}; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1400px; }}
h1, h2, h3 {{ color: var(--navy); letter-spacing: -0.01em; }}
h1 {{ font-size: 1.75rem !important; font-weight: 700 !important; }}
h2 {{ font-size: 1.25rem !important; }}
h3 {{ font-size: 1.05rem !important; }}
section[data-testid="stSidebar"] {{ background: #F4F6F9; border-right: 1px solid var(--line); }}
section[data-testid="stSidebar"] .app-brand {{ font-weight: 800; letter-spacing: .06em; font-size: .92rem;
    color: var(--navy); border-bottom: 2px solid var(--navy); padding-bottom: .45rem; margin-bottom: .6rem; }}
.kpi {{ border: 1px solid var(--line); border-radius: 6px; padding: .7rem .9rem; background: #fff; height: 100%; }}
.kpi .lbl {{ font-size: .72rem; text-transform: uppercase; letter-spacing: .05em; color: var(--slate); }}
.kpi .val {{ font-size: 1.35rem; font-weight: 700; color: #1E2A38; margin-top: .15rem; font-variant-numeric: tabular-nums; }}
.kpi .sub {{ font-size: .76rem; color: var(--slate); margin-top: .1rem; }}
.kpi .pos {{ color: {C.COLORS['green']}; }} .kpi .neg {{ color: {C.COLORS['red']}; }}
.page-sub {{ color: var(--slate); font-size: .9rem; margin-top: -.6rem; margin-bottom: 1rem; }}
.badge {{ display:inline-block; padding: .08rem .5rem; border-radius: 3px; font-size: .72rem; font-weight: 600;
    letter-spacing: .03em; margin-right: .35rem; vertical-align: middle; }}
.badge-sample {{ background: #FCEDEA; color: {C.COLORS['red']}; border: 1px solid #F2C9C2; }}
.badge-info {{ background: #EAF0F7; color: var(--navy); border: 1px solid #C9D6E6; }}
.legend-chip {{ display:inline-block; width: .8rem; height: .8rem; border-radius: 2px; vertical-align: -1px;
    margin: 0 .25rem 0 .8rem; border: 1px solid #ccd; }}
.obs li {{ margin-bottom: .35rem; }}
section[data-testid="stSidebar"] .nav-group {{ font-size: .68rem; font-weight: 700; letter-spacing: .09em;
    text-transform: uppercase; color: var(--slate); margin: .9rem 0 .15rem .1rem; }}
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{ gap: .3rem; }}
section[data-testid="stSidebar"] .stButton button {{ justify-content: flex-start; text-align: left; min-height: 2rem;
    padding: .2rem .6rem; }}
section[data-testid="stSidebar"] .stButton button > div {{ justify-content: flex-start; width: 100%; }}
section[data-testid="stSidebar"] .stButton button p {{ text-align: left; }}
div[data-testid="stMetric"] {{ border: 1px solid var(--line); border-radius: 6px; padding: .5rem .8rem; }}
</style>
"""

SOURCE_BG = {C.SRC_CALCULATED: "#EAF2FB", C.SRC_USER: "#FFF6E0", C.SRC_REPORTED: "", C.SRC_SAMPLE: "",
             C.SRC_PDF: "", C.SRC_OCR: "#F3E8F8"}


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "", ds=None):
    st.markdown(f"# {title}")
    badges = ""
    if ds is not None and ds.is_sample:
        badges += '<span class="badge badge-sample">FICTIONAL SAMPLE DATA</span>'
    if subtitle or badges:
        st.markdown(f'<div class="page-sub">{badges}{html.escape(subtitle)}</div>', unsafe_allow_html=True)


def kpi(label: str, value: str, sub: str = "", tone: str = ""):
    cls = {"pos": "pos", "neg": "neg"}.get(tone, "")
    st.markdown(f'<div class="kpi"><div class="lbl">{html.escape(label)}</div><div class="val">{html.escape(value)}</div>'
                f'<div class="sub {cls}">{html.escape(sub)}</div></div>', unsafe_allow_html=True)


def growth_sub(g) -> tuple[str, str]:
    if g is None or pd.isna(g):
        return "No comparable prior period", ""
    return f"{g:+.1f}% vs prior period", "pos" if g >= 0 else "neg"


def formatted(df: pd.DataFrame, units) -> pd.DataFrame:
    out = df.copy().astype(object)
    if isinstance(units, str) or units is None:
        units = [units] * len(df)
    for i, u in enumerate(units):
        out.iloc[i] = [by_unit(v, u) if u else v for v in df.iloc[i].tolist()]
    return out


def show_table(df: pd.DataFrame, units, sources: pd.DataFrame | None = None, height="content", key=None):
    """Display numbers formatted per row-unit; optionally shade cells by value source."""
    disp = formatted(df, units)
    if sources is not None:
        def shade(col):
            return [f"background-color: {SOURCE_BG.get(sources.at[idx, col.name], '')}" if SOURCE_BG.get(sources.at[idx, col.name]) else ""
                    for idx in col.index]
        styler = disp.style.apply(shade, axis=0)
        st.dataframe(styler, width="stretch", height=height, key=key)
    else:
        st.dataframe(disp, width="stretch", height=height, key=key)


def source_legend():
    st.markdown(
        f'<div style="font-size:.78rem;color:{C.COLORS["slate"]}">Value source:'
        f'<span class="legend-chip" style="background:#fff"></span>Reported (file / PDF) or sample'
        f'<span class="legend-chip" style="background:{SOURCE_BG[C.SRC_USER]}"></span>User-entered'
        f'<span class="legend-chip" style="background:{SOURCE_BG[C.SRC_OCR]}"></span>Read by OCR'
        f'<span class="legend-chip" style="background:{SOURCE_BG[C.SRC_CALCULATED]}"></span>Calculated by the app'
        f' &nbsp;·&nbsp; "n/a" = not provided or not calculable (never assumed to be zero)</div>',
        unsafe_allow_html=True)


def bullet_list(items: list[str]):
    if items:
        st.markdown('<ul class="obs">' + "".join(f"<li>{html.escape(i)}</li>" for i in items) + "</ul>",
                    unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
def init_state():
    ss = st.session_state
    ss.setdefault("companies", {})       # key -> CompanyDataset
    ss.setdefault("active", None)        # key
    ss.setdefault("next_key", 1)
    ss.setdefault("flash", [])


def add_company(ds, make_active=True) -> str:
    ss = st.session_state
    # replace an in-workspace copy of the same saved company / same name
    for k, d in list(ss.companies.items()):
        if (ds.company_id is not None and d.company_id == ds.company_id) or d.name == ds.name:
            ss.companies[k] = ds
            if make_active:
                ss.active = k
            return k
    key = f"c{ss.next_key}"
    ss.next_key += 1
    ss.companies[key] = ds
    if make_active:
        ss.active = key
    return key


def active_dataset():
    ss = st.session_state
    return ss.companies.get(ss.active) if ss.active else None


def flash(msg: str, kind: str = "success"):
    st.session_state.flash.append((kind, msg))


def show_flash():
    for kind, msg in st.session_state.flash:
        getattr(st, kind)(msg)
    st.session_state.flash = []


def no_company_notice():
    st.info("No company is loaded. Use **Load fictional sample companies** in the sidebar, or import statements "
            "in **01 Upload Company Data** (PDF annual report, Excel, CSV or manual entry).")

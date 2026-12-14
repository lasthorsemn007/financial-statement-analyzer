"""Shared UI layer: theme-aware styling and subtle animations, responsive (desktop / phone)
components - hero header, KPI cards with sparklines, financial tables, charts - and
session-state helpers."""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import streamlit as st

import config as C
from modules import theme
from modules.formatting import by_unit


# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------
def _css(p: dict, mobile: bool) -> str:
    return f"""
<style>
:root {{
  --fsa-bg:{p['bg']}; --fsa-surface:{p['surface']}; --fsa-surface2:{p['surface2']}; --fsa-border:{p['border']};
  --fsa-text:{p['text']}; --fsa-muted:{p['muted']}; --fsa-accent:{p['accent']}; --fsa-accent2:{p['accent2']};
  --fsa-accent-soft:{p['accent_soft']}; --fsa-good:{p['good']}; --fsa-bad:{p['bad']}; --fsa-warn:{p['warn']};
  --fsa-good-bg:{p['good_bg']}; --fsa-bad-bg:{p['bad_bg']}; --fsa-warn-bg:{p['warn_bg']}; --fsa-info-bg:{p['info_bg']};
  --fsa-shadow:{p['shadow']}; --fsa-shadow-hover:{p['shadow_hover']};
  --fsa-hero-a:{p['hero_a']}; --fsa-hero-b:{p['hero_b']};
}}
@keyframes fsaFadeUp {{ from {{opacity:0; transform:translateY(10px);}} to {{opacity:1; transform:none;}} }}
@keyframes fsaFade {{ from {{opacity:0;}} to {{opacity:1;}} }}
@keyframes fsaGradient {{ 0% {{background-position:0% 50%;}} 100% {{background-position:100% 50%;}} }}
@keyframes fsaBar {{ from {{transform:scaleX(0);}} to {{transform:scaleX(1);}} }}

.block-container {{ padding-top:{'3.2rem' if mobile else '3.6rem'}; padding-bottom:3rem; max-width:1400px;
  {'padding-left:.8rem; padding-right:.8rem;' if mobile else ''} }}
h1, h2, h3 {{ letter-spacing:-0.01em; }}
h1 {{ font-size:{'1.35rem' if mobile else '1.7rem'} !important; font-weight:700 !important; }}
h2 {{ font-size:{'1.1rem' if mobile else '1.25rem'} !important; }}
h3 {{ font-size:{'1rem' if mobile else '1.08rem'} !important; margin-top:.4rem; }}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"],
[data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"] {{ animation: fsaFadeUp .45s cubic-bezier(.2,.7,.2,1) both; }}
[data-testid="stPlotlyChart"] {{ animation: fsaFade .6s ease both; border-radius:12px; }}

/* sidebar */
section[data-testid="stSidebar"] {{ min-width:300px; }}
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {{ padding:0 .4rem; }}
section[data-testid="stSidebar"] .app-brand {{ font-weight:800; letter-spacing:.07em; font-size:.86rem; color:var(--fsa-accent); }}
section[data-testid="stSidebar"] .app-tag {{ font-size:.76rem; color:var(--fsa-muted); margin:.1rem 0 .9rem; }}
section[data-testid="stSidebar"] .nav-group {{ font-size:.66rem; font-weight:700; letter-spacing:.11em; text-transform:uppercase;
  color:var(--fsa-muted); padding:1.1rem 0 .75rem .6rem; line-height:1; }}
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{ gap:.32rem; }}
section[data-testid="stSidebar"] .stButton button {{ justify-content:flex-start; text-align:left; min-height:2.35rem;
  padding:.3rem .75rem; border-radius:10px; transition: background-color .18s ease, transform .18s ease; }}
section[data-testid="stSidebar"] [class*="st-key-nav_"] .stButton button:hover {{ transform:translateX(3px); }}
section[data-testid="stSidebar"] .stButton button > div {{ justify-content:flex-start; width:100%; gap:.55rem; }}
section[data-testid="stSidebar"] .stButton button p {{ text-align:left; font-size:.92rem; }}
.st-key-sb_company {{ border-radius:14px; }}
.st-key-sb_company [data-testid="stVerticalBlock"] {{ gap:.6rem !important; }}

/* buttons */
.stButton button, .stDownloadButton button {{ transition: transform .15s ease, box-shadow .2s ease, background-color .2s ease; }}
[data-testid="stMainBlockContainer"] .stButton button:hover, .stDownloadButton button:hover {{ transform:translateY(-1px); box-shadow:var(--fsa-shadow); }}
[data-testid="stMainBlockContainer"] .stButton button:active {{ transform:translateY(0); }}

/* hero */
.fsa-hero {{ position:relative; overflow:hidden; border-radius:16px; padding:{'1rem 1.1rem' if mobile else '1.35rem 1.6rem'};
  margin:.2rem 0 1rem; color:#fff; background:linear-gradient(120deg,var(--fsa-hero-a),var(--fsa-hero-b),var(--fsa-hero-a));
  background-size:220% 220%; animation: fsaGradient 14s ease-in-out infinite alternate, fsaFadeUp .5s ease both; box-shadow:var(--fsa-shadow); }}
.fsa-hero h1 {{ color:#fff !important; margin:0 !important; padding:0 !important; }}
.fsa-hero .sub {{ opacity:.85; font-size:{'.82rem' if mobile else '.92rem'}; margin-top:.25rem; }}
.fsa-hero .chips {{ margin-top:.55rem; display:flex; flex-wrap:wrap; gap:.35rem; }}
.fsa-chip {{ display:inline-block; padding:.12rem .55rem; border-radius:999px; font-size:.72rem; font-weight:600;
  background:rgba(255,255,255,.16); border:1px solid rgba(255,255,255,.28); color:#fff; }}
.fsa-chip.warn {{ background:rgba(255,190,90,.22); border-color:rgba(255,190,90,.55); }}

/* KPI cards */
.fsa-kpis {{ display:grid; grid-template-columns:repeat({'2' if mobile else 'auto-fit'}, {'1fr' if mobile else 'minmax(210px,1fr)'});
  gap:{'.55rem' if mobile else '.8rem'}; margin:.2rem 0 1rem; }}
.fsa-kpi {{ background:var(--fsa-surface); border:1px solid var(--fsa-border); border-radius:14px; padding:{'.65rem .7rem' if mobile else '.85rem 1rem'};
  box-shadow:var(--fsa-shadow); transition: transform .2s ease, box-shadow .2s ease, border-color .2s ease;
  animation: fsaFadeUp .5s cubic-bezier(.2,.7,.2,1) both; position:relative; overflow:hidden; }}
.fsa-kpi:hover {{ transform:translateY(-3px); box-shadow:var(--fsa-shadow-hover); border-color:var(--fsa-accent2); }}
.fsa-kpi::before {{ content:""; position:absolute; left:0; top:0; height:3px; width:100%; background:linear-gradient(90deg,var(--fsa-accent2),transparent);
  transform-origin:left; animation: fsaBar .9s ease both; }}
.fsa-kpi .lbl {{ font-size:{'.64rem' if mobile else '.7rem'}; text-transform:uppercase; letter-spacing:.06em; color:var(--fsa-muted); font-weight:600; }}
.fsa-kpi .val {{ font-size:{'1.1rem' if mobile else '1.42rem'}; font-weight:750; color:var(--fsa-text); margin-top:.18rem; font-variant-numeric:tabular-nums; }}
.fsa-kpi .sub {{ font-size:{'.7rem' if mobile else '.76rem'}; color:var(--fsa-muted); margin-top:.15rem; }}
.fsa-kpi .pill {{ display:inline-block; padding:.05rem .45rem; border-radius:999px; font-weight:650; font-size:{'.68rem' if mobile else '.72rem'}; }}
.fsa-kpi .pill.pos {{ color:var(--fsa-good); background:var(--fsa-good-bg); }}
.fsa-kpi .pill.neg {{ color:var(--fsa-bad); background:var(--fsa-bad-bg); }}
.fsa-kpi svg {{ position:absolute; right:.75rem; top:.75rem; opacity:.95; }}
{''.join(f'.fsa-kpi:nth-child({i}) {{ animation-delay:{(i - 1) * 55}ms; }}' for i in range(1, 13))}

/* tables */
.fsa-table-wrap {{ overflow-x:auto; border:1px solid var(--fsa-border); border-radius:12px; margin:.2rem 0 .6rem;
  box-shadow:var(--fsa-shadow); animation: fsaFadeUp .45s ease both; -webkit-overflow-scrolling:touch; }}
table.fsa-table {{ border-collapse:separate; border-spacing:0; width:100%; font-size:{'.78rem' if mobile else '.86rem'};
  font-variant-numeric:tabular-nums; color:var(--fsa-text); }}
.fsa-table thead th {{ position:sticky; top:0; background:var(--fsa-surface2); color:var(--fsa-muted); font-weight:650;
  text-transform:uppercase; font-size:.7rem; letter-spacing:.05em; padding:.55rem .75rem; text-align:right; border-bottom:1px solid var(--fsa-border); white-space:nowrap; }}
.fsa-table thead th:first-child {{ text-align:left; }}
.fsa-table td {{ padding:{'.42rem .6rem' if mobile else '.5rem .75rem'}; text-align:right; border-bottom:1px solid var(--fsa-border); white-space:nowrap;
  transition: background-color .15s ease; }}
.fsa-table td:first-child {{ text-align:left; position:sticky; left:0; background:var(--fsa-surface); font-weight:550; z-index:1;
  {'min-width:9.5rem; white-space:normal;' if mobile else ''} }}
.fsa-table tbody tr:last-child td {{ border-bottom:none; }}
.fsa-table tbody tr:hover td {{ background:var(--fsa-accent-soft) !important; }}
.fsa-table td.na {{ color:var(--fsa-muted); }}
.fsa-table td.neg {{ color:var(--fsa-bad); }}
.fsa-table tr.total td {{ font-weight:700; }}

/* home */
.fsa-steps {{ display:grid; grid-template-columns:repeat({'1' if mobile else '3'},1fr); gap:.7rem; margin:.2rem 0 1rem; }}
.fsa-step {{ display:flex; gap:.75rem; align-items:flex-start; background:var(--fsa-surface); border:1px solid var(--fsa-border);
  border-radius:14px; padding:.85rem 1rem; box-shadow:var(--fsa-shadow); animation:fsaFadeUp .5s ease both; }}
.fsa-step .num {{ flex:0 0 2rem; height:2rem; border-radius:50%; display:flex; align-items:center; justify-content:center;
  font-weight:800; color:#fff; background:linear-gradient(135deg,var(--fsa-accent2),var(--fsa-accent)); }}
.fsa-step .t {{ font-weight:700; }}
.fsa-step .d {{ color:var(--fsa-muted); font-size:.85rem; margin-top:.1rem; }}
.fsa-found {{ padding:.35rem .7rem; border-radius:10px; margin:.25rem 0; font-size:.9rem; animation:fsaFadeUp .4s ease both; }}
.fsa-found.ok {{ background:var(--fsa-good-bg); color:var(--fsa-text); }}
.fsa-found.warn {{ background:var(--fsa-warn-bg); color:var(--fsa-text); }}
.st-key-home_upload {{ box-shadow:var(--fsa-shadow); border-radius:16px; }}
[class*="st-key-tile_"] {{ transition:transform .2s ease, box-shadow .2s ease, border-color .2s ease; border-radius:14px;
  animation:fsaFadeUp .5s ease both; min-height:100%; }}
[class*="st-key-tile_"]:hover {{ transform:translateY(-3px); box-shadow:var(--fsa-shadow-hover); }}
.fsa-tile-t {{ font-weight:700; font-size:1.02rem; margin-bottom:.2rem; }}
.fsa-tile-d {{ color:var(--fsa-muted); font-size:.86rem; min-height:2.6rem; margin-bottom:.4rem; }}

/* misc */
.page-sub {{ color:var(--fsa-muted); font-size:.9rem; margin-top:-.5rem; margin-bottom:.9rem; }}
.badge {{ display:inline-block; padding:.08rem .5rem; border-radius:999px; font-size:.7rem; font-weight:650; margin-right:.35rem; vertical-align:middle; }}
.badge-sample {{ background:var(--fsa-bad-bg); color:var(--fsa-bad); }}
.legend-chip {{ display:inline-block; width:.8rem; height:.8rem; border-radius:3px; vertical-align:-1px; margin:0 .25rem 0 .8rem; border:1px solid var(--fsa-border); }}
.fsa-legend {{ font-size:.76rem; color:var(--fsa-muted); margin:-.1rem 0 .6rem; }}
ul.obs li {{ margin-bottom:.4rem; animation: fsaFadeUp .4s ease both; }}
.fsa-card {{ background:var(--fsa-surface); border:1px solid var(--fsa-border); border-radius:14px; padding:1rem 1.1rem;
  box-shadow:var(--fsa-shadow); animation: fsaFadeUp .45s ease both; }}
.st-key-mtop [data-testid="stHorizontalBlock"] {{ flex-wrap:nowrap !important; gap:.5rem; }}
.st-key-mtop [data-testid="stColumn"] {{ min-width:0 !important; width:auto !important; }}
.st-key-mtop [data-testid="stColumn"]:last-child {{ flex:0 0 3.2rem !important; }}
.fsa-mobile-bar {{ display:flex; align-items:center; justify-content:space-between; padding:.25rem 0 .4rem; }}
.fsa-mobile-bar .brand {{ font-weight:800; letter-spacing:.06em; font-size:.78rem; color:var(--fsa-accent); }}
div[data-testid="stExpander"] details {{ border-radius:12px; }}
{'[data-testid="stToolbar"] {display:none;}' if mobile else ''}

@media (max-width: 640px) {{
  .fsa-kpis {{ grid-template-columns:repeat(2,1fr); gap:.5rem; }}
  .fsa-hero {{ padding:1rem; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before {{ animation:none !important; transition:none !important; }}
}}
</style>
"""


def inject_css():
    st.markdown(_css(theme.palette(), theme.is_mobile()), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Headers & KPI cards
# ---------------------------------------------------------------------------
def page_header(title: str, subtitle: str = "", ds=None, hero: bool = False, chips: list[str] | None = None):
    if hero:
        chip_html = ""
        if ds is not None and ds.is_sample:
            chip_html += '<span class="fsa-chip warn">Fictional sample data</span>'
        for c in chips or []:
            chip_html += f'<span class="fsa-chip">{html.escape(c)}</span>'
        st.markdown(f'<div class="fsa-hero"><h1>{html.escape(title)}</h1>'
                    + (f'<div class="sub">{html.escape(subtitle)}</div>' if subtitle else "")
                    + (f'<div class="chips">{chip_html}</div>' if chip_html else "") + "</div>", unsafe_allow_html=True)
        return
    st.markdown(f"# {title}")
    badges = '<span class="badge badge-sample">FICTIONAL SAMPLE DATA</span>' if ds is not None and ds.is_sample else ""
    if subtitle or badges:
        st.markdown(f'<div class="page-sub">{badges}{html.escape(subtitle)}</div>', unsafe_allow_html=True)


def sparkline(values, width=78, height=26) -> str:
    v = [float(x) for x in values if x is not None and not pd.isna(x)]
    if len(v) < 2:
        return ""
    lo, hi = min(v), max(v)
    rng = (hi - lo) or 1.0
    pts = [(i * (width - 4) / (len(v) - 1) + 2, height - 3 - (x - lo) / rng * (height - 6)) for i, x in enumerate(v)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    p = theme.palette()
    color = p["good"] if v[-1] >= v[0] else p["bad"]
    area = path + f" L{pts[-1][0]:.1f},{height} L{pts[0][0]:.1f},{height} Z"
    return (f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" aria-hidden="true">'
            f'<path d="{area}" fill="{color}" opacity=".12"/>'
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="2.4" fill="{color}"/></svg>')


def kpi_grid(items: list[dict]):
    """items: {label, value, sub, delta (float % or None), spark (list)}"""
    cards = []
    for it in items:
        d = it.get("delta")
        pill = ""
        if d is not None and not pd.isna(d):
            pill = f'<span class="pill {"pos" if d >= 0 else "neg"}">{"▲" if d >= 0 else "▼"} {abs(d):.1f}%</span> '
        spark = "" if theme.is_mobile() else sparkline(it.get("spark") or [])
        cards.append(f'<div class="fsa-kpi"><div class="lbl">{html.escape(it["label"])}</div>'
                     f'<div class="val">{html.escape(it["value"])}</div>'
                     f'<div class="sub">{pill}{html.escape(it.get("sub", ""))}</div>{spark}</div>')
    st.markdown(f'<div class="fsa-kpis">{"".join(cards)}</div>', unsafe_allow_html=True)


def kpi(label: str, value: str, sub: str = "", tone: str = ""):
    kpi_grid([{"label": label, "value": value, "sub": sub}])


def growth_sub(g) -> tuple[str, str]:
    if g is None or pd.isna(g):
        return "No comparable prior period", ""
    return f"{g:+.1f}% vs prior period", "pos" if g >= 0 else "neg"


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
SOURCE_KEYS = {C.SRC_CALCULATED: "src_calc", C.SRC_USER: "src_user", C.SRC_OCR: "src_ocr"}


def formatted(df: pd.DataFrame, units) -> pd.DataFrame:
    out = df.copy().astype(object)
    if isinstance(units, str) or units is None:
        units = [units] * len(df)
    for i, u in enumerate(units):
        out.iloc[i] = [by_unit(v, u) if u else v for v in df.iloc[i].tolist()]
    return out


def show_table(df: pd.DataFrame, units, sources: pd.DataFrame | None = None, height=None, key=None,
               index_label: str = ""):
    """Theme-aware HTML financial table: sticky first column, hover rows, negatives highlighted,
    cells shaded by value source. Scrolls horizontally on phones."""
    p = theme.palette()
    if isinstance(units, str) or units is None:
        units = [units] * len(df)
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = []
    for i, (idx, r) in enumerate(df.iterrows()):
        u = units[i]
        tds = []
        for col, v in zip(df.columns, r.tolist()):
            txt = by_unit(v, u) if u else ("" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
            cls = []
            if txt == "n/a":
                cls.append("na")
            elif isinstance(v, (int, float, np.floating)) and not pd.isna(v) and v < 0 and u in ("$", "%"):
                cls.append("neg")
            style = ""
            if sources is not None:
                try:
                    sk = SOURCE_KEYS.get(sources.at[idx, col])
                except KeyError:
                    sk = None
                if sk:
                    style = f' style="background:{p[sk]}"'
            tds.append(f'<td class="{" ".join(cls)}"{style}>{html.escape(txt)}</td>')
        label = str(idx)
        low = label.lower()
        tr_cls = ' class="total"' if low.startswith("total") or low in (
            "gross profit", "operating income", "net income", "ebitda", "free cash flow") else ""
        rows.append(f"<tr{tr_cls}><td>{html.escape(label)}</td>{''.join(tds)}</tr>")
    st.markdown(f'<div class="fsa-table-wrap"><table class="fsa-table"><thead><tr><th>{html.escape(index_label)}</th>'
                f'{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>', unsafe_allow_html=True)


def source_legend():
    p = theme.palette()
    st.markdown(
        f'<div class="fsa-legend">Value source:'
        f'<span class="legend-chip" style="background:{p["surface"]}"></span>Reported (file / PDF) or sample'
        f'<span class="legend-chip" style="background:{p["src_user"]}"></span>User-entered'
        f'<span class="legend-chip" style="background:{p["src_ocr"]}"></span>Read by OCR'
        f'<span class="legend-chip" style="background:{p["src_calc"]}"></span>Calculated by the app'
        f' &nbsp;·&nbsp; "n/a" = not provided or not calculable (never assumed to be zero)</div>',
        unsafe_allow_html=True)


def bullet_list(items: list[str]):
    if items:
        st.markdown('<ul class="obs">' + "".join(
            f'<li style="animation-delay:{i * 45}ms">{html.escape(x)}</li>' for i, x in enumerate(items)) + "</ul>",
                    unsafe_allow_html=True)


def chart(fig, key=None):
    """Render a Plotly figure with the app's own theme (not Streamlit's overrides)."""
    st.plotly_chart(fig, width="stretch", theme=None, key=key,
                    config={"displayModeBar": False if theme.is_mobile() else "hover", "displaylogo": False,
                            "responsive": True, "scrollZoom": False})


def chart_columns(n: int = 2):
    """Side-by-side columns on desktop; stacked containers on phones."""
    if theme.is_mobile():
        return [st.container() for _ in range(n)]
    return st.columns(n)


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
def init_state():
    ss = st.session_state
    ss.setdefault("companies", {})
    ss.setdefault("active", None)
    ss.setdefault("next_key", 1)
    ss.setdefault("flash", [])


def add_company(ds, make_active=True) -> str:
    ss = st.session_state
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
    st.info("No company is loaded. Use **Load fictional sample companies**, or import statements "
            "on the **Home** page (PDF annual report, Excel or CSV) or in **Upload & review**.")

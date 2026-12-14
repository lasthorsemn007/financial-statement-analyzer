"""Plotly chart builders (dashboard) and Matplotlib chart builders (PDF report).

Conventions: one y-axis per chart (no dual axes), fixed categorical colour order
(config.SERIES_COLORS), thin lines, recessive grid, hover tooltips on every mark.
Missing values are left as gaps - never drawn as zero.
"""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go

import config as C
from modules import theme
from modules.financial_calculations import METRIC_LABELS, METRIC_UNITS, MetricResult

S = C.SERIES_COLORS          # light-mode series (used for static PDF charts)
FONT = "Inter, Segoe UI, Helvetica, Arial, sans-serif"


def _series():
    return theme.palette()["series"]


def _layout(fig: go.Figure, title: str, unit: str, height: int = 360) -> go.Figure:
    """Theme-aware layout: transparent background, theme text/grid colours, legend below the
    plot on phones, shorter charts on phones, smooth transitions when data changes."""
    p = theme.palette()
    mobile = theme.is_mobile()
    tickfmt = {"$": "", "%": ".1f", "x": ".2f"}.get(unit, ",")
    legend = (dict(orientation="h", yanchor="top", y=-0.18, xanchor="left", x=0, title=None, font=dict(size=11))
              if mobile else dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1, title=None))
    fig.update_layout(
        title=dict(text=title, font=dict(size=14 if mobile else 15, color=p["text"]), x=0, xanchor="left"),
        height=min(height, 300) if mobile else height,
        margin=dict(l=10, r=10, t=48, b=70 if mobile and len(fig.data) > 1 else 10, pad=4),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=11 if mobile else 12, color=p["text"]),
        legend=legend, hovermode="x unified", bargap=0.35, bargroupgap=0.08,
        hoverlabel=dict(bgcolor=p["surface"], bordercolor=p["border"], font=dict(color=p["text"], family=FONT)),
        transition=dict(duration=500, easing="cubic-in-out"),
    )
    fig.update_xaxes(showgrid=False, linecolor=p["axis"], type="category", tickfont=dict(color=p["muted"]), automargin=True)
    fig.update_yaxes(gridcolor=p["grid"], zerolinecolor=p["axis"], tickformat=tickfmt, tickfont=dict(color=p["muted"]), automargin=True,
                     ticksuffix="%" if unit == "%" else ("x" if unit == "x" else ""), nticks=5 if mobile else None,
                     tickprefix="$" if unit == "$" else "", exponentformat="B" if unit == "$" else "none")
    return fig


def _hover(unit):
    return {"$": "%{y:$,.0f}", "%": "%{y:.1f}%", "x": "%{y:.2f}x"}.get(unit, "%{y}")


def bars(mr: MetricResult, metrics: list[str], periods: list[str], title: str, height=360) -> go.Figure:
    unit = METRIC_UNITS[metrics[0]]
    fig = go.Figure()
    S = _series()
    for i, m in enumerate(metrics):
        y = mr.row(m)[periods]
        fig.add_bar(x=periods, y=y, name=METRIC_LABELS[m], marker_color=S[i % len(S)],
                    hovertemplate=f"{METRIC_LABELS[m]}: {_hover(unit)}<extra></extra>",
                    marker_line_width=0)
    fig.update_traces(marker_cornerradius=4)
    fig = _layout(fig, title, unit, height)
    if len(metrics) == 1:
        fig.update_layout(showlegend=False)
    return fig


def lines(mr: MetricResult, metrics: list[str], periods: list[str], title: str, height=360) -> go.Figure:
    unit = METRIC_UNITS[metrics[0]]
    fig = go.Figure()
    S = _series()
    for i, m in enumerate(metrics):
        y = mr.row(m)[periods]
        fig.add_scatter(x=periods, y=y, name=METRIC_LABELS[m], mode="lines+markers",
                        line=dict(color=S[i % len(S)], width=2), marker=dict(size=8),
                        connectgaps=False, hovertemplate=f"{METRIC_LABELS[m]}: {_hover(unit)}<extra></extra>")
    fig = _layout(fig, title, unit, height)
    if len(metrics) == 1:
        fig.update_layout(showlegend=False)
    return fig


def growth_bars(mr: MetricResult, metric: str, periods: list[str], title: str, height=320) -> go.Figure:
    y = mr.row(metric)[periods]
    p = theme.palette()
    colors = [p["good"] if (pd.notna(v) and v >= 0) else p["bad"] for v in y]
    fig = go.Figure(go.Bar(x=periods, y=y, marker_color=colors, marker_cornerradius=4,
                           text=[f"{v:+.1f}%" if pd.notna(v) else "n/a" for v in y], textposition="outside",
                           textfont=dict(color=p["muted"]), cliponaxis=False,
                           hovertemplate=f"{METRIC_LABELS[metric]}: %{{y:.1f}}%<extra></extra>"))
    fig = _layout(fig, title, "%", height)
    fig.update_layout(showlegend=False)
    return fig


def cash_flow_bars(mr: MetricResult, periods: list[str], height=360) -> go.Figure:
    return bars(mr, ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow"], periods,
                "Cash flow by activity", height)


def ebitda_bridge(b: dict, height=400) -> go.Figure:
    items = b["items"]
    x = ["Reported EBITDA"] + [f"{a['description'][:28]}{'…' if len(a['description']) > 28 else ''}"
                               f"<br><sub>{a['status']}</sub>" for a in items] + ["Adjusted EBITDA<br><sub>all entered</sub>"]
    y = [b["reported_ebitda"]] + [a["amount"] for a in items] + [b["adjusted_ebitda_all"]]
    measure = ["absolute"] + ["relative"] * len(items) + ["total"]
    p, S = theme.palette(), _series()
    fig = go.Figure(go.Waterfall(
        x=x, y=y, measure=measure, connector=dict(line=dict(color=p["axis"], width=1)),
        increasing=dict(marker=dict(color=S[2])), decreasing=dict(marker=dict(color=p["bad"])),
        totals=dict(marker=dict(color=S[0])), textfont=dict(color=p["text"]), cliponaxis=False,
        text=[f"${v:,.0f}" for v in y], textposition="outside",
        hovertemplate="%{x}: %{y:$,.0f}<extra></extra>"))
    fig = _layout(fig, f"EBITDA bridge - {b['period']} (adjustments unverified unless marked Verified)", "$", height)
    fig.update_layout(showlegend=False, hovermode="closest")
    return fig


def comparison_bars(long_df: pd.DataFrame, metric: str, height=380) -> go.Figure:
    unit = METRIC_UNITS[metric]
    fig = go.Figure()
    S = _series()
    for i, (name, grp) in enumerate(long_df.groupby("Company", sort=False)):
        fig.add_bar(x=grp["Period"], y=grp["Value"], name=name, marker_color=S[i % len(S)], marker_cornerradius=4,
                    hovertemplate=f"{name}: {_hover(unit)}<extra></extra>")
    fig = _layout(fig, f"{METRIC_LABELS[metric]} by company", unit, height)
    fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.14, xanchor="left", x=0),
                      margin=dict(l=6, r=6, t=46, b=64))
    return fig


# ---------------------------------------------------------------------------
# Matplotlib (static images for the PDF report)
# ---------------------------------------------------------------------------
def _mpl_style(ax, unit):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(C.COLORS["grid"])
    ax.grid(axis="y", color="#EEF1F5", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=C.COLORS["text"], labelsize=8)
    if unit == "$":
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
            lambda v, _: f"${v / 1e6:.1f}M" if abs(v) >= 1e6 else f"${v / 1e3:.0f}K"))
    elif unit == "%":
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))


def mpl_chart(mr: MetricResult, metrics: list[str], periods: list[str], title: str, kind="bar") -> bytes:
    unit = METRIC_UNITS[metrics[0]]
    fig, ax = plt.subplots(figsize=(7.2, 2.9), dpi=160)
    x = np.arange(len(periods))
    w = 0.8 / len(metrics)
    for i, m in enumerate(metrics):
        y = mr.row(m)[periods].to_numpy(dtype=float)
        if kind == "bar":
            ax.bar(x + (i - (len(metrics) - 1) / 2) * w, y,
                   width=w * 0.92, color=S[i % len(S)], label=METRIC_LABELS[m])
        else:
            ax.plot(x, y, color=S[i % len(S)], linewidth=2, marker="o", markersize=4, label=METRIC_LABELS[m])
    ax.set_xticks(x, periods)
    _mpl_style(ax, unit)
    ax.set_title(title, loc="left", fontsize=10, color=C.COLORS["text"], fontweight="bold")
    if len(metrics) > 1:
        ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=len(metrics))
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def mpl_bridge(b: dict) -> bytes:
    labels = ["Reported"] + [a["description"][:18] for a in b["items"]] + ["Adjusted"]
    vals = [b["reported_ebitda"]] + [a["amount"] for a in b["items"]]
    fig, ax = plt.subplots(figsize=(7.2, 2.9), dpi=160)
    run = 0.0
    for i, v in enumerate(vals):
        if i == 0:
            ax.bar(i, v, color=S[0]); run = v
        else:
            ax.bar(i, v, bottom=run if v >= 0 else run + v, color=S[2] if v >= 0 else C.COLORS["red"])
            run += v
    ax.bar(len(vals), run, color=S[0])
    ax.set_xticks(range(len(labels)), labels, fontsize=7, rotation=0)
    _mpl_style(ax, "$")
    ax.set_title(f"EBITDA bridge {b['period']} (user-entered adjustments)", loc="left", fontsize=10, fontweight="bold")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()

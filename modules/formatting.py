"""Consistent number formatting for tables, KPI cards, narratives and reports."""
from __future__ import annotations

import numpy as np
import pandas as pd

NA = "n/a"


def money(v, decimals: int = 0, short: bool = False) -> str:
    if v is None or pd.isna(v):
        return NA
    v = float(v)
    sign = "-" if v < 0 else ""
    a = abs(v)
    if short:
        if a >= 1e9:
            return f"{sign}${a / 1e9:,.2f}B"
        if a >= 1e6:
            return f"{sign}${a / 1e6:,.2f}M"
        if a >= 1e3:
            return f"{sign}${a / 1e3:,.0f}K"
    return f"{sign}${a:,.{decimals}f}"


def money_words(v) -> str:
    """Narrative style: $700,000 / $1.26 million."""
    if v is None or pd.isna(v):
        return NA
    a = abs(float(v))
    sign = "-" if v < 0 else ""
    if a >= 1e9:
        return f"{sign}${a / 1e9:,.2f} billion"
    if a >= 1e6:
        s = f"{a / 1e6:,.2f}".rstrip("0").rstrip(".")
        return f"{sign}${s} million"
    return f"{sign}${a:,.0f}"


def pct(v, decimals: int = 1, signed: bool = False) -> str:
    if v is None or pd.isna(v):
        return NA
    return f"{v:+.{decimals}f}%" if signed else f"{v:.{decimals}f}%"


def ratio(v, decimals: int = 2) -> str:
    if v is None or pd.isna(v):
        return NA
    return f"{v:.{decimals}f}x"


def by_unit(v, unit: str) -> str:
    if unit == "$":
        return money(v)
    if unit == "%":
        return pct(v)
    if unit == "x":
        return ratio(v)
    return NA if pd.isna(v) else f"{v:,.2f}"


def format_table(df: pd.DataFrame, units: list[str] | str = "$") -> pd.DataFrame:
    """Return a string-formatted copy for display; units per row."""
    out = df.copy().astype(object)
    if isinstance(units, str):
        units = [units] * len(df)
    for i, u in enumerate(units):
        out.iloc[i] = [by_unit(v, u) for v in df.iloc[i].tolist()]
    return out


def pts(v, decimals: int = 1) -> str:
    if v is None or pd.isna(v):
        return NA
    return f"{v:+.{decimals}f} pts"


def is_num(v) -> bool:
    return v is not None and not (isinstance(v, float) and np.isnan(v)) and not pd.isna(v)

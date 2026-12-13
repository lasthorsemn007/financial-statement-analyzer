"""EBITDA normalisation (adjustments / add-backs).

Rules enforced here:
* Reported EBITDA is computed from the statements and never modified.
* Nothing is classified as an add-back automatically; every adjustment is user-entered
  with a description and a non-zero amount.
* Every adjustment starts as "Unverified". It can only be marked "Verified" once a
  supporting-document reference is recorded.
* Positive amount = add-back (increases EBITDA); negative = deduction (e.g. owner paid
  below market rate).
* Double-counting safeguards: exact duplicates are rejected; near-duplicates and items
  that are already excluded from EBITDA (D&A, interest, taxes) are flagged.
"""
from __future__ import annotations

import difflib

import numpy as np
import pandas as pd

import config as C
from modules.data_processing import CompanyDataset
from modules.financial_calculations import safe_div

CATEGORIES = ["One-time expense", "Nonrecurring expense", "Owner compensation", "Other documented adjustment"]
STATUSES = ["Unverified", "Verified", "Rejected"]
EXCLUDED_KEYWORDS = {
    "depreciation": "D&A", "amortization": "D&A", "amortisation": "D&A", "d&a": "D&A",
    "interest": "interest expense", "income tax": "income taxes", "tax expense": "income taxes",
}


def reported_ebitda(ds: CompanyDataset, period: str) -> float:
    oi, da = ds.get("operating_income", period), ds.get("depreciation_amortization", period)
    return oi + da if pd.notna(oi) and pd.notna(da) else np.nan


def check_adjustment(adj: dict, existing: list[dict], ds: CompanyDataset) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors block the adjustment from being added."""
    errors, warnings = [], []
    desc = (adj.get("description") or "").strip()
    amt = adj.get("amount")
    if len(desc) < 5:
        errors.append("A description of at least 5 characters is required.")
    if amt is None or pd.isna(amt) or float(amt) == 0:
        errors.append("A non-zero amount is required.")
    if adj.get("category") not in CATEGORIES:
        errors.append("Choose an adjustment category.")
    p = adj.get("period")
    if p not in ds.periods:
        errors.append("Choose a reporting period that exists in the dataset.")
    if errors:
        return errors, warnings
    amt = float(amt)
    same_period = [e for e in existing if e["period"] == p and e.get("status") != "Rejected"]
    for e in same_period:
        if e["description"].strip().lower() == desc.lower() and abs(e["amount"] - amt) < 0.5:
            errors.append(f"Duplicate: an identical adjustment ('{e['description']}') already exists for {p}.")
        elif difflib.SequenceMatcher(None, e["description"].lower(), desc.lower()).ratio() > 0.8:
            warnings.append(f"Similar to existing adjustment '{e['description']}' ({p}). Confirm this is not the same expense counted twice.")
        elif abs(e["amount"] - amt) < 0.5 and e["category"] == adj["category"]:
            warnings.append(f"Same amount and category as '{e['description']}'. Confirm these are separate expenses.")
    low = desc.lower()
    for kw, item in EXCLUDED_KEYWORDS.items():
        if kw in low:
            warnings.append(f"The description mentions '{kw}'. EBITDA already excludes {item}; adding it back again "
                            f"would double count.")
            break
    rep = reported_ebitda(ds, p)
    expenses = sum(v for v in (ds.get("cogs", p), ds.get("operating_expenses", p)) if pd.notna(v))
    if amt > 0 and expenses and amt + sum(e["amount"] for e in same_period if e["amount"] > 0) > expenses:
        errors.append(f"Total add-backs for {p} would exceed the period's COGS plus operating expenses "
                      f"({expenses:,.0f}); an expense cannot be added back beyond what was recorded.")
    if pd.notna(rep) and rep > 0:
        tot = sum(e["amount"] for e in same_period) + amt
        if tot / rep * 100 > C.RISK_THRESHOLDS["adjustments_pct_ebitda_review"]:
            warnings.append(f"Total adjustments for {p} would equal {tot / rep * 100:.0f}% of reported EBITDA. "
                            f"Large add-backs need strong documentation.")
    return errors, warnings


def can_verify(adj: dict) -> bool:
    return bool((adj.get("support") or "").strip())


def bridge(ds: CompanyDataset, period: str, adjustments: list[dict]) -> dict:
    rev = ds.get("revenue", period)
    rep = reported_ebitda(ds, period)
    items = [a for a in adjustments if a["period"] == period and a.get("status") != "Rejected"]
    total_all = float(sum(a["amount"] for a in items))
    total_ver = float(sum(a["amount"] for a in items if a.get("status") == "Verified"))
    adj_all = rep + total_all if pd.notna(rep) else np.nan
    adj_ver = rep + total_ver if pd.notna(rep) else np.nan
    return {
        "period": period, "revenue": rev, "reported_ebitda": rep, "items": items,
        "total_adjustments": total_all, "total_verified": total_ver,
        "total_unverified": total_all - total_ver,
        "adjusted_ebitda_all": adj_all, "adjusted_ebitda_verified": adj_ver,
        "reported_margin": safe_div(rep, rev) * 100, "adjusted_margin_all": safe_div(adj_all, rev) * 100,
        "adjusted_margin_verified": safe_div(adj_ver, rev) * 100,
        "rejected": [a for a in adjustments if a["period"] == period and a.get("status") == "Rejected"],
    }


def adjustments_frame(adjustments: list[dict]) -> pd.DataFrame:
    cols = ["period", "category", "description", "amount", "status", "support"]
    if not adjustments:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(adjustments)[cols]

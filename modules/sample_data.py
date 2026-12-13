"""Built-in FICTIONAL sample companies.

All figures are illustrative and are generated from a small driver model so that
the three statements tie out exactly:
* Gross profit = Revenue - COGS; Operating income = GP - Opex - D&A; EBITDA = OI + D&A
* Net income = OI - Interest - Taxes
* CFO = NI + D&A + Change in working capital;  FCF = CFO - Capex
* Cash(t) = Cash(t-1) + CFO + CFI + CFF
* Total assets = Total liabilities + Equity in every year
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config as C
from modules.data_processing import CompanyDataset, build_dataset_from_wide

SAMPLE_A_META = {
    "name": "Meridian Ridge Components (Fictional Sample)",
    "industry": "Industrial components distribution - fictional",
    "currency": "USD", "fye_month": 12, "period_type": "annual", "is_sample": True,
    "notes": "FICTIONAL ILLUSTRATIVE DATA. Not a real company. Built to demonstrate the application.",
}
SAMPLE_B_META = {
    "name": "Alder Point Logistics (Fictional Sample)",
    "industry": "Regional freight & logistics services - fictional",
    "currency": "USD", "fye_month": 6, "period_type": "annual", "is_sample": True,
    "notes": "FICTIONAL ILLUSTRATIVE DATA. Second sample used to demonstrate company comparison "
             "(note the June fiscal year end).",
}

YEARS = [2021, 2022, 2023, 2024, 2025]


def _model(revenue, cogs_pct, ebitda, da, interest, capex, tax_rate, ar_pct, inv_pct_cogs, ap_pct_cogs,
           open_rev, open_cash, open_ppe, open_debt, current_debt, repay, div_pct):
    rows = {k: [] for k in C.FIELD_KEYS}
    prev_ar, prev_inv, prev_ap = open_rev * ar_pct, open_rev * cogs_pct[0] * inv_pct_cogs, open_rev * cogs_pct[0] * ap_pct_cogs
    cash, ppe, debt = open_cash, open_ppe, open_debt
    equity = open_cash + prev_ar + prev_inv + open_ppe - prev_ap - open_debt
    for i, rev in enumerate(revenue):
        cogs = round(rev * cogs_pct[i])
        gp = rev - cogs
        oi = ebitda[i] - da[i]
        opex = gp - ebitda[i]
        pbt = oi - interest[i]
        tax = round(pbt * tax_rate)
        ni = pbt - tax
        ar, inv, ap = round(rev * ar_pct), round(cogs * inv_pct_cogs), round(cogs * ap_pct_cogs)
        d_wc = -((ar - prev_ar) + (inv - prev_inv) - (ap - prev_ap))
        cfo = ni + da[i] + d_wc
        cfi = -capex[i]
        div = round(ni * div_pct)
        cff = -repay[i] - div
        cash = cash + cfo + cfi + cff
        ppe = ppe + capex[i] - da[i]
        debt = debt - repay[i]
        equity = equity + ni - div
        std = min(current_debt, debt)
        ltd = debt - std
        ca = cash + ar + inv
        ta = ca + ppe
        cl = ap + std
        tl = cl + ltd
        assert abs(ta - (tl + equity)) < 1e-6, "sample balance sheet does not balance"
        vals = dict(revenue=rev, cogs=cogs, gross_profit=gp, operating_expenses=opex,
                    depreciation_amortization=da[i], operating_income=oi, interest_expense=interest[i],
                    taxes=tax, net_income=ni, cash=cash, accounts_receivable=ar, inventory=inv,
                    current_assets=ca, total_assets=ta, accounts_payable=ap, current_liabilities=cl,
                    total_liabilities=tl, short_term_debt=std, long_term_debt=ltd, shareholders_equity=equity,
                    cf_net_income=ni, cf_depreciation_amortization=da[i], change_working_capital=d_wc,
                    operating_cash_flow=cfo, investing_cash_flow=cfi, capex=capex[i],
                    financing_cash_flow=cff, free_cash_flow=cfo - capex[i])
        for k in C.FIELD_KEYS:
            rows[k].append(float(vals[k]))
        prev_ar, prev_inv, prev_ap = ar, inv, ap
    return pd.DataFrame(rows, index=YEARS).T


def sample_a_table() -> pd.DataFrame:
    return _model(
        revenue=[5_000_000, 5_750_000, 6_600_000, 7_700_000, 9_000_000],
        cogs_pct=[0.60] * 5,
        ebitda=[700_000, 805_000, 930_000, 1_085_000, 1_260_000],
        da=[150_000, 165_000, 180_000, 200_000, 220_000],
        interest=[80_000, 72_000, 64_000, 56_000, 48_000],
        capex=[180_000, 200_000, 230_000, 260_000, 300_000],
        tax_rate=0.25, ar_pct=0.12, inv_pct_cogs=0.15, ap_pct_cogs=0.10,
        open_rev=4_400_000, open_cash=400_000, open_ppe=1_200_000, open_debt=1_200_000,
        current_debt=150_000, repay=[150_000] * 5, div_pct=0.25)


def sample_b_table() -> pd.DataFrame:
    return _model(
        revenue=[7_200_000, 7_700_000, 8_000_000, 8_150_000, 8_400_000],
        cogs_pct=[0.66, 0.67, 0.68, 0.69, 0.70],
        ebitda=[900_000, 905_000, 880_000, 830_000, 790_000],
        da=[310_000, 330_000, 350_000, 365_000, 380_000],
        interest=[210_000, 215_000, 220_000, 225_000, 230_000],
        capex=[450_000, 480_000, 520_000, 560_000, 600_000],
        tax_rate=0.25, ar_pct=0.16, inv_pct_cogs=0.05, ap_pct_cogs=0.09,
        open_rev=6_900_000, open_cash=350_000, open_ppe=2_600_000, open_debt=2_900_000,
        current_debt=300_000, repay=[50_000] * 5, div_pct=0.0)


def load_sample(which: str = "A") -> CompanyDataset:
    if which == "A":
        ds = build_dataset_from_wide(SAMPLE_A_META, sample_a_table(), C.SRC_SAMPLE)
        ds.raw = {"Sample (fictional)": _export_frame(sample_a_table())}
    else:
        ds = build_dataset_from_wide(SAMPLE_B_META, sample_b_table(), C.SRC_SAMPLE)
        ds.raw = {"Sample (fictional)": _export_frame(sample_b_table())}
    ds.adjustments = sample_adjustments() if which == "A" else []
    return ds


def sample_adjustments() -> list[dict]:
    """Illustrative add-backs for the final year. All start as Unverified."""
    return [
        {"period": "FY2025", "category": "One-time expense", "description": "Legal fees for one-off contract dispute settled in FY2025",
         "amount": 45_000.0, "status": "Unverified", "support": ""},
        {"period": "FY2025", "category": "Owner compensation", "description": "Owner salary above market-rate replacement CEO cost",
         "amount": 60_000.0, "status": "Unverified", "support": ""},
        {"period": "FY2025", "category": "Nonrecurring expense", "description": "Warehouse relocation moving costs",
         "amount": 25_000.0, "status": "Unverified", "support": ""},
    ]


def _export_frame(table: pd.DataFrame) -> pd.DataFrame:
    df = table.copy()
    df.index = [C.FIELD_LABELS[k] for k in df.index]
    df.columns = [f"FY{y}" for y in df.columns]
    df.insert(0, "Statement", [C.FIELD_STATEMENT[k] for k in table.index])
    return df


def write_sample_files(folder=C.SAMPLE_DIR) -> list:
    """Write the sample company as upload-ready CSV and multi-sheet Excel files."""
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for tag, table, meta in (("meridian_ridge", sample_a_table(), SAMPLE_A_META),
                             ("alder_point", sample_b_table(), SAMPLE_B_META)):
        df = _export_frame(table)
        csv_df = df.drop(columns="Statement").copy()
        # Use natural line-item names on the CSV (cash-flow twins get explicit names)
        csv_path = folder / f"{tag}_fictional.csv"
        csv_df.index.name = "Line Item"
        csv_df.to_csv(csv_path)
        written.append(csv_path)
        xlsx_path = folder / f"{tag}_fictional.xlsx"
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as xw:
            note = pd.DataFrame({"": [meta["name"], meta["notes"], f"Fiscal year end month: {meta['fye_month']}",
                                      "Currency: USD"]})
            note.to_excel(xw, sheet_name="About", index=False, header=False)
            for stmt, sheet in ((C.INCOME_STATEMENT, "Income Statement"), (C.BALANCE_SHEET, "Balance Sheet"),
                                (C.CASH_FLOW, "Cash Flow")):
                part = df[df["Statement"] == stmt].drop(columns="Statement").copy()
                # natural labels on the cash flow sheet: "Net Income", "Depreciation & Amortization"
                part.index = [i.replace(" (Cash Flow Statement)", "").replace("D&A (Cash Flow Statement)",
                              "Depreciation & Amortization") for i in part.index]
                part.index.name = "Line Item"
                part.to_excel(xw, sheet_name=sheet)
        written.append(xlsx_path)
    return written

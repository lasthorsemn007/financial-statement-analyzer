"""Financial calculation tests, including the required sample-company checks."""
import math

import numpy as np
import pandas as pd
import pytest

import config as C
from modules.data_processing import build_dataset_from_wide
from modules.ebitda_adjustments import bridge, check_adjustment
from modules.financial_calculations import compute_metrics, safe_div
from modules.risk_assessment import WARNING, assess
from modules.sample_data import load_sample
from modules.validation import validate


@pytest.fixture(scope="module")
def sample():
    ds = load_sample("A")
    return ds, compute_metrics(ds)


# ---------------- required sample-company verifications ----------------
def test_sample_has_five_years(sample):
    ds, _ = sample
    assert ds.ordered_periods() == ["FY2021", "FY2022", "FY2023", "FY2024", "FY2025"]


def test_revenue_increases_every_year(sample):
    ds, mr = sample
    rev = mr.row("revenue")
    assert all(b > a for a, b in zip(rev, rev[1:]))


def test_gross_profit_increases_with_revenue(sample):
    _, mr = sample
    gp = mr.row("gross_profit")
    assert all(b > a for a, b in zip(gp, gp[1:]))
    assert (mr.row("gross_profit_growth").dropna() > 0).all()


def test_ebitda_700k_to_1_26m(sample):
    _, mr = sample
    assert mr.get("ebitda", "FY2021") == 700_000
    assert mr.get("ebitda", "FY2025") == 1_260_000


def test_profitability_relatively_stable(sample):
    _, mr = sample
    em = mr.row("ebitda_margin")
    assert em.max() - em.min() < 0.5
    gm = mr.row("gross_margin")
    assert gm.max() - gm.min() < 0.5


def test_sample_internally_consistent(sample):
    ds, _ = sample
    errors = [i for i in validate(ds) if i.severity in ("Error", "Warning")]
    assert errors == [], [e.message for e in errors]
    for p in ds.ordered_periods():
        g = ds.get
        assert g("total_assets", p) == pytest.approx(g("total_liabilities", p) + g("shareholders_equity", p))
        assert g("gross_profit", p) == g("revenue", p) - g("cogs", p)
        assert g("operating_income", p) == g("gross_profit", p) - g("operating_expenses", p) - g("depreciation_amortization", p)
        assert g("net_income", p) == g("operating_income", p) - g("interest_expense", p) - g("taxes", p)
        assert g("operating_cash_flow", p) == g("cf_net_income", p) + g("cf_depreciation_amortization", p) + g("change_working_capital", p)
        assert g("free_cash_flow", p) == g("operating_cash_flow", p) - g("capex", p)


def test_cash_roll_forward(sample):
    ds, _ = sample
    ps = ds.ordered_periods()
    for a, b in zip(ps, ps[1:]):
        assert ds.get("cash", b) - ds.get("cash", a) == pytest.approx(
            ds.get("operating_cash_flow", b) + ds.get("investing_cash_flow", b) + ds.get("financing_cash_flow", b))


def test_second_sample_consistent():
    ds = load_sample("B")
    assert [i for i in validate(ds) if i.severity == "Error"] == []


# ---------------- formulas ----------------
def test_formulas_match_definitions(sample):
    _, mr = sample
    assert mr.get("revenue_growth", "FY2022") == pytest.approx((5_750_000 - 5_000_000) / 5_000_000 * 100)
    assert mr.get("gross_margin", "FY2021") == pytest.approx(40.0)
    assert mr.get("ebitda_margin", "FY2025") == pytest.approx(1_260_000 / 9_000_000 * 100)
    assert mr.get("operating_margin", "FY2021") == pytest.approx(550_000 / 5_000_000 * 100)
    assert mr.get("net_margin", "FY2021") == pytest.approx(352_500 / 5_000_000 * 100)


def test_balance_sheet_ratios(sample):
    ds, mr = sample
    p = "FY2025"
    assert mr.get("working_capital", p) == pytest.approx(ds.get("current_assets", p) - ds.get("current_liabilities", p))
    assert mr.get("current_ratio", p) == pytest.approx(ds.get("current_assets", p) / ds.get("current_liabilities", p))
    td = ds.get("short_term_debt", p) + ds.get("long_term_debt", p)
    assert mr.get("total_debt", p) == td
    assert mr.get("debt_to_equity", p) == pytest.approx(td / ds.get("shareholders_equity", p))
    assert mr.get("quick_ratio", p) == pytest.approx(
        (ds.get("current_assets", p) - ds.get("inventory", p)) / ds.get("current_liabilities", p))


def test_first_period_growth_is_not_zero(sample):
    _, mr = sample
    assert math.isnan(mr.get("revenue_growth", "FY2021"))
    assert "prior" in mr.reason("revenue_growth", "FY2021").lower()


def test_safe_div():
    assert math.isnan(safe_div(1, 0))
    assert math.isnan(safe_div(np.nan, 2))
    assert safe_div(3, 2) == 1.5


def _mini(values: dict, years=(2022, 2023)):
    t = pd.DataFrame({y: {k: v[i] for k, v in values.items()} for i, y in enumerate(years)})
    return build_dataset_from_wide({"name": "Test Co"}, t, C.SRC_USER)


def test_missing_values_not_zero():
    ds = _mini({"revenue": [100.0, 120.0], "net_income": [10.0, np.nan]})
    mr = compute_metrics(ds)
    assert math.isnan(mr.get("net_income", "FY2023"))
    assert math.isnan(mr.get("ebitda", "FY2022"))
    assert "Missing" in mr.reason("ebitda", "FY2022")
    assert math.isnan(mr.get("net_income_growth", "FY2023"))


def test_zero_revenue_no_division_error():
    ds = _mini({"revenue": [0.0, 0.0], "cogs": [0.0, 0.0], "operating_income": [-5.0, -5.0],
                "depreciation_amortization": [1.0, 1.0]})
    mr = compute_metrics(ds)
    assert math.isnan(mr.get("gross_margin", "FY2022"))
    assert math.isnan(mr.get("revenue_growth", "FY2023"))


def test_negative_base_growth_not_meaningful():
    ds = _mini({"revenue": [100.0, 100.0], "net_income": [-10.0, 5.0]})
    mr = compute_metrics(ds)
    assert math.isnan(mr.get("net_income_growth", "FY2023"))
    assert "negative" in mr.reason("net_income_growth", "FY2023")


def test_negative_equity_de_not_meaningful():
    ds = _mini({"short_term_debt": [10.0, 10.0], "long_term_debt": [50.0, 50.0], "shareholders_equity": [-5.0, -5.0]})
    mr = compute_metrics(ds)
    assert math.isnan(mr.get("debt_to_equity", "FY2023"))


def test_total_debt_requires_both_components():
    ds = _mini({"long_term_debt": [50.0, 50.0]})
    mr = compute_metrics(ds)
    assert math.isnan(mr.get("total_debt", "FY2023"))


def test_growth_skips_year_gaps():
    ds = _mini({"revenue": [100.0, 150.0]}, years=(2020, 2022))
    mr = compute_metrics(ds)
    assert math.isnan(mr.get("revenue_growth", "FY2022"))
    assert any(i.category == "Period gaps" for i in validate(ds))


# ---------------- EBITDA adjustments ----------------
def test_ebitda_adjustments_calculate(sample):
    ds, _ = sample
    b = bridge(ds, "FY2025", ds.adjustments)
    assert b["reported_ebitda"] == 1_260_000
    assert b["total_adjustments"] == 130_000
    assert b["adjusted_ebitda_all"] == 1_390_000
    assert b["adjusted_ebitda_verified"] == 1_260_000      # nothing verified yet
    assert b["reported_margin"] == pytest.approx(14.0)
    assert b["adjusted_margin_all"] == pytest.approx(1_390_000 / 9_000_000 * 100)


def test_verified_vs_rejected_adjustments(sample):
    ds, _ = sample
    adj = [dict(a) for a in ds.adjustments]
    adj[0]["status"], adj[0]["support"] = "Verified", "Invoice #123"
    adj[2]["status"] = "Rejected"
    b = bridge(ds, "FY2025", adj)
    assert b["total_adjustments"] == 105_000
    assert b["total_verified"] == 45_000
    assert b["adjusted_ebitda_verified"] == 1_305_000


def test_reported_ebitda_preserved(sample):
    ds, mr = sample
    bridge(ds, "FY2025", ds.adjustments)
    assert compute_metrics(ds).get("ebitda", "FY2025") == 1_260_000


def test_adjustment_validation(sample):
    ds, _ = sample
    base = {"period": "FY2025", "category": "One-time expense", "amount": 1000.0, "status": "Unverified"}
    errs, _ = check_adjustment({**base, "description": ""}, ds.adjustments, ds)
    assert errs
    errs, _ = check_adjustment({**base, "description": "Valid description", "amount": 0}, ds.adjustments, ds)
    assert errs
    dup = dict(ds.adjustments[0])
    errs, _ = check_adjustment(dup, ds.adjustments, ds)
    assert any("Duplicate" in e for e in errs)
    _, warns = check_adjustment({**base, "description": "Depreciation on new trucks"}, ds.adjustments, ds)
    assert any("double count" in w for w in warns)
    errs, _ = check_adjustment({**base, "description": "Huge add-back", "amount": 50_000_000}, ds.adjustments, ds)
    assert any("exceed" in e for e in errs)


# ---------------- risk flags respond to metrics ----------------
def test_risk_flags_respond_to_data():
    ds_a = load_sample("A")
    fa = assess(ds_a, compute_metrics(ds_a), ds_a.ordered_periods())
    assert not [f for f in fa if f["Classification"] == WARNING]
    ds_b = load_sample("B")
    fb = assess(ds_b, compute_metrics(ds_b), ds_b.ordered_periods())
    fcf = next(f for f in fb if f["Financial Indicator"] == "Free Cash Flow")
    assert fcf["Classification"] == WARNING
    em = next(f for f in fb if f["Financial Indicator"] == "EBITDA Margin")
    assert em["Result"] == "Declining"


def test_negative_working_capital_is_warning():
    ds = _mini({"current_assets": [100.0, 100.0], "current_liabilities": [150.0, 160.0]})
    f = assess(ds, compute_metrics(ds), ds.ordered_periods())
    wc = next(x for x in f if x["Financial Indicator"] == "Working Capital")
    assert wc["Classification"] == WARNING

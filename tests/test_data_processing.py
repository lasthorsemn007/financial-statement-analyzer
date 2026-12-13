import math

import numpy as np
import pandas as pd
import pytest

import config as C
from modules.data_processing import (Period, build_manual_dataset, manual_entry_template, map_label, parse_number,
                                     parse_period)
from modules.sample_data import load_sample


@pytest.mark.parametrize("raw,expected", [
    ("1,234", 1234.0), ("(1,234)", -1234.0), ("$5,000", 5000.0), ("-75", -75.0), ("1.5M", 1_500_000.0),
    ("450k", 450_000.0), (" 12 ", 12.0), (3.5, 3.5), ("100-", -100.0)])
def test_parse_number(raw, expected):
    assert parse_number(raw) == expected


@pytest.mark.parametrize("raw", ["", "-", "—", "n/a", None, "N/A", "abc", "12%"])
def test_parse_number_missing_is_nan_not_zero(raw):
    assert math.isnan(parse_number(raw))


@pytest.mark.parametrize("raw,label,kind", [
    (2021, "FY2021", "annual"), ("FY2022", "FY2022", "annual"), ("FY 23", "FY2023", "annual"),
    ("Q1 2024", "FY2024 Q1", "quarterly"), ("2024 Q3", "FY2024 Q3", "quarterly"), ("1Q24", "FY2024 Q1", "quarterly"),
    ("2025E", "FY2025 (E)", "annual"), ("Dec-23", "FY2023", "annual")])
def test_parse_period(raw, label, kind):
    p = parse_period(raw)
    assert p is not None and p.label == label and p.kind == kind


@pytest.mark.parametrize("raw", ["Revenue", "Total", "abc", 5_000_000, None])
def test_non_periods(raw):
    assert parse_period(raw) is None


@pytest.mark.parametrize("label,field", [
    ("Sales", "revenue"), ("Net Sales", "revenue"), ("Total Revenue", "revenue"), ("Cost of sales", "cogs"),
    ("SG&A", "operating_expenses"), ("Depreciation & Amortization", "depreciation_amortization"),
    ("Total Stockholders' Equity", "shareholders_equity"), ("Net cash provided by operating activities", "operating_cash_flow"),
    ("Purchase of property and equipment", "capex")])
def test_exact_mappings(label, field):
    key, conf, _ = map_label(label)
    assert key == field and conf == "exact"


def test_uncertain_mapping_flagged():
    key, conf, _ = map_label("Total Net Revenues")      # close to an alias but not exact
    assert conf in ("fuzzy", "exact")
    key, conf, _ = map_label("Revenues - services")
    assert conf != "exact"
    key, conf, _ = map_label("Miscellaneous reserve")
    assert key is None and conf == "none"


def test_cash_flow_twin_mapping():
    assert map_label("Net Income", C.CASH_FLOW)[0] == "cf_net_income"
    assert map_label("Net Income", C.INCOME_STATEMENT)[0] == "net_income"


def test_manual_entry_new_company():
    grid = manual_entry_template([2023, 2024])
    grid.loc["revenue"] = [1000.0, 1200.0]
    grid.loc["cogs"] = [600.0, 700.0]
    ds = build_manual_dataset({"name": "Manual Co"}, grid)
    assert ds.get("gross_profit", "FY2024") == 500.0
    assert ds.source("gross_profit", "FY2024") == C.SRC_CALCULATED
    assert ds.source("revenue", "FY2024") == C.SRC_USER
    assert math.isnan(ds.get("net_income", "FY2024"))


def test_manual_edit_updates_and_rederives():
    prev = load_sample("A")
    grid = manual_entry_template([2021, 2022, 2023, 2024, 2025], prev)
    # user removes reported gross profit and changes revenue -> GP recomputed, edited cell tagged user-entered
    grid.at["gross_profit", "FY2025"] = np.nan
    grid.at["revenue", "FY2025"] = 9_100_000.0
    ds = build_manual_dataset({"name": prev.name, "fye_month": 12}, grid, prev)
    assert ds.get("revenue", "FY2025") == 9_100_000
    assert ds.source("revenue", "FY2025") == C.SRC_USER
    assert ds.get("gross_profit", "FY2025") == 9_100_000 - 5_400_000
    assert ds.source("gross_profit", "FY2025") == C.SRC_CALCULATED
    assert ds.source("revenue", "FY2024") == C.SRC_SAMPLE        # untouched cell keeps source
    assert len(ds.adjustments) == 3


def test_manual_entry_adds_year():
    prev = load_sample("A")
    grid = manual_entry_template([2021, 2022, 2023, 2024, 2025, 2026], prev)
    grid.at["revenue", "FY2026"] = 10_000_000.0
    ds = build_manual_dataset({"name": prev.name}, grid, prev)
    assert "FY2026" in ds.ordered_periods()
    assert ds.get("revenue", "FY2026") == 10_000_000

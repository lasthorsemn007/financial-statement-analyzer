# Testing Documentation

Latest run: **129 tests, 129 passed** (`python -m pytest -v`) on Python 3.13 with Streamlit 1.68, pandas 3.0, SQLAlchemy 2.1, ReportLab 5.0, OpenPyXL 3.1, pdfplumber and Tesseract 5.3.

The application was also tested end to end in a real browser (headless Chromium driving `streamlit run app.py`). That run covered loading the samples, visiting every page, uploading `meridian_ridge_fictional.xlsx`, building and confirming the dataset, and downloading the PDF, Excel and CSV exports. It also saved an edit of the active company through manual entry, saved an analysis snapshot, and confirmed that a "Depreciation" add-back triggers the double-counting warning.

## Required verification checklist (final project requirements)

| Requirement | How it is verified | Result |
|---|---|---|
| All financial calculations are correct | `test_formulas_match_definitions`, `test_balance_sheet_ratios`, `test_safe_div` recompute each formula independently | Pass |
| Revenue increases every year (sample) | `test_revenue_increases_every_year`: $5.0M → $5.75M → $6.6M → $7.7M → $9.0M | Pass |
| Gross profit increases alongside revenue | `test_gross_profit_increases_with_revenue`: GP growth > 0 in every year | Pass |
| EBITDA increases from $700,000 to $1.26 million | `test_ebitda_700k_to_1_26m`: exact equality, FY2021 = 700,000 and FY2025 = 1,260,000 | Pass |
| Profitability remains relatively stable | `test_profitability_relatively_stable`: EBITDA margin 14.0–14.1%, gross margin 40.0% | Pass |
| Financial statements are internally consistent | `test_sample_internally_consistent`, `test_cash_roll_forward`: GP, operating income, net income, CFO build, FCF, A = L + E and the cash roll-forward all tie in every year, with zero validation errors or warnings | Pass |
| Charts display the correct information | Charts read directly from the same `MetricResult` the tables use; `test_every_page_renders` renders every chart page; screenshots were checked by eye | Pass |
| Excel uploads work | `test_sample_xlsx_upload_reproduces_sample` (multi-sheet), `test_transposed_layout`, `test_fiscal_year_end_dates`, plus the browser upload | Pass |
| CSV uploads work | `test_sample_csv_upload`, `test_messy_csv_negative_expenses_and_aliases`, `test_tidy_long_layout`, `test_single_sheet_with_sections_maps_cash_flow_twins` | Pass |
| Manual data entry works | `test_manual_entry_new_company`, `test_manual_edit_updates_and_rederives`, `test_manual_entry_adds_year`, plus the browser save | Pass |
| EBITDA adjustments calculate correctly | `test_ebitda_adjustments_calculate` (1,260,000 + 130,000 = 1,390,000), `test_verified_vs_rejected_adjustments`, `test_reported_ebitda_preserved`, `test_adjustment_validation` | Pass |
| Risk flags respond to actual financial metrics | `test_risk_flags_respond_to_data` (sample A has no warnings; sample B flags negative FCF and declining EBITDA margin), `test_negative_working_capital_is_warning` | Pass |
| Company comparisons produce accurate results | `test_comparison_accuracy`: values match each company's own metrics, and the June vs December fiscal year end is flagged | Pass |
| PDF, Excel and CSV exports work | `test_pdf_export`, `test_excel_export_has_required_sheets`, `test_csv_exports` | Pass |
| Saved company records can be retrieved | `test_database_roundtrip_and_isolation`: round trip of values, sources, adjustments, analyses and report records; updating company A leaves B untouched; a duplicate-name save is refused | Pass |

## Data-accuracy safeguards under test

| Safeguard | Test |
|---|---|
| Missing values never become zero | `test_missing_values_not_zero`, `test_parse_number_missing_is_nan_not_zero`, `test_messy_csv...` (cash stays NaN) |
| Division by zero is handled | `test_zero_revenue_no_division_error` |
| Negative values handled correctly | `test_parse_number` (parentheses, trailing minus), `test_negative_base_growth_not_meaningful`, `test_negative_equity_de_not_meaningful` |
| Expense sign detection | `test_messy_csv_negative_expenses_and_aliases` (all-negative COGS converted and logged) |
| No double-counting of D&A | `test_opex_including_da_restated` |
| Duplicate periods and line items | `test_conflicting_duplicates_block_build`, `test_identical_duplicates_counted_once` |
| Uncertain mappings need confirmation | `test_uncertain_mapping_flagged`, `test_uncertain_mapping_excluded_until_confirmed` |
| Naming conventions mapped | `test_exact_mappings` (Sales, Net Sales, Total Revenue, SG&A and others) |
| Mismatched periods never compared | `test_quarterly_growth_uses_same_quarter_prior_year`, `test_mixed_annual_quarterly_only_selected_imported`, `test_growth_skips_year_gaps`, `test_first_period_growth_is_not_zero` |
| Total debt not guessed | `test_total_debt_requires_both_components` |
| Non-calendar fiscal years | `test_fiscal_year_end_dates` |
| Narrative only states what the data supports | `test_report_text_supported_by_data` (sample B's summary does *not* claim gross profit grew alongside revenue) |
| Every page renders without errors | `test_every_page_renders`, `test_switch_company_and_periods` |

## PDF Financial Statement Extraction Module

Test data: `data/sample_company/meridian_ridge_annual_report_fictional.pdf`, a six-page fictional annual report generated by `modules/sample_pdf.py`. It has:
- a cover page;
- an MD&A page with a "Selected Financial Data" summary table;
- the statements of operations, in thousands, with parentheses, dashes and an EPS line;
- a balance sheet with "December 31, 2025" dated columns and section captions;
- a cash flow statement that continues onto a second page, sharing that page with a supplemental table.

Its scanned twin (`..._SCANNED_fictional.pdf`) is the same report rendered to images with no text layer. Further edge cases are generated inside `tests/test_pdf_extraction.py`.

| Requirement | Test | Result |
|---|---|---|
| Test PDF extraction | `test_statements_located_and_classified`, `test_multiple_tables_on_one_page`, `test_values_match_source_figures` (revenue $9.0M from "9,000 (in thousands)", EBITDA $1.26M, capex stored as a positive amount spent, investing flow kept negative, financing flow read from the continuation page) | Pass |
| Test scanned PDF OCR | `test_scanned_pdf_ocr_matches_text` (6 of 6 pages detected as scanned and read by OCR; values identical to the text extraction; tagged *Reported (PDF, OCR)*), `test_scanned_pdf_without_ocr_is_reported`, `test_ocr_digit_cleanup` | Pass |
| Test CSV and XLSX exports | `test_statement_exports` (sheets Income Statement / Balance Sheet / Cash Flow Statement + Source Trace; one CSV per statement), and both downloaded through the browser | Pass |
| Test integration with existing financial calculations | `test_values_match_source_figures`, `test_millions_dates_header_and_da_from_cash_flow`, plus the browser run: the imported PDF company populated Overview, Statements, Reports | Pass |
| Test missing and incorrectly extracted values | `test_dash_is_flagged_not_zero`, `test_missing_metric_left_blank`, `test_user_corrections_are_tagged`, `test_change_category_and_units`, `test_correct_fiscal_years`, `test_conflicting_duplicates_stop_build`, `test_units_not_stated_flagged`, `test_prose_with_years_is_not_a_table`, `test_corrupted_pdf_handled` | Pass |
| Test importing multiple companies | `test_multiple_companies_isolated_in_database`, and in the browser "PDF Test Co" (text PDF) and "Scanned Co" (OCR) were imported side by side | Pass |
| Test adding additional reporting years | `test_add_years_without_overwriting` (FY2021-22 added, blanks filled, differing values reported but not changed, growth recalculated), `test_replace_mode_overwrites`, `test_merge_rejects_period_mismatch` | Pass |
| Test that existing features still work | All 90 original tests still pass; `test_every_page_renders` covers the new navigation; `test_old_database_is_migrated` covers databases from the earlier version | Pass |
| Duplicates from summary tables | `test_duplicates_from_summary_tables_excluded`, `test_opex_total_preferred_and_restated` | Pass |
| Traceability | `test_provenance_traces_to_page` (file, page, printed text and units recorded for each value) | Pass |
| Quarterly vs annual | `test_quarterly_and_ytd_columns` ("Three Months Ended March 31" becomes FY2025 Q1; nine-month columns excluded) | Pass |

**Browser run (headless Chromium against `streamlit run app.py`).** Checked by driving the running app:
- Uploaded the text PDF, extracted it, built the statements and downloaded the XLSX and a CSV.
- Approved it as a new company; the app opened the Company Overview.
- Uploaded the 5-year sample Excel file into the same company with "Add new years only". FY2021 and FY2022 were added and 17 blanks filled; the 18 rounding differences (the PDF is in thousands) were left unchanged and listed.
- Imported the scanned PDF as a second company. OCR ran on all 6 pages, and the "I have checked the OCR-flagged lines" confirmation was required before building.
- Generated a PDF report and viewed the source trace on the statement pages.

**Not tested:** real third-party annual reports or 10-K filings. This environment cannot download them, so extraction accuracy on real filings has not been measured. See the limitations in the README.

## Appearance (light/dark, phone layout)

| Check | Test / method | Result |
|---|---|---|
| Light and dark themes defined; palettes complete | `test_config_defines_light_and_dark_themes`, `test_both_palettes_complete` | Pass |
| Every page renders in the phone layout | `test_dark_and_phone_pages_render` | Pass |
| Charts follow the theme; sparklines | `test_charts_follow_theme`, `test_sparkline_svg`, `test_layout_override` | Pass |
| Browser: theme switch keeps open companies | Desktop and iPhone 14 emulation: switched Light → Dark, companies still loaded, URL keeps its workspace token | Pass |
| Chart colours | Validated with a colour-blindness and contrast checker in both themes (6 series, all checks pass in dark; light passes with a contrast warning, mitigated by tables beside every chart) | Pass |

## Home screen

| Check | Test / method | Result |
|---|---|---|
| One-step import of PDF, Excel and CSV | `test_quick_import_pdf`, `test_quick_import_excel_and_csv` | Pass |
| Bad files and conflicting duplicates give plain-English errors and route to line-by-line review | `test_quick_import_bad_files`, `test_quick_import_conflict_sends_to_review` | Pass |
| Start screen, sample data, options hub and tile navigation | `test_home_and_hub_render` | Pass |
| Browser: upload PDF on Home → "Here's what we found" → approve → hub → open a page | Desktop 1920px and iPhone 14 emulation | Pass |

## Full test list

```
tests/test_app_pages.py::test_every_page_renders
tests/test_app_pages.py::test_navigation_groups
tests/test_app_pages.py::test_upload_page_without_companies
tests/test_app_pages.py::test_switch_company_and_periods
tests/test_calculations.py::test_sample_has_five_years
tests/test_calculations.py::test_revenue_increases_every_year
tests/test_calculations.py::test_gross_profit_increases_with_revenue
tests/test_calculations.py::test_ebitda_700k_to_1_26m
tests/test_calculations.py::test_profitability_relatively_stable
tests/test_calculations.py::test_sample_internally_consistent
tests/test_calculations.py::test_cash_roll_forward
tests/test_calculations.py::test_second_sample_consistent
tests/test_calculations.py::test_formulas_match_definitions
tests/test_calculations.py::test_balance_sheet_ratios
tests/test_calculations.py::test_first_period_growth_is_not_zero
tests/test_calculations.py::test_safe_div
tests/test_calculations.py::test_missing_values_not_zero
tests/test_calculations.py::test_zero_revenue_no_division_error
tests/test_calculations.py::test_negative_base_growth_not_meaningful
tests/test_calculations.py::test_negative_equity_de_not_meaningful
tests/test_calculations.py::test_total_debt_requires_both_components
tests/test_calculations.py::test_growth_skips_year_gaps
tests/test_calculations.py::test_ebitda_adjustments_calculate
tests/test_calculations.py::test_verified_vs_rejected_adjustments
tests/test_calculations.py::test_reported_ebitda_preserved
tests/test_calculations.py::test_adjustment_validation
tests/test_calculations.py::test_risk_flags_respond_to_data
tests/test_calculations.py::test_negative_working_capital_is_warning
tests/test_data_processing.py::test_parse_number[1,234-1234.0]
tests/test_data_processing.py::test_parse_number[(1,234)--1234.0]
tests/test_data_processing.py::test_parse_number[$5,000-5000.0]
tests/test_data_processing.py::test_parse_number[-75--75.0]
tests/test_data_processing.py::test_parse_number[1.5M-1500000.0]
tests/test_data_processing.py::test_parse_number[450k-450000.0]
tests/test_data_processing.py::test_parse_number[ 12 -12.0]
tests/test_data_processing.py::test_parse_number[3.5-3.5]
tests/test_data_processing.py::test_parse_number[100---100.0]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[-]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[\u2014]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[n/a]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[None]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[N/A]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[abc]
tests/test_data_processing.py::test_parse_number_missing_is_nan_not_zero[12%]
tests/test_data_processing.py::test_parse_period[2021-FY2021-annual]
tests/test_data_processing.py::test_parse_period[FY2022-FY2022-annual]
tests/test_data_processing.py::test_parse_period[FY 23-FY2023-annual]
tests/test_data_processing.py::test_parse_period[Q1 2024-FY2024 Q1-quarterly]
tests/test_data_processing.py::test_parse_period[2024 Q3-FY2024 Q3-quarterly]
tests/test_data_processing.py::test_parse_period[1Q24-FY2024 Q1-quarterly]
tests/test_data_processing.py::test_parse_period[2025E-FY2025 (E)-annual]
tests/test_data_processing.py::test_parse_period[Dec-23-FY2023-annual]
tests/test_data_processing.py::test_non_periods[Revenue]
tests/test_data_processing.py::test_non_periods[Total]
tests/test_data_processing.py::test_non_periods[abc]
tests/test_data_processing.py::test_non_periods[5000000]
tests/test_data_processing.py::test_non_periods[None]
tests/test_data_processing.py::test_exact_mappings[Sales-revenue]
tests/test_data_processing.py::test_exact_mappings[Net Sales-revenue]
tests/test_data_processing.py::test_exact_mappings[Total Revenue-revenue]
tests/test_data_processing.py::test_exact_mappings[Cost of sales-cogs]
tests/test_data_processing.py::test_exact_mappings[SG&A-operating_expenses]
tests/test_data_processing.py::test_exact_mappings[Depreciation & Amortization-depreciation_amortization]
tests/test_data_processing.py::test_exact_mappings[Total Stockholders' Equity-shareholders_equity]
tests/test_data_processing.py::test_exact_mappings[Net cash provided by operating activities-operating_cash_flow]
tests/test_data_processing.py::test_exact_mappings[Purchase of property and equipment-capex]
tests/test_data_processing.py::test_uncertain_mapping_flagged
tests/test_data_processing.py::test_cash_flow_twin_mapping
tests/test_data_processing.py::test_manual_entry_new_company
tests/test_data_processing.py::test_manual_edit_updates_and_rederives
tests/test_data_processing.py::test_manual_entry_adds_year
tests/test_home.py::test_quick_import_pdf
tests/test_home.py::test_quick_import_excel_and_csv
tests/test_home.py::test_quick_import_bad_files
tests/test_home.py::test_quick_import_conflict_sends_to_review
tests/test_home.py::test_home_and_hub_render
tests/test_pdf_extraction.py::test_statements_located_and_classified
tests/test_pdf_extraction.py::test_multiple_tables_on_one_page
tests/test_pdf_extraction.py::test_values_match_source_figures
tests/test_pdf_extraction.py::test_duplicates_from_summary_tables_excluded
tests/test_pdf_extraction.py::test_opex_total_preferred_and_restated
tests/test_pdf_extraction.py::test_dash_is_flagged_not_zero
tests/test_pdf_extraction.py::test_provenance_traces_to_page
tests/test_pdf_extraction.py::test_user_corrections_are_tagged
tests/test_pdf_extraction.py::test_change_category_and_units
tests/test_pdf_extraction.py::test_correct_fiscal_years
tests/test_pdf_extraction.py::test_conflicting_duplicates_stop_build
tests/test_pdf_extraction.py::test_scanned_pdf_ocr_matches_text
tests/test_pdf_extraction.py::test_scanned_pdf_without_ocr_is_reported
tests/test_pdf_extraction.py::test_ocr_digit_cleanup
tests/test_pdf_extraction.py::test_millions_dates_header_and_da_from_cash_flow
tests/test_pdf_extraction.py::test_units_not_stated_flagged
tests/test_pdf_extraction.py::test_quarterly_and_ytd_columns
tests/test_pdf_extraction.py::test_prose_with_years_is_not_a_table
tests/test_pdf_extraction.py::test_corrupted_pdf_handled
tests/test_pdf_extraction.py::test_missing_metric_left_blank
tests/test_pdf_extraction.py::test_statement_exports
tests/test_pdf_extraction.py::test_add_years_without_overwriting
tests/test_pdf_extraction.py::test_replace_mode_overwrites
tests/test_pdf_extraction.py::test_merge_rejects_period_mismatch
tests/test_pdf_extraction.py::test_multiple_companies_isolated_in_database
tests/test_pdf_extraction.py::test_old_database_is_migrated
tests/test_reports.py::test_pdf_export
tests/test_reports.py::test_excel_export_has_required_sheets
tests/test_reports.py::test_csv_exports
tests/test_reports.py::test_report_text_supported_by_data
tests/test_reports.py::test_comparison_accuracy
tests/test_reports.py::test_database_roundtrip_and_isolation
tests/test_theme.py::test_both_palettes_complete
tests/test_theme.py::test_config_defines_light_and_dark_themes
tests/test_theme.py::test_sparkline_svg
tests/test_theme.py::test_layout_override
tests/test_theme.py::test_charts_follow_theme
tests/test_theme.py::test_dark_and_phone_pages_render
tests/test_uploads.py::test_sample_xlsx_upload_reproduces_sample
tests/test_uploads.py::test_sample_csv_upload
tests/test_uploads.py::test_messy_csv_negative_expenses_and_aliases
tests/test_uploads.py::test_transposed_layout
tests/test_uploads.py::test_tidy_long_layout
tests/test_uploads.py::test_single_sheet_with_sections_maps_cash_flow_twins
tests/test_uploads.py::test_uncertain_mapping_excluded_until_confirmed
tests/test_uploads.py::test_conflicting_duplicates_block_build
tests/test_uploads.py::test_identical_duplicates_counted_once
tests/test_uploads.py::test_opex_including_da_restated
tests/test_uploads.py::test_quarterly_growth_uses_same_quarter_prior_year
tests/test_uploads.py::test_mixed_annual_quarterly_only_selected_imported
tests/test_uploads.py::test_fiscal_year_end_dates
tests/test_uploads.py::test_unreadable_files
```

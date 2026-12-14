"""Central configuration: canonical financial fields, label aliases, thresholds, styling.

Every financial line item used anywhere in the application is defined once here.
Uploaded labels are mapped onto these canonical keys.
"""
from pathlib import Path

APP_NAME = "Financial Diligence Tool"
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SAMPLE_DIR = DATA_DIR / "sample_company"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "fsa.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

# ---------------------------------------------------------------------------
# Canonical fields
# key: (statement, display label, is_expense, aliases)
# is_expense=True means the item reduces profit / cash and is stored as a
# POSITIVE magnitude internally (e.g. COGS 600,000 not -600,000).
# ---------------------------------------------------------------------------
INCOME_STATEMENT = "Income Statement"
BALANCE_SHEET = "Balance Sheet"
CASH_FLOW = "Cash Flow Statement"

FIELDS = {
    # ---------------- Income statement ----------------
    "revenue": (INCOME_STATEMENT, "Revenue", False, [
        "revenue", "revenues", "total revenue", "total revenues", "sales", "net sales",
        "total sales", "net revenue", "net revenues", "turnover", "gross sales less returns",
        "operating revenue", "total net revenue", "total net sales", "net revenues", "total net revenues", "sales revenue", "revenue net"]),
    "cogs": (INCOME_STATEMENT, "Cost of Goods Sold", True, [
        "cost of goods sold", "cogs", "cost of sales", "cost of revenue", "cost of revenues",
        "cost of goods", "direct costs", "cost of services", "cost of products sold", "total cost of sales", "total cost of revenue", "total cost of revenues", "cost of net revenues"]),
    "gross_profit": (INCOME_STATEMENT, "Gross Profit", False, [
        "gross profit", "gross income", "gross profit loss"]),
    "operating_expenses": (INCOME_STATEMENT, "Operating Expenses (excl. D&A)", True, [
        "operating expenses", "opex", "total operating expenses", "sg&a",
        "selling general and administrative", "selling general & administrative",
        "selling general and administrative expenses", "sga", "overhead",
        "operating expenses excl d&a", "operating expenses excluding d&a", "selling general and administrative expense", "selling general and administrative expenses net", "total selling general and administrative expenses"]),
    "depreciation_amortization": (INCOME_STATEMENT, "Depreciation & Amortization", True, [
        "depreciation and amortization", "depreciation & amortization", "d&a", "da",
        "depreciation", "depreciation amortization", "depreciation and amortisation",
        "amortization and depreciation", "depreciation and amortization expense", "depreciation amortization and impairment"]),
    "operating_income": (INCOME_STATEMENT, "Operating Income", False, [
        "operating income", "operating profit", "ebit", "income from operations",
        "operating income loss", "profit from operations", "income loss from operations", "operating loss", "total operating income"]),
    "interest_expense": (INCOME_STATEMENT, "Interest Expense", True, [
        "interest expense", "interest expense net", "net interest expense", "interest and debt expense",
        "finance costs"]),
    "taxes": (INCOME_STATEMENT, "Income Taxes", True, [
        "taxes", "income taxes", "income tax expense", "tax expense", "provision for income taxes",
        "income tax", "tax provision", "provision for income taxes benefit", "income tax provision", "income tax expense benefit", "provision benefit for income taxes"]),
    "net_income": (INCOME_STATEMENT, "Net Income", False, [
        "net income", "net profit", "net earnings", "profit after tax", "net income loss",
        "net loss", "net profit after tax", "profit for the year", "net income attributable to the company", "net earnings loss"]),
    # ---------------- Balance sheet ----------------
    "cash": (BALANCE_SHEET, "Cash & Cash Equivalents", False, [
        "cash and cash equivalents", "cash & cash equivalents", "cash", "cash and equivalents",
        "cash & equivalents"]),
    "accounts_receivable": (BALANCE_SHEET, "Accounts Receivable", False, [
        "accounts receivable", "receivables", "trade receivables", "a/r", "ar",
        "accounts receivable net", "trade and other receivables", "accounts receivable net of allowance", "trade accounts receivable", "trade receivables net", "receivables net"]),
    "inventory": (BALANCE_SHEET, "Inventory", False, [
        "inventory", "inventories", "merchandise inventory", "inventories net", "merchandise inventories"]),
    "current_assets": (BALANCE_SHEET, "Total Current Assets", False, [
        "current assets", "total current assets"]),
    "total_assets": (BALANCE_SHEET, "Total Assets", False, [
        "total assets", "assets total", "assets"]),
    "accounts_payable": (BALANCE_SHEET, "Accounts Payable", False, [
        "accounts payable", "payables", "trade payables", "a/p", "ap", "trade and other payables", "accounts payable trade"]),
    "current_liabilities": (BALANCE_SHEET, "Total Current Liabilities", False, [
        "current liabilities", "total current liabilities"]),
    "total_liabilities": (BALANCE_SHEET, "Total Liabilities", False, [
        "total liabilities", "liabilities total", "liabilities"]),
    "short_term_debt": (BALANCE_SHEET, "Short-Term Debt", False, [
        "short term debt", "short-term debt", "current portion of long term debt",
        "current portion of long-term debt", "short term borrowings", "current debt",
        "line of credit", "notes payable current", "current portion of long term debt net", "current maturities of long term debt", "short term borrowings and current portion of long term debt"]),
    "long_term_debt": (BALANCE_SHEET, "Long-Term Debt", False, [
        "long term debt", "long-term debt", "long term borrowings", "term loan",
        "long-term debt net of current portion", "non current debt", "notes payable", "long term debt net", "long term debt less current portion", "long term debt excluding current portion", "long term debt net of current portion"]),
    "shareholders_equity": (BALANCE_SHEET, "Shareholders' Equity", False, [
        "shareholders equity", "shareholders' equity", "stockholders equity",
        "stockholders' equity", "total equity", "owners equity", "owner's equity",
        "total shareholders equity", "total stockholders equity", "equity", "members equity", "total equity attributable to shareholders", "total members equity"]),
    # ---------------- Cash flow ----------------
    "cf_net_income": (CASH_FLOW, "Net Income (Cash Flow Statement)", False, [
        "net income cf", "net income (cash flow)", "net income cash flow"]),
    "cf_depreciation_amortization": (CASH_FLOW, "D&A (Cash Flow Statement)", False, [
        "d&a cf", "depreciation and amortization (cash flow)", "depreciation cf"]),
    "change_working_capital": (CASH_FLOW, "Change in Working Capital", False, [
        "changes in working capital", "change in working capital", "working capital changes",
        "changes in operating assets and liabilities", "change in net working capital"]),
    "operating_cash_flow": (CASH_FLOW, "Operating Cash Flow", False, [
        "operating cash flow", "cash from operations", "cash flow from operations",
        "net cash provided by operating activities", "net cash from operating activities",
        "cash flows from operating activities", "cfo", "net cash from operations", "net cash provided by operating activities", "cash generated by operating activities", "net cash provided by used in operating activities", "net cash used in operating activities", "net cash flows from operating activities"]),
    "investing_cash_flow": (CASH_FLOW, "Investing Cash Flow", False, [
        "investing cash flow", "cash from investing", "cash flow from investing",
        "net cash used in investing activities", "net cash from investing activities",
        "cash flows from investing activities", "cfi", "cash used in investing activities", "net cash provided by used in investing activities", "net cash provided by investing activities", "cash generated by used in investing activities", "net cash flows used in investing activities"]),
    "capex": (CASH_FLOW, "Capital Expenditures", True, [
        "capital expenditures", "capex", "capital expenditure", "purchase of property and equipment",
        "purchases of property plant and equipment", "purchase of fixed assets",
        "additions to property and equipment", "purchases of property and equipment", "purchases of property plant and equipment", "payments for acquisition of property plant and equipment", "capital expenditures including capitalized software", "purchase of property plant and equipment"]),
    "financing_cash_flow": (CASH_FLOW, "Financing Cash Flow", False, [
        "financing cash flow", "cash from financing", "cash flow from financing",
        "net cash used in financing activities", "net cash from financing activities",
        "cash flows from financing activities", "cff", "net cash used in financing activities", "net cash provided by used in financing activities", "net cash provided by financing activities", "cash used in financing activities", "net cash flows used in financing activities"]),
    "free_cash_flow": (CASH_FLOW, "Free Cash Flow", False, [
        "free cash flow", "fcf"]),
}

FIELD_KEYS = list(FIELDS.keys())
FIELD_LABELS = {k: v[1] for k, v in FIELDS.items()}
FIELD_STATEMENT = {k: v[0] for k, v in FIELDS.items()}
EXPENSE_FIELDS = {k for k, v in FIELDS.items() if v[2]}
STATEMENT_FIELDS = {
    s: [k for k in FIELD_KEYS if FIELD_STATEMENT[k] == s]
    for s in (INCOME_STATEMENT, BALANCE_SHEET, CASH_FLOW)
}

# Fields that appear on both IS and CFS under the same name ("Net income",
# "Depreciation and amortization"). When the label sits on a cash-flow sheet,
# it maps to the cf_ variant.
CASH_FLOW_TWINS = {"net_income": "cf_net_income",
                   "depreciation_amortization": "cf_depreciation_amortization"}

# Labels that look like mapped items but are not (never auto-mapped)
IGNORE_LABELS = [
    "total liabilities and shareholders equity", "total liabilities and stockholders equity",
    "total liabilities and equity", "total liabilities and owners equity", "total liabilities and members equity",
    "income before income taxes", "income before provision for income taxes", "income before taxes",
    "comprehensive income", "total comprehensive income", "net income per share", "basic", "diluted",
    "net increase in cash and cash equivalents", "net decrease in cash and cash equivalents",
    "net increase decrease in cash and cash equivalents", "cash and cash equivalents at beginning of year",
    "cash and cash equivalents beginning of year", "cash and cash equivalents end of year",
    "cash and cash equivalents at end of year", "cash at beginning of year", "cash at end of year",
    "total other income expense", "other income expense net", "total costs and expenses",
]

# Minimum fields for the core analysis
CORE_FIELDS = ["revenue", "cogs", "operating_income", "depreciation_amortization", "net_income"]

# ---------------------------------------------------------------------------
# Value-source labels (every number in the app carries one of these)
# ---------------------------------------------------------------------------
SRC_REPORTED = "Reported"          # came from an uploaded statement
SRC_USER = "User-entered"          # typed into manual entry or edited by user
SRC_CALCULATED = "Calculated"      # derived by the application from other values
SRC_SAMPLE = "Fictional sample"    # built-in illustrative data
SRC_PDF = "Reported (PDF)"         # extracted from a PDF's text layer
SRC_OCR = "Reported (PDF, OCR)"    # extracted from a scanned page with OCR

# ---------------------------------------------------------------------------
# Tolerances & heuristic thresholds (transparent, shown in the UI)
# ---------------------------------------------------------------------------
TOLERANCE_ABS = 1.0          # currency units
TOLERANCE_REL = 0.005        # 0.5% relative
MAPPING_FUZZY_CUTOFF = 0.80  # difflib ratio required to *suggest* a fuzzy mapping

RISK_THRESHOLDS = {
    "margin_change_pts_review": 2.0,     # pts of margin movement worth review
    "margin_change_pts_warning": 5.0,    # pts of margin decline treated as a warning sign
    "current_ratio_warning": 1.0,
    "current_ratio_review": 1.2,
    "debt_to_equity_review": 1.5,
    "debt_to_equity_warning": 3.0,
    "debt_to_ebitda_review": 3.0,
    "debt_to_ebitda_warning": 4.5,
    "cfo_to_ni_review": 0.8,
    "cfo_to_ni_warning": 0.5,
    "opex_growth_gap_pts": 2.0,          # opex growth exceeding revenue growth by this many pts
    "adjustments_pct_ebitda_review": 20.0,
}

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------
COLORS = {
    "navy": "#1F3A5F",
    "blue": "#3C6E9F",
    "teal": "#3A8C84",
    "slate": "#6B7A8F",
    "light": "#E8EDF3",
    "green": "#2E7D4F",
    "red": "#B23A3A",
    "amber": "#B7791F",
    "grid": "#D9DEE5",
    "text": "#1E2A38",
}
SERIES_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]  # validated categorical order

# Navigation: (key, label) grouped by function
NAV_GROUPS = [
    ("Start", [("home", "Home")]),
    ("Data", [("upload", "Upload & review"), ("database", "Saved companies")]),
    ("Analysis", [("overview", "Overview"), ("statements", "Financial statements"),
                  ("performance", "Trends"), ("ebitda", "Adjust earnings (EBITDA)"),
                  ("risk", "Red flags"), ("comparison", "Compare companies")]),
    ("Reporting", [("reports", "Download reports")]),
]
NAV_ICONS = {"home": ":material/home:", "upload": ":material/upload_file:", "database": ":material/database:",
             "overview": ":material/dashboard:", "statements": ":material/table_chart:",
             "performance": ":material/trending_up:", "ebitda": ":material/tune:", "risk": ":material/flag:",
             "comparison": ":material/compare_arrows:", "reports": ":material/description:"}
PAGES = {k: label for _, items in NAV_GROUPS for k, label in items}
STATEMENT_SUBNAV = ["Income Statement", "Balance Sheet", "Cash Flow Statement"]

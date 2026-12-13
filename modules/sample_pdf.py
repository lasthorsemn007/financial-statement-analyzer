"""Generates a FICTIONAL annual-report PDF (and a scanned, image-only copy) from the
sample company, laid out like a real filing: cover page, MD&A table, statements of
operations, balance sheet, a cash flow statement that continues onto a second page,
figures "in thousands", parentheses for negatives, dashes for nil amounts and a
supplemental table sharing a page with the cash flow statement.

Used for the in-app demo and by the PDF extraction tests.
"""
from __future__ import annotations

import io

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from modules.sample_data import SAMPLE_A_META, sample_a_table

W, H = letter
LEFT, COLS3, COLS2 = 72, [380, 455, 530], [430, 530]


def _num(v, k=1000.0):
    if v is None:
        return "—"
    x = round(v / k)
    if x == 0:
        return "—"
    return f"({abs(x):,})" if x < 0 else f"{x:,}"


class _Doc:
    def __init__(self):
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=letter)
        self.c.setTitle("Meridian Ridge Components - Annual Report 2025 (Fictional)")
        self.y = H - 72

    def text(self, s, size=9, bold=False, x=LEFT, dy=13):
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(x, self.y, s)
        self.y -= dy

    def center(self, s, size=11, bold=True, dy=15):
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawCentredString(W / 2, self.y, s)
        self.y -= dy

    def row(self, label, values, cols, bold=False, indent=0, dollar=False):
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", 9)
        self.c.drawString(LEFT + indent, self.y, label)
        for v, x in zip(values, cols):
            if dollar:
                self.c.drawString(x - 62, self.y, "$")
            self.c.drawRightString(x, self.y, v)
        self.y -= 13

    def header(self, labels, cols):
        self.c.setFont("Helvetica-Bold", 9)
        for l, x in zip(labels, cols):
            self.c.drawRightString(x, self.y, l)
        self.y -= 16

    def footer(self, n):
        self.c.setFont("Helvetica", 7)
        self.c.drawCentredString(W / 2, 40, f"FICTIONAL ILLUSTRATIVE DATA - NOT A REAL COMPANY  |  {n}")

    def page(self, n):
        self.footer(n)
        self.c.showPage()
        self.y = H - 72

    def pdf(self) -> bytes:
        self.c.save()
        return self.buf.getvalue()


def annual_report_pdf() -> bytes:
    t = sample_a_table()
    yrs = [2025, 2024, 2023]
    g = lambda f, ys=yrs: [_num(t.at[f, y]) for y in ys]
    d = _Doc()
    # 1 cover
    d.y = H - 250
    d.center("MERIDIAN RIDGE COMPONENTS, INC.", 18)
    d.center("(Fictional Sample Company)", 11, False)
    d.y -= 20
    d.center("2025 ANNUAL REPORT", 14)
    d.y -= 40
    d.center("All names and figures in this document are fictional and for demonstration only.", 9, False)
    d.page(1)
    # 2 MD&A with a selected-data table (should NOT be used as a statement)
    d.text("MANAGEMENT'S DISCUSSION AND ANALYSIS", 12, True, dy=20)
    for line in ["Net sales increased 16.9% in 2025, driven by higher volumes across our distribution regions.",
                 "Gross margin was stable at 40.0% as pricing kept pace with component costs. The table below",
                 "summarizes selected results for the last three fiscal years."]:
        d.text(line)
    d.y -= 10
    d.text("Selected Financial Data (in thousands)", 10, True, dy=18)
    d.header([str(y) for y in yrs], COLS3)
    d.row("Net sales", g("revenue"), COLS3)
    d.row("Gross profit", g("gross_profit"), COLS3)
    d.row("Net income", g("net_income"), COLS3)
    d.page(2)
    # 3 Statements of operations
    d.center("MERIDIAN RIDGE COMPONENTS, INC.")
    d.center("CONSOLIDATED STATEMENTS OF OPERATIONS")
    d.center("(In thousands, except per share data)", 9, False, dy=22)
    d.c.setFont("Helvetica-Bold", 9)
    d.c.drawRightString(COLS3[-1], d.y, "Year Ended December 31,")
    d.y -= 13
    d.header([str(y) for y in yrs], COLS3)
    d.row("Net sales", g("revenue"), COLS3, dollar=True)
    d.row("Cost of sales", g("cogs"), COLS3)
    d.row("Gross profit", g("gross_profit"), COLS3, bold=True)
    d.text("Operating expenses:", 9, False, dy=13)
    d.row("Selling, general and administrative", g("operating_expenses"), COLS3, indent=12)
    d.row("Depreciation and amortization", g("depreciation_amortization"), COLS3, indent=12)
    tot = [_num(t.at["operating_expenses", y] + t.at["depreciation_amortization", y]) for y in yrs]
    d.row("Total operating expenses", tot, COLS3, indent=12)
    d.row("Operating income", g("operating_income"), COLS3, bold=True)
    d.row("Interest expense", [f"({x})" for x in g("interest_expense")], COLS3)
    d.row("Other income (expense), net", ["—", "—", "—"], COLS3)
    pbt = [_num(t.at["operating_income", y] - t.at["interest_expense", y]) for y in yrs]
    d.row("Income before income taxes", pbt, COLS3)
    d.row("Provision for income taxes", g("taxes"), COLS3)
    d.row("Net income", g("net_income"), COLS3, bold=True, dollar=True)
    d.y -= 8
    d.text("Net income per share:", 9, False)
    d.row("Basic", [f"{t.at['net_income', y] / 1_000_000:.2f}" for y in yrs], COLS3, indent=12)
    d.page(3)
    # 4 Balance sheet (two dated columns)
    b = [2025, 2024]
    gb = lambda f: [_num(t.at[f, y]) for y in b]
    d.center("MERIDIAN RIDGE COMPONENTS, INC.")
    d.center("CONSOLIDATED BALANCE SHEETS")
    d.center("(In thousands)", 9, False, dy=22)
    d.header(["December 31, 2025", "December 31, 2024"], COLS2)
    d.text("ASSETS", 9, True)
    d.text("Current assets:", 9)
    d.row("Cash and cash equivalents", gb("cash"), COLS2, indent=12, dollar=True)
    d.row("Accounts receivable, net", gb("accounts_receivable"), COLS2, indent=12)
    d.row("Inventories", gb("inventory"), COLS2, indent=12)
    d.row("Total current assets", gb("current_assets"), COLS2, bold=True)
    ppe = [_num(t.at["total_assets", y] - t.at["current_assets", y]) for y in b]
    d.row("Property and equipment, net", ppe, COLS2)
    d.row("Total assets", gb("total_assets"), COLS2, bold=True, dollar=True)
    d.y -= 6
    d.text("LIABILITIES AND SHAREHOLDERS' EQUITY", 9, True)
    d.text("Current liabilities:", 9)
    d.row("Accounts payable", gb("accounts_payable"), COLS2, indent=12, dollar=True)
    d.row("Current portion of long-term debt", gb("short_term_debt"), COLS2, indent=12)
    d.row("Total current liabilities", gb("current_liabilities"), COLS2, bold=True)
    d.row("Long-term debt, net of current portion", gb("long_term_debt"), COLS2)
    d.row("Total liabilities", gb("total_liabilities"), COLS2, bold=True)
    d.text("Shareholders' equity:", 9)
    d.row("Common stock and retained earnings", gb("shareholders_equity"), COLS2, indent=12)
    d.row("Total shareholders' equity", gb("shareholders_equity"), COLS2, bold=True)
    d.row("Total liabilities and shareholders' equity", gb("total_assets"), COLS2, bold=True, dollar=True)
    d.page(4)
    # 5 Cash flows (part 1)
    d.center("MERIDIAN RIDGE COMPONENTS, INC.")
    d.center("CONSOLIDATED STATEMENTS OF CASH FLOWS")
    d.center("(In thousands)", 9, False, dy=22)
    d.c.setFont("Helvetica-Bold", 9)
    d.c.drawRightString(COLS3[-1], d.y, "Year Ended December 31,")
    d.y -= 13
    d.header([str(y) for y in yrs], COLS3)
    d.text("Cash flows from operating activities:", 9, True)
    d.row("Net income", g("cf_net_income"), COLS3, indent=12, dollar=True)
    d.text("Adjustments to reconcile net income to net cash", 9, x=LEFT + 12)
    d.row("provided by operating activities:", ["", "", ""], COLS3, indent=12)
    d.row("Depreciation and amortization", g("cf_depreciation_amortization"), COLS3, indent=24)
    d.row("Changes in working capital", g("change_working_capital"), COLS3, indent=24)
    d.row("Net cash provided by operating activities", g("operating_cash_flow"), COLS3, bold=True)
    d.text("Cash flows from investing activities:", 9, True)
    d.row("Purchases of property and equipment", [f"({x})" for x in g("capex")], COLS3, indent=12)
    d.row("Proceeds from sale of equipment", ["—", "—", "—"], COLS3, indent=12)
    d.row("Net cash used in investing activities", g("investing_cash_flow"), COLS3, bold=True)
    d.page(5)
    # 6 Cash flows (continued) + a separate supplemental table on the same page
    d.center("CONSOLIDATED STATEMENTS OF CASH FLOWS (continued)")
    d.center("(In thousands)", 9, False, dy=22)
    d.header([str(y) for y in yrs], COLS3)
    d.text("Cash flows from financing activities:", 9, True)
    d.row("Repayments of long-term debt", ["(150)"] * 3, COLS3, indent=12)
    div = [_num(-(t.at["financing_cash_flow", y] + 150_000)) for y in yrs]
    d.row("Dividends paid", [f"({x})" for x in div], COLS3, indent=12)
    d.row("Net cash used in financing activities", g("financing_cash_flow"), COLS3, bold=True)
    chg = [_num(t.at["operating_cash_flow", y] + t.at["investing_cash_flow", y] + t.at["financing_cash_flow", y]) for y in yrs]
    d.row("Net increase in cash and cash equivalents", chg, COLS3)
    d.y -= 30
    d.text("Supplemental cash flow information (in thousands)", 10, True, dy=18)
    d.header([str(y) for y in yrs], COLS3)
    d.row("Cash paid for interest", g("interest_expense"), COLS3)
    d.row("Cash paid for income taxes", g("taxes"), COLS3)
    d.page(6)
    return d.pdf()


def scanned_copy(pdf_bytes: bytes, dpi: int = 200) -> bytes:
    """Image-only copy of a PDF (no text layer), imitating a scanned document."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_bytes)
    imgs = [doc[i].render(scale=dpi / 72).to_pil().convert("L") for i in range(len(doc))]
    out = io.BytesIO()
    imgs[0].save(out, format="PDF", save_all=True, append_images=imgs[1:], resolution=dpi)
    return out.getvalue()


NAME = SAMPLE_A_META["name"]

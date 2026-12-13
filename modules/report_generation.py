"""Report content assembly and export (PDF via ReportLab, Excel via OpenPyXL, CSV).

The written analysis is generated from the calculated metrics, observations and
risk findings - no conclusion appears unless the data supports it.
"""
from __future__ import annotations

import calendar
import io
import re
from datetime import date
from typing import Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

import config as C
from modules import balance_sheet, cash_flow, income_statement, observations, risk_assessment
from modules.company_comparison import COMPARE_METRICS, comparability_notes, comparison_table, labelled
from modules.data_processing import CompanyDataset
from modules.ebitda_adjustments import adjustments_frame, bridge
from modules.financial_calculations import (BS_METRICS, CF_METRICS, IS_METRICS, METRIC_LABELS, METRIC_UNITS, METRICS,
                                            MetricResult, cagr, compute_metrics)
from modules.formatting import by_unit, money, money_words, pct
from modules.validation import validate
from modules import visualizations as viz

SUMMARY_METRICS = ["revenue", "revenue_growth", "gross_profit", "gross_margin", "ebitda", "ebitda_margin",
                   "operating_income", "operating_margin", "net_income", "net_margin", "free_cash_flow"]


# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------
def build_content(ds: CompanyDataset, periods: list[str], peers: Optional[list[CompanyDataset]] = None) -> dict:
    mr = compute_metrics(ds, periods)
    obs = observations.generate(ds, mr, periods)
    risks = risk_assessment.assess(ds, mr, periods)
    rc = risk_assessment.counts(risks)
    issues = validate(ds)
    last = periods[-1]
    adj_period = last
    br = bridge(ds, adj_period, ds.adjustments)

    overview = [
        f"Company: {ds.name}",
        f"Industry: {ds.industry or 'Not specified'}",
        f"Reporting periods analysed: {periods[0]} to {last} ({len(periods)} {ds.period_type} periods; "
        f"fiscal year ends in {calendar.month_name[ds.fye_month]})",
        f"Currency: {ds.currency}",
        f"Data source: {'Fictional illustrative sample data' if ds.is_sample else 'Uploaded / user-entered statements'}",
    ]
    exec_summary = [obs["summary"]] if obs["summary"] else []
    rev0, rev1 = mr.get("revenue", periods[0]), mr.get("revenue", last)
    if pd.notna(rev1):
        exec_summary.append(f"In {last}, revenue was {money_words(rev1)}, EBITDA {money_words(mr.get('ebitda', last))} "
                            f"({pct(mr.get('ebitda_margin', last))} margin), net income {money_words(mr.get('net_income', last))} "
                            f"and free cash flow {money_words(mr.get('free_cash_flow', last))}.")
    if ds.periods[last].kind == "annual" and len(periods) > 1:
        c = cagr(rev0, rev1, ds.periods[last].fiscal_year - ds.periods[periods[0]].fiscal_year)
        if pd.notna(c):
            exec_summary.append(f"Revenue compound annual growth over the period was {pct(c)}.")
    exec_summary.append(f"The risk review identified {rc[risk_assessment.WARNING]} warning sign(s) and "
                        f"{rc[risk_assessment.REVIEW]} area(s) requiring further investigation"
                        + (f"; {rc[risk_assessment.NODATA]} indicator(s) could not be assessed for lack of data." if rc[risk_assessment.NODATA] else "."))
    if ds.adjustments and pd.notna(br["reported_ebitda"]):
        exec_summary.append(f"User-entered EBITDA adjustments for {adj_period} total {money(br['total_adjustments'])}, "
                            f"of which {money(br['total_verified'])} is verified. Reported EBITDA "
                            f"({money(br['reported_ebitda'])}) is the basis for all other analysis.")

    # Overall assessment - descriptive only, no score, no recommendation
    overall = []
    warn = [r for r in risks if r["Classification"] == risk_assessment.WARNING]
    rev = [r for r in risks if r["Classification"] == risk_assessment.REVIEW]
    okk = [r for r in risks if r["Classification"] == risk_assessment.OK]
    if okk:
        overall.append("Areas where the statements show no concern: " + ", ".join(r["Financial Indicator"] for r in okk) + ".")
    if warn:
        overall.append("Financial warning signs: " + "; ".join(f"{r['Financial Indicator']} ({r['Explanation']})" for r in warn) + ".")
    if rev:
        overall.append("Areas requiring further investigation (not necessarily negative): "
                       + ", ".join(r["Financial Indicator"] for r in rev) + ".")
    overall.append("This assessment is based solely on the financial statements provided. It is not an investment "
                   "recommendation or a valuation; conclusions about an acquisition require diligence on customers, "
                   "operations, management, legal matters and the quality of earnings.")
    errors = [i for i in issues if i.severity == "Error"]
    if errors:
        overall.append(f"Data validation found {len(errors)} error(s) in the underlying statements; resolve these before "
                       f"relying on the figures.")

    peers_table = None
    if peers:
        all_ds = [ds] + [p for p in peers if p is not ds]
        common = [p for p in periods if all(p in d.periods for d in all_ds)]
        if common:
            t, _ = comparison_table(all_ds, common[-1])
            peers_table = (common[-1], t)

    return {"ds": ds, "periods": periods, "mr": mr, "obs": obs, "risks": risks, "risk_counts": rc, "issues": issues,
            "bridge": br, "overview": overview, "exec_summary": exec_summary, "overall": overall,
            "is_text": income_statement.commentary(ds, mr, periods),
            "bs_text": balance_sheet.commentary(ds, mr, periods),
            "cf_text": cash_flow.commentary(ds, mr, periods), "peers": peers_table}


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _styles():
    ss = getSampleStyleSheet()
    navy = colors.HexColor(C.COLORS["navy"])
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=20, textColor=navy,
                                alignment=TA_LEFT, spaceAfter=4),
        "sub": ParagraphStyle("s", parent=ss["Normal"], fontSize=10, textColor=colors.HexColor(C.COLORS["slate"])),
        "h1": ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=13.5, textColor=navy,
                             spaceBefore=12, spaceAfter=6),
        "body": ParagraphStyle("b", parent=ss["Normal"], fontName="Helvetica", fontSize=9.6, leading=13.2, spaceAfter=5),
        "bullet": ParagraphStyle("bl", parent=ss["Normal"], fontName="Helvetica", fontSize=9.6, leading=13,
                                 leftIndent=12, bulletIndent=2, spaceAfter=3),
        "small": ParagraphStyle("sm", parent=ss["Normal"], fontSize=7.6, leading=9.5, textColor=colors.HexColor("#555555")),
        "cell": ParagraphStyle("c", parent=ss["Normal"], fontSize=7.6, leading=9.4),
    }


def _table(df: pd.DataFrame, units, st, first_col_width=2.0 * inch, total_width=7.0 * inch, wrap=False):
    header = [""] + [str(c) for c in df.columns]
    rows = [header]
    for i, (idx, r) in enumerate(df.iterrows()):
        u = units[i] if isinstance(units, list) else units
        cells = [by_unit(v, u) if u else (Paragraph(_esc(v), st["cell"]) if wrap else str(v)) for v in r.tolist()]
        rows.append([Paragraph(_esc(idx), st["cell"]) if wrap else str(idx)] + cells)
    n = len(df.columns)
    other = (total_width - first_col_width) / max(n, 1)
    t = Table(rows, colWidths=[first_col_width] + [other] * n, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.8),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.8),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(C.COLORS["navy"])),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT" if not wrap else "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F5F8")]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor(C.COLORS["navy"])),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor(C.COLORS["grid"])),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    return t


def _esc(text) -> str:
    return re.sub(r"&(?!amp;|nbsp;|lt;|gt;|#)", "&amp;", str(text))


def _paras(lines, st, bullet=False):
    lines = [_esc(l) for l in lines]
    return [Paragraph(l, st["bullet"], bulletText="•") if bullet else Paragraph(l, st["body"]) for l in lines]


def _img(png: bytes, width=7.0 * inch):
    img = Image(io.BytesIO(png))
    ratio = img.imageHeight / img.imageWidth
    img.drawWidth, img.drawHeight = width, width * ratio
    return img


def to_pdf(content: dict) -> bytes:
    ds, periods, mr = content["ds"], content["periods"], content["mr"]
    st = _styles()
    buf = io.BytesIO()

    def frame(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor(C.COLORS["slate"]))
        canvas.drawString(0.75 * inch, 0.5 * inch, f"{ds.name} - Financial Analysis - Internal working document")
        canvas.drawRightString(7.75 * inch, 0.5 * inch, f"Page {doc.page}")
        if ds.is_sample:
            canvas.setFillColor(colors.HexColor(C.COLORS["red"]))
            canvas.drawString(0.75 * inch, 10.6 * inch, "FICTIONAL ILLUSTRATIVE DATA - NOT A REAL COMPANY")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                            topMargin=0.7 * inch, bottomMargin=0.75 * inch,
                            title=f"{ds.name} - Financial Analysis", author=C.APP_NAME)
    E = []
    E += [Paragraph("Financial Performance Report", st["title"]),
          Paragraph(f"{_esc(ds.name)} &nbsp;|&nbsp; {periods[0]} - {periods[-1]} &nbsp;|&nbsp; Prepared {date.today():%B %d, %Y}", st["sub"]),
          Spacer(1, 10)]
    E += [Paragraph("1. Company Overview", st["h1"])] + _paras(content["overview"], st, bullet=True)
    E += [Paragraph("2. Executive Summary", st["h1"])] + _paras(content["exec_summary"], st)

    E += [Paragraph("3. Historical Financial Performance", st["h1"])]
    E.append(_table(mr.table(SUMMARY_METRICS, periods), [METRIC_UNITS[m] for m in SUMMARY_METRICS], st))
    E.append(Spacer(1, 6))
    E.append(_img(viz.mpl_chart(mr, ["revenue", "gross_profit", "ebitda"], periods, "Revenue, gross profit and EBITDA")))
    E.append(_img(viz.mpl_chart(mr, ["gross_margin", "ebitda_margin", "net_margin"], periods, "Margin trends", kind="line")))

    E += [PageBreak(), Paragraph("4. Income Statement Analysis", st["h1"])] + _paras(content["is_text"], st)
    stmt, _, ratios, units = income_statement.tables(ds, mr, periods)
    E += [_table(stmt, "$", st), Spacer(1, 6), _table(ratios, units, st)]

    E += [Paragraph("5. Balance Sheet Analysis", st["h1"])] + _paras(content["bs_text"], st)
    stmt, _, ratios, units = balance_sheet.tables(ds, mr, periods)
    E += [_table(stmt, "$", st), Spacer(1, 6), _table(ratios, units, st)]

    E += [PageBreak(), Paragraph("6. Cash Flow Analysis", st["h1"])] + _paras(content["cf_text"], st)
    stmt, _, ratios, units = cash_flow.tables(ds, mr, periods)
    E += [_table(stmt, "$", st), Spacer(1, 6), _table(ratios, units, st), Spacer(1, 6)]
    E.append(_img(viz.mpl_chart(mr, ["operating_cash_flow", "capex", "free_cash_flow"], periods,
                                "Operating cash flow, capex and free cash flow")))

    E += [Paragraph("7. EBITDA Adjustments", st["h1"])]
    br = content["bridge"]
    if br["items"] and pd.notna(br["reported_ebitda"]):
        E += _paras([f"Reported EBITDA for {br['period']} of {money(br['reported_ebitda'])} ({pct(br['reported_margin'])} margin) "
                     f"is preserved unchanged. User-entered adjustments total {money(br['total_adjustments'])} "
                     f"({money(br['total_verified'])} verified, {money(br['total_unverified'])} unverified).",
                     f"Adjusted EBITDA including all entered adjustments: {money(br['adjusted_ebitda_all'])} "
                     f"({pct(br['adjusted_margin_all'])} margin). Adjusted EBITDA using verified adjustments only: "
                     f"{money(br['adjusted_ebitda_verified'])} ({pct(br['adjusted_margin_verified'])} margin).",
                     "Adjustments are management/user assertions. Items marked Unverified have not been supported by "
                     "documentation and should not be relied upon until reviewed."], st)
        adf = pd.DataFrame([{"Category": a["category"], "Description": a["description"], "Amount": money(a["amount"]),
                             "Status": a["status"]} for a in br["items"]])
        adf.index = [a["period"] for a in br["items"]]
        E.append(_table(adf, None, st, first_col_width=0.7 * inch, wrap=True))
        E.append(_img(viz.mpl_bridge(br)))
    else:
        E += _paras(["No EBITDA adjustments have been entered. All EBITDA figures in this report are as reported."], st)

    E += [PageBreak(), Paragraph("8. Financial Risk Assessment", st["h1"])]
    E += _paras(["Classifications: <b>Warning sign</b> = the metric shows a financial weakness; <b>Requires investigation</b> = "
                 "should be examined but is not necessarily negative. No overall score is assigned."], st)
    rdf = pd.DataFrame([{"Result": r["Result"], "Classification": r["Classification"], "Explanation": r["Explanation"]}
                        for r in content["risks"]], index=[r["Financial Indicator"] for r in content["risks"]])
    E.append(_table(rdf, None, st, first_col_width=1.35 * inch, wrap=True))
    flagged = [r for r in content["risks"] if r["Classification"] in (risk_assessment.WARNING, risk_assessment.REVIEW)]
    for r in flagged:
        E.append(KeepTogether(_paras([f"<b>{r['Financial Indicator']} - {r['Classification']}</b>. Metric: {r['Metric']}. "
                                      f"Why it may matter: {r['Why it may matter'] or 'n/a'} "
                                      f"Investigate: {r['What to investigate'] or 'n/a'}"], st)))

    E += [Paragraph("9. Key Financial Observations", st["h1"])] + _paras(content["obs"]["observations"], st, bullet=True)
    E += [Paragraph("10. Areas Requiring Further Investigation", st["h1"])]
    inv = list(dict.fromkeys(content["obs"]["investigate"] + [r["What to investigate"] for r in flagged if r["What to investigate"]]))
    E += _paras(inv, st, bullet=True)
    if content["peers"]:
        p, t = content["peers"]
        lt, units = labelled(t)
        E += [Paragraph(f"Peer comparison ({p})", st["h1"]), _table(lt, units, st)]
    E += [Paragraph("11. Overall Financial Assessment", st["h1"])] + _paras(content["overall"], st)
    errs = [i for i in content["issues"] if i.severity in ("Error", "Warning")]
    E += [Spacer(1, 8), Paragraph("Data notes: values are tagged Reported, User-entered, Calculated or Fictional sample in the "
                                  "application. Missing items are shown as n/a and are never assumed to be zero. "
                                  + (f"{len(errs)} validation warning(s)/error(s) were raised; see the application's "
                                     f"validation report." if errs else "All validation checks passed."), st["small"])]
    doc.build(E, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
HDR_FILL = PatternFill("solid", fgColor=C.COLORS["navy"][1:])
HDR_FONT = Font(bold=True, color="FFFFFF")
THIN = Side(style="thin", color="D9DEE5")
NUM_FMT = {"$": '#,##0;(#,##0);"-"', "%": '0.0"%"', "x": '0.00"x"', None: "General"}


def _write_df(ws, df: pd.DataFrame, start_row: int, title: str, units=None, index_label="") -> int:
    ws.cell(row=start_row, column=1, value=title).font = Font(bold=True, size=12, color=C.COLORS["navy"][1:])
    r = start_row + 1
    ws.cell(row=r, column=1, value=index_label)
    for j, c in enumerate(df.columns, start=2):
        ws.cell(row=r, column=j, value=str(c))
    for j in range(1, len(df.columns) + 2):
        cell = ws.cell(row=r, column=j)
        cell.fill, cell.font = HDR_FILL, HDR_FONT
        cell.alignment = Alignment(horizontal="center")
    for i, (idx, row) in enumerate(df.iterrows()):
        rr = r + 1 + i
        ws.cell(row=rr, column=1, value=str(idx))
        u = units[i] if isinstance(units, list) else units
        for j, v in enumerate(row.tolist(), start=2):
            if isinstance(v, float) and pd.isna(v):
                v = None
            cell = ws.cell(row=rr, column=j, value=v)
            if u in NUM_FMT and isinstance(v, (int, float)):
                cell.number_format = NUM_FMT[u]
            cell.border = Border(bottom=THIN)
    return r + len(df) + 2


def _autosize(ws, first=34, other=16):
    ws.column_dimensions["A"].width = first
    for j in range(2, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(j)].width = other
    ws.freeze_panes = "B3"


def to_excel(content: dict, peers: Optional[list[CompanyDataset]] = None) -> bytes:
    ds, periods, mr = content["ds"], content["periods"], content["mr"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Financial Summary"
    r = 1
    ws.cell(row=r, column=1, value=f"{ds.name} - Financial Summary").font = Font(bold=True, size=14, color="1F3A5F")
    if ds.is_sample:
        ws.cell(row=r + 1, column=1, value="FICTIONAL ILLUSTRATIVE DATA - NOT A REAL COMPANY").font = Font(bold=True, color="B23A3A")
    r = 4
    r = _write_df(ws, mr.table(SUMMARY_METRICS, periods), r, "Key metrics", [METRIC_UNITS[m] for m in SUMMARY_METRICS], "Metric")
    ws.cell(row=r, column=1, value="Executive summary").font = Font(bold=True, size=12, color="1F3A5F")
    for i, line in enumerate(content["exec_summary"] + [""] + content["overall"], start=1):
        ws.cell(row=r + i, column=1, value=line).alignment = Alignment(wrap_text=False)
    _autosize(ws)

    # Original uploaded statements (untouched)
    for sheet, raw in (ds.raw or {}).items():
        w = wb.create_sheet(("Original - " + str(sheet))[:31])
        for i, row in enumerate(raw.reset_index().astype(object).where(pd.notna(raw.reset_index()), None).values.tolist(), start=1):
            for j, v in enumerate(row, start=1):
                w.cell(row=i, column=j, value=v if not isinstance(v, (pd.Timestamp,)) else str(v))
        w.column_dimensions["A"].width = 30
        w.column_dimensions["B"].width = 34
    if not ds.raw:
        w = wb.create_sheet("Original Data")
        w.cell(row=1, column=1, value="No uploaded file for this company (manual entry or database record).")

    # Standardised data + sources
    w = wb.create_sheet("Standardized Data")
    vals = ds.values.loc[periods, C.FIELD_KEYS].T
    vals.index = [f"{C.FIELD_STATEMENT[f]} | {C.FIELD_LABELS[f]}" for f in C.FIELD_KEYS]
    rr = _write_df(w, vals, 1, "Standardised financial statements (blank = not provided)", "$", "Statement | Line item")
    srcs = ds.sources.loc[periods, C.FIELD_KEYS].T
    srcs.index = vals.index
    _write_df(w, srcs, rr, "Value source (Reported / User-entered / Calculated / Fictional sample)", None, "Statement | Line item")
    _autosize(w, 52, 16)

    for name, mod, mets in (("Income Statement Analysis", income_statement, IS_METRICS),
                            ("Balance Sheet Analysis", balance_sheet, BS_METRICS),
                            ("Cash Flow Analysis", cash_flow, CF_METRICS)):
        w = wb.create_sheet(name)
        stmt, _, ratios, units = mod.tables(ds, mr, periods)
        rr = _write_df(w, stmt, 1, "Statement", "$", "Line item")
        rr = _write_df(w, ratios, rr, "Analysis", units, "Metric")
        text = {"Income Statement Analysis": content["is_text"], "Balance Sheet Analysis": content["bs_text"],
                "Cash Flow Analysis": content["cf_text"]}[name]
        w.cell(row=rr, column=1, value="Commentary").font = Font(bold=True, color="1F3A5F")
        for i, t in enumerate(text, start=1):
            w.cell(row=rr + i, column=1, value=t)
        _autosize(w)

    w = wb.create_sheet("Financial Ratios")
    allm = list(dict.fromkeys(IS_METRICS + BS_METRICS + CF_METRICS))
    t = mr.table(allm, periods)
    t.insert(0, "Formula", [METRICS[m][2] for m in allm])
    rr = _write_df(w, t, 1, "All calculated metrics", [METRIC_UNITS[m] for m in allm], "Metric")
    w.cell(row=rr, column=1, value="Metrics that could not be calculated").font = Font(bold=True, color="1F3A5F")
    k = rr + 1
    for (m, p), why in sorted(mr.reasons.items(), key=lambda x: (x[0][1], x[0][0])):
        if p in periods:
            w.cell(row=k, column=1, value=METRIC_LABELS[m]); w.cell(row=k, column=2, value=p); w.cell(row=k, column=3, value=why)
            k += 1
    _autosize(w, 34, 14)
    w.column_dimensions["B"].width = 44

    w = wb.create_sheet("EBITDA Adjustments")
    br = content["bridge"]
    w.cell(row=1, column=1, value="EBITDA normalisation - user-entered adjustments are UNVERIFIED unless marked Verified").font = Font(bold=True, color="1F3A5F")
    adf = adjustments_frame(ds.adjustments)
    hdr = ["Period", "Category", "Description", "Amount", "Status", "Supporting document"]
    for j, h in enumerate(hdr, start=1):
        c = w.cell(row=3, column=j, value=h); c.fill, c.font = HDR_FILL, HDR_FONT
    for i, a in enumerate(adf.itertuples(index=False), start=4):
        for j, v in enumerate(list(a), start=1):
            c = w.cell(row=i, column=j, value=v)
            if j == 4:
                c.number_format = NUM_FMT["$"]
    k = 5 + len(adf)
    summary = [("Period", br["period"]), ("Reported EBITDA (preserved)", br["reported_ebitda"]),
               ("Total adjustments (all entered)", br["total_adjustments"]), ("  of which verified", br["total_verified"]),
               ("  of which unverified", br["total_unverified"]), ("Adjusted EBITDA - all entered", br["adjusted_ebitda_all"]),
               ("Adjusted EBITDA - verified only", br["adjusted_ebitda_verified"]),
               ("Reported EBITDA margin %", br["reported_margin"]), ("Adjusted EBITDA margin % (all)", br["adjusted_margin_all"]),
               ("Adjusted EBITDA margin % (verified)", br["adjusted_margin_verified"])]
    for i, (lab, v) in enumerate(summary):
        w.cell(row=k + i, column=1, value=lab).font = Font(bold=True)
        c = w.cell(row=k + i, column=2, value=None if isinstance(v, float) and pd.isna(v) else v)
        c.number_format = NUM_FMT["%"] if "%" in lab else NUM_FMT["$"]
    w.column_dimensions["A"].width = 36
    w.column_dimensions["C"].width = 60
    for col in "BDEF":
        w.column_dimensions[col].width = 18

    w = wb.create_sheet("Risk Assessment")
    rdf = pd.DataFrame(content["risks"]).set_index("Financial Indicator")
    _write_df(w, rdf, 1, "Financial risk assessment (no overall score assigned)", None, "Financial Indicator")
    _autosize(w, 26, 40)

    w = wb.create_sheet("Company Comparison")
    if peers:
        all_ds = [ds] + [p for p in peers if p is not ds]
        common = [p for p in periods if all(p in d.periods for d in all_ds)]
        rr = 1
        for p in common:
            t, _ = comparison_table(all_ds, p)
            lt, units = labelled(t)
            rr = _write_df(w, lt, rr, f"Comparison - {p}", units, "Metric")
        w.cell(row=rr, column=1, value="Comparability notes").font = Font(bold=True, color="1F3A5F")
        for i, n in enumerate(comparability_notes(all_ds, common), start=1):
            w.cell(row=rr + i, column=1, value=f"[{n['Severity']}] {n['Type']}: {n['Detail']}")
        _autosize(w, 34, 30)
    else:
        w.cell(row=1, column=1, value="No comparison companies were selected when this workbook was generated.")

    w = wb.create_sheet("Validation")
    vdf = pd.DataFrame([i.as_dict() for i in content["issues"]]) if content["issues"] else pd.DataFrame(
        [{"Severity": "Info", "Check": "All checks", "Period": "-", "Detail": "All validation checks passed."}])
    _write_df(w, vdf.set_index("Severity"), 1, "Data validation report", None, "Severity")
    _autosize(w, 12, 22)
    w.column_dimensions["E"].width = 100

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------
def metrics_csv(mr: MetricResult, periods: list[str]) -> bytes:
    allm = list(dict.fromkeys(IS_METRICS + BS_METRICS + CF_METRICS))
    t = mr.values.loc[allm, periods].copy()
    t.insert(0, "unit", [METRIC_UNITS[m] for m in allm])
    t.insert(0, "metric", [METRIC_LABELS[m] for m in allm])
    return t.to_csv(index_label="metric_key").encode()


def standardized_csv(ds: CompanyDataset, periods: list[str]) -> bytes:
    rows = []
    for p in periods:
        for f in C.FIELD_KEYS:
            v = ds.get(f, p)
            rows.append({"company": ds.name, "period": p, "statement": C.FIELD_STATEMENT[f], "field_key": f,
                         "line_item": C.FIELD_LABELS[f], "value": v if pd.notna(v) else "",
                         "source": ds.source(f, p) if pd.notna(v) else "Not provided"})
    return pd.DataFrame(rows).to_csv(index=False).encode()


def summary_csv(mr: MetricResult, periods: list[str]) -> bytes:
    t = mr.values.loc[SUMMARY_METRICS, periods].copy()
    t.index = [METRIC_LABELS[m] for m in SUMMARY_METRICS]
    return t.to_csv(index_label="metric").encode()


def safe_filename(name: str) -> str:
    keep = "".join(ch if ch.isalnum() or ch in " -_" else " " for ch in name)
    return "_".join(keep.split())[:60]


# ---------------------------------------------------------------------------
# Statement exports (approved / imported data)
# ---------------------------------------------------------------------------
def _statement_long(ds: CompanyDataset, statement: str, periods: list[str]) -> pd.DataFrame:
    rows = []
    for f in C.STATEMENT_FIELDS[statement]:
        r = {"Line item": C.FIELD_LABELS[f]}
        for p in periods:
            v = ds.get(f, p)
            r[p] = v if pd.notna(v) else None
        rows.append(r)
    return pd.DataFrame(rows)


def statement_csv(ds: CompanyDataset, statement: str, periods: Optional[list[str]] = None) -> bytes:
    """One statement as CSV: line items x periods (blank = not provided)."""
    periods = periods or ds.ordered_periods()
    return _statement_long(ds, statement, periods).to_csv(index=False).encode()


def statements_xlsx(ds: CompanyDataset, periods: Optional[list[str]] = None) -> bytes:
    """Workbook with Income Statement, Balance Sheet and Cash Flow Statement sheets, plus a
    source-trace sheet linking every value to where it came from."""
    periods = periods or ds.ordered_periods()
    wb = Workbook()
    first = True
    for stmt, sheet in ((C.INCOME_STATEMENT, "Income Statement"), (C.BALANCE_SHEET, "Balance Sheet"),
                        (C.CASH_FLOW, "Cash Flow Statement")):
        ws = wb.active if first else wb.create_sheet(sheet)
        ws.title = sheet
        first = False
        df = _statement_long(ds, stmt, periods).set_index("Line item")
        _write_df(ws, df, 1, f"{ds.name} - {sheet} ({ds.currency}; blank = not provided)", "$", "Line item")
        _autosize(ws, 40, 16)
    ws = wb.create_sheet("Source Trace")
    hdr = ["Period", "Statement", "Line item", "Value", "Source", "Where it came from"]
    for j, h in enumerate(hdr, start=1):
        c = ws.cell(row=1, column=j, value=h)
        c.fill, c.font = HDR_FILL, HDR_FONT
    i = 2
    for p in periods:
        for f in C.FIELD_KEYS:
            v = ds.get(f, p)
            if pd.isna(v):
                continue
            for j, val in enumerate([p, C.FIELD_STATEMENT[f], C.FIELD_LABELS[f], v, ds.source(f, p),
                                     ds.provenance.get((p, f), "")], start=1):
                c = ws.cell(row=i, column=j, value=val)
                if j == 4:
                    c.number_format = NUM_FMT["$"]
            i += 1
    for col, w in zip("ABCDEF", (10, 20, 34, 16, 20, 110)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

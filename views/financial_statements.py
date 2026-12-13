"""02 Financial Statements - Income Statement, Balance Sheet, Cash Flow Statement pages."""
import pandas as pd
import streamlit as st

from modules import balance_sheet, cash_flow, income_statement, ui, visualizations as viz
from modules.financial_calculations import METRIC_LABELS


def _reasons(mr, metrics, periods):
    rows = [{"Metric": METRIC_LABELS[m], "Period": p, "Why not available": mr.reason(m, p)}
            for m in metrics for p in periods if pd.isna(mr.get(m, p)) and mr.reason(m, p)]
    if rows:
        with st.expander(f"Metrics that cannot be calculated ({len(rows)})"):
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def _trace(ds, statement, periods):
    import config as C
    rows = [{"Period": p, "Line item": C.FIELD_LABELS[f], "Value": ds.get(f, p), "Source": ds.source(f, p),
             "Where it came from": ds.provenance.get((p, f), "")}
            for p in periods for f in C.STATEMENT_FIELDS[statement] if pd.notna(ds.get(f, p))]
    if rows and any(r["Where it came from"] for r in rows):
        with st.expander("Source trace - where each figure came from (file, PDF page, printed value)"):
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def _statement_block(title, stmt, src, ratios, units, ds=None, statement=None, periods=None):
    st.markdown(f"### {title}")
    ui.show_table(stmt, "$", sources=src)
    ui.source_legend()
    if ds is not None:
        _trace(ds, statement, periods)
    st.markdown("### Calculated metrics")
    ui.show_table(ratios, units)


def render_income(ds, periods, mr):
    ui.page_header("Income Statement", "Historical results, growth and profitability", ds)
    stmt, src, ratios, units = income_statement.tables(ds, mr, periods)
    _statement_block("Reported income statement", stmt, src, ratios, units, ds, "Income Statement", periods)
    st.markdown("### Analysis")
    ui.bullet_list(income_statement.commentary(ds, mr, periods))
    a, b = st.columns(2)
    with a:
        st.plotly_chart(viz.bars(mr, ["revenue", "gross_profit", "ebitda", "net_income"], periods,
                                 "Revenue to net income"), width="stretch")
    with b:
        st.plotly_chart(viz.lines(mr, ["gross_margin", "ebitda_margin", "operating_margin", "net_margin"], periods,
                                  "Margins"), width="stretch")
    with st.expander("Formulas used"):
        st.markdown("""
- **Revenue growth** = (Current revenue − Prior revenue) / Prior revenue × 100 (comparable prior period only)
- **Gross profit** = Revenue − COGS · **Gross margin** = Gross profit / Revenue × 100
- **EBITDA** = Operating income + Depreciation & amortization · **EBITDA margin** = EBITDA / Revenue × 100
- **Operating margin** = Operating income / Revenue × 100 · **Net profit margin** = Net income / Revenue × 100
- Operating expenses are shown **excluding D&A**. If an upload's operating expenses already included D&A, they are
  restated (logged as *Calculated*) so D&A is not counted twice.
- Growth is not calculated when the prior-period base is zero or negative.""")
    _reasons(mr, income_statement.RATIO_ROWS, periods)


def render_balance(ds, periods, mr):
    ui.page_header("Balance Sheet", "Assets, liabilities, equity, liquidity and leverage", ds)
    stmt, src, ratios, units = balance_sheet.tables(ds, mr, periods)
    _statement_block("Reported balance sheet", stmt, src, ratios, units, ds, "Balance Sheet", periods)
    st.markdown("### Balance check (Assets = Liabilities + Equity)")
    st.dataframe(balance_sheet.balance_check(ds, periods), width="stretch", hide_index=True)
    st.markdown("### Liquidity and leverage")
    ui.bullet_list(balance_sheet.commentary(ds, mr, periods))
    a, b = st.columns(2)
    with a:
        st.plotly_chart(viz.bars(mr, ["cash", "working_capital", "total_debt"], periods,
                                 "Cash, working capital and total debt"), width="stretch")
    with b:
        st.plotly_chart(viz.lines(mr, ["current_ratio", "quick_ratio", "debt_to_equity"], periods,
                                  "Liquidity and leverage ratios"), width="stretch")
    with st.expander("Formulas used"):
        st.markdown("""
- **Working capital** = Current assets − Current liabilities · **Current ratio** = Current assets / Current liabilities
- **Quick ratio** = (Current assets − Inventory) / Current liabilities (only when inventory is provided)
- **Total debt** = Short-term debt + Long-term debt (requires both; enter 0 explicitly if a company has none)
- **Debt-to-equity** = Total debt / Shareholders' equity (not meaningful when equity ≤ 0)""")
    _reasons(mr, balance_sheet.RATIO_ROWS, periods)


def render_cash_flow(ds, periods, mr):
    ui.page_header("Cash Flow Statement", "Cash generation, capital expenditure and free cash flow", ds)
    stmt, src, ratios, units = cash_flow.tables(ds, mr, periods)
    _statement_block("Reported cash flow statement", stmt, src, ratios, units, ds, "Cash Flow Statement", periods)
    st.markdown("### Does the business generate cash?")
    ui.bullet_list(cash_flow.commentary(ds, mr, periods))
    a, b = st.columns(2)
    with a:
        st.plotly_chart(viz.cash_flow_bars(mr, periods), width="stretch")
    with b:
        st.plotly_chart(viz.bars(mr, ["operating_cash_flow", "net_income"], periods,
                                 "Operating cash flow vs net income"), width="stretch")
    st.plotly_chart(viz.bars(mr, ["free_cash_flow"], periods, "Free cash flow"), width="stretch")
    with st.expander("Formulas used"):
        st.markdown("""
- **Free cash flow** = Operating cash flow − Capital expenditures (capex stored as a positive amount spent)
- **Operating cash flow / Net income** shows how much of reported profit turned into cash
- **Cash roll-forward check**: Cash(t) − Cash(t−1) should equal CFO + CFI + CFF""")
    _reasons(mr, cash_flow.RATIO_ROWS, periods)

"""Regenerate the sample data files and the example PDF / Excel reports.

Usage:  python scripts_make_examples.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as C
from modules import report_generation as rg
from modules.sample_data import load_sample, write_sample_files
from modules.sample_pdf import annual_report_pdf, scanned_copy

if __name__ == "__main__":
    for p in write_sample_files():
        print("wrote", p.relative_to(C.BASE_DIR))
    pdf = annual_report_pdf()
    (C.SAMPLE_DIR / "meridian_ridge_annual_report_fictional.pdf").write_bytes(pdf)
    (C.SAMPLE_DIR / "meridian_ridge_annual_report_SCANNED_fictional.pdf").write_bytes(scanned_copy(pdf))
    print("wrote sample annual report PDFs (text + scanned)")
    a, b = load_sample("A"), load_sample("B")
    content = rg.build_content(a, a.ordered_periods(), peers=[b])
    out = C.BASE_DIR / "examples"
    out.mkdir(exist_ok=True)
    (out / "Example_Financial_Analysis_Report.pdf").write_bytes(rg.to_pdf(content))
    (out / "Example_Financial_Analysis_Workbook.xlsx").write_bytes(rg.to_excel(content, [b]))
    (out / "Example_Calculated_Metrics.csv").write_bytes(rg.metrics_csv(content["mr"], content["periods"]))
    print("wrote examples/")

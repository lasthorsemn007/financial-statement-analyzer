# Financial Diligence Tool

**Upload a company's annual report, Excel file or CSV, and get a checked, analyst-style review of its financials in minutes.** The tool reads the income statement, balance sheet and cash flow statement (including scanned PDFs, via OCR), validates the numbers, calculates the key metrics, normalizes EBITDA, flags risks, compares companies and produces a downloadable report: the early review a private equity or search fund analyst does before looking at an acquisition.

![Home screen](docs/screenshots/home.png)

## Highlights

- **Simple upload.** One box takes a PDF annual report or 10-K, an Excel workbook or a CSV. The app shows "here's what we found" before anything is imported.
- **PDF extraction with traceability.** Finds the three statements in long filings, reads units ("in thousands"), handles parentheses and multi-page tables, and records the page and printed value behind every number.
- **Accuracy first.** Missing data is never treated as zero; statements are checked to balance and tie out; uncertain matches are left out, not guessed.
- **Analysis.** 40+ metrics (growth, margins, EBITDA, leverage, liquidity, free cash flow), plain-English trend observations, an EBITDA adjustment bridge with a verification workflow, a red-flag screen, and side-by-side company comparison.
- **Reports.** An 11-section PDF, a multi-sheet Excel workbook and CSV exports.
- **Polished interface.** Light and dark mode, a dedicated phone layout, and subtle animations.
- **Tested.** 129 automated tests covering calculations, extraction, OCR, exports, the database and every page.

| Here's what we found | Options after upload |
|---|---|
| ![PDF import](docs/screenshots/pdf_import.png) | ![Options](docs/screenshots/options.png) |
| **Overview (light)** | **Red flags (dark)** |
| ![Overview](docs/screenshots/overview_light.png) | ![Red flags](docs/screenshots/red_flags_dark.png) |

<p align="center"><img src="docs/screenshots/phone.png" width="260" alt="Phone layout"></p>

**Built with:** Python · Streamlit · Pandas · NumPy · Plotly · Matplotlib · pdfplumber · Tesseract OCR · SQLAlchemy/SQLite · ReportLab · OpenPyXL · pytest

> The two built-in companies (Meridian Ridge Components and Alder Point Logistics) and all screenshots use **fictional** data.

---

## 1. Installation

Requirements: Python 3.10 or newer.

```bash
cd financial_statement_analyzer
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows
.venv\Scripts\activate

pip install -r requirements.txt
```

### Optional: OCR for scanned PDFs

Text-based PDFs (most annual reports and 10-K filings) need nothing extra. To read **scanned** PDFs, also install the free Tesseract OCR program:

- **Windows:** run the installer from https://github.com/UB-Mannheim/tesseract/wiki and keep the default folder (`C:\Program Files\Tesseract-OCR`). The app finds it there automatically.
- **macOS:** `brew install tesseract`
- **Linux:** `sudo apt install tesseract-ocr`

If Tesseract is installed somewhere else, set the `TESSERACT_CMD` environment variable to the full path of `tesseract.exe`. The Upload Company Data page shows whether OCR is available.

## 2. Running the application

```bash
streamlit run app.py
```

Streamlit opens the app at http://localhost:8501. In the sidebar, click **Load fictional sample companies** to see every feature without uploading anything.

The SQLite database (`data/fsa.db`) is created automatically the first time the app runs.

## 3. Running the tests

```bash
python -m pytest -q
```

This runs 129 tests covering calculations, data processing, Excel/CSV uploads, PDF extraction and OCR, merging, exports, the database, themes and a headless render of every page in both desktop and phone layouts. See `docs/TESTING.md` for what each test checks and the latest results.

To rebuild the sample upload files (including the fictional annual-report PDFs) and the example reports:

```bash
python scripts_make_examples.py
```

---

## 4. Navigation

The app opens on **Home**. The sidebar has icons and plain-English names, grouped by job:

| Group | Page | What it does |
|---|---|---|
| **Start** | **Home** | Before any data: one simple upload box (company name, year-end month, one PDF / Excel / CSV file) → "Here's what we found" (years, statements, key numbers, anything left out) → **Looks right – show me the results**. After data is in: headline numbers and "What would you like to do?" option cards that open each analysis page. |
| **Data** | **Upload & review** | The detailed importer: line-by-line review of PDF/Excel/CSV extraction, manual entry, adding years to a company or replacing data (with confirmation), exports, uploaded documents. Home's **Check line by line** sends your file here. |
| | **Saved companies** | Companies saved in the database, plus saved analysis snapshots. |
| **Analysis** | **Overview** | KPI cards with trend lines, growth and profitability charts, summary table, validation status. |
| | **Financial statements** | Income statement, balance sheet and cash flow, with value sources, metrics, commentary, formulas and a source trace back to the file or PDF page. |
| | **Trends** | Preset and custom trend charts plus **Key Financial Observations**. |
| | **Adjust earnings (EBITDA)** | EBITDA normalisation with documented add-backs and a bridge chart. |
| | **Red flags** | Warning signs vs. areas to investigate; no score. |
| | **Compare companies** | Side-by-side metrics on identical periods with comparability notes. |
| **Reporting** | **Download reports** | 11-section PDF, multi-sheet Excel workbook and CSV exports. |

The company picker and reporting-period range sit in a card at the top of the sidebar and apply to every analysis page.

### Appearance: light/dark mode and phone layout

- **Light / Dark / System theme.** Open **Appearance** at the bottom of the sidebar (or the ⚙ button on a phone). The whole app switches, including tables, inputs and charts, and your open companies are kept. Streamlit's own menu (⋮ → Settings) offers the same choice.
- **Phone layout.** On iPhones and Android phones the app uses a phone layout automatically:
  - a compact top bar with a page picker and settings button, with the sidebar hidden;
  - KPI cards two per row;
  - charts stacked one per row, shorter, with legends underneath;
  - tables that scroll sideways with the line-item column pinned.

  **Layout → Desktop / Phone** in Appearance overrides the automatic choice.
- **Motion.** Cards and tables fade in; KPI cards lift on hover and show sparklines on desktop; the header gradient drifts slowly. All animation is switched off automatically for users who have "reduce motion" turned on.

## 5. Getting data in (01 Upload Company Data)

**Step 1 - choose the company.** Either **a new company** (name, industry, currency, fiscal year end, annual or quarterly) or **an existing company**. For an existing company, choose what happens when a period already exists:
- **Add new years only** (default): new periods are added and blank cells are filled; existing values are never changed. Differences are listed so you can see them.
- **Replace existing values**: differing values are overwritten, but only after you tick a confirmation listing every value that will change.

A new company cannot reuse the name of a company already in the workspace or database, so one company's data can never silently overwrite another's.

**Step 2 - import.** Four tabs:

**PDF Annual Report / 10-K.** Upload one or more PDFs and click **Extract financial statements** (a progress bar shows each page). Then:
- **Step A - Tables found.** Every table with fiscal-year columns is listed with its file, pages, title, detected statement, units and columns. The income statement, balance sheet and cash flow statement are included; MD&A summaries, supplemental tables and notes are excluded. You can change the statement type, units (dollars / thousands / millions / billions) and the fiscal period of each column.
- **Step B - Line items.** One editable row per extracted line, with values already converted to full currency units. Edit any value, change the standard field, or untick **Include** to remove a row. Flags explain anything uncertain: uncertain matches, dashes, low OCR confidence, duplicates excluded.
- **Step C - Review and approve.** Shows the standardized statements, the validation report and the source trace. Export as three CSVs (one per statement) or one XLSX with Income Statement, Balance Sheet and Cash Flow Statement sheets plus a Source Trace sheet. Then **Approve and import**.

**Excel / CSV.** The existing importer (layouts across columns, down rows or long/tidy; multiple sheets; naming conventions; uncertain matches need confirmation), now ending in the same Step C review, export and approve.

**Manual Entry.** A grid of every line item by fiscal year, for a new company or the selected existing one (add years before or after).

**Uploaded Documents.** The source files recorded for the company (name, type, pages, extraction summary, upload time), with download of the stored original. Uploaded files are kept in `data/uploads/<company>/`.

After approval the app opens the Company Overview. Every page (statements, ratios, EBITDA and adjustments, risk, comparison, reports, database) then uses the imported data.

### How PDF extraction works

- **Reading the pages.** pdfplumber reads each page's words and their positions. Pages with no text layer are detected as scanned, rendered with pypdfium2 and read with Tesseract OCR, keeping a confidence score for each word.
- **Finding tables.** A line made of fiscal years ("2025  2024  2023", or "December 31, 2025  December 31, 2024") is treated as a table header. Amounts on the following lines are assigned to the nearest column by position, so this works for ruled and unruled tables and for several tables on one page.
- **Classifying statements.** Each table is classified from its title (Statements of Operations / Income / Earnings, Balance Sheets / Financial Position, Cash Flows). If there is no title, it is classified from its line items and labelled "content-based". Tables that continue onto the next page keep their headings.
- **Reading values:**
  - Units ("in thousands", "$ in millions") are read from the title area. If none are stated, the table is flagged.
  - Parentheses become negative numbers.
  - A printed dash (—) is flagged and left blank. Dashes usually mean nil, but the app does not assume that; enter 0 to confirm.
  - Wrapped labels are joined, and section captions ("Current liabilities:") give context to bare "Total" rows.
- **Periods.** "Three months ended" columns become fiscal quarters. Six- and nine-month (year-to-date) columns are excluded so period lengths are never mixed. Fiscal years follow the year printed in the header.
- **D&A only on the cash flow statement.** When D&A appears only there (common in 10-Ks), it is used for EBITDA and tagged *Calculated*.
- **Tags and traceability.** Extracted values are tagged *Reported (PDF)* or *Reported (PDF, OCR)*; values you change are tagged *User-entered*. Every value records its file, page, table, line, column and printed text. The raw extraction is stored with the company.

## 6. Accuracy safeguards

- **Nothing is filled in silently.** Missing values stay missing, and any metric that depends on them shows `n/a` with a reason ("Missing: Inventory", "Not meaningful: prior-period base is negative").
- **Every value has a source tag:** Reported, Reported (PDF), Reported (PDF, OCR), User-entered, Calculated or Fictional sample. Tables shade calculated and user-entered cells.
- **Only exact arithmetic identities are derived:** gross profit, COGS, operating income, opex and FCF. These values are tagged *Calculated*.
- **Expense signs.** An expense line entered entirely as negatives is converted to positive amounts, and the conversion is logged. Lines with mixed signs are flagged and left unchanged.
- **D&A is never counted twice.** If uploaded operating expenses already include D&A (GP − Opex = Operating income), opex is restated without D&A and the restatement is logged.
- **Duplicates.**
  - Two rows mapped to the same item with different values block the import until resolved.
  - Identical duplicates are counted once.
  - Duplicate period columns are flagged.
- **Like-for-like growth only.** Growth compares the previous fiscal year (annual) or the same quarter of the previous year (quarterly). It is never sequential across mixed period lengths, never across missing years, and never from a zero or negative base. A file that contains both annual and quarterly periods imports only the type you select.
- **Validation report** checks:
  - GP = Revenue − COGS, and the operating income and net income bridges.
  - Assets = Liabilities + Equity, and the structure of the balance sheet subtotals.
  - FCF = CFO − Capex, and that CFO = NI + D&A + ΔWC.
  - Cross-statement net income and D&A.
  - Cash roll-forward, missing categories, period gaps and estimate periods.
- **Division by zero** returns `n/a`, never an error and never zero.

## 7. EBITDA adjustments

- **Reported EBITDA** (operating income + D&A) is calculated from the statements and never changed.
- **Each adjustment needs** a category, a description and a non-zero amount. Positive amounts are add-backs and negative amounts are deductions. Nothing is classified automatically.
- **Status.** Every adjustment starts **Unverified**. It can only be marked **Verified** once a supporting-document reference is recorded. Rejected items are kept on record but excluded from totals.
- **Two adjusted figures are shown:**
  - Adjusted EBITDA including all entered adjustments.
  - Adjusted EBITDA using verified adjustments only. This applies the spec's "Reported EBITDA + Validated Adjustments" formula literally.
- **Double-counting checks:**
  - Identical entries are rejected.
  - Similar descriptions or matching amounts are flagged.
  - Descriptions that mention D&A, interest or tax are flagged, because EBITDA already excludes those items.
  - Total add-backs cannot exceed the period's COGS plus opex.
- For companies saved in the database, adjustments are saved automatically.

## 8. Project structure

```
financial_statement_analyzer/
├── app.py                     # entry point, sidebar navigation, routing
├── config.py                  # canonical fields & aliases, thresholds, colours
├── requirements.txt
├── scripts_make_examples.py   # regenerates sample files and example reports
├── .streamlit/config.toml     # theme
├── data/
│   ├── sample_company/        # fictional CSV/XLSX files and annual-report PDFs (text + scanned)
│   └── uploads/               # stored copies of uploaded documents, one folder per company
├── modules/
│   ├── data_processing.py     # periods, number parsing, label mapping, dataset model
│   ├── file_upload.py         # Excel/CSV reading, layout detection, mapping proposals
│   ├── pdf_extraction.py      # PDF tables (pdfplumber) + OCR (Tesseract), review tables, provenance
│   ├── sample_pdf.py          # generates the fictional annual-report PDFs (text + scanned)
│   ├── financial_calculations.py
│   ├── validation.py
│   ├── income_statement.py · balance_sheet.py · cash_flow.py
│   ├── observations.py        # Key Financial Observations
│   ├── ebitda_adjustments.py
│   ├── risk_assessment.py
│   ├── company_comparison.py
│   ├── report_generation.py   # PDF (ReportLab), Excel (OpenPyXL), CSV
│   ├── database.py            # SQLAlchemy models (SQLite)
│   ├── visualizations.py      # Plotly (app) and Matplotlib (PDF) charts
│   ├── sample_data.py         # fictional companies built from a driver model
│   ├── formatting.py · ui.py   # number formats; themed tables, KPI cards, charts, CSS
│   ├── quick_import.py        # one-step import used by Home (same safeguards, plain-English summary)
│   ├── theme.py               # light/dark palettes, phone/desktop layout, workspace kept across reloads
├── views/                     # one module per page
├── tests/                     # pytest suite (129 tests)
├── examples/                  # example PDF report, Excel workbook, metrics CSV
└── docs/TESTING.md
```

The specification suggested a `pages/` folder. The page modules live in `views/` instead, because Streamlit treats a folder named `pages/` as its own automatic multipage menu, which would conflict with the numbered navigation the spec requires.

## 9. Database

SQLite through SQLAlchemy, with these tables:
- `companies`
- `periods`
- `financial_values` (value, source tag and provenance for each period and field)
- `documents` (uploaded PDFs, Excel and CSV files for each company)
- `raw_uploads` (original sheets, append-only)
- `ebitda_adjustments`
- `analyses` (snapshots of metrics, observations and risk findings)
- `report_records`

Databases created by the earlier version are upgraded automatically: the new column and table are added and existing data is kept. Saving a company changes only rows with that company's id, inside one transaction. Saving a *new* company under an existing name is refused unless you explicitly choose to replace the saved record. Deleting a company asks for confirmation first.

## 10. Known limitations

- **PDF extraction is heuristic.** It was tested on generated annual-report PDFs (text and scanned versions) and on unit cases: millions, dated headers, quarterly and year-to-date columns, prose with years, and corrupted files. Real filings vary widely, so always review Steps A and B before approving. Known weak spots:
  - Statements laid out in more than one column per page.
  - Tables whose headers are not years (for example "Current year / Prior year"); fix these with the period labels in Step A.
  - Very low-quality scans.
  - Statements presented as images inside an otherwise text-based page.
- **OCR quality depends on the scan.** Values from OCR are tagged and flagged, and lines with low confidence or corrected characters must be confirmed before building. Tesseract has to be installed separately (see Installation).
- **Label mapping uses an alias dictionary plus fuzzy matching.** Unusual labels must be mapped by hand on the review screen, which is by design.
- **Quarterly data:**
  - Debt/EBITDA is only calculated for annual periods.
  - Manual entry is annual only.
- **Risk thresholds** (`config.RISK_THRESHOLDS`) are screening heuristics, not industry benchmarks.
- **Local single-user app.** There is no login or multi-user locking.
- **Unsaved companies live only in the browser session.** Save them on the Company Database page to keep them.

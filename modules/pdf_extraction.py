"""PDF financial statement extraction.

Pipeline
1. Each page is read with pdfplumber. Pages without a text layer (scanned) are rendered
   with pypdfium2 and read with Tesseract OCR, keeping per-word confidence.
2. Words are grouped into lines. A line made of fiscal years (e.g. "2025  2024  2023" or
   "December 31, 2025  December 31, 2024") is a table header; its year positions define
   the value columns. This works for ruled and unruled tables and for several tables on
   one page (each header starts a new table).
3. Amounts on following lines are assigned to the nearest header column by x-position.
   Parentheses -> negative, dashes -> flagged (often nil, never silently zero),
   wrapped labels are joined, section headings ("Current liabilities:") give context.
4. Each table is classified from its title (Statements of Operations / Balance Sheets /
   Cash Flows / other) or, failing that, from its content. Units ("in thousands") are read
   from the title area. Tables continuing on the next page inherit the previous header.
5. Line items are mapped to the app's standard fields with the same alias logic as the
   Excel/CSV importer. Duplicates (e.g. an MD&A summary table) are excluded by default.

Nothing here writes to a company: the result is a reviewable extraction. Every value keeps
its file, page, table, printed text and units so it can be traced back to the PDF.
"""
from __future__ import annotations

import io
import os
import re
import shutil
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np
import pandas as pd

import config as C
from modules.data_processing import MONTHS, Period, map_label, normalize_label, parse_period

STATEMENTS = [C.INCOME_STATEMENT, C.BALANCE_SHEET, C.CASH_FLOW]
OTHER = "Other (not imported)"
UNIT_FACTORS = {"dollars": 1.0, "thousands": 1e3, "millions": 1e6, "billions": 1e9}

YEAR_RE = re.compile(r"^\(?'?((?:19[5-9]|20\d)\d)\)?[,.:;]?$")
AMOUNT_RE = re.compile(r"^\(?-?\$?\(?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\)?$")
DASH_TOKENS = {"—", "–", "-", "--", "‒", "―", "—-", "-—"}
DAY_RE = re.compile(r"^(\d{1,2}),?$")
OCR_FIX = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5", "B": "8", "|": "1"})

TITLE_PATTERNS = [
    (C.CASH_FLOW, re.compile(r"cash\s*flows?\b", re.I)),
    (C.BALANCE_SHEET, re.compile(r"balance\s+sheets?|statements?\s+of\s+(consolidated\s+)?financial\s+(position|condition)", re.I)),
    (OTHER, re.compile(r"statements?\s+of\s+(changes\s+in\s+)?(consolidated\s+)?(stockholders|shareholders|members|owners|partners)['’]?\s+"
                       r"(equity|deficit)|changes\s+in\s+equity|supplement(al|ary)", re.I)),
    (C.INCOME_STATEMENT, re.compile(r"statements?\s+of\s+(consolidated\s+)?(operations|income|earnings|loss)|income\s+statements?|"
                                    r"profit\s+(and|&)\s+loss|statements?\s+of\s+comprehensive", re.I)),
]
UNIT_PATTERNS = [
    ("billions", re.compile(r"in\s+billions|\$\s*billions|\(billions\)|\$\s*bn\b", re.I)),
    ("millions", re.compile(r"in\s+millions|\$\s*millions|\(millions\)|\(\$\s*m\)|\$\s*mm\b|amounts?\s+in\s+millions", re.I)),
    ("thousands", re.compile(r"in\s+thousands|\$\s*thousands|\(thousands\)|\$\s*000s?\b|\(000'?s?\)|in\s+000'?s|"
                             r"\$\s*in\s+thousands|amounts?\s+in\s+thousands|\(\$\s*000\)", re.I)),
]


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------
@dataclass
class Column:
    label: str          # period label, e.g. FY2025
    printed: str        # header text as printed
    x0: float
    x1: float

    @property
    def xc(self):
        return (self.x0 + self.x1) / 2


@dataclass
class Block:
    id: int
    file: str
    pages: list
    title: str
    statement: str
    basis: str                      # "title" | "content" | "continued" | "none"
    columns: list
    unit: str
    unit_basis: str
    period_kind: str                # annual | quarterly | year-to-date
    method: str                     # text | ocr
    include: bool = True
    notes: list = field(default_factory=list)


@dataclass
class Row:
    id: int
    block_id: int
    file: str
    page: int
    label: str
    context: str
    raw: list                       # printed token per column ('' if none)
    numbers: list                   # unscaled parsed numbers (NaN if none)
    dash: list                      # True where a dash was printed
    conf: list                      # OCR confidence per column (None for text)
    flags: list = field(default_factory=list)


@dataclass
class Extraction:
    files: dict = field(default_factory=dict)      # file -> {"pages", "text_pages", "scanned_pages", "ocr_pages", "errors"}
    blocks: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    messages: list = field(default_factory=list)

    def block(self, bid):
        return next(b for b in self.blocks if b.id == bid)


# ---------------------------------------------------------------------------
# OCR availability
# ---------------------------------------------------------------------------
def ocr_status() -> tuple[bool, str]:
    """(available, message). Tesseract is a separate program; locate it on PATH, the
    TESSERACT_CMD environment variable, or the standard Windows install folder."""
    try:
        import pytesseract
    except ImportError:
        return False, "The pytesseract package is not installed (pip install pytesseract)."
    cmd = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not cmd:
        for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                  "/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract"):
            if os.path.exists(p):
                cmd = p
                break
    if not cmd:
        return False, ("Tesseract OCR is not installed, so scanned pages cannot be read. Install it (Windows: the "
                       "UB-Mannheim Tesseract installer; macOS: brew install tesseract; Linux: apt install "
                       "tesseract-ocr) or set the TESSERACT_CMD environment variable to tesseract's path.")
    pytesseract.pytesseract.tesseract_cmd = cmd
    try:
        v = pytesseract.get_tesseract_version()
    except Exception as e:  # pragma: no cover - depends on local install
        return False, f"Tesseract was found at {cmd} but could not run: {e}"
    return True, f"Tesseract {v}"


# ---------------------------------------------------------------------------
# Word / line helpers
# ---------------------------------------------------------------------------
def _ocr_words(page, resolution=300) -> list[dict]:
    import pytesseract
    img = page.to_image(resolution=resolution).original
    d = pytesseract.image_to_data(img, config="--psm 6", output_type=pytesseract.Output.DICT)
    k = 72.0 / resolution
    out = []
    for i, t in enumerate(d["text"]):
        t = (t or "").strip()
        conf = float(d["conf"][i])
        if not t or conf < 0:
            continue
        out.append({"text": t, "x0": d["left"][i] * k, "x1": (d["left"][i] + d["width"][i]) * k,
                    "top": d["top"][i] * k, "bottom": (d["top"][i] + d["height"][i]) * k, "conf": conf})
    return out


def _group_lines(words: list[dict], tol: float = 3.0) -> list[dict]:
    lines = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(w["top"] - lines[-1]["top"]) <= tol:
            lines[-1]["words"].append(w)
        else:
            lines.append({"top": w["top"], "words": [w]})
    for l in lines:
        l["words"].sort(key=lambda w: w["x0"])
        _merge_tokens(l)
        l["text"] = " ".join(w["text"] for w in l["words"])
    return lines


def _merge_tokens(line):
    """Join split tokens: '(1,234' + ')' ; '$' + '1,234' ; '1,234' + '%'."""
    ws, out = line["words"], []
    for w in ws:
        if out and w["text"] in (")", "%", ")%") and out[-1]["text"][-1:].isdigit():
            out[-1] = {**out[-1], "text": out[-1]["text"] + w["text"], "x1": w["x1"]}
        elif out and out[-1]["text"] in ("$", "($", "(") and (w["text"][:1].isdigit() or w["text"][:1] == "("):
            prev = out.pop()
            out.append({**w, "text": prev["text"].replace("$", "") + w["text"], "x0": prev["x0"]})
        else:
            out.append(dict(w))
    line["words"] = out


def _clean_token(t: str, ocr: bool) -> str:
    t = t.replace("$", "").replace("€", "").replace("£", "").strip()
    if ocr and re.search(r"\d", t) and re.fullmatch(r"[\d,.()\-OolISB|]+", t):
        t = t.translate(OCR_FIX)
    return t


def _parse_amount(t: str) -> Optional[float]:
    if not AMOUNT_RE.match(t):
        return None
    neg = t.startswith("(") or t.startswith("-") or t.endswith(")")
    s = re.sub(r"[(),\-]", "", t)
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _is_year(t):
    m = YEAR_RE.match(t)
    return int(m.group(1)) if m else None


def _header(line, ocr) -> Optional[list[dict]]:
    """Return year tokens if this line is a column header made of fiscal years."""
    years, others = [], []
    for w in line["words"]:
        t = _clean_token(w["text"], ocr)
        y = _is_year(t)
        (years if y else others).append(w)
    if not years:
        return None
    for w in others:
        t = _clean_token(w["text"], ocr)
        if AMOUNT_RE.match(t) and not DAY_RE.match(t):
            return None                       # an amount on the line: data row, not header
    words = [w for w in others if re.search(r"[A-Za-z]", w["text"])]
    if len(words) > 8 or (len(years) == 1 and len(words) > 4):
        return None                           # prose mentioning a year
    if any(len(w["text"]) > 12 for w in words):
        return None
    # years must not be the first token of a long label (e.g. "2025 Notes due ...")
    return years


def _period_context(text: str) -> tuple[str, Optional[int]]:
    t = text.lower()
    kind = "annual"
    if re.search(r"\b(six|nine)\s+months", t):
        kind = "year-to-date"
    elif re.search(r"\b(three|3)\s+months|\bquarter\s+ended", t):
        kind = "quarterly"
    month = None
    for name, num in MONTHS.items():
        if re.search(rf"\b{name}[a-z]*\.?\s+\d{{1,2}}", t):
            month = num
    return kind, month


def _classify_title(text: str) -> Optional[str]:
    for stmt, rx in TITLE_PATTERNS:
        if rx.search(text):
            if stmt == C.INCOME_STATEMENT and re.search(r"comprehensive", text, re.I) and \
                    not re.search(r"operations|earnings|income\s+and", text, re.I):
                return OTHER
            return stmt
    return None


def _is_title_line(text: str) -> bool:
    """A statement title (e.g. 'CONSOLIDATED BALANCE SHEETS'), not a section caption
    such as 'Cash flows from operating activities:'."""
    t = text.strip()
    if t.endswith(":") or not _classify_title(t) or len(t.split()) > 14:
        return False
    letters = re.sub(r"[^A-Za-z]", "", t)
    return (letters.isupper() and len(letters) > 6) or bool(re.search(r"\bstatements?\b|balance\s+sheets?", t, re.I))


def _units(text: str) -> Optional[str]:
    for unit, rx in UNIT_PATTERNS:
        if rx.search(text):
            return unit
    return None


def _fiscal_label(year: int, kind: str, month: Optional[int], fye_month: int) -> str:
    if kind == "quarterly" and month:
        offset = (month - fye_month - 1) % 12
        q = offset // 3 + 1
        fy = year if month <= fye_month else year + 1
        return Period("quarterly", fy, q).label
    return Period("annual", year).label


# ---------------------------------------------------------------------------
# Page parsing
# ---------------------------------------------------------------------------
def _parse_page(lines, file, pageno, method, fye_month, state, ex: Extraction):
    """Parse one page's lines into blocks and rows. `state` carries the open block
    across pages so continued statements keep their column header."""
    ocr = method == "ocr"
    page_text = " ".join(l["text"] for l in lines)
    page_title_stmt, page_title = None, ""
    for l in lines[:8]:
        st = _classify_title(l["text"]) if _is_title_line(l["text"]) else None
        if st:
            page_title_stmt, page_title = st, l["text"]
            break
    continued = bool(re.search(r"continued", page_text, re.I))
    current = None
    if state.get("block") is not None and (continued or page_title_stmt is None):
        current = state["block"]                 # may continue from previous page
        current_cont = True
    else:
        current_cont = False
    preamble: list[str] = []
    pending_label, context = "", ""
    i = 0
    while i < len(lines):
        line = lines[i]
        hdr = _header(line, ocr)
        if hdr:
            # merge an immediately following second header line? (rare) - not needed
            titles = [p for p in preamble[-6:] if _is_title_line(p)]
            stmt = (_classify_title(titles[-1]) if titles else None) or page_title_stmt
            side = [p for p in preamble[-3:] if re.search(r"supplement(al|ary)|selected\s+financial|non-?gaap|reconciliation", p, re.I)]
            if side:
                stmt, titles = OTHER, side
            kind, month = _period_context(" ".join(preamble[-4:]) + " " + line["text"])
            unit = _units(" ".join(preamble[-6:])) or _units(page_text[:600])
            cols = []
            for w in hdr:
                y = _is_year(_clean_token(w["text"], ocr))
                cols.append(Column(_fiscal_label(y, kind, month, fye_month), w["text"], w["x0"], w["x1"]))
            # for "December 31, 2025" style headers, extend column span leftwards over the date words
            for c in cols:
                left = [w for w in line["words"] if w["x1"] <= c.x0 + 1 and w["x0"] > c.x0 - 90 and w not in hdr]
                if left:
                    c.x0 = min(w["x0"] for w in left)
            notes = []
            if kind == "year-to-date":
                notes.append("Six/nine-month (year-to-date) columns are not imported to avoid mixing period lengths.")
            if unit is None:
                notes.append("Units not stated near the table - confirm whether figures are in dollars, thousands or millions.")
            if continued and current is not None and stmt is None:
                stmt = current.statement
            title = titles[-1] if titles else (page_title or (preamble[-1] if preamble else ""))
            b = Block(id=len(ex.blocks) + 1, file=file, pages=[pageno], title=title,
                      statement=stmt or "", basis="title" if stmt else "none", columns=cols,
                      unit=unit or "dollars", unit_basis=f"stated ({unit})" if unit else "not stated - assumed dollars",
                      period_kind=kind, method=method, notes=notes)
            if b.period_kind == "year-to-date" or b.statement == OTHER:
                b.include = False
            ex.blocks.append(b)
            current, current_cont = b, False
            preamble, pending_label, context = [], "", ""
            i += 1
            continue
        if current is None:
            preamble.append(line["text"])
            i += 1
            continue
        # assign amounts to columns
        cols = current.columns
        spacing = min((abs(a.xc - b.xc) for a, b in zip(cols, cols[1:])), default=160)
        tol = max(25.0, 0.55 * spacing)
        assigned: dict[int, dict] = {}
        label_words = []
        for w in line["words"]:
            t = _clean_token(w["text"], ocr)
            is_amt = AMOUNT_RE.match(t) is not None and not t.endswith("%")
            is_dash = t in DASH_TOKENS
            if is_amt or is_dash:
                dists = [min(abs(w["x1"] - c.x1), abs((w["x0"] + w["x1"]) / 2 - c.xc)) for c in cols]
                j = int(np.argmin(dists))
                if dists[j] <= tol and w["x0"] > min(c.x0 for c in cols) - tol - 40:
                    if j not in assigned or dists[j] < assigned[j]["d"]:
                        assigned[j] = {"w": w, "t": t, "d": dists[j], "dash": is_dash and not is_amt}
                    continue
                if is_amt and not label_words:
                    continue        # stray number before the label (e.g. note reference column)
            if not assigned:
                label_words.append(w)
        label = " ".join(w["text"] for w in label_words if w["text"] not in ("$", "(", ")")).strip(" .:")
        label = re.sub(r"\s+\d{1,2}$", "", label)       # trailing note reference "...  5"
        if not assigned:
            text = line["text"].strip()
            if _is_title_line(text):
                # a new statement title inside the page ends the current table
                current, current_cont = None, False
                preamble = [text]
                i += 1
                continue
            preamble.append(text)
            if text.endswith(":"):
                context, pending_label = text.rstrip(":"), ""
            elif re.search(r"[A-Za-z]", text) and len(text) < 90:
                pending_label = text if not pending_label else pending_label + " " + text
            i += 1
            continue
        if pending_label and label[:1].islower():
            label = pending_label + " " + label
        elif pending_label and not label:
            label = pending_label
        elif pending_label and pending_label.isupper():
            context = pending_label.title()
        pending_label = ""
        if not label:
            i += 1
            continue
        n = len(cols)
        raw, nums, dash, conf = [""] * n, [np.nan] * n, [False] * n, [None] * n
        for j, a in assigned.items():
            raw[j] = a["w"]["text"]
            dash[j] = a["dash"]
            nums[j] = np.nan if a["dash"] else (_parse_amount(a["t"]) if _parse_amount(a["t"]) is not None else np.nan)
            conf[j] = a["w"].get("conf")
        flags = []
        if any(dash):
            flags.append("Dash printed in " + ", ".join(c.label for c, d in zip(cols, dash) if d)
                         + " (usually nil) - left blank; enter 0 if it means zero")
        low = [c.label for c, cf in zip(cols, conf) if cf is not None and cf < 75]
        if low:
            flags.append("Low OCR confidence in " + ", ".join(low))
        if ocr and any(re.search(r"[OolISB|]", (raw[j] or "")) for j in assigned):
            flags.append("OCR characters corrected (e.g. O->0) - verify")
        if current_cont and current.pages[-1] != pageno:
            current.pages.append(pageno)
            current.notes.append(f"Continues on page {pageno}; column headings carried over from page {current.pages[0]}.")
        if current.pages[-1] != pageno:
            current.pages.append(pageno)
        ex.rows.append(Row(id=len(ex.rows) + 1, block_id=current.id, file=file, page=pageno, label=label,
                           context=context, raw=raw, numbers=nums, dash=dash, conf=conf, flags=flags))
        if context and label.lower().startswith("total") and context.lower() in label.lower():
            context = ""                         # the section's total closes the section
        i += 1
    state["block"] = current


def extract_pdfs(files: list[tuple[str, bytes]], fye_month: int = 12, use_ocr: bool = True,
                 progress: Optional[Callable[[float, str], None]] = None, max_pages: int = 400) -> Extraction:
    """Extract statement tables from one or more PDFs. files = [(name, bytes)]."""
    import pdfplumber
    ex = Extraction()
    ocr_ok, ocr_msg = ocr_status() if use_ocr else (False, "OCR disabled")
    total = 0
    opened = []
    for name, data in files:
        try:
            pdf = pdfplumber.open(io.BytesIO(data))
            n = len(pdf.pages)
            opened.append((name, pdf, n))
            total += min(n, max_pages)
        except Exception as e:
            ex.files[name] = {"pages": 0, "text_pages": 0, "scanned_pages": [], "ocr_pages": [], "errors": [
                f"Could not open the PDF (corrupted, encrypted or not a PDF): {e}"]}
    done = 0
    for name, pdf, n in opened:
        info = {"pages": n, "text_pages": 0, "scanned_pages": [], "ocr_pages": [], "errors": []}
        ex.files[name] = info
        if n > max_pages:
            info["errors"].append(f"Only the first {max_pages} of {n} pages were read.")
        state: dict = {"block": None}
        for pno in range(min(n, max_pages)):
            done += 1
            if progress:
                progress(done / max(total, 1), f"{name}: page {pno + 1} of {n}")
            try:
                page = pdf.pages[pno]
                words = page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False)
                method = "text"
                if len(page.chars) < 25:
                    if page.images or len(page.chars) == 0:
                        info["scanned_pages"].append(pno + 1)
                        if not ocr_ok:
                            state["block"] = None
                            continue
                        words = _ocr_words(page)
                        method = "ocr"
                        info["ocr_pages"].append(pno + 1)
                else:
                    info["text_pages"] += 1
                # drop running headers/footers (page numbers, legends) in the top/bottom margins
                words = [w for w in words if page.height * 0.05 < w["top"] < page.height * 0.93]
                if not words:
                    state["block"] = None
                    continue
                lines = _group_lines(words, tol=4.0 if method == "ocr" else 2.5)
                _parse_page(lines, name, pno + 1, method, fye_month, state, ex)
            except Exception as e:
                info["errors"].append(f"Page {pno + 1}: could not be read ({e}).")
                state["block"] = None
        pdf.close()
        if info["scanned_pages"] and not ocr_ok:
            ex.messages.append(f"{name}: {len(info['scanned_pages'])} scanned page(s) were skipped. {ocr_msg}")
        elif info["ocr_pages"]:
            ex.messages.append(f"{name}: {len(info['ocr_pages'])} scanned page(s) read with OCR ({ocr_msg}). "
                               f"OCR can misread digits - check flagged values against the PDF.")
    _drop_empty_blocks(ex)
    _classify_by_content(ex)
    if not ex.rows:
        ex.messages.append("No financial tables with fiscal-year columns were found. If the statements are images, "
                           "make sure OCR is available; otherwise enter the figures manually.")
    return ex


def _drop_empty_blocks(ex: Extraction):
    used = {r.block_id for r in ex.rows}
    ex.blocks = [b for b in ex.blocks if b.id in used]


def _classify_by_content(ex: Extraction):
    for b in ex.blocks:
        if b.statement:
            continue
        counts = {s: 0 for s in STATEMENTS}
        for r in ex.rows:
            if r.block_id == b.id:
                f, conf, _ = map_label(r.label)
                if f and conf == "exact":
                    counts[C.FIELD_STATEMENT[f]] += 1
        best = max(counts, key=counts.get)
        if counts[best] >= 3:
            b.statement, b.basis = best, "content"
            b.notes.append("No statement title found; classified from its line items. Check this is the primary "
                           "statement and not a summary table.")
        else:
            b.statement, b.basis, b.include = OTHER, "none", False
            b.notes.append("Not recognised as a primary financial statement.")


# ---------------------------------------------------------------------------
# Review tables
# ---------------------------------------------------------------------------
def blocks_frame(ex: Extraction) -> pd.DataFrame:
    rows = []
    for b in ex.blocks:
        n = sum(1 for r in ex.rows if r.block_id == b.id)
        rows.append({"Include": b.include and b.statement != OTHER, "Table": b.id, "File": b.file,
                     "Pages": ", ".join(str(p) for p in b.pages), "Title found": b.title[:70],
                     "Statement": b.statement, "Detected by": b.basis,
                     "Columns (fiscal periods)": ", ".join(c.label for c in b.columns),
                     "Units": b.unit, "Units basis": b.unit_basis, "Period type": b.period_kind,
                     "Read with": "OCR" if b.method == "ocr" else "Text", "Lines": n, "Notes": " ".join(b.notes)})
    return pd.DataFrame(rows)


def apply_block_edits(ex: Extraction, edited: pd.DataFrame) -> list[str]:
    errors = []
    for r in edited.itertuples(index=False):
        b = ex.block(int(r[1]))
        d = dict(zip(edited.columns, r))
        b.include = bool(d["Include"])
        b.statement = d["Statement"]
        b.unit = d["Units"]
        labels = [x.strip() for x in str(d["Columns (fiscal periods)"]).split(",") if x.strip()]
        if len(labels) != len(b.columns):
            errors.append(f"Table {b.id}: {len(labels)} period label(s) given for {len(b.columns)} column(s); "
                          f"periods left unchanged.")
            continue
        parsed = [parse_period(l) for l in labels]
        if any(p is None for p in parsed):
            errors.append(f"Table {b.id}: could not read period label(s) {labels}; use e.g. FY2024 or FY2024 Q2.")
            continue
        if len({p.label for p in parsed}) != len(parsed):
            errors.append(f"Table {b.id}: duplicate period labels {labels}.")
            continue
        for c, p in zip(b.columns, parsed):
            c.label = p.label
    return errors


def included_periods(ex: Extraction) -> list[str]:
    labels = {c.label for b in ex.blocks if b.include and b.statement in STATEMENTS for c in b.columns}
    return sorted(labels, key=lambda l: parse_period(l).sort_key if parse_period(l) else (0, 0), reverse=True)


def rows_frame(ex: Extraction) -> pd.DataFrame:
    """One editable row per extracted line in included statement tables, values in full currency units."""
    periods = included_periods(ex)
    out = []
    for r in ex.rows:
        b = ex.block(r.block_id)
        if not (b.include and b.statement in STATEMENTS):
            continue
        map_text = r.label
        if normalize_label(r.label) in ("total", "subtotal") and r.context:
            map_text = f"Total {r.context}"
        key, conf, _ = map_label(map_text, b.statement)
        if key and C.FIELD_STATEMENT[key] != b.statement and key not in C.CASH_FLOW_TWINS.values():
            conf = "fuzzy"
        flags = list(r.flags)
        if conf == "fuzzy":
            flags.insert(0, "Uncertain match - confirm the standard field")
        d = {"Include": conf == "exact", "Row": r.id, "Table": b.id, "Page": r.page, "Statement": b.statement,
             "Label in PDF": r.label, "Section": r.context,
             "Standard field": C.FIELD_LABELS.get(key, "") if key else "",
             "Match": {"exact": "Exact", "fuzzy": "Needs confirmation", "none": "Unmapped"}[conf]}
        factor = UNIT_FACTORS[b.unit]
        for p in periods:
            d[p] = np.nan
        for c, v in zip(b.columns, r.numbers):
            if c.label in d and pd.notna(v):
                d[c.label] = v * factor
        d["Flags"] = "; ".join(flags)
        d["_basis"] = b.basis
        out.append(d)
    df = pd.DataFrame(out)
    if df.empty:
        return df
    # Duplicate handling: one included row per (statement, field); prefer title-based tables,
    # "Total ..." rows and the earliest page. Others are excluded and flagged.
    df["_key"] = df["Statement"] + "|" + df["Standard field"]
    for key, grp in df[df["Include"] & (df["Standard field"] != "")].groupby("_key"):
        if len(grp) < 2:
            continue
        rank = grp.assign(_t=grp["_basis"].map({"title": 0, "continued": 0, "content": 1, "none": 2}),
                          _tot=~grp["Label in PDF"].str.lower().str.startswith("total"))
        win = rank.sort_values(["_t", "_tot", "Page", "Row"]).index[0]
        for idx in grp.index:
            if idx != win:
                df.at[idx, "Include"] = False
                note = f"Excluded: duplicate of row {df.at[win, 'Row']} ('{df.at[win, 'Label in PDF']}', p.{df.at[win, 'Page']})"
                df.at[idx, "Flags"] = (note + "; " + df.at[idx, "Flags"]).strip("; ")
    return df.drop(columns=["_key", "_basis"])


def to_long(ex: Extraction, edited: pd.DataFrame, original: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Convert the reviewed grid to the long format used by build_dataset_from_mapping.
    Values the user changed are tagged User-entered; others Reported (PDF) / (PDF, OCR)."""
    label_to_key = {v: k for k, v in C.FIELD_LABELS.items()}
    periods = included_periods(ex)
    orig = original.set_index("Row")
    long_rows, map_rows = [], []
    for _, r in edited.iterrows():
        key = label_to_key.get(r["Standard field"], "")
        b = ex.block(int(r["Table"]))
        row = next(x for x in ex.rows if x.id == int(r["Row"]))
        sheet = f"PDF: {b.file}"
        rlabel = f"{r['Label in PDF']} (p.{r['Page']}, row {r['Row']})"
        map_rows.append({"sheet": sheet, "statement": b.statement, "row_label": rlabel, "field": key,
                         "include": bool(r["Include"]) and key != ""})
        col_by_label = {c.label: (j, c) for j, c in enumerate(b.columns)}
        for p in periods:
            v = r[p]
            if pd.isna(v):
                continue
            o = orig.at[int(r["Row"]), p] if p in orig.columns else np.nan
            per = parse_period(p)
            edited_by_user = pd.isna(o) or abs(float(v) - float(o)) > 0.5
            j, c = col_by_label.get(p, (None, None))
            printed = row.raw[j] if j is not None else ""
            src = C.SRC_USER if edited_by_user else (C.SRC_OCR if b.method == "ocr" else C.SRC_PDF)
            prov = (f"{b.file} - page {r['Page']}, table {b.id} ({b.statement}), line '{r['Label in PDF']}', "
                    f"column {c.printed if c else p}, printed '{printed}' ({b.unit})")
            if edited_by_user:
                prov += f" - entered/corrected by user (extracted value: {'blank' if pd.isna(o) else f'{o:,.0f}'})"
            long_rows.append({"sheet": sheet, "row_label": rlabel, "statement": b.statement, "period": per,
                              "raw_value": printed, "value": float(v), "source": src, "provenance": prov})
    raw = {}
    for fname in {b.file for b in ex.blocks}:
        recs = []
        for r in ex.rows:
            b = ex.block(r.block_id)
            if b.file != fname:
                continue
            recs.append({"Page": r.page, "Table": b.id, "Statement": b.statement, "Units": b.unit,
                         "Label": r.label, "Section": r.context,
                         **{f"{c.label} (printed)": t for c, t in zip(b.columns, r.raw)}})
        raw[f"PDF extract - {fname}"[:60]] = pd.DataFrame(recs)
    return pd.DataFrame(long_rows), pd.DataFrame(map_rows), raw

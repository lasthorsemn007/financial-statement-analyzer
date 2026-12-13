"""SQLite persistence via SQLAlchemy.

Each company is an independent record. Saving a company only ever touches rows
that carry its own company_id, inside a single transaction, so updating one company
cannot overwrite another. Saving a *new* company under a name that already exists
is refused unless the caller explicitly chooses to replace that record.
"""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
from sqlalchemy import (Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, delete,
                        select, DateTime)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

import config as C
from modules.data_processing import CompanyDataset, dataset_from_records


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    industry: Mapped[str] = mapped_column(String(200), default="")
    currency: Mapped[str] = mapped_column(String(10), default="USD")
    fye_month: Mapped[int] = mapped_column(Integer, default=12)
    period_type: Mapped[str] = mapped_column(String(20), default="annual")
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    processing_log: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    periods = relationship("PeriodRow", cascade="all, delete-orphan", back_populates="company")
    values = relationship("FinancialValue", cascade="all, delete-orphan", back_populates="company")
    raw_uploads = relationship("RawUpload", cascade="all, delete-orphan", back_populates="company")
    adjustments = relationship("Adjustment", cascade="all, delete-orphan", back_populates="company")
    analyses = relationship("Analysis", cascade="all, delete-orphan", back_populates="company")
    reports = relationship("ReportRecord", cascade="all, delete-orphan", back_populates="company")
    documents = relationship("Document", cascade="all, delete-orphan", back_populates="company")


class PeriodRow(Base):
    __tablename__ = "periods"
    __table_args__ = (UniqueConstraint("company_id", "label"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    label: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(20))
    fiscal_year: Mapped[int] = mapped_column(Integer)
    quarter: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    end_date: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    estimate: Mapped[bool] = mapped_column(Boolean, default=False)
    company = relationship("Company", back_populates="periods")


class FinancialValue(Base):
    __tablename__ = "financial_values"
    __table_args__ = (UniqueConstraint("company_id", "period", "field"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    period: Mapped[str] = mapped_column(String(30))
    field: Mapped[str] = mapped_column(String(60))
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(30))
    provenance: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default="")
    company = relationship("Company", back_populates="values")


class RawUpload(Base):
    __tablename__ = "raw_uploads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    sheet_name: Mapped[str] = mapped_column(String(200))
    content_json: Mapped[str] = mapped_column(Text)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    company = relationship("Company", back_populates="raw_uploads")


class Document(Base):
    """An uploaded source document (PDF annual report, Excel or CSV) for one company."""
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    file_name: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(60))
    stored_path: Mapped[str] = mapped_column(Text, default="")
    pages: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    uploaded_at: Mapped[str] = mapped_column(String(30), default="")
    company = relationship("Company", back_populates="documents")


class Adjustment(Base):
    __tablename__ = "ebitda_adjustments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    period: Mapped[str] = mapped_column(String(30))
    category: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text)
    amount: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="Unverified")
    support: Mapped[str] = mapped_column(Text, default="")
    company = relationship("Company", back_populates="adjustments")


class Analysis(Base):
    __tablename__ = "analyses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    periods: Mapped[str] = mapped_column(Text)
    metrics_json: Mapped[str] = mapped_column(Text)
    observations_json: Mapped[str] = mapped_column(Text, default="[]")
    risk_json: Mapped[str] = mapped_column(Text, default="[]")
    note: Mapped[str] = mapped_column(Text, default="")
    company = relationship("Company", back_populates="analyses")


class ReportRecord(Base):
    __tablename__ = "report_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    report_type: Mapped[str] = mapped_column(String(20))
    file_name: Mapped[str] = mapped_column(String(300))
    periods: Mapped[str] = mapped_column(Text)
    company = relationship("Company", back_populates="reports")


class NameConflict(Exception):
    pass


class Database:
    def __init__(self, url: Optional[str] = None):
        url = url or C.DATABASE_URL
        if url.startswith("sqlite:///") and url != "sqlite:///:memory:":
            C.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url, future=True)
        Base.metadata.create_all(self.engine)
        self._migrate()
        self.Session = sessionmaker(self.engine, expire_on_commit=False)

    def _migrate(self):
        """Add columns introduced after a database was first created (keeps existing data)."""
        with self.engine.begin() as con:
            cols = {r[1] for r in con.exec_driver_sql("PRAGMA table_info(financial_values)")}
            if "provenance" not in cols:
                con.exec_driver_sql("ALTER TABLE financial_values ADD COLUMN provenance TEXT DEFAULT ''")

    # ---------------- companies ----------------
    def list_companies(self) -> pd.DataFrame:
        with self.Session() as s:
            rows = s.execute(select(Company)).scalars().all()
            out = []
            for c in rows:
                out.append({"id": c.id, "Company": c.name, "Industry": c.industry,
                            "Periods": ", ".join(sorted(p.label for p in c.periods)),
                            "Values": len(c.values), "Documents": len(c.documents), "Adjustments": len(c.adjustments),
                            "Saved analyses": len(c.analyses), "Reports": len(c.reports),
                            "Sample": c.is_sample, "Last updated": c.updated_at.strftime("%Y-%m-%d %H:%M")})
            return pd.DataFrame(out)

    def find_by_name(self, name: str) -> Optional[int]:
        with self.Session() as s:
            c = s.execute(select(Company).where(Company.name == name)).scalar_one_or_none()
            return c.id if c else None

    def save_company(self, ds: CompanyDataset, replace_existing_name: bool = False) -> int:
        """Insert or update ONE company. Returns its id and sets ds.company_id."""
        with self.Session.begin() as s:
            if ds.company_id is not None:
                c = s.get(Company, ds.company_id)
                if c is None:
                    ds.company_id = None
            if ds.company_id is None:
                existing = s.execute(select(Company).where(Company.name == ds.name)).scalar_one_or_none()
                if existing and not replace_existing_name:
                    raise NameConflict(f"A company named '{ds.name}' already exists in the database.")
                c = existing or Company(name=ds.name)
                if existing is None:
                    s.add(c)
                    s.flush()
            else:
                clash = s.execute(select(Company).where(Company.name == ds.name, Company.id != ds.company_id)).scalar_one_or_none()
                if clash:
                    raise NameConflict(f"Another saved company is already named '{ds.name}'.")
            c.name, c.industry, c.currency = ds.name, ds.industry, ds.currency
            c.fye_month, c.period_type, c.is_sample, c.notes = ds.fye_month, ds.period_type, ds.is_sample, ds.notes
            c.processing_log = json.dumps(ds.processing_log)
            c.updated_at = _now()
            cid = c.id
            # Replace only this company's child rows
            for model in (PeriodRow, FinancialValue, Adjustment, Document):
                s.execute(delete(model).where(model.company_id == cid))
            for pm in ds.period_meta():
                s.add(PeriodRow(company_id=cid, label=pm["label"], kind=pm["kind"], fiscal_year=pm["fiscal_year"],
                                quarter=pm["quarter"], end_date=pm["end_date"], estimate=pm["estimate"]))
            for r in ds.to_records():
                s.add(FinancialValue(company_id=cid, **r))
            for a in ds.adjustments:
                s.add(Adjustment(company_id=cid, period=a["period"], category=a["category"],
                                 description=a["description"], amount=float(a["amount"]),
                                 status=a.get("status", "Unverified"), support=a.get("support", "")))
            for d in ds.documents:
                s.add(Document(company_id=cid, file_name=d.get("file_name", ""), kind=d.get("kind", ""),
                               stored_path=d.get("stored_path", ""), pages=d.get("pages"),
                               summary=d.get("summary", ""), uploaded_at=d.get("uploaded_at", "")))
            # Raw uploads are append-only: keep originals, add new sheets not yet stored
            stored = {r.sheet_name for r in s.execute(select(RawUpload).where(RawUpload.company_id == cid)).scalars()}
            for sheet, df in (ds.raw or {}).items():
                if sheet not in stored:
                    s.add(RawUpload(company_id=cid, sheet_name=sheet,
                                    content_json=df.astype(object).where(pd.notna(df), None).to_json(orient="split", default_handler=str)))
        ds.company_id = cid
        return cid

    def load_company(self, company_id: int) -> CompanyDataset:
        with self.Session() as s:
            c = s.get(Company, company_id)
            if c is None:
                raise KeyError(f"Company {company_id} not found")
            meta = dict(name=c.name, industry=c.industry, currency=c.currency, fye_month=c.fye_month,
                        period_type=c.period_type, is_sample=c.is_sample, notes=c.notes, company_id=c.id)
            records = [{"period": v.period, "field": v.field, "value": v.value, "source": v.source,
                        "provenance": v.provenance or ""} for v in c.values]
            pmeta = [{"label": p.label, "kind": p.kind, "fiscal_year": p.fiscal_year, "quarter": p.quarter,
                      "end_date": p.end_date, "estimate": p.estimate} for p in c.periods]
            ds = dataset_from_records(meta, records, pmeta)
            ds.processing_log = json.loads(c.processing_log or "[]")
            ds.adjustments = [{"period": a.period, "category": a.category, "description": a.description,
                               "amount": a.amount, "status": a.status, "support": a.support} for a in c.adjustments]
            ds.documents = [{"file_name": d.file_name, "kind": d.kind, "stored_path": d.stored_path, "pages": d.pages,
                             "summary": d.summary, "uploaded_at": d.uploaded_at} for d in c.documents]
            ds.raw = {}
            for r in c.raw_uploads:
                try:
                    ds.raw[r.sheet_name] = pd.read_json(io.StringIO(r.content_json), orient="split")
                except ValueError:
                    pass
            return ds

    def delete_company(self, company_id: int):
        with self.Session.begin() as s:
            c = s.get(Company, company_id)
            if c:
                s.delete(c)

    # ---------------- analyses & reports ----------------
    def save_analysis(self, company_id: int, periods: list[str], metrics: pd.DataFrame,
                      observations: list[str], risks: list[dict], note: str = "") -> int:
        with self.Session.begin() as s:
            a = Analysis(company_id=company_id, periods=json.dumps(periods),
                         metrics_json=metrics.to_json(orient="split"),
                         observations_json=json.dumps(observations), risk_json=json.dumps(risks), note=note)
            s.add(a)
            s.flush()
            return a.id

    def list_analyses(self, company_id: Optional[int] = None) -> pd.DataFrame:
        with self.Session() as s:
            q = select(Analysis, Company.name).join(Company)
            if company_id is not None:
                q = q.where(Analysis.company_id == company_id)
            rows = s.execute(q.order_by(Analysis.created_at.desc())).all()
            return pd.DataFrame([{"id": a.id, "Company": n, "Saved": a.created_at.strftime("%Y-%m-%d %H:%M"),
                                  "Periods": ", ".join(json.loads(a.periods)), "Note": a.note} for a, n in rows])

    def load_analysis(self, analysis_id: int) -> dict:
        with self.Session() as s:
            a = s.get(Analysis, analysis_id)
            if a is None:
                raise KeyError(analysis_id)
            return {"periods": json.loads(a.periods),
                    "metrics": pd.read_json(io.StringIO(a.metrics_json), orient="split"),
                    "observations": json.loads(a.observations_json), "risks": json.loads(a.risk_json),
                    "note": a.note, "created_at": a.created_at}

    def record_report(self, company_id: int, report_type: str, file_name: str, periods: list[str]) -> int:
        with self.Session.begin() as s:
            r = ReportRecord(company_id=company_id, report_type=report_type, file_name=file_name,
                             periods=json.dumps(periods))
            s.add(r)
            s.flush()
            return r.id

    def list_reports(self, company_id: Optional[int] = None) -> pd.DataFrame:
        with self.Session() as s:
            q = select(ReportRecord, Company.name).join(Company)
            if company_id is not None:
                q = q.where(ReportRecord.company_id == company_id)
            rows = s.execute(q.order_by(ReportRecord.created_at.desc())).all()
            return pd.DataFrame([{"Company": n, "Generated": r.created_at.strftime("%Y-%m-%d %H:%M"),
                                  "Type": r.report_type, "File": r.file_name,
                                  "Periods": ", ".join(json.loads(r.periods))} for r, n in rows])

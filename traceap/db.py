import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from filelock import FileLock
from sqlalchemy import (
    JSON,
    Column,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    event,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

ROOT = Path(os.getenv("TRACE_DATA", ".data")).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
URL = os.getenv("TRACE_DB") or f"sqlite:///{(ROOT / 'cases.db').as_posix()}"
engine = create_engine(URL, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def pragmas(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")


insert = pg_insert if engine.dialect.name == "postgresql" else sqlite_insert
meta = MetaData()
po = Table(
    "purchase_orders",
    meta,
    Column("po_number", String(64), primary_key=True),
    Column("vendor_id", String(64), nullable=False),
    Column("vendor_name", String(120), nullable=False),
    Column("currency", String(3), nullable=False),
    Column("gross_total", Numeric(16, 2), nullable=False),
)
cases = Table(
    "cases",
    meta,
    Column("id", String(36), primary_key=True),
    Column("digest", String(64), unique=True, nullable=False),
    Column("pdf", LargeBinary, nullable=False),
    Column("created", String(40), nullable=False),
    Column("status", String(32), nullable=False),
    Column("tolerance", Numeric(16, 2), nullable=False),
    Column("provider", String(20), nullable=False),
    Column("invoice_amount", Numeric(16, 2)),
    Column("po_amount", Numeric(16, 2)),
    Column("difference", Numeric(16, 2)),
    Column("evidence", JSON),
    Column("pages", JSON),
    Column("lookup", JSON),
    Column("rules", JSON),
)
keys = Table(
    "business_keys",
    meta,
    Column("vendor", String(64), primary_key=True),
    Column("invoice", String(64), primary_key=True),
    Column("first_case", ForeignKey("cases.id"), nullable=False),
)
events = Table(
    "audit",
    meta,
    Column("id", Integer, primary_key=True),
    Column("case_id", ForeignKey("cases.id"), index=True),
    Column("key", String(100), nullable=False),
    Column("at", String(40), nullable=False),
    Column("detail", JSON, nullable=False),
    UniqueConstraint("case_id", "key"),
)
reviews = Table(
    "decisions",
    meta,
    Column("case_id", ForeignKey("cases.id"), primary_key=True),
    Column("reviewer", String(80)),
    Column("action", String(12)),
    Column("reason", String(500)),
    Column("at", String(40)),
)


def now():
    return datetime.now(timezone.utc).isoformat()


def audit(conn, cid, key, detail):
    conn.execute(
        insert(events)
        .values(case_id=cid, key=key, at=now(), detail=detail)
        .on_conflict_do_nothing()
    )


def seed():
    with FileLock(str(ROOT / "schema.lock")), engine.begin() as c:
        meta.create_all(c)
        c.execute(
            insert(po)
            .values(
                po_number="PO-2026-0042",
                vendor_id="VEND-017",
                vendor_name="Northstar Office Supplies",
                currency="INR",
                gross_total=Decimal("50000.00"),
            )
            .on_conflict_do_nothing()
        )


def get(cid, conn):
    row = (
        conn.execute(
            select(*(c for c in cases.c if c.name != "pdf")).where(cases.c.id == cid)
        )
        .mappings()
        .first()
    )
    if not row:
        raise KeyError(cid)
    return dict(row)


if __name__ == "__main__":
    seed()

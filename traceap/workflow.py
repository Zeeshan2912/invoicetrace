import asyncio
import hashlib
import logging
import os
from decimal import Decimal
from functools import wraps
from time import monotonic
from typing import TypedDict
from uuid import uuid4

from filelock import FileLock
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select, update

from . import db, extract, ollama, tool
from .rules import reconcile
from .schema import Invoice, Lookup, Review

log = logging.getLogger("uvicorn.error")


class State(TypedDict, total=False):
    cid: str
    cycle: int
    route: str
    decision: dict


class Conflict(ValueError):
    pass


def save(c, cid, **changes):
    c.execute(update(db.cases).where(db.cases.c.id == cid).values(**changes))


def stage(fn):
    @wraps(fn)
    def execute(s):
        start = monotonic()
        try:
            return fn(s)
        finally:
            log.info(
                "case=%s stage=%s elapsed_ms=%.1f",
                s["cid"],
                fn.__name__,
                (monotonic() - start) * 1000,
            )

    return execute


def failure(s, category):
    with db.engine.begin() as c:
        save(c, s["cid"], status="Retryable failure")
        db.audit(c, s["cid"], f"failure.{s['cycle']}", {"category": category})
    log.warning("case=%s category=%s", s["cid"], category)
    return {"route": "failure"}


@stage
def extraction(s):
    cid = s["cid"]
    with db.engine.connect() as c:
        row = db.get(cid, c)
        if row["evidence"]:
            return {"route": "lookup"}
        data = c.scalar(select(db.cases.c.pdf).where(db.cases.c.id == cid))
    try:
        pages = extract.pages(data)
        invoice = (
            ollama.extract(pages)
            if row["provider"] == "ollama"
            else extract.extract(pages)
        )
    except Exception as exc:
        return failure(s, "extraction." + type(exc).__name__)
    with db.engine.begin() as c:
        save(
            c,
            cid,
            evidence=invoice.model_dump(),
            pages=[p.model_dump() for p in pages],
            invoice_amount=Decimal(invoice.gross_total.normalized)
            if invoice.gross_total.normalized
            else None,
        )
        db.audit(
            c,
            cid,
            "extracted",
            {"provider": row["provider"], "page_methods": [p.method for p in pages]},
        )
    return {"route": "lookup"}


@stage
def purchase_order(s):
    cid, cycle = s["cid"], s["cycle"]
    with db.engine.connect() as c:
        row = db.get(cid, c)
    number = row["evidence"]["po_number"]["normalized"]
    previous = row["lookup"]
    if previous and previous["outcome"] in ("found", "not_found", "no_reference"):
        return {"route": "validate"}
    result = Lookup(outcome="no_reference")
    if number:
        for attempt in range(1, 3):
            result = asyncio.run(tool.lookup(number))
            with db.engine.begin() as c:
                db.audit(
                    c,
                    cid,
                    f"lookup.{cycle}.{attempt}",
                    {"outcome": result.outcome, "po_number": number},
                )
            if result.outcome != "unavailable":
                break
    with db.engine.begin() as c:
        save(
            c,
            cid,
            lookup=result.model_dump(mode="json"),
            po_amount=result.po.gross_total if result.po else None,
        )
    if result.outcome in ("invalid_response", "unavailable"):
        return failure(s, "lookup." + result.outcome)
    return {"route": "validate"}


@stage
def validation(s):
    cid = s["cid"]
    with db.engine.begin() as c:
        row = db.get(cid, c)
        invoice, lookup = Invoice(**row["evidence"]), Lookup(**row["lookup"])
        related = None
        if (
            lookup.po
            and invoice.vendor_id.normalized == lookup.po.vendor_id
            and invoice.vendor_name.normalized
            and invoice.vendor_name.normalized.casefold()
            == lookup.po.vendor_name.casefold()
            and invoice.invoice_number.normalized
        ):
            key = {
                "vendor": lookup.po.vendor_id,
                "invoice": invoice.invoice_number.normalized,
            }
            c.execute(
                db.insert(db.keys)
                .values(**key, first_case=cid)
                .on_conflict_do_nothing()
            )
            first = c.scalar(select(db.keys.c.first_case).filter_by(**key))
            related = first if first != cid else None
        rules = reconcile(invoice, lookup, related, row["tolerance"])
        needs_review = bool(rules["reasons"])
        save(
            c,
            cid,
            rules=rules,
            difference=Decimal(rules["difference"])
            if rules["difference"] is not None
            else None,
            status="Needs review" if needs_review else "Processing",
        )
        db.audit(c, cid, "reconciled", rules)
    return {"route": "review" if needs_review else "final"}


def review(s):
    decision = interrupt({"case_id": s["cid"]})
    return {"decision": Review.model_validate(decision).model_dump()}


@stage
def finalization(s):
    cid = s["cid"]
    with db.engine.begin() as c:
        decision = s.get("decision")
        status = "Matched"
        if decision:
            c.execute(
                db.insert(db.reviews)
                .values(case_id=cid, at=db.now(), **decision)
                .on_conflict_do_nothing()
            )
            stored = (
                c.execute(select(db.reviews).where(db.reviews.c.case_id == cid))
                .mappings()
                .one()
            )
            status = (
                "Approved exception" if stored["action"] == "approve" else "Rejected"
            )
        save(c, cid, status=status)
        db.audit(
            c,
            cid,
            "finalized",
            {"status": status, **(dict(stored) if decision else {})},
        )
    return {"route": "done"}


def graph(saver):
    g = StateGraph(State)
    for name, node in [
        ("extract", extraction),
        ("lookup", purchase_order),
        ("validate", validation),
        ("review", review),
        ("final", finalization),
    ]:
        g.add_node(name, node)
    g.add_edge(START, "extract")
    for name, target in [("extract", "lookup"), ("lookup", "validate")]:
        g.add_conditional_edges(
            name, lambda s: s["route"], {target: target, "failure": END}
        )
    g.add_conditional_edges(
        "validate", lambda s: s["route"], {"review": "review", "final": "final"}
    )
    g.add_edge("review", "final")
    g.add_edge("final", END)
    return g.compile(checkpointer=saver)


def intake(data):
    digest = hashlib.sha256(data).hexdigest()
    with db.engine.begin() as c:
        cid = str(uuid4())
        tolerance = Decimal(os.getenv("TRACE_TOLERANCE", "0.00"))
        if (
            not tolerance.is_finite()
            or tolerance < 0
            or tolerance != tolerance.quantize(Decimal(".01"))
        ):
            raise ValueError("Invalid configured tolerance")
        inserted = c.execute(
            db.insert(db.cases)
            .values(
                id=cid,
                digest=digest,
                pdf=data,
                created=db.now(),
                status="Processing",
                tolerance=tolerance,
                provider=os.getenv("TRACE_EXTRACTOR", "deterministic"),
            )
            .on_conflict_do_nothing(index_elements=["digest"])
            .returning(db.cases.c.id)
        ).scalar()
        if not inserted:
            return c.scalar(
                select(db.cases.c.id).where(db.cases.c.digest == digest)
            ), False
        db.audit(c, cid, "received", {"bytes": len(data)})
    return cid, True


def drive(cid, action="recover", decision=None):
    with (
        FileLock(str(db.ROOT / f"{cid}.lock"), timeout=180),
        SqliteSaver.from_conn_string(str(db.ROOT / "graph.db")) as saver,
    ):
        g = graph(saver)
        config = {"configurable": {"thread_id": cid}}
        snap = g.get_state(config)
        if not snap.values:
            g.invoke({"cid": cid, "cycle": 1}, config)
        elif snap.next and not any(t.interrupts for t in snap.tasks):
            g.invoke(None, config)
        snap = g.get_state(config)
        with db.engine.connect() as c:
            row = db.get(cid, c)
        if action == "review":
            if row["status"] != "Needs review" or not any(
                t.interrupts for t in snap.tasks
            ):
                with db.engine.connect() as c:
                    old = (
                        c.execute(select(db.reviews).filter_by(case_id=cid))
                        .mappings()
                        .first()
                    )
                if old and all(old[k] == v for k, v in decision.model_dump().items()):
                    return
                raise Conflict("Case has no pending review")
            g.invoke(Command(resume=decision.model_dump()), config)
        elif action == "retry":
            if row["status"] != "Retryable failure":
                raise Conflict("Case has no retryable failure")
            g.invoke({"cid": cid, "cycle": snap.values["cycle"] + 1}, config)

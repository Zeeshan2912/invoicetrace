from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select

from . import db
from .extract import LIMIT, inspect_pdf
from .schema import Review
from .workflow import Conflict, drive, intake


@asynccontextmanager
async def lifespan(app):
    from starlette.concurrency import run_in_threadpool

    db.seed()
    with db.engine.connect() as c:
        pending = c.scalars(
            select(db.cases.c.id).where(
                db.cases.c.status.in_(
                    ["Processing", "Needs review", "Retryable failure"]
                )
            )
        ).all()
    for cid in pending:
        await run_in_threadpool(drive, cid)
    yield


app = FastAPI(title="InvoiceTrace", version="1.0", lifespan=lifespan)


class UploadLimit:
    """Limit the entire multipart envelope before an upload can fill temporary storage."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != "/cases"
        ):
            return await self.app(scope, receive, send)
        size = 0

        async def bounded():
            nonlocal size
            msg = await receive()
            size += len(msg.get("body", b""))
            if size > LIMIT + 65536:
                raise HTTPException(413, "The PDF upload exceeds 5 MiB.")
            return msg

        await self.app(scope, bounded, send)


app.add_middleware(UploadLimit)


def detail(cid):
    with db.engine.connect() as c:
        try:
            row = db.get(str(cid), c)
        except KeyError:
            raise HTTPException(404, "Unknown case")
        decision = (
            c.execute(select(db.reviews).filter_by(case_id=str(cid))).mappings().first()
        )
        return {
            **row,
            "decision": dict(decision) if decision else None,
            **{
                k: str(row[k]) if row[k] is not None else None
                for k in ("tolerance", "invoice_amount", "po_amount", "difference")
            },
        }


@app.get("/health")
def health():
    with db.engine.connect() as c:
        c.execute(select(1))
    return {"status": "ok"}


@app.post("/cases")
def upload(file: UploadFile):
    data = file.file.read(LIMIT + 1)
    try:
        inspect_pdf(data)
    except ValueError as exc:
        raise HTTPException(413 if len(data) > LIMIT else 422, str(exc))
    cid, fresh = intake(data)
    drive(cid)
    return {"case": detail(cid), "existing": not fresh}


@app.get("/cases")
def queue():
    with db.engine.connect() as c:
        return [
            dict(row)
            for row in c.execute(
                select(db.cases.c.id, db.cases.c.status, db.cases.c.created).order_by(
                    db.cases.c.created.desc()
                )
            ).mappings()
        ]


@app.get("/cases/{cid}")
def case(cid: UUID):
    return detail(cid)


@app.get("/cases/{cid}/pdf")
def original(cid: UUID):
    with db.engine.connect() as c:
        data = c.scalar(select(db.cases.c.pdf).filter_by(id=str(cid)))
    if data is None:
        raise HTTPException(404, "Unknown case")
    return Response(bytes(data), media_type="application/pdf")


@app.get("/cases/{cid}/audit")
def history(cid: UUID):
    detail(cid)
    with db.engine.connect() as c:
        return [
            dict(e)
            for e in c.execute(
                select(db.events).filter_by(case_id=str(cid)).order_by(db.events.c.id)
            ).mappings()
        ]


def transition(cid, action, decision=None):
    detail(cid)
    try:
        drive(str(cid), action, decision)
    except Conflict as exc:
        raise HTTPException(409, str(exc))
    return detail(cid)


@app.post("/cases/{cid}/review")
def review(cid: UUID, body: Review):
    return transition(cid, "review", body)


@app.post("/cases/{cid}/retry")
def retry(cid: UUID):
    return transition(cid, "retry")

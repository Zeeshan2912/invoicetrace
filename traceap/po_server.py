from mcp.server.fastmcp import FastMCP
from sqlalchemy import select

from .db import engine, po
from .schema import Lookup, PurchaseOrder

server = FastMCP("InvoiceTrace purchase orders")


@server.tool()
def get_purchase_order(po_number: str) -> Lookup:
    """Read one purchase order by exact number."""
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        else:
            conn.exec_driver_sql("PRAGMA query_only=ON")
        row = (
            conn.execute(select(po).where(po.c.po_number == po_number))
            .mappings()
            .first()
        )
    return (
        Lookup(outcome="found", po=PurchaseOrder(**row))
        if row
        else Lookup(outcome="not_found")
    )


if __name__ == "__main__":
    server.run(transport="stdio")

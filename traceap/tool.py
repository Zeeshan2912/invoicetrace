import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

from .db import ROOT, URL
from .schema import Lookup


async def lookup(number):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "traceap.po_server"],
        env={"TRACE_DATA": str(ROOT), "TRACE_DB": URL},
    )
    try:
        async with asyncio.timeout(float(os.getenv("TRACE_TOOL_TIMEOUT", "25"))):
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    result = await session.call_tool(
                        "get_purchase_order", {"po_number": number}
                    )
    except Exception:
        return Lookup(outcome="unavailable")
    return decode(result, number)


def decode(result, number):
    if result.isError:
        return Lookup(outcome="unavailable")
    try:
        parsed = Lookup.model_validate(result.structuredContent)
        if parsed.outcome not in ("found", "not_found") or (
            parsed.po and parsed.po.po_number != number
        ):
            raise ValueError("Unexpected tool result")
        return parsed
    except (ValueError, ValidationError):
        return Lookup(outcome="invalid_response")

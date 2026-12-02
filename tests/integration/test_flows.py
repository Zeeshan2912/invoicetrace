import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
from scripts.fixtures import make
from traceap import tool
from traceap.extract import pages
from traceap.schema import Lookup


def submit(api, data):
    r = api.post("/cases", files={"file": ("invoice.pdf", data, "application/pdf")})
    r.raise_for_status()
    return r.json()


def test_real_mcp(api):
    found = asyncio.run(tool.lookup("PO-2026-0042"))
    assert found.outcome == "found" and str(found.po.gross_total) == "50000.00"
    assert asyncio.run(tool.lookup("PO-absent")).outcome == "not_found"


def test_real_ocr(api):
    data = Path("samples/INV-1050.pdf").read_bytes()
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        assert not pdf[0].get_text().strip()
    case = submit(api, data)["case"]
    assert case["status"] == "Matched"
    assert case["pages"][0]["method"] == "ocr" and case["invoice_amount"] == "50000.00"


def test_concurrent_idempotence_and_reviews(api):
    data = Path("samples/INV-1048.pdf").read_bytes()
    with ThreadPoolExecutor(3) as pool:
        outputs = list(pool.map(lambda _: submit(api, data), range(3)))
    assert sum(not o["existing"] for o in outputs) == 1
    assert len({o["case"]["id"] for o in outputs}) == 1
    case = outputs[0]["case"]
    assert case["difference"] == "2000.00" and case["status"] == "Needs review"
    assert api.get("/cases/" + case["id"] + "/pdf").content == data
    url = "/cases/" + case["id"]
    choices = [
        {
            "reviewer": "Demo A",
            "action": "approve",
            "reason": "Exception accepted in demo",
        },
        {
            "reviewer": "Demo B",
            "action": "reject",
            "reason": "Invoice exceeds commitment",
        },
    ]
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda d: api.post(url + "/review", json=d), choices))
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = choices[next(i for i, r in enumerate(responses) if r.is_success)]
    assert api.post(url + "/review", json=winner).is_success
    assert [e["key"] for e in api.get(url + "/audit").json()].count("finalized") == 1
    assert api.get(url).json()["rules"] == case["rules"]
    distinct = submit(api, make("INV-1048", 1, False, "52000.00", "duplicate"))["case"]
    assert (
        distinct["id"] != case["id"] and distinct["rules"]["related_case"] == case["id"]
    )
    assert {f["code"] for f in distinct["rules"]["reasons"]} == {
        "POSSIBLE_DUPLICATE",
        "AMOUNT_MISMATCH",
    }


def test_timeout_then_retry(api, monkeypatch):
    monkeypatch.setenv("TRACE_TOOL_TIMEOUT", "0.001")
    case = submit(api, make("INV-RETRY", 0, False, "50000.00", "match"))["case"]
    assert (
        case["status"] == "Retryable failure"
        and case["lookup"]["outcome"] == "unavailable"
    )
    url = "/cases/" + case["id"]
    monkeypatch.delenv("TRACE_TOOL_TIMEOUT")
    assert api.post(url + "/retry").json()["status"] == "Matched"
    keys = [e["key"] for e in api.get(url + "/audit").json()]
    assert "lookup.1.2" in keys and keys.count("extracted") == 1


def test_invalid_response_and_missing_po(api, monkeypatch):
    async def invalid(number):
        return Lookup(outcome="invalid_response")

    with monkeypatch.context() as m:
        m.setattr(tool, "lookup", invalid)
        failed = submit(api, make("INV-INVALID", 0, False, "50000.00", "match"))["case"]
    assert (
        failed["status"] == "Retryable failure"
        and failed["lookup"]["outcome"] == "invalid_response"
    )
    raw = make("INV-NOPO", 0, False, "50000.00", "match")
    # Build a valid independent PDF with an unknown reference.
    original = pages(raw)[0].text.replace("PO-2026-0042", "PO-2026-9999")
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((35, 40), original)
        missing = submit(api, pdf.tobytes())["case"]
    assert (
        missing["status"] == "Needs review"
        and missing["rules"]["reasons"][0]["code"] == "PO_NOT_FOUND"
    )

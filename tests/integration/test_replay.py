from types import SimpleNamespace

import pytest
from scripts.fixtures import make
from traceap import tool, workflow


def test_replay_after_business_commit(api, monkeypatch):
    data = make("INV-REPLAY", 0, False, "52000.00", "mismatch")
    cid = api.post("/cases", files={"file": ("replay.pdf", data)}).json()["case"]["id"]
    url = f"/cases/{cid}"
    body = {
        "reviewer": "Demo Analyst",
        "action": "reject",
        "reason": "Unresolved overage",
    }
    original = workflow.finalization

    def interrupted_after_commit(state):
        original(state)
        raise RuntimeError("Simulated process loss after database commit")

    with monkeypatch.context() as m:
        m.setattr(workflow, "finalization", interrupted_after_commit)
        with pytest.raises(RuntimeError, match="Simulated process loss"):
            api.post(url + "/review", json=body)
    assert api.post(url + "/review", json=body).json()["status"] == "Rejected"
    assert api.get(url).json()["difference"] == "2000.00"
    assert [e["key"] for e in api.get(url + "/audit").json()].count("finalized") == 1


def test_response_contract(api):
    wrong = SimpleNamespace(
        isError=False, structuredContent={"outcome": "found", "po": None}
    )
    assert tool.decode(wrong, "PO-2026-0042").outcome == "invalid_response"


def test_intake_errors(api):
    assert api.post("/cases", files={"file": ("fake.pdf", b"png")}).status_code == 422
    assert (
        api.post(
            "/cases", files={"file": ("huge.pdf", b"%PDF-" + b"x" * 5500000)}
        ).status_code
        == 413
    )

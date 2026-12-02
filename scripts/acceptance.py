"""Run against an isolated Compose project. Restart only its API service."""

import os
import subprocess
import time
from pathlib import Path

import httpx
from streamlit.testing.v1 import AppTest


def button(ui, label):
    return next(b for b in ui.button if b.label == label)


def main():
    base = os.getenv("TRACE_API", "http://127.0.0.1:8011")
    project = os.environ["TRACE_QA_PROJECT"]
    if not project.startswith("invoicetrace-qa"):
        raise ValueError("Use a separate invoicetrace-qa project for this restart test")
    data = Path("samples/INV-1048.pdf").read_bytes()
    with httpx.Client(base_url=base, timeout=60) as api:
        assert api.get("/cases").json() == [], (
            "Run this acceptance test with a fresh QA database"
        )
        ui = AppTest.from_file("desk.py").run(timeout=30)
        ui.file_uploader[0].upload("INV-1048.pdf", data, "application/pdf").run()
        button(ui, "Reconcile invoice").click().run(timeout=120)
        assert not ui.exception
        cid = ui.session_state["selected"]
        url = "/cases/" + cid
        case = api.get(url).json()
        assert case["status"] == "Needs review" and case["difference"] == "2000.00"
        assert case["invoice_amount"] == "52000.00" and case["po_amount"] == "50000.00"
        src = case["evidence"]["gross_total"]["sources"][0]
        assert src["page"] == 1 and "52,000.00" in src["snippet"]
        print("Uploaded via Streamlit:", cid, src, flush=True)
        subprocess.run(
            ["docker", "compose", "-p", project, "restart", "api"], check=True
        )
        for _ in range(90):
            try:
                if api.get("/health", timeout=2).is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        assert api.get(url).json()["status"] == "Needs review"
        ui = AppTest.from_file("desk.py").run(timeout=30)
        ui.text_input[0].set_value("Asha Demo")
        ui.text_area[0].set_value(
            "Synthetic variance of INR 2,000.00 reviewed and accepted."
        )
        button(ui, "Record decision").click().run(timeout=30)
        assert not ui.exception
        final = api.get(url).json()
        assert (
            final["status"] == "Approved exception" and final["rules"] == case["rules"]
        )
        ui.file_uploader[0].upload("same.pdf", data, "application/pdf").run()
        button(ui, "Reconcile invoice").click().run(timeout=60)
        assert (
            ui.session_state["selected"] == cid and len(api.get("/cases").json()) == 1
        )
        events = api.get(url + "/audit").json()
        assert [e["key"] for e in events].count("finalized") == 1
        assert events[-1]["detail"]["reviewer"] == "Asha Demo"
        print(
            "Restart + resume + identical upload passed:",
            final["status"],
            [e["key"] for e in events],
        )


if __name__ == "__main__":
    main()

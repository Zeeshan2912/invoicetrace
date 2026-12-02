import os
from decimal import Decimal

import httpx
import pymupdf
import streamlit as st

st.set_page_config(page_title="InvoiceTrace · Accounts payable", layout="wide")
BASE = os.getenv("TRACE_API", "http://127.0.0.1:8011")


def request(method, path, **kwargs):
    try:
        r = httpx.request(method, BASE + path, timeout=240, **kwargs)
        r.raise_for_status()
    except httpx.HTTPStatusError as e:
        st.error(
            f"Request declined ({e.response.status_code}): {e.response.json().get('detail', 'Unknown error')}"
        )
        st.stop()
    except httpx.HTTPError:
        st.error("Could not reach the case API. Check the Compose services.")
        st.stop()
    return r


def money(value):
    return f"{Decimal(value):,.2f}" if value is not None else "—"


st.title("InvoiceTrace")
st.caption("Sahyadri Works · Accounts payable")
with st.sidebar:
    st.header("Invoice intake")
    file = st.file_uploader("Invoice PDF", type="pdf")
    if st.button("Reconcile invoice", type="primary", disabled=file is None):
        with st.spinner("Reading invoice and checking purchase order…"):
            res = request(
                "POST",
                "/cases",
                files={"file": (file.name, file.getvalue(), "application/pdf")},
            ).json()
        st.session_state.selected = res["case"]["id"]
        st.session_state.notice = (
            "Identical file · opened its original case"
            if res["existing"]
            else "Invoice received"
        )
    st.header("Case queue")
    rows = request("GET", "/cases").json()
    if not rows:
        st.info("Upload a PDF to open the first case.")
        st.stop()
    names = {r["id"]: f"{r['status']} · {r['id'][:8]}" for r in rows}
    cid = st.selectbox("Open case", list(names), format_func=names.get, key="selected")
    st.button("Refresh queue")
if msg := st.session_state.pop("notice", None):
    st.info(msg)
case = request("GET", f"/cases/{cid}").json()
fields = case["evidence"] or {}


def value(k):
    return fields.get(k, {}).get("normalized")


po = (case["lookup"] or {}).get("po") or {}
rules = case["rules"] or {}
st.subheader(value("invoice_number") or "Invoice case")
st.caption(f"{case['status']}  ·  {cid}")
a, b, c = st.columns(3)
a.metric(
    f"Invoice gross · {value('currency') or '—'}",
    money(case["invoice_amount"]),
    border=True,
)
b.metric(f"PO gross · {po.get('currency', '—')}", money(case["po_amount"]), border=True)
diff = case["difference"]
c.metric(
    "Invoice minus PO",
    ("+" if diff and Decimal(diff) > 0 else "") + money(diff),
    border=True,
)
work, evidence, audit = st.tabs(["Reconciliation", "Source evidence", "Audit history"])
with work:
    if case["status"] == "Retryable failure":
        log = request("GET", f"/cases/{cid}/audit").json()
        category = next(
            (
                e["detail"].get("category")
                for e in reversed(log)
                if e["key"].startswith("failure.")
            ),
            None,
        )
        st.error(f"Operational failure · {category}. The case can be retried.")
        if st.button("Retry failed stage"):
            request("POST", f"/cases/{cid}/retry")
            st.rerun()
    if rules:
        st.caption(f"Absolute tolerance {case['tolerance']} · Both totals include tax")
        for item in rules["reasons"]:
            st.warning(f"{item['code']} · {item['detail']}")
        if not rules["reasons"]:
            st.success("Matched under the demo rules")
    st.dataframe(
        [
            {
                "Field": label,
                "Invoice": value(k) or "—",
                "Purchase order": po.get(k, "—"),
            }
            for k, label in [
                ("po_number", "PO reference"),
                ("vendor_id", "Vendor ID"),
                ("vendor_name", "Vendor name"),
                ("currency", "Currency"),
                ("gross_total", "Tax-inclusive gross total"),
            ]
        ],
        hide_index=True,
    )
    st.caption("PO lookup · " + (case["lookup"] or {}).get("outcome", "pending"))
    for src in fields.get("gross_total", {}).get("sources", []):
        st.text(f"Page {src['page']} · {src['method']} · {src['snippet']}")
    if rules.get("related_case"):
        st.text("Earlier case: " + rules["related_case"])

        def open_related():
            st.session_state.selected = rules["related_case"]

        st.button("Open related case", on_click=open_related)
    if case["decision"]:
        d = case["decision"]
        st.subheader(case["status"])
        st.text(f"{d['reviewer']} · {d['at']}")
        st.write(d["reason"])
    if case["status"] == "Needs review":
        with st.form("review-" + cid):
            st.subheader("Exception review")
            st.caption(
                "Local simulation · Reviewer identity is self-reported. Decisions record a disposition only."
            )
            actor = st.text_input("Reviewer identity", max_chars=80)
            choice = st.radio(
                "Disposition", ["Approve exception", "Reject invoice"], horizontal=True
            )
            reason = st.text_area("Written reason", max_chars=500)
            if st.form_submit_button("Record decision", type="primary"):
                if len(actor.strip()) < 2 or len(reason.strip()) < 3:
                    st.error("Enter a reviewer identity and a written reason.")
                else:
                    request(
                        "POST",
                        f"/cases/{cid}/review",
                        json={
                            "reviewer": actor,
                            "reason": reason,
                            "action": "approve"
                            if choice == "Approve exception"
                            else "reject",
                        },
                    )
                    st.rerun()
with evidence:
    st.dataframe(
        [
            {
                "Field": k,
                "Status": v["status"],
                "Normalized": v["normalized"],
                "Raw": s.get("raw"),
                "Page": s.get("page"),
                "Method": s.get("method"),
                "Source": s.get("snippet"),
            }
            for k, v in fields.items()
            for s in v["sources"] or [{}]
        ],
        hide_index=True,
    )
    if st.checkbox("Inspect original PDF", key="preview-" + cid):
        data = request("GET", f"/cases/{cid}/pdf").content
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            pg = st.selectbox("Page", list(range(1, len(pdf) + 1)), key="page-" + cid)
            st.image(pdf[pg - 1].get_pixmap().tobytes("png"), width="content")
        st.download_button(
            "Download original PDF",
            data,
            file_name=f"{cid}.pdf",
            mime="application/pdf",
        )
with audit:
    for e in request("GET", f"/cases/{cid}/audit").json():
        with st.expander(
            f"{e['at']} · {e['key']}", expanded=e["key"] in ("reconciled", "finalized")
        ):
            st.json(e["detail"])

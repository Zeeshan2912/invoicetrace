# Three-minute reviewer demo

**0:00–0:35 · Intake.** Open the case queue. Upload `samples/INV-1048.pdf` and select **Reconcile invoice**. Read the case ID and **Needs review** status. A queue entry is created before extraction, so a restart can recover the case.

**0:35–1:15 · Evidence.** On **Reconciliation**, point to Northstar Office Supplies, VEND-017 and PO-2026-0042. Both records use INR. The invoice gross is 52,000.00 and the PO gross is 50,000.00. The displayed +2,000.00 is invoice minus PO. Open **Source evidence**. The normalized gross total has a native page-1 citation, “Grand total: INR 52,000.00”. Select **Inspect original PDF** to check the printed line alongside subtotal and tax. The PO amount came from the MCP tool.

**1:15–1:55 · Durability.** While the exception is pending, run `docker compose restart api`. Wait for `docker compose ps` to show a healthy API. Refresh the queue and open the same case. Look at **Audit history** to see intake, extraction, the tool result and reconciliation in order.

**1:55–2:35 · Review.** Enter a fictional reviewer identity such as “Asha Demo”. Choose **Approve exception** and enter “Synthetic INR 2,000.00 variance reviewed and accepted for this demonstration.” Select **Record decision**. **Approved exception** appears. The mismatch and original amounts remain visible. The final audit event shows who acted, when and why. To demonstrate rejection instead, select **Reject invoice** before submitting. A finalized decision is immutable.

**2:35–3:00 · Idempotency.** Upload the same PDF again. The desk reports an identical file and reopens the original case ID and disposition. For an automatic-match example upload `INV-1049.pdf`. For actual OCR upload `INV-1050.pdf` and inspect the page method. Neither matching nor approving this demonstration sends money.

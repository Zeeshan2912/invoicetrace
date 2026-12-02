# Verification record

## Executed checks

The locked Linux image built successfully and `pip check` found no broken requirements. Docker Desktop started PostgreSQL, FastAPI and Streamlit. The final Compose run passed **8 fast unit tests** and **8 PostgreSQL-backed integration tests**. The same 16 tests passed on Windows with Python 3.12, SQLite and Tesseract. The existing parent project's 18 regression tests also passed.

The integration suite exercised a real MCP stdio server, including found and absent POs, and forced an actual client deadline to verify bounded retries. Another test supplied a malformed tool payload to the response decoder. OCR ran against a PDF with no native text. Submission tests covered concurrent identical uploads, related business duplicates, competing reviews, replay of the winning request and an injected crash after the final business commit. Dependency deprecation warnings from SWIG and Starlette/AnyIO appeared during the runs.

**Restart acceptance.** A separate Compose project received the sample through Streamlit AppTest's file uploader over a live API connection. The case showed page 1, `Grand total: INR 52,000.00`, an INR 50,000.00 PO, and a +2,000.00 variance. The driver restarted the real API container, reopened the pending case in a fresh desk session, approved it with a written reason, then uploaded the identical bytes again. The case ID remained the same and audit contained one final event. This covers widget behavior and backend persistence. Browser pixel rendering was outside this test.

## Extraction evaluation

[Machine-readable results](../results/extraction.json) · [Ground truth](../samples/labels.json)

Eight synthetic PDFs span four printed layouts. Six development invoices use three layouts, including one raster-only invoice, one missing total and one conflicting pair of totals. The fourth layout is a held-out fixture set with one native and one raster invoice. The held-out labels were excluded from deterministic rule tuning. Fixtures and labels were authored together, so this is a template-coverage check on a small dataset.

The deterministic extractor correctly classified **30 of 32 field outcomes (93.75%)**. It returned 28 correct populated values, correctly identified one missing total and one ambiguous total, and missed two present values. Both misses were abstentions. No incorrect populated value was returned.

- **Invoice number, PO reference and currency** each scored 8/8.
- **Gross total** scored 6/8, including the correct missing and ambiguous statuses.
- **Native text** scored 23/24 field outcomes on six invoices. **Actual OCR** scored 7/8 on two raster-only PDFs.
- **Development layouts** scored 24/24. **Held-out layout** scored 6/8. On both held-out invoices, the extractor read the page but did not recognize “Amount due” as the gross-total label. The extractor left the amount missing. The workflow's missing-field rule routes that condition to review.

A field is correct when its normalized value or its expected absence/ambiguity status matches the independent manifest. These scores measure extraction separately from the tests of reconciliation, concurrency and graph recovery. They do not measure throughput, tax compliance or generalization to real vendors. The optional Ollama provider was implemented but no live model was run or scored.

## Reproduce on Windows

From the InvoiceTrace directory, run the tests and evaluation commands in the [README](../README.md). To rerun the full widget and container-restart acceptance test alongside a running main demo, use a new QA project and separate ports. Its database must start empty. The host-side driver requires Python 3.12 and the project requirements.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:TRACE_QA_PROJECT = 'invoicetrace-qa-' + (Get-Date -Format 'yyyyMMddHHmmss')
$env:TRACE_API_PORT = '8021'
$env:TRACE_UI_PORT = '8521'
$env:TRACE_API = 'http://127.0.0.1:8021'
docker compose -p $env:TRACE_QA_PROJECT up -d --build --wait
.\.venv\Scripts\python -m scripts.acceptance
docker compose -p $env:TRACE_QA_PROJECT down
Remove-Item Env:TRACE_API, Env:TRACE_API_PORT, Env:TRACE_UI_PORT, Env:TRACE_QA_PROJECT
```

This stops the QA containers and keeps their volumes. The main demo uses its own project and database. To regenerate the PDF fixtures and labels in your checkout, run `.\.venv\Scripts\python -m scripts.fixtures`. To write fresh evaluation JSON in the checkout, run `.\.venv\Scripts\python -m scripts.evaluate --out results/extraction.json` with local Tesseract enabled. The equivalent container command prints the results to stdout.

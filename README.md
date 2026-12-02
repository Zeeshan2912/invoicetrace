# InvoiceTrace — Invoice Reconciliation Agent for Accounts Payable

Sahyadri Works, a fictional Indian company, checks one supplier invoice against one purchase order. The reviewer can trace a discrepancy from a PDF line to the retrieved PO, inspect the signed variance, and record a disposition. All fixtures are synthetic.

## Quick start · Windows 11 and Docker Desktop

Start Docker Desktop in Linux-container mode. In PowerShell, from the parent project directory:

```powershell
Set-Location .\invoicetrace
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build --wait
```

Open the [reviewer desk](http://127.0.0.1:8511) or [FastAPI documentation](http://127.0.0.1:8011/docs). Upload [INV-1048.pdf](samples/INV-1048.pdf) under **Invoice intake**, then click **Reconcile invoice**. The seeded order is created automatically. **Needs review** appears with invoice **INR 52,000.00**, PO **INR 50,000.00**, signed difference **+2,000.00**, and **AMOUNT_MISMATCH**. The invoice amount links back to the native text on page 1. The review identity is self-reported in this loopback-only demo.

[Three-minute demo](docs/demo.md) · [Architecture and recovery](docs/design.md) · [API examples](docs/api.md) · [Test and evaluation results](docs/verification.md)

## What the statuses mean

**Matched** means the invoice passed the configured deterministic rules. **Approved exception** and **Rejected** are human dispositions that retain the original discrepancy. **Retryable failure** records an operational problem, such as an unavailable PO tool, and offers a retry on the same case. Neither a match nor a review decision initiates payment.

The demo compares tax-inclusive gross totals, vendor ID and name, PO reference and currency. Every required invoice field must be present and unambiguous before monetary comparison. Difference equals invoice gross minus PO gross. The default absolute tolerance is INR 0.00. `TRACE_TOLERANCE` is captured at intake. An exact file duplicate returns its original case. A different file with the same resolved vendor and invoice number opens a separate, linked exception.

## Operate and verify

Run these from `invoicetrace` once the stack is healthy:

```powershell
docker compose ps
docker compose exec -T api python -m traceap.db
docker compose exec -T api python -m pytest -q tests/unit
docker compose exec -T api python -m scripts.test_postgres
docker compose exec -T api python -m scripts.evaluate
docker compose logs --tail 80 api
```

The database command initializes missing tables and inserts the sample PO if absent. Integration tests create an isolated schema and temporary checkpoint directory. For a restart test that drives the Streamlit widget tree over real HTTP, see [verification](docs/verification.md).

```powershell
docker compose down
```

Ordinary shutdown retains both volumes. **Intentional reset** removes the current Compose project's cases, PDFs, audit records and checkpoints:

```powershell
docker compose down -v
docker compose up -d --wait
```

## Python development profile

Use Python 3.12. The Docker image pins the complete Linux Python dependency resolution in `requirements-linux.lock`. Direct application dependencies for Windows are in `requirements.txt`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m scripts.fixtures
.\.venv\Scripts\python -m uvicorn traceap.api:app --port 8011
# In another shell, from the same directory
.\.venv\Scripts\python -m streamlit run desk.py --server.port 8511
```

Stop Compose first if using its ports. Without `TRACE_DB`, the API creates a local SQLite business database in `.data`. The Compose profile uses PostgreSQL. Local OCR requires Tesseract 5 and English language data. Set `TESSERACT_CMD` and `TESSDATA_PREFIX` if they are outside the engine's standard paths. Docker includes both. Generate and test entirely inside the installed container environment if preferred. The samples are already included.

## Boundaries

The first version handles one invoice against one PO. Goods receipts, partial invoicing, cumulative PO balances, tax compliance and payment execution are outside scope. The service has no enterprise authentication. Use synthetic documents on a trusted workstation. This repository includes an optional local Ollama adapter. The measured extraction results use the deterministic path. See the [design note](docs/design.md) before enabling the optional adapter.

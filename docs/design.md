# Engineering design

## Architecture

```mermaid
flowchart LR
  Reviewer --> Desk[Streamlit desk]
  Desk --> API[FastAPI]
  API --> G[LangGraph]
  G --> E[Native page text or Tesseract]
  E --> F[Evidence-bearing fields]
  G --> C[MCP SDK client]
  C <-->|stdio JSON-RPC| S[Read-only PO tool]
  S --> P[(PostgreSQL)]
  G --> P
  G <--> K[(Persistent SQLite checkpoints)]
```

## Workflow

```mermaid
flowchart TD
  I[Unique hash and original PDF] --> E[Extract pages and cite fields]
  E --> L[Read purchase order over MCP]
  L -->|Found, missing PO or absent reference| V[Validate identity, currency, totals and duplicates]
  L -->|Timeout twice or invalid reply| X[Retryable failure]
  E -->|OCR or extractor unavailable| X
  X -->|Explicit retry on same case| E
  V -->|No reasons| M[Matched]
  V -->|Reasons recorded| H[Needs review / interrupt]
  H -->|Validated reviewer command| D[Finalize approved exception or rejection]
```

**MCP.** The workflow initializes an SDK client session and calls `get_purchase_order` on a separate FastMCP stdio process. The tool performs one parameterized SELECT in a read-only transaction. Stdio provides a real serialization and service boundary without another listening port. A subprocess per lookup trades startup cost for simple lifecycle management. Lookup success carries a typed PO snapshot. A negative result creates a business exception. An unavailable dependency or timeout receives at most two attempts per run. A malformed or inconsistent payload fails immediately. Both operational categories are recorded separately and support an explicit retry. On a retry, successfully persisted extraction is reused.

**Extraction and authority.** Each page first attempts native text. Fewer than ten alphanumeric characters trigger 2× rasterization and English Tesseract OCR. Every field has a status and zero or more citations with raw value, snippet, page and method. Normalization accepts Indian and Western grouping, strips currency prefixes and uses Decimal. Conflicting supported values are ambiguous. A partial invoice remains partial. Subtotal and tax are separate labels from the tax-inclusive gross total. The optional adapter accepts structured citations from a local Ollama endpoint, validates schema and page bounds, verifies the exact snippet and raw text, then uses the same normalization path. A matching snippet establishes provenance, not semantic correctness.

To try Ollama, install a local model supporting structured JSON responses, set `TRACE_EXTRACTOR=ollama`, `OLLAMA_MODEL` and `OLLAMA_URL` in .env, then run `docker compose up -d --force-recreate api`. Model selection is captured on new cases. The model has no tool interface or review authority. Run `docker compose exec -T api python -m scripts.evaluate --provider ollama` to measure the configured model. No model download is needed for the main demo.

**Financial checks.** The database stores PO amount, invoice amount, tolerance and difference as NUMERIC(16,2). Invoice evidence and retrieved PO are saved independently. Vendor ID and normalized vendor name must both agree with the retrieved order. Missing, ambiguous or incompatible inputs withhold arithmetic. A different currency produces a currency reason without a difference. An unresolved PO produces PO_NOT_FOUND. A signed difference outside tolerance triggers AMOUNT_MISMATCH. Multiple reasons can coexist.

**Durability.** PostgreSQL owns the original bytes, hash, extracted fields, page text, retrieved PO, numeric values, rule results, business-key index, immutable final decision and chronological audit. The SQLite saver owns the case/thread ID, graph cursor, retry cycle, pending interrupt and resume input. It lives on a separate named volume. Decisions use a compare-and-serialize sequence under a per-case filesystem lock. The decision table's case primary key and audit table's unique (case, event key) constraint protect replay. Business updates and their audit entries commit together. A repeated identical review is idempotent. A conflicting final review returns HTTP 409.

**Crash windows.** The case exists before its first graph invocation. On startup the API opens unfinished cases. If work is pending before a checkpoint commits, it re-enters the node. Persisted extraction and successful PO snapshots are reused. A human interrupt is left waiting. If finalization committed before the graph cursor advanced, its insert-on-conflict uses the recorded decision, and the final event key prevents duplicate publication. A terminal SQL case is immediately readable even if the checkpoint still needs housekeeping on its next command. One test injects a failure precisely after the final SQL commit. A failed external read can repeat after a crash. Consistent backups must include both volumes.

**Two forms of duplicate.** A unique file digest and database upsert settle concurrent exact uploads. A different file with the same resolved vendor ID and normalized invoice number participates in a separate unique business-key claim during validation. The first reconciled case owns that key. Later cases retain their own PDF, link to the first, and receive POSSIBLE_DUPLICATE. A linked exception never changes the earlier case's history.

**Operating envelope.** Loopback bindings, synthetic data and self-reported identities suit a local engineering demonstration. Original documents and checkpoints contain unencrypted evidence. The API caps uploads at 5 MiB, eight pages and 1,600 PDF points per page dimension, and rejects damaged or encrypted PDFs. Logs contain case ID, stage, duration and failure category. Synchronous execution, a local file lock and one API host are deliberate limits. For multi-host work, move the saver and coordination to a shared transactional service. Identity, tenant isolation, sandboxed parsers, retention and tamper-resistant auditing would require additional engineering. The raster fallback heuristic can miss scans with a substantial native footer.

# FastAPI examples

Use PowerShell 7 with the Compose stack running. The accounts-payable demo accepts a simulated reviewer identity. No credentials are required. Interactive schemas are at [Swagger UI](http://127.0.0.1:8011/docs).

```powershell
$api = 'http://127.0.0.1:8011'
$upload = Invoke-RestMethod -Method Post -Uri "$api/cases" -Form @{file=Get-Item .\samples\INV-1048.pdf}
$id = $upload.case.id
$upload.existing
Invoke-RestMethod "$api/cases"
Invoke-RestMethod "$api/cases/$id" | ConvertTo-Json -Depth 8
Invoke-RestMethod "$api/cases/$id/audit" | ConvertTo-Json -Depth 6
$decision = @{reviewer='Asha Demo'; action='reject'; reason='Invoice exceeds PO by INR 2,000.00.'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$api/cases/$id/review" -ContentType application/json -Body $decision
Invoke-WebRequest "$api/cases/$id/pdf" -OutFile "$env:TEMP\invoicetrace-original.pdf"
```

For a case whose status is **Retryable failure**, restore the dependency and run:

```powershell
Invoke-RestMethod -Method Post -Uri "$api/cases/$id/retry"
```

`GET /health` probes the business database. Upload returns the full case and an `existing` indicator. Original bytes are served as application/pdf. `GET /cases/{id}` includes separately persisted evidence, lookup, rule snapshot and decision. Amounts in case responses are decimal strings. The audit array is ordered by insertion sequence. Conflicts use 409, unknown cases 404, size violations 413 and malformed documents or review payloads 422. A lookup failure that was successfully persisted appears as a business-case response with Retryable failure status.

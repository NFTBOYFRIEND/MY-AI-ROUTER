# Intelligent Routing Engine — first release

This branch adds an authenticated OpenAI-compatible endpoint:

- `POST /v1/chat/completions`
- Authentication: `Authorization: Bearer <ROUTER_MASTER_KEY>`
- `model` must match an enabled registered model's exact model ID or display name.
- Request body must contain a non-empty `messages` array.
- Streaming is not implemented in this release and returns HTTP 501.

## Selection sequence

1. Find enabled provider/model/key combinations matching the requested model.
2. Exclude keys outside their activation dates or configured RPM, TPM, daily/monthly request/token, input/output, concurrency, streaming, vision, tool-calling, and JSON-mode constraints.
3. Select the lowest numeric priority. Within that priority tier, distribute traffic according to each key's configured weight.
4. Call the provider through LiteLLM.
5. Retry the selected key up to four total attempts, then fail over to another eligible key.
6. Record provider attempts in `request_logs`; redact the API secret from recorded error text.

Token admission is approximate: serialized message characters divided by four. Actual token usage is recorded when LiteLLM returns it.

## Local PowerShell test

Start FastAPI, then run this in PowerShell. Replace the model ID with one registered in the dashboard. Do not paste a real key into source code or commit it.

```powershell
$routerKeyLine = Get-Content .env | Where-Object { $_ -match "^ROUTER_MASTER_KEY=" } | Select-Object -First 1`n$routerKey = ($routerKeyLine -replace "^ROUTER_MASTER_KEY=", "").Trim().Trim("\`"").Trim("\u0027")`n$headers = @{ Authorization = "Bearer $routerKey"; "Content-Type" = "application/json" }
$body = @{ model = "YOUR_REGISTERED_MODEL_ID"; messages = @(@{ role = "user"; content = "Reply with: intelligent routing works" }); max_tokens = 64 } | ConvertTo-Json -Depth 10
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/v1/chat/completions" -Headers $headers -Body $body
```

## Known limitations

- Concurrency counters are process-local. Use one Uvicorn worker; multiple workers would maintain independent counters.
- Streaming is not implemented.
- Token admission is approximate; provider-side quotas remain authoritative.
- Custom recurring reset schedules are not yet applied to usage-window calculations; current daily/monthly counters use calendar windows.
- Failover can repeat a request after a provider error. Do not rely on automatic retries for non-idempotent tool side effects until retry policy is refined.
- The routing endpoint uses `ROUTER_MASTER_KEY`; management endpoints continue to use `ROUTER_ADMIN_KEY`.

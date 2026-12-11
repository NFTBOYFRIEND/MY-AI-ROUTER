MY AI ROUTER 0.4.0 - API KEY & QUOTA MANAGEMENT UPGRADE

WHAT THIS UPDATE ADDS
- Per-API-key RPM, TPM, TPM safety buffer.
- Daily/monthly request and token quotas.
- Max input/output tokens and concurrent-request setting.
- Starts/ends dates, recurring reset setting and reset interval.
- Timeout, retries, retry delay, JSON mode, reasoning effort and token parameter name.
- Priority, weight, streaming, vision and tool-calling capability flags.
- Per-key usage totals based on requests logged by this management app's model-test endpoint.
- Export of configuration as an .env template. Secret values are deliberately omitted.
- Startup SQLite migration adds missing columns without deleting existing providers, keys or models.

BACKUP FIRST
1. Stop the FastAPI management server (Ctrl+C).
2. Make a copy of C:\MyAIRouter\config\router.db.
3. Also copy your current app and frontend folders as a backup.

INSTALL
1. Extract this ZIP into C:\MyAIRouter and allow files to merge/replace:
   app\models.py
   app\schemas.py
   app\main.py
   frontend\index.html
2. Do NOT replace .env, config\router.db, app\security.py or app\database\connection.py.
3. Start the management API:
   cd C:\MyAIRouter
   .\venv\Scripts\Activate.ps1
   uvicorn app.main:app --host 127.0.0.1 --port 8000
4. Open http://127.0.0.1:8000 and connect using ROUTER_ADMIN_KEY.

IMPORTANT BEHAVIOUR / LIMITATIONS
- Existing encrypted secrets are preserved. The migration does not decrypt or re-encrypt them.
- Existing keys receive safe defaults: zero limits, no expiry, no recurring reset.
- Zero means no locally configured cap, NOT provider-side unlimited quota.
- Usage counters are derived from request_logs. The updated model-test endpoint records key_id.
  Older logs have no key_id and cannot be attributed to a specific key.
- Current usage totals include requests made through this management app's model test endpoint.
  The LiteLLM proxy is not yet wired to this key-level quota engine. Do not assume production
  proxy traffic is being quota-enforced or attributed to keys yet.
- max_concurrent is stored as a policy setting but is not yet enforced with a concurrency semaphore.
- recurring/reset_interval is stored and displayed as policy metadata. Automated quota reset
  scheduling is not implemented yet; usage windows naturally roll over by calendar day/month.
- timeout and JSON settings are applied by the model test endpoint. Retry fields and capability
  flags are stored for the future routing engine.
- Environment export never returns decrypted API keys. The generated file contains REPLACE_LOCALLY.
  Keep your original secret-bearing .env private and out of Git.
- Do not upload .env files containing active API keys or Supabase service-role credentials.

MY AI ROUTER — MANAGEMENT BACKEND STARTER
=========================================

This adds a local FastAPI management API and SQLite database.
It does NOT modify your working LiteLLM configuration.

1. Extract this ZIP into C:\MyAIRouter and merge the app folder.

2. In PowerShell:
   cd C:\MyAIRouter
   .\venv\Scripts\Activate.ps1

3. Generate two separate secrets:
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   python -c "import secrets; print('adm-' + secrets.token_urlsafe(32))"

4. Open C:\MyAIRouter\.env and add these two lines:
   ROUTER_ENCRYPTION_KEY=PASTE_FERNET_KEY_HERE
   ROUTER_ADMIN_KEY=PASTE_ADMIN_KEY_HERE

   Keep your existing ROUTER_MASTER_KEY and GROQ_API_KEY lines.
   Do not share .env or commit it to GitHub.

5. Start the management API:
   uvicorn app.main:app --host 127.0.0.1 --port 8000

6. In a second PowerShell window, check:
   Invoke-RestMethod http://127.0.0.1:8000/health

7. Test protected provider listing:
   $admin = (Get-Content .env | Where-Object { $_ -match '^ROUTER_ADMIN_KEY=' }) -replace '^ROUTER_ADMIN_KEY=', ''
   $headers = @{ "X-Admin-Key" = $admin }
   Invoke-RestMethod http://127.0.0.1:8000/api/providers -Headers $headers

API docs: http://127.0.0.1:8000/docs

Security:
- Management API binds to 127.0.0.1 only.
- Provider secrets are encrypted in config\router.db using Fernet.
- Key-list endpoints return labels/status only, never secret values.
- This initial backend stores provider configuration. It does not yet dynamically
  synchronize providers into LiteLLM or implement routing/telemetry.
- Do not expose port 8000 to your LAN or internet yet. Remote access and dashboard
  authentication will be added after local API verification.

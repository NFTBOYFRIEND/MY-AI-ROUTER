My AI Router - sync limits from your local .env

1. Extract this ZIP into C:\MyAIRouter (merge the scripts folder).
2. Put a COPY of your source configuration file at:
   C:\MyAIRouter\imports\provider-source.env
   Keep it private; do not commit it to Git. Do not upload it to chat.
3. Ensure C:\MyAIRouter\.env contains ROUTER_ADMIN_KEY=... (do not share its value).
4. Install the small script dependency if needed:
   cd C:\MyAIRouter
   .\venv\Scripts\Activate.ps1
   pip install requests python-dotenv
5. Run:
   python scripts\sync_env_limits.py "C:\MyAIRouter\imports\provider-source.env"

The script connects to http://127.0.0.1:8000, reads provider/key IDs from the local
management API, then PATCHes configuration fields only. It never reads, sends, changes,
or exports API key secrets. It does not create or delete providers/keys.

Important mapping:
- Groq keys map in DB ID order to AI_GROQ1..4.
- NVIDIA -> AI_NVIDIA1.
- Apinex -> AI_APINEX1, AI_APINEX2.
- Fortytwo -> AI_FORTYTWO2, AI_FORTYTWO3 (the unresolved FORTYTWO1 placeholder is excluded).
- RunComputer -> AI_RUNCOMPUTER2, AI_RUNCOMPUTER3 (unresolved RUNCOMPUTER1 placeholder excluded).
- ZRO -> AI_ZRO1 (will be skipped if there is no saved key).
- Coarena -> AI_COARENA1.
- Z.AI -> AI_ZAI1.

Existing database key IDs are matched by ascending ID within each provider. Check the
printed mapping carefully. If you have manually added keys in a different order, do not
run until you adjust PREFIXES in the script.

The supplied .env does not specify all newer fields (monthly quotas, daily quotas,
recurring settings, max concurrency for most providers, etc.). Those are intentionally
left unchanged rather than guessed. A value of 0 in the source is applied as 0.

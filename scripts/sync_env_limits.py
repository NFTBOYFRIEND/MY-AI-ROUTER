import os, sys
from pathlib import Path
import requests
from dotenv import dotenv_values

BASE = os.getenv("ROUTER_URL", "http://127.0.0.1:8000").rstrip("/")
ADMIN = os.getenv("ROUTER_ADMIN_KEY", "").strip()

# Provider key order is matched to these environment prefixes, oldest DB key first.
PREFIXES = {
    "groq": ["AI_GROQ1", "AI_GROQ2", "AI_GROQ3", "AI_GROQ4"],
    "nvidia": ["AI_NVIDIA1"],
    "apinex": ["AI_APINEX1", "AI_APINEX2"],
    "fortytwo": ["AI_FORTYTWO2", "AI_FORTYTWO3"],
    "runcomputer": ["AI_RUNCOMPUTER2", "AI_RUNCOMPUTER3"],
    "zro": ["AI_ZRO1"],
    "coarena": ["AI_COARENA1"],
    "z.ai": ["AI_ZAI1"],
}

FIELD_MAP = {
    "rpm_limit": "RPM_LIMIT",
    "tpm_limit": "TPM_LIMIT",
    "tpm_safety_buffer": "TPM_SAFETY_BUFFER",
    "daily_request_limit": "DAILY_REQUEST_LIMIT",
    "daily_token_limit": "DAILY_TOKEN_LIMIT",
    "monthly_request_limit": "MONTHLY_REQUEST_LIMIT",
    "monthly_token_limit": "MONTHLY_TOKEN_LIMIT",
    "max_input_tokens": "MAX_INPUT_TOKENS",
    "max_output_tokens": "MAX_OUTPUT_TOKENS",
    "max_concurrent": "MAX_CONCURRENT",
    "timeout_seconds": "TIMEOUT",
    "retry_count": "RETRIES",
    "retry_delay_seconds": "RETRY_DELAY_SECONDS",
    "json_mode": "JSON_MODE",
    "reasoning_effort": "REASONING_EFFORT",
    "max_tokens_field": "MAX_TOKENS_FIELD",
    "priority": "PRIORITY",
    "weight": "WEIGHT",
    "starts_on": "STARTS_ON",
    "ends_on": "ENDS_ON",
    "recurring": "RECURRING",
    "reset_interval": "RESET_INTERVAL",
    "reset_day": "RESET_DAY",
}

BOOL_FIELDS = {"json_mode", "recurring"}
INT_FIELDS = {
    "rpm_limit","tpm_limit","tpm_safety_buffer","daily_request_limit","daily_token_limit",
    "monthly_request_limit","monthly_token_limit","max_input_tokens","max_output_tokens",
    "max_concurrent","timeout_seconds","retry_count","retry_delay_seconds","priority","reset_day"
}
FLOAT_FIELDS={"weight"}

def parse_value(field, raw):
    if raw is None or str(raw).strip()=="":
        return None
    s=str(raw).strip()
    if field in BOOL_FIELDS:
        return s.lower() in ("1","true","yes","on")
    if field in INT_FIELDS:
        return int(s)
    if field in FLOAT_FIELDS:
        return float(s)
    return s

def main():
    if len(sys.argv)<2:
        print('Usage: python scripts\\sync_env_limits.py "C:\\MyAIRouter\\imports\\provider-source.env"')
        sys.exit(2)
    env_path=Path(sys.argv[1])
    if not env_path.is_file():
        print(f"Environment file not found: {env_path}")
        sys.exit(2)

    env=dotenv_values(env_path, interpolate=True)
    admin=ADMIN or str(env.get("ROUTER_ADMIN_KEY") or "").strip()
    if not admin:
        print("ROUTER_ADMIN_KEY not found. Set it in this terminal or in your local MyAIRouter .env.")
        sys.exit(2)

    s=requests.Session()
    s.headers.update({"X-Admin-Key":admin,"Content-Type":"application/json"})
    r=s.get(f"{BASE}/api/providers",timeout=15); r.raise_for_status()
    providers=r.json()
    updates=0; skipped=0

    for provider in providers:
        pname=provider["name"].lower()
        provider_key=next((k for k in PREFIXES if k in pname),None)
        if not provider_key:
            continue
        prefixes=PREFIXES[provider_key]
        kr=s.get(f'{BASE}/api/providers/{provider["id"]}/keys',timeout=15); kr.raise_for_status()
        keys=sorted(kr.json(),key=lambda x:x["id"])
        for idx,key in enumerate(keys):
            if idx>=len(prefixes):
                print(f'SKIP {provider["name"]}/{key["label"]}: no environment prefix mapping')
                skipped+=1; continue
            prefix=prefixes[idx]
            body={}
            for field,suffix in FIELD_MAP.items():
                raw=env.get(f"{prefix}_{suffix}")
                value=parse_value(field,raw)
                if value is not None:
                    body[field]=value
            # Capability fields are optional in the supplied env; preserve existing DB values.
            if not body:
                print(f'SKIP {provider["name"]}/{key["label"]}: no matching settings in env')
                skipped+=1; continue
            pr=s.patch(f'{BASE}/api/keys/{key["id"]}',json=body,timeout=15)
            if not pr.ok:
                print(f'FAILED {provider["name"]}/{key["label"]}: HTTP {pr.status_code} {pr.text[:250]}')
                skipped+=1; continue
            print(f'UPDATED {provider["name"]} / {key["label"]} using {prefix} ({len(body)} settings)')
            updates+=1

    print(f"\nFinished. Updated: {updates}; skipped/failed: {skipped}")
    print("No API key secrets were read, transmitted, or changed.")

if __name__=="__main__":
    main()

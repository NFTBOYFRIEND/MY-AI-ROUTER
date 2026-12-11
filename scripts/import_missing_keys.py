import os
import sys
from pathlib import Path

import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "imports" / "provider-source.env"
BASE = os.getenv("ROUTER_URL", "http://127.0.0.1:8000").rstrip("/")
ENV_FILE = ROOT / ".env"

# (provider name, key label, secret variable, settings prefix)
KEYS = [
    ("Groq", "Groq 2", "GROQ_API_KEY_2", "AI_GROQ2"),
    ("Groq", "Groq 3", "GROQ_API_KEY_3", "AI_GROQ3"),
    ("Groq", "Groq 4", "GROQ_API_KEY_4", "AI_GROQ4"),
    ("Apinex", "Apinex 2", "AI_APINEX2_API_KEY", "AI_APINEX2"),
    ("Coarena", "Coarena Primary", "AI_COARENA1_API_KEY", "AI_COARENA1"),
    ("Z.AI", "Z.AI Primary", "AI_ZAI1_API_KEY", "AI_ZAI1"),
    # These are included only if their referenced secret resolves to a real value.
    ("RunComputer", "RunComputer 1", "AI_RUNCOMPUTER1_API_KEY", "AI_RUNCOMPUTER1"),
    ("ZRO", "ZRO Primary", "AI_ZRO1_API_KEY", "AI_ZRO1"),
]

FIELDS = {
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
    "priority": "PRIORITY",
    "weight": "WEIGHT",
    "max_tokens_field": "MAX_TOKENS_FIELD",
    "reasoning_effort": "REASONING_EFFORT",
    "reset_interval": "RESET_INTERVAL",
    "reset_day": "RESET_DAY",
    "starts_on": "STARTS_ON",
    "ends_on": "ENDS_ON",
}

BOOL_FIELDS = {
    "enabled": "ENABLED",
    "recurring": "RECURRING",
    "json_mode": "JSON_MODE",
    "streaming": "STREAMING",
    "vision": "VISION",
    "tool_calling": "TOOL_CALLING",
}

def clean_secret(value):
    if value is None:
        return ""
    value = str(value).strip().strip('"').strip("'")
    if not value or value.startswith("${") or value.endswith("}"):
        return ""
    if value.lower() in {"none", "null", "your_api_key_here", "changeme"}:
        return ""
    return value

def to_bool(value, default):
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}

def build_payload(env, prefix, label, secret):
    payload = {"label": label, "secret": secret, "enabled": True}
    for field, suffix in FIELDS.items():
        value = env.get(f"{prefix}_{suffix}")
        if value is None or str(value).strip() == "":
            continue
        if field in {"starts_on", "ends_on", "reasoning_effort"}:
            payload[field] = str(value).strip()
        elif field in {"max_tokens_field", "reset_interval"}:
            payload[field] = str(value).strip()
        elif field == "weight":
            payload[field] = float(value)
        else:
            payload[field] = int(float(value))
    for field, suffix in BOOL_FIELDS.items():
        value = env.get(f"{prefix}_{suffix}")
        if value is not None:
            payload[field] = to_bool(value, payload.get(field, False))
    return payload

def main():
    if not SOURCE.exists():
        raise SystemExit(f"Source file not found: {SOURCE}")
    env = dotenv_values(SOURCE, interpolate=True)
    local_env = dotenv_values(ENV_FILE, interpolate=True) if ENV_FILE.exists() else {}
    admin = os.getenv("ROUTER_ADMIN_KEY") or local_env.get("ROUTER_ADMIN_KEY")
    if not admin:
        raise SystemExit("ROUTER_ADMIN_KEY not found. Set it in this PowerShell session or .env.")

    session = requests.Session()
    session.headers.update({"X-Admin-Key": str(admin), "Content-Type": "application/json"})

    r = session.get(f"{BASE}/api/providers", timeout=20)
    r.raise_for_status()
    providers = r.json()
    provider_map = {p["name"].strip().lower(): p for p in providers}

    added = skipped = failed = 0
    for provider_name, label, secret_name, prefix in KEYS:
        provider = provider_map.get(provider_name.lower())
        if not provider:
            print(f"SKIP {provider_name}/{label}: provider not registered")
            skipped += 1
            continue

        secret = clean_secret(env.get(secret_name))
        if not secret:
            print(f"SKIP {provider_name}/{label}: secret missing or unresolved ({secret_name})")
            skipped += 1
            continue

        key_url = f"{BASE}/api/providers/{provider['id']}/keys"
        kr = session.get(key_url, timeout=20)
        kr.raise_for_status()
        existing = kr.json()
        labels = {str(k.get("label", "")).strip().lower() for k in existing}
        if label.lower() in labels:
            print(f"SKIP {provider_name}/{label}: label already exists")
            skipped += 1
            continue

        payload = build_payload(env, prefix, label, secret)
        try:
            cr = session.post(key_url, json=payload, timeout=30)
            if cr.status_code >= 400:
                print(f"FAILED {provider_name}/{label}: HTTP {cr.status_code} - {cr.text[:250]}")
                failed += 1
                continue
            print(f"ADDED {provider_name}/{label} ({len(payload)-2} settings; secret hidden)")
            added += 1
        except requests.RequestException as exc:
            print(f"FAILED {provider_name}/{label}: {type(exc).__name__}")
            failed += 1

    print(f"\nFinished. Added: {added}; skipped: {skipped}; failed: {failed}")
    print("No API key values were printed.")

if __name__ == "__main__":
    main()

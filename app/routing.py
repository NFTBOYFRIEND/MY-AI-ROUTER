"""Local intelligent API-key selection and failover for chat completions.

The scheduler uses the existing SQLite models and request_logs table. Concurrency
counters are process-local; run a single management API worker until a shared
distributed limiter is introduced.
"""
from __future__ import annotations

import json
import os
import random
import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func

from app.models import Provider, ProviderKey, ProviderModel, RequestLog
from app.security import decrypt_secret

_active_lock = threading.Lock()
_active_requests: dict[int, int] = {}


def _usage(db, key_id: int):
    now = datetime.now(timezone.utc)
    minute = now - timedelta(minutes=1)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def totals(start):
        row = (
            db.query(
                func.count(RequestLog.id),
                func.coalesce(
                    func.sum(
                        func.coalesce(RequestLog.prompt_tokens, 0)
                        + func.coalesce(RequestLog.completion_tokens, 0)
                    ),
                    0,
                ),
            )
            .filter(RequestLog.key_id == key_id, RequestLog.created_at >= start)
            .one()
        )
        return int(row[0]), int(row[1])

    minute_requests, minute_tokens = totals(minute)
    day_requests, day_tokens = totals(day)
    month_requests, month_tokens = totals(month)
    return {
        "rpm": minute_requests,
        "tpm": minute_tokens,
        "day_requests": day_requests,
        "day_tokens": day_tokens,
        "month_requests": month_requests,
        "month_tokens": month_tokens,
    }


def _estimate_tokens(messages) -> int:
    # Conservative approximation used only for local quota admission.
    return max(1, len(json.dumps(messages, ensure_ascii=False, default=str)) // 4)


def _provider_model_name(provider: Provider, model_id: str) -> str:
    kind = (provider.provider_type or "").lower()
    if kind == "groq" or (provider.base_url and "api.groq.com" in provider.base_url):
        return f"groq/{model_id}"
    if kind == "anthropic":
        return f"anthropic/{model_id}"
    if kind in {"gemini", "google"}:
        return f"gemini/{model_id}"
    if kind in {"openai", "openai-compatible", "custom"}:
        return f"openai/{model_id}"
    return f"{kind}/{model_id}" if kind else f"openai/{model_id}"


def _eligible(key, provider, model, body, estimated_input, today, usage):
    if not provider.enabled or not model.enabled or not key.enabled:
        return False, "disabled"
    if key.starts_on and today < key.starts_on:
        return False, "not_started"
    if key.ends_on and today > key.ends_on:
        return False, "expired"
    if key.rpm_limit and usage["rpm"] >= key.rpm_limit:
        return False, "rpm_limit"
    if key.tpm_limit and usage["tpm"] + estimated_input > max(0, key.tpm_limit - key.tpm_safety_buffer):
        return False, "tpm_limit"
    if key.daily_request_limit and usage["day_requests"] >= key.daily_request_limit:
        return False, "daily_request_limit"
    if key.daily_token_limit and usage["day_tokens"] + estimated_input > key.daily_token_limit:
        return False, "daily_token_limit"
    if key.monthly_request_limit and usage["month_requests"] >= key.monthly_request_limit:
        return False, "monthly_request_limit"
    if key.monthly_token_limit and usage["month_tokens"] + estimated_input > key.monthly_token_limit:
        return False, "monthly_token_limit"
    if key.max_input_tokens and estimated_input > key.max_input_tokens:
        return False, "max_input_tokens"
    if body.get("stream") and not key.streaming:
        return False, "streaming_not_enabled"
    if body.get("tools") and not key.tool_calling:
        return False, "tool_calling_not_enabled"
    if body.get("response_format") and not key.json_mode:
        return False, "json_mode_not_enabled"
    message_text = json.dumps(body.get("messages", []), ensure_ascii=False, default=str).lower()
    if '"image_url"' in message_text or '"type": "image"' in message_text:
        if not key.vision:
            return False, "vision_not_enabled"
    requested_output = body.get("max_tokens", body.get("max_completion_tokens", 0)) or 0
    if key.max_output_tokens and requested_output and requested_output > key.max_output_tokens:
        return False, "max_output_tokens"
    if model.max_tokens and requested_output and requested_output > model.max_tokens:
        return False, "model_max_tokens"
    with _active_lock:
        active = _active_requests.get(key.id, 0)
    if key.max_concurrent and active >= key.max_concurrent:
        return False, "max_concurrent"
    return True, "eligible"


def _acquire(key_id: int, maximum: int) -> bool:
    with _active_lock:
        active = _active_requests.get(key_id, 0)
        if maximum and active >= maximum:
            return False
        _active_requests[key_id] = active + 1
        return True


def _release(key_id: int):
    with _active_lock:
        active = _active_requests.get(key_id, 0) - 1
        if active > 0:
            _active_requests[key_id] = active
        else:
            _active_requests.pop(key_id, None)


def _choose(candidates):
    # Lower priority number wins. Within that priority tier, use weighted
    # random selection so configured weights influence traffic distribution.
    candidates.sort(key=lambda item: (item["key"].priority, item["key"].id))
    best_priority = candidates[0]["key"].priority
    tier = [item for item in candidates if item["key"].priority == best_priority]
    weights = [max(0.001, float(item["key"].weight or 1.0)) for item in tier]
    return random.choices(tier, weights=weights, k=1)[0]


def route_chat_completion(body: dict, db):
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")
    model_selector = body.get("model")
    messages = body.get("messages")
    if not isinstance(model_selector, str) or not model_selector.strip():
        raise HTTPException(status_code=400, detail="A model name is required")
    if not isinstance(messages, list) or not messages:
        raise HTTPException(status_code=400, detail="A non-empty messages array is required")
    if body.get("stream"):
        raise HTTPException(status_code=501, detail="Streaming is not supported by this first routing-engine release")

    query = (
        db.query(ProviderModel, Provider, ProviderKey)
        .join(Provider, Provider.id == ProviderModel.provider_id)
        .join(ProviderKey, ProviderKey.provider_id == Provider.id)
        .filter(
            ProviderModel.enabled.is_(True),
            Provider.enabled.is_(True),
            ProviderKey.enabled.is_(True),
            (ProviderModel.model_id == model_selector) | (ProviderModel.name == model_selector),
        )
        .all()
    )
    if not query:
        raise HTTPException(status_code=404, detail=f"No enabled provider model found for '{model_selector}'")

    estimated_input = _estimate_tokens(messages)
    today = date.today()
    candidates = []
    rejected = {}
    for model, provider, key in query:
        usage = _usage(db, key.id)
        ok, reason = _eligible(key, provider, model, body, estimated_input, today, usage)
        if ok:
            candidates.append({"model": model, "provider": provider, "key": key, "usage": usage})
        else:
            rejected[reason] = rejected.get(reason, 0) + 1

    if not candidates:
        detail = "No API key is currently eligible for this model."
        if rejected:
            detail += " Rejections: " + ", ".join(f"{k}={v}" for k, v in sorted(rejected.items()))
        raise HTTPException(status_code=429, detail=detail)

    attempted = set()
    busy_keys = 0
    provider_attempts = 0
    last_error = None
    while candidates:
        available = [item for item in candidates if item["key"].id not in attempted]
        if not available:
            break
        chosen = _choose(available)
        key, provider, model = chosen["key"], chosen["provider"], chosen["model"]
        attempted.add(key.id)
        if not _acquire(key.id, key.max_concurrent):
            busy_keys += 1
            last_error = "Key reached its concurrent request limit"
            continue

        try:
            secret = decrypt_secret(key.encrypted_secret)
            import litellm

            kwargs = {
                name: value for name, value in body.items()
                if name not in {"model", "stream", "max_tokens", "max_completion_tokens"}
            }
            kwargs["model"] = _provider_model_name(provider, model.model_id)
            kwargs["messages"] = messages
            caps = [int(value) for value in (key.max_output_tokens, model.max_tokens) if value]
            output_limit = min(caps) if caps else None
            requested = body.get("max_tokens", body.get("max_completion_tokens"))
            if requested:
                output_limit = min(int(requested), output_limit) if output_limit else int(requested)
            if output_limit:
                kwargs[key.max_tokens_field or "max_tokens"] = output_limit
            if key.json_mode and body.get("response_format"):
                kwargs["response_format"] = body["response_format"]
            if key.reasoning_effort:
                kwargs["reasoning_effort"] = key.reasoning_effort
            if provider.base_url:
                kwargs["api_base"] = provider.base_url
            kwargs["api_key"] = secret
            kwargs["timeout"] = key.timeout_seconds

            attempts = max(1, min(int(key.retry_count or 0) + 1, 4))
            for attempt in range(attempts):
                started = time.perf_counter()
                provider_attempts += 1
                try:
                    result = litellm.completion(**kwargs)
                    latency = int((time.perf_counter() - started) * 1000)
                    usage_obj = getattr(result, "usage", None)
                    prompt_tokens = getattr(usage_obj, "prompt_tokens", None) if usage_obj else None
                    completion_tokens = getattr(usage_obj, "completion_tokens", None) if usage_obj else None
                    db.add(RequestLog(
                        provider_name=provider.name, model_name=model.model_id, key_id=key.id,
                        status="success", latency_ms=latency,
                        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                    ))
                    db.commit()
                    if hasattr(result, "model_dump"):
                        response = result.model_dump()
                    elif isinstance(result, dict):
                        response = result
                    else:
                        response = dict(result)
                    response["model"] = model.model_id
                    return response
                except Exception as exc:
                    latency = int((time.perf_counter() - started) * 1000)
                    message = str(exc).replace(secret, "[REDACTED]")[:700]
                    db.add(RequestLog(
                        provider_name=provider.name, model_name=model.model_id, key_id=key.id,
                        status="error", latency_ms=latency, error_message=message,
                    ))
                    db.commit()
                    last_error = message
                    # Retry only transient/provider errors on the same key; then fail over.
                    if attempt + 1 >= attempts:
                        break
                    time.sleep(min(float(key.retry_delay_seconds or 0), 3.0))
        except Exception as exc:
            db.rollback()
            last_error = str(exc).replace(locals().get("secret", ""), "[REDACTED]")[:700]
        finally:
            _release(key.id)

    if provider_attempts == 0 and busy_keys:
        raise HTTPException(status_code=429, detail="All eligible API keys are currently at their concurrency limits.")
    raise HTTPException(
        status_code=502,
        detail="All eligible API keys failed. " + (last_error or "No provider response was received."),
    )


def verify_router_bearer(authorization: str | None):
    expected = os.getenv("ROUTER_MASTER_KEY")
    if not expected:
        raise HTTPException(status_code=503, detail="ROUTER_MASTER_KEY is not configured")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Use Authorization: Bearer <ROUTER_MASTER_KEY>")
    supplied = authorization[7:].strip()
    if not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Invalid router API key")
    return True

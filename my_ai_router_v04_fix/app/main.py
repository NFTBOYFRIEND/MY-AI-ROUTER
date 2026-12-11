from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime, date, timedelta, timezone
from calendar import monthrange
from io import StringIO
import os, time

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text, func, and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from dotenv import load_dotenv, dotenv_values

from app.database.connection import Base, engine, get_db
from app.models import Provider, ProviderKey, ProviderModel, RequestLog
from app.schemas import (
    ProviderCreate, ProviderUpdate, ProviderOut, KeyCreate, KeyOut, KeyUpdate, KeyStatusUpdate, KeyUsageOut,
    ModelCreate, ModelUpdate, ModelOut, ModelTestRequest, ModelTestOut, HealthOut
)
from app.security import encrypt_secret, decrypt_secret, require_admin

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

KEY_COLUMNS = {
    "starts_on":"DATE","ends_on":"DATE","rpm_limit":"INTEGER NOT NULL DEFAULT 0",
    "tpm_limit":"INTEGER NOT NULL DEFAULT 0","tpm_safety_buffer":"INTEGER NOT NULL DEFAULT 0",
    "daily_request_limit":"INTEGER NOT NULL DEFAULT 0","daily_token_limit":"INTEGER NOT NULL DEFAULT 0",
    "monthly_request_limit":"INTEGER NOT NULL DEFAULT 0","monthly_token_limit":"INTEGER NOT NULL DEFAULT 0",
    "max_input_tokens":"INTEGER NOT NULL DEFAULT 0","max_output_tokens":"INTEGER NOT NULL DEFAULT 0",
    "max_concurrent":"INTEGER NOT NULL DEFAULT 0","recurring":"BOOLEAN NOT NULL DEFAULT 0",
    "reset_interval":"VARCHAR(20) NOT NULL DEFAULT 'none'","reset_day":"INTEGER",
    "timeout_seconds":"INTEGER NOT NULL DEFAULT 120","retry_count":"INTEGER NOT NULL DEFAULT 2",
    "retry_delay_seconds":"INTEGER NOT NULL DEFAULT 1","json_mode":"BOOLEAN NOT NULL DEFAULT 0",
    "reasoning_effort":"VARCHAR(20)","max_tokens_field":"VARCHAR(40) NOT NULL DEFAULT 'max_tokens'",
    "priority":"INTEGER NOT NULL DEFAULT 100","weight":"FLOAT NOT NULL DEFAULT 1.0",
    "streaming":"BOOLEAN NOT NULL DEFAULT 0","vision":"BOOLEAN NOT NULL DEFAULT 0",
    "tool_calling":"BOOLEAN NOT NULL DEFAULT 0","notes":"TEXT"
}

def migrate_existing_database():
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        existing = {row[1] for row in conn.execute(text("PRAGMA table_info(provider_keys)"))}
        for name, sql_type in KEY_COLUMNS.items():
            if name not in existing:
                conn.execute(text(f"ALTER TABLE provider_keys ADD COLUMN {name} {sql_type}"))
        log_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(request_logs)"))}
        if "key_id" not in log_cols:
            conn.execute(text("ALTER TABLE request_logs ADD COLUMN key_id INTEGER"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_request_logs_key_id ON request_logs(key_id)"))

@asynccontextmanager
async def lifespan(app: FastAPI):
    migrate_existing_database()
    yield

app = FastAPI(title="My AI Router Management API", version="0.4.0", lifespan=lifespan)
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

@app.get("/", include_in_schema=False)
def dashboard():
    page = FRONTEND_DIR / "index.html"
    if not page.exists():
        return {"name":"My AI Router Management API","docs":"/docs","health":"/health"}
    return FileResponse(page)

@app.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status":"healthy","database":"connected"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")

def provider_dict(p):
    return {"id":p.id,"name":p.name,"provider_type":p.provider_type,"base_url":p.base_url,
            "notes":p.notes,"enabled":p.enabled,"created_at":p.created_at,"updated_at":p.updated_at,
            "key_count":len(p.keys),"model_count":len(p.models)}

def key_dict(k):
    data = {c.name:getattr(k,c.name) for c in ProviderKey.__table__.columns if c.name != "encrypted_secret"}
    data["has_secret"] = bool(k.encrypted_secret)
    return data

@app.get("/api/providers", response_model=list[ProviderOut], dependencies=[Depends(require_admin)])
def list_providers(db: Session = Depends(get_db)):
    return [provider_dict(p) for p in db.query(Provider).order_by(Provider.id).all()]

@app.post("/api/providers", response_model=ProviderOut, status_code=201, dependencies=[Depends(require_admin)])
def create_provider(payload: ProviderCreate, db: Session = Depends(get_db)):
    p=Provider(**payload.model_dump()); db.add(p)
    try:
        db.commit(); db.refresh(p)
    except IntegrityError:
        db.rollback(); raise HTTPException(status_code=409, detail="A provider with that name already exists")
    return provider_dict(p)

@app.patch("/api/providers/{provider_id}", response_model=ProviderOut, dependencies=[Depends(require_admin)])
def update_provider(provider_id:int,payload:ProviderUpdate,db:Session=Depends(get_db)):
    p=db.get(Provider,provider_id)
    if not p: raise HTTPException(status_code=404,detail="Provider not found")
    for f,v in payload.model_dump(exclude_unset=True).items(): setattr(p,f,v)
    try: db.commit(); db.refresh(p)
    except IntegrityError:
        db.rollback(); raise HTTPException(status_code=409,detail="Provider name is already in use")
    return provider_dict(p)

@app.delete("/api/providers/{provider_id}",status_code=204,dependencies=[Depends(require_admin)])
def delete_provider(provider_id:int,db:Session=Depends(get_db)):
    p=db.get(Provider,provider_id)
    if not p: raise HTTPException(status_code=404,detail="Provider not found")
    db.delete(p); db.commit(); return Response(status_code=204)

@app.post("/api/providers/{provider_id}/keys",response_model=KeyOut,status_code=201,dependencies=[Depends(require_admin)])
def add_key(provider_id:int,payload:KeyCreate,db:Session=Depends(get_db)):
    if not db.get(Provider,provider_id): raise HTTPException(status_code=404,detail="Provider not found")
    data=payload.model_dump(); secret=data.pop("secret")
    key=ProviderKey(provider_id=provider_id,encrypted_secret=encrypt_secret(secret),**data)
    db.add(key); db.commit(); db.refresh(key); return key_dict(key)

@app.get("/api/providers/{provider_id}/keys",response_model=list[KeyOut],dependencies=[Depends(require_admin)])
def list_keys(provider_id:int,db:Session=Depends(get_db)):
    if not db.get(Provider,provider_id): raise HTTPException(status_code=404,detail="Provider not found")
    return [key_dict(k) for k in db.query(ProviderKey).filter_by(provider_id=provider_id).order_by(ProviderKey.id).all()]

@app.patch("/api/keys/{key_id}",response_model=KeyOut,dependencies=[Depends(require_admin)])
def update_key(key_id:int,payload:KeyUpdate,db:Session=Depends(get_db)):
    key=db.get(ProviderKey,key_id)
    if not key: raise HTTPException(status_code=404,detail="API key not found")
    data = payload.model_dump(exclude_unset=True)
    secret = data.pop("secret", None)

    # An empty secret means "keep the currently stored secret".
    if secret is not None and secret.strip():
        key.encrypted_secret = encrypt_secret(secret.strip())

    # Do not silently accept a request that changes no editable fields.
    if not data and secret is None:
        raise HTTPException(status_code=400, detail="No key fields were supplied")

    for field, value in data.items():
        setattr(key, field, value)

    try:
        db.commit()
        db.refresh(key)
    except Exception:
        db.rollback()
        raise
    return key_dict(key)

@app.patch("/api/keys/{key_id}/status",response_model=KeyOut,dependencies=[Depends(require_admin)])
def set_key_status(key_id:int,payload:KeyStatusUpdate,db:Session=Depends(get_db)):
    key=db.get(ProviderKey,key_id)
    if not key: raise HTTPException(status_code=404,detail="API key not found")
    key.enabled=payload.enabled; db.commit(); db.refresh(key); return key_dict(key)

@app.delete("/api/keys/{key_id}",status_code=204,dependencies=[Depends(require_admin)])
def delete_key(key_id:int,db:Session=Depends(get_db)):
    key=db.get(ProviderKey,key_id)
    if not key: raise HTTPException(status_code=404,detail="API key not found")
    db.delete(key); db.commit(); return Response(status_code=204)

def usage_values(db,key_id):
    now=datetime.now(timezone.utc); day_start=now.replace(hour=0,minute=0,second=0,microsecond=0)
    month_start=now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    minute_start=now-timedelta(minutes=1)
    def totals(start):
        row=db.query(func.count(RequestLog.id),func.coalesce(func.sum(func.coalesce(RequestLog.prompt_tokens,0)+func.coalesce(RequestLog.completion_tokens,0)),0)).filter(RequestLog.key_id==key_id,RequestLog.created_at>=start).one()
        return int(row[0]),int(row[1])
    rd,td=totals(day_start); rm,tm=totals(month_start); rmin,tmin=totals(minute_start)
    return rd,td,rm,tm,rmin,tmin

@app.get("/api/keys/{key_id}/usage",response_model=KeyUsageOut,dependencies=[Depends(require_admin)])
def key_usage(key_id:int,db:Session=Depends(get_db)):
    k=db.get(ProviderKey,key_id)
    if not k: raise HTTPException(status_code=404,detail="API key not found")
    rd,td,rm,tm,rmin,tmin=usage_values(db,key_id)
    return KeyUsageOut(key_id=key_id,requests_today=rd,tokens_today=td,requests_month=rm,tokens_month=tm,
        requests_last_minute=rmin,tokens_last_minute=tmin,
        remaining_daily_tokens=max(0,k.daily_token_limit-td) if k.daily_token_limit else None,
        remaining_monthly_tokens=max(0,k.monthly_token_limit-tm) if k.monthly_token_limit else None)

@app.get("/api/providers/{provider_id}/models",response_model=list[ModelOut],dependencies=[Depends(require_admin)])
def list_models(provider_id:int,db:Session=Depends(get_db)):
    if not db.get(Provider,provider_id): raise HTTPException(status_code=404,detail="Provider not found")
    return db.query(ProviderModel).filter_by(provider_id=provider_id).order_by(ProviderModel.id).all()

@app.post("/api/providers/{provider_id}/models",response_model=ModelOut,status_code=201,dependencies=[Depends(require_admin)])
def create_model(provider_id:int,payload:ModelCreate,db:Session=Depends(get_db)):
    if not db.get(Provider,provider_id): raise HTTPException(status_code=404,detail="Provider not found")
    m=ProviderModel(provider_id=provider_id,**payload.model_dump()); db.add(m); db.commit(); db.refresh(m); return m

@app.patch("/api/models/{model_id}",response_model=ModelOut,dependencies=[Depends(require_admin)])
def update_model(model_id:int,payload:ModelUpdate,db:Session=Depends(get_db)):
    m=db.get(ProviderModel,model_id)
    if not m: raise HTTPException(status_code=404,detail="Model not found")
    for f,v in payload.model_dump(exclude_unset=True).items(): setattr(m,f,v)
    db.commit(); db.refresh(m); return m

@app.delete("/api/models/{model_id}",status_code=204,dependencies=[Depends(require_admin)])
def delete_model(model_id:int,db:Session=Depends(get_db)):
    m=db.get(ProviderModel,model_id)
    if not m: raise HTTPException(status_code=404,detail="Model not found")
    db.delete(m); db.commit(); return Response(status_code=204)

def check_key_eligibility(k,db,estimated_input=0):
    today=date.today()
    if not k.enabled: return "API key is paused"
    if k.starts_on and today<k.starts_on: return f"API key is not active until {k.starts_on}"
    if k.ends_on and today>k.ends_on: return f"API key expired on {k.ends_on}"
    rd,td,rm,tm,rmin,tmin=usage_values(db,k.id)
    if k.rpm_limit and rmin>=k.rpm_limit: return "RPM limit reached"
    if k.daily_request_limit and rd>=k.daily_request_limit: return "Daily request limit reached"
    if k.monthly_request_limit and rm>=k.monthly_request_limit: return "Monthly request limit reached"
    if k.daily_token_limit and td+estimated_input>k.daily_token_limit: return "Daily token limit would be exceeded"
    if k.monthly_token_limit and tm+estimated_input>k.monthly_token_limit: return "Monthly token limit would be exceeded"
    if k.tpm_limit and tmin+estimated_input>max(0,k.tpm_limit-k.tpm_safety_buffer): return "TPM limit/safety buffer reached"
    if k.max_input_tokens and estimated_input>k.max_input_tokens: return "Input exceeds this key's max input tokens"
    return None

@app.post("/api/models/{model_id}/test",response_model=ModelTestOut,dependencies=[Depends(require_admin)])
def test_model(model_id:int,payload:ModelTestRequest,db:Session=Depends(get_db)):
    model=db.get(ProviderModel,model_id)
    if not model: raise HTTPException(status_code=404,detail="Model not found")
    provider=db.get(Provider,model.provider_id)
    if not provider or not provider.enabled or not model.enabled: raise HTTPException(status_code=400,detail="Provider and model must both be enabled")
    q=db.query(ProviderKey).filter_by(provider_id=provider.id,enabled=True)
    key=db.get(ProviderKey,payload.key_id) if payload.key_id else q.order_by(ProviderKey.priority,ProviderKey.id).first()
    if not key or key.provider_id!=provider.id: raise HTTPException(status_code=400,detail="Selected API key does not belong to this provider")
    problem=check_key_eligibility(key,db)
    if problem: raise HTTPException(status_code=429,detail=problem)
    try: secret=decrypt_secret(key.encrypted_secret)
    except RuntimeError as exc: raise HTTPException(status_code=500,detail=str(exc))
    pt=provider.provider_type.lower()
    if pt=="groq" or (provider.base_url and "api.groq.com" in provider.base_url): litellm_model=f"groq/{model.model_id}"
    elif pt=="anthropic": litellm_model=f"anthropic/{model.model_id}"
    elif pt in ("gemini","google"): litellm_model=f"gemini/{model.model_id}"
    else: litellm_model=f"openai/{model.model_id}"
    started=time.perf_counter()
    try:
        import litellm
        kwargs={"model":litellm_model,"messages":[{"role":"user","content":payload.prompt}],"api_key":secret,
                "api_base":provider.base_url,"timeout":key.timeout_seconds,
                key.max_tokens_field:min(key.max_output_tokens or model.max_tokens or 96,256)}
        if key.json_mode: kwargs["response_format"]={"type":"json_object"}
        if key.reasoning_effort: kwargs["reasoning_effort"]=key.reasoning_effort
        result=litellm.completion(**kwargs)
        latency=int((time.perf_counter()-started)*1000); choice=result.choices[0].message
        response_text=choice.content if isinstance(choice.content,str) else str(choice.content)
        usage=getattr(result,"usage",None); prompt_tokens=getattr(usage,"prompt_tokens",None) if usage else None
        completion_tokens=getattr(usage,"completion_tokens",None) if usage else None
        db.add(RequestLog(provider_name=provider.name,model_name=model.model_id,key_id=key.id,status="success",
            latency_ms=latency,prompt_tokens=prompt_tokens,completion_tokens=completion_tokens)); db.commit()
        return ModelTestOut(success=True,provider=provider.name,model_name=model.name,model_id=model.model_id,
            latency_ms=latency,response=response_text,prompt_tokens=prompt_tokens,completion_tokens=completion_tokens,key_id=key.id)
    except Exception as exc:
        latency=int((time.perf_counter()-started)*1000); message=str(exc).replace(secret,"[REDACTED]")[:700]
        db.add(RequestLog(provider_name=provider.name,model_name=model.model_id,key_id=key.id,status="error",
            latency_ms=latency,error_message=message)); db.commit()
        return ModelTestOut(success=False,provider=provider.name,model_name=model.name,model_id=model.model_id,
            latency_ms=latency,key_id=key.id,error=message)

@app.get("/api/config/export.env",dependencies=[Depends(require_admin)])
def export_env(db:Session=Depends(get_db)):
    lines=["# My AI Router configuration export","# Generated by dashboard. Secret values are intentionally omitted."]
    for p in db.query(Provider).order_by(Provider.id):
        prefix="AI_"+''.join(c if c.isalnum() else '_' for c in p.name.upper()).strip('_')
        lines += ["",f"# Provider: {p.name}",f"{prefix}_PROVIDER_TYPE={p.provider_type}",
                  f"{prefix}_BASE_URL={p.base_url or ''}",f"{prefix}_ENABLED={str(p.enabled).lower()}"]
        for n,k in enumerate(p.keys,1):
            x=f"{prefix}_KEY{n}"
            lines += [f"{x}_LABEL={k.label}",f"{x}_SECRET=REPLACE_LOCALLY",
                f"{x}_ENABLED={str(k.enabled).lower()}",f"{x}_RPM_LIMIT={k.rpm_limit}",
                f"{x}_TPM_LIMIT={k.tpm_limit}",f"{x}_TPM_SAFETY_BUFFER={k.tpm_safety_buffer}",
                f"{x}_DAILY_REQUEST_LIMIT={k.daily_request_limit}",f"{x}_DAILY_TOKEN_LIMIT={k.daily_token_limit}",
                f"{x}_MONTHLY_REQUEST_LIMIT={k.monthly_request_limit}",f"{x}_MONTHLY_TOKEN_LIMIT={k.monthly_token_limit}",
                f"{x}_MAX_INPUT_TOKENS={k.max_input_tokens}",f"{x}_MAX_OUTPUT_TOKENS={k.max_output_tokens}",
                f"{x}_MAX_CONCURRENT={k.max_concurrent}",f"{x}_STARTS_ON={k.starts_on or ''}",
                f"{x}_ENDS_ON={k.ends_on or ''}",f"{x}_RECURRING={str(k.recurring).lower()}",
                f"{x}_RESET_INTERVAL={k.reset_interval}",f"{x}_TIMEOUT={k.timeout_seconds}",
                f"{x}_RETRIES={k.retry_count}",f"{x}_JSON_MODE={str(k.json_mode).lower()}",
                f"{x}_MAX_TOKENS_FIELD={k.max_tokens_field}",f"{x}_PRIORITY={k.priority}",f"{x}_WEIGHT={k.weight}"]
    return PlainTextResponse("\n".join(lines)+"\n",headers={"Content-Disposition":"attachment; filename=my-ai-router-config.env"})

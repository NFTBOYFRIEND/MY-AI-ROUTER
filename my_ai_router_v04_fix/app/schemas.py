from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator

class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider_type: str = Field(default="openai-compatible", max_length=50)
    base_url: str | None = Field(default=None, max_length=500)
    notes: str | None = None
    enabled: bool = True

class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    provider_type: str | None = Field(default=None, max_length=50)
    base_url: str | None = Field(default=None, max_length=500)
    notes: str | None = None
    enabled: bool | None = None

class ProviderOut(BaseModel):
    id: int
    name: str
    provider_type: str
    base_url: str | None
    notes: str | None
    enabled: bool
    created_at: datetime
    updated_at: datetime
    key_count: int = 0
    model_count: int = 0
    model_config = ConfigDict(from_attributes=True)

class KeyConfig(BaseModel):
    starts_on: date | None = None
    ends_on: date | None = None
    rpm_limit: int = Field(default=0, ge=0)
    tpm_limit: int = Field(default=0, ge=0)
    tpm_safety_buffer: int = Field(default=0, ge=0)
    daily_request_limit: int = Field(default=0, ge=0)
    daily_token_limit: int = Field(default=0, ge=0)
    monthly_request_limit: int = Field(default=0, ge=0)
    monthly_token_limit: int = Field(default=0, ge=0)
    max_input_tokens: int = Field(default=0, ge=0)
    max_output_tokens: int = Field(default=0, ge=0)
    max_concurrent: int = Field(default=0, ge=0)
    recurring: bool = False
    reset_interval: str = "none"
    reset_day: int | None = Field(default=None, ge=1, le=31)
    timeout_seconds: int = Field(default=120, ge=1, le=3600)
    retry_count: int = Field(default=2, ge=0, le=20)
    retry_delay_seconds: int = Field(default=1, ge=0, le=300)
    json_mode: bool = False
    reasoning_effort: str | None = None
    max_tokens_field: str = "max_tokens"
    priority: int = Field(default=100, ge=1, le=100000)
    weight: float = Field(default=1.0, gt=0, le=1000)
    streaming: bool = False
    vision: bool = False
    tool_calling: bool = False
    notes: str | None = None

    @model_validator(mode="after")
    def validate_dates_and_reset(self):
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("ends_on cannot be earlier than starts_on")
        if self.reset_interval not in {"none", "daily", "weekly", "monthly"}:
            raise ValueError("reset_interval must be none, daily, weekly, or monthly")
        if self.max_tokens_field not in {"max_tokens", "max_completion_tokens"}:
            raise ValueError("Unsupported max_tokens_field")
        return self

class KeyCreate(KeyConfig):
    label: str = Field(min_length=1, max_length=100)
    secret: str = Field(min_length=8, max_length=4096)
    enabled: bool = True

class KeyUpdate(KeyConfig):
    label: str | None = Field(default=None, min_length=1, max_length=100)
    enabled: bool | None = None
    secret: str | None = Field(default=None, min_length=8, max_length=4096)

class KeyOut(KeyConfig):
    id: int
    provider_id: int
    label: str
    enabled: bool
    created_at: datetime
    has_secret: bool = True
    model_config = ConfigDict(from_attributes=True)

class KeyStatusUpdate(BaseModel):
    enabled: bool

class KeyUsageOut(BaseModel):
    key_id: int
    requests_today: int
    tokens_today: int
    requests_month: int
    tokens_month: int
    requests_last_minute: int
    tokens_last_minute: int
    remaining_daily_tokens: int | None
    remaining_monthly_tokens: int | None

class ModelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    model_id: str = Field(min_length=1, max_length=250)
    enabled: bool = True
    max_tokens: int | None = Field(default=None, ge=1, le=1000000)
    notes: str | None = None

class ModelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    model_id: str | None = Field(default=None, min_length=1, max_length=250)
    enabled: bool | None = None
    max_tokens: int | None = Field(default=None, ge=1, le=1000000)
    notes: str | None = None

class ModelOut(BaseModel):
    id: int
    provider_id: int
    name: str
    model_id: str
    enabled: bool
    max_tokens: int | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)

class ModelTestRequest(BaseModel):
    prompt: str = Field(default="Reply with: model connection successful", min_length=1, max_length=2000)
    key_id: int | None = None

class ModelTestOut(BaseModel):
    success: bool
    provider: str
    model_name: str
    model_id: str
    latency_ms: int
    response: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    key_id: int | None = None
    error: str | None = None

class HealthOut(BaseModel):
    status: str
    database: str

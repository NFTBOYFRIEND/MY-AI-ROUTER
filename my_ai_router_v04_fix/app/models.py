from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, Float
from sqlalchemy.orm import relationship
from app.database.connection import Base

def utcnow():
    return datetime.now(timezone.utc)

class Provider(Base):
    __tablename__ = "providers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, unique=True, index=True)
    provider_type = Column(String(50), nullable=False, default="openai-compatible")
    base_url = Column(String(500), nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    keys = relationship("ProviderKey", back_populates="provider", cascade="all, delete-orphan")
    models = relationship("ProviderModel", back_populates="provider", cascade="all, delete-orphan")

class ProviderKey(Base):
    __tablename__ = "provider_keys"
    id = Column(Integer, primary_key=True, index=True)
    provider_id = Column(Integer, ForeignKey("providers.id", ondelete="CASCADE"), nullable=False)
    label = Column(String(100), nullable=False)
    encrypted_secret = Column(Text, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    starts_on = Column(Date, nullable=True)
    ends_on = Column(Date, nullable=True)
    rpm_limit = Column(Integer, nullable=False, default=0)
    tpm_limit = Column(Integer, nullable=False, default=0)
    tpm_safety_buffer = Column(Integer, nullable=False, default=0)
    daily_request_limit = Column(Integer, nullable=False, default=0)
    daily_token_limit = Column(Integer, nullable=False, default=0)
    monthly_request_limit = Column(Integer, nullable=False, default=0)
    monthly_token_limit = Column(Integer, nullable=False, default=0)
    max_input_tokens = Column(Integer, nullable=False, default=0)
    max_output_tokens = Column(Integer, nullable=False, default=0)
    max_concurrent = Column(Integer, nullable=False, default=0)
    recurring = Column(Boolean, nullable=False, default=False)
    reset_interval = Column(String(20), nullable=False, default="none")
    reset_day = Column(Integer, nullable=True)
    timeout_seconds = Column(Integer, nullable=False, default=120)
    retry_count = Column(Integer, nullable=False, default=2)
    retry_delay_seconds = Column(Integer, nullable=False, default=1)
    json_mode = Column(Boolean, nullable=False, default=False)
    reasoning_effort = Column(String(20), nullable=True)
    max_tokens_field = Column(String(40), nullable=False, default="max_tokens")
    priority = Column(Integer, nullable=False, default=100)
    weight = Column(Float, nullable=False, default=1.0)
    streaming = Column(Boolean, nullable=False, default=False)
    vision = Column(Boolean, nullable=False, default=False)
    tool_calling = Column(Boolean, nullable=False, default=False)
    notes = Column(Text, nullable=True)
    provider = relationship("Provider", back_populates="keys")
    request_logs = relationship("RequestLog", back_populates="api_key")

class ProviderModel(Base):
    __tablename__ = "provider_models"
    id = Column(Integer, primary_key=True, index=True)
    provider_id = Column(Integer, ForeignKey("providers.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    model_id = Column(String(250), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    max_tokens = Column(Integer, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    provider = relationship("Provider", back_populates="models")

class RequestLog(Base):
    __tablename__ = "request_logs"
    id = Column(Integer, primary_key=True, index=True)
    provider_name = Column(String(100), nullable=True)
    model_name = Column(String(250), nullable=True)
    key_id = Column(Integer, ForeignKey("provider_keys.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(30), nullable=False)
    latency_ms = Column(Integer, nullable=True)
    prompt_tokens = Column(Integer, nullable=True)
    completion_tokens = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    api_key = relationship("ProviderKey", back_populates="request_logs")

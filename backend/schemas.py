from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class CallCreate(BaseModel):
    call_id: str = Field(min_length=1, max_length=100)
    agent_name: str = Field(default="Unknown agent", min_length=1, max_length=160)
    duration_seconds: int = Field(default=0, ge=0, le=86_400)
    transcript: str = Field(min_length=1, max_length=100_000)

    @field_validator("call_id", "agent_name", "transcript")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class Finding(BaseModel):
    policy_key: str
    policy_name: str
    category: str
    severity: str
    explanation: str
    evidence: str


class CallSummary(BaseModel):
    call_id: str
    agent_name: str
    status: str
    risk_score: float
    duration_seconds: int
    evaluated_at: datetime
    finding_count: int


class CallDetail(CallSummary):
    transcript: str
    findings: list[Finding]


class EvaluationResult(CallSummary):
    findings: list[Finding]
    evaluator: str
    message: str


class PolicyCreate(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,79}$")
    name: str = Field(min_length=3, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    severity: Literal["low", "medium", "high", "critical"]
    description: str = Field(min_length=8, max_length=1000)
    trigger_terms: list[str] = Field(min_length=1, max_length=30)
    enabled: bool = True

    @field_validator("trigger_terms")
    @classmethod
    def clean_trigger_terms(cls, terms: list[str]) -> list[str]:
        cleaned = [term.strip() for term in terms if term.strip()]
        if not cleaned:
            raise ValueError("At least one non-empty trigger term is required")
        return cleaned


class PolicyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=160)
    category: str | None = Field(default=None, min_length=2, max_length=80)
    severity: Literal["low", "medium", "high", "critical"] | None = None
    description: str | None = Field(default=None, min_length=8, max_length=1000)
    trigger_terms: list[str] | None = Field(default=None, min_length=1, max_length=30)
    enabled: bool | None = None

    @field_validator("trigger_terms")
    @classmethod
    def clean_trigger_terms(cls, terms: list[str] | None) -> list[str] | None:
        if terms is None:
            return None
        cleaned = [term.strip() for term in terms if term.strip()]
        if not cleaned:
            raise ValueError("At least one non-empty trigger term is required")
        return cleaned


class AlertStatusUpdate(BaseModel):
    status: Literal["open", "acknowledged", "resolved"]


class DailyCalls(BaseModel):
    date: str
    calls: int


class DashboardSummary(BaseModel):
    total_calls: int
    safe_calls: int
    review_calls: int
    violation_calls: int
    open_alerts: int
    compliance_rate: float
    average_risk: float
    daily_calls: list[DailyCalls]
    recent_calls: list[CallSummary]

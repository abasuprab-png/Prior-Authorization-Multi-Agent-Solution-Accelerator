"""Pydantic output schema for the Step Therapy Agent."""

from typing import Any

from pydantic import BaseModel, Field


class AgentCheck(BaseModel):
    rule: str = ""
    result: str = "info"
    detail: str = ""


class StepTherapyResult(BaseModel):
    agent_name: str = "Step Therapy Agent"
    required: bool = False
    satisfied: bool = False
    status: str = "INSUFFICIENT"  # MET | NOT_MET | INSUFFICIENT
    required_trials: list[dict[str, Any]] = Field(default_factory=list)
    matched_trials: list[str] = Field(default_factory=list)
    missing_trials: list[str] = Field(default_factory=list)
    deficiency: str | None = None
    criterion_id: str | None = None
    checks_performed: list[AgentCheck] = Field(default_factory=list)
    error: str | None = None

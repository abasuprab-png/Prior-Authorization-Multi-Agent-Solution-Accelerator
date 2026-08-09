"""Pydantic output schema for the Pharmacy Benefits Agent."""

from pydantic import BaseModel, Field


class AgentCheck(BaseModel):
    rule: str = ""
    result: str = "info"
    detail: str = ""


class PharmacyBenefitsResult(BaseModel):
    agent_name: str = "Pharmacy Benefits Agent"
    payer_id: str = ""
    drug_id: str = ""
    indication: str = ""
    policy_id: str | None = None
    formulary_status: str = "unknown"
    preferred_alternatives: list[str] = Field(default_factory=list)
    benefit_path: str = "pharmacy"
    checks_performed: list[AgentCheck] = Field(default_factory=list)
    error: str | None = None

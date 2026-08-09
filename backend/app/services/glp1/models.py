"""Pydantic models for the GLP-1 Policy Graph and provider-mode decisions."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field


Indication = Literal[
    "obesity",
    "type2_diabetes",
    "cvd_risk_reduction",
    "osa",
]

CriterionStatus = Literal["MET", "NOT_MET", "INSUFFICIENT"]

ProviderRecommendation = Literal[
    "ready_to_submit",
    "needs_evidence",
    "likely_noncovered",
]

PayerRecommendation = Literal[
    "approve",
    "pend_for_review",
    "deny",
]

RequestMode = Literal["provider", "payer", "medical"]


class StepTrial(BaseModel):
    agent: str
    days: int = 0
    outcome: str | None = None  # e.g. "inadequate_response", "intolerance"
    start_date: str | None = None
    end_date: str | None = None


class Glp1Evidence(BaseModel):
    """Structured evidence used to score policy criteria."""

    bmi_current: float | None = None
    bmi_at_initiation: float | None = None
    comorbidities: list[str] = Field(default_factory=list)
    a1c: float | None = None
    lifestyle_attestation: bool = False
    step_trials: list[StepTrial] = Field(default_factory=list)
    diagnosis_codes: list[str] = Field(default_factory=list)
    height_cm: float | None = None
    weight_kg: float | None = None


class PolicyCriterion(BaseModel):
    criterion_id: str
    label: str
    type: str
    required: bool = True
    rules: dict[str, Any] = Field(default_factory=dict)
    evidence_fields: list[str] = Field(default_factory=list)


class DrugPolicy(BaseModel):
    policy_id: str
    payer_id: str
    drug_id: str
    indication: Indication
    version: int
    effective_from: date
    effective_to: date | None = None
    preferred: bool = False
    step_therapy_required: bool = False
    criteria: list[PolicyCriterion] = Field(default_factory=list)


class DrugCatalogEntry(BaseModel):
    drug_id: str
    brand_name: str
    generic_name: str
    rxnorm: str
    ndc_prefixes: list[str] = Field(default_factory=list)
    hcpcs: list[str] = Field(default_factory=list)
    indications: list[str] = Field(default_factory=list)


class PayerCatalogEntry(BaseModel):
    payer_id: str
    name: str
    plan_type: str
    pbm: str


class CriterionScore(BaseModel):
    criterion_id: str
    label: str
    status: CriterionStatus
    confidence: int = 0
    evidence: list[str] = Field(default_factory=list)
    notes: str = ""
    deficiency: str | None = None


class DeficiencyItem(BaseModel):
    criterion_id: str
    what: str
    critical: bool = True
    request: str
    will_deny_reason: str = ""


class PharmacyBenefitsResult(BaseModel):
    agent_name: str = "Pharmacy Benefits Agent"
    payer_id: str = ""
    drug_id: str = ""
    indication: str = ""
    policy_id: str | None = None
    formulary_status: str = "unknown"  # preferred | non_preferred | not_covered | unknown
    preferred_alternatives: list[str] = Field(default_factory=list)
    benefit_path: str = "pharmacy"  # pharmacy | medical | cash
    checks_performed: list[dict[str, str]] = Field(default_factory=list)
    error: str | None = None


class StepTherapyResult(BaseModel):
    agent_name: str = "Step Therapy Agent"
    required: bool = False
    satisfied: bool = False
    status: CriterionStatus = "INSUFFICIENT"
    required_trials: list[dict[str, Any]] = Field(default_factory=list)
    matched_trials: list[str] = Field(default_factory=list)
    missing_trials: list[str] = Field(default_factory=list)
    deficiency: str | None = None
    criterion_id: str | None = None
    checks_performed: list[dict[str, str]] = Field(default_factory=list)
    error: str | None = None


class Glp1CoverageResult(BaseModel):
    agent_name: str = "GLP-1 Coverage Agent"
    policy_id: str | None = None
    criteria_assessment: list[CriterionScore] = Field(default_factory=list)
    deficiencies: list[DeficiencyItem] = Field(default_factory=list)
    criteria_met: list[str] = Field(default_factory=list)
    criteria_not_met: list[str] = Field(default_factory=list)
    policy_references: list[str] = Field(default_factory=list)
    error: str | None = None


class Glp1SynthesisResult(BaseModel):
    recommendation: ProviderRecommendation | PayerRecommendation | str
    mode: RequestMode = "provider"
    confidence: float = 0.0
    confidence_level: str = "LOW"
    summary: str = ""
    clinical_rationale: str = ""
    decision_gate: str = ""
    coverage_criteria_met: list[str] = Field(default_factory=list)
    coverage_criteria_not_met: list[str] = Field(default_factory=list)
    missing_documentation: list[str] = Field(default_factory=list)
    deficiencies: list[DeficiencyItem] = Field(default_factory=list)
    policy_references: list[str] = Field(default_factory=list)
    suggested_alternatives: list[str] = Field(default_factory=list)
    criteria_summary: str = ""
    synthesis_audit_trail: dict[str, Any] = Field(default_factory=dict)
    disclaimer: str = (
        "AI-assisted GLP-1 access draft. Policy graph criteria applied. "
        "Human review required before submission or adjudication."
    )

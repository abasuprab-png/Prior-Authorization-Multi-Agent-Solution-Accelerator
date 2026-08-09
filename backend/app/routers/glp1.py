"""GLP-1 Access OS APIs — policy graph, ePA submit, outcomes, metrics."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.agents.orchestrator import get_review
from app.services.glp1.integrations.epa import get_epa_client
from app.services.glp1.integrations.fhir import get_fhir_packer
from app.services.glp1.integrations.outcomes import get_outcomes_webhook
from app.services.glp1.metrics import get_metrics
from app.services.glp1.policy_store import get_policy_store

router = APIRouter(prefix="/glp1", tags=["glp1"])


class OutcomeIngestRequest(BaseModel):
    request_id: str
    outcome: str  # approved | denied | appealed | abandoned
    denial_reason_codes: list[str] = Field(default_factory=list)
    payer_tracking_id: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class EpaSubmitRequest(BaseModel):
    request_id: str


class FhirPackRequest(BaseModel):
    patient_id: str | None = None
    observations: list[dict[str, Any]] = Field(default_factory=list)
    conditions: list[dict[str, Any]] = Field(default_factory=list)
    medications: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/policies")
async def list_policies():
    store = get_policy_store()
    return {
        "drugs": [d.model_dump() for d in store.drugs.values()],
        "payers": [p.model_dump() for p in store.payers.values()],
        "policies": [
            {
                **p.model_dump(),
                "effective_from": p.effective_from.isoformat(),
                "effective_to": p.effective_to.isoformat() if p.effective_to else None,
            }
            for p in store.list_policies()
        ],
    }


@router.get("/policies/{policy_id}")
async def get_policy(policy_id: str):
    store = get_policy_store()
    for policy in store.list_policies():
        if policy.policy_id == policy_id:
            data = policy.model_dump()
            data["effective_from"] = policy.effective_from.isoformat()
            data["effective_to"] = (
                policy.effective_to.isoformat() if policy.effective_to else None
            )
            return data
    raise HTTPException(status_code=404, detail=f"Policy not found: {policy_id}")


@router.get("/metrics")
async def metrics_summary():
    return get_metrics().summary()


@router.post("/outcomes")
async def ingest_outcome(body: OutcomeIngestRequest):
    record = get_outcomes_webhook().ingest(
        request_id=body.request_id,
        outcome=body.outcome,
        denial_reason_codes=body.denial_reason_codes,
        payer_tracking_id=body.payer_tracking_id,
        raw=body.raw,
    )
    return record


@router.get("/outcomes")
async def list_outcomes(request_id: str | None = None):
    return {"outcomes": get_outcomes_webhook().list_outcomes(request_id)}


@router.post("/epa/submit")
async def submit_epa(body: EpaSubmitRequest):
    stored = get_review(body.request_id)
    if not stored:
        raise HTTPException(status_code=404, detail="Review not found")

    request_data = stored.get("request_data", {})
    response = stored.get("response", {})
    client = get_epa_client()
    packet = client.build_packet(request_data, response)
    result = await client.submit(packet)
    return result


@router.post("/fhir/pack")
async def pack_fhir_evidence(body: FhirPackRequest):
    packer = get_fhir_packer()
    if body.patient_id and packer.configured:
        evidence = await packer.fetch_patient_evidence(body.patient_id)
    else:
        evidence = packer.pack_from_resources(
            body.observations, body.conditions, body.medications
        )
    return {
        "configured": packer.configured,
        "evidence": evidence.model_dump(),
        "sequence_note": (
            "Integration sequence: (1) FHIR evidence pack → merge into PA request, "
            "(2) GLP-1 review → READY_TO_SUBMIT, (3) ePA submit, (4) outcomes webhook."
        ),
    }

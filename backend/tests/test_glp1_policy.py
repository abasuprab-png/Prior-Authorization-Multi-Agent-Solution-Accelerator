"""Tests for GLP-1 Policy Graph, orchestrator, integrations, and metrics."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.glp1.evidence import build_evidence
from app.services.glp1.evaluator import evaluate_request
from app.services.glp1.integrations.epa import EpaClient
from app.services.glp1.integrations.fhir import FhirEvidencePacker
from app.services.glp1.metrics import get_metrics
from app.services.glp1.pharmacy import run_pharmacy_benefits
from app.services.glp1.policy_store import get_policy_store
from app.services.glp1.step_therapy import run_step_therapy
from app.services.glp1.synthesis import synthesize_glp1
from app.agents.glp1_orchestrator import run_glp1_review

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_metrics():
    get_metrics().reset()
    yield
    get_metrics().reset()


def test_policy_store_loads_mvp_graph():
    store = get_policy_store()
    assert len(store.drugs) == 3
    assert len(store.payers) == 3
    assert len(store.list_policies()) == 9
    policy = store.find_policy("acme_commercial", "wegovy", "obesity")
    assert policy is not None
    assert policy.policy_id == "acme_commercial.wegovy.obesity.v1"
    assert any(c.criterion_id.endswith(".bmi") for c in policy.criteria)


def test_evaluate_ready_packet():
    store = get_policy_store()
    policy = store.find_policy("acme_commercial", "wegovy", "obesity")
    assert policy is not None
    evidence = build_evidence({
        "diagnosis_codes": ["E66.01", "I10"],
        "bmi_current": 34.2,
        "comorbidities": ["hypertension"],
        "lifestyle_attestation": True,
        "step_trials": [{"agent": "phentermine", "days": 120}],
        "clinical_notes": "",
    })
    result = evaluate_request(policy, evidence)
    assert not result.deficiencies
    assert all(a.status == "MET" for a in result.criteria_assessment)


def test_evaluate_needs_evidence():
    store = get_policy_store()
    policy = store.find_policy("acme_commercial", "zepbound", "obesity")
    assert policy is not None
    evidence = build_evidence({
        "diagnosis_codes": ["E66.9"],
        "bmi_current": 31,
        "lifestyle_attestation": False,
        "step_trials": [],
        "clinical_notes": "",
    })
    result = evaluate_request(policy, evidence)
    assert result.deficiencies
    ids = {d.criterion_id for d in result.deficiencies}
    assert any("step" in i for i in ids)
    assert any("lifestyle" in i for i in ids)


def test_provider_synthesis_vocab():
    store = get_policy_store()
    policy = store.find_policy("acme_commercial", "wegovy", "obesity")
    evidence = build_evidence({
        "diagnosis_codes": ["E66.01"],
        "bmi_current": 34.2,
        "comorbidities": ["hypertension"],
        "lifestyle_attestation": True,
        "step_trials": [{"agent": "phentermine", "days": 120}],
        "clinical_notes": "",
    })
    pharmacy = run_pharmacy_benefits(
        payer_id="acme_commercial", drug_id="wegovy", indication="obesity", store=store
    )
    step = run_step_therapy(policy, evidence)
    coverage = evaluate_request(policy, evidence)
    syn = synthesize_glp1(mode="provider", pharmacy=pharmacy, step=step, coverage=coverage)
    assert syn.recommendation == "ready_to_submit"
    assert "criterion_ids" in syn.synthesis_audit_trail


def test_glp1_orchestrator_ready():
    result = asyncio.run(run_glp1_review({
        "request_id": "test-ready",
        "patient_name": "Maria Lopez",
        "patient_dob": "1984-07-22",
        "provider_npi": "1720180003",
        "diagnosis_codes": ["E66.01", "I10"],
        "procedure_codes": [],
        "clinical_notes": "BMI 34.2. Lifestyle counseling done. Phentermine 120 days.",
        "insurance_id": "ACME-1",
        "service_category": "glp1",
        "request_mode": "provider",
        "payer_id": "acme_commercial",
        "drug_id": "wegovy",
        "indication": "obesity",
        "bmi_current": 34.2,
        "comorbidities": ["hypertension", "dyslipidemia"],
        "lifestyle_attestation": True,
        "step_trials": [{"agent": "phentermine", "days": 120}],
    }))
    assert result["recommendation"] == "ready_to_submit"
    assert result["glp1_metrics"]["first_pass_clean"] is True
    assert result["synthesis_audit_trail"]["criterion_ids"]


def test_glp1_orchestrator_needs_evidence():
    result = asyncio.run(run_glp1_review({
        "request_id": "test-gaps",
        "patient_name": "James Chen",
        "patient_dob": "1979-11-03",
        "provider_npi": "1720180003",
        "diagnosis_codes": ["E66.9"],
        "clinical_notes": "BMI 31. Wants Zepbound.",
        "insurance_id": "ACME-2",
        "service_category": "glp1",
        "request_mode": "provider",
        "payer_id": "acme_commercial",
        "drug_id": "zepbound",
        "indication": "obesity",
        "bmi_current": 31,
    }))
    assert result["recommendation"] == "needs_evidence"
    assert result["deficiencies"]


def test_api_glp1_review_and_metrics():
    body = {
        "patient_name": "Maria Lopez",
        "patient_dob": "1984-07-22",
        "provider_npi": "1720180003",
        "diagnosis_codes": ["E66.01", "I10"],
        "procedure_codes": [],
        "clinical_notes": "BMI 34.2 lifestyle counseling phentermine 120 days",
        "insurance_id": "ACME-99887766",
        "service_category": "glp1",
        "request_mode": "provider",
        "payer_id": "acme_commercial",
        "drug_id": "wegovy",
        "indication": "obesity",
        "bmi_current": 34.2,
        "comorbidities": ["hypertension", "dyslipidemia"],
        "lifestyle_attestation": True,
        "step_trials": [{"agent": "phentermine", "days": 120}],
    }
    resp = client.post("/api/review", json=body)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["recommendation"] == "ready_to_submit"
    assert data["deficiencies"] == []
    assert data["mode"] == "provider"

    metrics = client.get("/api/glp1/metrics")
    assert metrics.status_code == 200
    summary = metrics.json()
    assert summary["review_count"] >= 1
    assert summary["first_pass_clean_rate"] is not None

    policies = client.get("/api/glp1/policies")
    assert policies.status_code == 200
    assert len(policies.json()["policies"]) == 9

    epa = client.post("/api/glp1/epa/submit", json={"request_id": data["request_id"]})
    assert epa.status_code == 200
    assert epa.json()["status"] in ("accepted_dry_run", "accepted")

    outcome = client.post(
        "/api/glp1/outcomes",
        json={
            "request_id": data["request_id"],
            "outcome": "approved",
            "denial_reason_codes": [],
        },
    )
    assert outcome.status_code == 200


def test_epa_blocks_incomplete():
    client_epa = EpaClient()
    packet = client_epa.build_packet(
        {"patient_name": "X", "drug_id": "zepbound"},
        {
            "recommendation": "needs_evidence",
            "deficiencies": [{"criterion_id": "x", "critical": True, "what": "step"}],
            "policy_references": [],
            "synthesis_audit_trail": {},
        },
    )
    result = asyncio.run(client_epa.submit(packet))
    assert result["status"] == "blocked"


def test_fhir_packer_fixtures():
    packer = FhirEvidencePacker()
    evidence = packer.pack_from_resources(
        observations=[
            {
                "code": {"coding": [{"code": "39156-5", "display": "BMI"}]},
                "valueQuantity": {"value": 33.1},
            },
            {
                "code": {"coding": [{"code": "4548-4", "display": "A1c"}]},
                "valueQuantity": {"value": 7.4},
            },
        ],
        conditions=[
            {
                "code": {
                    "coding": [{
                        "system": "http://hl7.org/fhir/sid/icd-10-cm",
                        "code": "E66.01",
                        "display": "Morbid obesity",
                    }]
                }
            }
        ],
        medications=[
            {"medicationCodeableConcept": {"text": "phentermine 37.5mg"}},
        ],
    )
    assert evidence.bmi_current == 33.1
    assert evidence.a1c == 7.4
    assert "E66.01" in evidence.diagnosis_codes
    assert any(t.agent == "phentermine" for t in evidence.step_trials)


def test_medical_pa_still_requires_procedure_codes():
    resp = client.post(
        "/api/review",
        json={
            "patient_name": "John Smith",
            "patient_dob": "1958-03-15",
            "provider_npi": "1234567890",
            "diagnosis_codes": ["R91.1"],
            "procedure_codes": [],
            "clinical_notes": "nodule",
        },
    )
    assert resp.status_code == 422

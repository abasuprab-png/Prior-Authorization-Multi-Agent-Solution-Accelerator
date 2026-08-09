"""GLP-1 Access OS orchestrator — deterministic policy-graph pipeline.

Runs without Hosted Agents so provider-mode readiness checks work offline.
Optionally emits the same SSE progress shape as the medical PA pipeline.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from app.services.audit_pdf import generate_audit_justification_pdf
from app.services.glp1.evidence import build_evidence
from app.services.glp1.evaluator import evaluate_request
from app.services.glp1.indication_router import route_request
from app.services.glp1.metrics import get_metrics
from app.services.glp1.pharmacy import run_pharmacy_benefits
from app.services.glp1.policy_store import get_policy_store
from app.services.glp1.step_therapy import run_step_therapy
from app.services.glp1.synthesis import synthesize_glp1

logger = logging.getLogger(__name__)


def is_glp1_request(request_data: dict[str, Any]) -> bool:
    if request_data.get("request_mode") in ("provider", "payer"):
        # Explicit GLP-1 product mode
        if request_data.get("drug_id") or request_data.get("drug_brand_name") or request_data.get("drug_ndc"):
            return True
        if request_data.get("service_category") == "glp1":
            return True
    if request_data.get("service_category") == "glp1":
        return True
    if request_data.get("drug_id") or request_data.get("drug_brand_name"):
        return True
    return False


async def run_glp1_review(
    request_data: dict[str, Any],
    on_progress: Callable[[dict], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    request_id = request_data.get("request_id", "unknown")
    metrics = get_metrics()
    metrics.start_timer(request_id)
    start_time = datetime.now(timezone.utc).isoformat()
    store = get_policy_store()
    mode = request_data.get("request_mode") or "provider"
    if mode == "medical":
        mode = "provider"

    async def _emit(event: dict) -> None:
        if on_progress:
            await on_progress(event)

    # --- Preflight: indication + benefit router ---
    routing = route_request(request_data, store)
    await _emit({
        "phase": "preflight",
        "status": "completed",
        "progress_pct": 8,
        "message": "GLP-1 indication/benefit routing complete",
        "agents": {},
    })

    if not routing["resolved"]:
        end = datetime.now(timezone.utc).isoformat()
        summary = "Unable to resolve payer, drug, and indication for policy lookup"
        metric_payload = metrics.record_review(
            request_id=request_id,
            recommendation="needs_evidence",
            mode=mode,
            deficiency_count=1,
            critical_deficiency_count=1,
            policy_id=None,
            payer_id=routing.get("payer_id"),
            drug_id=routing.get("drug_id"),
            is_renewal=bool(request_data.get("is_renewal")),
        )
        return {
            "request_id": request_id,
            "recommendation": "needs_evidence",
            "confidence": 0.2,
            "confidence_level": "LOW",
            "summary": summary,
            "tool_results": [{
                "tool_name": "GLP-1 Indication Router",
                "status": "fail",
                "detail": "; ".join(routing.get("warnings") or [summary]),
            }],
            "clinical_rationale": summary,
            "coverage_criteria_met": [],
            "coverage_criteria_not_met": [],
            "missing_documentation": routing.get("warnings") or [summary],
            "documentation_gaps": [{
                "what": "Routing",
                "critical": True,
                "request": summary,
            }],
            "deficiencies": [{
                "criterion_id": "routing.resolve",
                "what": "Payer/drug/indication resolution",
                "critical": True,
                "request": summary,
                "will_deny_reason": summary,
            }],
            "policy_references": [],
            "suggested_alternatives": [],
            "decision_gate": "gate_routing",
            "criteria_summary": "0 of 0 criteria MET",
            "synthesis_audit_trail": {"routing": routing},
            "disclaimer": (
                "AI-assisted GLP-1 access draft. Human review required."
            ),
            "agent_results": {
                "pharmacy": None,
                "step_therapy": None,
                "coverage": None,
            },
            "audit_trail": {
                "data_sources": ["GLP-1 Policy Graph"],
                "review_started": start_time,
                "review_completed": end,
                "extraction_confidence": 0,
                "assessment_confidence": 20,
                "criteria_met_count": "0/0",
            },
            "audit_justification": f"# GLP-1 Review\n\n{summary}\n",
            "audit_justification_pdf": None,
            "glp1_routing": routing,
            "glp1_metrics": metric_payload,
            "mode": mode,
        }

    # Merge resolved ids back for downstream
    enriched = {
        **request_data,
        "drug_id": routing["drug_id"],
        "payer_id": routing["payer_id"],
        "indication": routing["indication"],
        "drug_brand_name": routing.get("drug_brand_name"),
        "drug_rxnorm": routing.get("drug_rxnorm"),
    }

    evidence = build_evidence(enriched)

    await _emit({
        "phase": "phase_1",
        "status": "running",
        "progress_pct": 20,
        "message": "Running Pharmacy Benefits and Step Therapy agents",
        "agents": {
            "pharmacy": {"status": "running", "detail": "Formulary / benefit path"},
            "step_therapy": {"status": "running", "detail": "Prior treatment verification"},
        },
    })

    pharmacy = run_pharmacy_benefits(
        payer_id=enriched["payer_id"],
        drug_id=enriched["drug_id"],
        indication=enriched["indication"],
        store=store,
    )
    policy = (
        store.find_policy(
            enriched["payer_id"], enriched["drug_id"], enriched["indication"]
        )
        if pharmacy.policy_id
        else None
    )
    step = run_step_therapy(policy, evidence)

    await _emit({
        "phase": "phase_1",
        "status": "completed",
        "progress_pct": 45,
        "message": "Pharmacy and Step Therapy complete",
        "agents": {
            "pharmacy": {
                "status": "done" if not pharmacy.error else "error",
                "detail": pharmacy.formulary_status,
            },
            "step_therapy": {
                "status": "done",
                "detail": step.status,
            },
        },
    })

    await _emit({
        "phase": "phase_2",
        "status": "running",
        "progress_pct": 55,
        "message": "Scoring coverage criteria against Policy Graph",
        "agents": {
            "coverage": {"status": "running", "detail": "Policy Graph evaluation"},
        },
    })

    if policy is None:
        from app.services.glp1.models import Glp1CoverageResult

        coverage = Glp1CoverageResult(
            policy_id=None,
            criteria_assessment=[],
            deficiencies=[],
            criteria_met=[],
            criteria_not_met=["No active policy"],
            policy_references=[],
            error="No matching policy",
        )
    else:
        coverage = evaluate_request(policy, evidence)

    await _emit({
        "phase": "phase_2",
        "status": "completed",
        "progress_pct": 70,
        "message": "Coverage criteria scored",
        "agents": {
            "coverage": {"status": "done", "detail": f"{len(coverage.criteria_met)} met"},
        },
    })

    await _emit({
        "phase": "phase_3",
        "status": "running",
        "progress_pct": 80,
        "message": "Synthesizing provider/payer recommendation",
        "agents": {
            "synthesis": {"status": "running", "detail": f"Mode={mode}"},
        },
    })

    synthesis = synthesize_glp1(
        mode=mode,
        pharmacy=pharmacy,
        step=step,
        coverage=coverage,
    )

    await _emit({
        "phase": "phase_3",
        "status": "completed",
        "progress_pct": 90,
        "message": "Synthesis complete",
        "agents": {
            "synthesis": {"status": "done", "detail": synthesis.recommendation},
        },
    })

    await _emit({
        "phase": "phase_4",
        "status": "running",
        "progress_pct": 93,
        "message": "Building audit trail",
        "agents": {},
    })

    end_time = datetime.now(timezone.utc).isoformat()
    audit_trail = {
        "data_sources": [
            "GLP-1 Policy Graph",
            "Pharmacy Benefits Agent",
            "Step Therapy Agent",
            "Indication Router",
        ],
        "review_started": start_time,
        "review_completed": end_time,
        "extraction_confidence": 80 if evidence.bmi_current is not None else 40,
        "assessment_confidence": int(synthesis.confidence * 100),
        "criteria_met_count": f"{len(coverage.criteria_met)}/{len(coverage.criteria_met) + len(coverage.criteria_not_met)}",
    }

    # Reuse medical audit PDF with adapted agent dicts
    compliance_stub = {
        "agent_name": "Pharmacy Benefits Agent",
        "checklist": [
            {
                "item": c.get("rule", ""),
                "status": "complete" if c.get("result") == "pass" else "incomplete",
                "detail": c.get("detail", ""),
            }
            for c in pharmacy.checks_performed
        ],
        "overall_status": "complete" if not pharmacy.error else "incomplete",
        "missing_items": [],
        "additional_info_requests": routing.get("fraud_flags") or [],
    }
    clinical_stub = {
        "agent_name": "Step Therapy Agent",
        "clinical_summary": step.deficiency or f"Step therapy {step.status}",
        "clinical_extraction": {
            "chief_complaint": enriched.get("indication", ""),
            "history_of_present_illness": enriched.get("clinical_notes", "")[:500],
            "prior_treatments": [t.agent for t in evidence.step_trials],
            "severity_indicators": [
                f"BMI {evidence.bmi_current}" if evidence.bmi_current else "",
                f"A1c {evidence.a1c}" if evidence.a1c else "",
            ],
            "functional_limitations": [],
            "diagnostic_findings": evidence.diagnosis_codes,
            "duration_and_progression": "renewal" if enriched.get("is_renewal") else "initial",
            "medical_history_and_comorbidities": ", ".join(evidence.comorbidities),
            "extraction_confidence": audit_trail["extraction_confidence"],
        },
        "diagnosis_validation": [],
        "procedure_validation": [],
        "literature_support": [],
        "clinical_trials": [],
        "tool_results": [],
    }
    coverage_stub = {
        "agent_name": "GLP-1 Coverage Agent",
        "provider_verification": {
            "npi": enriched.get("provider_npi", ""),
            "name": "",
            "specialty": "",
            "status": "active",
            "detail": "Provider NPI accepted for GLP-1 pathway (full NPPES optional)",
        },
        "coverage_policies": [{
            "policy_id": coverage.policy_id or "",
            "title": coverage.policy_id or "No policy",
            "type": "LCD",
            "relevant": True,
        }],
        "criteria_assessment": [
            {
                "criterion": f"{a.criterion_id}: {a.label}",
                "status": a.status,
                "confidence": a.confidence,
                "evidence": a.evidence,
                "notes": a.notes,
                "source": coverage.policy_id or "",
                "met": a.status == "MET",
            }
            for a in coverage.criteria_assessment
        ],
        "coverage_criteria_met": coverage.criteria_met,
        "coverage_criteria_not_met": coverage.criteria_not_met,
        "policy_references": coverage.policy_references,
        "coverage_limitations": [],
        "documentation_gaps": [
            {"what": d.what, "critical": d.critical, "request": d.request}
            for d in coverage.deficiencies
        ],
        "tool_results": [],
    }

    synthesis_dict = synthesis.model_dump()
    # Map provider vocab into fields consumers already read
    audit_md = _glp1_audit_markdown(enriched, synthesis_dict, pharmacy, step, coverage, routing)
    try:
        audit_pdf = generate_audit_justification_pdf(
            enriched,
            synthesis_dict,
            compliance_stub,
            clinical_stub,
            coverage_stub,
            audit_trail,
        )
    except Exception as exc:  # pragma: no cover — PDF is best-effort
        logger.warning("GLP-1 audit PDF generation failed: %s", exc)
        audit_pdf = None

    metric_payload = metrics.record_review(
        request_id=request_id,
        recommendation=synthesis.recommendation,
        mode=mode,
        deficiency_count=len(synthesis.deficiencies),
        critical_deficiency_count=sum(1 for d in synthesis.deficiencies if d.critical),
        policy_id=pharmacy.policy_id,
        payer_id=enriched.get("payer_id"),
        drug_id=enriched.get("drug_id"),
        is_renewal=bool(enriched.get("is_renewal")),
    )

    await _emit({
        "phase": "phase_4",
        "status": "completed",
        "progress_pct": 100,
        "message": "GLP-1 review complete",
        "agents": {},
    })

    tool_results = [
        {
            "tool_name": "GLP-1 Policy Graph",
            "status": "pass" if pharmacy.policy_id else "fail",
            "detail": pharmacy.policy_id or "No matching policy",
        },
        {
            "tool_name": "Indication Router",
            "status": "warning" if routing.get("warnings") or routing.get("fraud_flags") else "pass",
            "detail": (
                "; ".join(routing.get("fraud_flags") or routing.get("warnings") or ["OK"])
            ),
        },
    ]

    return {
        "request_id": request_id,
        "recommendation": synthesis.recommendation,
        "confidence": synthesis.confidence,
        "confidence_level": synthesis.confidence_level,
        "summary": synthesis.summary,
        "tool_results": tool_results,
        "clinical_rationale": synthesis.clinical_rationale,
        "coverage_criteria_met": synthesis.coverage_criteria_met,
        "coverage_criteria_not_met": synthesis.coverage_criteria_not_met,
        "missing_documentation": synthesis.missing_documentation,
        "documentation_gaps": [
            {"what": d.what, "critical": d.critical, "request": d.request}
            for d in synthesis.deficiencies
        ],
        "deficiencies": [d.model_dump() for d in synthesis.deficiencies],
        "policy_references": synthesis.policy_references,
        "suggested_alternatives": synthesis.suggested_alternatives,
        "decision_gate": synthesis.decision_gate,
        "criteria_summary": synthesis.criteria_summary,
        "synthesis_audit_trail": synthesis.synthesis_audit_trail,
        "disclaimer": synthesis.disclaimer,
        "agent_results": {
            "pharmacy": pharmacy.model_dump(),
            "step_therapy": step.model_dump(),
            # UI Coverage tab expects medical CoverageResult shape
            "coverage": coverage_stub,
            "compliance": compliance_stub,
            "clinical": clinical_stub,
            "glp1_coverage": coverage.model_dump(),
        },
        "audit_trail": audit_trail,
        "audit_justification": audit_md,
        "audit_justification_pdf": audit_pdf,
        "glp1_routing": routing,
        "glp1_metrics": metric_payload,
        "mode": mode,
    }


def _glp1_audit_markdown(request, synthesis, pharmacy, step, coverage, routing) -> str:
    lines = [
        "# GLP-1 Prior Authorization Audit",
        "",
        f"**Patient:** {request.get('patient_name')}  ",
        f"**Drug:** {request.get('drug_brand_name') or request.get('drug_id')}  ",
        f"**Payer:** {routing.get('payer_name') or request.get('payer_id')}  ",
        f"**Indication:** {request.get('indication')}  ",
        f"**Mode:** {synthesis.get('mode')}  ",
        f"**Recommendation:** {synthesis.get('recommendation')}  ",
        "",
        "## Criterion Assessments",
    ]
    for a in coverage.criteria_assessment:
        lines.append(
            f"- `{a.criterion_id}` **{a.status}** — {a.label}"
            + (f" — {a.deficiency}" if a.deficiency else "")
        )
    lines.extend(["", "## Deficiencies"])
    if synthesis.get("deficiencies"):
        for d in synthesis["deficiencies"]:
            lines.append(
                f"- `{d['criterion_id']}` {d['what']}: {d['will_deny_reason'] or d['request']}"
            )
    else:
        lines.append("- None — packet ready")
    lines.extend(["", "## Policy References"])
    for ref in synthesis.get("policy_references") or []:
        lines.append(f"- {ref}")
    if synthesis.get("suggested_alternatives"):
        lines.extend(["", "## Suggested Alternatives"])
        for alt in synthesis["suggested_alternatives"]:
            lines.append(f"- {alt}")
    lines.extend([
        "",
        "## Pharmacy / Step Therapy",
        f"- Formulary: {pharmacy.formulary_status}",
        f"- Step therapy: {step.status}",
        "",
        f"*Generated: {datetime.now(timezone.utc).isoformat()}*",
    ])
    return "\n".join(lines)

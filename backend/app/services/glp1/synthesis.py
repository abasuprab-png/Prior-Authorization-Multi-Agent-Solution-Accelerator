"""Provider- and payer-mode synthesis for GLP-1 Access OS."""

from __future__ import annotations

from app.services.glp1.models import (
    DeficiencyItem,
    Glp1CoverageResult,
    Glp1SynthesisResult,
    PharmacyBenefitsResult,
    StepTherapyResult,
)


def synthesize_glp1(
    *,
    mode: str,
    pharmacy: PharmacyBenefitsResult,
    step: StepTherapyResult,
    coverage: Glp1CoverageResult,
) -> Glp1SynthesisResult:
    mode = mode if mode in ("provider", "payer") else "provider"
    deficiencies = list(coverage.deficiencies)
    if pharmacy.formulary_status == "not_covered":
        deficiencies.insert(
            0,
            DeficiencyItem(
                criterion_id="formulary.coverage",
                what="Formulary coverage",
                critical=True,
                request="Drug/indication not covered on this plan",
                will_deny_reason="Not covered — consider preferred alternatives",
            ),
        )
    if step.required and step.deficiency and step.status != "MET":
        # Ensure step deficiency is represented even if coverage already has it
        if not any(d.criterion_id == step.criterion_id for d in deficiencies):
            deficiencies.append(
                DeficiencyItem(
                    criterion_id=step.criterion_id or "step_therapy",
                    what="Step therapy",
                    critical=True,
                    request=step.deficiency,
                    will_deny_reason=f"Will deny / pend: {step.deficiency}",
                )
            )

    critical = [d for d in deficiencies if d.critical]
    met = coverage.criteria_met
    not_met = coverage.criteria_not_met
    total = len(met) + len(not_met)
    met_count = len(met)
    criteria_summary = f"{met_count} of {total} criteria MET" if total else "0 of 0 criteria MET"

    # Confidence: share of MET + penalty for unknowns
    if total == 0:
        confidence = 0.2
    else:
        confidence = met_count / total
        if any(a.status == "INSUFFICIENT" for a in coverage.criteria_assessment):
            confidence = min(confidence, 0.75)
    if pharmacy.formulary_status == "not_covered":
        confidence = min(confidence, 0.4)

    if confidence >= 0.85:
        level = "HIGH"
    elif confidence >= 0.6:
        level = "MEDIUM"
    else:
        level = "LOW"

    suggested = list(pharmacy.preferred_alternatives)
    policy_refs = list(coverage.policy_references)
    if pharmacy.policy_id and pharmacy.policy_id not in policy_refs:
        policy_refs.append(pharmacy.policy_id)

    audit = {
        "gate_results": [
            {
                "gate": "formulary",
                "status": "PASS" if pharmacy.formulary_status in ("preferred", "non_preferred") else "FAIL",
                "detail": pharmacy.formulary_status,
            },
            {
                "gate": "step_therapy",
                "status": "PASS" if (not step.required or step.satisfied) else "FAIL",
                "detail": step.status,
            },
            {
                "gate": "medical_necessity",
                "status": "PASS" if not critical else "FAIL",
                "detail": criteria_summary,
            },
        ],
        "confidence_components": {
            "criteria_met_ratio": round(met_count / total, 3) if total else 0.0,
            "formulary": pharmacy.formulary_status,
            "step_therapy": step.status,
        },
        "criterion_ids": [a.criterion_id for a in coverage.criteria_assessment],
    }

    if mode == "provider":
        recommendation, gate, summary = _provider_decision(
            pharmacy, critical, suggested, criteria_summary
        )
    else:
        recommendation, gate, summary = _payer_decision(
            pharmacy, critical, coverage, criteria_summary
        )

    missing_docs = [d.request for d in deficiencies]
    rationale_parts = [
        f"Policy {pharmacy.policy_id or 'none'}",
        f"Formulary: {pharmacy.formulary_status}",
        f"Step therapy: {step.status}",
        criteria_summary,
    ]

    return Glp1SynthesisResult(
        recommendation=recommendation,
        mode=mode,  # type: ignore[arg-type]
        confidence=round(confidence, 3),
        confidence_level=level,
        summary=summary,
        clinical_rationale="; ".join(rationale_parts),
        decision_gate=gate,
        coverage_criteria_met=met,
        coverage_criteria_not_met=not_met,
        missing_documentation=missing_docs,
        deficiencies=deficiencies,
        policy_references=policy_refs,
        suggested_alternatives=suggested,
        criteria_summary=criteria_summary,
        synthesis_audit_trail=audit,
    )


def _provider_decision(pharmacy, critical, suggested, criteria_summary):
    if pharmacy.formulary_status == "not_covered":
        alts = f" Prefer: {', '.join(suggested)}." if suggested else ""
        return (
            "likely_noncovered",
            "gate_formulary",
            f"Likely non-covered on this plan.{alts}",
        )
    if critical:
        return (
            "needs_evidence",
            "gate_evidence",
            f"Do not submit yet — {len(critical)} critical deficiency(ies). {criteria_summary}.",
        )
    return (
        "ready_to_submit",
        "gate_ready",
        f"Packet is policy-complete and ready to submit. {criteria_summary}.",
    )


def _payer_decision(pharmacy, critical, coverage, criteria_summary):
    if pharmacy.formulary_status == "not_covered":
        return (
            "deny",
            "gate_formulary",
            f"Deny — not covered. {criteria_summary}.",
        )
    hard_fails = [a for a in coverage.criteria_assessment if a.status == "NOT_MET"]
    insuff = [a for a in coverage.criteria_assessment if a.status == "INSUFFICIENT"]
    if hard_fails and not insuff:
        return (
            "deny",
            "gate_3_necessity",
            f"Deny — required criteria not met. {criteria_summary}.",
        )
    if critical or insuff:
        return (
            "pend_for_review",
            "gate_3_necessity",
            f"Pend — additional documentation required. {criteria_summary}.",
        )
    return (
        "approve",
        "approved",
        f"Approve — all required criteria MET. {criteria_summary}.",
    )

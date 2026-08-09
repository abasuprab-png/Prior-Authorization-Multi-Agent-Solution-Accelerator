"""Pharmacy Benefits agent — formulary status and preferred alternatives."""

from __future__ import annotations

from app.services.glp1.models import PharmacyBenefitsResult
from app.services.glp1.policy_store import PolicyStore, get_policy_store


def run_pharmacy_benefits(
    *,
    payer_id: str,
    drug_id: str,
    indication: str,
    store: PolicyStore | None = None,
) -> PharmacyBenefitsResult:
    store = store or get_policy_store()
    payer = store.payers.get(payer_id)
    drug = store.drugs.get(drug_id)
    policy = store.find_policy(payer_id, drug_id, indication)

    checks: list[dict[str, str]] = []
    if not payer:
        return PharmacyBenefitsResult(
            payer_id=payer_id,
            drug_id=drug_id,
            indication=indication,
            formulary_status="unknown",
            checks_performed=[{
                "rule": "Payer resolution",
                "result": "fail",
                "detail": f"Unknown payer_id={payer_id}",
            }],
            error=f"Unknown payer: {payer_id}",
        )

    checks.append({
        "rule": "Payer resolution",
        "result": "pass",
        "detail": f"{payer.name} ({payer.plan_type})",
    })

    if not drug:
        return PharmacyBenefitsResult(
            payer_id=payer_id,
            drug_id=drug_id,
            indication=indication,
            formulary_status="unknown",
            checks_performed=checks + [{
                "rule": "Drug resolution",
                "result": "fail",
                "detail": f"Unknown drug_id={drug_id}",
            }],
            error=f"Unknown drug: {drug_id}",
        )

    checks.append({
        "rule": "Drug resolution",
        "result": "pass",
        "detail": f"{drug.brand_name} (RxNorm {drug.rxnorm})",
    })

    if policy is None:
        alts = store.preferred_alternatives(payer_id, indication, drug_id)
        checks.append({
            "rule": "Formulary coverage",
            "result": "fail",
            "detail": f"No active policy for {drug.brand_name} / {indication}",
        })
        return PharmacyBenefitsResult(
            payer_id=payer_id,
            drug_id=drug_id,
            indication=indication,
            policy_id=None,
            formulary_status="not_covered",
            preferred_alternatives=alts,
            benefit_path="pharmacy",
            checks_performed=checks,
        )

    status = "preferred" if policy.preferred else "non_preferred"
    alts = store.preferred_alternatives(payer_id, indication, drug_id)
    checks.append({
        "rule": "Formulary coverage",
        "result": "pass",
        "detail": f"{status} via {policy.policy_id}",
    })
    if policy.step_therapy_required:
        checks.append({
            "rule": "Step therapy flag",
            "result": "warning",
            "detail": "Step therapy required before approval",
        })

    return PharmacyBenefitsResult(
        payer_id=payer_id,
        drug_id=drug_id,
        indication=indication,
        policy_id=policy.policy_id,
        formulary_status=status,
        preferred_alternatives=alts,
        benefit_path="pharmacy",
        checks_performed=checks,
    )

"""Indication + benefit path router (preflight)."""

from __future__ import annotations

from typing import Any

from app.services.glp1.policy_store import PolicyStore, get_policy_store

# ICD-10 prefix → preferred indication signal
_INDICATION_HINTS: list[tuple[str, list[str]]] = [
    ("type2_diabetes", ["E11"]),
    ("osa", ["G47.33", "G47.3"]),
    ("cvd_risk_reduction", ["I25", "I21", "I63", "I70"]),
    ("obesity", ["E66"]),
]


def infer_indication(
    diagnosis_codes: list[str],
    explicit: str | None,
    drug_id: str | None,
    store: PolicyStore | None = None,
) -> tuple[str | None, list[str]]:
    """Return (indication, warnings)."""
    store = store or get_policy_store()
    warnings: list[str] = []

    if explicit:
        if drug_id:
            drug = store.drugs.get(drug_id)
            if drug and explicit not in drug.indications:
                warnings.append(
                    f"Indication '{explicit}' is unusual for {drug.brand_name}; "
                    f"labeled indications: {', '.join(drug.indications)}"
                )
        return explicit, warnings

    codes = [c.upper() for c in diagnosis_codes]
    for indication, prefixes in _INDICATION_HINTS:
        if any(code.startswith(p) for code in codes for p in prefixes):
            # Prefer drug-compatible indication when possible
            if drug_id:
                drug = store.drugs.get(drug_id)
                if drug and indication not in drug.indications:
                    continue
            return indication, warnings

    if drug_id:
        drug = store.drugs.get(drug_id)
        if drug and drug.indications:
            warnings.append(
                f"No indication inferred from diagnoses; defaulting is unsafe. "
                f"Supported for {drug.brand_name}: {', '.join(drug.indications)}"
            )
    return None, warnings or ["Unable to infer indication from diagnosis codes"]


def route_request(request_data: dict[str, Any], store: PolicyStore | None = None) -> dict[str, Any]:
    store = store or get_policy_store()
    drug = store.resolve_drug(
        drug_id=request_data.get("drug_id"),
        brand_name=request_data.get("drug_brand_name"),
        ndc=request_data.get("drug_ndc"),
        rxnorm=request_data.get("drug_rxnorm"),
    )
    payer = store.resolve_payer(
        request_data.get("payer_id"),
        request_data.get("insurance_id"),
    )
    drug_id = drug.drug_id if drug else request_data.get("drug_id")
    indication, warnings = infer_indication(
        request_data.get("diagnosis_codes") or [],
        request_data.get("indication"),
        drug_id,
        store,
    )

    benefit_path = "pharmacy"
    # Flag potential diabetes-coding-for-obesity misuse
    fraud_flags: list[str] = []
    if (
        drug
        and indication == "type2_diabetes"
        and "ozempic" != drug.drug_id
        and drug.drug_id in ("wegovy", "zepbound")
    ):
        fraud_flags.append(
            "Obesity-branded agent requested under type2_diabetes indication — review coding"
        )
    if indication == "type2_diabetes" and not any(
        c.upper().startswith("E11") for c in (request_data.get("diagnosis_codes") or [])
    ):
        fraud_flags.append("type2_diabetes indication without E11.x diagnosis")

    return {
        "drug_id": drug_id,
        "drug_brand_name": drug.brand_name if drug else request_data.get("drug_brand_name"),
        "drug_rxnorm": drug.rxnorm if drug else request_data.get("drug_rxnorm"),
        "payer_id": payer.payer_id if payer else request_data.get("payer_id"),
        "payer_name": payer.name if payer else None,
        "indication": indication,
        "benefit_path": benefit_path,
        "warnings": warnings,
        "fraud_flags": fraud_flags,
        "resolved": bool(drug and payer and indication),
    }

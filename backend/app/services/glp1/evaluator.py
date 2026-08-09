"""Deterministic criterion scorer against the GLP-1 Policy Graph."""

from __future__ import annotations

from typing import Any

from app.services.glp1.models import (
    CriterionScore,
    DeficiencyItem,
    DrugPolicy,
    Glp1CoverageResult,
    Glp1Evidence,
    PolicyCriterion,
    StepTrial,
)


def _normalize_comorbidity(value: str) -> str:
    return value.strip().lower().replace(" ", "_").replace("-", "_")


def _has_comorbidity(evidence: Glp1Evidence, allowed: list[str]) -> bool:
    present = {_normalize_comorbidity(c) for c in evidence.comorbidities}
    for code in evidence.diagnosis_codes:
        present.add(code.upper())
    for item in allowed:
        norm = _normalize_comorbidity(item)
        if norm in present:
            return True
        # ICD prefix match for comorbidities encoded as codes
        if any(c.upper().startswith(item.upper()) for c in evidence.diagnosis_codes):
            return True
    return False


def _score_bmi(criterion: PolicyCriterion, evidence: Glp1Evidence) -> CriterionScore:
    rules = criterion.rules
    bmi = evidence.bmi_current
    if bmi is None:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=20,
            notes="BMI not documented",
            deficiency="Document current BMI (and BMI at initiation if renewing).",
        )

    bmi_gte = float(rules.get("bmi_gte", 30))
    or_bmi = rules.get("or_bmi_gte_with_comorbidity")
    comorbidities = rules.get("qualifying_comorbidities", [])

    if bmi >= bmi_gte:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=95,
            evidence=[f"BMI {bmi} >= {bmi_gte}"],
        )

    if or_bmi is not None and bmi >= float(or_bmi) and _has_comorbidity(evidence, comorbidities):
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=90,
            evidence=[
                f"BMI {bmi} >= {or_bmi} with qualifying comorbidity",
                f"comorbidities={evidence.comorbidities}",
            ],
        )

    return CriterionScore(
        criterion_id=criterion.criterion_id,
        label=criterion.label,
        status="NOT_MET",
        confidence=90,
        evidence=[f"BMI {bmi}"],
        notes=f"Requires BMI >= {bmi_gte} (or >= {or_bmi} with comorbidity)",
        deficiency=f"BMI {bmi} does not meet threshold for this policy.",
    )


def _score_diagnosis(criterion: PolicyCriterion, evidence: Glp1Evidence) -> CriterionScore:
    prefixes = [p.upper() for p in criterion.rules.get("icd10_prefixes", [])]
    codes = [c.upper() for c in evidence.diagnosis_codes]
    if not codes:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=30,
            deficiency="Add qualifying ICD-10 diagnosis code(s).",
        )
    matched = [c for c in codes if any(c.startswith(p) for p in prefixes)]
    if matched:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=95,
            evidence=[f"Matched diagnosis codes: {', '.join(matched)}"],
        )
    return CriterionScore(
        criterion_id=criterion.criterion_id,
        label=criterion.label,
        status="NOT_MET",
        confidence=90,
        evidence=[f"Submitted: {', '.join(codes)}"],
        notes=f"Expected prefixes: {', '.join(prefixes)}",
        deficiency=f"Diagnosis codes do not match required prefixes {prefixes}.",
    )


def _score_attestation(criterion: PolicyCriterion, evidence: Glp1Evidence) -> CriterionScore:
    if evidence.lifestyle_attestation:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=90,
            evidence=["Lifestyle modification attestation present"],
        )
    return CriterionScore(
        criterion_id=criterion.criterion_id,
        label=criterion.label,
        status="INSUFFICIENT",
        confidence=80,
        deficiency="Capture lifestyle/diet/exercise counseling attestation.",
    )


def _score_lab(criterion: PolicyCriterion, evidence: Glp1Evidence) -> CriterionScore:
    a1c_gte = criterion.rules.get("a1c_gte")
    if a1c_gte is None:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=10,
            notes="Unsupported lab rule",
        )
    if evidence.a1c is None:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=25,
            deficiency=f"Document A1c (required >= {a1c_gte}).",
        )
    if evidence.a1c >= float(a1c_gte):
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=95,
            evidence=[f"A1c {evidence.a1c} >= {a1c_gte}"],
        )
    return CriterionScore(
        criterion_id=criterion.criterion_id,
        label=criterion.label,
        status="NOT_MET",
        confidence=90,
        evidence=[f"A1c {evidence.a1c}"],
        deficiency=f"A1c {evidence.a1c} below required {a1c_gte}.",
    )


def _score_comorbidity(criterion: PolicyCriterion, evidence: Glp1Evidence) -> CriterionScore:
    required_any = criterion.rules.get("required_any", [])
    if not evidence.comorbidities and not evidence.diagnosis_codes:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=25,
            deficiency=f"Document one of: {', '.join(required_any)}.",
        )
    if _has_comorbidity(evidence, required_any):
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=90,
            evidence=[f"comorbidities={evidence.comorbidities}"],
        )
    return CriterionScore(
        criterion_id=criterion.criterion_id,
        label=criterion.label,
        status="NOT_MET",
        confidence=85,
        deficiency=f"Missing required comorbidity from: {', '.join(required_any)}.",
    )


def _trial_matches(trial: StepTrial, required_agent: str, min_days: int) -> bool:
    if trial.agent.strip().lower() != required_agent.strip().lower():
        return False
    return trial.days >= min_days


def score_step_therapy(
    criterion: PolicyCriterion, evidence: Glp1Evidence
) -> CriterionScore:
    required_trials: list[dict[str, Any]] = criterion.rules.get("required_trials", [])
    satisfy = criterion.rules.get("satisfy", "any")
    if not required_trials:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=70,
            notes="No step therapy trials configured",
        )

    if not evidence.step_trials:
        agents = ", ".join(t["agent"] for t in required_trials)
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=40,
            deficiency=f"Document prior trials ({satisfy}): {agents}.",
        )

    matched: list[str] = []
    missing: list[str] = []
    for req in required_trials:
        agent = req["agent"]
        min_days = int(req.get("min_days", 0))
        if any(_trial_matches(t, agent, min_days) for t in evidence.step_trials):
            matched.append(agent)
        else:
            missing.append(f"{agent} (>={min_days}d)")

    ok = (satisfy == "any" and bool(matched)) or (satisfy == "all" and not missing)
    if ok:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="MET",
            confidence=90,
            evidence=[f"Matched trials: {', '.join(matched)}"],
        )
    if missing and not matched:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=70,
            evidence=[f"Submitted trials: {[t.agent for t in evidence.step_trials]}"],
            deficiency=f"Missing step therapy: {', '.join(missing)}.",
        )
    return CriterionScore(
        criterion_id=criterion.criterion_id,
        label=criterion.label,
        status="NOT_MET",
        confidence=85,
        evidence=[f"Matched={matched}; missing={missing}"],
        deficiency=f"Step therapy incomplete ({satisfy}): missing {', '.join(missing)}.",
    )


_SCORERS = {
    "bmi": _score_bmi,
    "diagnosis": _score_diagnosis,
    "attestation": _score_attestation,
    "lab": _score_lab,
    "comorbidity": _score_comorbidity,
    "step_therapy": score_step_therapy,
}


def score_criterion(criterion: PolicyCriterion, evidence: Glp1Evidence) -> CriterionScore:
    scorer = _SCORERS.get(criterion.type)
    if not scorer:
        return CriterionScore(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            status="INSUFFICIENT",
            confidence=10,
            notes=f"Unsupported criterion type: {criterion.type}",
        )
    return scorer(criterion, evidence)


def evaluate_request(policy: DrugPolicy, evidence: Glp1Evidence) -> Glp1CoverageResult:
    assessments: list[CriterionScore] = []
    deficiencies: list[DeficiencyItem] = []
    met: list[str] = []
    not_met: list[str] = []

    for criterion in policy.criteria:
        score = score_criterion(criterion, evidence)
        assessments.append(score)
        ref = f"{score.criterion_id}: {score.label}"
        if score.status == "MET":
            met.append(ref)
        else:
            not_met.append(ref)
            if score.deficiency:
                deficiencies.append(
                    DeficiencyItem(
                        criterion_id=score.criterion_id,
                        what=score.label,
                        critical=criterion.required,
                        request=score.deficiency,
                        will_deny_reason=(
                            f"Will deny / pend: {score.deficiency}"
                            if criterion.required
                            else score.deficiency
                        ),
                    )
                )

    return Glp1CoverageResult(
        policy_id=policy.policy_id,
        criteria_assessment=assessments,
        deficiencies=deficiencies,
        criteria_met=met,
        criteria_not_met=not_met,
        policy_references=[policy.policy_id],
    )

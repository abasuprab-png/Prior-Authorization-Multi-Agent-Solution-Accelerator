"""Step Therapy agent — evaluates prior-treatment requirements."""

from __future__ import annotations

from app.services.glp1.evaluator import score_step_therapy
from app.services.glp1.models import DrugPolicy, Glp1Evidence, StepTherapyResult


def run_step_therapy(policy: DrugPolicy | None, evidence: Glp1Evidence) -> StepTherapyResult:
    if policy is None:
        return StepTherapyResult(
            required=False,
            satisfied=True,
            status="MET",
            checks_performed=[{
                "rule": "Step therapy",
                "result": "info",
                "detail": "No policy — step therapy not evaluated",
            }],
        )

    step_criteria = [c for c in policy.criteria if c.type == "step_therapy"]
    if not step_criteria:
        return StepTherapyResult(
            required=False,
            satisfied=True,
            status="MET",
            checks_performed=[{
                "rule": "Step therapy",
                "result": "pass",
                "detail": "Policy does not require step therapy",
            }],
        )

    criterion = step_criteria[0]
    score = score_step_therapy(criterion, evidence)
    required_trials = criterion.rules.get("required_trials", [])
    matched = [
        e for e in score.evidence if e.startswith("Matched")
    ]
    missing: list[str] = []
    if score.deficiency and "Missing" in score.deficiency:
        # Parse "Missing step therapy: a, b" style notes when present
        part = score.deficiency.split(":", 1)[-1].strip().rstrip(".")
        missing = [p.strip() for p in part.split(",") if p.strip()]

    return StepTherapyResult(
        required=True,
        satisfied=score.status == "MET",
        status=score.status,
        required_trials=required_trials,
        matched_trials=matched,
        missing_trials=missing,
        deficiency=score.deficiency,
        criterion_id=criterion.criterion_id,
        checks_performed=[{
            "rule": criterion.label,
            "result": "pass" if score.status == "MET" else (
                "warning" if score.status == "INSUFFICIENT" else "fail"
            ),
            "detail": score.deficiency or "; ".join(score.evidence) or score.notes,
        }],
    )

# GLP-1 Policy Graph

Versioned criteria store: **payer × drug × indication → atomic criteria**.

## Schema

| Entity | Key fields |
|--------|------------|
| Drug | `drug_id`, brand, RxNorm, NDC prefixes, labeled indications |
| Payer | `payer_id`, plan_type, PBM |
| Policy | `policy_id`, `version`, `effective_from` / `effective_to`, `preferred`, criteria[] |
| Criterion | `criterion_id`, `type` (bmi, diagnosis, attestation, lab, comorbidity, step_therapy), `rules`, `evidence_fields` |

Seed data lives in [`backend/app/data/policy_graph/`](../../backend/app/data/policy_graph/).

## MVP coverage (3 × 3)

**Drugs:** Wegovy, Zepbound, Ozempic  
**Payers:** Acme Commercial, Northstar MA, Summit Employer

| Payer | Wegovy | Zepbound | Ozempic |
|-------|--------|----------|---------|
| Acme | obesity | obesity | T2D |
| Northstar | CVD risk | OSA | T2D |
| Summit | obesity (strict) | obesity | T2D |

## API

- `GET /api/glp1/policies` — full graph
- `GET /api/glp1/policies/{policy_id}` — single policy

## Versioning rules

1. Never mutate a published `policy_id` in place.
2. Bump `version` and set `effective_from` for changes; close prior with `effective_to`.
3. Evaluators always pick the max version effective on `as_of` date.

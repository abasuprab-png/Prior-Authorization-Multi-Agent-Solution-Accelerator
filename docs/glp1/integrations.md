# GLP-1 Integration Sequence

Ordered rollout — do not skip ahead of evidence packing.

```mermaid
flowchart LR
  FHIR[1 FHIR evidence pack]
  Review[2 GLP-1 review]
  EPA[3 ePA submit]
  Out[4 Outcomes webhook]
  FHIR --> Review --> EPA --> Out
```

## 1. FHIR evidence packer

- Module: `backend/app/services/glp1/integrations/fhir.py`
- Env: `FHIR_BASE_URL`, `FHIR_ACCESS_TOKEN`
- API: `POST /api/glp1/fhir/pack`
- Pulls BMI (LOINC 39156-5), A1c (4548-4), conditions, medication statements
- Fixture mode works without network for unit tests

## 2. GLP-1 review

- `POST /api/review` or `/api/review/stream` with `service_category=glp1`
- Deterministic Policy Graph pipeline (Pharmacy + Step + Coverage + Synthesis)
- Provider recommendations: `ready_to_submit` | `needs_evidence` | `likely_noncovered`

## 3. NCPDP / ePA submit

- Module: `backend/app/services/glp1/integrations/epa.py`
- Env: `EPA_API_URL`, `EPA_API_KEY`
- API: `POST /api/glp1/epa/submit` with `{ "request_id": "..." }`
- Blocks submit when recommendation is `needs_evidence` or `likely_noncovered`
- Dry-run returns `EPA-DRYRUN-*` tracking ids when unset

## 4. Outcomes webhook

- Module: `backend/app/services/glp1/integrations/outcomes.py`
- Env: `OUTCOMES_WEBHOOK_URL` (optional forward)
- API: `POST /api/glp1/outcomes` — `approved` | `denied` | `appealed` | `abandoned`
- Feeds the metrics learning loop (denial reason codes → policy/skill tuning)

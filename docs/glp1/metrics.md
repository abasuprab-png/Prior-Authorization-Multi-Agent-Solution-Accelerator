# GLP-1 North-Star Metrics

Instrument every review and every PBM outcome.

| Metric | Definition | Target |
|--------|------------|--------|
| First-pass clean rate | Share of reviews with `ready_to_submit`/`approve` and 0 critical deficiencies | >95% |
| Time to determination | Wall-clock ms from review start to synthesis | Minutes on green path |
| Blended cost / PA | Machine cost + estimated staff minutes × $45/hr | <$30 |
| Renewal continuity risk | Renewals that are not first-pass clean | 0 |

## APIs

- Per-review payload: `ReviewResponse.glp1_metrics`
- Aggregate: `GET /api/glp1/metrics`
- Outcomes: `POST /api/glp1/outcomes`

## Implementation

`backend/app/services/glp1/metrics.py` — in-memory for demo; production should
persist to Postgres / Application Insights custom metrics.

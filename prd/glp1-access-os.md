# GLP-1 Access OS — Product Strategy

## Job to be done

Get a clinically appropriate patient on a covered GLP-1 (or a deliberate
alternative) with the fewest days, staff minutes, and abandoned scripts —
then keep them covered at renewal.

| Job | Owner pain | Product response |
|-----|------------|------------------|
| J1 Prove eligibility once | Clinic PA staff retype EHR data; high first-pass denials | Policy-perfect evidence pack + deficiency block before submit |
| J2 Route to right coverage path | Wrong indication/benefit → auto-deny | Indication + benefit router (obesity / T2D / CVD / OSA) |
| J3 Decide / renew with audit | UM inconsistency; renewal cliffs | Gate rubric + criterion IDs + renewal watcher |

## ICP (locked)

**Primary buyer:** Provider organizations that drown in GLP-1 denials —

- Obesity telehealth / digital weight-management
- Endocrinology and bariatric programs
- Large PCP groups with central PA teams

**Secondary wedge (Phase 3):** Regional payers / TPAs that want GLP-1 spend
control without building PBM infrastructure — sell exception-queue
compression, not PBM replacement.

**Non-buyers (near term):** National PBMs with existing touchless PA
(Caremark / Optum / ESI). Do not compete as “another UM UI.”

## Pricing (locked)

| Motion | Model | Notes |
|--------|-------|-------|
| Clinic / telehealth | **$15–40 per successful authorization** (or per submission with SLA credits) | Aligns to JTBD; avoid AI seat licenses |
| Health system | Platform fee for EHR install + usage | Covers FHIR integration |
| Regional payer (later) | Seat / PMPM UM assist | Exception queue only |

## North-star metrics

| Metric | Target | Baseline to beat |
|--------|--------|------------------|
| First-pass clean submission (eligible cases) | >95% | ~30–35% class first-pass |
| Time-to-determination (green path) | Minutes | Multi-day median |
| Blended cost per PA | <$30 | $25–75+ staff time |
| Renewal continuity | Zero surprise gaps | Common 6–12 mo cliffs |

## Non-goals

- Claims adjudication
- Cash-pay / compounding marketplace
- Replacing national PBM adjudication rails
- Auto-deny without human review on payer mode

## Modes

| Mode | Recommendation vocabulary | Buyer |
|------|---------------------------|-------|
| **provider** (default) | `ready_to_submit` / `needs_evidence` / `likely_noncovered` | Clinics |
| **payer** | `approve` / `pend_for_review` / `deny` (STRICT) | Regional UM |

## Moat order

1. Versioned payer × drug Policy Graph
2. EHR + ePA integrations
3. Outcome loop (approve/deny/appeal labels)
4. Audit-grade multi-agent pipeline (this accelerator)

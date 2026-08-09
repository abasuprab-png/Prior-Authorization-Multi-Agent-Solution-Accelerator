"""North-star metrics for GLP-1 Access OS.

Tracks first-pass readiness, cycle time, cost proxies, and renewal continuity.
In-memory for the demo; production should write to Postgres / App Insights.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class MetricEvent:
    request_id: str
    event_type: str
    payload: dict[str, Any]
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class Glp1Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: list[MetricEvent] = []
        self._timings: dict[str, float] = {}

    def start_timer(self, request_id: str) -> None:
        with self._lock:
            self._timings[request_id] = time.perf_counter()

    def record_review(
        self,
        *,
        request_id: str,
        recommendation: str,
        mode: str,
        deficiency_count: int,
        critical_deficiency_count: int,
        policy_id: str | None,
        payer_id: str | None,
        drug_id: str | None,
        is_renewal: bool = False,
        machine_cost_usd: float = 0.15,
    ) -> dict[str, Any]:
        elapsed_ms = None
        with self._lock:
            start = self._timings.pop(request_id, None)
            if start is not None:
                elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

        # First-pass clean = provider ready_to_submit OR payer approve with 0 critical gaps
        first_pass_clean = recommendation in ("ready_to_submit", "approve") and critical_deficiency_count == 0

        # Blended cost proxy: machine + exception review minutes when not clean
        staff_minutes = 0.0 if first_pass_clean else 12.0 + (critical_deficiency_count * 3.0)
        staff_cost = staff_minutes * (45.0 / 60.0)  # $45/hr MA fully loaded
        blended_cost = round(machine_cost_usd + staff_cost, 2)

        payload = {
            "recommendation": recommendation,
            "mode": mode,
            "first_pass_clean": first_pass_clean,
            "time_to_determination_ms": elapsed_ms,
            "deficiency_count": deficiency_count,
            "critical_deficiency_count": critical_deficiency_count,
            "machine_cost_usd": machine_cost_usd,
            "blended_cost_usd": blended_cost,
            "policy_id": policy_id,
            "payer_id": payer_id,
            "drug_id": drug_id,
            "is_renewal": is_renewal,
            "renewal_continuity_risk": bool(is_renewal and not first_pass_clean),
        }
        event = MetricEvent(request_id=request_id, event_type="glp1_review", payload=payload)
        with self._lock:
            self._events.append(event)
        return payload

    def record_outcome(
        self,
        *,
        request_id: str,
        outcome: str,
        denial_reason_codes: list[str] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "outcome": outcome,
            "denial_reason_codes": denial_reason_codes or [],
        }
        event = MetricEvent(request_id=request_id, event_type="glp1_outcome", payload=payload)
        with self._lock:
            self._events.append(event)
        return payload

    def summary(self) -> dict[str, Any]:
        with self._lock:
            reviews = [e for e in self._events if e.event_type == "glp1_review"]
            outcomes = [e for e in self._events if e.event_type == "glp1_outcome"]

        if not reviews:
            return {
                "review_count": 0,
                "first_pass_clean_rate": None,
                "median_time_to_determination_ms": None,
                "avg_blended_cost_usd": None,
                "renewal_continuity_risk_rate": None,
                "outcome_count": len(outcomes),
            }

        clean = [r for r in reviews if r.payload.get("first_pass_clean")]
        times = sorted(
            r.payload["time_to_determination_ms"]
            for r in reviews
            if r.payload.get("time_to_determination_ms") is not None
        )
        costs = [r.payload["blended_cost_usd"] for r in reviews]
        renewals = [r for r in reviews if r.payload.get("is_renewal")]
        renewal_risk = [r for r in renewals if r.payload.get("renewal_continuity_risk")]

        median = None
        if times:
            mid = len(times) // 2
            median = times[mid] if len(times) % 2 else (times[mid - 1] + times[mid]) / 2

        return {
            "review_count": len(reviews),
            "first_pass_clean_rate": round(len(clean) / len(reviews), 3),
            "median_time_to_determination_ms": median,
            "avg_blended_cost_usd": round(sum(costs) / len(costs), 2),
            "renewal_continuity_risk_rate": (
                round(len(renewal_risk) / len(renewals), 3) if renewals else None
            ),
            "outcome_count": len(outcomes),
            "targets": {
                "first_pass_clean_rate": 0.95,
                "time_to_determination_ms_green_path": 120_000,
                "blended_cost_usd": 30.0,
                "renewal_continuity_risk_rate": 0.0,
            },
        }

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._timings.clear()


_metrics = Glp1Metrics()


def get_metrics() -> Glp1Metrics:
    return _metrics

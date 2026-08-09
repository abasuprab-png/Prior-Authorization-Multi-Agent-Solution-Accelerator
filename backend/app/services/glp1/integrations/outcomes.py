"""Outcomes webhook — capture PBM approve/deny/appeal labels for the learning loop."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

import httpx

from app.services.glp1.metrics import get_metrics

logger = logging.getLogger(__name__)


class OutcomesWebhook:
    def __init__(self, forward_url: str | None = None) -> None:
        self.forward_url = (forward_url or os.getenv("OUTCOMES_WEBHOOK_URL", "")).rstrip("/")
        self._store: list[dict[str, Any]] = []

    def ingest(
        self,
        *,
        request_id: str,
        outcome: str,
        denial_reason_codes: list[str] | None = None,
        payer_tracking_id: str | None = None,
        raw: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        record = {
            "request_id": request_id,
            "outcome": outcome,
            "denial_reason_codes": denial_reason_codes or [],
            "payer_tracking_id": payer_tracking_id,
            "received_at": datetime.now(timezone.utc).isoformat(),
            "raw": raw or {},
        }
        self._store.append(record)
        get_metrics().record_outcome(
            request_id=request_id,
            outcome=outcome,
            denial_reason_codes=denial_reason_codes,
        )
        logger.info(
            "Outcome ingested request_id=%s outcome=%s reasons=%s",
            request_id,
            outcome,
            denial_reason_codes,
        )
        return record

    async def forward(self, record: dict[str, Any]) -> dict[str, Any]:
        if not self.forward_url:
            return {"forwarded": False, "reason": "OUTCOMES_WEBHOOK_URL not set"}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(self.forward_url, json=record)
            resp.raise_for_status()
        return {"forwarded": True, "status_code": resp.status_code}

    def list_outcomes(self, request_id: str | None = None) -> list[dict[str, Any]]:
        if request_id is None:
            return list(self._store)
        return [r for r in self._store if r["request_id"] == request_id]


_webhook: OutcomesWebhook | None = None


def get_outcomes_webhook() -> OutcomesWebhook:
    global _webhook
    if _webhook is None:
        _webhook = OutcomesWebhook()
    return _webhook

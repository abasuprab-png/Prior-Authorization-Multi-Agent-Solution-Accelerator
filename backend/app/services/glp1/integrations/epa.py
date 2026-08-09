"""NCPDP SCRIPT / ePA submission client (Phase 2 integration).

Sequence: build packet → submit via aggregator or SCRIPT → poll status.
When EPA_API_URL is unset, dry-run returns a simulated tracking id.
"""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class EpaClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = (base_url or os.getenv("EPA_API_URL", "")).rstrip("/")
        self.api_key = api_key or os.getenv("EPA_API_KEY", "")

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def build_packet(self, request_data: dict[str, Any], synthesis: dict[str, Any]) -> dict[str, Any]:
        """Assemble an ePA submission payload from review artifacts."""
        return {
            "transaction_type": "PAInitiationRequest",
            "standard": "NCPDP_SCRIPT",
            "patient": {
                "name": request_data.get("patient_name"),
                "dob": request_data.get("patient_dob"),
                "member_id": request_data.get("insurance_id"),
            },
            "prescriber": {"npi": request_data.get("provider_npi")},
            "medication": {
                "drug_id": request_data.get("drug_id"),
                "brand_name": request_data.get("drug_brand_name"),
                "ndc": request_data.get("drug_ndc"),
                "rxnorm": request_data.get("drug_rxnorm"),
                "indication": request_data.get("indication"),
            },
            "diagnosis_codes": request_data.get("diagnosis_codes", []),
            "clinical": {
                "bmi_current": request_data.get("bmi_current"),
                "a1c": request_data.get("a1c"),
                "comorbidities": request_data.get("comorbidities", []),
                "lifestyle_attestation": request_data.get("lifestyle_attestation"),
                "step_trials": request_data.get("step_trials", []),
                "notes": request_data.get("clinical_notes"),
            },
            "policy_references": synthesis.get("policy_references", []),
            "criterion_ids": (
                (synthesis.get("synthesis_audit_trail") or {}).get("criterion_ids") or []
            ),
            "recommendation": synthesis.get("recommendation"),
            "deficiencies": [
                d if isinstance(d, dict) else d.model_dump()
                for d in (synthesis.get("deficiencies") or [])
            ],
        }

    async def submit(self, packet: dict[str, Any]) -> dict[str, Any]:
        if synthesis_blocks_submit(packet):
            return {
                "status": "blocked",
                "reason": "Packet has critical deficiencies — fix before ePA submit",
                "tracking_id": None,
            }

        if not self.configured:
            tracking_id = f"EPA-DRYRUN-{uuid.uuid4().hex[:10].upper()}"
            logger.info("ePA dry-run submit tracking_id=%s", tracking_id)
            return {
                "status": "accepted_dry_run",
                "tracking_id": tracking_id,
                "channel": "dry_run",
                "packet_preview": {
                    "drug": packet.get("medication"),
                    "criterion_ids": packet.get("criterion_ids"),
                },
            }

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{self.base_url}/epa/submit",
                json=packet,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
        return {
            "status": data.get("status", "accepted"),
            "tracking_id": data.get("tracking_id"),
            "channel": "epa_api",
            "raw": data,
        }


def synthesis_blocks_submit(packet: dict[str, Any]) -> bool:
    rec = packet.get("recommendation")
    if rec in ("needs_evidence", "likely_noncovered"):
        return True
    for d in packet.get("deficiencies") or []:
        if isinstance(d, dict) and d.get("critical"):
            # Allow submit only when recommendation is ready/approve
            if rec not in ("ready_to_submit", "approve"):
                return True
    return False


_client: EpaClient | None = None


def get_epa_client() -> EpaClient:
    global _client
    if _client is None:
        _client = EpaClient()
    return _client

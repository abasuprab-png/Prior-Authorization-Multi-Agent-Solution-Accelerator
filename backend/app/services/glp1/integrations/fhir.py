"""FHIR R4 evidence packer (Phase 2 integration).

Pulls BMI, A1c, conditions, and medication statements into Glp1Evidence.
When FHIR_BASE_URL is unset, operates in dry-run / fixture mode.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from app.services.glp1.models import Glp1Evidence, StepTrial

logger = logging.getLogger(__name__)


class FhirEvidencePacker:
    def __init__(self, base_url: str | None = None, token: str | None = None) -> None:
        self.base_url = (base_url or os.getenv("FHIR_BASE_URL", "")).rstrip("/")
        self.token = token or os.getenv("FHIR_ACCESS_TOKEN", "")

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/fhir+json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def fetch_patient_evidence(self, patient_id: str) -> Glp1Evidence:
        if not self.configured:
            logger.info("FHIR not configured — returning empty evidence pack")
            return Glp1Evidence()

        async with httpx.AsyncClient(timeout=30.0) as client:
            obs = await client.get(
                f"{self.base_url}/Observation",
                params={"patient": patient_id, "category": "vital-signs,laboratory"},
                headers=self._headers(),
            )
            obs.raise_for_status()
            conditions = await client.get(
                f"{self.base_url}/Condition",
                params={"patient": patient_id},
                headers=self._headers(),
            )
            conditions.raise_for_status()
            meds = await client.get(
                f"{self.base_url}/MedicationStatement",
                params={"patient": patient_id},
                headers=self._headers(),
            )
            meds.raise_for_status()

        return self._parse_bundles(obs.json(), conditions.json(), meds.json())

    def pack_from_resources(
        self,
        observations: list[dict[str, Any]],
        conditions: list[dict[str, Any]],
        medications: list[dict[str, Any]],
    ) -> Glp1Evidence:
        """Synchronous helper for unit tests / fixtures (no network)."""
        return self._parse_resource_lists(observations, conditions, medications)

    def _parse_bundles(
        self,
        obs_bundle: dict[str, Any],
        cond_bundle: dict[str, Any],
        med_bundle: dict[str, Any],
    ) -> Glp1Evidence:
        def entries(bundle: dict[str, Any]) -> list[dict[str, Any]]:
            return [e.get("resource", {}) for e in bundle.get("entry", [])]

        return self._parse_resource_lists(
            entries(obs_bundle), entries(cond_bundle), entries(med_bundle)
        )

    def _parse_resource_lists(
        self,
        observations: list[dict[str, Any]],
        conditions: list[dict[str, Any]],
        medications: list[dict[str, Any]],
    ) -> Glp1Evidence:
        bmi = None
        a1c = None
        for obs in observations:
            coding = (obs.get("code") or {}).get("coding") or []
            codes = {c.get("code") for c in coding}
            value = (obs.get("valueQuantity") or {}).get("value")
            if value is None:
                continue
            # LOINC 39156-5 BMI; 4548-4 A1c
            if "39156-5" in codes or any("bmi" in (c.get("display") or "").lower() for c in coding):
                bmi = float(value)
            if "4548-4" in codes or any("a1c" in (c.get("display") or "").lower() for c in coding):
                a1c = float(value)

        comorbidities: list[str] = []
        diagnosis_codes: list[str] = []
        for cond in conditions:
            coding = (cond.get("code") or {}).get("coding") or []
            for c in coding:
                if c.get("system", "").endswith("icd-10-cm") or "icd-10" in c.get("system", ""):
                    if c.get("code"):
                        diagnosis_codes.append(c["code"])
                display = (c.get("display") or "").lower()
                if "hypertens" in display:
                    comorbidities.append("hypertension")
                if "sleep apnea" in display or "osa" in display:
                    comorbidities.append("sleep_apnea")
                if "diabetes" in display:
                    comorbidities.append("type2_diabetes")
                if "hyperlipid" in display or "dyslipid" in display:
                    comorbidities.append("dyslipidemia")

        trials: list[StepTrial] = []
        for med in medications:
            text = ((med.get("medicationCodeableConcept") or {}).get("text") or "").lower()
            for agent in ("phentermine", "orlistat", "metformin", "wegovy", "ozempic", "zepbound"):
                if agent in text:
                    trials.append(StepTrial(agent=agent, days=90, outcome="from_fhir"))

        return Glp1Evidence(
            bmi_current=bmi,
            a1c=a1c,
            comorbidities=list(dict.fromkeys(comorbidities)),
            diagnosis_codes=list(dict.fromkeys(diagnosis_codes)),
            step_trials=trials,
            lifestyle_attestation=False,
        )


_packer: FhirEvidencePacker | None = None


def get_fhir_packer() -> FhirEvidencePacker:
    global _packer
    if _packer is None:
        _packer = FhirEvidencePacker()
    return _packer

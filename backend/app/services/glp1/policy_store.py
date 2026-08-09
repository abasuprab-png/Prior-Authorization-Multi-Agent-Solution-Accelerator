"""Load and query the versioned GLP-1 Policy Graph from JSON seed files."""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from app.services.glp1.models import DrugCatalogEntry, DrugPolicy, PayerCatalogEntry

_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "policy_graph"


class PolicyStore:
    """In-memory Policy Graph with effective-dated lookups."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or _DATA_DIR
        self.drugs: dict[str, DrugCatalogEntry] = {}
        self.payers: dict[str, PayerCatalogEntry] = {}
        self.policies: list[DrugPolicy] = []
        self._load()

    def _load(self) -> None:
        drugs_raw = json.loads((self.data_dir / "drugs.json").read_text())
        payers_raw = json.loads((self.data_dir / "payers.json").read_text())
        policies_raw = json.loads((self.data_dir / "policies.json").read_text())

        self.drugs = {
            d["drug_id"]: DrugCatalogEntry.model_validate(d) for d in drugs_raw["drugs"]
        }
        self.payers = {
            p["payer_id"]: PayerCatalogEntry.model_validate(p)
            for p in payers_raw["payers"]
        }
        self.policies = [
            DrugPolicy.model_validate(p) for p in policies_raw["policies"]
        ]

    def resolve_drug(
        self,
        drug_id: str | None = None,
        brand_name: str | None = None,
        ndc: str | None = None,
        rxnorm: str | None = None,
    ) -> DrugCatalogEntry | None:
        if drug_id and drug_id in self.drugs:
            return self.drugs[drug_id]
        if brand_name:
            key = brand_name.strip().lower()
            for drug in self.drugs.values():
                if drug.brand_name.lower() == key or drug.generic_name.lower() == key:
                    return drug
        if rxnorm:
            for drug in self.drugs.values():
                if drug.rxnorm == rxnorm:
                    return drug
        if ndc:
            ndc_norm = ndc.replace("-", "")
            for drug in self.drugs.values():
                for prefix in drug.ndc_prefixes:
                    if ndc_norm.startswith(prefix.replace("-", "")):
                        return drug
        return None

    def resolve_payer(self, payer_id: str | None, insurance_id: str | None = None) -> PayerCatalogEntry | None:
        if payer_id and payer_id in self.payers:
            return self.payers[payer_id]
        if insurance_id:
            upper = insurance_id.upper()
            if upper.startswith("ACME"):
                return self.payers.get("acme_commercial")
            if upper.startswith("NSMA") or upper.startswith("NORTH"):
                return self.payers.get("northstar_ma")
            if upper.startswith("SUMMIT") or upper.startswith("SMT"):
                return self.payers.get("summit_employer")
        return None

    def find_policy(
        self,
        payer_id: str,
        drug_id: str,
        indication: str,
        as_of: date | None = None,
    ) -> DrugPolicy | None:
        as_of = as_of or date.today()
        candidates = [
            p
            for p in self.policies
            if p.payer_id == payer_id
            and p.drug_id == drug_id
            and p.indication == indication
            and p.effective_from <= as_of
            and (p.effective_to is None or p.effective_to >= as_of)
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.version)

    def preferred_alternatives(
        self, payer_id: str, indication: str, exclude_drug_id: str
    ) -> list[str]:
        alts: list[str] = []
        for policy in self.policies:
            if (
                policy.payer_id == payer_id
                and policy.indication == indication
                and policy.preferred
                and policy.drug_id != exclude_drug_id
            ):
                drug = self.drugs.get(policy.drug_id)
                if drug:
                    alts.append(drug.brand_name)
        return sorted(set(alts))

    def list_policies(self) -> list[DrugPolicy]:
        return list(self.policies)


@lru_cache(maxsize=1)
def get_policy_store() -> PolicyStore:
    return PolicyStore()

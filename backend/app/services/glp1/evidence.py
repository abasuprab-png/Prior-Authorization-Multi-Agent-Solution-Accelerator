"""Build Glp1Evidence from structured request fields and clinical notes."""

from __future__ import annotations

import re
from typing import Any

from app.services.glp1.models import Glp1Evidence, StepTrial

_BMI_RE = re.compile(r"\bBMI\s*[:=]?\s*(\d{2}(?:\.\d+)?)", re.IGNORECASE)
_A1C_RE = re.compile(r"\bA1[cC]\s*[:=]?\s*(\d(?:\.\d+)?)\s*%?", re.IGNORECASE)

_COMORBIDITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("hypertension", re.compile(r"\b(hypertension|HTN)\b", re.I)),
    ("dyslipidemia", re.compile(r"\b(dyslipidemia|hyperlipidemia|HLD)\b", re.I)),
    ("sleep_apnea", re.compile(r"\b(sleep\s*apnea|OSA)\b", re.I)),
    ("type2_diabetes", re.compile(r"\b(type\s*2\s*diabetes|T2DM|NIDDM)\b", re.I)),
    ("cardiovascular_disease", re.compile(r"\b(cardiovascular disease|CAD|ASCVD)\b", re.I)),
    ("myocardial_infarction", re.compile(r"\b(myocardial infarction|MI|STEMI|NSTEMI)\b", re.I)),
    ("stroke", re.compile(r"\b(stroke|CVA)\b", re.I)),
]

_STEP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("phentermine", re.compile(r"phentermine[^\n.]{0,40}?(\d+)\s*(?:day|days|wk|week|weeks|mo|month|months)", re.I)),
    ("orlistat", re.compile(r"orlistat[^\n.]{0,40}?(\d+)\s*(?:day|days|wk|week|weeks|mo|month|months)", re.I)),
    ("metformin", re.compile(r"metformin[^\n.]{0,40}?(\d+)\s*(?:day|days|wk|week|weeks|mo|month|months)", re.I)),
    ("wegovy", re.compile(r"wegovy[^\n.]{0,40}?(\d+)\s*(?:day|days|wk|week|weeks|mo|month|months)", re.I)),
]


def _to_days(value: int, unit_hint: str) -> int:
    unit = unit_hint.lower()
    if "mo" in unit or "month" in unit:
        return value * 30
    if "wk" in unit or "week" in unit:
        return value * 7
    return value


def extract_from_notes(notes: str) -> Glp1Evidence:
    comorbidities = [name for name, pat in _COMORBIDITY_PATTERNS if pat.search(notes)]
    bmi = None
    m = _BMI_RE.search(notes)
    if m:
        bmi = float(m.group(1))
    a1c = None
    m = _A1C_RE.search(notes)
    if m:
        a1c = float(m.group(1))

    lifestyle = bool(
        re.search(r"lifestyle|diet\s*(and|&)\s*exercise|counsel(ed|ing)", notes, re.I)
    )

    trials: list[StepTrial] = []
    for agent, pat in _STEP_PATTERNS:
        m = pat.search(notes)
        if m:
            raw = int(m.group(1))
            # Look at surrounding text for unit
            span = notes[m.start() : m.end()]
            days = _to_days(raw, span)
            trials.append(StepTrial(agent=agent, days=days, outcome="inadequate_response"))
        elif re.search(rf"\b{agent}\b", notes, re.I):
            # Mentioned without duration — record 0 days (insufficient)
            trials.append(StepTrial(agent=agent, days=0))

    return Glp1Evidence(
        bmi_current=bmi,
        comorbidities=comorbidities,
        a1c=a1c,
        lifestyle_attestation=lifestyle,
        step_trials=trials,
    )


def build_evidence(request_data: dict[str, Any]) -> Glp1Evidence:
    """Merge structured request fields with note-extracted evidence."""
    from_notes = extract_from_notes(request_data.get("clinical_notes") or "")

    structured_trials = [
        StepTrial.model_validate(t) if not isinstance(t, StepTrial) else t
        for t in (request_data.get("step_trials") or [])
    ]

    comorbidities = list(dict.fromkeys(
        list(request_data.get("comorbidities") or []) + from_notes.comorbidities
    ))

    # Prefer structured trials; fall back to notes
    trials = structured_trials or from_notes.step_trials

    lifestyle = bool(request_data.get("lifestyle_attestation")) or from_notes.lifestyle_attestation

    bmi_current = request_data.get("bmi_current")
    if bmi_current is None:
        bmi_current = from_notes.bmi_current

    a1c = request_data.get("a1c")
    if a1c is None:
        a1c = from_notes.a1c

    return Glp1Evidence(
        bmi_current=float(bmi_current) if bmi_current is not None else None,
        bmi_at_initiation=(
            float(request_data["bmi_at_initiation"])
            if request_data.get("bmi_at_initiation") is not None
            else None
        ),
        comorbidities=comorbidities,
        a1c=float(a1c) if a1c is not None else None,
        lifestyle_attestation=lifestyle,
        step_trials=trials,
        diagnosis_codes=list(request_data.get("diagnosis_codes") or []),
        height_cm=request_data.get("height_cm"),
        weight_kg=request_data.get("weight_kg"),
    )

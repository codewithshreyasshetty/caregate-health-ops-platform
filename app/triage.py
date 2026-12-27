"""Emergency-department triage queue ordering and SLA breach detection.

Priority combines clinical severity (1 = minor … 5 = critical), waiting
time (so nobody starves), and vulnerability flags (elderly / infant).
SLA targets are the maximum minutes each severity should wait.
"""
from __future__ import annotations

from dataclasses import dataclass

SLA_MINUTES = {5: 0, 4: 15, 3: 60, 2: 120, 1: 240}


@dataclass
class TriageCase:
    patient_id: str
    severity: int            # 1..5
    waited_minutes: int
    age: int
    chief_complaint: str = ""

    def __post_init__(self):
        if self.severity not in SLA_MINUTES:
            raise ValueError("severity must be 1..5")


def priority_score(case: TriageCase) -> float:
    score = case.severity * 100.0
    score += min(case.waited_minutes, 240) * 0.5   # aging, capped
    if case.age >= 75 or case.age <= 2:
        score += 25.0                               # vulnerability bump
    # Breaching SLA escalates hard so overdue cases surface.
    if case.waited_minutes > SLA_MINUTES[case.severity]:
        score += 150.0
    return round(score, 2)


def order_queue(cases) -> list:
    return sorted(cases, key=lambda c: (-priority_score(c), c.patient_id))


def sla_breaches(cases) -> list:
    return [c for c in cases
            if c.waited_minutes > SLA_MINUTES[c.severity]]

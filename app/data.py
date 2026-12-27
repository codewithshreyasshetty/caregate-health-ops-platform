"""Seeded synthetic hospital data. Every person here is invented."""
from __future__ import annotations

import random

from .access import Patient, User
from .scheduling import Doctor

_FIRST = ["Aarav", "Meera", "Kiran", "Divya", "Rohan", "Ananya", "Vikram",
          "Priya", "Arjun", "Sneha", "Rahul", "Kavya", "Nikhil", "Ishita",
          "Manoj", "Rekha", "Sanjay", "Pooja", "Varun", "Lakshmi"]
_LAST = ["Sharma", "Iyer", "Patel", "Reddy", "Nair", "Gupta", "Rao",
         "Kulkarni", "Menon", "Das"]
_CONDITIONS = ["cardiology", "diabetes", "orthopedics", "respiratory",
               "neurology", "general"]
_DIAGNOSES = {
    "cardiology": "Hypertension, stage 1",
    "diabetes": "Type 2 diabetes, controlled",
    "orthopedics": "Knee osteoarthritis",
    "respiratory": "Mild asthma",
    "neurology": "Migraine, episodic",
    "general": "Annual health check",
}
_ZIPS = ["560010", "560001", "560034", "400001", "400050", "110001"]


def make_staff() -> list[User]:
    return [
        User("DOC-1", "doctor", "cardiology"),
        User("DOC-2", "doctor", "general"),
        User("NUR-1", "nurse", "cardiology"),
        User("REC-1", "receptionist", "front-desk"),
        User("ADM-1", "admin", "operations"),
        User("AUD-1", "auditor", "compliance"),
    ]


def make_doctors() -> list[Doctor]:
    return [Doctor("DOC-1", "cardiology"), Doctor("DOC-2", "general"),
            Doctor("DOC-3", "orthopedics", 10 * 60, 18 * 60, 20)]


def make_patients(n: int = 120, seed: int = 42) -> list[Patient]:
    rng = random.Random(seed)
    patients = []
    for i in range(n):
        condition = rng.choice(_CONDITIONS)
        care_team = {"DOC-1", "NUR-1"} if condition == "cardiology" \
            else {"DOC-2"}
        patients.append(Patient(
            id=f"PAT-{i + 1:04d}",
            name=f"{rng.choice(_FIRST)} {rng.choice(_LAST)}",
            phone=f"+91-98{rng.randint(10000000, 99999999)}",
            email=f"patient{i + 1}@example.invalid",
            national_id=f"{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}"
                        f"-{rng.randint(1000, 9999)}",
            birth_year=rng.randint(1940, 2020),
            zip_code=rng.choice(_ZIPS),
            condition_group=condition,
            diagnosis=_DIAGNOSES[condition],
            care_team=set(care_team),
            consents={
                "records": rng.random() > 0.08,     # ~8% revoked
                "billing": rng.random() > 0.15,
                "research": rng.random() > 0.45,    # ~55% opt in
            },
        ))
    return patients

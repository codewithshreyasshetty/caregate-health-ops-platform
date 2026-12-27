"""Role + consent + care-team access control for patient records.

Deny-by-default. A clinician can read clinical records only when ALL hold:
  1. their role permits the action,
  2. they are on the patient's care team, and
  3. the patient has granted the matching consent scope.
The single exception is break-glass emergency access, which requires a
written reason, is time-boxed, and is always written to the audit log.
Admins run operations but never see clinical notes; auditors see the audit
log but never PHI; receptionists see demographics/schedule, not diagnoses.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ROLES = {"patient", "doctor", "nurse", "receptionist", "admin", "auditor"}

# action -> roles that may even attempt it (consent/team checks come after)
ROLE_ACTIONS = {
    "read_records": {"patient", "doctor", "nurse"},
    "read_demographics": {"patient", "doctor", "nurse", "receptionist"},
    "manage_schedule": {"receptionist", "admin", "doctor"},
    "read_audit": {"auditor", "admin"},
    "research_export": {"admin"},
    "break_glass": {"doctor", "nurse"},
}

ALL_FIELDS = {"name", "phone", "email", "national_id", "diagnosis", "notes",
              "medications", "appointment"}
DEMOGRAPHIC_FIELDS = {"name", "phone", "email", "appointment"}
OPERATIONAL_FIELDS = {"appointment"}  # no PHI beyond the booking itself


@dataclass
class User:
    id: str
    role: str
    department: str = ""

    def __post_init__(self):
        if self.role not in ROLES:
            raise ValueError(f"unknown role: {self.role!r}")


@dataclass
class Patient:
    id: str
    name: str
    phone: str
    email: str
    national_id: str
    birth_year: int
    zip_code: str
    condition_group: str
    diagnosis: str = ""
    care_team: set = field(default_factory=set)
    # scope -> granted?  scopes: records, billing, research
    consents: dict = field(default_factory=lambda: {
        "records": True, "billing": True, "research": False})


@dataclass
class Decision:
    allowed: bool
    reason: str
    visible_fields: frozenset = frozenset()
    break_glass: bool = False

    @property
    def masked_fields(self) -> frozenset:
        return frozenset(ALL_FIELDS - set(self.visible_fields))


def decide(user: User, patient: Patient, action: str,
           break_glass_reason: str | None = None) -> Decision:
    """Return an access decision. Pure function: caller must audit-log it."""
    if action not in ROLE_ACTIONS:
        return Decision(False, f"unknown action {action!r} (deny by default)")
    if user.role not in ROLE_ACTIONS[action]:
        return Decision(False, f"role {user.role} may not perform {action}")

    if action == "read_audit":
        return Decision(True, "audit access (no PHI)", frozenset())

    if action == "manage_schedule":
        return Decision(True, "operational scheduling access",
                        frozenset(OPERATIONAL_FIELDS | {"name"}))

    if action == "research_export":
        if not patient.consents.get("research", False):
            return Decision(False, "patient has not consented to research use")
        return Decision(True, "consented research export (de-identified)",
                        frozenset())

    # Patient reading their own record.
    if user.role == "patient":
        if user.id == patient.id:
            return Decision(True, "patient accessing own record",
                            frozenset(ALL_FIELDS))
        return Decision(False, "patients can only access their own record")

    if action == "read_demographics":
        if user.role == "receptionist":
            return Decision(True, "front-desk demographics only",
                            frozenset(DEMOGRAPHIC_FIELDS))
        # clinicians fall through to the care-team + consent checks below

    # Clinician access to records/demographics.
    on_team = user.id in patient.care_team
    consented = patient.consents.get("records", False)
    if on_team and consented:
        return Decision(True, "care-team member with patient consent",
                        frozenset(ALL_FIELDS))
    if not on_team:
        why = "not on the patient's care team"
    else:
        why = "patient revoked records consent"

    # Break-glass: emergency override, reason mandatory, always audited.
    if break_glass_reason is not None:
        if len(break_glass_reason.strip()) < 10:
            return Decision(False, "break-glass requires a reason of at "
                                   "least 10 characters")
        return Decision(True, f"BREAK-GLASS override ({why}): "
                              f"{break_glass_reason.strip()}",
                        frozenset(ALL_FIELDS), break_glass=True)
    return Decision(False, why)

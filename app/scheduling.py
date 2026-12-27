"""Conflict-free appointment scheduling with waitlist promotion.

Times are integer minutes since a fixed epoch day, which keeps overlap
arithmetic exact and testable. Booking enforces: doctor working hours,
no overlapping appointments for the doctor, and no overlapping
appointments for the patient. Cancelling promotes the first waitlisted
patient whose requested window fits the freed slot.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


class BookingError(Exception):
    pass


@dataclass
class Doctor:
    id: str
    specialty: str
    day_start_min: int = 9 * 60    # 09:00
    day_end_min: int = 17 * 60     # 17:00
    slot_minutes: int = 30


@dataclass
class Appointment:
    id: str
    patient_id: str
    doctor_id: str
    start: int          # minutes since epoch day 00:00
    duration: int = 30
    status: str = "booked"   # booked | cancelled | completed | no_show

    @property
    def end(self) -> int:
        return self.start + self.duration

    def overlaps(self, start: int, end: int) -> bool:
        return self.status == "booked" and start < self.end and self.start < end


@dataclass
class WaitlistEntry:
    patient_id: str
    doctor_id: str
    earliest: int
    latest: int
    duration: int = 30


@dataclass
class Scheduler:
    doctors: dict = field(default_factory=dict)
    appointments: list = field(default_factory=list)
    waitlist: list = field(default_factory=list)
    _seq: int = 0

    def add_doctor(self, doctor: Doctor) -> None:
        self.doctors[doctor.id] = doctor

    def _check(self, patient_id: str, doctor: Doctor, start: int,
               duration: int) -> None:
        minute_of_day = start % (24 * 60)
        if minute_of_day < doctor.day_start_min or \
                minute_of_day + duration > doctor.day_end_min:
            raise BookingError("outside doctor working hours")
        end = start + duration
        for appt in self.appointments:
            if appt.doctor_id == doctor.id and appt.overlaps(start, end):
                raise BookingError(f"doctor {doctor.id} already booked then")
            if appt.patient_id == patient_id and appt.overlaps(start, end):
                raise BookingError(f"patient {patient_id} already booked then")

    def book(self, patient_id: str, doctor_id: str, start: int,
             duration: int | None = None) -> Appointment:
        doctor = self.doctors[doctor_id]
        duration = duration or doctor.slot_minutes
        self._check(patient_id, doctor, start, duration)
        self._seq += 1
        appt = Appointment(f"APT-{self._seq:04d}", patient_id, doctor_id,
                           start, duration)
        self.appointments.append(appt)
        return appt

    def join_waitlist(self, entry: WaitlistEntry) -> None:
        self.waitlist.append(entry)

    def cancel(self, appointment_id: str) -> Appointment | None:
        """Cancel and promote the first fitting waitlist entry, if any."""
        target = next((a for a in self.appointments
                       if a.id == appointment_id), None)
        if target is None or target.status != "booked":
            raise BookingError(f"cannot cancel {appointment_id}")
        target.status = "cancelled"
        for entry in list(self.waitlist):
            if entry.doctor_id != target.doctor_id:
                continue
            if not (entry.earliest <= target.start <= entry.latest):
                continue
            if entry.duration > target.duration:
                continue
            try:
                promoted = self.book(entry.patient_id, entry.doctor_id,
                                     target.start, entry.duration)
            except BookingError:
                continue
            self.waitlist.remove(entry)
            return promoted
        return None

    def utilization(self, doctor_id: str, day: int = 0) -> float:
        doctor = self.doctors[doctor_id]
        booked = sum(a.duration for a in self.appointments
                     if a.doctor_id == doctor_id and a.status == "booked"
                     and day * 1440 <= a.start < (day + 1) * 1440)
        capacity = doctor.day_end_min - doctor.day_start_min
        return round(booked / capacity, 4) if capacity else 0.0


def no_show_risk(prior_no_shows: int, lead_days: int, distance_km: float,
                 reminder_sent: bool) -> float:
    """Logistic no-show risk in [0, 1] from operational features only.

    Coefficients are illustrative, fitted by hand on synthetic data — the
    point is the shape of the feature pipeline, not a clinical claim.
    """
    z = (-2.2 + 0.85 * prior_no_shows + 0.06 * lead_days
         + 0.03 * distance_km - (0.9 if reminder_sent else 0.0))
    return round(1.0 / (1.0 + math.exp(-z)), 4)

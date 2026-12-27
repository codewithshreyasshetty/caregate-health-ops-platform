"""CareGate end-to-end demo on synthetic data. Writes metrics.json.

Run:  python3 demo.py
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

from app.access import User, decide
from app.audit import AuditLog
from app.data import make_doctors, make_patients, make_staff
from app.deidentify import research_export
from app.scheduling import BookingError, Scheduler, WaitlistEntry, no_show_risk
from app.triage import TriageCase, order_queue, sla_breaches

ROOT = Path(__file__).resolve().parent


def main() -> dict:
    rng = random.Random(20261227)
    patients = make_patients(400, seed=42)
    staff = {u.id: u for u in make_staff()}
    audit = AuditLog()
    ts = lambda i: f"2026-12-27T{9 + i // 3600:02d}:{(i // 60) % 60:02d}:{i % 60:02d}"

    # 1) Access-control sweep: every staff role tries to read every record.
    allowed = denied = break_glass = 0
    i = 0
    for user in staff.values():
        for p in patients:
            d = decide(user, p, "read_records")
            audit.append(user.id, "read_records", p.id, d.allowed, d.reason,
                         ts(i))
            i += 1
            allowed += d.allowed
            denied += not d.allowed
    # 2) Emergency break-glass events (unconscious patient, other doctor).
    for p in patients[:6]:
        d = decide(User("DOC-9", "doctor"), p, "read_records",
                   break_glass_reason="Unconscious in ER, need medication list")
        audit.append("DOC-9", "read_records", p.id, d.allowed, d.reason,
                     ts(i), break_glass=d.break_glass)
        i += 1
        break_glass += d.break_glass
    ok, bad = audit.verify()

    # 3) Scheduling day: fill three doctors, count prevented double-bookings.
    sched = Scheduler()
    for doc in make_doctors():
        sched.add_doctor(doc)
    booked = conflicts_prevented = 0
    attempts = []
    for p in patients[:180]:
        doc_id = rng.choice(["DOC-1", "DOC-2", "DOC-3"])
        start = rng.randrange(9 * 60, 17 * 60, 10)
        attempts.append((p.id, doc_id, start))
    for pid, doc_id, start in attempts:
        try:
            sched.book(pid, doc_id, start)
            booked += 1
        except BookingError:
            conflicts_prevented += 1
    # Waitlist promotion after cancellations.
    for j, p in enumerate(patients[180:195]):
        sched.join_waitlist(WaitlistEntry(p.id, "DOC-1", 9 * 60, 17 * 60))
    promotions = 0
    for appt in [a for a in sched.appointments
                 if a.doctor_id == "DOC-1" and a.status == "booked"][:5]:
        if sched.cancel(appt.id):
            promotions += 1

    # 4) No-show risk spread.
    risks = [no_show_risk(rng.randint(0, 3), rng.randint(0, 30),
                          rng.uniform(0, 40), rng.random() > 0.3)
             for _ in patients]
    high_risk = sum(r > 0.5 for r in risks)

    # 5) De-identified research export.
    rows, export_stats = research_export(patients, k=5)

    # 6) Triage queue.
    cases = [TriageCase(p.id, rng.randint(1, 5), rng.randint(0, 200),
                        2026 - p.birth_year) for p in patients[:40]]
    queue = order_queue(cases)
    breaches = sla_breaches(cases)

    # 7) Access-decision throughput.
    t0 = time.perf_counter()
    for _ in range(20000):
        decide(staff["DOC-1"], patients[0], "read_records")
    decisions_per_sec = int(20000 / (time.perf_counter() - t0))

    metrics = {
        "synthetic_patients": len(patients),
        "access_attempts": allowed + denied,
        "access_allowed": allowed,
        "access_denied": denied,
        "break_glass_events": break_glass,
        "audit_entries": len(audit.entries),
        "audit_chain_valid": ok,
        "appointments_booked": booked,
        "double_bookings_prevented": conflicts_prevented,
        "waitlist_promotions": promotions,
        "doctor_utilization": {d: sched.utilization(d)
                               for d in ("DOC-1", "DOC-2", "DOC-3")},
        "high_no_show_risk_patients": high_risk,
        "research_export": export_stats,
        "triage_cases": len(cases),
        "triage_sla_breaches": len(breaches),
        "triage_first_patient": queue[0].patient_id,
        "access_decisions_per_second": decisions_per_sec,
    }
    (ROOT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps(metrics, indent=2))
    return metrics


if __name__ == "__main__":
    main()

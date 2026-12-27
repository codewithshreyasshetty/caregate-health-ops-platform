import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.access import Patient, User, decide
from app.audit import AuditLog
from app.data import make_doctors, make_patients, make_staff
from app.deidentify import (age_band, mask_email, mask_national_id,
                            mask_phone, masked_view, research_export,
                            zip_prefix)
from app.scheduling import (BookingError, Doctor, Scheduler, WaitlistEntry,
                            no_show_risk)
from app.triage import TriageCase, order_queue, priority_score, sla_breaches


def patient(**over):
    base = dict(id="PAT-0001", name="Test Person", phone="+91-9812345678",
                email="test@example.invalid", national_id="1234-5678-9012",
                birth_year=1990, zip_code="560010",
                condition_group="cardiology", diagnosis="Hypertension",
                care_team={"DOC-1"},
                consents={"records": True, "billing": True,
                          "research": False})
    base.update(over)
    return Patient(**base)


class AccessTests(unittest.TestCase):
    def test_care_team_doctor_with_consent_allowed(self):
        d = decide(User("DOC-1", "doctor"), patient(), "read_records")
        self.assertTrue(d.allowed)
        self.assertIn("diagnosis", d.visible_fields)

    def test_doctor_not_on_team_denied(self):
        d = decide(User("DOC-9", "doctor"), patient(), "read_records")
        self.assertFalse(d.allowed)
        self.assertIn("care team", d.reason)

    def test_revoked_consent_denied_even_on_team(self):
        p = patient(consents={"records": False, "billing": True,
                              "research": False})
        d = decide(User("DOC-1", "doctor"), p, "read_records")
        self.assertFalse(d.allowed)
        self.assertIn("revoked", d.reason)

    def test_break_glass_with_reason_allowed_and_flagged(self):
        d = decide(User("DOC-9", "doctor"), patient(), "read_records",
                   break_glass_reason="Patient unconscious in ER, need meds")
        self.assertTrue(d.allowed)
        self.assertTrue(d.break_glass)

    def test_break_glass_without_reason_denied(self):
        d = decide(User("DOC-9", "doctor"), patient(), "read_records",
                   break_glass_reason="urgent")
        self.assertFalse(d.allowed)

    def test_receptionist_sees_demographics_not_diagnosis(self):
        d = decide(User("REC-1", "receptionist"), patient(),
                   "read_demographics")
        self.assertTrue(d.allowed)
        self.assertNotIn("diagnosis", d.visible_fields)
        d2 = decide(User("REC-1", "receptionist"), patient(), "read_records")
        self.assertFalse(d2.allowed)

    def test_admin_cannot_read_records(self):
        d = decide(User("ADM-1", "admin"), patient(), "read_records")
        self.assertFalse(d.allowed)

    def test_auditor_reads_audit_not_records(self):
        self.assertTrue(decide(User("AUD-1", "auditor"), patient(),
                               "read_audit").allowed)
        self.assertFalse(decide(User("AUD-1", "auditor"), patient(),
                                "read_records").allowed)

    def test_patient_own_record_only(self):
        self.assertTrue(decide(User("PAT-0001", "patient"), patient(),
                               "read_records").allowed)
        self.assertFalse(decide(User("PAT-0002", "patient"), patient(),
                                "read_records").allowed)

    def test_unknown_action_denied_by_default(self):
        self.assertFalse(decide(User("DOC-1", "doctor"), patient(),
                                "delete_everything").allowed)

    def test_research_export_requires_consent(self):
        self.assertFalse(decide(User("ADM-1", "admin"), patient(),
                                "research_export").allowed)
        p = patient(consents={"records": True, "billing": True,
                              "research": True})
        self.assertTrue(decide(User("ADM-1", "admin"), p,
                               "research_export").allowed)

    def test_unknown_role_rejected(self):
        with self.assertRaises(ValueError):
            User("X", "superuser")


class AuditTests(unittest.TestCase):
    def _log(self):
        log = AuditLog()
        log.append("DOC-1", "read_records", "PAT-0001", True, "ok",
                   "2026-12-27T10:00:00")
        log.append("DOC-9", "read_records", "PAT-0001", False, "not on team",
                   "2026-12-27T10:01:00")
        log.append("DOC-9", "read_records", "PAT-0001", True, "BREAK-GLASS",
                   "2026-12-27T10:02:00", break_glass=True)
        return log

    def test_chain_verifies(self):
        ok, bad = self._log().verify()
        self.assertTrue(ok)
        self.assertIsNone(bad)

    def test_tampered_entry_detected(self):
        log = self._log()
        log.entries[1]["allowed"] = True  # rewrite history
        ok, bad = log.verify()
        self.assertFalse(ok)
        self.assertEqual(bad, 1)

    def test_deleted_entry_detected(self):
        log = self._log()
        del log.entries[1]
        ok, _ = log.verify()
        self.assertFalse(ok)

    def test_break_glass_and_denial_views(self):
        log = self._log()
        self.assertEqual(len(log.break_glass_events()), 1)
        self.assertEqual(len(log.denials()), 1)


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.s = Scheduler()
        self.s.add_doctor(Doctor("DOC-1", "cardiology"))
        self.s.add_doctor(Doctor("DOC-2", "general"))

    def test_book_within_hours(self):
        a = self.s.book("PAT-1", "DOC-1", 9 * 60)
        self.assertEqual(a.status, "booked")

    def test_doctor_double_booking_rejected(self):
        self.s.book("PAT-1", "DOC-1", 9 * 60)
        with self.assertRaises(BookingError):
            self.s.book("PAT-2", "DOC-1", 9 * 60 + 15)

    def test_patient_double_booking_rejected(self):
        self.s.book("PAT-1", "DOC-1", 9 * 60)
        with self.assertRaises(BookingError):
            self.s.book("PAT-1", "DOC-2", 9 * 60 + 10)

    def test_outside_working_hours_rejected(self):
        with self.assertRaises(BookingError):
            self.s.book("PAT-1", "DOC-1", 7 * 60)
        with self.assertRaises(BookingError):
            self.s.book("PAT-1", "DOC-1", 16 * 60 + 45)

    def test_back_to_back_slots_allowed(self):
        self.s.book("PAT-1", "DOC-1", 9 * 60)
        self.s.book("PAT-2", "DOC-1", 9 * 60 + 30)  # starts as previous ends

    def test_cancel_promotes_waitlist(self):
        a = self.s.book("PAT-1", "DOC-1", 10 * 60)
        self.s.join_waitlist(WaitlistEntry("PAT-2", "DOC-1", 9 * 60, 12 * 60))
        promoted = self.s.cancel(a.id)
        self.assertIsNotNone(promoted)
        self.assertEqual(promoted.patient_id, "PAT-2")
        self.assertEqual(self.s.waitlist, [])

    def test_cancel_without_fit_leaves_waitlist(self):
        a = self.s.book("PAT-1", "DOC-1", 10 * 60)
        self.s.join_waitlist(WaitlistEntry("PAT-2", "DOC-1", 13 * 60, 14 * 60))
        self.assertIsNone(self.s.cancel(a.id))
        self.assertEqual(len(self.s.waitlist), 1)

    def test_utilization(self):
        self.s.book("PAT-1", "DOC-1", 9 * 60)   # 30 of 480 minutes
        self.assertAlmostEqual(self.s.utilization("DOC-1"), 30 / 480, places=4)

    def test_no_show_risk_ordering(self):
        low = no_show_risk(0, 1, 2, reminder_sent=True)
        high = no_show_risk(3, 30, 40, reminder_sent=False)
        self.assertLess(low, 0.2)
        self.assertGreater(high, 0.8)


class DeidentifyTests(unittest.TestCase):
    def test_masks(self):
        self.assertEqual(mask_phone("+91-9812345678"), "+**-*****-5678")
        self.assertEqual(mask_email("test@example.invalid"),
                         "t***@example.invalid")
        self.assertEqual(mask_national_id("1234-5678-9012"),
                         "XXXX-XXXX-9012")

    def test_generalisation(self):
        self.assertEqual(age_band(1990, 2026), "30-39")
        self.assertEqual(zip_prefix("560010"), "560***")

    def test_masked_view_hides_restricted(self):
        view = masked_view(patient(), {"name", "appointment"})
        self.assertEqual(view["name"], "Test Person")
        self.assertEqual(view["diagnosis"], "[restricted]")
        self.assertEqual(view["phone"], "+**-*****-5678")

    def test_research_export_consent_and_suppression(self):
        patients = make_patients(300, seed=7)
        rows, stats = research_export(patients, k=5)
        self.assertEqual(stats["exported_rows"], len(rows))
        self.assertLessEqual(stats["consented"], stats["patients_total"])
        for row in rows:
            self.assertNotIn("name", row)
            self.assertTrue(row["zip_prefix"].endswith("***"))
        # every exported group has at least k members
        from collections import Counter
        counts = Counter((r["age_band"], r["zip_prefix"],
                          r["condition_group"]) for r in rows)
        self.assertTrue(all(c >= 5 for c in counts.values()))


class TriageTests(unittest.TestCase):
    def test_critical_first(self):
        cases = [TriageCase("P1", 2, 30, 40), TriageCase("P2", 5, 1, 40),
                 TriageCase("P3", 3, 10, 40)]
        self.assertEqual(order_queue(cases)[0].patient_id, "P2")

    def test_sla_breach_escalates(self):
        breached = TriageCase("P1", 3, 90, 40)   # SLA 60
        fresh = TriageCase("P2", 3, 5, 40)
        self.assertGreater(priority_score(breached), priority_score(fresh))
        self.assertEqual([c.patient_id for c in sla_breaches(
            [breached, fresh])], ["P1"])

    def test_vulnerability_bump(self):
        old = TriageCase("P1", 2, 10, 80)
        mid = TriageCase("P2", 2, 10, 40)
        self.assertGreater(priority_score(old), priority_score(mid))

    def test_invalid_severity_rejected(self):
        with self.assertRaises(ValueError):
            TriageCase("P1", 9, 0, 40)


class SyntheticDataTests(unittest.TestCase):
    def test_seeded_data_deterministic_and_synthetic(self):
        a, b = make_patients(20, seed=1), make_patients(20, seed=1)
        self.assertEqual([p.id for p in a], [p.id for p in b])
        self.assertTrue(all(p.email.endswith("@example.invalid")
                            for p in a))

    def test_staff_and_doctors(self):
        self.assertEqual(len(make_staff()), 6)
        self.assertEqual(len(make_doctors()), 3)


if __name__ == "__main__":
    unittest.main()

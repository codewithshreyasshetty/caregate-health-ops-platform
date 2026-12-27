# CareGate — Privacy-First Patient Appointment Operations Platform

**Domain: Healthcare Tech** · Synthetic data only — every patient in this
project is invented; no real PHI is used anywhere.

Hospitals run on two promises that pull in opposite directions: clinicians
must reach the right record fast, and nobody else must reach it at all.
CareGate is a working model of the controls that keep both promises —
access policy, consent, emergency override, audit, scheduling and
de-identification — in pure Python (standard library only), with an
interactive dashboard.

**Live demo:** https://codewithshreyasshetty.github.io/caregate-health-ops-platform/

## What it does

| Module | Capability |
|---|---|
| `app/access.py` | Deny-by-default access decisions: **role × care-team membership × patient consent scope**. Receptionists get demographics only, admins get operations only, auditors get the log only, patients get their own record only. **Break-glass** emergency override requires a written reason (≥10 chars) and is always flagged for audit. |
| `app/audit.py` | **Tamper-evident audit log**: each entry SHA-256-hashes the previous hash + its contents. Editing, deleting or reordering history breaks `verify()`. |
| `app/scheduling.py` | Conflict-free booking (doctor hours, doctor overlap, patient overlap), **waitlist promotion** on cancellation, doctor utilisation, logistic **no-show risk** from operational features. |
| `app/deidentify.py` | PHI masking (phone/email/national ID), age bands, ZIP prefixes, and a consent-filtered research export with **k=5 small-cell suppression** so rare patients can't be singled out. |
| `app/triage.py` | ED queue ordering by severity + waiting-time aging + vulnerability bump, with per-severity **SLA breach** detection and escalation. |
| `app/data.py` | Seeded synthetic staff/patients (deterministic, `@example.invalid` emails). |
| `index.html` | Interactive dashboard: switch roles and watch the same patient table mask/unmask; demo metrics load from `metrics.json`. |

## Measured results (real run of `demo.py`, 400 synthetic patients)

- **Access sweep:** 2,400 record-access attempts (6 staff roles × 400
  patients) → **425 allowed, 1,975 denied** by policy; **6 break-glass**
  emergency events, all flagged.
- **Audit:** 2,406 hash-chained entries, chain verifies; tamper and
  deletion cases are covered by tests.
- **Scheduling:** 180 booking attempts → **41 booked, 139 double-bookings
  prevented**; 5 cancellations → **5 waitlist promotions**; doctor
  utilisation 81.25% / 81.25% / 62.5%.
- **Research export:** 226 of 400 patients consented; after generalisation
  and k=5 suppression, **36 rows exported, 190 suppressed** — strict
  suppression is the honest cost of not singling out rare patients.
- **Triage:** 40 cases, 22 SLA breaches detected and escalated.
- **Throughput:** ~2.87M access decisions/second (pure Python, this machine).

Full output: `sample_output.txt` · machine-readable: `metrics.json`

## Run it

```bash
python3 demo.py                      # end-to-end demo, writes metrics.json
python3 -m unittest discover -s tests -v   # 35 tests
python3 -m http.server 8000          # then open http://localhost:8000
```

No dependencies, no secrets, no network calls. `.env.example` documents the
only optional setting; real deployments would inject config via environment.

## Design notes / honest limits

- This is a **policy engine model**, not a certified medical system: no
  HIPAA/DPDP compliance claim, no real authentication, no database.
- No-show risk coefficients are illustrative (hand-set on synthetic data),
  not clinically fitted.
- Break-glass is deliberately *allowed but loud*: in real hospitals the
  control is review-after-the-fact, which the hash-chained log enables.
- Times are integer minutes, keeping overlap arithmetic exact and testable.

## Tests

35 unit tests cover: every role/consent/care-team combination, break-glass
reason rules, audit tamper/deletion detection, double-booking (doctor and
patient), working-hours edges, waitlist promotion/no-fit, masking,
k-anonymity suppression, triage ordering/SLA/vulnerability, and seeded-data
determinism. CI runs them on every push (`.github/workflows/ci.yml`).

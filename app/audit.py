"""Tamper-evident, hash-chained audit log.

Every access decision (allowed or denied) is appended. Each entry hashes
the previous entry's hash together with its own contents, so editing,
deleting or reordering any historical entry breaks verification — the
property a hospital compliance team needs from an access log.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

GENESIS = "0" * 64


def _entry_hash(prev_hash: str, payload: dict) -> str:
    blob = prev_hash + json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class AuditLog:
    entries: list = field(default_factory=list)

    def append(self, actor: str, action: str, subject: str, allowed: bool,
               reason: str, timestamp: str, break_glass: bool = False) -> dict:
        prev = self.entries[-1]["hash"] if self.entries else GENESIS
        payload = {
            "seq": len(self.entries),
            "timestamp": timestamp,
            "actor": actor,
            "action": action,
            "subject": subject,
            "allowed": allowed,
            "reason": reason,
            "break_glass": break_glass,
            "prev_hash": prev,
        }
        entry = {**payload, "hash": _entry_hash(prev, payload)}
        self.entries.append(entry)
        return entry

    def verify(self) -> tuple[bool, int | None]:
        """Return (ok, first_bad_seq). Recomputes the whole chain."""
        prev = GENESIS
        for entry in self.entries:
            payload = {k: v for k, v in entry.items() if k != "hash"}
            if entry["prev_hash"] != prev:
                return False, entry["seq"]
            if _entry_hash(prev, payload) != entry["hash"]:
                return False, entry["seq"]
            prev = entry["hash"]
        return True, None

    def break_glass_events(self) -> list:
        return [e for e in self.entries if e["break_glass"]]

    def denials(self) -> list:
        return [e for e in self.entries if not e["allowed"]]

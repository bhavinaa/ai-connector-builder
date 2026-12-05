"""Seeded, deterministic records for the 5 mock targets (see CONTRACT.md).

Each target gets its own `random.Random(seed)`, so the records (and their order) are identical
on every start. Field names are deliberately unlike the real APIs being imitated.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

# A fixed start date keeps timestamps stable across runs.
_BASE_TIME = datetime(2024, 1, 1, tzinfo=UTC)

_WORDS = [
    "amber", "birch", "cedar", "delta", "ember", "fjord", "grove", "harbor", "iris", "juniper",
]  # fmt: skip
_ORG_SUFFIXES = ["Labs", "Group", "Co", "Systems"]
_SUBJECTS = ["Login fails", "Refund request", "Invoice missing", "Slow dashboard", "Export broken"]


def _hex(rng: random.Random, length: int) -> str:
    return "".join(rng.choice("0123456789abcdef") for _ in range(length))


def _uuid(rng: random.Random) -> str:
    raw = _hex(rng, 32)
    return f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def billing_patrons() -> list[dict[str, Any]]:
    rng = random.Random(101)
    records = []
    for i in range(1, 24):  # 23 records
        signup = _BASE_TIME + timedelta(days=i * 3, seconds=rng.randint(0, 86_399))
        records.append(
            {
                "patron_ref": f"pat_{i:04d}",
                "amount_minor": rng.randint(500, 99_999),  # cents, not dollars
                "signup_epoch": int(signup.timestamp()),
                "standing": rng.choice(["active", "past_due", "canceled", "trialing"]),
            }
        )
    return records


def crm_accounts() -> list[dict[str, Any]]:
    rng = random.Random(202)
    records = []
    for i in range(1, 18):  # 17 records
        created = _BASE_TIME + timedelta(days=i * 5, minutes=rng.randint(0, 1_439))
        records.append(
            {
                "uid": f"acc-{_hex(rng, 10)}",
                "props": {
                    "org_name": f"{rng.choice(_WORDS).title()} {rng.choice(_ORG_SUFFIXES)}",
                    "seat_count": rng.randint(1, 500),
                    "tier": rng.choice(["free", "starter", "growth", "enterprise"]),
                },
                "created_iso": _iso(created),
            }
        )
    return records


def orders_purchases() -> list[dict[str, Any]]:
    rng = random.Random(303)
    records = []
    for i in range(1, 27):  # 26 records
        placed = _BASE_TIME + timedelta(days=i * 2, minutes=rng.randint(0, 1_439))
        cents = rng.randint(199, 49_999)
        records.append(
            {
                "purchase_no": 1000 + i,
                "total_str": f"{cents // 100}.{cents % 100:02d}",  # money as a string
                "buyer_email": f"{rng.choice(_WORDS)}{rng.randint(1, 99)}@example.com",
                "placed": _iso(placed),
            }
        )
    return records


def tickets_cases() -> list[dict[str, Any]]:
    rng = random.Random(404)
    records = []
    for i in range(1, 32):  # 31 records
        opened = _BASE_TIME + timedelta(hours=i * 7, minutes=rng.randint(0, 59))
        records.append(
            {
                "case_key": f"HD-{_hex(rng, 6).upper()}",
                "headline": f"{rng.choice(_SUBJECTS)} #{i}",
                "urgency": rng.randint(1, 4),
                "opened_at": _iso(opened),
            }
        )
    return records


def internal_shipments() -> list[dict[str, Any]]:
    rng = random.Random(505)
    records = []
    for i in range(1, 21):  # 20 records: an exact multiple of the page size on purpose
        shipped = _BASE_TIME + timedelta(days=i, seconds=rng.randint(0, 86_399))
        records.append(
            {
                "shipment_uuid": _uuid(rng),
                "weight_g": rng.randint(50, 25_000),  # grams
                "dest_code": rng.choice(["SIN", "LHR", "JFK", "NRT", "SYD", "FRA"]),
                "shipped_ts": int(shipped.timestamp() * 1000),  # unix milliseconds
            }
        )
    return records


# Built once at import time; the app only reads them.
PATRONS = billing_patrons()
ACCOUNTS = crm_accounts()
PURCHASES = orders_purchases()
CASES = tickets_cases()
SHIPMENTS = internal_shipments()

"""§12.6 idempotency keys.

client_order_id(*, ticker, strategy, pivot, session_date, action, leg, config)

preimage = ticker|strategy|pivot_cents|session_date|action|leg
pivot Decimal("58.18") is 5818 cents. Decimal("19.99") is 1999 cents.
int(float("19.99") * 100) is 1998, and that preimage is a different id.
A float pivot raises TypeError. Prefix and width come from config.
"""

from __future__ import annotations

import copy
import hashlib
from datetime import date
from decimal import Decimal

import pytest

from tests.fakes.t7 import CFG, execution, spec_client_order_id

SESSION = date(2026, 10, 13)
# 58.18 × 100 = 5818. sha256("QBRK|breakout.brk|5818|2026-10-13|entry|entry")
PREIMAGE = "QBRK|breakout.brk|5818|2026-10-13|entry|entry"
DIGEST_24 = "b8e3620b8d26c54b89446a59"
# 19.99 × 100 = 1999. The float truncation 1998 hashes to the other id.
CENTS_1999 = "ms-af42e8339ba0c546e08b201b"
CENTS_1998 = "ms-11ca8cb2383db64e4d0a07c4"


def _base(**over: object) -> dict:
    fields = {
        "ticker": "QBRK",
        "strategy": "breakout.brk",
        "pivot": Decimal("58.18"),
        "session_date": SESSION,
        "action": "entry",
        "leg": "entry",
        "config": CFG,
    }
    fields.update(over)
    return fields


def test_hand_example_matches_sha256_of_the_decimal_cents() -> None:
    digest = hashlib.sha256(PREIMAGE.encode("utf-8")).hexdigest()
    assert digest[:24] == DIGEST_24
    got = execution().client_order_id(**_base())
    assert got == "ms-" + DIGEST_24
    assert got == spec_client_order_id(**_base())
    assert isinstance(got, str)


def test_same_inputs_produce_the_same_id() -> None:
    ex = execution()
    args = _base()
    assert ex.client_order_id(**args) == ex.client_order_id(**args)


def test_trailing_zeros_on_the_pivot_keep_the_same_cents() -> None:
    got = execution().client_order_id(**_base(pivot=Decimal("58.180")))
    assert got == "ms-" + DIGEST_24


def test_pivot_cents_come_from_decimal_not_float() -> None:
    # Decimal("19.99") * 100 = 1999. int(float("19.99") * 100) = 1998.
    got = execution().client_order_id(**_base(pivot=Decimal("19.99")))
    assert got == CENTS_1999
    assert got != CENTS_1998
    assert got == spec_client_order_id(**_base(pivot=Decimal("19.99")))


def test_float_pivot_is_rejected() -> None:
    with pytest.raises(TypeError):
        execution().client_order_id(**_base(pivot=19.99))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ticker", "QBRK2"),
        ("strategy", "breakout.lbo"),
        ("pivot", Decimal("58.19")),
        ("session_date", date(2026, 10, 14)),
        ("action", "exit"),
        ("leg", "stop"),
    ],
)
def test_changing_one_field_changes_the_id(field: str, value: object) -> None:
    original = execution().client_order_id(**_base())
    changed = _base(**{field: value})
    other = execution().client_order_id(**changed)
    assert original == "ms-" + DIGEST_24
    assert other != original
    assert other == spec_client_order_id(**changed)


def test_prefix_and_width_come_from_config() -> None:
    cfg = copy.deepcopy(CFG)
    cfg["execution"]["client_order_id_prefix"] = "zz-"
    cfg["execution"]["client_order_id_hash_chars"] = 8
    got = execution().client_order_id(**_base(config=cfg))
    assert got == spec_client_order_id(**_base(config=cfg))
    assert got.startswith("zz-")
    assert len(got) == len("zz-") + 8

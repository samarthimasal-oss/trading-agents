from __future__ import annotations

import pytest

from scripts.ea_live_smoke import _safety_rejection_reason


@pytest.mark.parametrize(
    ("message", "retcode", "expected"),
    [
        ("outside london/overlap/newyork", 10013, "outside the allowed trading session"),
        ("spread 262 pts exceeds limit 80", 10013, "spread above the EA's hard limit"),
        ("spread 262 pts above limit", 10013, "spread above the EA's hard limit"),
        ("market is closed", 10013, "market is closed"),
        ("trade is disabled", 10013, "trading is disabled for this account/symbol"),
        ("broker rejected the request", 10018,
         "broker reports the market is closed or trading is disabled"),
        ("broker rejected the request", 10017,
         "broker reports the market is closed or trading is disabled"),
    ],
)
def test_safety_rejection_reason_recognizes_market_guards(
    message: str, retcode: int, expected: str
) -> None:
    assert _safety_rejection_reason(message, retcode) == expected


@pytest.mark.parametrize(
    ("message", "retcode"),
    [
        ("unexpected protocol error", 10013),
        ("outside", 10013),
        ("spread", 10013),
        ("", 10013),
        ("duplicate key", 0),
    ],
)
def test_safety_rejection_reason_does_not_mask_real_failures(
    message: str, retcode: int
) -> None:
    assert _safety_rejection_reason(message, retcode) is None

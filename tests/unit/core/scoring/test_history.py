"""History line (SPEC §9). Shown only after ≥ history_min_alerts for that strategy and label.

The SPEC sentence is "Similar: 9 of 22 reached 2R (41%), median best 2.1R."
9/22 × 100 = 40.909…%, which the spec writes as 41. The ≥ 30 gate is the
journaled-alert count; the 9-of-22 pair is the line's own reached/measured pair.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, require

SCORING = CFG["scoring"]


def test_history_line_matches_the_spec_sentence_at_the_alert_minimum() -> None:
    scoring = require("scanner.core.scoring")
    minimum = int(SCORING["history_min_alerts"])
    target = SCORING["history_target_r"]
    assert minimum == 30
    assert target == 2
    got = scoring.history_line(
        journaled_alerts=minimum,
        reached_target=9,
        measured=22,
        median_best_r=Decimal("2.1"),
        scoring=SCORING,
    )
    assert got == "Similar: 9 of 22 reached 2R (41%), median best 2.1R."


def test_history_line_is_absent_one_alert_below_the_minimum() -> None:
    scoring = require("scanner.core.scoring")
    minimum = int(SCORING["history_min_alerts"])
    got = scoring.history_line(
        journaled_alerts=minimum - 1,
        reached_target=9,
        measured=22,
        median_best_r=Decimal("2.1"),
        scoring=SCORING,
    )
    assert got is None


def test_history_line_is_absent_with_no_alerts() -> None:
    scoring = require("scanner.core.scoring")
    got = scoring.history_line(
        journaled_alerts=0,
        reached_target=9,
        measured=22,
        median_best_r=Decimal("2.1"),
        scoring=SCORING,
    )
    assert got is None


def test_history_line_is_present_above_the_minimum() -> None:
    scoring = require("scanner.core.scoring")
    minimum = int(SCORING["history_min_alerts"])
    got = scoring.history_line(
        journaled_alerts=minimum + 1,
        reached_target=9,
        measured=22,
        median_best_r=Decimal("2.1"),
        scoring=SCORING,
    )
    assert got == "Similar: 9 of 22 reached 2R (41%), median best 2.1R."

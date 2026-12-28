"""The 18 required examples of spec 6.3, plus the edges. No database, camera or worker."""
from datetime import time

import pytest

from api.policy import Day, decide, next_state

WORK = Day(time(9), time(17), ((time(13), time(14)),))
HOLIDAY = Day()
BREAK_END = time(14)

EXAMPLES = [  # number, time, direction, day, permitted, state before -> type, state after, review, alerts
    (1, "8:45", "IN", WORK, False, None, "CHECK_IN", "open", False, ()),
    (2, "11:30", "OUT", WORK, False, "open", "RESTRICTED_EXIT", None, False, ("restricted_exit",)),
    (3, "13:15", "OUT", WORK, False, "open", "BREAK_EXIT", "on_break", False, ()),
    (4, "13:40", "IN", WORK, False, "on_break", "BREAK_RETURN", "open", False, ()),
    (5, "14:20", "OUT", WORK, False, "open", "RESTRICTED_EXIT", None, False, ("restricted_exit",)),
    (6, "15:00", "OUT", WORK, True, "open", "AUTHORISED_EXIT", None, False, ()),
    (7, "17:10", "OUT", WORK, False, "open", "CHECK_OUT", None, False, ()),
    (8, "11:00", "OUT", HOLIDAY, False, "open", "CHECK_OUT", None, False, ()),
    (9, "13:15", "OUT", WORK, True, "open", "AUTHORISED_EXIT", None, False, ()),
    (10, "15:00", "OUT", WORK, False, "open", "RESTRICTED_EXIT", None, False, ("restricted_exit",)),
    (11, "11:50", "IN", WORK, False, None, "CHECK_IN", "open", False, ()),
    (12, "14:20", "IN", WORK, False, "on_break", "BREAK_RETURN", "open", True, ("late_break_return",)),
    (13, "10:30", "IN", WORK, False, "open", "CHECK_IN", "open", True, ("contradiction",)),
    (14, "11:30", "OUT", WORK, False, None, "RESTRICTED_EXIT", None, True, ("restricted_exit", "contradiction")),
    (15, "13:50", "OUT", WORK, False, "on_break", "BREAK_EXIT", "on_break", True, ("contradiction",)),
    (16, "11:30", "OUT", None, False, "open", None, None, False, ()),
    (17, "14:00", "OUT", WORK, False, "open", "RESTRICTED_EXIT", None, False, ("restricted_exit",)),
    (18, "17:00", "OUT", WORK, False, "open", "CHECK_OUT", None, False, ()),
]


def at(text):
    return time(*map(int, text.split(":")))


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: f"example_{e[0]}")
def test_example(example):
    _, when, direction, day, permitted, state, kind, after, review, alerts = example
    d = decide(direction, at(when), day, permitted, state, BREAK_END if state == "on_break" else None)
    assert (d.event_type, next_state(state, direction, d.event_type), d.review, d.alerts) == (kind, after, review, alerts)


def test_edges():
    assert decide("OUT", time(9), WORK, False, "open").event_type == "RESTRICTED_EXIT"
    assert decide("OUT", time(8, 59, 59), WORK, False, "open").event_type == "CHECK_OUT"
    assert decide("OUT", time(13), WORK, False, "open").event_type == "BREAK_EXIT"
    assert not decide("IN", time(14), WORK, False, "on_break", BREAK_END).review          # exactly on time
    assert decide("IN", time(13, 30), WORK, False, "on_break", None).review               # break no longer known
    assert decide("OUT", time(11), None, True, "open").event_type is None                 # no schedule comes first
    assert decide("OUT", time(15), WORK, False, "on_break").review                        # the return was not seen
    assert next_state("on_break", "OUT", "RESTRICTED_EXIT") is None


def test_a_break_counts_only_within_working_hours_and_more_than_one_is_possible():
    short = Day(time(9), time(12), ((time(10), time(10, 15)), (time(11), time(11, 15)), (time(13), time(14))))
    assert [decide("OUT", at(t), short, False, "open").event_type for t in ("10:05", "10:30", "11:10", "13:10")] == [
        "BREAK_EXIT", "RESTRICTED_EXIT", "BREAK_EXIT", "CHECK_OUT"]

"""What does a crossing mean? The rules of spec section 6, with no database and no camera.

All times here are college local time. Periods include their start and exclude their end.
"""
from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class Day:
    """One day's schedule. A day without start and end is not a working day."""
    start: time | None = None
    end: time | None = None
    breaks: tuple[tuple[time, time], ...] = ()

    def is_working(self, at: time) -> bool:
        return self.start is not None and self.start <= at < self.end

    def break_at(self, at: time) -> tuple[time, time] | None:
        return next((b for b in self.breaks if b[0] <= at < b[1]), None) if self.is_working(at) else None


@dataclass(frozen=True)
class Decision:
    event_type: str | None          # None only for an exit when no schedule has been entered
    review: bool = False            # contradicts what was known, so a person must look at it
    alerts: tuple[str, ...] = ()


def exit_type(at: time, day: Day | None, permitted: bool) -> str | None:
    if day is None:
        return None
    if permitted:
        return "AUTHORISED_EXIT"
    if day.break_at(at):
        return "BREAK_EXIT"
    return "RESTRICTED_EXIT" if day.is_working(at) else "CHECK_OUT"


def next_state(state: str | None, direction: str, event_type: str | None) -> str | None:
    """The session after this event: None, 'open' or 'on_break'."""
    if direction == "IN":
        return "open"
    if event_type == "BREAK_EXIT":
        return "on_break" if state else None
    return None


def decide(direction: str, at: time, day: Day | None, permitted: bool, state: str | None, break_end: time | None = None) -> Decision:
    """`state` is the person's session before this crossing. `break_end` is when the break they are out on ends;
    if that is not known any more, the return is sent for review."""
    if direction == "IN":
        if state == "on_break":
            late = break_end is None or at > break_end
            return Decision("BREAK_RETURN", late, ("late_break_return",) if late else ())
        if state == "open":
            return Decision("CHECK_IN", True, ("contradiction",))
        return Decision("CHECK_IN")
    kind = exit_type(at, day, permitted)
    review = state != "open"        # leaving without having come in, or leaving twice
    alerts = (("restricted_exit",) if kind == "RESTRICTED_EXIT" else ()) + (("contradiction",) if review else ())
    return Decision(kind, review, alerts)

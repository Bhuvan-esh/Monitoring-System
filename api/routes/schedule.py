"""Working hours, breaks and special days, in college local time (spec 6.5 and 11.6)."""
from datetime import date, time
from typing import Annotated

from fastapi import APIRouter
from pydantic import AfterValidator, BaseModel, Field, model_validator

from .. import db
from ..auth import Admin, Viewer
from ..config import settings

router = APIRouter(prefix="/schedule", tags=["schedule"])


def _local(value: time) -> time:
    if value.tzinfo is not None:
        raise ValueError("Enter college local time, without a time zone")
    return value


LocalTime = Annotated[time, AfterValidator(_local)]


class Break(BaseModel):
    start: LocalTime
    end: LocalTime


class Hours(BaseModel):
    is_working_day: bool
    start: LocalTime | None = None
    end: LocalTime | None = None

    @model_validator(mode="after")
    def check_hours(self):
        if self.is_working_day:
            if self.start is None or self.end is None or self.end <= self.start:
                raise ValueError("A working day needs a start time and a later end time")
        elif self.start is not None or self.end is not None:
            raise ValueError("A non-working day has no start or end time")
        return self


class Day(Hours):
    day_of_week: int = Field(ge=0, le=6, description="0 = Monday")
    breaks: list[Break] = []

    @model_validator(mode="after")
    def check_breaks(self):
        if self.breaks and not self.is_working_day:
            raise ValueError("A non-working day has no breaks")
        self.breaks.sort(key=lambda b: b.start)
        previous_end = self.start
        for b in self.breaks:
            if b.end <= b.start or b.end > self.end or b.start < previous_end:
                raise ValueError("Breaks must be inside working hours and must not overlap")
            previous_end = b.end
        return self


class SpecialDay(Hours):
    day: date
    note: str | None = Field(default=None, max_length=200)


class Schedule(BaseModel):
    """The whole schedule: saving replaces it. No days at all means no schedule has been entered."""
    days: list[Day]
    special_days: list[SpecialDay] = []

    @model_validator(mode="after")
    def check_days(self):
        if self.days and sorted(d.day_of_week for d in self.days) != list(range(7)):
            raise ValueError("Give all seven days once, marking the non-working ones")
        if len({s.day for s in self.special_days}) != len(self.special_days):
            raise ValueError("Each special day can appear only once")
        return self


def read(conn) -> dict:
    breaks: dict[int, list] = {}
    for b in conn.execute("select working_hours_id, break_start, break_end from break_schedule order by break_start"):
        breaks.setdefault(b["working_hours_id"], []).append({"start": b["break_start"], "end": b["break_end"]})
    days = [{"day_of_week": d["day_of_week"], "is_working_day": d["is_working_day"], "start": d["start_time"],
             "end": d["end_time"], "breaks": breaks.get(d["id"], [])}
            for d in conn.execute("select * from working_hours order by day_of_week")]
    special = conn.execute('select day, is_working_day, start_time as start, end_time as "end", note'
                           " from schedule_override order by day").fetchall()
    return {"timezone": settings()["college"]["timezone"], "special_day_breaks": settings()["college"]["special_day_breaks"], "configured": bool(days), "days": days, "special_days": special}


@router.get("")
def get_schedule(_: Viewer):
    with db.transaction() as conn:
        return read(conn)


@router.put("")
def replace_schedule(body: Schedule, admin: Admin):
    with db.transaction() as conn:
        conn.execute("lock table working_hours in share row exclusive mode")
        before = read(conn)
        conn.execute("delete from working_hours")  # breaks go with it
        conn.execute("delete from schedule_override")
        for d in body.days:
            hours_id = conn.execute(
                "insert into working_hours (day_of_week, is_working_day, start_time, end_time) values (%s, %s, %s, %s) returning id",
                (d.day_of_week, d.is_working_day, d.start, d.end)).fetchone()["id"]
            for b in d.breaks:
                conn.execute("insert into break_schedule (working_hours_id, break_start, break_end) values (%s, %s, %s)",
                             (hours_id, b.start, b.end))
        for s in body.special_days:
            conn.execute("insert into schedule_override (day, is_working_day, start_time, end_time, note) values (%s, %s, %s, %s, %s)",
                         (s.day, s.is_working_day, s.start, s.end, s.note))
        after = read(conn)
        db.audit(conn, admin, "schedule_changed", "working_hours", None, before=before, after=after)
    return after

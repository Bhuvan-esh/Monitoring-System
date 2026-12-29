"""The accuracy tool, with made-up crossings: every kind of mistake must show up in the figures (spec 18.8)."""
from datetime import datetime, timedelta

import pytest

from scripts import accuracy
from tests.api.test_enrol_batch import backend  # noqa: F401
from tests.api.test_faces import ASHA, RAVI, direction, near
from tests.api.test_movement import MONDAY, gate, review  # noqa: F401
from tests.conftest import PASSWORD

NAME = f"{MONDAY.isoformat()} daylight.csv"


@pytest.fixture
def measure(gate, backend, tmp_path, monkeypatch, capsys):  # noqa: F811
    folder = tmp_path / "counts"
    folder.mkdir()
    monkeypatch.setattr("getpass.getpass", lambda _: PASSWORD)
    monkeypatch.setattr("builtins.input", lambda _: "admin")
    monkeypatch.setattr("sys.argv", ["accuracy.py", str(folder), "--backend", backend])

    def run(files):
        for name, lines in files.items():
            (folder / name).write_text("\n".join(lines))
        code = accuracy.main()
        printed = capsys.readouterr()
        return code, printed.out + printed.err
    return run


def figure(printed, label):
    return next(line for line in printed.splitlines() if label in line).split()


def test_every_kind_of_mistake_is_found(gate, measure, conn):  # noqa: F811
    named_wrongly = gate("10:02", "IN")
    gate("10:04", "OUT"), gate("10:06", "IN", near(RAVI, 0.36)), gate("10:08", "OUT", None)
    gate("10:10", "IN", direction()), gate("10:12", "OUT", direction()), gate("10:14", "IN", direction())
    gate("9:30", "IN", direction())                 # nobody was counting then
    review(gate, named_wrongly, decision="correct", person_id=2)       # a later correction must not hide the mistake
    conn.execute("update movement_event set received_at = ts + interval '3 seconds'")
    conn.execute("insert into camera_health (camera_id, minute, status, light, frames_ok)"
                 " select 1, m, 'ok', 'BRIGHT', 300 from generate_series(%s::timestamptz, %s::timestamptz, interval '1 minute') m",
                 (f"{MONDAY} 10:00+05:30", f"{MONDAY} 10:14+05:30"))
    code, printed = measure({NAME: [
        "10:00:00,START", "10:02:03,in,fac002", "10:04:00,OUT,FAC001", "10:06:00,IN,FAC002", "10:08:02,OUT,FAC001", "10:10:00,IN,-",
        "10:12:00,IN,-", "10:20:00,OUT,-", "10:30:00,END"]})
    assert code == 2 and "7 crossings counted by hand, 7 recorded" in printed
    assert figure(printed, "Wrong name")[2:5] == ["1", "of", "6"] and "10:02:03 IN FAC002 was named FAC001" in printed
    assert figure(printed, "face visible, no name")[5:8] == ["1", "of", "3"]
    assert figure(printed, "Missed crossing")[2:5] == ["1", "of", "7"] and "10:20:00 OUT -" in printed
    assert figure(printed, "Extra crossing")[2:5] == ["1", "of", "7"] and "10:14:00 IN no name" in printed
    assert figure(printed, "In and out swapped")[4:7] == ["1", "of", "6"]
    assert "No usable face: 1 " in printed and "longest 3.0 s" in printed and "Largest time difference: 3.0 s" in printed
    assert "5.0 analysed frames per second over 15 minutes" in printed and "less than one hour" in printed
    assert "Not counted yet: night, direct sunlight." in printed and PASSWORD not in printed


def test_few_crossings_never_count_as_a_reached_target(gate, measure):  # noqa: F811
    gate("10:02", "IN")
    _, printed = measure({NAME: ["10:00:00,START", "10:02:00,IN,FAC001", "10:30:00,END"]})
    assert printed.count("too few to say") >= 5 and " reached" not in printed.split("Gate to database")[0]


def test_a_name_taken_away_for_a_stronger_match_is_no_name(gate, measure):  # noqa: F811
    gate("10:02", "IN", near(ASHA, 0.6), track_id=7)
    gate("10:02", "IN", ASHA, track_id=8, together_with=[7])
    _, printed = measure({NAME: ["10:00:00,START", "10:02:00,IN,FAC001", "10:02:00,IN,-", "10:30:00,END"]})
    assert "2 crossings counted by hand, 2 recorded" in printed
    assert figure(printed, "Extra crossing")[2:5] == ["0", "of", "2"]


@pytest.mark.parametrize("name, lines, said", [
    ("monday.csv", ["10:00:00,START"], "name the file with the day"),
    (NAME, ["10:00:00,START", "10:02,IN,FAC001", "11:00:00,END"], "line 2"),
    (NAME, ["10:00:00,START", "10:02:00,IN", "11:00:00,END"], "line 2"),
    (NAME, ["10:02:00,IN,FAC001", "11:00:00,END"], "first line"),
    (NAME, ["10:00:00,START", "12:02:00,IN,FAC001", "11:00:00,END"], "outside"),
    (NAME, ["10:00:00,START", "10:02:00,IN,FAC009", "11:00:00,END"], "FAC009")])
def test_unclear_files_are_refused(measure, name, lines, said):
    code, printed = measure({name: lines})
    assert code == 1 and said in printed


def test_overlapping_files_are_refused(measure):
    lines = ["10:00:00,START", "10:30:00,END"]
    code, printed = measure({NAME: lines, NAME.replace(".csv", " second.csv"): lines})
    assert code == 1 and "overlap" in printed


def test_enough_crossings_reach_the_targets():
    start = datetime(2027, 1, 12, 10)
    counted = [accuracy.Counted(start + timedelta(seconds=20 * i), "IN" if i % 2 else "OUT", "FAC001" if i < 100 else "-") for i in range(400)]
    record = {"crossings": [{"at": c.at.isoformat(), "direction": c.direction, "delay_s": 3.0, "faculty_id": "FAC001" if c.who != "-" else None,
                             "identity_result": "matched" if c.who != "-" else "not_registered"} for c in counted],
              "minutes": [{"at": (start + timedelta(minutes=i)).isoformat(), "frames_ok": 299} for i in range(70)]}
    figures = accuracy.Figures()
    accuracy.compare(accuracy.Session("x", "2027-01-12", "daylight", start, start + timedelta(hours=3), counted), record, {"FAC001"}, 10, figures)
    assert accuracy.report("daylight", figures)
    figures.wrong_name.append("one")
    assert not accuracy.report("daylight", figures)

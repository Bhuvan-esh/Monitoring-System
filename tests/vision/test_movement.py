"""Tracking and gate-line crossing, with made-up boxes and drawn shapes. No picture of a person is used.
How often real crossings are missed can only be measured on a gate recording (count_crossings --counted)."""
import json
import os
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import cv2
import numpy as np
import pytest
import yaml

from services.capture.capture import recorded
from services.capture.source import CameraError, Source
from services.vision import count_crossings, detect, main, movement, outbox
from services.vision.faces import Face
from services.vision.select_best import SeenFace, best, quality
from services.vision.track import ByteTracker, overlap

SETTINGS = yaml.safe_load((Path(main.__file__).parents[2] / "config" / "settings.yaml").read_text())
W, H = 1280, 720
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
noise = np.random.default_rng(3).integers(0, 256, (H, W, 3), np.uint8)
LEVEL = movement.GateLine(.1, .5, .9, .5, 1, .15, 2)          # across the middle; inside is below it


def person(x, feet, height=200):
    return np.array([x - height / 5, feet - height, x + height / 5, feet], float)


def walk(feet, line=LEVEL, x=640, height=200, fps=5):
    """The crossings of one person whose feet are at these heights in the picture, frame by frame."""
    passage, found = movement.Passage(), []
    for i, y in enumerate(feet):
        done = movement.step(passage, line, person(x if np.isscalar(x) else x[i], y, height), i / fps, W, H)
        found += [done] if done else []
    return found


# --- gate line

def test_walking_over_the_line_is_one_crossing_with_its_direction_and_time():
    (direction, moment), = walk(range(200, 560, 40))
    assert direction == "IN" and moment == pytest.approx(4 / 5)            # y = 360 in the fifth frame
    (direction, moment), = walk(range(550, 200, -40))
    assert direction == "OUT" and moment == pytest.approx((550 - 360) / 40 / 5)


def test_standing_on_the_line_or_turning_back_is_no_crossing():
    assert walk([200, 240] + [350, 370] * 20) == []                        # swaying on the line
    assert walk([200, 240, 300, 350, 380, 350, 300, 240, 200]) == []       # turned back on the line
    assert walk([370, 365] * 5 + [450, 500, 550]) == []                    # first seen on the line


def test_coming_back_is_a_second_crossing():
    assert [d for d, _ in walk([*range(200, 560, 40), *range(560, 200, -40)])] == ["IN", "OUT"]


def test_one_wrong_box_is_no_crossing():
    assert walk([200, 220, 240, 600, 240, 220, 200]) == []


def test_walking_around_the_end_of_the_line_is_no_crossing():
    assert walk(range(200, 560, 40), x=40) == [] and len(walk(range(200, 560, 40), x=140)) == 1


@pytest.mark.parametrize("ends", [(.5, 0, .5, 1), (.5, 1, .5, 0), (.2, 0, .8, 1), (.9, .1, .1, .9)])
def test_lines_at_any_angle(ends):
    for inward in (1, -1):
        line = movement.GateLine(*ends, inward, .15, 2)
        a, b = line.ends(W, H)
        middle, d = (a + b) / 2, b - a
        towards = np.array([-d[1], d[0]]) / np.linalg.norm(d) * inward
        assert line.distance(middle + 50 * towards, W, H) == pytest.approx(50)
        steps = [middle + towards * s for s in range(-200, 201, 50)]
        (direction, _), = walk([p[1] for p in steps], line, [p[0] for p in steps])
        assert direction == "IN"


# --- tracking

def follow(frames, fps=5, clear=.45, lost=2.0):
    tracker, seen = ByteTracker(lost), []
    for i, people in enumerate(frames):
        boxes = np.array([b for b, _ in people], float).reshape(-1, 4)
        seen.append([(t.id, t.box) for t in tracker.update(boxes, np.array([s for _, s in people]), clear, i / fps)])
    return seen


def ids(seen):
    return {i for frame in seen for i, _ in frame}


def test_one_person_keeps_one_number_even_when_walking_fast():
    # 1.7 m tall and 200 px high: 2 m/s is 47 px a frame at 5 frames per second
    assert len(ids(follow([[(person(100 + 47 * i, 500), .9)] for i in range(20)]))) == 1


def test_two_people_passing_each_other_keep_their_numbers():
    seen = follow([[(person(200 + 35 * i, 500), .9), (person(1000 - 35 * i, 560, 240), .9)] for i in range(24)])
    small = {i for frame in seen for i, b in frame if b[3] == 500}
    assert len(ids(seen)) == 2 and len(small) == 1


def test_a_half_hidden_person_is_still_followed_but_a_weak_shadow_starts_nothing():
    seen = follow([[(person(100 + 30 * i, 500), .2 if 5 < i < 12 else .9), (person(1100, 300), .2)] for i in range(20)])
    assert len(ids(seen)) == 1 and all(len(f) == 1 for f in seen[1:])


def test_a_short_gap_keeps_the_number_and_a_long_one_does_not():
    path = [[(person(100 + 20 * i, 500), .9)] for i in range(40)]
    assert len(ids(follow(path[:10] + [[]] * 5 + path[15:]))) == 1
    assert len(ids(follow(path[:10] + [[]] * 15 + path[25:]))) == 2


def test_a_single_false_box_is_nobody():
    assert ids(follow([[], [(person(300, 500), .9)], [], []])) == set()


def test_overlap():
    a = np.array([[0, 0, 10, 10]], float)
    assert overlap(a, [[0, 0, 10, 10], [5, 0, 15, 10], [20, 0, 30, 10]]) == pytest.approx(np.array([[1, 1 / 3, 0]]))
    assert overlap(a, [[12, 0, 22, 10]], .3)[0, 0] > 0


# --- finding people

def test_person_boxes_are_in_the_pixels_of_the_original_picture():
    class Session:
        def get_inputs(self):
            return [type("Input", (), {"name": "images"})]

        def run(self, _, feed):
            assert feed["images"].shape == (1, 3, 384, 640) and feed["images"].max() <= 1
            out = np.zeros((1, 84, 5), np.float32)
            out[0, :5, 0] = [320, 180, 40, 100, .9]
            out[0, :5, 1] = [322, 181, 40, 100, .6]       # the same person again
            out[0, :5, 2] = [100, 180, 40, 100, .05]      # too weak
            out[0, :6, 3] = [500, 180, 40, 100, .02, .9]  # a bicycle
            return [out]
    boxes, scores = detect.PersonFinder(Session(), .1).find(np.zeros((720, 1280, 3), np.uint8))
    assert boxes == pytest.approx(np.array([[600, 260, 680, 460]])) and scores == pytest.approx([.9])


def test_the_real_model_finds_a_drawn_stop_sign():
    """Shows that pictures are prepared and answers are read correctly, without a picture of a person."""
    onnxruntime = pytest.importorskip("onnxruntime")
    session = onnxruntime.InferenceSession(str(main.models.ensure_people()), providers=["CPUExecutionProvider"])
    image = np.full((720, 1280, 3), (200, 180, 150), np.uint8)
    cv2.rectangle(image, (890, 390), (910, 720), (120, 120, 120), -1)
    corners = [(900 + 104 * np.cos(np.pi * (i + .5) / 4), 300 + 104 * np.sin(np.pi * (i + .5) / 4)) for i in range(8)]
    cv2.fillPoly(image, [np.array(corners, np.int32)], (30, 20, 200))
    cv2.polylines(image, [np.array(corners, np.int32)], True, (255, 255, 255), 6)
    cv2.putText(image, "STOP", (825, 322), cv2.FONT_HERSHEY_DUPLEX, 2, (255, 255, 255), 6)
    finder = detect.PersonFinder(session, .5)
    boxes, scores = finder.find(image, wanted=11)
    assert len(boxes) == 1 and boxes[0] == pytest.approx([804, 204, 996, 396], abs=15)
    assert len(finder.find(image)[0]) == 0


# --- the whole pipeline, with stand-ins for the models

class People:
    def __init__(self):
        self.now = []

    def find(self, _):
        return np.array(self.now, float).reshape(-1, 4), np.full(len(self.now), .9)


class Faces:
    """Reports a face at the head of every person, wherever the given part of the picture is."""
    def __init__(self, people):
        self.people = people

    def find(self, part):
        # `part` is a view into the frame, or a copy of one, so its place is looked up from its content.
        y, x = np.argwhere((noise == part[0, 0]).all(axis=2))[0]
        found = []
        for b in self.people.now:
            cx, top = (b[0] + b[2]) / 2 - x, b[1] - y
            box = np.array([cx - 35, top + 5, cx + 35, top + 75])
            if 0 <= cx < part.shape[1] and 0 <= top + 40 < part.shape[0]:
                points = np.array([[cx - 15, top + 30], [cx + 15, top + 30], [cx, top + 42], [cx - 12, top + 55], [cx + 12, top + 55]])
                found.append(Face(box, points, .9))
        return found


class Embed:
    def embed(self, aligned):
        return np.full(512, 512 ** -.5)


def run(frames, line=LEVEL, settings=SETTINGS, image=noise):
    people = People()
    pipe, found = main.Pipeline(settings, line, people, Faces(people), Embed()), []
    for i, boxes in enumerate(frames):
        people.now = boxes
        found += pipe.process(image, START + timedelta(seconds=i / 5))
    return found + pipe.finished(0, everything=True), pipe


def test_a_crossing_carries_its_time_faces_and_picture():
    (c,), _ = run([[person(640, 200 + 30 * i, 250)] for i in range(16)])
    assert c.direction == "IN" and c.at == START + timedelta(seconds=(360 - 200) / 30 / 5)
    assert len(c.faces) == 3 and c.snapshot.shape[0] > 200
    message = c.message(1)
    assert json.loads(json.dumps(message)) == message and len(message["faces"][0]["embedding"]) == 512
    assert datetime.fromisoformat(message["at"]) == c.at and message["rule"] == "door_line"


def test_a_crossing_without_a_usable_face_is_still_reported():
    dark = {**SETTINGS, "light": {"bright_min": 300, "dark_max": 299, "contrast_min": 0}}
    (c,), _ = run([[person(640, 200 + 30 * i, 250)] for i in range(16)], settings=dark)
    assert c.direction == "IN" and c.light == "DARK" and c.faces == [] and c.message(1)["faces"] == []


def test_without_a_gate_line_faces_are_looked_for_only_while_somebody_watches():
    people = People()
    pipe = main.Pipeline(SETTINGS, None, people, Faces(people), Embed())
    people.now = [person(300, 500, 250), person(900, 500, 250)]
    pipe.process(noise, START)
    assert not any("faces" in t.data for t in pipe.visible)
    pipe.watched = True
    for i in range(1, 3):                                                  # they take turns
        assert pipe.process(noise, START + timedelta(seconds=i / 5)) == []
    assert all(len(t.data["faces"]) == 1 and t.data["no_face"] is None for t in pipe.visible)
    strict = {**SETTINGS, "faces": SETTINGS["faces"] | {"min_face_px": 90}}
    pipe.change(strict, None)
    pipe.process(noise, START + timedelta(seconds=1))
    assert ("small", 70) in [(t.data["no_face"], t.data["face_px"]) for t in pipe.visible]


def test_people_far_from_the_line_get_a_name_but_never_delay_those_near_it():
    people = People()
    top = movement.GateLine(.1, .95, .9, .95, 1, .15, 2)
    pipe = main.Pipeline(SETTINGS, top, people, Faces(people), Embed())
    pipe.watched = True
    far, near = person(300, 150, 100), person(900, 600, 250)
    people.now = [far, near]
    for i in range(4):
        pipe.process(noise, START + timedelta(seconds=i / 5))
    assert ["searched" in t.data for t in pipe.visible] == [False, True]
    people.now = [far]
    pipe.process(noise, START + timedelta(seconds=1))
    assert "searched" in pipe.visible[0].data


def test_crossings_come_out_in_time_order_and_only_after_waiting_for_a_face():
    people = People()
    pipe = main.Pipeline(SETTINGS, LEVEL, people, Faces(people), Embed())
    out = []
    for i in range(40):
        people.now = [person(300, 200 + 30 * min(i, 12), 250), person(900, 640 - 30 * min(max(i - 3, 0), 12), 250)]
        now = START + timedelta(seconds=i / 5)
        for c in pipe.process(noise, now):
            assert (now - c.at).total_seconds() >= SETTINGS["movement"]["faces_after_s"]
            out.append(c)
    assert [c.direction for c in out] == ["IN", "OUT"] and out[0].at < out[1].at


def test_two_people_side_by_side_get_their_own_faces():
    found, pipe = run([[person(600, 200 + 30 * i, 250), person(680, 205 + 30 * i, 250)] for i in range(16)])
    assert len(found) == 2 and all(c.faces for c in found) and len({c.track_id for c in found}) == 2


def test_other_peoples_faces_are_hidden_in_the_picture():
    people = People()
    own, other = person(600, 500, 250), person(690, 505, 250)
    people.now = [own, other]
    picture = main.snapshot(noise, 1, {1: own, 2: other}, Faces(people))
    corner = main._cut(noise, own, .1)[1]

    def same(picture, x, y):
        x, y = int(x - corner[0]), int(y - corner[1])
        part = noise[y + corner[1]:y + corner[1] + 5, x + corner[0]:x + corner[0] + 5]
        return (picture[y:y + 5, x:x + 5] == part).all()
    assert same(picture, 600, 290) and not same(picture, 655, 300)      # own face clear, neighbour's face not
    alone = main.snapshot(noise, 1, {1: own, 2: other}, type("None_", (), {"find": lambda *_: []})())
    assert not same(alone, 655, 300)                      # also hidden when no face was found there


def test_without_a_line_nothing_is_reported():
    found, pipe = run([[person(640, 200 + 30 * i, 250)] for i in range(16)], line=None)
    assert found == [] and pipe.visible
    assert movement.GateLine.from_settings(SETTINGS["movement"]) is None


def test_the_best_faces_are_large_sharp_and_turned_to_the_camera():
    front = np.array([[30, 50], [70, 50], [50, 70], [35, 90], [65, 90]], float)
    turned = front + [[0, 0], [0, 0], [18, 0], [0, 0], [0, 0]]
    assert quality(front, 100, 150, .9) > quality(turned, 100, 150, .9) > 0
    assert quality(front, 100, 150, .9) > quality(front, 70, 150, .9)
    faces = [SeenFace(noise, 80, 100, "BRIGHT", q, t) for q, t in ((.1, 5), (.9, 5), (.5, 6), (.3, 7), (1, 1))]
    assert [f.quality for f in best(faces, 4, 8, 3)] == [.9, .5, .3]


# --- waiting on disk

def message(second, key):
    return {"key": key, "at": (START + timedelta(seconds=second)).isoformat()}


def test_waiting_crossings_survive_a_restart_and_go_out_in_time_order(tmp_path):
    box = outbox.Outbox(tmp_path)
    for second, key in ((9, "a"), (1, "b"), (100000, "c")):
        box.add(message(second, key))
    (tmp_path / "x.part").write_text("cut off by a power cut")
    sent = []
    assert outbox.Outbox(tmp_path).send_all(lambda m: sent.append(m["key"])) == 3
    assert sent == ["b", "a", "c"] and [p.name for p in tmp_path.iterdir()] == ["failed"]


def test_nothing_is_lost_or_overtaken_while_the_backend_is_away(tmp_path):
    box = outbox.Outbox(tmp_path)
    for i in range(3):
        box.add(message(i, str(i)))

    def away(m):
        if m["key"] == "1":
            raise outbox.Unavailable("error 503")
    assert box.send_all(away) == 1 and len(box.waiting()) == 2


def test_an_invalid_crossing_does_not_block_the_others(tmp_path):
    box = outbox.Outbox(tmp_path)
    for i in range(3):
        box.add(message(i, str(i)))

    def picky(m):
        if m["key"] == "0":
            raise outbox.Refused("error 422")
    assert box.send_all(picky) == 2 and len(list(box.failed.iterdir())) == 1


def test_what_the_backend_answers_decides_whether_to_try_again():
    class Backend(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(body["code"] if self.headers["X-Worker-Secret"] == "s" else 403)
            self.end_headers()

        def log_message(self, *_):
            pass
    server = HTTPServer(("127.0.0.1", 0), Backend)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    send = outbox.to_backend(url, "s")
    send({"code": 201})
    with pytest.raises(outbox.Refused):
        send({"code": 422})
    for code in (401, 404, 500, 503):
        with pytest.raises(outbox.Unavailable):
            send({"code": code})
    with pytest.raises(outbox.Unavailable):
        outbox.to_backend(url, "wrong")({"code": 201})
    server.shutdown(), server.server_close()
    with pytest.raises(outbox.Unavailable):
        send({"code": 201})


# --- recordings and the command

@pytest.fixture(scope="module")
def video(tmp_path_factory):
    """Ten seconds at 25 frames per second; a white bar grows by one pixel per frame."""
    path = tmp_path_factory.mktemp("video") / "drawn.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 25, (320, 180))
    for i in range(250):
        image = np.zeros((180, 320, 3), np.uint8)
        image[:, :i + 1] = 255
        out.write(image)
    out.release()
    return path


def test_a_recording_is_read_at_the_analysed_rate_with_the_right_times(video):
    frames = list(recorded(Source(str(video)), 5, START))
    assert [round((f.at - START).total_seconds(), 3) for f in frames] == pytest.approx([i / 5 for i in range(50)])
    for i, f in enumerate(frames):
        assert abs((f.image > 127).mean() * 320 - (5 * i + 1)) <= 2
    assert len(list(recorded(Source(str(video)), 100, START))) == 250       # never more frames than there are


def test_a_file_that_is_no_video_is_reported(tmp_path):
    (tmp_path / "x.mp4").write_text("no video")
    with pytest.raises(CameraError):
        list(recorded(Source(str(tmp_path / "x.mp4")), 5, START))


def test_the_inside_point_decides_the_direction():
    line = count_crossings.line_between((.1, .5), (.9, .5), (.5, .9), SETTINGS["movement"])
    assert line.inward == 1 and count_crossings.line_between((.9, .5), (.1, .5), (.5, .9), SETTINGS["movement"]).inward == -1
    with pytest.raises(CameraError):
        count_crossings.line_between((.1, .5), (.9, .5), (.5, .5), SETTINGS["movement"])


def test_comparing_with_crossings_counted_by_eye(tmp_path):
    path = tmp_path / "gate.csv"
    path.write_text("0:10,IN\n0:20.5,out\n\n1:05,IN\n1:06,IN\n")
    counted = count_crossings.read_counted(path)
    assert counted == [(10, "IN"), (20.5, "OUT"), (65, "IN"), (66, "IN")]
    r = count_crossings.compare(counted, [(10.4, "IN"), (20, "IN"), (65.9, "IN"), (90, "OUT")])
    assert r["missed"] == [(65, "IN")] and r["extra"] == [(90, "OUT")] and r["wrong_direction"] == [(20, "IN")]
    assert r["largest_time_error"] == pytest.approx(.5)
    path.write_text("ten past,IN\n")
    with pytest.raises(CameraError, match="line 1"):
        count_crossings.read_counted(path)


def test_the_command(video, monkeypatch, capsys):
    def call(*arguments):
        monkeypatch.setattr("sys.argv", ["count_crossings", str(video), *arguments])
        return count_crossings.main()
    people = People()

    def build(settings, line):
        pipe = main.Pipeline(settings, line, people, type("None_", (), {"find": lambda *_: []})(), Embed())
        real = pipe.process

        def process(image, at):
            people.now = [person(160, 40 + 25 * (at - count_crossings.START).total_seconds() * 2, 60)]
            return real(image, at)
        pipe.process = process
        return pipe
    monkeypatch.setattr(count_crossings, "build", build)
    assert call("--grid") == 0 and video.with_name("drawn-grid.jpg").stat().st_size
    assert call() == 1 and "--line" in capsys.readouterr().err
    csv = video.with_name("c.csv")
    csv.write_text("0:01,IN\n")
    assert call("--line", "0,.5", "1,.5", "--inside", ".5,1", "--review", "--counted", str(csv)) == 0
    text = capsys.readouterr().out
    assert "00:01.0  IN" in text and "1 in, 0 out" in text and "Missed: 0" in text and "this has 1" in text
    assert len(list(recorded(Source(str(video.with_name("drawn-review.mp4"))), 5, START))) == 50

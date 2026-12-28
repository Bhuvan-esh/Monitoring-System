"""The face code, without any picture of a face: made-up model outputs, plain shapes and random noise.
How well real faces are found and told apart can only be measured with consented photos."""

import cv2
import numpy as np
import pytest

from services.vision import enrol_photo, gates, models
from services.vision.embed import POSITIONS, align, alignment
from services.vision.faces import Face, FaceFinder, decode, without_duplicates
from services.vision.light import light_level

LIGHT = {"bright_min": 110, "dark_max": 45, "contrast_min": 18}
FACES = {"min_face_px": 60, "min_face_px_dim": 80, "min_sharpness": 80, "min_sharpness_dim": 50, "enrol_min_face_px": 112}
SETTINGS = {"light": LIGHT, "faces": FACES}
noise = np.random.default_rng(3).integers(0, 256, (480, 640, 3), np.uint8)


def outputs(cell_x=10, cell_y=5, stride=16, score=0.9):
    """What the model would say for one face around one cell."""
    out = []
    for size in (1, 4, 10):
        for s in (8, 16, 32):
            out.append(np.zeros((1, (640 // s) ** 2 * 2, size), np.float32))
    i = {8: 0, 16: 1, 32: 2}[stride]
    row = (cell_y * (640 // stride) + cell_x) * 2
    out[i][0, row] = score
    out[i + 3][0, row] = [1, 2, 3, 4]
    out[i + 6][0, row] = np.arange(10) / 10
    return out


def test_model_output_becomes_a_box_and_landmarks():
    scores, boxes, points = decode(outputs(), 0.5)
    assert scores == pytest.approx([0.9]) and boxes[0] == pytest.approx([144, 48, 208, 144])
    assert points[0][0] == pytest.approx([160, 80 + 1.6]) and points.shape == (1, 5, 2)
    assert decode(outputs(score=0.4), 0.5)[0].size == 0


def test_the_box_is_in_the_pixels_of_the_original_picture():
    class Session:
        def get_inputs(self):
            return [type("Input", (), {"name": "in"})]

        def run(self, _, feed):
            assert feed["in"].shape == (1, 3, 640, 640)
            return outputs()
    face, = FaceFinder(Session(), 0.5).find(np.zeros((720, 1280, 3), np.uint8))
    assert face.box == pytest.approx([288, 96, 416, 288]) and face.size == 128


def test_overlapping_boxes_are_one_face():
    boxes = np.array([[0, 0, 100, 100], [5, 5, 105, 105], [300, 300, 400, 400]], float)
    assert without_duplicates(np.array([0.7, 0.9, 0.8]), boxes) == [1, 2]


def test_alignment_undoes_turning_scaling_and_moving():
    angle = 0.4
    turn = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    landmarks = POSITIONS @ turn.T * 3 + [200, 50]
    matrix = alignment(landmarks)
    assert landmarks @ matrix[:, :2].T + matrix[:, 2] == pytest.approx(POSITIONS, abs=1e-6)
    assert align(noise, landmarks).shape == (112, 112, 3)


def test_light_levels():
    assert light_level(noise, LIGHT) == "BRIGHT" and light_level(noise // 2, LIGHT) == "DIM"
    assert light_level(noise // 8, LIGHT) == "DARK" and light_level(np.full((9, 9, 3), 200, np.uint8), LIGHT) == "DARK"


def test_quality_rules():
    assert gates.problems(112, 80, "BRIGHT", FACES, 112) == []
    assert "too small" in gates.problems(111, 80, "BRIGHT", FACES, 112)[0]
    assert "blurred" in gates.problems(200, 79, "BRIGHT", FACES)[0]
    assert gates.problems(80, 50, "DIM", FACES) == [] and gates.problems(79, 50, "DIM", FACES)
    assert "dark" in gates.problems(500, 900, "DARK", FACES)[0]
    assert gates.sharpness(noise) > 10 * gates.sharpness(cv2.GaussianBlur(noise, (0, 0), 4))


class Finder:
    def __init__(self, *sizes):
        self.faces = [Face(np.array([0, 0, s, s], float), POSITIONS * s / 112, 0.9) for s in sizes]

    def find(self, _):
        return self.faces


class Embedder:
    def embed(self, _):
        return np.full(512, 512 ** -0.5)


PNG = cv2.imencode(".png", noise)[1].tobytes()


def test_a_good_photo_gets_an_embedding_and_a_bad_one_does_not():
    good = enrol_photo.check(PNG, Finder(200), Embedder(), SETTINGS)
    assert good["problems"] == [] and len(good["embedding"]) == 512 and good["model_version"] == models.VERSION
    for photo, finder, reason in ((PNG, Finder(200, 90), "2 faces"), (PNG, Finder(50), "too small"),
                                  (PNG, Finder(), "No face"), (b"not a picture", Finder(200), "not a picture"), (b"", Finder(200), "not a picture")):
        bad = enrol_photo.check(photo, finder, Embedder(), SETTINGS)
        assert reason in " ".join(bad["problems"]) and bad["embedding"] is None

    for_the_gate = enrol_photo.check(PNG, Finder(85), Embedder(), SETTINGS)
    assert "too small" in for_the_gate["problems"][0] and len(for_the_gate["embedding"]) == 512


def test_the_worker_needs_its_secret(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from services.vision.server import app
    monkeypatch.setattr(enrol_photo, "load", lambda _: (Finder(200), Embedder()))
    monkeypatch.setenv("WORKER_SECRET", "short")
    with pytest.raises(RuntimeError), TestClient(app):
        pass
    monkeypatch.setenv("WORKER_SECRET", "s" * 32)
    monkeypatch.setenv("OUTBOX_DIR", str(tmp_path))
    monkeypatch.setenv("BACKEND_URL", "http://127.0.0.1:9")      # nothing answers there
    with TestClient(app) as c:
        assert c.post("/embed", content=PNG).status_code == 401
        head = {"X-Worker-Secret": "s" * 32}
        assert c.post("/embed", content=PNG, headers=head).json()["faces"] == 1
        assert c.post("/embed", content=b"x" * (10 * 1024 * 1024 + 1), headers=head).status_code == 413


@pytest.mark.skipif(not (models.folder() / "w600k_r50.onnx").is_file(), reason="the face models are not downloaded yet")
def test_the_real_models_load_and_find_no_face_in_noise():
    finder, embedder = enrol_photo.load({"faces": {"min_detection_score": 0.5}})
    assert enrol_photo.check(PNG, finder, embedder, SETTINGS)["problems"] == ["No face was found."]
    vector = embedder.embed(cv2.resize(noise, (112, 112)))
    assert vector.shape == (512,) and np.linalg.norm(vector) == pytest.approx(1, abs=1e-5)

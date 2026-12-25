"""The folder command, against the real backend code on a real local port, with made-up embeddings."""
import json
import threading
import time

import pytest
import uvicorn

from api import worker
from scripts import enrol_batch, try_matching
from tests.api.test_faces import ASHA, RAVI, direction, near, photo
from tests.conftest import PASSWORD


@pytest.fixture
def backend(client, admin, monkeypatch):
    from api.main import app
    monkeypatch.setattr(worker, "check_photo", json.loads)
    server = uvicorn.Server(uvicorn.Config(app, port=0, lifespan="off", log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/api"
    server.should_exit = True
    thread.join()


def test_folder_is_enrolled_once(backend, admin, tmp_path, monkeypatch, capsys):
    for folder, base in (("FAC001 - Asha Rao", ASHA), ("fac002 - Ravi Menon", RAVI)):
        (tmp_path / folder).mkdir()
        for i in range(3):
            (tmp_path / folder / f"{i}.jpg").write_bytes(photo(near(base, 0.8)))
    (tmp_path / "FAC001 - Asha Rao" / "phone.heic").write_bytes(b"x")
    monkeypatch.setattr("sys.argv", ["enrol_batch.py", str(tmp_path), "--backend", backend])
    monkeypatch.setattr("getpass.getpass", lambda _: PASSWORD)

    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert enrol_batch.main() == 1 and admin.get("/api/people").json() == []

    monkeypatch.setattr("builtins.input", lambda question: "yes" if "agreed" in question else "admin")
    for _ in range(2):  # the second run must change nothing
        assert enrol_batch.main() == 0
        people = admin.get("/api/people").json()
        assert [(p["faculty_id"], p["name"], p["consent"], p["templates"]) for p in people] == [
            ("FAC001", "Asha Rao", True, 3), ("FAC002", "Ravi Menon", True, 3)]
    printed = capsys.readouterr().out
    assert "phone.heic: not a JPG or PNG" in printed and printed.count("already enrolled") == 6 and PASSWORD not in printed


def test_problems_with_the_folder_are_named(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["enrol_batch.py", str(tmp_path / "none")])
    assert enrol_batch.main() == 1 and "no folder" in capsys.readouterr().err
    monkeypatch.setattr("sys.argv", ["enrol_batch.py", str(tmp_path)])
    assert enrol_batch.main() == 1 and "no person folders" in capsys.readouterr().err


def test_trying_photos_kept_out_of_enrolment(backend, admin, conn, tmp_path, monkeypatch, capsys):
    def put(folder, *embeddings):
        (tmp_path / folder).mkdir(parents=True)
        for i, e in enumerate(embeddings):
            (tmp_path / folder / f"{i}.jpg").write_bytes(photo(e))
    put("enrol/FAC001 - Asha Rao", ASHA)
    put("enrol/FAC002 - Ravi Menon", RAVI)
    monkeypatch.setattr("getpass.getpass", lambda _: PASSWORD)
    monkeypatch.setattr("builtins.input", lambda question: "yes" if "agreed" in question else "admin")
    monkeypatch.setattr("sys.argv", ["", str(tmp_path / "enrol"), "--backend", backend])
    assert enrol_batch.main() == 0
    capsys.readouterr()

    put("try/FAC001", near(ASHA, 0.7), near(ASHA, 0.35))
    put("try/Unknown", direction())
    monkeypatch.setattr("sys.argv", ["", str(tmp_path / "try"), "--backend", backend])
    assert try_matching.main() == 0
    assert "2 right, 1 no name, 0 WRONG NAME, 0 not usable" in capsys.readouterr().out
    put("try/FAC002", near(ASHA, 0.7))  # someone else's face in Ravi's folder
    assert try_matching.main() == 1 and "1 WRONG NAME" in capsys.readouterr().out
    assert conn.execute("select count(*) as n from face_template").fetchone()["n"] == 2
    assert len(admin.get("/api/people").json()) == 2

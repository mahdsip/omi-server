import importlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("OMI_WEBHOOK_SECRET", "s3cret")
    monkeypatch.setenv("OMI_DATA_DIR", str(tmp_path))
    import receiver.main as m
    importlib.reload(m)
    return TestClient(m.app), tmp_path


def rows(tmp_path):
    return sqlite3.connect(tmp_path / "omi.db").execute(
        "SELECT kind, uid, session_id, payload, audio_path FROM events").fetchall()


def test_wrong_secret_is_404(client):
    c, p = client
    assert c.post("/hook/nope/memory", json={}).status_code == 404
    assert not (p / "omi.db").exists()


def test_memory_stored_verbatim(client):
    c, p = client
    body = {"id": "m1", "structured": {"title": "t"}}
    r = c.post("/hook/s3cret/memory?uid=u1", json=body)
    assert r.status_code == 200
    kind, uid, _, payload, _ = rows(p)[0]
    assert (kind, uid) == ("memory", "u1")
    assert json.loads(payload) == body


def test_transcript_session_and_idempotency(client):
    c, p = client
    h = {"Idempotency-Key": "k1"}
    c.post("/hook/s3cret/transcript?uid=u1&session_id=abc", json=[{"text": "hi"}], headers=h)
    r = c.post("/hook/s3cret/transcript?uid=u1&session_id=abc", json=[{"text": "hi"}], headers=h)
    assert r.json()["status"] == "duplicate"
    assert len(rows(p)) == 1 and rows(p)[0][2] == "abc"


def test_audio_written_to_disk(client):
    c, p = client
    c.post("/hook/s3cret/audio?uid=u1&sample_rate=16000", content=b"\x00\x01" * 10,
           headers={"Content-Type": "application/octet-stream"})
    audio_path = rows(p)[0][4]
    assert (p / audio_path).read_bytes() == b"\x00\x01" * 10


def test_day_summary(client):
    c, p = client
    c.post("/hook/s3cret/day-summary?uid=u1", json={"summary_json": {}})
    assert rows(p)[0][0] == "day_summary"

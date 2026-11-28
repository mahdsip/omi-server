import base64
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "lambda"))
import handler as h  # noqa: E402


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **kw):
        self.objects[Key] = (Body, kw)


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("OMI_BUCKET", "b")
    monkeypatch.setenv("OMI_WEBHOOK_SECRET", "s3cret")
    fake = FakeS3()
    monkeypatch.setattr(h, "_s3_client", fake)
    return fake


def ev(path, body="", query=None, headers=None, method="POST", b64=False):
    return {"rawPath": path, "queryStringParameters": query, "headers": headers or {},
            "body": body, "isBase64Encoded": b64,
            "requestContext": {"http": {"method": method}}}


def test_wrong_secret_and_route_and_method(s3):
    assert h.handler(ev("/hook/nope/memory"))["statusCode"] == 404
    assert h.handler(ev("/hook/s3cret/other"))["statusCode"] == 404
    assert h.handler(ev("/hook/s3cret/memory", method="GET"))["statusCode"] == 404
    assert s3.objects == {}


def test_memory_stored_verbatim(s3):
    body = json.dumps({"id": "m1"})
    r = h.handler(ev("/hook/s3cret/memory", body, {"uid": "u1"}))
    assert r["statusCode"] == 200
    (key, (data, _)), = s3.objects.items()
    assert key.startswith("events/memory/")
    env = json.loads(data)
    assert env["query"] == {"uid": "u1"} and json.loads(env["payload"]) == {"id": "m1"}


def test_idempotency_key_gives_same_object(s3):
    for _ in range(2):
        h.handler(ev("/hook/s3cret/transcript", "[]", {"uid": "u", "session_id": "a"},
                     {"Idempotency-Key": "k1"}))
    assert len(s3.objects) == 1


def test_audio_raw_bytes_and_uid_sanitised(s3):
    pcm = b"\x00\x01" * 10
    h.handler(ev("/hook/s3cret/audio", base64.b64encode(pcm).decode(),
                 {"uid": "../x", "sample_rate": "16000"}, b64=True))
    (key, (data, kw)), = s3.objects.items()
    assert key.startswith("audio/x/") and data == pcm
    assert kw["Metadata"]["sample_rate"] == "16000"


def test_day_summary(s3):
    h.handler(ev("/hook/s3cret/day-summary", "{}", {"uid": "u"}))
    assert next(iter(s3.objects)).startswith("events/day_summary/")

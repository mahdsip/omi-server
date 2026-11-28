"""Omi webhook receiver.

Stores every webhook Omi sends, unmodified, in SQLite (JSON events) and on disk
(raw audio chunks). No processing happens here on purpose.

The secret is a path segment: /hook/<secret>/<kind>. Omi does not sign webhooks
for self-registered integrations, so the URL is the only credential.
"""
import hmac
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

DATA_DIR = Path(os.environ.get("OMI_DATA_DIR", "./data"))
SECRET = os.environ.get("OMI_WEBHOOK_SECRET", "")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    received_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    uid TEXT,
    session_id TEXT,
    query TEXT NOT NULL,
    idempotency_key TEXT,
    payload TEXT,
    audio_path TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS events_idem
    ON events(kind, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS events_kind_time ON events(kind, received_at);
"""

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def _db() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA_DIR / "omi.db", timeout=10)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def _check(secret: str) -> None:
    if not SECRET or not hmac.compare_digest(secret.encode(), SECRET.encode()):
        # 404 so the endpoint is indistinguishable from a nonexistent route.
        raise HTTPException(status_code=404)


def _store(kind: str, request: Request, payload: str | None = None,
           audio_path: str | None = None) -> bool:
    q = dict(request.query_params)
    with closing(_db()) as con, con:
        cur = con.execute(
            "INSERT OR IGNORE INTO events (received_at, kind, uid, session_id, query,"
            " idempotency_key, payload, audio_path) VALUES (?,?,?,?,?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(), kind, q.get("uid"),
             q.get("session_id"), json.dumps(q),
             request.headers.get("idempotency-key"), payload, audio_path),
        )
        return cur.rowcount == 1


async def _json_event(kind: str, secret: str, request: Request) -> dict:
    _check(secret)
    body = (await request.body()).decode("utf-8", errors="replace")
    stored = _store(kind, request, payload=body)
    return {"status": "ok" if stored else "duplicate"}


@app.post("/hook/{secret}/memory")
async def memory(secret: str, request: Request):
    return await _json_event("memory", secret, request)


@app.post("/hook/{secret}/transcript")
async def transcript(secret: str, request: Request):
    return await _json_event("transcript", secret, request)


@app.post("/hook/{secret}/day-summary")
async def day_summary(secret: str, request: Request):
    return await _json_event("day_summary", secret, request)


@app.post("/hook/{secret}/audio")
async def audio(secret: str, request: Request):
    _check(secret)
    data = await request.body()
    uid = "".join(c for c in request.query_params.get("uid", "unknown")
                  if c.isalnum() or c in "-_")[:128] or "unknown"
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    rel = Path("audio") / uid / day / f"{time.time_ns()}.pcm"
    path = DATA_DIR / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)  # PCM16 little-endian; sample_rate is stored in `query`
    _store("audio", request, audio_path=str(rel))
    return {"status": "ok"}


@app.get("/health")
def health():
    return {"status": "ok"}

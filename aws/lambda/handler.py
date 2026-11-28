"""Omi webhook receiver for AWS Lambda (Function URL, payload format 2.0).

Writes every webhook unmodified to S3:
  events/<kind>/YYYY/MM/DD/<idempotency-hash or random>.json   (JSON envelope)
  audio/<uid>/YYYY/MM/DD/<timestamp>.pcm                       (raw PCM16 LE)

The secret is a path segment: /hook/<secret>/<kind>. Omi does not sign webhooks
for self-registered integrations, so the URL is the only credential.
Nothing is logged from the request (the path contains the secret).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone

KINDS = {"memory": "memory", "transcript": "transcript", "day-summary": "day_summary"}
_ROUTE = re.compile(r"^/hook/([^/]+)/(memory|transcript|day-summary|audio)/?$")
_s3_client = None


def _s3():
    global _s3_client
    if _s3_client is None:
        import boto3  # provided by the Lambda runtime
        _s3_client = boto3.client("s3")
    return _s3_client


def _resp(status: int, body: dict | None = None) -> dict:
    return {"statusCode": status, "headers": {"content-type": "application/json"},
            "body": json.dumps(body or {})}


def _safe(value: str, default: str = "unknown") -> str:
    cleaned = "".join(c for c in value if c.isalnum() or c in "-_")[:128]
    return cleaned or default


def handler(event, context=None):
    bucket = os.environ["OMI_BUCKET"]
    secret = os.environ.get("OMI_WEBHOOK_SECRET", "")
    if event.get("requestContext", {}).get("http", {}).get("method") != "POST":
        return _resp(404)
    m = _ROUTE.match(event.get("rawPath", ""))
    # Same 404 for bad route and bad secret: nothing to probe.
    if not m or not secret or not hmac.compare_digest(m.group(1).encode(), secret.encode()):
        return _resp(404)

    route = m.group(2)
    query = event.get("queryStringParameters") or {}
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    body = event.get("body") or ""
    raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
    now = datetime.now(timezone.utc)
    day = now.strftime("%Y/%m/%d")

    if route == "audio":
        uid = _safe(query.get("uid", ""))
        key = f"audio/{uid}/{day}/{time.time_ns()}.pcm"
        _s3().put_object(
            Bucket=bucket, Key=key, Body=raw, ContentType="application/octet-stream",
            Metadata={"sample_rate": _safe(query.get("sample_rate", ""), "unknown"),
                      "received_at": now.isoformat()})
        return _resp(200, {"status": "ok"})

    kind = KINDS[route]
    idem = headers.get("idempotency-key")
    name = hashlib.sha256(idem.encode()).hexdigest()[:32] if idem else f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
    envelope = {"received_at": now.isoformat(), "kind": kind, "query": query,
                "idempotency_key": idem, "payload": raw.decode("utf-8", errors="replace")}
    _s3().put_object(
        Bucket=bucket, Key=f"events/{kind}/{day}/{name}.json",
        Body=json.dumps(envelope).encode(), ContentType="application/json")
    return _resp(200, {"status": "ok"})

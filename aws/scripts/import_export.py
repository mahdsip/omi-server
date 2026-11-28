#!/usr/bin/env python3
"""Import an Omi account export (omi-export.json) into the webhook S3 bucket.

  conversations -> events/memory/YYYY/MM/DD/import-<id>.json  (same envelope as the webhook)
  other lists   -> export/<section>/<id>.json
  profile       -> export/profile.json

Keys derive from item ids, so re-running overwrites instead of duplicating.
Usage: import_export.py EXPORT.json BUCKET [--apply]   (dry run without --apply)
Credentials: standard AWS environment/profile.
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone

SKIP_EMPTY = True


def day_of(item, *fields):
    for f in fields:
        v = item.get(f)
        if isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}", v):
            return v[:10].replace("-", "/")
    return "unknown-date"


def safe(s):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(s))[:128]


def iter_objects(d):
    uid = next((m.get("uid") for m in d.get("memories", []) if m.get("uid")), None)
    now = datetime.now(timezone.utc).isoformat()
    for i, c in enumerate(d.get("conversations", [])):
        cid = safe(c.get("id") or f"noid-{i}")
        env = {"received_at": now, "kind": "memory", "imported": True,
               "query": {"uid": uid} if uid else {}, "idempotency_key": None,
               "payload": json.dumps(c, ensure_ascii=False)}
        yield (f"events/memory/{day_of(c, 'created_at', 'started_at')}/import-{cid}.json", env)
    if d.get("profile"):
        yield ("export/profile.json", d["profile"])
    for section, value in d.items():
        if section in ("conversations", "profile", "export_complete"):
            continue
        if isinstance(value, list):
            for i, item in enumerate(value):
                key = safe(item.get("id") or item.get("review_id") or f"{i:06d}") if isinstance(item, dict) else f"{i:06d}"
                yield (f"export/{section}/{key}.json", item)
        elif isinstance(value, dict):
            for sub, lst in value.items():
                if isinstance(lst, list):
                    for i, item in enumerate(lst):
                        key = safe(item.get("id") or item.get("review_id") or f"{i:06d}") if isinstance(item, dict) else f"{i:06d}"
                        yield (f"export/{section}/{sub}/{key}.json", item)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("export")
    ap.add_argument("bucket")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    d = json.load(open(a.export))
    if not d.get("export_complete"):
        sys.exit("export_complete is not true; refusing to import a partial export")
    s3 = None
    if a.apply:
        import boto3
        s3 = boto3.client("s3")
    counts, nbytes, seen = Counter(), 0, set()
    for key, obj in iter_objects(d):
        if key in seen:
            sys.exit(f"duplicate key generated: {key}")
        seen.add(key)
        body = json.dumps(obj, ensure_ascii=False).encode()
        counts["/".join(key.split("/")[:2] if key.startswith("export/") else key.split("/")[:2])] += 1
        nbytes += len(body)
        if s3:
            s3.put_object(Bucket=a.bucket, Key=key, Body=body, ContentType="application/json")
    for k, n in sorted(counts.items()):
        print(f"{n:6d}  {k}")
    print(f"total {sum(counts.values())} objects, {nbytes/1e6:.1f} MB", "(uploaded)" if s3 else "(dry run)")


if __name__ == "__main__":
    main()

# omi-server

Data sovereignty for an Omi wearable, in two steps.

1. **Step 1:** receive every Omi webhook on infrastructure I control and store it unmodified.
2. **Step 2 (later):** run my own Omi backend so processing never touches Omi's servers.

## Step 1: two interchangeable receivers

Both accept the same four webhooks on the same URL shape (`/hook/<secret>/<kind>`), so switching between them, or running both, only means changing the URLs in the Omi app.

| | `aws/` (implemented first) | `raspberry/` |
|---|---|---|
| Runs on | Lambda Function URL + S3 | FastAPI + SQLite on a Raspberry Pi |
| Public exposure | Function URL (public HTTPS) | Tailscale Funnel |
| Storage | S3: `events/<kind>/YYYY/MM/DD/*.json`, `audio/<uid>/YYYY/MM/DD/*.pcm` | `data/omi.db` + `data/audio/` |
| Cost | ~2-5 USD/month | electricity |
| Availability | independent of home network | depends on the Pi and Funnel |

### Omi settings (Developer Settings in the app)

| Omi setting | URL |
|---|---|
| Memory Creation Webhook | `https://<host>/hook/<secret>/memory` |
| Real-Time Transcript Webhook | `https://<host>/hook/<secret>/transcript` |
| Audio Bytes Webhook | `https://<host>/hook/<secret>/audio,60` (`,60` = Omi buffers 60 s, then sends the audio as a burst of 1-second chunks) |
| Day Summary Webhook | `https://<host>/hook/<secret>/day-summary` |

Webhooks are sent by Omi's backend, not by the phone, so a tailnet-only address cannot work: the backend refuses private hosts. Both options therefore use a public HTTPS URL. Omi does not sign webhooks for self-registered integrations, so the secret in the path is the only credential. Wrong secret, wrong route and wrong method all return 404.

Limits of what Omi sends:
- Real-time transcript and audio arrive only during a live-listen session. Conversations uploaded later from the device's offline storage arrive only through the memory webhook.
- The day summary is sent only on days with transcribed conversations and needs a timezone set in the app.
- Retries carry an `Idempotency-Key` header, used to avoid duplicates.

### Option A: AWS (Lambda + S3)

Requires Terraform and AWS credentials. Nothing is created until `apply`.

```bash
cd aws/terraform
cp terraform.tfvars.example terraform.tfvars   # set region (leave aws_profile unset when exporting credentials)
terraform init
# Profiles created with `aws login`/SSO are not read by the Terraform provider: export short-lived credentials first
eval "$(aws configure export-credentials --profile <profile> --format env --region <region>)"
terraform plan
terraform apply
terraform output -json omi_webhook_urls        # contains the secret
```

What it creates: a private S3 bucket (public access blocked, SSE, audio moves to Glacier Instant Retrieval after 30 days), a Python 3.12 arm64 Lambda with write-only access to that bucket, a Function URL, a 14-day log group and an optional monthly budget alert (`budget_email`).

Notes:
- The Terraform state holds the webhook secret in plain text. It is git-ignored; keep it local or in an encrypted backend.
- `reserved_concurrency` caps parallel executions as a cost guard. New AWS accounts cannot use it until the concurrency limit is raised, so it defaults to unreserved.
- The Lambda never logs request data.
- Tests: `pip install pytest && pytest aws/tests`.

### Option B: Raspberry Pi with Tailscale

```bash
cd raspberry
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # set OMI_WEBHOOK_SECRET
set -a; . ./.env; set +a
.venv/bin/uvicorn receiver.main:app --host 127.0.0.1 --port 8787 --no-access-log
tailscale funnel --bg 8787
```

Run as a service with `omi-receiver.service.example`. Tests: `pip install -r requirements-dev.txt && pytest`.

## Privacy

Never commit `.env`, `*.tfvars`, Terraform state, `data/`, real hostnames or IPs. The stored data is personal; back it up to `pidata` and keep S3 only as a buffer if sovereignty requires it.

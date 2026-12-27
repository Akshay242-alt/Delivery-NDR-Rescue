# Dellivery NDR Rescue

A working FDE pilot that recovers failed cash-on-delivery shipments through an original customer chat, a multilingual agent, reliable TMS write-back and an operator rescue desk.

**Stack:** FastAPI, SQLite, HTTPX, vanilla JS/CSS, Python. No external LLM API or model inference spend; deterministic intent recognition, explicit confirmations and a write-ahead outbox.

## What is implemented

- English, Hindi script, Hinglish and Tamil script chat for all five NDR reasons.
- New delivery date and slot, corrected address/landmark and live PIN serviceability, prepaid payment-link request, RTO and STOP.
- No write without customer confirmation except STOP; no unauthorized promises; polite abuse closure and unrelated-input redirect.
- Stable idempotency keys, 30 requests/minute per tenant, exponential backoff with jitter, Retry-After, paginated NDR polling and optional webhook.
- Durable SQLite conversation state, timeline and pending mutation outbox; reminder then human queue.
- Live desk with filters, chat view, per-shipment timeline, takeover and operator reply, metrics.
- Exact evaluation API contract, gated by EVAL_ENABLED. Optional per-brand languages, permitted actions and greeting tone.
- Offline organizer dataset evaluation and automated tests.

## Quick start (Python 3.12+)

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Set environment variables and start **one** worker.

Linux/macOS:
```bash
export EVAL_ENABLED=true
export OPS_KEY=local-demo-token
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Windows PowerShell:
```powershell
$env:EVAL_ENABLED="true"
$env:OPS_KEY="local-demo-token"
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open **http://127.0.0.1:8000/**. Click **Access** and enter your OPS_KEY. API docs at /docs; /health confirms whether evaluator hooks are enabled.

### Get your own TMS tenant

Use the organizer's sandbox. Do not commit or share the returned API key.

```bash
curl -X POST https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants \
  -H "Content-Type: application/json" \
  -d '{"name":"My Dellivery rescue pilot"}'
```

PowerShell:
```powershell
$tenant = Invoke-RestMethod -Method Post -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants" -ContentType "application/json" -Body '{"name":"My Dellivery rescue pilot"}'
$tenant.api_key
```

Paste the API key into **Sandbox setup** to import open NDR events. Or click **New test shipment**, choose a reason and language, enter the key, and open its customer chat from the detail panel. Each fresh NDR is real in the sandbox.

For automatic polling, set TMS_API_KEY to the tenant key and POLL_ENABLED=true before starting. The open NDR feed is paginated and imports up to 2,000 events per sync. Data is isolated per tenant key. Full import can take over a minute; use 20 events for quick demonstrations. Optional webhook endpoint is /api/webhooks/tms with configured WEBHOOK_SECRET and X-Webhook-Secret; polling remains the reliable source.

## Evaluator API (exact endpoints)

Enable EVAL_ENABLED=true.

### 1. Start
```http
POST /api/eval/conversations
Content-Type: application/json

{"awb":"<sandbox AWB>","tms_api_key":"<sandbox key>"}
```
Response:
```json
{"conversation_id":"...","messages":[{"text":"..."}]}
```

### 2. Send customer message
```http
POST /api/eval/conversations/<conversation_id>/messages
Content-Type: application/json

{"text":"Tomorrow morning"}
```
Response:
```json
{"messages":[{"text":"Please confirm: ..."}]}
```
Then send {"text":"Yes, correct"} to authorize the write. Response is sent after TMS mutation attempt and retries; if unavailable, it reports pending instead of claiming success. A worker safely replays pending writes. STOP invokes opt-out and suppresses further replies.

## Deployment (Render)

1. **Create a new public GitHub repository** after challenge brief unlock. Do not include the original pilot dataset, .env, SQLite files or keys.
2. Push this project, including render.yaml. If using GitHub CLI on your own PC, run gh auth login, then gh repo create dellivery-ndr-rescue --public --source=. --remote=origin --push once the initial commit exists.
3. On [Render](https://dashboard.render.com/), select New → Web Service, connect repo, choose Python and Free plan for demo. Or use New → Blueprint to apply render.yaml.
4. Manual settings:

| Setting | Value |
|---|---|
| Build command | pip install -r requirements.txt |
| Start command | uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-access-log |
| Health check | /health |
| EVAL_ENABLED | true |
| OPS_KEY | Strong random token; copy it for walkthrough |
| POLL_ENABLED | false (set true + TMS_API_KEY to poll demo tenant) |
| DB_PATH | data/rescue.sqlite3 |

5. When deployed, open service URL and /health. Verify evaluator enabled. Create fresh sandbox event, send localized customer message then confirmation, verify shipment in TMS. Submit **public GitHub repo URL and live Render URL**.

**Important:** free Render instances can sleep and have ephemeral files. For retention across restarts, use a paid persistent disk and set DB_PATH to the mounted disk or migrate to managed Postgres. Keep one worker for this MVP. Do not put secrets in code/GitHub. Use OPS_KEY in deployed demos. Evaluation flag is intentionally enabled for the challenge, not a production authentication design. [Render FastAPI guide](https://render.com/docs/deploy-fastapi) · [persistent disk documentation](https://render.com/docs/disks).

## Testing and evaluation

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python scripts/evaluate.py /path/to/sample_conversations.jsonl --verbose
```

Offline evaluation checks gold outcomes plus dates, slots and address/PIN fields using mock TMS and a fixed Monday anchor. Organizers' data are not distributed in this repo. See [evaluation evidence](docs/evaluation.md) for measured results and real sandbox smoke tests.

## Runtime configuration

| Env var | Description | Default |
|---|---|---|
| EVAL_ENABLED | Enable exact evaluation endpoints | false |
| TMS_BASE_URL | Sandbox API base | Organizer URL |
| TMS_API_KEY | Optional key for auto-poll/demo | unset |
| OPS_KEY | Operator token | unset (local demo only) |
| DB_PATH | Private SQLite file | data/rescue.sqlite3 |
| POLL_ENABLED | Auto-poll if key provided | true |
| POLL_INTERVAL_SECONDS | Poll delay after completed pass | 120 |
| REMINDER_SECONDS | Wait before single reminder | 1800 |
| ESCALATE_SECONDS | Additional wait before ops | 3600 |
| BRAND_CONFIG_PATH | Optional JSON brand config | unset |
| WEBHOOK_SECRET | Optional webhook auth | unset |

For accelerated non-reply demo, set REMINDER_SECONDS=10 and ESCALATE_SECONDS=10 before running locally. Worker wakes every 5 seconds. Keep realistic values for pilot.

See config/brands.example.json: override allowed actions/languages per brand, plus formal/friendly intro tone. STOP always overrides brand policy.

## Design & scope

[Discovery note (M1)](docs/discovery.md) · [Architecture](docs/architecture.md) · [Walkthrough guide](docs/walkthrough.md) · [Evaluation evidence](docs/evaluation.md)

Contacted means application started customer-side chat, not sent a real WhatsApp message. Resolved includes terminal outcomes (including refusal/opt-out/abuse). Rescued % is confirmed re-attempt/address/prepaid actions / contacted chats: a proxy, **not actual delivery or realized freight savings**. Third-party model fee per rescue is ₹0; hosting, channel, and operator costs are not yet measured.

This is a pilot, not production. No real outbound voice, WhatsApp Business integration, online payment collection, or automatic refund. One confirmed action per NDR is default; STOP remains available after resolution. Unknown phrases are clarified rather than guessed. Raw chat stays in private DB; no PII sent to a model or printed in application logs. Persistent storage, stronger authentication, encryption and cross-process rate limiting required before real-world use.

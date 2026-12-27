# Architecture & state model

```mermaid
flowchart LR
  TMS[TMS sandbox] -->|Open NDR polling or webhook| Ingest[Ingest and deduplicate]
  Ingest --> S[(SQLite)]
  S --> Agent[Multilingual deterministic agent]
  Customer[Customer web chat or evaluator] <-->|Messages| Agent
  Agent --> Validate[Date, slot, PIN and policy checks]
  Validate --> Confirm[Explicit user confirmation]
  Confirm --> Outbox[(Durable write-ahead outbox)]
  Outbox -->|Stable Idempotency-Key and retry| TMS
  Agent --> S
  Outbox --> S
  S --> Ops[Live operations console]
  Ops -->|Takeover or operator reply| Agent
```

## State model
- **collect**: language-aware prompt, gather required fields in a draft, no mutation.
- **confirm**: display the exact proposed outcome, awaiting explicit yes/correction.
- **writing**: persist immutable action and payload before the first call. Transient failures keep the action pending. Maintenance replays the same idempotency key. Success is not claimed until TMS acknowledges.
- **closed**: resolved, returned, opted out, or ended politely.
- **human**: operator takes over after no reply, permanent failure, brand restriction, or manual takeover; agent stops responding. Operator can release it.
- STOP is a global priority; it blocks chat locally, including operator replies, and calls TMS opt-out. Pending mutations for a blocked contact are not replayed.

## Failure-handling contract
NDR uniqueness is tenant hash + NDR ID. API keys stay in private server-side SQLite; never printed. The outbox uses an action-specific hash derived from the NDR ID, not message text or an incrementing retry counter. If TMS accepted a write but the response was lost, the next request contains the same idempotency key and persisted payload. No new reschedule can be emitted for the same NDR/action. One process is supported: conversation locks and rate limiter are process-local; SQLite provides transactions. Sandbox deduplication is the final defense.

Polling follows next_page and imports open NDRs once; the existing database prevents repeated contacts. The optional webhook receiver requires a shared secret and configured tenant; polling is primary because the brief says webhooks can be lost. Only enable webhook delivery if sender can provide the secret.

## Data protection
No external LLM or transcription service. Raw conversations and validated address fields stay in private SQLite, accessed through token-protected ops endpoints or unguessable customer-chat URL. Listing never exposes TMS keys or drafts. No raw bodies, transcripts, phone or address in logs; TMS logs only HTTP status and retry attempt. Contact opt-out uses tenant-specific keyed HMAC of phone, rather than retaining the number. Deploy with HTTPS and OPS_KEY. Customer bearer links and evaluator flag are pilot conveniences, not production identity. Production requires encrypted storage, retention policy, access auditing, secrets management, channel authentication and tenant-specific roles.

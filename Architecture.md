# Dellivery NDR Rescue — Architecture

## 1. Overview

Dellivery NDR Rescue is an AI-assisted delivery recovery system that
contacts customers after a non-delivery report (NDR), identifies the
reason for failure, collects a confirmed resolution, and updates the
Transport Management System (TMS).

The architecture prioritizes reliable write-backs, multilingual
conversations, customer consent, and operational visibility.

## 2. System architecture

``` mermaid
flowchart LR
    TMS[TMS Sandbox] -->|Poll NDR events| I[Ingestion Service]
    I --> O[Conversation Orchestrator]
    O --> C[Conversation State Machine]
    C --> A[Customer Chat API]
    A --> W[WhatsApp-style Web Chat]
    C -->|Confirmed outcome| Q[Write-back Queue]
    Q -->|Idempotent API request| TMS
    O --> DB[(SQLite Database)]
    C --> DB
    Q --> DB
    DB --> OPS[Operations Console]
    OPS -->|Human takeover| C
    S[Reminder Scheduler] --> C
```

## 3. Technology stack

| Component            | Technology                            |
|----------------------|---------------------------------------|
| Backend              | Python, FastAPI                       |
| Database             | SQLite                                |
| HTTP integration     | httpx                                 |
| Customer interface   | HTML, CSS, JavaScript                 |
| Operations dashboard | HTML, CSS, JavaScript                 |
| Conversation engine  | Rule-based multilingual state machine |
| Testing              | pytest                                |
| Deployment           | Docker, Render                        |

## 4. Core components

### 4.1 NDR ingestion service

The ingestion service retrieves failed shipments from the TMS through
polling. It supports pagination and tracks previously processed NDR
events to avoid duplicate conversations.

Each event is associated with a shipment AWB and failure reason.

### 4.2 Conversation orchestrator

The orchestrator creates and manages a conversation for each eligible
shipment. It selects the initial workflow based on the NDR reason:

- Customer unreachable: offer a new delivery slot.
- Incorrect address: collect the corrected address, PIN code and
  landmark.
- Not ordered: clarify whether the customer recognizes the shipment.
- Delivery refused: confirm whether the customer wants to refuse
  delivery.
- Cash-on-delivery concern: offer prepaid conversion if allowed by brand
  policy.

The orchestrator records state transitions and prevents duplicate active
conversations for the same shipment.

### 4.3 Conversation state machine

Each conversation follows an explicit lifecycle:

``` mermaid
stateDiagram-v2
    [*] --> OPEN
    OPEN --> COLLECTING: Customer replies
    OPEN --> REMINDER_SENT: Reminder due
    COLLECTING --> AWAITING_CONFIRMATION: Outcome collected
    AWAITING_CONFIRMATION --> COLLECTING: Customer corrects details
    AWAITING_CONFIRMATION --> WRITE_PENDING: Customer confirms
    WRITE_PENDING --> RESOLVED: TMS update succeeds
    COLLECTING --> HUMAN_TAKEOVER: Escalation
    OPEN --> OPTED_OUT: STOP
    COLLECTING --> OPTED_OUT: STOP
    OPEN --> CLOSED: No response after reminder
```

The state machine supports English, Hindi, Hinglish and Tamil. It uses
deterministic intent matching for operational actions so that critical
decisions do not depend on unrestricted language-model output.

### 4.4 TMS client

The TMS client centralizes all external API calls.

Responsibilities:

- Exponential backoff for transient HTTP failures.
- Retry handling for rate-limit responses.
- Request pacing within the sandbox limit of 30 requests per minute.
- Pagination for shipment and NDR retrieval.
- Stable idempotency keys for repeated write-back attempts.
- Validation of shipment identifiers and serviceability before mutation.

A timeout does not necessarily mean the TMS rejected a request.
Therefore, retries must reuse the same idempotency key and payload
rather than creating a new operation.

### 4.5 Write-back queue

Confirmed customer outcomes are stored before transmission to the TMS.

Supported outcome types:

- Delivery re-attempt scheduled.
- Delivery address corrected.
- Prepaid conversion requested.
- Return-to-origin confirmed.
- Customer communication opt-out.

Each write-back contains a stable operation identifier, shipment AWB,
outcome type, payload, status, retry count and timestamps.

A successful TMS response marks the operation as completed. Transient
failures remain eligible for retry without creating a second reschedule.

### 4.6 Timeline and persistence

The database maintains an auditable timeline for each shipment.

Timeline events include:

- NDR received.
- Conversation started.
- Customer message received.
- Agent response generated.
- Reminder sent.
- Customer confirmation received.
- TMS write-back attempted and completed.
- Human takeover.
- Conversation closed.

For a single-instance pilot, SQLite provides lightweight persistence.
Production deployment should use a managed PostgreSQL database or
persistent storage.

### 4.7 Operations console

The operations console provides:

- Shipment and conversation lists.
- Filtering by status, failure reason and language.
- Conversation and shipment timeline views.
- Human takeover.
- Manual resolution controls.
- Contacted, resolved and rescued metrics.
- Time-to-resolution reporting.

Human takeover disables automated replies until the conversation is
explicitly returned to automation.

### 4.8 Reminder scheduler

The scheduler checks for conversations awaiting a customer response and
sends at most one reminder according to configured timing.

Customers who do not respond after the reminder are marked as unresolved
or escalated according to operational policy.

## 5. Customer safety and privacy

- Phone numbers, names and full addresses are masked in application
  logs.
- Sensitive customer data is excluded or redacted before any external
  language-model processing.
- STOP immediately opts the customer out of further automated
  communication.
- The agent never promises refunds, discounts or compensation.
- Shipment-changing actions require explicit customer confirmation.
- Abusive conversations are closed politely or escalated to human
  support.
- Brand configuration controls permitted actions, languages and
  communication tone.

## 6. Evaluation API

Evaluation endpoints are enabled only when `EVAL_ENABLED=true`.

### Start conversation

`POST /api/eval/conversations`

``` json
{
  "awb": "SHIPMENT_AWB",
  "tms_api_key": "TENANT_API_KEY"
}
```

Response:

``` json
{
  "conversation_id": "conversation-id",
  "messages": [
    {"text": "Hello, I can help resolve your delivery issue."}
  ]
}
```

### Send customer message

`POST /api/eval/conversations/{id}/messages`

``` json
{
  "text": "Please deliver tomorrow morning."
}
```

The endpoint returns after processing the message and any resulting TMS
write-back attempt.

``` json
{
  "messages": [
    {"text": "Please confirm delivery tomorrow morning."}
  ]
}
```

## 7. Reliability and idempotency

The critical reliability requirement is avoiding duplicate shipment
mutations when the TMS successfully processes a request but its response
is lost.

The design uses:

1.  Persist the intended operation before sending it.
2.  Generate a stable idempotency key for that operation.
3.  Send the request to the TMS.
4.  Retry transient failures using the same key and payload.
5.  Mark the operation completed after success or successful
    reconciliation.

This provides duplicate-resistant write-back behavior. True end-to-end
exactly-once processing depends on the TMS honoring its idempotency
contract.

## 8. Metrics

- **Contacted:** unique shipments receiving an initial customer message.
- **Resolved:** conversations with a completed, recorded operational
  outcome.
- **Rescued:** failed shipments recovered through a successful
  re-attempt or another explicitly defined successful recovery outcome.
- **Rescue rate:** rescued shipments divided by eligible NDR shipments.
- **Re-attempt success rate:** successfully delivered re-attempts
  divided by completed re-attempts.
- **Time to resolve:** elapsed time from NDR ingestion to confirmed
  resolution.
- **RTO rate:** shipments returned to origin divided by eligible
  shipments.
- **Cost per rescued shipment:** total operational and infrastructure
  cost divided by rescued shipments.

The distinction between a scheduled re-attempt and an actual successful
delivery must be maintained.

## 9. Deployment and limitations

The pilot is deployed as a single FastAPI service with the customer
interface, operations console and background workers.

Configuration is supplied through environment variables, including
evaluation mode, operations authentication and TMS connection settings.
Credentials must never be committed to the repository.

SQLite is appropriate for a single-instance pilot but is not suitable
for horizontally scaled workers. Free hosting may also use ephemeral
storage. A production deployment should use PostgreSQL, a durable job
queue, secure authentication, webhook verification and monitoring.

This architecture deliberately prioritizes correctness and operational
reliability over an unconstrained autonomous AI agent.

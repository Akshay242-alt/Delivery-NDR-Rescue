# Walkthrough cheat sheet

## 3-minute demo
1. Open Ops console; enter OPS_KEY through **Access** if configured.
2. **Sandbox setup** → paste sandbox key (or leave blank if configured as TMS_API_KEY). Import 20 open NDRs. Filter by reason/language. For a clean exercise, use **New test shipment**.
3. Create an unreachable shipment in Hindi. Open customer chat; send “कल सुबह भेज दीजिए।” The agent proposes the exact date and morning in Hindi. Send “हाँ, सही है”. Check timeline for confirmation, queued write, and successful TMS ack.
4. Create address issue: “Flat 12, Green Park, near SBI ATM, pincode 12345”. Show it rejects the PIN. Correct it to a live serviceable PIN such as 400021; confirm. TMS stores correction.
5. Create COD-not-ready case: “UPI link bhej do”, then “haan sahi hai”. TMS records PAYMENT_LINK_SENT (payment remains pending).
6. Send STOP on another chat. Then message again via API; there are no further replies.
7. Take over active conversation from Ops, send an operator message, show the agent stays silent. Release to agent. Inspect metrics and timeline.

Use any date in the next three days that is not Sunday. If tomorrow is Sunday, choose another date.

## Wrong reschedule role-play
“Ritu, I'm sorry. A wrong date means a second failed attempt, an unhappy customer and potentially a courier penalty. I'll immediately stop automation on the affected shipment and let Fatima take over, check the confirmed customer text, stored draft, idempotency key and TMS timeline. I won't reschedule blindly. If a correction is needed, I'll get the customer's explicit confirmation and work with the TMS owner to cancel/replace the mistaken booking safely. I'll reconcile other affected shipments, identify whether date interpretation, stale context or a TMS write caused the error, and add a regression test before re-enabling that path. I'll report the impact and corrective action, not hide it.”

## Trade-offs
- Deterministic multilingual classifier and state machine fit the time box, keep PII out of a model and protect consequential actions. Unfamiliar phrasings may need clarification.
- Chat is a web channel, not actual WhatsApp. It exercises the same evaluator and orchestrator.
- SQLite/outbox and single worker deliver a pilot. PostgreSQL, durable workers, distributed per-key rate limiter, authenticated channels and secrets management are next.
- Rescued measures accepted corrective actions, not actual delivered parcels.
- Free Render can sleep/restart and lose SQLite data; persistent disk or managed DB required for durable operation. Stable remote idempotency key protects duplicate write replay if local state is lost.

## Week-one metrics
NDR volume and reason/language mix; contact within 30 minutes; customer response; resolution latency; action success and retries; wrong-action audit; re-attempt delivery success; RTO rate versus matched control; escalation/opt-out; fully loaded cost per delivered rescue. Model inference cost is zero, not total service cost. Audit pending/failed writes and zero double bookings daily.

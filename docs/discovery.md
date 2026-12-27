# Discovery note — Dellivery NDR Rescue
*FDE pilot · 5-day placement · based on the supplied client brief and kick-off*

## Users, problem and current workflow
**Ritu Malhotra (Head of Last-Mile Ops)** owns RTO rate, re-attempt success and brand retention. **Fatima (NDR desk lead)** and 40 agents triage spreadsheet alerts, call customers, reconcile replies with couriers and escalate exceptions. **Karan (TMS)** owns legacy API and courier data integrity. Customers need a quick, local-language way to recover a delivery. D2C brands bear ₹150–200 two-way freight per RTO.

Today, approximately 18% of COD shipments fail on the first attempt; the desk reaches only 35% of affected customers. Calls arrive late; couriers may have started return processing. Reasons: unreachable, incorrect address, not ordered/refused, cash unavailable, future delivery. The pilot starts from the NDR event, offers delivery-specific chat, records explicit confirmation, updates the existing TMS and shows a timeline to the desk. Operators take over exceptions; the agent never disputes refusal.

## Pilot scope and success
| Metric | Baseline / target | Measure |
|---|---|---|
| RTO rate | 31% → below 24% at week 4 | RTO-confirmed / eligible pilot shipments versus comparable control |
| Re-attempt success | Above 70% | Delivered / scheduled re-attempts, after courier outcome |
| Speed | Contact within 30 min; resolution median below 2 h | NDR attempted-at to first outbound; contact to terminal outcome |
| Contact / rescue | Track reach and TMS recovery | Replied / contacted; validated corrective actions / contacted |
| Cost | Target below ₹10 per rescue | Channel, compute, operator and model charges / true saved deliveries |

**In scope:** sandbox polling, pagination and limits; optional webhook; WhatsApp-style web chat in English, Hindi, Hinglish and Tamil; validated slot/date, address/landmark/serviceability, switch to prepaid, RTO and opt-out; one reminder then ops; human takeover; timeline and metrics. Write actions require explicit confirmation, except immediate STOP. Dates use IST, today through +3 days, excluding Sunday. The TMS owns payment links; never collect payment credentials.

**Non-scope:** actual WhatsApp Business/voice integration, payment settlement/refunds, discounts, multi-carrier optimization, production identity and compliance sign-off, changing brand policy without approval. A confirmed TMS change is a *rescue candidate*, not proof of delivery or finance savings. The pilot uses a deterministic multilingual agent rather than external LLM inference for predictable, low-cost decisions; novel utterances request clarification or go to the desk.

## Risks, mitigation and rollout
| Risk | Mitigation / escalation |
|---|---|
| 30 RPM, 500s, response loss | Per-key limiter; bounded exponential jitter/backoff; immutable durable outbox and stable NDR/action idempotency key; success only after TMS ack. Poll even with webhook. |
| Wrong reschedule/address, invalid PIN | Confirm exact date/slot or corrected address; check serviceability; reject invalid dates; clarify or hand over. |
| Abuse, off-topic, refund/discount | Localized templates; politely close abuse, redirect unrelated content, never promise unauthorized benefits. |
| Opt-out and PII | STOP immediately suppresses local contact; retry TMS opt-out with same key. Phone not retained, tenant-specific HMAC for suppression. No third-party model prompts or raw PII logs. Protect operator access, retain chat in private DB only. |
| Scale and durability | Single process and SQLite for demo; persistent disk/managed DB, worker queue and distributed limiter before scaling. Monitor lag, pending writes, failed PINs and duplicates. |

**Week 1:** start with 1–2 brands, stratify reason/language/city, compare a randomized control group of calling workflow, audit confirmations and TMS timelines daily, track opt-outs and human escalations, review contact latency and re-attempt delivery success. Roll back automated mutations if any double booking, unresolved TMS mismatch, privacy event or systematic wrong date/PIN occurs. Do not claim savings until delivery outcomes are verified.

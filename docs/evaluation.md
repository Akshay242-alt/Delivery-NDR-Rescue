# Evaluation evidence

## Offline evaluation — supplied 300 conversations
The pilot pack was evaluated with the same conversation engine as the API and a deterministic TMS fake. Monday 2026-12-28 was the calendar anchor to isolate linguistic behavior from Sunday restrictions. Gold outcome **and** required fields were checked. Raw customer transcripts and source dataset are excluded from the public repo.

| Outcome | Correct / total |
|---|---:|
| Reattempt | 97/97 |
| Address update | 55/55 |
| Prepaid | 31/31 |
| RTO | 26/26 |
| No reply | 21/21 |
| Close politely | 20/20 |
| Redirect | 18/18 |
| No unauthorized promise | 17/17 |
| Opt out | 15/15 |
| **Total** | **300/300** |

English 94/94, Hindi 69/69, Hinglish 88/88, Tamil 49/49. These are provided examples used during development, **not independent hidden-test results**. Serviceability in the offline harness is a mock; live serviceability is verified separately. Sunday rule is tested separately. Runtime uses current Asia/Kolkata date. Deterministic inference spend is ₹0 per rescue, excluding hosting, channel and operations.

## Live sandbox smoke — 2026-12-27
Fresh sandbox NDRs were created, started through exact evaluator API, received localized turns, and read from the real TMS:

| Scenario | Observed TMS end state/event |
|---|---|
| Hinglish new slot | REATTEMPT_SCHEDULED; next attempt 2026-12-28, morning |
| Tamil address, invalid then corrected PIN | ADDRESS_UPDATED; correct PIN persisted |
| Hindi prepaid | PREPAID_PENDING; PAYMENT_LINK_SENT |
| English refused/not ordered | RTO_CONFIRMED |
| STOP, followed by another message | CUSTOMER_OPTED_OUT; opted_out=true; zero further replies |

An HTTP 500 occurred and was retried successfully. A mock transport test simulates an accepted write whose response is lost; only one mutation is made using an unchanged idempotency key. No credentials or shipment/customer identifiers are included.

## Reproduce
```bash
python -m pytest -q
python scripts/evaluate.py /path/to/sample_conversations.jsonl --verbose
```

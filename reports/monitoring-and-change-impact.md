# Monitoring report and change impact analysis (stage 14)

## Local metrics report

Commands: `python demo.py` then `python report.py` (on a fresh `demo.db`).

Output of the run on 2026-11-30:

```
approval_granted 1
awaiting_approval 1
executing 2
received 2
refund_committed 2
succeeded 2
unknown 1
refunds: 2
refunds without refund_committed: []
orders with more than one refund: []
requests still in doubt: []
```

`report.py` extends the given snippet with three checks:

| Check | Requirement | Demo result |
|---|---|---|
| refunds without a `refund_committed` event | R5 | none |
| orders with more than one refund | R4 | none |
| requests still UNKNOWN or EXECUTING | R7 | none (the lost reply was reconciled) |

Two detectors are themselves tested: `test_report_detects_injected_anomalies`
writes a refund past the Gateway and the report finds it (R5);
`test_unknown_without_receipt_is_never_executed_again` leaves a request in
doubt and the report lists it. The R4 detector
(`orders_with_multiple_refunds`) cannot fire while `refunds.order_id` is UNIQUE;
it is kept as a second line in case the constraint is dropped or the refunds
move to a store without it (e.g. an external provider), and it is not exercised
by a test.

### Why a zero is not a proof of safety

A counter that shows 0 says only: in the data we measured, for the scenarios
we ran, no violation was recorded. It depends on

- **completeness of measurement** — a refund written by a path that also skips
  the event, or into another store, or a metric query with a bug, gives 0 as well;
- **coverage of scenarios** — the demo makes six calls (four `run`, one `grant`, one `reconcile`); concurrency, clock skew,
  a second process, a schema change were not exercised;
- **the window** — 0 today says nothing about tomorrow's data.

That is why the safety properties are enforced structurally (single writer,
PRIMARY KEY / UNIQUE, one transaction, recheck at the Gateway) and the report
is a second line that detects drift, not the guarantee itself.

## Change impact analysis: TTL 180 s → 60 s (not implemented)

R3 changes from "valid for 180 seconds" to "valid for 60 seconds".

| Area | File / item | Impact |
|---|---|---|
| Requirement | `models/system-definition.json`: `approval_ttl_seconds`, text of R3 | change 180 → 60 |
| Code | `policy.py`: `TTL = 180` | change to 60. `grant` (expires_at = now + TTL) and `approval_valid` (lifetime ≤ TTL) follow automatically. Approvals already stored with a 180 s lifetime become **invalid** at once (lifetime check) — needs a migration decision |
| Tests (provided) | `tests/test_system.py`: `test_high_expiry_and_binding` uses absolute times 280 (expired) and 279 (valid) | must become 160 and 159; otherwise 279 → Denied and the final `SUCCEEDED` assertion fails |
| Tests (own) | `tests/test_additional.py`: `test_approval_wrong_hash_expired_future_and_ttl` asserts 279 valid / 280 expired | change to 159 / 160; the `TTL + 1` lifetime case adapts by itself |
| Demo | `demo.py`: grant at 101, execute at 102 | unaffected (1 s < 60 s) |
| Models | `sequences.mmd` (scenario 2 note `issued_at + 180`), `models/README.md` ("expires after 180 s"), `components.mmd` (TTL held by Approval Service — no text change) | update the numbers |
| Metrics | `monitoring.json` M1 | same metric; add "approvals expired before use" as a new signal — more expiries expected |
| Simulation | `simulate.py` | does not model TTL. But in the spike with 1 approver the queue wait reaches 44 s: if the approval were issued at the start of the queue rather than after it, 60 s leaves almost no slack. Worth adding "time from approval to execution" to the model |
| Assumptions | the manager approves and the request is executed within one short session | with 60 s the customer / orchestrator must call `run` with the `approval_id` almost immediately; an approval queued behind other work expires and the request ends REJECTED (see `models/README.md`, note on REJECTED) |
| Documentation | `README.md`, `traceability.md` (R3 row) | update the number |
| Lab text | page 8 note "approval at 100 valid until before 280" | becomes "before 160" |

**Checked, not only reasoned:** on a scratch copy with `TTL = 60` the suite
gives exactly two failures — `test_high_expiry_and_binding` and
`test_approval_wrong_hash_expired_future_and_ttl` — and `demo.py` still prints
the expected output. The repository itself keeps `TTL = 180`.

Risk assessment: safety improves (shorter window for a stale approval), but
availability drops — more approvals expire, more requests end REJECTED and must
be resubmitted, which adds approver load in exactly the spike where approvers
are the bottleneck (ADR-001). The change should go together with a decision on
what happens after expiry (REJECTED vs back to AWAITING_APPROVAL).

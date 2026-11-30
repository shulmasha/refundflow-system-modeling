# ADR-001: Meet the latency target with approver capacity, not with a wider automatic path

- **Status:** accepted (for the exercise)
- **Date:** 2026-11-30
- **Requirements:** R2, R3, R6

## Context

The simulation (`reports/simulation-results.md`) shows that with one manager
and a spike of high-value requests every 2 s, P95 is 53 s and 11 of 12 requests
violate the 10 s target. The bottleneck is the human approval step
(6 s per request). Two tempting shortcuts exist: raise the automatic limit
above 500 ILS, or let the Gateway accept an older or cached approval.

## Decision

1. Keep the automatic path **only** for eligible refunds up to 500 ILS
   inclusive (R2). Do not raise the limit to meet R6.
2. Keep approval validation at the Gateway exactly as in R3 (trusted approver,
   exact `action_hash`, `issued_at <= now < expires_at`, lifetime ≤ 180 s).
3. Size the approver pool to the expected peak: approvers ≥ arrival rate ×
   approval time. For the spike profile that is 3, plus a margin for variance.
4. Monitor the approval queue (wait time, number AWAITING_APPROVAL) and the
   P95, and alert before the target is lost.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Raise the automatic limit | Moves risk to the customer-facing money path to fix a staffing problem; violates R2 |
| Skip or cache approval under load | Violates R3; a fast wrong refund cannot be undone |
| Faster approval UI only (6 → 4 s) | Helps but does not stop queue growth at a 2 s spike (P95 29 s in the experiment) |
| Two approvers | Queue still grows (P95 19 s, 10 violations) |

## Consequences

- Cost: more people on call during peaks.
- R6 becomes a capacity question that operations can measure and act on.
- Safety constraints stay independent of load.
- The decision rests on deterministic assumptions; real data on arrivals and
  approval times must replace them before production.

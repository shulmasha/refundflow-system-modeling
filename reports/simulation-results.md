# Simulation results — does the architecture hold under load? (stages 12–13)

Command: `python simulate.py` (12 requests per scenario).

## Model and its limits

- Each request: 2 s initial processing → (if approval is needed) 6 s of one
  human approver → 1 s execution. Latency = finish + 1 − arrival.
- Approvers are a pool kept in a `heapq` of "free at" times; each request takes
  the approver who is free first. Wait = start − ready (queueing, not service).
- P95 by nearest rank: with 12 samples it is the 12th value after sorting,
  i.e. the maximum.
- **Limits:** fixed arrival interval, fixed service times, unlimited capacity
  everywhere except the approval step, no failures. It does not run
  `workflow.py`, does not check approval validity, AI errors or TTL. Service
  times are learning assumptions, not measurements.

## The four required scenarios

| Scenario | Arrival interval | Approvers | P95 (s) | Max wait (s) | Violations (> 10 s) |
|---|---|---|---|---|---|
| normal | 8 s | 1 | 9 | 0 | 0 |
| spike | 2 s | 1 | 53 | 44 | 11 |
| scaled | 2 s | 3 | 9 | 0 | 0 |
| auto_low_risk | 2 s | not needed | 3 | 0 | 0 |

All four match the expected values in the lab and in `test_simulation`.

## Bottleneck

In the spike, requests arrive at 1/2 = 0.5 per second; one approver serves
1/6 ≈ 0.167 per second. Each new request waits 6 − 2 = 4 s longer than the
previous one (wait of request *i* = 4·*i*), so the 12th waits 44 s and its
latency is 2 + 44 + 6 + 1 = 53 s. The bottleneck is **human approval
capacity**, not the Gateway or the store.

Required approvers for stability = service time / arrival interval = 6 / 2 = 3.
Three approvers is exactly the capacity for this load, with zero margin.

## Additional experiment (own)

**Prediction written before running.** Two approvers, interval 2 s: capacity
2/6 ≈ 0.33 req/s is still below 0.5 req/s, so the queue still grows, but
twice slower — about 1 s more wait per request (each approver gets every
second request: a new one every 4 s, needs 6 s, falls behind 2 s per own
request = 1 s per request overall). Expected: max wait ≈ 10 s, P95 ≈ 19 s,
about 10 of 12 requests over the target.

**Result:**

| Experiment | Interval | Approvers | Approval time | P95 | Max wait | Violations | Matches prediction |
|---|---|---|---|---|---|---|---|
| spike_2_approvers | 2 s | 2 | 6 s | 19 | 10 | 10 | yes |
| spike_1_approver_4s | 2 s | 1 | 4 s | 29 | 22 | 10 | — |
| interval_6_1_approver | 6 s | 1 | 6 s | 9 | 0 | 0 | — |

What changed and what stayed constant:

- Only the number of approvers changed in the first row (1 → 2), interval and
  service times constant: the queue grows half as fast, but grows — the target
  is still violated. Adding capacity helps (P95 53 → 19 s), but stops the queue
  growing only when capacity reaches the arrival rate.
- Second row: one approver, approval shortened from 6 to 4 s (e.g. a better
  approval screen). Still 4 > 2 s interval, so the queue still grows by 2 s per
  request. Faster approval alone does not solve a spike.
- Third row: one approver, arrivals every 6 s = exactly the service time. No
  queue. The load that limits the system is **arrival rate × approval time /
  number of approvers**: at 1 or below there is no queue (this row, and `scaled`
  with 3 approvers at 2 s); above 1 the queue grows with every request.

The experiment is also kept as a test: `test_two_approvers_still_cannot_absorb_the_spike`.

## Conclusion

- The automatic path is fast (P95 3 s) and allowed **only** for eligible
  refunds up to 500 ILS (R2). The simulation does **not** justify moving
  high-value refunds to the automatic path (R6 forbids bypassing approval).
- For the spike profile we need at least three approvers; in a world with
  variance in arrivals and service times, more than three (a margin), plus
  monitoring of the approval queue.
- Decision recorded in `adr-001-approval-capacity.md`.

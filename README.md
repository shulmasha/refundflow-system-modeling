# RefundFlow — System Modeling Lab

An end-to-end model of a refund-handling system for an online store:
requirements, architecture models, a Python implementation, tests, a capacity
simulation and a traceability map.

> **Educational simulation only.** No real payment is made, no bank or payment
> provider is called, and **no LLM is connected**: the "AI" is a mock function
> (`mock_propose`) that produces a proposal. Managers' identities are simulated.

## 1. Business problem

Management wants to shorten refund handling time without ever creating a
refund without a matching order, or twice for the same order. Small eligible
refunds should be automatic; large ones need a manager. Speed must not be
bought with safety.

## 2. System boundary

From the moment a refund request is received to the decision, the simulated
execution and its documentation. **Outside:** inventory, shipping, the real
payment provider, manager login, customer notifications, the manual
clarification desk. The order catalog is a read-only dependency.
Full definition: [`models/system-definition.json`](models/system-definition.json).

| ID | Requirement |
|---|---|
| R1 | Full refund only, ILS, in agorot, original amount; customer must match the order |
| R2 | Delivered within 30 days; ≤ 500 ILS automatic, above 500 ILS needs a valid manager approval |
| R3 | Approval valid 180 s, bound to the exact request; nothing executes after expiry |
| R4 | One refund per order; same id + same content → same result; changed content under an existing id → rejected |
| R5 | Only the Gateway writes refunds; each refund has an audit event in the same transaction |
| R6 | Simulated P95 ≤ 10 s on the whole path; bypassing approval to meet it is forbidden |
| R7 | Unknown outcome → clarification against the refund ledger, not a blind retry |

## 3. Architecture

System context (`models/context.mmd`, verbatim; dashed arrows are replies):

```mermaid
flowchart LR
  %% Arrows are messages or requests, not automatic authority.
  %% Mock AI only proposes; there is no path from Mock AI to Gateway.
  C[Customer] -->|refund request| O[Orchestrator]
  O -.->|state: SUCCEEDED / REJECTED / AWAITING_APPROVAL / UNKNOWN| C
  M[Manager] -->|approval| A[Approval Service]
  A -.->|approval_id or not authorized| M
  subgraph System[RefundFlow]
    O -->|context| P[Mock AI]
    P -->|proposal| V[Validator]
    V -->|validated request| O
    V -.->|ValueError: rejected before registration| O
    O -->|decision request| D[Policy]
    D -.->|ALLOW / APPROVAL_REQUIRED / DENY| O
    A -->|eligibility check| D
    O -->|state and events| S[(SQLite Store)]
    O -->|action request + approval_id| G[Gateway]
    G -->|recheck policy| D
    G -->|read approval by approval_id| S
    G -->|approval_valid| A
    G -->|atomic refund and audit| S
    G -.->|receipt_id / Denied / UnknownOutcome| O
    A -->|approval record| S
    O -->|reconcile: read refund ledger| S
  end
  O -.->|order lookup, only via Policy.decide| K[Order Catalog]
  D -->|order lookup| K
```

| Function | Component | File | May change money? |
|---|---|---|---|
| Receive and coordinate | Orchestrator | `workflow.py` | no |
| Proposal and structure check | Mock AI + Validator | `domain.py` | no |
| Eligibility and approval issuing | Policy + Approval Service | `policy.py` | no |
| Execution and enforcement | **Gateway** | `gateway.py` | **yes — the only one** |
| State, receipt, observability | SQLite Store | `store.py` | no |

Request state machine (`models/states.mmd`, verbatim):

```mermaid
stateDiagram-v2
  %% Owner of every state: Orchestrator (requests table).
  %% Entry / exit conditions per state: models/README.md, section "States".
  %% Invalid input never enters: validate() raises before register().
  [*] --> RECEIVED: validated_and_registered
  RECEIVED --> REJECTED: policy_denied
  RECEIVED --> AWAITING_APPROVAL: approval_required
  RECEIVED --> EXECUTING: policy_allow
  RECEIVED --> EXECUTING: approval_required_and_approval_id_supplied
  AWAITING_APPROVAL --> AWAITING_APPROVAL: repeat_without_approval
  AWAITING_APPROVAL --> EXECUTING: approval_supplied
  AWAITING_APPROVAL --> REJECTED: policy_denied_on_recheck
  EXECUTING --> SUCCEEDED: receipt_received
  EXECUTING --> REJECTED: gateway_denied
  EXECUTING --> UNKNOWN: reply_lost
  EXECUTING --> SUCCEEDED: crash_then_ledger_confirms
  EXECUTING --> UNKNOWN: crash_then_no_receipt
  UNKNOWN --> SUCCEEDED: ledger_confirms
  UNKNOWN --> UNKNOWN: inconclusive
  UNKNOWN --> [*]: handed_to_manual_clarification_outside_boundary
  SUCCEEDED --> [*]
  REJECTED --> [*]

  note right of EXECUTING
    An attempt to execute, not a permission.
    The Gateway rechecks policy and approval.
  end note
  note right of UNKNOWN
    Never dispatched again automatically.
    Only reconcile() reads the refund ledger.
    Manual hand-off is outside the system:
    the row simply stays UNKNOWN.
  end note
```

All models are in [`models/`](models/README.md): context, components,
responsibility matrix, information model, states, events, sequences, interface
contract, failure matrix, monitoring map, traceability matrix.

## 4. Key design decisions

1. **The AI proposes, it never decides.** `mock_propose` → `validate` (structure
   only) → `decide` against the authoritative order catalog. A wrong customer,
   amount, old or undelivered order is denied even if the AI proposed it.
2. **Single execution authority.** Only `gateway.execute` writes `refunds`, and
   it rechecks policy and approval itself, inside a `BEGIN IMMEDIATE`
   transaction. A state of `EXECUTING` is an attempt, not a permission.
3. **Approval is checked at the moment of execution**, from the store, not
   cached: trusted approver, exact `action_hash`, `issued_at ≤ now < expires_at`,
   lifetime ≤ 180 s.
4. **Idempotency by structure, not by care:** `request_id` PRIMARY KEY,
   `order_id` UNIQUE, `action_hash` check on reuse of an id.
5. **Refund and audit in one transaction** — no refund without
   `refund_committed`, no event without a refund.
6. **UNKNOWN is never retried blindly.** `run` refuses to dispatch UNKNOWN or
   EXECUTING; only `reconcile` resolves it from the ledger; without a receipt it
   stays UNKNOWN for manual clarification.
7. **Latency is a capacity problem** (ADR-001): more approvers, not a wider
   automatic path.

## 5. How to run

Python 3.11+ (tested on 3.13), standard library only.

```bash
python -m venv .venv
# Windows PowerShell:  .venv\Scripts\Activate.ps1
# macOS / Linux:       source .venv/bin/activate
python -m unittest discover -s tests -v
python demo.py        # refuses to overwrite an existing demo.db — delete it first
python simulate.py
python report.py      # after demo.py
```

## 6. Results

**Tests:** 24 tests, all pass — 7 provided (`tests/test_system.py`, unchanged) and 17
additional (`tests/test_additional.py`: contract, 500 / 500.01 and day-30
boundaries, approval hash / expiry / future / TTL / untrusted approver, direct
Gateway calls, atomic audit, state after reopening the DB, UNKNOWN without a
receipt, Policy outage, Store outage, the starter traps below, simulation
experiment, report detectors).
Log: [`reports/test-results.md`](reports/test-results.md).

**Demo** (`python demo.py`):

```
low: SUCCEEDED
repeat: SUCCEEDED
high: AWAITING_APPROVAL
lost response: UNKNOWN
reconciled: SUCCEEDED
refunds: 2
```

Why "lost response: UNKNOWN" although the refund exists: the Gateway committed
the refund and its audit event, then the reply was lost. The Orchestrator
cannot tell "not done" from "done, reply lost", so it records UNKNOWN and does
not resend; `reconcile` reads the refund ledger, finds the receipt and moves to
SUCCEEDED. There are still exactly 2 refunds.

**Simulation** (`python simulate.py`):

| Scenario | Interval | Approvers | P95 (s) | Max wait (s) | Violations |
|---|---|---|---|---|---|
| normal | 8 s | 1 | 9 | 0 | 0 |
| spike | 2 s | 1 | 53 | 44 | 11 |
| scaled | 2 s | 3 | 9 | 0 | 0 |
| auto_low_risk | 2 s | — | 3 | 0 | 0 |
| *own: spike, 2 approvers* | 2 s | 2 | 19 | 10 | 10 |

The bottleneck is human approval: 0.5 req/s arrive, one approver serves
0.167 req/s. Details, prediction vs result and further experiments:
[`reports/simulation-results.md`](reports/simulation-results.md);
decision: [`reports/adr-001-approval-capacity.md`](reports/adr-001-approval-capacity.md).

**Metrics report** (`python report.py`): 2 refunds, 2 `refund_committed`,
0 refunds without audit, 0 orders with more than one refund, 0 requests in
doubt. Why a zero is not a proof of safety, and the impact analysis of
changing TTL 180 → 60 s: [`reports/monitoring-and-change-impact.md`](reports/monitoring-and-change-impact.md).

## 7. Traps found in the starter code

The lecture warned that the starter contains deliberate "goats" without naming
them. Besides the six TODOs, reading the given code against the model found three
weaknesses, each confirmed by a run
and now covered by `test_traps_in_starter_are_closed`:

| Where | Trap | Why it matters | Fix |
|---|---|---|---|
| `policy.grant` | approved any request whose content needs approval, even one never registered or not in AWAITING_APPROVAL (event log showed `approval_granted` before `received`) | an approval without the process state it belongs to; contradicts the state machine and sequence scenario 2 | grant only for a registered request with the same `action_hash` in AWAITING_APPROVAL |
| `store.set_state` | `UPDATE` of a missing request changed 0 rows but still wrote the event | audit evidence of a state that no request holds | raise `ValueError` unless exactly one row changed |
| `policy.grant` | a reused `approval_id` raised a raw `sqlite3.IntegrityError` | leaks storage detail through the approval interface | convert to `ValueError('approval_id already used')` |

The provided tests and the demo output are unchanged by these fixes.

## 8. Rationale required by the lab (one place)

| Stage | Question | Answer (details in) |
|---|---|---|
| 02 | Why does the time target not justify bypassing R3? | R6 is a quality target, R3 a safety constraint. Missing R6 makes us slower; violating R3 moves money without a valid, bound, current decision of an accountable person, and that cannot be undone. Latency is solved by capacity (ADR-001). (`models/system-definition.json`) |
| 04 | Why not rely on a cached approval? | Validity is a property of the moment of execution: 180 s TTL, exact `action_hash`, trusted approver. A cached "approved" answers "was it ever approved", R3 asks "is it valid now for this request". The Gateway reads the row and checks it inside its transaction. (`models/README.md`) |
| 06 | Is structural validation enough? | No. A valid `int` can be a wrong amount; Policy compares with the order catalog. (`models/contract.json`, `not_guaranteed_by_this_contract`) |
| 07 | Why does Policy not write refunds? | Decision and execution are separate: Policy only returns DENY / APPROVAL_REQUIRED / ALLOW; the single writer is the Gateway, which asks Policy again. |
| 10 | How can UNKNOWN appear although the refund exists? | Commit happened, the reply was lost. The caller cannot tell "not done" from "done, reply lost", so it records UNKNOWN, does not resend, and `reconcile` finds the receipt. (section 6) |
| 13 | What limits the system under load? | Human approval: 0.5 req/s arrive, one approver serves 0.167 req/s. Three approvers are exactly enough in the deterministic model; reality needs a margin. (`reports/simulation-results.md`, ADR-001) |
| 14 | Why is a zero counter not a proof of safety? | It depends on complete measurement and on the scenarios actually run. Safety is enforced structurally; the report detects drift. (`reports/monitoring-and-change-impact.md`) |
| 14 | Impact of TTL 180 → 60 s? | `policy.py`, `system-definition.json`, two tests, two model notes, a new expiry metric; checked on a copy: exactly two tests fail. (`reports/monitoring-and-change-impact.md`) |

## 9. Review questions

- **Why is LLM accuracy not enough?** Even a 99.9 % accurate model is wrong
  sometimes and can be manipulated by its input; money moves only after
  deterministic checks against authoritative data (Policy) and a single
  enforcing Gateway. The model's output is a proposal with no authority.
- **How is a double refund with another id prevented?** `refunds.order_id` is
  UNIQUE; the second insert fails inside the Gateway transaction, is rolled
  back and becomes REJECTED (`test_low_duplicate`).
- **UNKNOWN vs REJECTED?** REJECTED is a known outcome: no refund was made and
  none will be. UNKNOWN means we do not know whether the refund was made; it
  must be clarified against the ledger and must not be retried.
- **Authoritative source of an approval?** The `approvals` row written by the
  Approval Service (`grant`) for a trusted approver, bound to the request's
  `action_hash`, checked at execution time. Not the Orchestrator's state, not
  an LLM's statement.
- **What does the simulation prove, and what not?** Under its deterministic
  assumptions it shows where the queue forms and how many approvers stop it
  growing. It does not prove real latency, behaviour under variance, failures,
  approval validity or AI errors.
- **What changes if SQLite is replaced by an external payment provider?**
  The single local transaction disappears: the refund at the provider and our
  audit record can no longer commit together. We would need a provider-side
  idempotency key (`request_id` / `action_hash`), an outbox or a
  "pending → committed" record before the call, reconciliation by querying
  the provider for UNKNOWN, compensation for partial failures, and
  authenticated access to receipts.

## 10. Limitations and assumptions

- Fixed order catalog (`O1`–`O5`), time injected as integer seconds.
- One process, one SQLite file; no concurrency test across processes.
- Approver identity is an allow-list, no authentication.
- An approval that is invalid at execution ends the request as REJECTED; a new
  approval needs a new request. (Alternative: return to AWAITING_APPROVAL — an
  open design question.)
- Events store only `request_id`, `event_type`, `event_time`; `event_id`,
  `producer`, `correlation_id`, `schema_version` are modelled as extensions
  (`models/events.json`).
- Simulation: fixed arrivals and service times, approval step is the only
  constrained resource.

## 11. Repository layout

```
domain.py      data, mock AI, validation, hash           (task 1)
policy.py      policy and human approval                 (task 2-3)
store.py       durable SQLite state
gateway.py     sole execution authority                  (task 4)
workflow.py    orchestration and reconciliation          (task 5)
simulate.py    capacity and latency model                (task 6)
demo.py        end-to-end demo
report.py      local metrics report
tests/         test_system.py (provided), test_additional.py (own)
models/        12 architecture artifacts + README
reports/       simulation results, ADR-001, monitoring and change impact, test log
```

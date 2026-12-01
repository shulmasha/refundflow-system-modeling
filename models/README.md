# Models — index and notes

| File | Stage | What it shows |
|---|---|---|
| `system-definition.json` | 02 | business outcome, boundary, actors, requirements R1–R7, measurable targets, constraints, dependencies, assumptions, fallback scenarios, what is outside the boundary |
| `context.mmd` | 03 | system context: messages, request/response halves, approval, Gateway recheck, ledger read |
| `components.mmd` | 03 | each component: input, output, information held, failure mode, may it change money |
| `responsibility.json` | 03 | decision_owner, state_owner, enforcement_point for each critical responsibility |
| `information.mmd` | 04 | entities, keys, cardinalities, logical owners |
| `states.mmd` | 04 | request state machine incl. clarification from EXECUTING |
| `events.json` | 05 | event catalog; implemented vs extension fields; money-commitment evidence |
| `sequences.mmd` | 05 | three scenarios: valid path, manager approval, reply lost after commit |
| `contract.json` | 05 | interface contract of the Request |
| `failure-matrix.md` | 11 | 13 failure scenarios incl. Policy and Store outage |
| `monitoring.json` | 14 | metrics linked to requirements |
| `traceability.md` | 14 | requirement → model → code → test → metric |

Component names used everywhere: **Customer, Manager, Orchestrator, Mock AI,
Validator, Policy, Approval Service, Gateway, SQLite Store, Order Catalog.**

## Ownership of the four tables (stage 08)

The SQLite file is shared storage, not a logical owner.

| Table | Logical owner | Written by | Read by | Key that protects it |
|---|---|---|---|---|
| `requests` | Orchestrator | `store.register`, `store.set_state` | `workflow.run`, `workflow.reconcile` | `request_id` PK + `action_hash` check in `lookup` |
| `approvals` | Approval Service | `policy.grant` only, and only for a registered request in AWAITING_APPROVAL | `gateway.execute` → `policy.approval_valid` | `approval_id` PK; validity from `action_hash`, `approver_id`, `issued_at`, `expires_at` |
| `refunds` | Gateway | `gateway.execute` only | `store.receipt`, `report.py` | `request_id` PK, `order_id` UNIQUE, `receipt_id` UNIQUE |
| `events` | the producing component (see `events.json`) | `register`, `set_state`, `grant`, `execute` | `report.py` | append-only; `request_id + event_type + event_time` |

State persistence after closing and reopening the database is checked by
`test_state_survives_closing_and_reopening_the_database`.

## Why the Gateway does not rely on a cached approval (stage 04)

A request may receive many approvals over time, and an approval is only
meaningful **at the moment of execution**: it expires after 180 s, it is bound
to one `action_hash`, and the approver list or the order catalog may change
between the moment it was given and the moment money moves. A cached "approved"
flag in the Orchestrator would answer the question "was it approved once?",
while R3 asks "is it valid now, for this exact request?". Therefore the Gateway
reads the approval row by `approval_id` inside its transaction and calls
`approval_valid(req, approval, now)` every time.

## States: entry condition, owner, exit condition (stage 04)

Owner of every state: **Orchestrator** (`requests.state`). Evidence events are
written by `store.set_state` with the lower-case state name.

| State | Entry condition | Exit condition(s) |
|---|---|---|
| RECEIVED | proposal passed `validate`, first `register` of this `request_id` | `decide` = DENY → REJECTED; APPROVAL_REQUIRED without approval_id → AWAITING_APPROVAL; ALLOW, or APPROVAL_REQUIRED with approval_id → EXECUTING |
| AWAITING_APPROVAL | `decide` = APPROVAL_REQUIRED and no `approval_id` | repeated call without approval → stays; call with `approval_id` → EXECUTING; policy now denies → REJECTED |
| EXECUTING | Orchestrator is about to call the Gateway (attempt, not permission) | receipt → SUCCEEDED; Denied → REJECTED; UnknownOutcome → UNKNOWN; crash → stays EXECUTING, `run` reports UNKNOWN, `reconcile` → SUCCEEDED if receipt else UNKNOWN |
| UNKNOWN | reply lost, or crash while EXECUTING and no receipt found | `reconcile` finds receipt → SUCCEEDED; otherwise stays and goes to manual clarification. Never dispatched again automatically |
| SUCCEEDED | receipt returned, or ledger confirms during `reconcile` | terminal |
| REJECTED | policy DENY, or Gateway Denied (invalid / expired approval, duplicate order) | terminal; a new request needs a new `request_id` |

Note on REJECTED after an invalid approval: if `run` is called with an
approval that is expired or belongs to another request, the Gateway refuses
and the request ends REJECTED. A new approval therefore requires a new request.
This is the strict reading of R3 chosen here; the alternative (return to
AWAITING_APPROVAL) is listed as an open question in the README.

## Evidence created per sequence scenario (stage 05)

| Scenario | Evidence |
|---|---|
| 1. Valid low refund | `requests` row (SUCCEEDED); `refunds` row with `receipt_id`; events `received`, `executing`, `refund_committed`, `succeeded` |
| 2. Manager approval | additionally `approvals` row bound to `action_hash` and `approval_granted`; `awaiting_approval` before it |
| 3. Reply lost after commit | `refunds` row and `refund_committed` exist before the reply is lost; then `unknown` and, after `reconcile`, `succeeded` |

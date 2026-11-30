from domain import validate
from policy import decide
from store import register, set_state, lookup, receipt
from gateway import execute, Denied, UnknownOutcome

TERMINAL = {'SUCCEEDED', 'REJECTED'}
IN_DOUBT = {'UNKNOWN', 'EXECUTING'}


def run(db, raw, now, approval_id=None, lose_reply=False):
    """Orchestrator: validates, registers, routes. Never writes `refunds`."""
    req = validate(raw)
    state = register(db, req, now)
    if state in TERMINAL:
        return state
    if state in IN_DOUBT:
        # An earlier attempt may have committed. Never dispatch again;
        # only reconcile() may resolve this from the ledger (R7).
        return 'UNKNOWN'
    decision = decide(req)
    if decision == 'DENY':
        set_state(db, req, 'REJECTED', now)
        return 'REJECTED'
    if decision == 'APPROVAL_REQUIRED' and approval_id is None:
        if state != 'AWAITING_APPROVAL':
            set_state(db, req, 'AWAITING_APPROVAL', now)
        return 'AWAITING_APPROVAL'
    set_state(db, req, 'EXECUTING', now)
    try:
        execute(db, req, approval_id, now, lose_reply)
        result = 'SUCCEEDED'
    except Denied:
        result = 'REJECTED'
    except UnknownOutcome:
        result = 'UNKNOWN'
    set_state(db, req, result, now)
    return result


def reconcile(db, raw, now):
    req = validate(raw)
    row = lookup(db, req)
    if row is None:
        raise ValueError('unknown request')
    if row['state'] not in IN_DOUBT:
        return row['state']
    if receipt(db, req) is not None:
        set_state(db, req, 'SUCCEEDED', now)
        return 'SUCCEEDED'
    # No proof of nonexecution in a general distributed system.
    set_state(db, req, 'UNKNOWN', now)
    return 'UNKNOWN'

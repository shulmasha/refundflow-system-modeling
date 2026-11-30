import sqlite3

from domain import ORDERS, action_hash

LIMIT = 50000          # agorot; 500.00 ILS is still automatic (R2)
MAX_AGE_DAYS = 30      # delivered within the last 30 days, inclusive (R2)
TTL = 180              # seconds an approval stays valid (R3)
APPROVERS = {'manager-demo'}


def decide(req):
    """Eligibility decision. Returns 'DENY', 'APPROVAL_REQUIRED' or 'ALLOW'.

    The policy engine never writes a refund; it only returns a decision.
    It checks the request against the authoritative order catalog, so a
    wrong customer, an undelivered or old order, or a wrong amount is denied
    even when the mock AI proposed the refund.
    """
    order = ORDERS.get(req.order_id)
    if order is None:
        return 'DENY'
    if order.customer_id != req.customer_id:
        return 'DENY'
    if not order.delivered:
        return 'DENY'
    if not 0 <= order.delivered_days_ago <= MAX_AGE_DAYS:
        return 'DENY'
    if req.amount_agorot != order.amount_agorot:
        return 'DENY'
    if req.amount_agorot > LIMIT:
        return 'APPROVAL_REQUIRED'
    return 'ALLOW'


def approval_valid(req, approval, now):
    """True only for an approval that is trusted, bound and in time (R3).

    approval is a sqlite3.Row (or None) read from the approvals table.
    """
    if approval is None:
        return False
    if approval['approver_id'] not in APPROVERS:
        return False
    if approval['action_hash'] != action_hash(req):
        return False
    issued_at, expires_at = approval['issued_at'], approval['expires_at']
    if not issued_at <= now < expires_at:
        return False
    if not 0 < expires_at - issued_at <= TTL:
        return False
    return True


def grant(db, req, approval_id, approver_id, now):
    if approver_id not in APPROVERS or decide(req) != 'APPROVAL_REQUIRED':
        raise ValueError('not authorized')
    # Trap fixed: the given grant() approved any request, even one that was
    # never registered or is not waiting for approval.
    row = db.execute('SELECT action_hash, state FROM requests '
                     'WHERE request_id=?', (req.request_id,)).fetchone()
    if (row is None or row['action_hash'] != action_hash(req)
            or row['state'] != 'AWAITING_APPROVAL'):
        raise ValueError('request is not awaiting approval')
    try:
        with db:
            db.execute('INSERT INTO approvals VALUES (?,?,?,?,?)',
                       (approval_id, action_hash(req), approver_id,
                        now, now + TTL))
            db.execute('INSERT INTO events VALUES (?,?,?)',
                       (req.request_id, 'approval_granted', now))
    except sqlite3.IntegrityError as exc:
        raise ValueError('approval_id already used') from exc

import sqlite3
from domain import action_hash
from policy import decide, approval_valid
from store import receipt


class Denied(Exception):
    pass


class UnknownOutcome(Exception):
    pass


def execute(db, req, approval_id, now, lose_reply=False):
    """The sole execution authority: the only code that writes `refunds`.

    The caller's state is not a permission. Policy and approval are checked
    again here, inside the same transaction that writes the refund and its
    audit event, so a direct call cannot skip them (R3, R5).
    """
    db.execute('BEGIN IMMEDIATE')
    try:
        existing = receipt(db, req)
        if existing is not None:
            # Same request again: return the earlier receipt, no new effect (R4).
            db.commit()
            return existing['receipt_id']
        decision = decide(req)
        if decision == 'DENY':
            raise Denied('policy denied')
        if decision == 'APPROVAL_REQUIRED':
            approval = None
            if approval_id is not None:
                approval = db.execute(
                    'SELECT * FROM approvals WHERE approval_id=?',
                    (approval_id,)).fetchone()
            if not approval_valid(req, approval, now):
                raise Denied('approval required')
        elif decision != 'ALLOW':
            raise Denied('unexpected policy decision')
        rid = 'receipt-' + req.request_id
        db.execute('INSERT INTO refunds VALUES (?,?,?,?)',
                   (req.request_id, req.order_id,
                    action_hash(req), rid))
        db.execute('INSERT INTO events VALUES (?,?,?)',
                   (req.request_id, 'refund_committed', now))
        db.commit()
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise Denied('duplicate order or request') from exc
    except Exception:
        db.rollback()
        raise
    if lose_reply:
        # Simulated failure AFTER commit: the refund exists, the caller
        # does not know it. Only the ledger can tell (R7).
        raise UnknownOutcome('reply lost after commit')
    return rid
